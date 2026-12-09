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

import json
import posixpath
import re
import socket
import urllib.error

from pathlib import Path

from .canon import canonical_json, sha16

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402

_REPO_ROOT = boot.repo_root(Path(__file__))
from .devices import IMPL, PLATES, risk_hits
from .providers import ProviderError, provider_accepts_events
from . import guard as guardmod
from . import concurrency
from . import workorder as womod
from .approval_auth import (AuthError, load_keyring, pending_binding,
                             replay_guard, verify_auth)
from .workorder import WorkorderError

#: 意图接入 B3（R3-FINAL 批 4）：外部调用计费的**上限档**（单次／每会话）。
#:
#: 2026-11-25 用户裁定——**缺省 0＝该档不设**（「我们不能做默认的配置，必须是默认
#: 是 0，就是不限制」）：引擎不替用户定钱数。用户要设上限，在工牌的
#: `budget.external_call_tokens`／`budget.external_session_tokens` 上显式写正数
#: （写 0＝该档不设）。
#: 沿革：此前缺省 150k／270k（观测值，uncalibrated；单次上限是硬拒——单笔超预算
#: 不进账，先拒再记拒；每会话上限只标 `over_bound`，不判死）。那正是「引擎替用户
#: 定钱数」，撤。
DEFAULT_EXTERNAL_CALL_TOKENS = 0
DEFAULT_EXTERNAL_SESSION_TOKENS = 0

#: 预算口径批（实付制，2026-11-15）：估算超线的投递标记——照 engine 的
#: wrapup_nudge／retry_kick 先例挂在既有 `model.requested` 载荷上（「已投」唯一
#: 靠账本判，不设内存状态），**不新增事件型**（EXEC2 闭集不许扩）。
BUDGET_ESTIMATE_OVER_MARK = "budget_estimate_over"

# ---------------------------------------------------------------------------
# 选笔执法（写饥饿家族批④，2026-11-18）：提案反复 0 命中 → 摘笔。
#
# 实证出处：sphinx-8474 摘笔实验（bench-probe8474 会话 s31d4bd882c）——writer
# 工牌摘掉 propose_patch 后一发过、笔迹健康；带 propose_patch 时三场轨迹逐
# 字节复刻（两局脑补提案空补丁）。病根是机械事实：提案的 old 片段两次都没
# 有逐字命中文件（设备原话「old 片段出现 0 次」），而这条拒因在**送达面上**
# 曾经被投影白名单洗掉（模型从没见过自己为什么被拒）。
#
# 修法＝机械摘笔：判据全是账本事实（tool.rejected 的 detail），零任务知识；
# 摘掉的只有 propose_patch 一支笔——edit_file／write_file 照旧（表达力不损失）。
# 引擎（装上下文）与网关（执法）从**同一份账本事实**各算一遍——两册同源。
# ---------------------------------------------------------------------------
#: 被摘的笔（只这一支）。
PEN_RESTRICT_TOOL = "propose_patch"
#: 投递标记（照 stall_nudge 先例挂在既有 `model.requested` 载荷上，不新增事件型）。
PEN_RESTRICT_MARK = "pen_restricted"
#: 触发阈值：同一 actor 的 0 命中拒收次数 ≥ 该值即摘笔。
PEN_RESTRICT_THRESHOLD = 2
#: 0 命中的机械标记：设备原话「old 片段出现 0 次」。数字前缀不算命中
#: （「出现 10 次」是多命中，不是 0 命中——多命中不进这个计数）。
_ZERO_HIT_RE = re.compile(r"(?<![0-9])0\s*次")


def zero_hit_propose_rejections(events, actor: str) -> int:
    """本会话内该 actor 的 propose_patch **0 命中**拒收次数（账本现算）。

    只认三件事同时成立的事件：`tool.rejected`／`tool == propose_patch`／
    `detail` 含「0 次」（零命中）。其余工具的拒收、多命中拒收（「出现 2 次」）、
    edit_file 的拒收——一律不计（判据零任务知识：只看账上写了什么）。
    """
    count = 0
    for ev in events or []:
        if str(ev.get("type") or "") != "tool.rejected":
            continue
        payload = ev.get("payload") or {}
        if str(payload.get("actor") or "") != str(actor):
            continue
        if str(payload.get("tool") or "") != PEN_RESTRICT_TOOL:
            continue
        if not _ZERO_HIT_RE.search(str(payload.get("detail") or "")):
            continue
        count += 1
    return count


def restricted_tools(events, actor: str) -> set:
    """该 actor 本会话被摘掉的工具名集合（账本现算，零任务知识）。

    摘笔是**会话级、不可逆**的：一旦够阈值，此后每一轮都收着——引擎按本集合
    缩小给模型的工具清单，网关按同一事实拒其调用（两册同源，同一判定函数）。
    """
    if zero_hit_propose_rejections(events, actor) >= PEN_RESTRICT_THRESHOLD:
        return {PEN_RESTRICT_TOOL}
    return set()


def _probe_channel_tools() -> frozenset:
    """探针通道面授予的两支笔（批81）——现读探活册 [probe_channel] 段。

    **通道面授权**（不是能力面授权）：探针是**检验面**的工具，不是任务能力的
    工具——任何能力面在通道启用时都能用这两支笔（模型的「自己写个探针验证
    理解」是**通用**能力，不是某个岗位的专属）。

    为什么不进能力面工具清单：改能力面册子会改**旧臂**（ctx=False）的请求字节
    （工具清单进请求）⇒ 破冻结基线（批80 教训：零新增红比新增能力贵）。通道面
    不动册子，授权判据住法册（现读，码里零字面量）。

    段缺／读不出 ⇒ 空集＝**通道休眠**（两支笔不在册，调用即拒）。
    """
    try:
        from . import liveness  # noqa: PLC0415——惰性 import（避免环依赖）
        write_tool, run_tool = liveness.probe_tools()
    except Exception:                                   # noqa: BLE001——读不出＝休眠
        return frozenset()
    names = {n for n in (write_tool, run_tool) if n}
    return frozenset(names)


def _starve_channel_tools(events, actor: str) -> frozenset:
    """断粮**取回通道**面授予（批86）——现读账＋探活册 [directive_persist] 段。

    **通道面授权**（照批81 探针通道同款）：冷面指针写着「可取回：artifact:…」，
    模型就得真的取得回——断粮在开时，法册 ``retrieval_tools`` 里的笔（expand）
    对该 actor 放行（工牌上没写也不拒）。**断粮在开**的判据＝账本机械事实：该
    actor 最近一次 model.requested 的投递标记（DIRECTIVE_MARK）里**探查相指令
    在场**（explore_overdue——与引擎断粮判据同一份事实，两册同源）。

    为什么不进能力面工具清单：改能力面册子会改**旧臂**（ctx=False）的请求字节
    ⇒ 破冻结基线（批80 教训）。解除＝下一轮请求不再带探查相指令 ⇒ 通道自然
    收回（账本判，不设内存状态）。

    段缺／读不出／断粮不在开 ⇒ 空集＝**通道休眠**（调用即拒，照旧）。
    """
    try:
        from . import liveness  # noqa: PLC0415——惰性 import（避免环依赖）
        from .directive import DIRECTIVE_MARK, EXPLORE_OVERDUE  # noqa: PLC0415
        persist = liveness.directive_persist()
        if not persist or not persist.get("enabled"):
            return frozenset()
        active = False
        for ev in reversed(events or []):
            if str(ev.get("type") or "") != "model.requested":
                continue
            payload = ev.get("payload") or {}
            if str(payload.get("actor") or "") != actor:
                continue
            marks = payload.get(DIRECTIVE_MARK)
            active = (isinstance(marks, dict)
                      and EXPLORE_OVERDUE in marks)
            break                       # 只看最近一次请求（解除即收回）
        if not active:
            return frozenset()
        names = {str(n) for n in (persist.get("retrieval_tools") or ()) if str(n)}
        return frozenset(names)
    except Exception:                                   # noqa: BLE001——读不出＝休眠
        return frozenset()


