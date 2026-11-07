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
from .devices import IMPL, PLATES
from .providers import ProviderError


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
                 tool_defaults: dict[str, dict] | None = None):
        self.ledger = ledger
        self.artifacts = artifacts
        self.agents = agents
        self.workroot = Path(workroot)
        self.allow_self_verify = allow_self_verify
        self.require_approval = require_approval
        # 批 19：按工具名给的默认参数（如 run_tests/preflight 的 selector）。
        # 只补缺席的键，模型显式给的参数仍优先；入参与账本照常留痕。
        self.tool_defaults = {k: dict(v) for k, v in (tool_defaults or {}).items()}
        self.unc_in: dict[str, float] = {}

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
    def _granted_actions(self) -> set[str]:
        return {ev["payload"]["action_hash"] for ev in self.ledger.events
                if ev["type"] in ("approval.granted", "approval.auto_granted")}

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
    def invoke(self, actor: str, tool: str, args: dict, turn: int = 0,
               step: str = "") -> dict:
        agent = self._agent(actor)
        tool = self._plate(tool)
        plate = PLATES[tool]
        if tool not in agent["tools"]:
            raise Reject("AGT-02", f"{actor} 无权调用 {tool}（工牌上没写）")
        if self._count("tool.invoked", actor) >= int(agent["budget"]["calls"]):
            raise Reject("AGT-06", f"{actor} 调用次数超预算")

        defaults = self.tool_defaults.get(tool)
        if defaults:
            args = dict(args or {})
            for key, value in defaults.items():
                args.setdefault(key, value)

        args_hash = sha16(canonical_json({"tool": tool, "args": args}))
        if plate["risk"] == "packet" and args_hash not in self._granted_actions():
            if not self.require_approval:
                self.ledger.append("approval.auto_granted", {
                    "approval_id": "ap:" + args_hash[:12],
                    "action_hash": args_hash,
                    "actor": actor,
                    "tool": tool,
                    "args": args,
                    "by": "auto",
                    "reason": "本臂不设人签（对照实验）",
                })
            else:
                approval_id = "ap:" + args_hash[:12]
                if approval_id not in self._requested_ids():
                    self.ledger.append("approval.requested", {
                        "approval_id": approval_id,
                        "action_hash": args_hash,
                        "actor": actor,
                        "tool": tool,
                        "args": args,
                        "args_digest": sha16(canonical_json(args)),
                    })
                raise ApprovalRequired(approval_id, {
                    "approval_id": approval_id,
                    "action_hash": args_hash,
                    "actor": actor,
                    "tool": tool,
                    "args": args,
                })

        self.ledger.append("tool.invoked", {
            "actor": actor,
            "tool": tool,
            "args_ref": self.artifacts.put(args),
            "args_hash": args_hash,
            "turn": turn,
            "step": step,
        })
        # 批 5：需要会话物件库的设备（expand）由网关注入 store——模型入参里自带
        # store 一律拒（否则模型可指定任意库根读件）。
        if plate.get("store") and "store" in args:
            raise Reject("AGT-02", f"{tool} 的 store 由网关注入，入参不许自带")
        try:
            if plate.get("store"):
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
        if tool == "propose_patch":
            return {"path": result["path"], "kind": result.get("kind"),
                    "changed": result["changed"],
                    "old_sha": result["old_sha"], "new_sha": result["new_sha"]}
        if tool == "apply_patch":
            return {"path": result["path"], "applied": result["applied"],
                    "new_sha": result["new_sha"]}
        if tool == "run_tests":
            return {"passed": result["passed"], "returncode": result["returncode"],
                    "output_sha": result["output_sha"]}
        return {}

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
