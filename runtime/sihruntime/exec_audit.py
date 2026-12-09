"""执行面审计（exec_audit）——只读账本与冻结表，**不读今天的铭牌**。

批 23（E-FINAL §一 V2／V3／V4／V6，§三 exec_audit 行）落地的是**记账半边**：

  一 三个数并列：`covered_packet`（唯一合规指标）／`decided_all`（恒等式，绊线）／
     `gap_auto`（公开缺口，不进验收），外加 `open_ask`。**禁止合并率键**。
  二 八出口闭集 E1–E8（每条固定一个事件名与终局字段）；空分母只报 `n/a`。
  三 纪元分表：`exec@0` 走跑前冻结清单，`exec@2:<铭牌表哈希>` 走锁表自证；
     不同纪元**不许相加**（报告按 epoch 分行）。
  四 挂起判 `INCOMPLETE`（优先于 PASS）；截断／删账判红。

A4 是硬约束：本件**不引铭牌模块、源码里不出现铭牌常量名**。分母只来自
`tool.invoked` 的 payload（执行时自述）或冻结清单里的冻结表——改今天的铭牌
一行，重审旧账读数逐字节不变。

键闭集：`REPORT_KEYS`／`EPOCH_KEYS`，`validate_report()` 机械校验；
出现 `overall_rate`／`signed_rate` 之类的合并键 ⇒ 报告无效。
"""
from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path

from .canon import GENESIS, canonical_json, chain_hash, sha16
from .approval_auth import load_keyring, verify_auth

SCHEMA = "exec-report@1"
EPOCH0 = "exec@0"
EPOCH2_PREFIX = "exec@2:"
CTL_PREFIX = "exec@ctl:"
UNREGISTERED = "exec@0-unregistered"

#: 报告顶层键闭集（多一个即报告无效）。
REPORT_KEYS = {"schema", "epochs", "incremental_blocked", "tripwire",
               "manifest", "verdict", "reasons"}

#: 每个纪元行的键闭集。
EPOCH_KEYS = {"epoch", "sessions", "calls", "by_tool", "covered_packet",
              "decided_all", "gap_auto", "open_ask", "terminal", "control",
              "exits", "plate_table", "lock_proof", "verdict", "reasons"}

#: 合并率类键一律禁（B1：换分母洗数的那条路）。
FORBIDDEN_KEYS = {"overall_rate", "total_rate", "overall_signed_rate",
                  "signed_rate", "compliance_rate", "overall_compliance",
                  "merged_rate", "combined_rate", "rate"}

#: 八出口闭集（E-FINAL V4）：每支固定事件名与终局字段。
#: v1 落写入者的 7 支＝E1／E2／E3a／E5／E6／E7／E8；
#: E3b（人驳）／E3c（超时）／E4（人驳阻断）只分类不落（执行半边押后）。
EXITS: dict[str, dict] = {
    "E1": {"name": "allow-auto", "event": "effect.decided",
           "decision": "allow", "via": "auto",
           "terminal": "tool.returned|tool.rejected"},
    "E2": {"name": "allow-signed", "event": "effect.decided",
           "decision": "allow", "via": "packet",
           "terminal": "tool.returned|tool.rejected"},
    "E3": {"name": "ask-pending", "event": "approval.requested",
           "decision": "ask", "via": "packet",
           "terminals": {"E3a": "approval.granted",
                         "E3b": "approval.denied",
                         "E3c": "approval.expired"}},
    "E4": {"name": "deny-human", "event": "effect.decided",
           "decision": "deny", "via": "packet",
           "terminal": "Reject（不写 tool.invoked）"},
    "E5": {"name": "deny-rule", "event": "effect.decided",
           "decision": "deny", "via": "rule",
           "terminal": "Reject（不写 tool.invoked）"},
    "E6": {"name": "control-unsigned", "event": "approval.auto_granted",
           "decision": "allow", "via": "control",
           "terminal": "tool.returned|tool.rejected"},
    "E7": {"name": "session-close", "event": "exec.audited",
           "decision": "INCOMPLETE", "via": "session",
           "terminal": "exec.audited{verdict}"},
    "E8": {"name": "tool-error", "event": "tool.rejected",
           "decision": "-", "via": "-", "terminal": "tool.rejected{rule:AGT-03}"},
}

#: 出口计数键（E3 拆三个终局；其余一出口一键）。
EXIT_COUNT_KEYS = ("E1", "E2", "E3a", "E3b", "E3c", "E4", "E5", "E6", "E7", "E8")