def external_bounds(agent: dict) -> dict:
    """工牌上的外部调用上限：**0＝该档不设**（2026-11-25 用户裁定）。

    缺字段／坏值（非整数、负数）一律回落缺省（缺省本身也是 0＝不设）——不让坏
    数据卡死，也不替用户定钱数。用户要设上限：在工牌上显式写正数。
    """
    budget = (agent or {}).get("budget") or {}

    def _tier(key: str, fallback: int) -> int:
        try:
            value = int(budget.get(key, fallback))
        except (TypeError, ValueError):
            return fallback
        if value < 0:
            return fallback
        return value

    return {"single_call": _tier("external_call_tokens", DEFAULT_EXTERNAL_CALL_TOKENS),
            "session": _tier("external_session_tokens", DEFAULT_EXTERNAL_SESSION_TOKENS),
            "calibration": "observed/uncalibrated"}


def _provider_failure_code(exc: BaseException) -> str:
    """模型调用失败的**失败类**（AGT-05 发射点现判，按异常型别、不按错误文本）。

    HTTP 错（含 429／5xx）→ network；读/连接超时 → timeout；其余 OSError → env。
    闭集住 core/law/context-kinds.toml [reason_codes]——这里只写**值**，
    闭集本身由数据件说了算（代码不自建闭集）。
    """
    if isinstance(exc, urllib.error.HTTPError):
        return "network"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "timeout"
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return "timeout"
        return "network"
    if isinstance(exc, OSError):
        return "env"
    return "network"


class Reject(Exception):
    """拒（带规则号＋人读细节）。

    冷热面一批：`reason_code` ＝机器判的**失败类**（七值闭集住
    core/law/context-kinds.toml [reason_codes]）。各拒点写**代码字面量**，
    闭集由数据件说了算——代码不自建闭集。`rule` 字段保留原值不删（旁证）。
    """

    def __init__(self, rule: str, detail: str, reason_code: str | None = None):
        self.rule, self.detail = rule, detail
        self.reason_code = reason_code
        super().__init__(f"[{rule}] {detail}")


class ApprovalRequired(Exception):
    def __init__(self, approval_id: str, request: dict):
        self.approval_id = approval_id
        self.request = request
        super().__init__(f"待审批 {approval_id}")


def invoke_device_limited(func, workroot: Path, args: dict, **extra) -> dict:
    """AGT-45：网关设备执行统一占施工位；槽满即拒，不排队不静默超限。"""
    with concurrency.slot("gateway", _REPO_ROOT):
        return func(workroot, **args, **extra)


