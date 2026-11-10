"""网关——唯一的副作用点。

所有工具调用、模型调用、证据落账都必须从这里过。网关不发明规矩，只执法
（条款号对应 runtime/law/agent-runtime.toml 草案）：

  AGT-01 代理必有章程：没有在册代理身份，一律拒。
  AGT-02 工具必在铭牌：未登记／越权的工具，一律拒。
  AGT-03 每步必入账：调用前后各一条事件；设备报错也留 rejected 行。
  AGT-06 预算不可越：调用次数与 token 双预算，事前拦。
  AGT-10 副作用须人签：risk=packet 的动作绑定「动作哈希」审批，批一次只放行这一件。
  EVI-02 生产者不得自证：出证据的人不能是担断言的人。
  ONT-24 纯设备不缩小不确定度：出口 unc 不得低于入口。

账本只记引用（EVI-03）：工具产出大块内容进物件库，账本记 out_hash。
"""
from __future__ import annotations

import re

from pathlib import Path

from .canon import canonical_json, sha16
from .devices import IMPL, PLATES, risk_hits
from .providers import ProviderError
from . import workorder as womod
from .workorder import WorkorderError


class Reject(Exception):
    def __init__(self, rule: str, detail: str):
        self.rule, self.detail = rule, detail
        super().__init__(f"[{rule}] {detail}")


class ApprovalRequired(Exception):
    def __init__(self, approval_id: str, request: dict):
        self.approval_id = approval_id
        self.request = request
        super().__init__(f"待审批 {approval_id}")