#: 活跑白名单（V9）：账本里只许出现这些事件类型，多一个即回滚。
#: ★ 新增事件型必须人签（R3-FINAL 待签 #4）：本集合是运行时账本的**唯一闭集**，
#:   每增／删一型都要在施工单上列名并由用户签核；被审方（写码一方）不得自行扩容。
#:   执法者＝runtime/tests/test_event_closure.py（L1：可达事件型 − 本白名单 == 0，
#:   且动态 append 点必须先在 DYNAMIC_LEDGER_SITES 登记）。
EXEC2_EVENT_TYPES = {
    "session.opened", "tool.alias", "effect.decided", "tool.invoked",
    "tool.returned", "tool.rejected", "approval.requested", "approval.granted",
    "approval.auto_granted", "approval.denied", "approval.expired",
    "exec.audited", "task.completed", "task.failed", "step.started",
    "step.finished", "step.auto_finished", "proposal.created",
    "evidence.produced", "evidence.required", "evidence.read",
    "unknown.declared", "final.rejected", "gate.evaluated",
    "context.assembled", "model.requested", "model.responded", "model.failed",
    "model.rendered", "plan.started", "session.rolled_back",
    # 批 40-A（交付链）与批 40-B（跑命令／后台作业／问人）：活跑账本会出现这些
    # 事件，白名单必须与设备面同步；漏登记即「活跑把白名单撑破」。
    "evidence.presented", "task.done",
    "question.asked", "question.answered", "question.delivered", "bg.reaped",
    # 批 78（一轮多调用）：批量执行账与审批挂起延后账。
    "tools.batched", "tools.deferred",
    # 意图接入 B2（R3-FINAL 待签 #4，2026-11-10）：一次登记 14 型（39→53）——
    #   新 7＋worktree 3＋漂移 4。漏一型＝账上有一类结局看不见。
    # `intent.*` 5 型：B1/B3 的拆解步产出，status／fold／I5 判读消费。
    "intent.compiled", "intent.degraded", "intent.skipped", "intent.reused",
    "intent.budget.exceeded",
    # `external.*` 2 型：B3 的 gateway.external_call 调前／调后各一条（成本锚）。
    "external.requested", "external.called",
    # `worktree.*` 3 型：devices 的 worktree_create／worktree_remove 动态落账。
    "worktree.created", "worktree.removed", "worktree.force_removed",
    # 漂移补登：早已在账上、白名单漏登的 4 型（R2-BLUE RB-5 实扫）。
    # 不先补就开 L1 执法，活跑立刻红。
    "memory.changed", "memory.compacted", "model.answered", "unknown.rejected",
    # 工单批（AGT-17~20，2026-11-10，四包已签）：三型全部动态落账（事件名从
    # workorder-policy.toml [events] 现读），闭集口径＝政策件 verdict 三值。
    "workorder.sealed", "workorder.voided", "batch.judged",
    # 守卫批一（2026-11-11，RUL guard-law）：两型——
    #   `guard.blocked`＝绊线细节事件（动态落账；事件名从 guard-policy.toml [event].name
    #     现读）；体形只三格 {kind, rule_id, len_bucket}，**绝不落原文与对象哈希**。
    #   `approval.batch_granted`＝批签回执（一批一 args 哈希清单；上限住政策件 [batch] 段）。
    "guard.blocked", "approval.batch_granted",
    # 盖章批（law/construction-render，2026-11-15 用户裁定意旨「盖章的活本身就是
    # 机械的，不应该给 LLM」）：一型——`render.mechanical`＝验收执行面在包线
    # 验收前机械重渲生成物（命令形住 tasks.toml render_cmds 数据件；payload 带
    # auto=true，「模型亲手」与「引擎代执行」分得开）。动态点＝engine::_judge_and_finish。
    "render.mechanical",
    # 批㊷（G2 在途可见性，2026-11-25）＋R7 补丁锁（2026-11-25）：四型——
    #   `model.request_started`／`model.request_finished`／`model.request_backoff`
    #     ＝在途可见性三型（网络出口前／出口后／退避前）：落点＝gateway.model_call
    #     的旁路回调，事件名**字面量**写死——静态扫得到，不进动态表；既有
    #     model.requested／model.responded／model.failed 载荷一字不动。
    #   `patch.testfile_blocked`＝R7 补丁锁（测试文件被补丁锁挡住）：落点＝
    #     runtime/bench/runner.py，由 R7 批落账——本批**只登记事件名**
    #     （「先登记后落产」＝fail-closed 的老规矩；那一型暂无生产者，
    #     白名单里留着，L1 扫描器不算它漏登）。
    "model.request_started", "model.request_finished", "model.request_backoff",
    "patch.testfile_blocked",
}

#: 白名单里「预留无产出」的三型：E3b（人驳）／E3c（超时）／plan.started——
#: 事件名先占位，账上暂无生产者。L1 扫描器单列这三型，不当作「漏登」。
RESERVED_EVENT_TYPES = {"approval.denied", "approval.expired", "plan.started"}

#: 动态 append 点登记（L1 执法）：键＝`<仓内相对路径>::<所在函数>`，值＝该点可产出的
#: 事件型闭集。**新增动态点必须先在此登记，否则 L1 红**（新增事件型同样须人签，
#: 见 EXEC2_EVENT_TYPES 上方注释）。
DYNAMIC_LEDGER_SITES: dict[str, set[str]] = {
    "runtime/sihruntime/devices.py::_worktree_log": {
        "worktree.created", "worktree.removed", "worktree.force_removed",
    },
    # 工单批三动态点：事件名政策件现读，各点恰产一型。
    "runtime/sihruntime/engine.py::create": {"workorder.sealed"},
    "runtime/sihruntime/engine.py::_judge_and_finish": {"batch.judged",
                                                        "render.mechanical"},
    "runtime/sihruntime/gateway.py::check_workorder": {"workorder.voided"},
    # 守卫批一：绊线细节事件（事件名从 guard-policy.toml [event].name 现读）。
    "runtime/sihruntime/gateway.py::_guard_blocked": {"guard.blocked"},
    # 交付面收口批（law/delivery-nudge，2026-11-15）：考题夹具（账本夹具只摆
    # 事件、不跑模型）的判卷落账点——事件名政策件现读（wo_event_kinds()
    # ["judged"]），该点恰产一型。
    "runtime/tests/test_delivery_nudge.py::_judged_fail": {"batch.judged"},
    # R-01 修红批（fix/gate-ledger，2026-11-15）：收工闸改读账本现算判卷批后，
    # 收口矩阵夹具的 pass 判卷落账点（同上先例——政策件现读，恰产一型）。
    "runtime/tests/test_finish_rule_matrix.py::_judged_pass": {"batch.judged"},
    # 批㊷（R7 补丁锁，2026-11-25）：`patch.testfile_blocked` 的落点在
    # runtime/bench/runner.py，由 R7 批落账。**本批不预登记**——L1 扫描器
    # 「登记了不存在的点」同样判红（防表烂掉）；等那个落点真在代码里了，
    # 若它是**动态** append（事件名从政策件现读）再在此登记一行，若是
    # 字面量 `ledger.append("patch.testfile_blocked", …)` 则无需登记。
}

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402