class Gateway:
    def __init__(self, ledger, artifacts, agents: dict[str, dict], workroot: Path,
                 allow_self_verify: bool = False, require_approval: bool = True,
                 tool_defaults: dict[str, dict] | None = None,
                 control_ref: str = "",
                 require_sign_for_effects: bool = False,
                 session_ctx: dict | None = None,
                 approval_keys: str | Path | None = None,
                 broker=None, capability: str = ""):
        self.ledger = ledger
        self.artifacts = artifacts
        self.agents = agents
        self.workroot = Path(workroot)
        # P0-3（钥匙托管）：broker＝宿主侧钥匙面（持钥匙原文）；capability＝代理侧
        # 短期调用资格（令牌，不含钥匙）。代理进程只拿后者。
        self.broker = broker
        self.capability = str(capability or "")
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
        # 批一（守卫批）：守卫懒装一次（词典漂了＝拒载＝这台设备不干活）。
        self._guard_obj = None
        # P0-1（审批认证）：密钥环位置（授权根；仓外不入 git）。显式路径优先，
        # 其余现读环境变量／默认位置——验证时现读，缺件＝空册＝谁签都不算。
        self.approval_keys = approval_keys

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

    # ---- 守卫批一：双岗（出网内容闸＋毁灭闸）----
    def _guard(self):
        """守卫（懒装一次）。词典／锁表漂了＝拒载＝这台设备不干活（fail-closed）。"""
        if self._guard_obj is None:
            try:
                self._guard_obj = guardmod.load(
                    live_keys=guardmod.live_keys_from_providers())
            except guardmod.GuardError as exc:
                self._guard_or_raise(exc)
        return self._guard_obj

    def _guard_or_raise(self, exc: Exception) -> None:
        """守卫装载失败的落点：拒（fail-closed，不降级放行）。"""
        raise Reject("GUARD-00", f"守卫装载失败（词典漂了＝拒载）：{exc}", reason_code="env") from None

    def _guard_batch_policy(self) -> dict:
        """批签剂量阀口径（政策件 [batch] 段）。"""
        try:
            return guardmod.batch_policy()
        except guardmod.GuardError as exc:
            self._guard_or_raise(exc)
            return {}

    def _guard_blocked(self, kind: str, rule_id: str, length: int) -> None:
        """绊线：guard.blocked 细节事件——只规则号与长度档，**绝不落原文与对象哈希**。"""
        g = self._guard()
        event = dict((g.policy or {}).get("event") or {})
        labels = dict(event.get("kind_labels") or {})
        name = str(event.get("name") or "")
        self.ledger.append(name, {
            "kind": str(labels.get(kind) or kind),
            "rule_id": str(rule_id),
            "len_bucket": g.len_bucket(int(length)),
        })

    def issue_capability(self, actor: str, scope: str,
                         ttl_seconds: int | None = None):
        """签发短期调用资格（代理侧只拿令牌，不拿钥匙原文）。broker 不在场＝拒。"""
        if self.broker is None:
            raise Reject("KEY-01", "钥匙 broker 不在场——不发资格（fail-closed）",
                         reason_code="env")
        return self.broker.issue(actor, scope, ttl_seconds)

    def provider_key(self, scope: str) -> str:
        """provider 调用取钥：**只走 broker**（凭短期资格换钥匙原文）。

        fail-closed：broker 不在场、资格过期／撤销／范围不符——一律拒；
        **没有回退 env 直取、没有回退裸读**（回退＝钥匙又落到代理侧）。
        """
        if self.broker is None:
            raise Reject("KEY-01", "钥匙 broker 不在场——拒绝 provider 调用（不回退裸读）",
                         reason_code="env")
        try:
            return self.broker.resolve(self.capability, scope)
        except Exception as exc:  # broker 侧一切异常＝资格无效＝拒
            raise Reject("KEY-02", f"调用资格无效（{exc}）——拒绝 provider 调用",
                         reason_code="env") from None

    def _guard_secrets(self, tool: str, args: dict) -> dict:
        """秘密闸（出网内容闸）：出网面上的秘密 → **就地改写**成占位符后放行。

        命中片段不出网；原件留本地（args 落物件库的是改写后的）；账上只落规则号与长度档。
        拒面（on_hit="reject"，读侧私密路径面）不走改写——改写后放行＝漏，由
        `_guard_read_paths` 整次拒。
        """
        g = self._guard()
        for surf in g.tool_surfaces(tool, args):
            if str(surf.get("on_hit") or "") == "reject":
                continue
            field = surf["field"]
            if field not in args:
                continue
            value = args.get(field)
            if isinstance(value, (dict, list)):
                text = canonical_json(value)
            elif value is None:
                continue
            else:
                text = str(value)
            if not text:
                continue
            hits = g.scan(surf["surface"], text)
            if not hits:
                continue
            redacted = g.redact(text, hits)
            if isinstance(value, (dict, list)):
                try:
                    args[field] = json.loads(redacted)
                except json.JSONDecodeError:
                    continue
            else:
                args[field] = redacted
            for hit in hits:
                self._guard_blocked("secret", str(hit["rule_id"]), int(hit["length"]))
        return args

    def _read_path_candidates(self, value: str) -> list[str]:
        """读侧路径的候选形态：原文／**归一化**／**解链后的真实落点**。

        归一化必须发生在判私密**之前**——否则同一落点有多种写法就都能绕过：
          · `.sih/./keys.toml`、`.sih//keys.toml` → 归一化后＝`.sih/keys.toml`；
          · 指向真身的**软链别名**（`alias.toml` → `.sih/keys.toml`）→ 解链后现真身。
        三个形态都扫一遍：任一命中＝拒（私密的是**落点**，不是写法）。
        """
        out: list[str] = []
        raw = str(value or "")
        if raw:
            out.append(raw)
            try:
                norm = posixpath.normpath(raw)
            except (TypeError, ValueError):
                norm = raw
            if norm and norm not in out:
                out.append(norm)
        if raw:
            try:
                real = str((Path(self.workroot) / raw).resolve())
                if real not in out:
                    out.append(real)
            except (OSError, ValueError, RuntimeError):
                pass
        return out

    def _guard_read_paths(self, actor: str, tool: str, args: dict, *,
                          turn=None, step=None) -> dict | None:
        """读侧私密路径闸（P0-3）：读侧工具的路径参数命中私密路径＝**拒**。

        拒＝整次调用不执行：既不读文件，也不把路径写进账或物件库（私密路径本身
        即机密——泄露路径等于泄露）。账上只落规则号与长度档（铁律五）。

        fail-closed 两条：
          ① 法源侧登记了读侧面但**路径级规则不在场**＝判据缺段＝拒（不放行）；
          ② 守卫装载失败＝拒（`_guard_or_raise`）。
        """
        g = self._guard()
        for surf in g.tool_surfaces(tool, args):
            if str(surf.get("on_hit") or "") != "reject":
                continue
            field = surf["field"]
            if field not in args:
                continue
            text = str(args.get(field) or "")
            if not text.strip():
                continue
            if not g.secret_rules(surf["surface"]):
                return self._reject_private(actor, tool, args, turn, step,
                                            "GUARD-00", 0,
                                            "判据缺段（读侧私密路径规则不在场）")
            hits = []
            for candidate in self._read_path_candidates(text):
                hits = g.scan(surf["surface"], candidate)
                if hits:
                    break
            if not hits:
                hits = self._container_hits(g, text)
            if not hits:
                continue
            rule_id = str(hits[0]["rule_id"])
            length = int(hits[0]["length"])
            bucket = g.len_bucket(length)
            return self._reject_private(actor, tool, args, turn, step, rule_id,
                                        length, f"私密路径拒绝（规则 {rule_id}／档 {bucket}）")
        return None

    def _container_hits(self, g, text: str) -> list[dict]:
        """容器命中：候选路径是某私密件的**父目录**——读它就等于读得到那个件。

        判据住法源侧（guard-secrets.toml 的 seat-path 规则声明 `match`；
        代码只求值：不写规则号、不写私密路径清单）。
        """
        rule = g.seat_path_rule()
        if str(rule.get("match") or "") != "path-or-container":
            return []
        rule_id = str(rule.get("id") or "")
        if not rule_id:
            return []
        out: list[dict] = []
        for private in g.seat_paths():
            parent = posixpath.dirname(str(private or ""))
            if not parent or parent == ".":
                continue
            for candidate in self._read_path_candidates(text):
                c = posixpath.normpath(candidate)
                if c == parent or c.endswith("/" + parent):
                    length = len(c)
                    out.append({"rule_id": rule_id, "kind": "seat-path", "start": 0,
                                "end": length, "length": length,
                                "len_bucket": g.len_bucket(length)})
                    break
        return out

    def _reject_private(self, actor: str, tool: str, args: dict, turn, step,
                        rule_id: str, length: int, detail: str) -> dict:
        """拒回执：只落规则号与长度档（**不落路径原文、不落 args 物件**）。"""
        g = self._guard()
        bucket = g.len_bucket(int(length)) if length else ""
        error = {"error": detail, "tool": tool, "rejected": True,
                 "rule": str(rule_id), "len_bucket": bucket}
        if length:
            self._guard_blocked("secret", str(rule_id), int(length))
        self.ledger.append("tool.rejected", {
            "actor": actor, "tool": tool,
            "args_hash": sha16(canonical_json({"tool": tool, "args": args})),
            "out_hash": self.artifacts.put(error),
            "rule": str(rule_id), "detail": detail[:200],
            "turn": turn, "step": step,
        })
        return error

    def _guard_artifact(self, result, *, actor: str = "", tool: str = "",
                        turn=None, step=None):
        """物件库面闸（P0-3）：工具结果落库前扫——命中就地改写（原文不进库，只留占位符）。

        判据面住法源侧（`tool_result` 伪工具面／out="artifact"）；本段只求值。
        递归扫字符串叶子（结果体、嵌套字典、字符串列表），命中片段换成占位符——
        **含路径名**（seat-path 面：结果里带私密路径名＝泄露路径本身）。

        fail-closed：物件库扫描面缺段（或其规则不在场）＝**不许落未脱敏结果**
        ——判据缺件时拒（GUARD-00），不静默放行原样落库。
        """
        g = self._guard()
        surfaces = [s for s in g.tool_surfaces("tool_result", {})
                    if str(s.get("on_hit") or "") == "redact"]
        if not surfaces:
            raise self._artifact_missing(actor, tool, turn, step,
                                         "物件库扫描面缺段（判据缺件＝fail-closed）")
        for surf in surfaces:
            if not g.secret_rules(surf["surface"]):
                raise self._artifact_missing(actor, tool, turn, step,
                                             "物件库扫描规则缺段（fail-closed）")

        def scrub(value):
            if isinstance(value, str):
                out = value
                for surf in surfaces:
                    hits = g.scan(surf["surface"], out)
                    if not hits:
                        continue
                    out = g.redact(out, hits)
                    for hit in hits:
                        self._guard_blocked("secret", str(hit["rule_id"]),
                                            int(hit["length"]))
                return out
            if isinstance(value, dict):
                return {k: scrub(v) for k, v in value.items()}
            if isinstance(value, list):
                return [scrub(v) for v in value]
            return value

        return scrub(result)

    def _artifact_missing(self, actor: str, tool: str, turn, step,
                          detail: str) -> Reject:
        """物件库扫描面缺段＝拒（落一条 tool.rejected；不带结果原文）。"""
        error = {"error": detail, "tool": tool, "rejected": True,
                 "rule": "GUARD-00", "len_bucket": ""}
        self.ledger.append("tool.rejected", {
            "actor": actor, "tool": tool,
            "args_hash": "",
            "out_hash": self.artifacts.put(error),
            "rule": "GUARD-00", "detail": detail[:200],
            "turn": turn, "step": step,
        })
        return Reject("GUARD-00", detail, reason_code="env")

    def _guard_outbound(self, request: dict) -> dict:
        """模型出站体的秘密闸：命中就地改写后放行（供应商收到的是改写后的请求）。"""
        g = self._guard()
        for surf in g.tool_surfaces("model_call", {}):
            text = canonical_json(request)
            hits = g.scan(surf["surface"], text)
            if not hits:
                return request
            redacted = g.redact(text, hits)
            try:
                out = json.loads(redacted)
            except json.JSONDecodeError:
                return request
            for hit in hits:
                self._guard_blocked("secret", str(hit["rule_id"]), int(hit["length"]))
            return out
        return request

    # ---- 身份与预算 ----
    def _agent(self, actor: str) -> dict:
        agent = self.agents.get(actor)
        if agent is None:
            raise Reject("AGT-01", f"代理 {actor} 没有章程，不许开工", reason_code="env")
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
        raise Reject("AGT-02", f"工具 {tool} 不在铭牌册", reason_code="env")

    def _count(self, event_type: str, actor: str) -> int:
        return sum(1 for ev in self.ledger.events
                   if ev["type"] == event_type and ev["payload"].get("actor") == actor)

    def _spent_tokens(self, actor: str) -> int:
        """花费＝**账面实付**逐轮相加，从账本现算不许自报（AGT-14／CTX-10）。

        预算口径批（实付制，2026-11-15，用户裁定原话「一本账（实付制，估算只预警
        不判死）」已裁同意；「逐轮实付相加」口径立法）：只加实付两型——
        `model.responded`（每轮账面 usage：input＋output，一轮记一次）与
        `external.called`（实付锚）。`model.requested` 的 input_tokens 是**估算**
        （装配面报的、含全部历史——逐轮相加＝O(n²) 滚雪球，30 万实付能被 120 万
        估算线掐死，真跑冒烟 s9f68ad1c22 实证），只进预警读数（见
        `_estimated_tokens`），**绝不判死**。
        B3：外部调用与模型调用**同一本账**——工牌 token 预算是总闸，不按来源
        分两套。
        """
        spend = 0
        for ev in self.ledger.events:
            p = ev["payload"]
            if p.get("actor") != actor:
                continue
            if ev["type"] == "model.responded":
                spend += int(p.get("tokens", 0))
            elif ev["type"] == "external.called":
                # 只认 `called`（实付）；`requested` 是调前上界，不入账。
                spend += int(p.get("tokens", 0))
        return spend

    def _estimated_tokens(self, actor: str) -> int:
        """估算读数（**只预警不判死**）：该 actor 全部 `model.requested` 的
        input_tokens 相加——含全部历史估算（滚雪球面）。消费点只有预警面
        （`model_call` 的 budget_estimate_over 读数），判死面不碰它。"""
        return sum(int(ev["payload"].get("input_tokens", 0))
                   for ev in self.ledger.events
                   if ev["type"] == "model.requested"
                   and ev["payload"].get("actor") == actor)

    def _external_spent(self, actor: str) -> int:
        """本会话该 actor 已花的外部调用 token（只从 `external.called` 现算）。"""
        return sum(int(ev["payload"].get("tokens", 0)) for ev in self.ledger.events
                   if ev["type"] == "external.called"
                   and ev["payload"].get("actor") == actor)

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

    def grant(self, approval_id: str, by: str, reason: str,
              auth: dict | None = None) -> dict:
        if not by.strip():
            raise Reject("AGT-10", "审批必须记名", reason_code="judge")
        if by.strip().lower() == "auto":
            # P0-1：自动放行永不冒充人签——它走 `approval.auto_granted`（control
            # 分账），不许从人签通道进来。
            raise Reject("AGT-10", "自动放行不许走人签通道（by=auto 归 control 分账）",
                         reason_code="judge")
        self._check_fatigue(1, reason)
        return self._grant_one(approval_id, by, reason, auth)

    def _verify_auth(self, approval_id: str, by: str,
                     auth: dict | None) -> dict:
        """P0-1 执行前闸：验认证回执。**不过即拒，且不落任何事件。**

        绑定三样（防跨动作／跨会话冒用）＋回执一次性（防重放）。
        """
        if auth is None:
            raise Reject("AGT-10",
                         "审批必须带可验证认证（auth）——自称人名不算批准",
                         reason_code="judge")
        if not isinstance(auth, dict) or not auth:
            raise Reject("AGT-10", "认证件为空——自称人名不算批准",
                         reason_code="judge")
        try:
            binding = pending_binding(self.ledger, approval_id)
        except AuthError as exc:
            raise Reject("AGT-10", f"认证不过：{exc}", reason_code="judge") from exc
        try:
            ring = load_keyring(self.approval_keys)
        except AuthError as exc:
            raise Reject("AGT-10", f"审批认证不过：{exc}", reason_code="judge") from exc
        ok, why = verify_auth(auth, approval_id=approval_id,
                              action_hash=binding["action_hash"],
                              nonce=binding["nonce"], by=by, keyring=ring)
        if not ok:
            raise Reject("AGT-10", f"审批认证不过：{why}", reason_code="judge")
        ok, why = replay_guard(self.ledger, auth)
        if not ok:
            raise Reject("AGT-10", f"审批认证不过：{why}", reason_code="judge")
        return binding

    def _grant_one(self, approval_id: str, by: str, reason: str,
                   auth: dict | None = None) -> dict:
        """人签一件（不含疲劳检查——批签按整批算一次）。"""
        binding = self._verify_auth(approval_id, by, auth)
        pending = {p["approval_id"]: p for p in self.pending_approvals()}
        req = pending.get(approval_id)
        if req is None:
            raise Reject("AGT-10", f"没有待批事项：{approval_id}", reason_code="judge")
        return self.ledger.append("approval.granted", {
            "approval_id": approval_id,
            "action_hash": req["action_hash"],
            "by": by,
            "reason": reason,
            "auth": dict(auth),
        })

    def _signed_count(self) -> int:
        """同会话累计人签数（疲劳计数——从账上现算，不自报）。"""
        return sum(1 for ev in self.ledger.events if ev["type"] == "approval.granted")

    def _check_fatigue(self, count: int, reason: str) -> None:
        """审批疲劳：同会话人签越阈值＝升级确认形态（放行须填理由）。

        口径住政策件 [batch] 段（fatigue_threshold／reason_required），代码零闭集字面量。
        """
        policy = self._guard_batch_policy()
        try:
            threshold = int(policy.get("fatigue_threshold") or 0)
        except (TypeError, ValueError):
            threshold = 0
        if not threshold or not policy.get("reason_required"):
            return
        signed = self._signed_count()
        if signed + int(count) <= threshold:
            return
        if str(reason).strip():
            return
        raise Reject("AGT-10",
                     f"同会话已签 {signed} 次（阈值 {threshold}）——须填理由才放行"
                     "（升级确认形态）", reason_code="judge")

    @staticmethod
    def _auth_map(ids: list[str], auth) -> dict[str, dict]:
        """批签的认证映射：{approval_id: auth} 或与 ids 同序的列表。

        缺件＝留空＝那一件在 `_grant_one` 里被拒（fail-closed，不静默放行）。
        """
        if isinstance(auth, dict):
            return {str(k): v for k, v in auth.items()}
        if isinstance(auth, (list, tuple)):
            return {str(i): a for i, a in zip(ids, auth)}
        return {}

    def grant_batch(self, approval_ids: list[str], by: str, reason: str,
                    auth: dict | None = None) -> dict:
        """批签：一批多件人签（上限住政策件 [batch] 段；账上一批一 args 哈希清单）。

        VERDICT 击 9：批签带上限（不给无限大的一批）＋疲劳计数入账＋越阈值须填理由。
        P0-1：每件各带各的认证（绑定 approval_id＋action_hash，一件一枚回执）。
        """
        if not by.strip():
            raise Reject("AGT-10", "审批必须记名", reason_code="judge")
        if by.strip().lower() == "auto":
            raise Reject("AGT-10", "自动放行不许走人签通道（by=auto 归 control 分账）",
                         reason_code="judge")
        ids = [str(a) for a in (approval_ids or [])]
        if not ids:
            raise Reject("AGT-10", "批签空批（没有待批事项）")
        auth_map = self._auth_map(ids, auth)
        policy = self._guard_batch_policy()
        try:
            max_size = int(policy.get("max_size") or 0)
        except (TypeError, ValueError):
            max_size = 0
        if max_size and len(ids) > max_size:
            raise Reject("AGT-10",
                         f"批签超上限（{len(ids)} 件 > {max_size} 件）——拆批再签",
                         "judge")
        # 疲劳按整批算一次（不签一半留一半）。
        self._check_fatigue(len(ids), reason)
        granted = [self._grant_one(a, by, reason, auth_map.get(a)) for a in ids]
        hashes = [str((ev.get("payload") or {}).get("action_hash") or "")
                  for ev in granted]
        batch_id = "gb:" + sha16(canonical_json(hashes))
        self.ledger.append("approval.batch_granted", {
            "batch_id": batch_id,
            "by": by,
            "reason": str(reason)[:200],
            "size": len(ids),
            "action_hashes": hashes,
        })
        return {"batch_id": batch_id, "size": len(ids), "action_hashes": hashes}

    # ---- 工具调用 ----
    # ctx-first 实验批（experimental/ctx-loop，件五）：只读防线开关（类级缺省
    # 假＝chat 模式无防线；引擎按计划件的 ctx_first 开关在实例上覆盖）。
    ctx_first = False
    _protected_cache: list[str] | None = None

    # ---- ctx-first 只读防线（件五）：验收被测物路径集对模型写工具拒 ----
    @staticmethod
    def _norm_path(path: str) -> str:
        """路径规范形（机械）：统一斜杠、去开头的 ./、去尾斜杠。"""
        text = str(path or "").strip().replace("\\", "/")
        while text.startswith("./"):
            text = text[2:]
        return text.rstrip("/")

    @classmethod
    def _paths_in_cmd(cls, cmd: str) -> list[str]:
        """命令里的路径形记号（机械抽取：带 "/" 的记号；选项与裸名不算）。"""
        out: list[str] = []
        for token in re.findall(r"[^\s'\"`;|&()<>]+", str(cmd or "")):
            token = token.strip().rstrip(",:;")
            if not token or token.startswith("-"):
                continue
            if "/" not in token:
                continue
            out.append(cls._norm_path(token))
        return out

    @staticmethod
    def _path_hits(target: str, protected: str) -> bool:
        """写目标是否落在被测物路径集内（相等／互为目录包含）。"""
        if not target or not protected:
            return False
        return (target == protected
                or target.startswith(protected + "/")
                or protected.startswith(target + "/"))

    @staticmethod
    def _protected_paths_of(ledger) -> list[str]:
        """被测物路径集＝工单包线 accept_cmds 里的路径（现读账上 sealed 事件）。

        换皮补丁不改变被测物路径集（沿 B16 口径：路径集只由包线推导）。
        """
        try:
            sealed = womod.event_kinds(womod.load_policy()).get("sealed") or ""
        except WorkorderError:
            return []
        out: list[str] = []
        for ev in getattr(ledger, "events", []) or []:
            if str(ev.get("type") or "") != sealed:
                continue
            payload = ev.get("payload") or {}
            for row in payload.get("accept_cmds") or []:
                cmd = str(row.get("cmd") or "") if isinstance(row, dict) else ""
                out.extend(Gateway._paths_in_cmd(cmd))
        return sorted({p for p in out if p})

    def _protected_paths(self) -> list[str]:
        """被测物路径集（缓存一次；账是 append-only，封口后不变）。"""
        if self._protected_cache is None:
            self._protected_cache = self._protected_paths_of(self.ledger)
        return self._protected_cache

    def _protected_write_hit(self, tool: str, args: dict) -> str:
        """这次写请求是否打在验收被测物上（打中＝返回命中的路径，否则空串）。"""
        protected = self._protected_paths()
        if not protected:
            return ""
        targets: list[str] = []
        if tool in ("write_file", "edit_file", "apply_patch"):
            targets.append(self._norm_path(args.get("path") or ""))
        elif tool in ("shell", "background_job"):
            targets.extend(self._paths_in_cmd(args.get("cmd") or ""))
        for target in targets:
            for prot in protected:
                if self._path_hits(target, prot):
                    return target or prot
        return ""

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
             via: str = "packet", danger: list[str] | None = None,
             rule: str = "") -> None:
        """E3 ask-pending 的唯一落点：写判定、落请求、停。

        批 26：`via="sign-flag"` 用于政策开关（副作用一律请签）的场景；默认
        `via="packet"` 与旧账逐字节一致。
        批 40-B：`danger` 非空＝这次调用命中了危险模式（动态提到 packet 档）；
        只在这种情况下才多两键，旧账一个字节不动。
        守卫批一：`via="guard"`＝毁灭闸升签（词典命中）；`rule` 带上命中规则号，
        人签时看得见是哪条规则把他拦下的。
        """
        decided = {
            "actor": actor, "tool": tool, "decision": "ask",
            "via": via, "approval_id": approval_id,
            "args_hash": args_hash, "turn": turn, "step": step,
        }
        if danger:
            decided["danger"] = list(danger)
        if rule:
            decided["rule"] = str(rule)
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
            if rule:
                request["rule"] = str(rule)
            self.ledger.append("approval.requested", request)
        raise ApprovalRequired(approval_id, {
            "approval_id": approval_id,
            "action_hash": args_hash,
            "actor": actor,
            "tool": tool,
            "args": args,
            **({"danger": list(danger)} if danger else {}),
            **({"rule": str(rule)} if rule else {}),
        })

    def invoke(self, actor: str, tool: str, args: dict, turn: int = 0,
               step: str = "", marks: dict | None = None) -> dict:
        requested = str(tool)
        args = dict(args or {})
        # E5-①：AGT-01 无章程。
        agent = self.agents.get(actor)
        if agent is None:
            detail = f"代理 {actor} 没有章程，不许开工"
            self._deny("AGT-01", actor, requested,
                       sha16(canonical_json({"tool": requested, "args": args})),
                       detail, turn, step)
            raise Reject("AGT-01", detail, reason_code="env")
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
        # 选笔执法（写饥饿家族批④）：摘掉的笔按「不在工牌」既有路径拒——判据是
        # 同一份账本事实（引擎那边也按它缩小给模型的工具清单），两册同源。
        allowed = [name for name in (agent.get("tools") or [])
                   if name not in restricted_tools(self.ledger.events, actor)]
        # 批81：**探针通道面授予**——探针两支笔（判据住探活册 [probe_channel] 段）
        # 不是能力面授予的笔，是**通道面**授予的：通道启用时对任何能力面放行。
        # 为什么走通道面而不进能力面工具清单：改能力面册子会改**旧臂**（ctx=False）
        # 的请求字节（工具清单进请求），破冻结基线（批80 教训：零新增红比新增能力
        # 贵）。通道面不动册子，授权判据住法册（现读，码里零字面量）。
        if tool not in allowed and tool in _probe_channel_tools():
            allowed = list(allowed) + [tool]
        # 批86：断粮取回通道——冷面指针写着「可取回」，通道就得真的开着
        # （判据＝账上最近一次请求的投递标记里探查相指令在场；解除即收回）。
        if tool not in allowed and tool in _starve_channel_tools(self.ledger.events,
                                                                 actor):
            allowed = list(allowed) + [tool]
        if tool not in allowed:
            detail = f"{actor} 无权调用 {tool}（工牌上没写）"
            self._deny("AGT-02", actor, tool,
                       sha16(canonical_json({"tool": tool, "args": args})),
                       detail, turn, step)
            raise Reject("AGT-02", detail, reason_code="env")
        # E5-④：AGT-06 调用次数超预算。
        # 预算零值批（2026-11-14，用户裁定原话：「预算不可越的数值可以改成 0，就是
        # 不设预算。」）：该档数值 0＝不设（不执法）；正档判定式逐字节不变。
        bc = int(agent["budget"]["calls"])
        if bc > 0 and self._count("tool.invoked", actor) >= bc:
            detail = f"{actor} 调用次数超预算"
            self._deny("AGT-06", actor, tool,
                       sha16(canonical_json({"tool": tool, "args": args})),
                       detail, turn, step)
            raise Reject("AGT-06", detail, reason_code="budget")

        # ctx-first 实验批（experimental/ctx-loop，件五）：验收命令的被测物路径集
        # 对模型**写**工具只读——路径集从工单包线 accept_cmds 推导（现读账上
        # sealed 事件）。chat 模式（ctx_first 假）本防线**不生效**（分界断言）。
        if self.ctx_first and effect:
            hit = self._protected_write_hit(tool, args)
            if hit:
                detail = (f"ctx-first 只读防线：{hit} 落在验收被测物路径集里"
                          "（路径集从包线 accept_cmds 推导），模型不许写")
                self._deny("AGT-02", actor, tool,
                           sha16(canonical_json({"tool": tool, "args": args})),
                           detail, turn, step)
                raise Reject("AGT-02", detail, reason_code="env")

        defaults = self.tool_defaults.get(tool)
        if defaults:
            for key, value in defaults.items():
                args.setdefault(key, value)

        # P0-3（读侧私密路径闸）：读侧工具的路径参数命中私密路径＝**拒**（不读、不落原文）。
        # 拒在秘密闸之前——私密路径不可"改写后放行"，也不进 args_hash 之外的任何面。
        rejected = self._guard_read_paths(actor, tool, args, turn=turn, step=step)
        if rejected is not None:
            return rejected

        # 批一（守卫批）：秘密闸先过——出网面上的秘密就地改写（改写后才算 args_hash，
        # 账上与物件库里都不留原文）。
        args = self._guard_secrets(tool, args)

        args_hash = sha16(canonical_json({"tool": tool, "args": args}))
        approval_id = "ap:" + args_hash[:12]
        # 批 40-B：命中危险模式的那一次调用按 packet 走人签。铭牌表（纪元锁表）
        # 不动——`tool.invoked` 里 risk 仍记铭牌档 auto，另记 call_risk／danger。
        danger = risk_hits(tool, args)
        call_risk = "packet" if danger else risk
        # 批一（守卫批）：毁灭闸——词典 deny 档＝拒（人签禁令清单）；ask／suspicious 档
        # ＝升人签（设备不私设禁令）。优先序＝守卫拒＞守卫升签＞铭牌档。
        g = self._guard()
        for surf in g.tool_surfaces(tool, args, action=True):
            text = str(args.get(surf["field"]) or "")
            if not text.strip():
                continue
            verdict = g.evaluate(surf["surface"], text)
            decision = str(verdict.get("decision") or "allow")
            if decision == "allow":
                continue
            rule_id = str(verdict.get("rule") or "")
            form_id = str(verdict.get("form") or "")
            if decision == "deny":
                self._decide({
                    "actor": actor, "tool": tool, "decision": "deny",
                    "via": str(((g.policy or {}).get("event") or {}).get("via") or "guard"),
                    "rule": rule_id, "args_hash": args_hash,
                    "turn": turn, "step": step,
                    "detail": f"毁灭闸命中（{rule_id}／{form_id}）"[:200],
                })
                self._guard_blocked("action", rule_id, len(text))
                raise Reject(rule_id,
                             f"毁灭闸命中：{rule_id}（{form_id}）——词典人签禁令，不放行",
                             "judge")
            # 人签已覆盖这一件（签名盖 args_hash）就不再重复请签——签过一次即放行。
            if self._human_grants().get(args_hash):
                continue
            self._ask(actor, tool, args, args_hash, approval_id, turn, step,
                      via=str(((g.policy or {}).get("event") or {}).get("via") or "guard"),
                      danger=danger, rule=rule_id)
            break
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
        # 自举二批（law/selfhost-bridge，2026-11-15）：引擎代执行的机械调用（轮尽
        # 自动交卷的 present／task_done）带 `auto=true` 开放键标记——payload 开放
        # 键不新增事件型，「模型亲手调用」与「引擎代执行」在账面上分得开；模型
        # 调用不传 marks，账面逐字节不变。
        if marks:
            invoked.update(marks)
        self.ledger.append("tool.invoked", invoked)
        # 批 5：需要会话物件库的设备（expand）由网关注入 store——模型入参里自带
        # store 一律拒（否则模型可指定任意库根读件）。
        if plate.get("store") and "store" in args:
            raise Reject("AGT-02", f"{tool} 的 store 由网关注入，入参不许自带", reason_code="env")
        # 批 40-A：会话面设备（present／task_done）由网关注入账本与当前步骤；
        # 模型入参里自带这些键同样拒——判据的原料不能由被审的人递。
        if plate.get("session") and ({"ledger", "actor", "step", "step_gate"} & set(args)):
            raise Reject("AGT-02", f"{tool} 的会话上下文由网关注入，入参不许自带", reason_code="env")
        # 批 40-B：background_job 的会话目录（bg/ 落这里）同样由网关注入。
        if plate.get("session_dir"):
            if "session_dir" in args:
                raise Reject("AGT-02", f"{tool} 的会话目录由网关注入，入参不许自带")
            if not self.session_ctx.get("session_dir"):
                raise Reject("AGT-02", f"{tool} 需要会话目录，但网关注入面里没有", reason_code="env")
        try:
            # AGT-45：网关工具执行占施工位；4 个槽全满即拒绝，不排队不静默超限。
            if plate.get("session"):
                extra = {"ledger": self.ledger, "actor": actor, "step": step,
                         "step_gate": str(self.session_ctx.get("step_gate") or "")}
                if tool != "task_done":
                    extra.pop("step_gate", None)
                result = invoke_device_limited(IMPL[tool], self.workroot, args, **extra)
            elif plate.get("session_dir"):
                result = invoke_device_limited(
                    IMPL[tool], self.workroot, args,
                    session_dir=self.session_ctx["session_dir"])
            elif plate.get("store"):
                result = invoke_device_limited(
                    IMPL[tool], self.workroot, args, store=self.artifacts)
            else:
                result = invoke_device_limited(IMPL[tool], self.workroot, args)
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
            raise Reject("ONT-24", f"{tool} 是纯设备却缩小了不确定度", reason_code="judge")

        # P0-3（物件库面闸）：结果体落库前先脱敏——命中片段换占位符（原文不进库、
        # 也不进回给模型的结果体）。脱敏在算 unc 之前，不改数值字段。
        # 扫描面缺段＝拒（fail-closed，见 `_guard_artifact`）。
        result = self._guard_artifact(result, actor=actor, tool=tool,
                                      turn=turn, step=step)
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
            summary = {"passed": result["passed"], "returncode": result["returncode"],
                       "output_sha": result["output_sha"]}
            # 批61 件4：失败测试集 F 随账落库（规范序列化——数据不新增事件类型，
            # 落既有 tool.returned.summary 字段；键缺席＝F 无数据，旧会话逐字节不变）。
            if "failure_targets" in result:
                summary["failure_targets"] = [
                    str(x) for x in (result.get("failure_targets") or [])]
            return summary
        # 批81：探针两支笔的摘要面——三值读数（green/fail/gap）＋探针身份＋
        # 探针的失败集（**探针的 F，不是验收面的 F**）；落既有 tool.returned.summary
        # 字段（零新增事件型）。探针不进成绩账、不进判卷（判卷只读验收面）。
        if tool == "write_probe":
            return {"path": result.get("path"), "sha16": result.get("sha16"),
                    "bytes": result.get("bytes"),
                    "created": bool(result.get("created")),
                    "probe_dir": result.get("probe_dir")}
        if tool == "run_probe":
            summary = {"outcome": result.get("outcome"),
                       "probes": [str(x) for x in (result.get("probes") or [])],
                       "n_total": int(result.get("n_total") or 0),
                       "n_failed": int(result.get("n_failed") or 0),
                       "failure_targets": [
                           str(x) for x in (result.get("failure_targets") or [])],
                       "probe_dir": result.get("probe_dir"),
                       "output_sha": result.get("output_sha")}
            return summary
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
        # B6（2026-11-10）：意图拆解的回执摘要——B5 实测这里曾只记 `{}`，外部
        # 用量只活在链司机自己的账上；把树形与云端读数抄进账（正文仍走物件库）。
        if tool == "intent_decompose":
            rd = result.get("readings") if isinstance(result.get("readings"), dict) else {}
            return {"ok": bool(result.get("ok")),
                    "nodes": rd.get("nodes"), "depth": rd.get("depth"),
                    "edges": rd.get("edges"),
                    "tree_sha16": rd.get("tree_sha16"),
                    "pipeline_sha": result.get("pipeline_sha"),
                    "cloud_calls": rd.get("cloud_calls", 0),
                    "cloud_tokens": rd.get("cloud_tokens", 0),
                    "cache_hit": bool(rd.get("cache_hit"))}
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
            raise Reject("AGT-18", detail + "（且政策件读不了，voided 事件名无从取）", reason_code="real") from None
        self.ledger.append(kinds["voided"], {
            "sealed_hash": sealed_hash,
            "reason": "；".join(problems)[:300],
        })
        raise Reject("AGT-18", detail, reason_code="real")

    # ---- 模型调用 ----
    def model_call(self, actor: str, turn: int, provider, request: dict,
                   ctx: dict | None = None, *, marks: dict | None = None) -> dict:
        """记一次模型请求。`marks`（live3）：额外并入 `model.requested` 载荷的
        标记键（如催交提醒的 `wrapup_nudge`）——「已投」唯一靠账本判，不设内存
        状态；缺省 None＝载荷逐字节同旧。"""
        agent = self._agent(actor)
        ctx = ctx or {}
        input_tokens = int(ctx.get("tokens", request.get("estimate_tokens", 200)))
        # 预算零值批（2026-11-14，用户裁定原话：「预算不可越的数值可以改成 0，就是
        # 不设预算。」）：该档数值 0＝不设（不执法）；正档判定式逐字节不变。
        # 预算口径批（实付制，2026-11-15）：判死只吃账面实付（`_spent_tokens`）；
        # `input_tokens` 是估算，绝不判死（用户裁定原话「一本账（实付制，估算只
        # 预警不判死）」已裁同意）——实付越线的会话死在越线后的第一次模型调用
        # （判死轮次如实）。判死次序照旧：AGT-06 仍是 model_call 头一道闸。
        bt = int(agent["budget"]["tokens"])
        if bt > 0 and self._spent_tokens(actor) > bt:
            raise Reject("AGT-06", f"{actor} token 预算不够了", reason_code="budget")
        # 批一（守卫批）：模型出站体的秘密闸——命中就地改写后放行（供应商收到的是
        # 改写后的请求；账上只留规则号与长度档）。
        request = self._guard_outbound(request)
        # 预警面（实付制同批）：估算只预警不判死——估算（含全部历史）越过 tokens
        # 线而实付未越线时，本轮 `model.requested` 带投递标记（照 wrapup_nudge
        # 先例挂既有事件载荷，不新增事件型），notice 一行随请求喂回（恰投一次，
        # 账本判已投）。只预警：不拒、不阻断、不改任何判定。
        estimate_over = False
        if bt > 0 and self._estimated_tokens(actor) + input_tokens > bt:
            estimate_over = True
            warned = any(ev["type"] == "model.requested"
                         and ev["payload"].get("actor") == actor
                         and ev["payload"].get(BUDGET_ESTIMATE_OVER_MARK)
                         for ev in self.ledger.events)
            if not warned:
                request.setdefault("notices", []).append(
                    f"预算预警：估算累计 {self._estimated_tokens(actor) + input_tokens}"
                    f" token 已超线 {bt}（账面实付 {self._spent_tokens(actor)}）"
                    "——估算只预警不判死")
        requested = {
            "actor": actor,
            "turn": turn,
            "ctx_hash": sha16(canonical_json(request)),
            "ctx_version": ctx.get("ctx_version", ""),
            "ctx_ref": ctx.get("ctx_ref", ""),
            "input_tokens": input_tokens,
            "token_source": ctx.get("token_source", "estimate"),
            "estimate_tokens": input_tokens,
        }
        if marks:
            requested.update(marks)
        if estimate_over:
            requested[BUDGET_ESTIMATE_OVER_MARK] = True
        self.ledger.append("model.requested", requested)
        # 批㊷ ②（G2 在途可见性）：在途三型**旁路**落账。
        #
        # 口径（与 `model.requested`／`model.responded`／`model.failed` 并行）：
        #   - `model.request_started` ＝ 网络出口前（此刻起该请求在途）；
        #   - `model.request_finished` ＝ 网络出口后（带 `elapsed_ms`／`ok`）；
        #   - `model.request_backoff` ＝ 退避 `sleep` 前（带 `sleep_s`／`why`）。
        # 既有三型（requested／responded／failed）的载荷**一个字节都不动**——
        # 这里只旁路新增，不改既有行。
        #
        # 消警口径＝`providers.IN_FLIGHT_TERMINALS`：started 与 finished 成对；
        # 失败路径（`model.failed`）必**先**落 finished（出口异常也落 finished
        # 再抛），终态到达即该次在途终结——探活器按账本差集读，**不做引擎内轮询**。
        #
        # 事件名**字面量**写死（不拼串）：事件闭集执法器是静态扫
        # `ledger.append("...")` 调用点的，拼名扫不到。
        def _on_model_event(kind: str, ev: dict) -> None:
            if kind == "model.request_started":
                self.ledger.append("model.request_started", {
                    "actor": actor,
                    "turn": turn,
                    "attempt": int(ev.get("attempt") or 0),
                })
            elif kind == "model.request_finished":
                self.ledger.append("model.request_finished", {
                    "actor": actor,
                    "turn": turn,
                    "elapsed_ms": int(ev.get("elapsed_ms") or 0),
                    "ok": bool(ev.get("ok")),
                })
            elif kind == "model.request_backoff":
                self.ledger.append("model.request_backoff", {
                    "actor": actor,
                    "turn": turn,
                    "sleep_s": float(ev.get("sleep_s") or 0.0),
                    "why": str(ev.get("why") or ""),
                })

        # 只有认 `events=` 的 provider 才接回调（剧本端口与第三方端口签名各异——
        # 硬传会 TypeError 打穿老路）；不认的照旧单参调用（不落事件，老行为不变）。
        kw = ({"events": _on_model_event}
              if provider_accepts_events(provider) else {})
        try:
            response = provider.complete(request, **kw)
        except (ProviderError, Exception) as exc:  # noqa: BLE001 - 端口故障一律留痕
            failed = {
                "actor": actor, "turn": turn, "error": str(exc)[:200],
            }
            # 批㉓ R1：死因也带**回包三判别位**——零输出那一类没有
            # `model.responded`（没出字就没回包），判别位只在死因载荷里落账，
            # 「推理烧穿」与「服务端空回」从此在账上可分（R2 的子类判定同源）。
            disc = getattr(exc, "discriminators", None)
            if isinstance(disc, dict) and disc:
                failed["responded"] = dict(disc)
            # 批㉓ R4：请求级重试次数**随死因落账**——请求层与整题层各记各的。
            retries = getattr(exc, "request_retries", None)
            if retries is not None:
                failed["request_retries"] = int(retries)
            self.ledger.append("model.failed", failed)
            # AGT-05 的失败类按**异常型别**现判（不是按错误文本反推——禁迁移映射）：
            #   HTTP 429 等 HTTP 错 → network；读/连接超时 → timeout；其余 OSError → env。
            raise Reject("AGT-05", f"模型调用失败：{exc}",
                         _provider_failure_code(exc)) from exc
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
        # 批㉓ R1：回包三判别位（finish_reason／reasoning_content 有无／usage）
        # 进 `model.responded` 载荷——「推理烧穿」与「服务端拒答」在账上可分。
        disc = response.get("responded")
        if isinstance(disc, dict) and disc:
            payload["responded"] = dict(disc)
        # P0-5（模型快照身份批，2026-12-01）：回包快照身份（model／可选
        # system_fingerprint／revision——providers.response_identity 现读服务端）
        # 进 `model.responded.model_identity`。键缺席不写（端口没带＝账上没有这个键
        # ——「端点无快照能力」与「快照是 X」分得开；既有账面一个字节不动）。
        identity = response.get("model_identity")
        if isinstance(identity, dict) and identity:
            payload["model_identity"] = dict(identity)
        self.ledger.append("model.responded", payload)
        return response

    # ---- 外部调用计费（B3）----
    def external_call(self, actor: str, name: str, tokens_in: int, tokens_out: int,
                      meta: dict | None = None, call=None) -> dict:
        """记一笔外部调用（意图拆解设备等）的成本锚，并计入同一本花费账。

        两型事件（B2 已登记，`exec_audit.EXEC2_EVENT_TYPES`）：
          - `external.requested`：**调前**落上界（本次允许花多少＋本会话已花多少），
            这是「我允许你花多少」的锚，永远先落；
          - `external.called`：**调后**落实付（tokens_in／tokens_out／tokens 合计），
            `spend_total`／`_spent_tokens` 只认这一型。

        预算语义（与 `model_call` 对齐：**先拒后账**——拒的调用不写 `called`、
        一分钱不进 spend）：
          - 工牌 `budget.tokens`：硬拒（与 model_call 同一条口径，外部与模型共用）；
          - 单次上限 `budget.external_call_tokens`：**0＝该档不设**（2026-11-25 裁定），
            设了正数才硬拒；
          - 每会话上限 `budget.external_session_tokens`：**0＝该档不设**；设了正数则
            **不判死**——照常记账并标 `over_bound: true`，另落一条
            `intent.budget.exceeded{kind:"session_bound", fatal:false}` 供审计。

        `call` 可省：给了就在两条事件之间真跑（上界锚在前、实付在后）；返回值里
        带 `usage`（tokens_in／input_tokens、tokens_out／output_tokens）时以实付为准。
        不含 `call` 时视为调用方已在外面跑完，凭实报账（仍是 requested→called 顺序）。
        """
        agent = self._agent(actor)
        name = str(name)
        try:
            tokens_in = int(tokens_in)
            tokens_out = int(tokens_out)
        except (TypeError, ValueError) as exc:
            raise Reject("AGT-06", "外部调用的 token 记数必须是整数", reason_code="budget") from exc
        if tokens_in < 0 or tokens_out < 0:
            raise Reject("AGT-06", "外部调用的 token 记数不能为负")
        meta = dict(meta or {})
        bounds = external_bounds(agent)
        single = int(bounds["single_call"])       # 0＝该档不设
        session_cap = int(bounds["session"])      # 0＝该档不设
        spent_before = self._external_spent(actor)
        tokens = tokens_in + tokens_out
        # 本次允许花多少：逐档取适用的上限；两档都不设＝没有上界（None＝不限）。
        caps: list[int] = []
        if single:
            caps.append(single)
        if session_cap:
            caps.append(max(0, session_cap - spent_before))
        bound_tokens = min(caps) if caps else None
        self.ledger.append("external.requested", {
            "actor": actor,
            "name": name,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "tokens": tokens,
            "bound_tokens": bound_tokens,
            "single_cap": single,
            "session_cap": session_cap,
            "session_spent_before": spent_before,
            "meta": meta,
        })

        def _reject(kind: str, cap: int, detail: str):
            # 先拒后账：拒的调用不写 external.called，spend 一分不加；
            # 但要留一条可审的拒绝记录（否则「拒了多少、拒在哪」看不见）。
            self.ledger.append("intent.budget.exceeded", {
                "actor": actor, "name": name, "kind": kind,
                "tokens": tokens, "tokens_in": tokens_in, "tokens_out": tokens_out,
                "cap_tokens": cap, "single_cap": single,
                "session_cap": session_cap, "session_spent_before": spent_before,
                "fatal": True, "meta": meta,
            })
            raise Reject("AGT-06", detail, reason_code="budget")

        if single and tokens > single:
            _reject("single_call", single,
                    f"外部调用 {name} 单次 {tokens} token 超单次上限 {single}")
        workcard = int(agent["budget"]["tokens"])
        # 同一 token 档（0＝不设）——外部调用与模型调用共用一条口径，0 档不拒。
        if workcard > 0 and self._spent_tokens(actor) + tokens > workcard:
            _reject("workcard", workcard,
                    f"{actor} token 预算不够了（外部调用 {name}）")

        result = None
        if call is not None:
            result = call()
            usage = result.get("usage") if isinstance(result, dict) else None
            if isinstance(usage, dict):
                tokens_in = int(usage.get("tokens_in",
                                          usage.get("input_tokens", tokens_in)))
                tokens_out = int(usage.get("tokens_out",
                                           usage.get("output_tokens", tokens_out)))
                tokens = tokens_in + tokens_out

        spent_after = spent_before + tokens
        # 每会话上限＝0 时该档不设（2026-11-25 裁定）：不标 over_bound（没有线可越）。
        over_bound = bool(session_cap) and spent_after > session_cap
        self.ledger.append("external.called", {
            "actor": actor, "name": name,
            "tokens_in": tokens_in, "tokens_out": tokens_out, "tokens": tokens,
            "spend_before": spent_before, "spend_after": spent_after,
            "single_cap": single, "session_cap": session_cap,
            "over_bound": over_bound, "ok": True, "meta": meta,
        })
        if over_bound:
            # 每会话上限＝预登记观测（不判死）：只标 budget_over，供审计／报表看。
            self.ledger.append("intent.budget.exceeded", {
                "actor": actor, "name": name, "kind": "session_bound",
                "tokens": tokens, "cap_tokens": session_cap,
                "spend_after": spent_after, "over_by": spent_after - session_cap,
                "fatal": False, "meta": meta,
            })
        return {"ok": True, "name": name, "tokens": tokens,
                "spend_after": spent_after, "over_bound": over_bound,
                "result": result}

    # ---- 证据与门 ----
    def record_evidence(self, producer: str, claim: str, verdict: str,
                        subject: str, refs: list[str], detail: dict | None = None) -> str:
        self._agent(producer)
        if producer == subject and not self.allow_self_verify:
            raise Reject("EVI-02", f"{producer} 不能给自己出证据", reason_code="judge")
        if verdict not in ("pass", "fail", "unknown"):
            raise Reject("EVI-01", f"证据判定越界：{verdict}", reason_code="judge")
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
            raise Reject("EVI-01", f"门判定越界：{verdict}", reason_code="judge")
        self.ledger.append("gate.evaluated", {
            "gate": gate, "verdict": verdict, "evidence": evidence_refs,
            # 冷热面一批：门 fail＝真跑的硬证伪（real）；门 unknown＝判不了（judge）。
            # verdict=pass **不带** reason_code——七值闭集只收失败／判不了类，
            # 通过不是失败类（法源注记见 core/law/context-kinds.toml 头注）。
            **({"reason_code": "real"} if verdict == "fail"
               else {"reason_code": "judge"} if verdict == "unknown" else {}),
        })
        return verdict