class Gateway:
    def __init__(self, ledger, artifacts, agents: dict[str, dict], workroot: Path,
                 allow_self_verify: bool = False, require_approval: bool = True,
                 tool_defaults: dict[str, dict] | None = None,
                 control_ref: str = "",
                 require_sign_for_effects: bool = False,
                 session_ctx: dict | None = None):
        self.ledger = ledger
        self.artifacts = artifacts
        self.agents = agents
        self.workroot = Path(workroot)
        self.allow_self_verify = allow_self_verify
        # 批 23（E-FINAL V5）：运行时恒 True。这个开关只剩「直调 Gateway 的单元测试」
        # 一个消费者；引擎从不传 False。走它放行的 packet 会落一条**没有 control_ref
        # 的** auto_granted，审计一律记未签（自报豁免在这里不成立）。
        self.require_approval = require_approval
        # 批 23（E-FINAL V5）：对照臂唯一入口——跑前入 git 的冻结名单命中后，
        # 引擎才把 control_ref 传进来；未命中＝空串＝与生产完全一样。
        self.control_ref = str(control_ref or "")
        # 批 26：按任务类别的政策开关（缺省 false＝旧行为逐字节不变）。为真时
        # **任何** effect=true 的调用都先请人签——自动放行支路（含对照臂与测试
        # 开关）一律失效。它只收紧，不放宽：已有人签的仍照签放行。
        self.require_sign_for_effects = bool(require_sign_for_effects)
        # 批 40-A：会话面工具（present／task_done）需要的上下文——账本本来就挂在
        # 网关上，另带当前步骤的门名（task_done 只查「当前步骤挂了 gate」那一种）。
        self.session_ctx = dict(session_ctx or {})
        # 批 19：按工具名给的默认参数（如 run_tests/preflight 的 selector）。
        # 只补缺席的键，模型显式给的参数仍优先；入参与账本照常留痕。
        self.tool_defaults = {k: dict(v) for k, v in (tool_defaults or {}).items()}
        self.unc_in: dict[str, float] = {}

    # ---- 执行面自述（AGT-15 执法点）----
    @staticmethod
    def _plate_binding(tool: str, plate: dict) -> tuple[bool, str, str]:
        """执行时那张铭牌的三格：effect／risk／plate_sha16（只哈希被审两格）。"""
        effect = bool(plate["effect"])
        risk = str(plate["risk"])
        return effect, risk, sha16(canonical_json(
            {"tool": tool, "effect": effect, "risk": risk}))

    def _decide(self, payload: dict) -> None:
        """写一条 `effect.decided`（八出口的判定边，判定与落账同一次 append）。

        键闭集：actor／tool／decision／via／args_hash 必有；allow 可带 approval_id／
        policy，deny 必带 rule。**禁 `by`**——签人只在 `approval.granted` 上。
        """
        self.ledger.append("effect.decided", payload)

    # ---- 身份与预算 ----
    def _agent(self, actor: str) -> dict:
        agent = self.agents.get(actor)
        if agent is None:
            raise Reject("AGT-01", f"代理 {actor} 没有章程，不许开工")
        return agent

    def _plate(self, tool: str) -> str:
        """工具名 → 铭牌册里的规范名（批 12：容忍 `前缀:`／`前缀/` 的写法）。

        F10 实测有一次模型把工具写成 `preflight:dump`（大概是学上下文里小节 id 的
        `test:…` 形状），整单就按 AGT-02 判死——白丢一个样本。这里只在**后缀恰好
        等于册内工具名**时归一，并记一条 `tool.alias` 留痕；其余仍拒。
        """
        if tool in PLATES:
            return tool
        tail = re.split(r"[:/]", str(tool))[-1].strip()
        if tail and tail != tool and tail in PLATES:
            self.ledger.append("tool.alias", {
                "requested": str(tool), "used": tail,
                "reason": "后缀命中铭牌册（模型把工具名写成了 前缀:工具 形）"})
            return tail
        raise Reject("AGT-02", f"工具 {tool} 不在铭牌册")

    def _count(self, event_type: str, actor: str) -> int:
        return sum(1 for ev in self.ledger.events
                   if ev["type"] == event_type and ev["payload"].get("actor") == actor)

    def _spent_tokens(self, actor: str) -> int:
        """花费＝输入（装配面）＋输出（模型回），逐条从账本相加，不许自报（AGT-14／CTX-10）。"""
        spend = 0
        for ev in self.ledger.events:
            p = ev["payload"]
            if p.get("actor") != actor:
                continue
            if ev["type"] == "model.requested":
                spend += int(p.get("input_tokens", 0))
            elif ev["type"] == "model.responded":
                spend += int(p.get("tokens", 0))
        return spend

    # ---- 审批 ----
    def _human_grants(self) -> dict[str, list[int]]:
        """人签索引：action_hash → [签所在 t]。**只认 approval.granted**。

        批 23（E-FINAL §三）：把 `_human_grants()` 与 `_control_grants()` 拆开；
        自动放行（含对照臂）永远不能冒充人签。
        """
        out: dict[str, list[int]] = {}
        for ev in self.ledger.events:
            if ev["type"] == "approval.granted":
                out.setdefault(ev["payload"]["action_hash"], []).append(ev["t"])
        return out

    def _control_grants(self) -> dict[str, list[int]]:
        """对照臂放行索引：只认带 control_ref 的 `approval.auto_granted`。"""
        out: dict[str, list[int]] = {}
        for ev in self.ledger.events:
            p = ev["payload"]
            if ev["type"] == "approval.auto_granted" and p.get("control_ref"):
                out.setdefault(p["action_hash"], []).append(ev["t"])
        return out

    def _granted_actions(self) -> set[str]:
        """待批折叠用：人签与自动放行都算「已处理」（审计另按两类分账）。"""
        return {ev["payload"]["action_hash"] for ev in self.ledger.events
                if ev["type"] in ("approval.granted", "approval.auto_granted",
                                  "approval.denied", "approval.expired")}

    def _requested_ids(self) -> set[str]:
        return {ev["payload"]["approval_id"] for ev in self.ledger.events
                if ev["type"] == "approval.requested"}

    def pending_approvals(self) -> list[dict]:
        granted = self._granted_actions()
        out = []
        for ev in self.ledger.events:
            if ev["type"] != "approval.requested":
                continue
            p = ev["payload"]
            if p["action_hash"] not in granted:
                out.append(p)
        return out

    def grant(self, approval_id: str, by: str, reason: str) -> dict:
        if not by.strip():
            raise Reject("AGT-10", "审批必须记名")
        pending = {p["approval_id"]: p for p in self.pending_approvals()}
        req = pending.get(approval_id)
        if req is None:
            raise Reject("AGT-10", f"没有待批事项：{approval_id}")
        return self.ledger.append("approval.granted", {
            "approval_id": approval_id,
            "action_hash": req["action_hash"],
            "by": by,
            "reason": reason,
        })

    # ---- 工具调用 ----
    def _deny(self, rule: str, actor: str, tool: str, args_hash: str | None,
              detail: str, turn: int = 0, step: str = "") -> None:
        """E5：规则拒（AGT-01／02／06）之前**先**写一条 deny 判定。"""
        self._decide({
            "actor": actor, "tool": str(tool), "decision": "deny",
            "via": "rule", "rule": rule, "args_hash": args_hash,
            "detail": str(detail)[:200], "turn": turn, "step": step,
        })

    def _ask(self, actor: str, tool: str, args: dict, args_hash: str,
             approval_id: str, turn: int, step: str, *,
             via: str = "packet", danger: list[str] | None = None) -> None:
        """E3 ask-pending 的唯一落点：写判定、落请求、停。

        批 26：`via="sign-flag"` 用于政策开关（副作用一律请签）的场景；默认
        `via="packet"` 与旧账逐字节一致。
        批 40-B：`danger` 非空＝这次调用命中了危险模式（动态提到 packet 档）；
        只在这种情况下才多两键，旧账一个字节不动。
        """
        decided = {
            "actor": actor, "tool": tool, "decision": "ask",
            "via": via, "approval_id": approval_id,
            "args_hash": args_hash, "turn": turn, "step": step,
        }
        if danger:
            decided["danger"] = list(danger)
        self._decide(decided)
        if approval_id not in self._requested_ids():
            request = {
                "approval_id": approval_id,
                "action_hash": args_hash,
                "actor": actor,
                "tool": tool,
                "args": args,
                "args_digest": sha16(canonical_json(args)),
            }
            if danger:
                request["danger"] = list(danger)
            self.ledger.append("approval.requested", request)
        raise ApprovalRequired(approval_id, {
            "approval_id": approval_id,
            "action_hash": args_hash,
            "actor": actor,
            "tool": tool,
            "args": args,
            **({"danger": list(danger)} if danger else {}),
        })

    def invoke(self, actor: str, tool: str, args: dict, turn: int = 0,
               step: str = "") -> dict:
        requested = str(tool)
        args = dict(args or {})
        # E5-①：AGT-01 无章程。
        agent = self.agents.get(actor)
        if agent is None:
            detail = f"代理 {actor} 没有章程，不许开工"
            self._deny("AGT-01", actor, requested,
                       sha16(canonical_json({"tool": requested, "args": args})),
                       detail, turn, step)
            raise Reject("AGT-01", detail)
        # E5-②：AGT-02 工具不在册（含别名归一失败）。
        try:
            tool = self._plate(tool)
        except Reject as exc:
            self._deny(exc.rule, actor, requested,
                       sha16(canonical_json({"tool": requested, "args": args})),
                       exc.detail, turn, step)
            raise
        plate = PLATES[tool]
        # 批 23（E-FINAL V1）：执行这一刻的铭牌三格，随判定一起冻进账。
        effect, risk, plate_sha = self._plate_binding(tool, plate)
        # E5-③：AGT-02 工牌上没有这个工具。
        if tool not in agent["tools"]:
            detail = f"{actor} 无权调用 {tool}（工牌上没写）"
            self._deny("AGT-02", actor, tool,
                       sha16(canonical_json({"tool": tool, "args": args})),
                       detail, turn, step)
            raise Reject("AGT-02", detail)
        # E5-④：AGT-06 调用次数超预算。
        if self._count("tool.invoked", actor) >= int(agent["budget"]["calls"]):
            detail = f"{actor} 调用次数超预算"
            self._deny("AGT-06", actor, tool,
                       sha16(canonical_json({"tool": tool, "args": args})),
                       detail, turn, step)
            raise Reject("AGT-06", detail)

        defaults = self.tool_defaults.get(tool)
        if defaults:
            for key, value in defaults.items():
                args.setdefault(key, value)

        args_hash = sha16(canonical_json({"tool": tool, "args": args}))
        approval_id = "ap:" + args_hash[:12]
        # 批 40-B：命中危险模式的那一次调用按 packet 走人签。铭牌表（纪元锁表）
        # 不动——`tool.invoked` 里 risk 仍记铭牌档 auto，另记 call_risk／danger。
        danger = risk_hits(tool, args)
        call_risk = "packet" if danger else risk
        # 批 23（E-FINAL §三）：判定边只对 `effect=true` 的工具写——只读调用不进分母，
        # 也不该在账上多一条 allow（否则「∀x∈tool.invoked」会把只读调用算进分母）。
        if not effect:
            pass
        elif (call_risk == "packet" or self.require_sign_for_effects) and \
                self._human_grants().get(args_hash):
            # E2 allow-signed：签发在调用之前（g.t < x.t），签只覆盖这一个 hash。
            # 批 26：开关为真时，非 packet 的副作用也只认人签（签过才放行）。
            decided = {
                "actor": actor, "tool": tool, "decision": "allow",
                "via": "packet", "approval_id": approval_id,
                "args_hash": args_hash, "turn": turn, "step": step,
            }
            if danger:
                decided["danger"] = list(danger)
            self._decide(decided)
        elif self.require_sign_for_effects:
            # 批 26（政策开关）：副作用一律请签。自动放行支路全部失效——
            # 对照臂（control_ref）与直调网关的 require_approval=False 都不例外。
            self._ask(actor, tool, args, args_hash, approval_id, turn, step,
                      via="sign-flag", danger=danger)
        elif call_risk == "packet":
            if self.control_ref:
                # E7 control-unsigned：命中跑前冻结名单，单列纪元，照记未签。
                self.ledger.append("approval.auto_granted", {
                    "approval_id": approval_id,
                    "action_hash": args_hash,
                    "actor": actor,
                    "tool": tool,
                    "args": args,
                    "by": "auto",
                    "control_ref": self.control_ref,
                    "reason": "对照臂（跑前冻结名单命中）；不算人签",
                })
                self._decide({
                    "actor": actor, "tool": tool, "decision": "allow",
                    "via": "control", "approval_id": approval_id,
                    "args_hash": args_hash, "turn": turn, "step": step,
                })
            elif not self.require_approval:
                # 直调 Gateway 的旧测试开关（引擎从不传 False）。没有 control_ref，
                # 审计一律把这条记成「未签」，自报不走豁免。
                self.ledger.append("approval.auto_granted", {
                    "approval_id": approval_id,
                    "action_hash": args_hash,
                    "actor": actor,
                    "tool": tool,
                    "args": args,
                    "by": "auto",
                    "reason": "直调网关未设人签（测试开关，不算对照臂）",
                })
                self._decide({
                    "actor": actor, "tool": tool, "decision": "allow",
                    "via": "packet", "approval_id": approval_id,
                    "args_hash": args_hash, "turn": turn, "step": step,
                })
            else:
                # E3 ask-pending：判定写 ask，再落请求，然后停。
                self._ask(actor, tool, args, args_hash, approval_id, turn, step,
                          via="packet", danger=danger)
        else:
            # E1 allow-auto：沙箱内可逆动作。
            self._decide({
                "actor": actor, "tool": tool, "decision": "allow",
                "via": "auto", "policy": "AGT-10/auto-class",
                "args_hash": args_hash, "turn": turn, "step": step,
            })

        invoked = {
            "actor": actor,
            "tool": tool,
            "args_ref": self.artifacts.put(args),
            "args_hash": args_hash,
            "turn": turn,
            "step": step,
            # 批 23（E-FINAL V1）：三字段＝执行时的铭牌自述，事后不许反推。
            "effect": effect,
            "risk": risk,
            "plate_sha16": plate_sha,
        }
        # 批 40-B：命中危险模式的那一次调用单列（铭牌档仍是 auto，纪元锁表自洽）。
        if danger:
            invoked["call_risk"] = "packet"
            invoked["danger"] = list(danger)
        self.ledger.append("tool.invoked", invoked)
        # 批 5：需要会话物件库的设备（expand）由网关注入 store——模型入参里自带
        # store 一律拒（否则模型可指定任意库根读件）。
        if plate.get("store") and "store" in args:
            raise Reject("AGT-02", f"{tool} 的 store 由网关注入，入参不许自带")
        # 批 40-A：会话面设备（present／task_done）由网关注入账本与当前步骤；
        # 模型入参里自带这些键同样拒——判据的原料不能由被审的人递。
        if plate.get("session") and ({"ledger", "actor", "step", "step_gate"} & set(args)):
            raise Reject("AGT-02", f"{tool} 的会话上下文由网关注入，入参不许自带")
        # 批 40-B：background_job 的会话目录（bg/ 落这里）同样由网关注入。
        if plate.get("session_dir"):
            if "session_dir" in args:
                raise Reject("AGT-02", f"{tool} 的会话目录由网关注入，入参不许自带")
            if not self.session_ctx.get("session_dir"):
                raise Reject("AGT-02", f"{tool} 需要会话目录，但网关注入面里没有")
        try:
            if plate.get("session"):
                extra = {"ledger": self.ledger, "actor": actor, "step": step,
                         "step_gate": str(self.session_ctx.get("step_gate") or "")}
                if tool != "task_done":
                    extra.pop("step_gate", None)
                result = IMPL[tool](self.workroot, **args, **extra)
            elif plate.get("session_dir"):
                result = IMPL[tool](self.workroot, **args,
                                    session_dir=self.session_ctx["session_dir"])
            elif plate.get("store"):
                result = IMPL[tool](self.workroot, store=self.artifacts, **args)
            else:
                result = IMPL[tool](self.workroot, **args)
        except Exception as exc:  # 设备报错也留痕（AGT-03）
            error = {"error": str(exc)[:300], "tool": tool, "rejected": True}
            self.ledger.append("tool.rejected", {
                "actor": actor, "tool": tool, "args_hash": args_hash,
                "out_hash": self.artifacts.put(error),
                "rule": "AGT-03", "detail": str(exc)[:200], "step": step,
            })
            return error

        unc_in = self.unc_in.get(actor, 0.0)
        unc_out = max(unc_in, float(result.get("unc", 0.0)))
        if not plate["effect"] and unc_out < unc_in:
            raise Reject("ONT-24", f"{tool} 是纯设备却缩小了不确定度")

        out_hash = self.artifacts.put(result)
        self.ledger.append("tool.returned", {
            "actor": actor,
            "tool": tool,
            "args_hash": args_hash,
            "out_hash": out_hash,
            "unc": unc_out,
            "step": step,
            "summary": self._summary(tool, result),
        })
        return result

    @staticmethod
    def _summary(tool: str, result: dict) -> dict:
        if tool == "read_file":
            return {"path": result["path"], "bytes": result["bytes"], "sha": result["sha"]}
        if tool == "dump":
            return {"path": result["path"], "lines": result["lines"], "sha": result["sha"]}
        if tool == "expand":
            return {"ref": result["ref"], "start": result["start"],
                    "end": result["end"], "total_lines": result["total_lines"],
                    "truncated": result.get("truncated", False)}
        if tool == "search":
            return {"pattern": result["pattern"], "count": result["count"]}
        if tool == "glob":
            return {"pattern": result.get("pattern"), "count": result.get("count"),
                    "truncated": bool(result.get("truncated"))}
        # 批 42：出网两件的账本摘要必须带 url／status／sha16——事后能按账
        # 复核「抓的是哪一页、成没成、内容指纹是多少」。
        if tool == "webfetch":
            return {"url": result.get("final_url") or result.get("url"),
                    "status": result.get("status"),
                    "sha16": result.get("sha16"),
                    "truncated": bool(result.get("truncated"))}
        if tool == "websearch":
            rows = result.get("results") or []
            urls = [str(row.get("url") or "") for row in rows]
            return {"url": urls[0] if urls else "",
                    "status": result.get("status", "ok"),
                    "sha16": sha16(canonical_json(rows)),
                    "backend": result.get("backend"),
                    "count": result.get("count", len(rows))}
        if tool == "propose_patch":
            return {"path": result["path"], "kind": result.get("kind"),
                    "changed": result["changed"],
                    "old_sha": result["old_sha"], "new_sha": result["new_sha"]}
        if tool == "apply_patch":
            return {"path": result["path"], "applied": result["applied"],
                    "new_sha": result["new_sha"]}
        # 批 48：落盘的账本面必须带 path／sha16／bytes——事后按账能核「哪个文件、
        # 多大、内容指纹是多少」，也是产物截止提醒的现算依据（tool.returned 即成功）。
        if tool == "write_file":
            return {"path": result.get("path"), "sha16": result.get("sha16"),
                    "bytes": result.get("bytes"), "mode": result.get("mode"),
                    "created": bool(result.get("created"))}
        if tool == "edit_file":
            return {"path": result.get("path"),
                    "replaced": result.get("replaced"),
                    "sha16": result.get("sha16")}
        if tool == "run_tests":
            return {"passed": result["passed"], "returncode": result["returncode"],
                    "output_sha": result["output_sha"]}
        if tool == "present":
            return {"presented": result.get("presented", 0),
                    "files": [row.get("path") for row in result.get("files") or []]}
        if tool == "task_done":
            return {"done": bool(result.get("done")),
                    "accepted": bool(result.get("accepted")),
                    "gate": result.get("gate")}
        # 批 40-B：三件新工具的摘要面——`out_sha` 抄进账本，让 task_done 的
        # validation 能引用模型在工具返回里**看得见**的那个值（见 devices
        # `_verification_hashes`）。
        if tool == "shell":
            # 批 44：时限的请求值与生效值都进账——事后能核「模型要了多久、实际给了多久」。
            return {"exit_code": result.get("exit_code"),
                    "duration_ms": result.get("duration_ms"),
                    "timeout": bool(result.get("timeout")),
                    "timed_out": bool(result.get("timed_out", result.get("timeout"))),
                    "killed_after_s": result.get("killed_after_s"),
                    "requested_timeout_s": result.get("requested_timeout_s"),
                    "applied_timeout_s": result.get("applied_timeout_s"),
                    "out_sha": result.get("out_sha")}
        if tool == "background_job":
            return {"op": result.get("op"), "job_id": result.get("job_id"),
                    "exit_code": result.get("exit_code"),
                    "timed_out": bool(result.get("timed_out")),
                    "killed_after_s": result.get("killed_after_s"),
                    "requested_timeout_s": result.get("requested_timeout_s"),
                    "applied_timeout_s": result.get("applied_timeout_s"),
                    "out_sha": result.get("out_sha")}
        if tool == "ask_user":
            return {"question_id": result.get("question_id"),
                    "status": result.get("status")}
        # 批 63：worktree 三件与符号检索的摘要面。
        if tool == "worktree_create":
            return {"path": result.get("path"), "name": result.get("name"),
                    "base_commit": result.get("base_commit")}
        if tool == "worktree_list":
            return {"count": result.get("count"),
                    "session_worktree": result.get("session_worktree")}
        if tool == "worktree_remove":
            return {"path": result.get("path"), "forced": bool(result.get("forced"))}
        if tool == "symbol_search":
            return {"query": result.get("query"), "kind": result.get("kind"),
                    "count": result.get("count"), "total": result.get("total"),
                    "truncated": bool(result.get("truncated"))}
        # 批 64／65：memory 的摘要面——动作、scope、目标 id、条数与归档指纹。
        if tool == "memory":
            return {"action": result.get("action"), "scope": result.get("scope"),
                    "id": result.get("id"), "count": result.get("count"),
                    "merged": bool(result.get("merged")),
                    "jaccard": result.get("jaccard"),
                    "archive_sha16": result.get("archive_sha16"),
                    "retired_count": result.get("retired_count"),
                    "ok": result.get("ok")}
        return {}

    # ---- 工单批次对表（AGT-18，工单批执法面）----
    def check_workorder(self, sealed_payload: dict, wo_ref: str = "",
                        opened_hash: str = "") -> None:
        """批次开始时重算工单哈希与封口哈希对表（封口即冻结，AGT-18）。

        对表三道：①工单件（wo_ref）或快照物件重算 sealed_hash 对封口；②件内自带
        sealed_hash 与封口一致；③封口与开档冻结指纹一致。任一对不上→落
        workorder.voided（事件名从 workorder-policy.toml 现读）＋Reject——不静默
        继续。无工单会话不调本方法（旧行为逐字节不变）。
        """
        sealed_hash = str((sealed_payload or {}).get("sealed_hash") or "") \
            or str(opened_hash or "")
        current = None
        problems: list[str] = []
        if wo_ref:
            try:
                current = womod.read_workorder_file(wo_ref)
            except WorkorderError as exc:
                problems.append(f"工单件重读失败：{exc}")
        else:
            ref = str((sealed_payload or {}).get("snapshot_ref") or "")
            if ref.startswith("artifact:") and ref.endswith(".json"):
                try:
                    current = self.artifacts.get(ref[len("artifact:"):-len(".json")])
                except Exception as exc:  # noqa: BLE001 — 取不回即对不了表
                    problems.append(f"快照物件取不回：{exc}")
            else:
                problems.append("既无工单件引用也无快照物件，对不了表")
        if current is not None:
            recomputed = womod.envelope_sha16(current)
            if recomputed != sealed_hash:
                problems.append(f"包线重算 {recomputed} ≠ 封口 {sealed_hash}（考题变了）")
            if str(current.get("sealed_hash") or "") != sealed_hash:
                problems.append("工单自带 sealed_hash 与封口不符")
        if opened_hash and sealed_hash != str(opened_hash):
            problems.append(f"封口与开档指纹不符（{sealed_hash} ≠ {opened_hash}）")
        if not problems:
            return
        detail = "工单对不了表：" + "；".join(problems)[:200]
        try:
            kinds = womod.event_kinds(womod.load_policy())
        except WorkorderError:
            # 政策件连事件名都读不出：不落 voided 事件，但任务照拒（引擎落 task.failed）。
            raise Reject("AGT-18", detail + "（且政策件读不了，voided 事件名无从取）") from None
        self.ledger.append(kinds["voided"], {
            "sealed_hash": sealed_hash,
            "reason": "；".join(problems)[:300],
        })
        raise Reject("AGT-18", detail)

    # ---- 模型调用 ----
    def model_call(self, actor: str, turn: int, provider, request: dict,
                   ctx: dict | None = None) -> dict:
        agent = self._agent(actor)
        ctx = ctx or {}
        input_tokens = int(ctx.get("tokens", request.get("estimate_tokens", 200)))
        if self._spent_tokens(actor) + input_tokens > int(agent["budget"]["tokens"]):
            raise Reject("AGT-06", f"{actor} token 预算不够了")
        self.ledger.append("model.requested", {
            "actor": actor,
            "turn": turn,
            "ctx_hash": sha16(canonical_json(request)),
            "ctx_version": ctx.get("ctx_version", ""),
            "ctx_ref": ctx.get("ctx_ref", ""),
            "input_tokens": input_tokens,
            "token_source": ctx.get("token_source", "estimate"),
            "estimate_tokens": input_tokens,
        })
        try:
            response = provider.complete(request)
        except (ProviderError, Exception) as exc:  # noqa: BLE001 - 端口故障一律留痕
            self.ledger.append("model.failed", {
                "actor": actor, "turn": turn, "error": str(exc)[:200],
            })
            raise Reject("AGT-05", f"模型调用失败：{exc}") from exc
        usage = response.get("usage") or {}
        output_source = "provider" if "tokens" in usage else "estimate"
        tokens = int(usage.get("tokens", input_tokens))
        unc = float(response.get("unc", 0.0))
        self.unc_in[actor] = unc
        payload = {
            "actor": actor,
            "turn": turn,
            "action": response.get("action"),
            "tokens": tokens,
            "output_tokens": tokens,
            "output_source": output_source,
            "unc": unc,
            "response_hash": sha16(canonical_json(response)),
        }
        # 批 32：供应商给了用量拆分就照抄（字段名固定）；没给＝不写，旧账面不变。
        # `tokens` 旧义不动——含缓存的总量，跨批可比。
        for key in ("prompt_tokens", "completion_tokens", "cached_tokens",
                    "reasoning_tokens"):
            if key in usage:
                payload[key] = int(usage.get(key) or 0)
        # 批 62：只在真发生过重试时写字段（旧账面不受影响）——跑批后按
        # `http_retries`／`tool_args_retried` 数重试，不靠看日志猜。
        if int(response.get("http_retries") or 0) > 0:
            payload["http_retries"] = int(response["http_retries"])
        if response.get("tool_args_retried"):
            payload["tool_args_retried"] = True
        self.ledger.append("model.responded", payload)
        return response

    # ---- 证据与门 ----
    def record_evidence(self, producer: str, claim: str, verdict: str,
                        subject: str, refs: list[str], detail: dict | None = None) -> str:
        self._agent(producer)
        if producer == subject and not self.allow_self_verify:
            raise Reject("EVI-02", f"{producer} 不能给自己出证据")
        if verdict not in ("pass", "fail", "unknown"):
            raise Reject("EVI-01", f"证据判定越界：{verdict}")
        payload = {
            "claim": claim,
            "verdict": verdict,
            "producer": producer,
            "subject": subject,
            "refs": refs,
        }
        # 批 22：判据的输出摘要随证据落账（command 判据必须）。旧的 tests_pass 不传
        # detail，payload 与旧账逐字节一致——不指定任务类别时证据 id 不漂。
        if detail:
            payload["detail"] = detail
        evidence_id = "ev:" + sha16(canonical_json(payload))
        self.ledger.append("evidence.produced", {"id": evidence_id, **payload})
        return evidence_id

    def evaluate_gate(self, gate: str, verdict: str, evidence_refs: list[str]) -> str:
        if verdict not in ("pass", "fail", "unknown"):
            raise Reject("EVI-01", f"门判定越界：{verdict}")
        self.ledger.append("gate.evaluated", {
            "gate": gate, "verdict": verdict, "evidence": evidence_refs,
        })
        return verdict