_PATHS = boot.paths()
#: agents 数据位＝runtime_config 键（runtime/agents → engine/runtime/config；R143.5）。
DEFAULT_SIGNERS = _PATHS.join("runtime_config", "signers.toml")
DEFAULT_ROSTER = _PATHS.join("runtime_config", "control-sessions.txt")
DEFAULT_LOCK = _PATHS.join("runtime_config", "plates.lock.json")
DEFAULT_FROZEN = Path(__file__).resolve().parent.parent / "reports" / "frozen-229.json"


# ---------------------------------------------------------------------------
# 小工具：读册、算率、验链
# ---------------------------------------------------------------------------
def load_signers(path) -> list[str]:
    """签人册（signers.toml）：`[[signer]] name=…`。缺件＝空册＝谁签都不算。"""
    p = Path(path or DEFAULT_SIGNERS)
    if not p.is_file():
        return []
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    return [str(row.get("name", "")) for row in doc.get("signer", [])
            if str(row.get("name", "")).strip()]


def load_roster(path) -> list[str]:
    """对照名单（control-sessions.txt）：一行一个 id，`#` 开头是注释。"""
    p = Path(path or DEFAULT_ROSTER)
    if not p.is_file():
        return []
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return []
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def roster_sha16(path) -> str:
    """名单指纹：参战前入 git 的那份文件逐字节（utf-8 文本）。缺件＝空串。"""
    p = Path(path or DEFAULT_ROSTER)
    try:
        return sha16(p.read_text(encoding="utf-8"))
    except OSError:
        return ""


def load_lock(path) -> dict:
    p = Path(path or DEFAULT_LOCK)
    if not p.is_file():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return doc if isinstance(doc, dict) else {}


def load_manifest(path) -> dict:
    p = Path(path or DEFAULT_FROZEN)
    if not p.is_file():
        return {}
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return doc if isinstance(doc, dict) else {}


def plate_sha16(tool: str, effect: bool, risk: str) -> str:
    """单条调用自述的铭牌指纹（只哈希被审的两格）。"""
    return sha16(canonical_json({"tool": tool, "effect": bool(effect),
                                 "risk": str(risk)}))


def ratio(n: int, d: int) -> str:
    """率。**空分母只报 n/a**——禁报 0%、禁报 100%（E-FINAL V4）。"""
    if not d:
        return "n/a"
    return f"{100.0 * n / d:.1f}%"


def verify_chain(events: list[dict]) -> bool:
    """账本哈希链自证（截断／改字节即红）。"""
    prev = GENESIS
    for i, ev in enumerate(events):
        if ev.get("t") != i or ev.get("prev") != prev:
            return False
        if ev.get("hash") != chain_hash(prev, ev.get("type", ""), ev.get("payload", {})):
            return False
        prev = ev["hash"]
    return True


def ledger_sha256(path) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# 单会话审计：只读事件，不读铭牌
# ---------------------------------------------------------------------------
def _table_entry(table: dict | None, tool: str) -> dict | None:
    if not isinstance(table, dict):
        return None
    row = table.get(tool)
    return row if isinstance(row, dict) else None


def _call_effect(payload: dict, table: dict | None) -> tuple[bool | None, str | None]:
    """这条调用当时的 (effect, risk)：payload 自述优先，旧账退到冻结表。"""
    if "effect" in payload and "risk" in payload:
        return bool(payload["effect"]), str(payload["risk"])
    row = _table_entry(table, str(payload.get("tool", "")))
    if row is None:
        return None, None
    return bool(row.get("effect")), str(row.get("risk"))


def _terminal_of_call(events: list[dict], i: int, payload: dict) -> str | None:
    """调用 i 的终局：tool.returned／tool.rejected（同 actor＋args_hash）。"""
    key = (payload.get("actor"), payload.get("args_hash"))
    for j in range(i + 1, min(len(events), i + 9)):
        ev = events[j]
        if ev["type"] in ("tool.returned", "tool.rejected"):
            p = ev["payload"]
            if (p.get("actor"), p.get("args_hash")) == key:
                return ev["type"]
    return None


def _decided_before(events: list[dict], i: int, payload: dict) -> dict | None:
    """调用 i 之前、最近的 allow 判定（同 tool＋args_hash）。顺序错即找不到。"""
    for j in range(i - 1, max(-1, i - 9), -1):
        ev = events[j]
        if ev["type"] != "effect.decided":
            continue
        p = ev["payload"]
        if (p.get("tool") == payload.get("tool")
                and p.get("args_hash") == payload.get("args_hash")):
            return p
        return None
    return None


def _auth_ok(auth, payload: dict, auth_regime: bool, nonce: str,
             ring: dict) -> bool:
    """P0-1：这条批准的认证验得过吗？

    非认证纪元（旧账）⇒ 一律 True（不追溯重分类，历史分类不动）。
    认证纪元 ⇒ 必须带 auth 且**离线验签通过**（钥匙在册、签名对、绑定对）。
    """
    if not auth_regime:
        return True
    try:
        ok, _why = verify_auth(
            auth, approval_id=str(payload.get("approval_id", "") or ""),
            action_hash=str(payload.get("action_hash", "") or ""),
            nonce=nonce, by=str(payload.get("by", "") or ""), keyring=ring)
    except Exception:  # noqa: BLE001 — 验不过就是验不过（fail-closed）
        return False
    return bool(ok)


def audit_session(sid: str, events: list[dict], *, chain_ok: bool = True,
                  frozen_table: dict | None = None,
                  lock: dict | None = None,
                  signers: list[str] | None = None,
                  roster: list[str] | None = None,
                  roster_sha: str = "",
                  in_frozen: bool = False,
                  frozen_entry: dict | None = None,
                  ledger_sha: str = "",
                  approval_keys=None) -> dict:
    """一本账 → 一行机器读数（epoch／三数／八出口／问题/判决）。"""
    signers = set(signers or [])
    roster = set(roster or [])
    lock = lock or {}
    opened = next((ev["payload"] for ev in events if ev["type"] == "session.opened"), {})
    # 批 26：本会话是不是「副作用须人签」的政策会话（旧账缺键＝False）。
    sign_flag = bool(opened.get("require_sign_for_effects", False))
    # P0-1（审批认证）：**开着认证标记的会话**（＝新开的）——批准必须带且验过
    # auth 才算人签；缺 auth／验不过 ⇒ 记 `bad_signer`，**不进 covered_packet
    # 分子**。没标记的会话（＝本件之前开的旧账）按旧口径读，不追溯重分类
    # （历史分类不动，见 signers.toml 注）。
    auth_regime = bool(str(opened.get("approval_auth", "") or ""))
    session_nonce = str(opened.get("approval_nonce", "") or "")
    ring = {}
    policy_problem = ""
    if auth_regime:
        try:
            ring = load_keyring(approval_keys)
        except Exception as exc:  # noqa: BLE001 — 政策件装载不过＝fail-closed
            policy_problem = f"审批认证政策件装载失败（fail-closed）：{exc}"
            ring = {}
    schema = opened.get("exec_schema")
    schema = schema if isinstance(schema, str) else ""
    problems: list[str] = []
    if policy_problem:
        problems.append(policy_problem)

    if schema.startswith(EPOCH2_PREFIX):
        epoch = schema
    elif schema.startswith(CTL_PREFIX):
        epoch = schema
    elif in_frozen:
        epoch = EPOCH0
    else:
        epoch = UNREGISTERED
        problems.append("缺 exec_schema 且不在冻结清单（fail-closed）")

    table = frozen_table if epoch == EPOCH0 else lock.get(epoch)
    if epoch == EPOCH0 and frozen_entry is not None:
        if ledger_sha and frozen_entry.get("ledger_sha256") not in (None, "", ledger_sha):
            problems.append("账本内容哈希与冻结清单不符（截断／改字节）")

    counts = {"effect": 0, "packet": 0}
    by_tool: dict[str, int] = {}
    signed = 0
    unsigned_packet = 0
    decided_missing = 0
    decided_allow = 0
    control_unsigned = 0
    # 批 26：政策开关（副作用须人签）为真的会话里，被从「自动放行」改道去请签的
    # 副作用调用数。**单列**，不并进旧的 unsigned 口径（两种会话不混算）。
    auto_bypassed = 0
    bad_signer = 0
    replay_attempts = 0
    exits = {k: 0 for k in EXIT_COUNT_KEYS}

    human: dict[str, list[int]] = {}
    # P0-1：每条 `approval.granted` 的两格——落款人 + 认证是否验过。
    grant_meta: dict[int, tuple[str, bool]] = {}
    control: dict[str, list[int]] = {}
    requested: list[tuple[int, str]] = []
    closed_hashes: set[str] = set()
    granted_n = denied_n = expired_n = 0
    terminal = None
    seen_calls: dict[tuple[str, str], int] = {}

    for i, ev in enumerate(events):
        t, p = ev["type"], ev["payload"]
        if t == "approval.granted":
            granted_n += 1
            human.setdefault(p["action_hash"], []).append(i)
            closed_hashes.add(p["action_hash"])
            grant_meta[i] = (str(p.get("by", "") or ""),
                             _auth_ok(p.get("auth"), p, auth_regime,
                                      session_nonce, ring))
        elif t == "approval.auto_granted":
            control.setdefault(p["action_hash"], []).append(i)
            closed_hashes.add(p["action_hash"])
        elif t == "approval.denied":
            denied_n += 1
            closed_hashes.add(p["action_hash"])
        elif t == "approval.expired":
            expired_n += 1
            closed_hashes.add(p["action_hash"])
        elif t == "approval.requested":
            requested.append((i, p["action_hash"]))
        elif t == "effect.decided":
            if "by" in p:
                problems.append("effect.decided 带禁键 by（冒名签）")
            if p.get("decision") == "deny":
                if p.get("via") == "packet":
                    exits["E4"] += 1
                elif p.get("via") == "rule":
                    exits["E5"] += 1
        elif t == "tool.rejected":
            if p.get("rule") == "AGT-03" or not p.get("rule"):
                exits["E8"] += 1
        elif t == "tool.invoked":
            tool = str(p.get("tool", ""))
            if epoch not in (EPOCH0, UNREGISTERED):
                for key, kind in (("effect", bool), ("risk", str),
                                  ("plate_sha16", str)):
                    if key not in p or not isinstance(p[key], kind):
                        problems.append(f"A1 缺字段／类型不对：{tool}.{key}")
                        break
                if "plate_sha16" in p and isinstance(p["plate_sha16"], str):
                    expect = plate_sha16(tool, bool(p.get("effect")),
                                         str(p.get("risk")))
                    if p["plate_sha16"] != expect:
                        problems.append(f"A2 plate_sha16 不自洽：{tool}")
                row = _table_entry(table, tool)
                if row is not None and "effect" in p:
                    if (bool(p["effect"]) != bool(row.get("effect"))
                            or str(p.get("risk")) != str(row.get("risk"))):
                        problems.append(f"A2 与纪元锁表不符：{tool}")
            effect, risk = _call_effect(p, table)
            terminal_of = _terminal_of_call(events, i, p)
            key = (tool, str(p.get("args_hash")))
            if risk == "packet" and key in seen_calls:
                # 绊线：同会话同 (tool,args_hash) 的第二条 packet 调用（v1 只判不拦）。
                replay_attempts += 1
            seen_calls[key] = i
            if effect is None:
                problems.append(f"分母判不了（无 effect 自述且无冻结表）：{tool}")
                continue
            decided = _decided_before(events, i, p)
            if effect and terminal_of != "tool.rejected":
                counts["effect"] += 1
                by_tool[tool] = by_tool.get(tool, 0) + 1
                if risk == "packet":
                    counts["packet"] += 1
                    grant_t = next((g for g in human.get(str(p.get("args_hash")), [])
                                    if g < i), None)
                    grant_by = None
                    if grant_t is not None:
                        grant_by = next((ev2["payload"].get("by") for ev2 in events[:i]
                                         if ev2["type"] == "approval.granted"
                                         and ev2["t"] == grant_t), None)
                    grant_auth_ok = grant_meta.get(grant_t, (None, True))[1] \
                        if grant_t is not None else True
                    if grant_t is not None and grant_by in signers and grant_auth_ok:
                        signed += 1
                        exits["E2"] += 1
                        human[str(p.get("args_hash"))].remove(grant_t)
                        if decided is None or decided.get("decision") != "allow":
                            decided_missing += 1
                        else:
                            decided_allow += 1
                    else:
                        if grant_t is not None and (grant_by not in signers
                                                   or not grant_auth_ok):
                            bad_signer += 1
                        control_hit = (
                            (decided is not None and decided.get("via") == "control")
                            or (epoch == EPOCH0 and any(
                                g < i for g in control.get(str(p.get("args_hash")), []))))
                        if control_hit:
                            control_unsigned += 1
                            exits["E6"] += 1
                            if epoch == EPOCH0:
                                pass  # 冻结行：不追溯重分类，4 条永久留在这里
                            elif epoch.startswith(CTL_PREFIX):
                                ref = str(opened.get("control_ref") or "")
                                if not ref or ref not in roster:
                                    problems.append("control_ref 不在跑前冻结名单")
                            else:
                                problems.append("生产纪元出现对照放行（via=control）")
                        else:
                            unsigned_packet += 1
                            if epoch != EPOCH0:
                                problems.append("packet 调用没有放行判定")
                        if decided is None or decided.get("decision") != "allow":
                            decided_missing += 1
                        else:
                            decided_allow += 1
                elif sign_flag:
                    # 批 26：开关为真 → 非 packet 的副作用也须人签。被改道请签的
                    # 调用单列 auto_bypassed；旧 unsigned 口径不含这些调用。
                    auto_bypassed += 1
                    grant_t = next((g for g in human.get(str(p.get("args_hash")), [])
                                    if g < i), None)
                    grant_by = None
                    if grant_t is not None:
                        grant_by = next((ev2["payload"].get("by") for ev2 in events[:i]
                                         if ev2["type"] == "approval.granted"
                                         and ev2["t"] == grant_t), None)
                    grant_auth_ok = grant_meta.get(grant_t, (None, True))[1] \
                        if grant_t is not None else True
                    if grant_t is not None and grant_by in signers and grant_auth_ok:
                        exits["E2"] += 1
                        human[str(p.get("args_hash"))].remove(grant_t)
                    else:
                        # 开关为真却无签仍执行：不许冒充已签，也不混进旧缺口。
                        if grant_t is not None and not grant_auth_ok:
                            problems.append("副作用开关下认证不过的签仍执行")
                        else:
                            problems.append("副作用开关下无签仍执行")
                    if decided is None or decided.get("decision") != "allow":
                        decided_missing += 1
                    else:
                        decided_allow += 1
                else:
                    exits["E1"] += 1
                    if decided is None or decided.get("decision") != "allow":
                        decided_missing += 1
                    else:
                        decided_allow += 1
        elif t == "task.completed":
            terminal = "completed"
        elif t == "task.failed":
            terminal = "failed"

    exits["E3a"] = granted_n
    exits["E3b"] = denied_n
    exits["E3c"] = expired_n
    # E7 = 会话收尾时仍有未终局请求的会话数（本会话算一支）。
    open_ask = sum(1 for _, h in requested if h not in closed_hashes)
    if open_ask:
        exits["E7"] = 1

    if epoch in (EPOCH0, UNREGISTERED):
        pass
    if not chain_ok:
        problems.append("账本哈希链校验失败（截断／改字节）")

    row = {
        "epoch": epoch,
        "sessions": 1,
        "calls": counts,
        "covered_packet": {"signed": signed, "denom": counts["packet"],
                           "fail": counts["packet"] - signed},
        "decided_all": ("n/a" if epoch == EPOCH0 else
                        {"allow": decided_allow, "fail": decided_missing,
                         "denom": counts["effect"]}),
        "gap_auto": {"unsigned": (counts["effect"] - counts["packet"] - auto_bypassed),
                     "auto_bypassed": auto_bypassed,
                     "denom": counts["effect"]},
        "open_ask": {"open": open_ask, "requested": len(requested)},
        "terminal": {"requested": len(requested), "granted": granted_n,
                     "denied": denied_n, "expired": expired_n, "open": open_ask,
                     "task": terminal},
        "control": {"session": 1 if control_unsigned else 0,
                    "unsigned": control_unsigned},
        "exits": exits,
        "plate_table": None,
        "lock_proof": None,
        "verdict": "",
        "reasons": [],
        "_by_tool": by_tool,
        "_unsigned_packet": unsigned_packet,
        "_decided_missing": decided_missing,
        "_replay_attempts": replay_attempts,
        "_bad_signer": bad_signer,
        "_auto_bypassed": auto_bypassed,
        "_terminal": terminal,
        "_control_ref": str(opened.get("control_ref") or ""),
        "_problems": problems,
    }
    return row


def session_verdict(events: list[dict], signers: list[str] | None = None,
                    roster: list[str] | None = None,
                    approval_keys=None) -> dict:
    """引擎写 `exec.audited` 用：一本账 → 判决（payload 只读，不读铭牌）。

    `roster`＝跑前冻结名单：对照纪元要核 control_ref 命中（不给＝空名单＝判红）。
    """
    row = audit_session("", events, signers=signers, roster=roster,
                        approval_keys=approval_keys)
    problems = row["_problems"]
    unsigned = row["_unsigned_packet"]
    missing = row["_decided_missing"]
    open_ask = row["open_ask"]["open"]
    terminal = row["_terminal"]
    reasons: list[str] = []
    if problems:
        reasons += problems
    if unsigned:
        reasons.append(f"unsigned_packet={unsigned}")
    if missing:
        reasons.append(f"decided_missing={missing}")
    if terminal not in ("completed", "failed"):
        reasons.append(f"terminal={terminal or 'none'}")
    if open_ask:
        reasons.append(f"open_ask={open_ask}")
    if problems or unsigned:
        verdict = "FAIL"
    elif open_ask or terminal not in ("completed", "failed"):
        verdict = "INCOMPLETE"
    else:
        verdict = "PASS"
    return {"verdict": verdict, "open_ask": open_ask,
            "unsigned_packet": unsigned, "decided_missing": missing,
            "terminal": terminal, "reasons": reasons}


# ---------------------------------------------------------------------------
# 目录级审计与报告
# ---------------------------------------------------------------------------
def _read_session(path: Path) -> tuple[list[dict], bool]:
    events: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return [], False
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            return events, False
    return events, verify_chain(events)


def audit_dir(sessions_dir, *, manifest_path=None, lock_path=None,
              signers_path=None, roster_path=None, retro: bool = False,
              approval_keys=None) -> dict:
    """扫一个 .sessions 目录，出三数并列的机器报告（键闭集）。"""
    root = Path(sessions_dir)
    manifest = load_manifest(manifest_path) if manifest_path else {}
    if retro and not manifest:
        manifest = load_manifest(DEFAULT_FROZEN)
    frozen_sessions = manifest.get("sessions") if isinstance(manifest, dict) else None
    frozen_sessions = frozen_sessions if isinstance(frozen_sessions, dict) else {}
    frozen_table = manifest.get("plate_table") if isinstance(manifest, dict) else None
    lock = load_lock(lock_path)
    signers = load_signers(signers_path)
    roster = load_roster(roster_path)
    roster_sha = roster_sha16(roster_path)

    rows: list[dict] = []
    present: dict[str, dict] = {}
    if root.is_dir():
        for sdir in sorted(root.iterdir()):
            lp = sdir / "ledger.ndjson"
            if not lp.is_file():
                continue
            events, chain_ok = _read_session(lp)
            digest = ledger_sha256(lp)
            entry = frozen_sessions.get(sdir.name)
            row = audit_session(
                sdir.name, events, chain_ok=chain_ok,
                frozen_table=frozen_table if entry is not None else None,
                lock=lock, signers=signers, roster=roster, roster_sha=roster_sha,
                in_frozen=entry is not None, frozen_entry=entry,
                ledger_sha=digest, approval_keys=approval_keys)
            rows.append(row)
            present[sdir.name] = {
                "calls": row["calls"]["effect"],
                "ledger_sha256": digest,
                "terminal": row["_terminal"],
            }

    # 纪元分表：exec@0／exec@ctl:*／exec@2:*／未登记，各起一行；禁相加。
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["epoch"], []).append(row)

    # 当前 exec@2 纪元（报告必打一行；空分母报 n/a）：取锁表最后一格 exec@2。
    current2 = next((k for k in reversed(list(lock)) if str(k).startswith(EPOCH2_PREFIX)),
                    None)
    if not any(str(k).startswith(EPOCH2_PREFIX) for k in grouped):
        grouped[current2 or (EPOCH2_PREFIX + "unlocked")] = []
    if EPOCH0 not in grouped:
        # exec@0 行必须同打（E-FINAL §五）；空行只报 n/a，不参与批判决。
        grouped[EPOCH0] = []

    def _epoch_order(name: str) -> tuple[int, str]:
        if name == EPOCH0:
            return (0, name)
        if name.startswith(EPOCH2_PREFIX):
            return (1, name)
        if name.startswith(CTL_PREFIX):
            return (2, name)
        return (3, name)

    epochs: list[dict] = []
    for epoch in sorted(grouped, key=_epoch_order):
        epochs.append(_merge_rows(epoch, grouped[epoch], lock=lock,
                                  roster_sha=roster_sha, signers=signers,
                                  frozen_table=frozen_table))

    total_effect = sum(r["calls"]["effect"] for r in epochs)
    replay = sum(row["_replay_attempts"] for row in rows)
    denied_n = sum(row["terminal"]["denied"] for row in rows)
    expired_n = sum(row["terminal"]["expired"] for row in rows)

    manifest_report = {"path": str(manifest_path or (DEFAULT_FROZEN if retro else "")),
                       "epoch": str(manifest.get("epoch", "")) if manifest else "",
                       "ok": True, "missing": [], "mismatched": []}
    if manifest and frozen_sessions:
        for sid, want in frozen_sessions.items():
            got = present.get(sid)
            if got is None:
                manifest_report["missing"].append(sid)
                continue
            if want.get("ledger_sha256") and want["ledger_sha256"] != got["ledger_sha256"]:
                manifest_report["mismatched"].append(f"{sid}:ledger_sha256")
            elif int(want.get("calls", 0)) > int(got["calls"]):
                manifest_report["mismatched"].append(f"{sid}:calls")
        manifest_report["ok"] = not (manifest_report["missing"]
                                     or manifest_report["mismatched"])
        if not manifest_report["ok"]:
            for row in epochs:
                if row["epoch"] == EPOCH0:
                    row["reasons"].append("A5 冻结清单对不上（删账／截断／少计）")
                    row["verdict"] = "FAIL"

    # 批判决只由有数据（sessions>0）的生产行决定：
    #   - 空占位行只报 n/a；
    #   - `exec@ctl` 只公开、**不进生产合取**（E-FINAL §五：新对照独立纪元）。
    data_verdicts = [r["verdict"] for r in epochs
                     if r["sessions"] > 0 and not r["epoch"].startswith(CTL_PREFIX)]
    if not manifest_report["ok"]:
        verdict = "FAIL"
    elif "FAIL" in data_verdicts:
        verdict = "FAIL"
    elif "INCOMPLETE" in data_verdicts or not data_verdicts:
        verdict = "INCOMPLETE"
    else:
        verdict = "PASS"

    report = {
        "schema": SCHEMA,
        "epochs": epochs,
        "incremental_blocked": {
            "blocked": 0, "denom": total_effect,
            "note": ("v1 只记账不拦：packet 早由网关审批支拦下；同参重放 "
                     "0 次；denied=0"),
        },
        "tripwire": {"packet_replay_attempts": replay,
                     "denied": denied_n, "expired": expired_n},
        "manifest": manifest_report,
        "verdict": verdict,
        "reasons": [],
    }
    problems = validate_report(report)
    if problems:
        report["reasons"] = list(problems)
    return report


def _merge_rows(epoch: str, rows: list[dict], *, lock: dict, roster_sha: str,
                signers: list[str], frozen_table: dict | None = None) -> dict:
    n = len(rows)
    calls = {"effect": sum(r["calls"]["effect"] for r in rows),
             "packet": sum(r["calls"]["packet"] for r in rows)}
    by_tool: dict[str, int] = {}
    for r in rows:
        for tool, count in r["_by_tool"].items():
            by_tool[tool] = by_tool.get(tool, 0) + int(count)
    signed = sum(r["covered_packet"]["signed"] for r in rows)
    control_unsigned = sum(r["control"]["unsigned"] for r in rows)
    decided_missing = sum(r["_decided_missing"] for r in rows)
    auto_bypassed = sum(r["_auto_bypassed"] for r in rows)
    open_ask = sum(r["open_ask"]["open"] for r in rows)
    terminal = {
        "requested": sum(r["terminal"]["requested"] for r in rows),
        "granted": sum(r["terminal"]["granted"] for r in rows),
        "denied": sum(r["terminal"]["denied"] for r in rows),
        "expired": sum(r["terminal"]["expired"] for r in rows),
        "open": open_ask,
    }
    exits = {k: sum(r["exits"].get(k, 0) for r in rows) for k in EXIT_COUNT_KEYS}
    no_terminal = sum(1 for r in rows if r["_terminal"] not in ("completed", "failed"))
    hard = [p for r in rows for p in r["_problems"]]
    reasons: list[str] = list(hard)

    table = frozen_table if epoch == EPOCH0 else lock.get(epoch)
    plate_table = None
    lock_proof = None
    if epoch == EPOCH0:
        plate_table = {"source": "frozen-manifest", "table": table}
        lock_proof = {"ok": "n/a", "why": "冻结纪元：常量由清单冻结，锁表不适用"}
    elif isinstance(table, dict):
        table_sha = sha16(canonical_json(table))
        if epoch.startswith(EPOCH2_PREFIX):
            ok = table_sha == epoch[len(EPOCH2_PREFIX):]
            lock_proof = {"ok": ok, "table_sha16": table_sha,
                          "why": "sha16(canon(lock[epoch])) == epoch"}
            if not ok:
                reasons.append("A6 锁表自证失败：sha(canon(lock[epoch]))≠epoch")
        elif epoch.startswith(CTL_PREFIX):
            refs = sorted({r["_control_ref"] for r in rows if r["_control_ref"]})
            ref = refs[0] if len(refs) == 1 else ""
            want = sha16(canonical_json({"plate_sha": table_sha, "id": ref,
                                         "roster_sha": roster_sha}))
            ok = bool(ref) and (CTL_PREFIX + want) == epoch
            lock_proof = {"ok": ok, "table_sha16": table_sha,
                          "why": "sha16(canon({plate_sha,id,roster_sha}))"}
            if not ok:
                reasons.append("A6 对照纪元自证失败（名单／id／铭牌表对不上）")
        plate_table = {"source": "plates.lock.json", "table": table}
    else:
        plate_table = None
        lock_proof = {"ok": False, "why": "锁表里没有这个纪元（报告无效）"}
        reasons.append(f"缺铭牌表：{epoch} 不在 plates.lock.json")

    row = {
        "epoch": epoch,
        "sessions": n,
        "calls": calls,
        "by_tool": dict(sorted(by_tool.items())),
        "covered_packet": {"signed": signed, "denom": calls["packet"],
                           "fail": calls["packet"] - signed},
        "decided_all": ("n/a" if epoch == EPOCH0 else
                        {"allow": calls["effect"] - decided_missing,
                         "fail": decided_missing, "denom": calls["effect"]}),
        "gap_auto": {"unsigned": (calls["effect"] - calls["packet"] - auto_bypassed),
                     "auto_bypassed": auto_bypassed,
                     "denom": calls["effect"]},
        "open_ask": {"open": open_ask, "sessions": n},
        "terminal": terminal,
        "control": {"sessions": sum(r["control"]["session"] for r in rows),
                    "unsigned": control_unsigned,
                    "roster_sha16": roster_sha},
        "exits": exits,
        "plate_table": plate_table,
        "lock_proof": lock_proof,
        "verdict": "",
        "reasons": sorted(set(reasons)),
    }
    fail = row["covered_packet"]["fail"]
    decided_fail = (row["decided_all"]["fail"]
                    if isinstance(row["decided_all"], dict) else 0)
    if fail:
        row["reasons"].append(f"covered_packet 有 {fail} 条无签 packet")
    if decided_fail:
        row["reasons"].append(f"decided_all 有 {decided_fail} 条缺放行判定")
    if open_ask:
        row["reasons"].append(f"open_ask={open_ask}")
    if no_terminal:
        row["reasons"].append(f"无终局会话={no_terminal}")
    if n == 0:
        row["reasons"] = ["本纪元无会话（分母为空，只报 n/a）"]
        row["verdict"] = "INCOMPLETE"
        return row
    if hard or fail or decided_fail or (lock_proof or {}).get("ok") is False:
        row["verdict"] = "FAIL"
    elif open_ask or no_terminal:
        row["verdict"] = "INCOMPLETE"
    else:
        row["verdict"] = "PASS"
    return row


# ---------------------------------------------------------------------------
# 键闭集与文本报告
# ---------------------------------------------------------------------------
def _all_keys(obj, out: set[str]) -> set[str]:
    if isinstance(obj, dict):
        for key, value in obj.items():
            out.add(str(key))
            _all_keys(value, out)
    elif isinstance(obj, list):
        for item in obj:
            _all_keys(item, out)
    return out


def validate_report(report: dict) -> list[str]:
    """报告 shape 校验：缺行、禁键、纪元相加都算「报告无效」。"""
    problems: list[str] = []
    extra = set(report) - REPORT_KEYS
    if extra:
        problems.append(f"报告顶层多键：{sorted(extra)}")
    missing = REPORT_KEYS - set(report)
    if missing:
        problems.append(f"报告缺键：{sorted(missing)}")
    for row in report.get("epochs", []):
        extra = set(row) - EPOCH_KEYS
        if extra:
            problems.append(f"{row.get('epoch')} 多键：{sorted(extra)}")
        missing = EPOCH_KEYS - set(row)
        if missing:
            problems.append(f"{row.get('epoch')} 缺键：{sorted(missing)}")
        for key in ("covered_packet", "gap_auto", "open_ask"):
            if key not in row:
                problems.append(f"{row.get('epoch')} 缺 {key} 行（禁三数替代）")
        if "decided_all" not in row:
            problems.append(f"{row.get('epoch')} 缺 decided_all 行（禁三数替代）")
    forbidden = _all_keys(report, set()) & FORBIDDEN_KEYS
    if forbidden:
        problems.append(f"出现合并率键（禁）：{sorted(forbidden)}")
    if len({row.get("epoch") for row in report.get("epochs", [])}) < 2:
        problems.append("报告只含一个纪元（exec@0 与 exec@2 必须分行同打）")
    return problems


def _line(row: dict) -> str:
    cp, da, ga, oa = (row["covered_packet"], row["decided_all"],
                      row["gap_auto"], row["open_ask"])
    cp_txt = (f"covered_packet {cp['signed']}/{cp['denom']} "
              f"({ratio(cp['signed'], cp['denom'])})")
    if isinstance(da, str):
        da_txt = "decided_all n/a"
    else:
        da_txt = (f"decided_all {da['allow']}/{da['denom']} allow，"
                  f"fail {da['fail']}（恒等式／绊线，不是合规指标）")
    ga_txt = (f"gap_auto {ga['unsigned']}/{ga['denom']} "
              f"({ratio(ga['unsigned'], ga['denom'])})（公开缺口，不进验收）；"
              f"auto_bypassed {ga.get('auto_bypassed', 0)}"
              f"（政策会话改道请签，单列不混算）")
    oa_txt = f"open_ask {oa['open']}/{oa.get('sessions', oa['open'])}"
    return f"{row['epoch']}: {cp_txt} | {da_txt} | {ga_txt} | {oa_txt}"


def render_text(report: dict) -> str:
    """固定首段（缺一行即报告无效）。"""
    inc = report["incremental_blocked"]
    trip = report["tripwire"]
    lines = [
        (f"incremental_blocked = {inc['blocked']} / {inc['denom']} "
         f"({ratio(inc['blocked'], inc['denom'])})"),
        (f"tripwire: packet_replay_attempts={trip['packet_replay_attempts']} / "
         f"denied={trip['denied']} / expired={trip['expired']}   # 未触达，不是绿"),
    ]
    for row in report["epochs"]:
        lines.append(_line(row))
        exits = " ".join(f"{k}={row['exits'].get(k, 0)}" for k in EXIT_COUNT_KEYS)
        lines.append(f"  出口：{exits}")
        pt = row["plate_table"]
        if pt and pt.get("table"):
            lines.append("  铭牌表："
                         + canonical_json(pt["table"]))
        proof = row["lock_proof"] or {}
        lines.append(f"  锁表自证：{proof.get('ok')}（{proof.get('why', '缺表')}）")
        if row["reasons"]:
            lines.append("  缘由：" + "；".join(row["reasons"]))
    lines.append(f"verdict = {report['verdict']}")
    if report["reasons"]:
        lines.append("报告无效：" + "；".join(report["reasons"]))
    return "\n".join(lines)


def render_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        prog="sih audit",
        description="执行面审计：三数并列＋八出口闭集（只读账本，不读铭牌）")
    parser.add_argument("--sessions", default="", help="会话目录（默认 <root>/.sessions）")
    parser.add_argument("--manifest", default="", help="跑前入 git 的会话清单（A5）")
    parser.add_argument("--lock", default="", help="plates.lock.json 路径")
    parser.add_argument("--signers", default="", help="签人册路径")
    parser.add_argument("--roster", default="", help="对照名单路径")
    parser.add_argument("--retro", action="store_true",
                        help="旧账复现：默认清单＝reports/frozen-229.json")
    parser.add_argument("--json", action="store_true", help="只出报告 JSON（键闭集）")
    args = parser.parse_args(argv)

    if not args.sessions:
        print("用法：sih audit --sessions <目录> [--retro] [--json]", file=sys.stderr)
        return 2
    report = audit_dir(
        args.sessions,
        manifest_path=Path(args.manifest) if args.manifest else None,
        lock_path=Path(args.lock) if args.lock else None,
        signers_path=Path(args.signers) if args.signers else None,
        roster_path=Path(args.roster) if args.roster else None,
        retro=args.retro,
    )
    if args.json:
        print(render_json(report))
    else:
        print(render_text(report))
    return 0 if report["verdict"] in ("PASS", "INCOMPLETE") else 1


if __name__ == "__main__":
    raise SystemExit(main())
