#!/usr/bin/env python3
"""活页账政策件装载与求值（page_ledger.policy）——判据住 core/law/ledger-policy.toml 的 [page] 段。

授权链：experiments/rigs/spec-page-ledger-v1.md §4（活页账 v1 施工契约，A2 席）→ 本件 →
        runtime/tests/test_page_ledger_policy.py（考题面）。

边界：
- 只装载/只验 [page] 段；[db]/[chain]/[streams] 归 py/ledgerdb.py 管，旧装载面一字不改。
- 装载即验（fail-closed）：缺段／缺键／多键／kind 越闭集／public 与 sensitive 交叠／
  semantic 或 decision 字段不在 public 内／observation 的 semantic 掺结果／事件对越 terminal
  闭集／ref 前缀越闭集——一律拒载；不猜、不兜底、不静默降级。
- 零第三方依赖（tomllib 为标准库）。

对外接口（spec §4.3）：
    load_policy(path=None) -> dict                  # 装载并验 [page] 段，fail-closed
    kind_rule(policy, kind) -> dict
    public_fields(policy, kind) -> tuple[str, ...]
    semantic_fields(policy, kind) -> tuple[str, ...]
    decision_fields(policy, kind) -> tuple[str, ...]

policy 参数既接受 load_policy 返回的全文（含 "page" 键），也接受 [page] 段本身
（含 "kinds" 键）——两种形都按同一套闭集口径求值，不猜第三种形。
"""
from __future__ import annotations

import json
import os
import pwd
import sys
import tomllib
from pathlib import Path


try:  # errors 件由 A1 席并行交付；未落地时用同名替身承接（落地后自动改用真类）。
    from .errors import PageLedgerError
except ImportError:  # pragma: no cover - 合并 A1 后本分支不再触发
    class PageLedgerError(RuntimeError):
        """活页账失败关闭（fail-closed）——判据不合即拒，不猜、不兜底、不静默降级。"""


ROOT = Path(__file__).resolve().parents[2]
POLICY_PATH = ROOT / "core" / "law" / "ledger-policy.toml"

# kind 闭集（spec §4.2 表；v1 九件＋v2 波三 E 席签收六件＋W2 冻结水位线一件，
# 多一件少一件都拒载）。cutover＝冻结水位线页（旧库冻结那一刻的档案锚，W2 2026-12-04）。
KINDS: tuple[str, ...] = (
    "gate_run", "lease_event", "taskbook_run", "work_dispatch", "work_result",
    "batch_manifest", "checkpoint", "conflict_resolved", "genesis", "cutover",
    "signoff_human", "signoff_auto", "signoff_evidence", "signoff_delegated",
    "signoff_process", "signoff_retract",
)
# 冻结水位线覆盖的三条流（档案面与活动面的分界口径；migrate.MIGRATED_STREAMS 同源）。
CUTOVER_STREAMS: tuple[str, ...] = ("gate", "lease", "taskbook-runs")
# 水位条目键闭集（每流一条；缺一/多一即红——水位形状由本件机械判，代码不猜）。
WATERMARK_KEYS: tuple[str, ...] = ("stream", "rows", "legacy_rows", "max_seq", "last_hash")
# 合并策略闭集：观察／裁决页／工作号／人工裁决／控制页。
MERGE_MODES: tuple[str, ...] = ("observation", "decision", "work", "adjudication", "control")
# refs 前缀闭集（spec §4.2：「commit/gates_sha/run/lease/page/archive/work/spec」）。
REF_PREFIXES: tuple[str, ...] = (
    "archive", "commit", "gates_sha", "lease", "page", "run", "spec", "work",
)
# 事件型 kind：另带 terminal_events（终局事件闭集）与 conflict_pairs（冲突对）。
EVENT_KINDS: tuple[str, ...] = ("lease_event", "taskbook_run")

# [page] 段键闭集：14 个标量 + 3 个子表（W2 冻结批新增 cutover_kind 指针）＋
# production 子表（2c 批配对护栏：生产对唯一出处；见 runtime/tests/test_page_ledger_pairing.py）。
PAGE_KEYS: tuple[str, ...] = (
    "version", "canon", "hash", "batch_control", "genesis_kind", "manifest_kind",
    "checkpoint_kind", "conflict_kind", "cutover_kind", "normalization_version",
    "checkpoint_every_batches", "by_names", "human_names", "agent_names",
    "drawer", "export", "kinds", "production",
)
# [page] 段**独立校验**键（不并进主键闭集：模式段有自己的验法）。
#   mode＝账本读面／写面模式（R97.1）——**R98.4 起不许缺席**（缺席即红，见 _mode_problems）；
#   段在则键闭集＋值域闭集，越界即红，不静默回落。
PAGE_OPTIONAL_KEYS: tuple[str, ...] = ("mode",)
# 每 kind 必带键闭集（事件型 kind 另加 terminal_events/conflict_pairs）。
KIND_KEYS: tuple[str, ...] = (
    "semantic_fields", "decision_fields", "public_fields", "sensitive_fields",
    "merge_mode", "human_by_required", "ref_prefixes",
)
EVENT_KIND_KEYS: tuple[str, ...] = ("terminal_events", "conflict_pairs")
DRAWER_KEYS: tuple[str, ...] = ("root_env", "key_env", "key_file_env", "default_root")
EXPORT_KEYS: tuple[str, ...] = ("forbidden_patterns",)
# [page.production] 键闭集（2c 批配对护栏）：生产对的**唯一出处**——所属的家、页根、旧库。
# 代码与包装脚本都不许再写一份常量（重复常量就是下一次「两个真相」的种子）。
# home＝生产对**按哪个家展开**（绝不按进程 HOME：HOME 可被重定向，护栏不许被环境摆动）。
PRODUCTION_KEYS: tuple[str, ...] = ("home", "page_root", "db_path")

# ── 账本读面／写面模式（R97.1；判据住法源数据件，代码只求值） ─────────────
# 旧**模式**旗（已作废）：SIH_PAGE_LEDGER／SIH_PAGE_LEDGER_READ／SIH_SIGNOFF_PAGE_LEDGER／
# SIH_SIGNOFF_PAGE_READ。模式不再由环境变量决定：环境里有任一枚即红（报出旗名与改法
# 「走法源或 sih ledger-launch」）——有人 export 了旧旗以为双写开着，其实没开；拒比忽略老实。
#
# 位置旗（SIH_LEDGER_HOME／SIH_LEDGER_DB）**不在此列**：页根与库路是「账在哪」，照既有
# 登记走（R97.4：位置类旗不改语义、没登记的名字不许读）；它们决定页落哪、库落哪，不决定模式。
# 经总台正门时位置旗必须走正门选项（--ledger-page-root／--ledger-db），继承来的由正门拒。
OLD_MODE_ENV_FLAGS: tuple[str, ...] = (
    "SIH_PAGE_LEDGER", "SIH_PAGE_LEDGER_READ",
    "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
)
# 会话级覆盖的**唯一**通道（总台正门 ledger-launch 写入；程序本体只认这一个变量）。
SESSION_MODE_ENV = "SIH_LEDGER_MODE_SESSION"
# [page.mode] 段键闭集：两个模式字段 + 会话通道的登记名（本批**不预置分流段**——
# 四条流同受两个字段管；确有分流需要时在本段里显式写数据，不许靠环境变量）。
MODE_KEYS: tuple[str, ...] = ("read_mode", "write_mode", "session_env")
# 模式值域闭集。
READ_MODES: tuple[str, ...] = ("legacy", "page_ledger")
WRITE_MODES: tuple[str, ...] = ("legacy_only", "dual_write", "page_ledger_only")
# 字段缺省值（R98.4 之后**段不可缺席**：段在、个别字段缺＝按字段缺省；段缺席＝装载即红）。
DEFAULT_READ_MODE = "legacy"
DEFAULT_WRITE_MODE = "legacy_only"
DEFAULT_SESSION_ENV = SESSION_MODE_ENV
# 留痕已印标记（同一进程只印一次：stderr 首行留给最要紧的那一行）。
_TRACE_PRINTED: list[bool] = []
# 未接线的模式值：被选中＝装载即红「未接线」，不许当成别的模式跑、不许静默回落。
# （R98.5 只写页账接线已落：page_ledger_only 四条流接齐，名单置空；机制留着——
#  以后再有「只立值域、未接线」的值仍走这里。）
UNWIRED_WRITE_MODES: tuple[str, ...] = ()

# 常量闭集（v1 只认这一套；改算法＝改版本，不在 v1 内静默扩）。
PAGE_VERSIONS: tuple[str, ...] = ("page-v1",)
CANON_MODES: tuple[str, ...] = ("json-sort-utf8",)
HASHES: tuple[str, ...] = ("sha256",)
NORMALIZATION_VERSIONS: tuple[str, ...] = ("wk-v1",)


# ── 装载 ──────────────────────────────────────────────────────────────────
def load_policy(path=None) -> dict:
    """装载 ledger-policy.toml 并即验 [page] 段；不合即抛 PageLedgerError（fail-closed）。

    path=None ＝读仓内默认件 core/law/ledger-policy.toml；给路径则读该件（测试与多库场景）。
    返回全文（[db]/[chain]/[streams]/[page] 原样），只对 [page] 段做验——旧段归 ledgerdb 验。
    """
    p = Path(path) if path is not None else POLICY_PATH
    p = p if p.is_absolute() else (Path.cwd() / p)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise PageLedgerError(f"政策件装载红（fail-closed）：缺件 {p}（{exc}）") from exc
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PageLedgerError(f"政策件装载红（fail-closed）：TOML 解析失败：{exc}") from exc
    page = doc.get("page")
    if not isinstance(page, dict):
        raise PageLedgerError(f"政策件装载红（fail-closed）：缺 [page] 段（{p}）")
    problems = _page_problems(page, doc)
    if problems:
        raise PageLedgerError("政策件装载红（fail-closed）：" + "；".join(problems))
    return doc


# ── 求值点：账本读面／写面模式（R97.2：唯一一处求值） ─────────────────────
# 模式政策件的**装载面**（缺省＝本件的政策件；测试与演练可注入别的政策件——
# 判据仍只从政策件文档取，零改常量）。这是「模式从哪本政策件来」的唯一接缝。
_MODE_POLICY_LOADER = None


def set_mode_policy_loader(loader) -> None:
    """设模式政策件的装载面（None＝复位为默认）。返回旧装载面（便于复原）。"""
    global _MODE_POLICY_LOADER
    previous = _MODE_POLICY_LOADER
    _MODE_POLICY_LOADER = loader
    return previous


def resolve_mode(policy=None, *, environ=None, loader=None) -> dict:
    """求值账本读面／写面模式——**唯一求值点**（R97.2）。

    判据源（顺序）：
      1. 法源数据件 `core/law/ledger-policy.toml` 的 `[page.mode]` 段——**段缺席＝红**
         （R98.4 缺席即红：法源没写就是没定，不许悄悄按旧路跑）；段在时字段缺＝按字段
         缺省（read_mode=legacy／write_mode=legacy_only）。
      2. 会话级覆盖：**只认** `SIH_LEDGER_MODE_SESSION` 一个登记过的变量（总台正门
         `ledger-launch` 写入；内容带 read_mode／write_mode／ticket／by／at）。
         覆盖必须带**非空 ticket**（没有＝红）——没有票的覆盖不许生效。

    旧**四枚**模式旗（SIH_PAGE_LEDGER／SIH_PAGE_LEDGER_READ／SIH_SIGNOFF_PAGE_LEDGER／
    SIH_SIGNOFF_PAGE_READ／SIH_LEDGER_HOME）**彻底不读**：环境里有任一枚即红
    （报出旗名与改法「走法源或 sih ledger-launch」）——有人 export 了旧旗以为双写开着，
    其实没开；拒比忽略老实。

    返回 {"read_mode": str, "write_mode": str, "source": "policy"|"session",
          "ticket": str|None}。
    """
    env = os.environ if environ is None else environ
    _reject_old_mode_flags(env)
    if policy is not None:
        doc = policy
    else:
        doc = (loader or _MODE_POLICY_LOADER or load_policy)()
    page = _page_section(doc)
    mode = page.get("mode")
    if not isinstance(mode, dict):
        raise PageLedgerError(
            "账本模式未定：[page.mode] 段缺席（R98.4 缺席即红）——"
            "法源 core/law/ledger-policy.toml 必须写 read_mode／write_mode，不许按旧路跑")
    read_mode = str(mode.get("read_mode") or DEFAULT_READ_MODE)
    write_mode = str(mode.get("write_mode") or DEFAULT_WRITE_MODE)
    session_env = str(mode.get("session_env") or DEFAULT_SESSION_ENV)
    if read_mode not in READ_MODES:
        raise PageLedgerError(
            f"[page.mode].read_mode 越闭集 {list(READ_MODES)}：{read_mode!r}")
    if write_mode not in WRITE_MODES:
        raise PageLedgerError(
            f"[page.mode].write_mode 越闭集 {list(WRITE_MODES)}：{write_mode!r}")
    if write_mode in UNWIRED_WRITE_MODES:
        raise PageLedgerError(
            f"[page.mode].write_mode={write_mode!r} 未接线（本批只立值域）"
            "——红停，不许当成别的模式跑、不许静默回落")
    source = "policy"
    ticket = None
    raw = str(env.get(session_env, "") or "").strip()
    if raw:
        override = _parse_session_override(raw, session_env)
        if override.get("read_mode"):
            value = str(override["read_mode"])
            if value not in READ_MODES:
                raise PageLedgerError(
                    f"{session_env} 的 read_mode 越闭集 {list(READ_MODES)}：{value!r}")
            read_mode = value
        if override.get("write_mode"):
            value = str(override["write_mode"])
            if value not in WRITE_MODES:
                raise PageLedgerError(
                    f"{session_env} 的 write_mode 越闭集 {list(WRITE_MODES)}：{value!r}")
            if value in UNWIRED_WRITE_MODES:
                raise PageLedgerError(
                    f"{session_env} 的 write_mode={value!r} 未接线（本批只立值域）"
                    "——红停，不许当成别的模式跑、不许静默回落")
            write_mode = value
        ticket = str(override.get("ticket") or "").strip()
        if not ticket:
            raise PageLedgerError(
                f"{session_env} 的会话覆盖缺 ticket（必须非空）——红停："
                "会话级覆盖必须凭授权单号（--ticket）才生效")
        source = "session"
        _print_session_trace(env, override, ticket, read_mode, write_mode)
    return {"read_mode": read_mode, "write_mode": write_mode,
            "source": source, "ticket": ticket}


def _print_session_trace(env, override: dict, ticket: str, read_mode: str,
                         write_mode: str) -> None:
    """会话级覆盖的留痕（**辅助面**）：子程序读到覆盖时在 stderr 印一行。

    留痕的**正门**在总台正门 `ledger-launch`：它在起子程序**之前**自己印一行
    （stderr 首行），子程序印不印都不影响留痕存在——本函数只是子程序侧的同内容复述
    （同源内容：会话覆盖载荷里的 read_mode／write_mode／ticket／by／at），没有第二条通道。
    """
    if _TRACE_PRINTED:
        return
    by = str(override.get("by") or "未署actor")
    at = str(override.get("at") or "")
    print(f"[账本模式·会话级覆盖] ticket={ticket} "
          f"read_mode={read_mode} write_mode={write_mode} by={by} at={at}",
          file=sys.stderr, flush=True)
    _TRACE_PRINTED.append(True)


def session_override_receipt(environ=None) -> dict:
    """回执里的会话级覆盖字段（R97.3）：有覆盖⇒{"ledger_mode_override": {...}}；无⇒{}。

    子程序**不用改回执逻辑**：回执 emit 时把这件并进 payload 即可（并法见调用点注释）。
    本函数**顺带触发留痕**（读到覆盖即在 stderr 印一行）——回执面与留痕面同源，
    免得「有覆盖但某条路径没求值模式 ⇒ 留痕漏印」。
    """
    env = os.environ if environ is None else environ
    raw = str(env.get(DEFAULT_SESSION_ENV, "") or "").strip()
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    ticket = str(payload.get("ticket") or "").strip()
    _print_session_trace(env, payload, ticket,
                         str(payload.get("read_mode") or ""),
                         str(payload.get("write_mode") or ""))
    return {"ledger_mode_override": {
        "read_mode": payload.get("read_mode"),
        "write_mode": payload.get("write_mode"),
        "ticket": payload.get("ticket"),
        "by": payload.get("by"),
        "at": payload.get("at"),
    }}


def receipt_with_mode(payload: dict, environ=None) -> dict:
    """回执载荷并入会话级覆盖字段（有覆盖才并；无覆盖⇒原样返回）。

    子程序回执行**不用改**：调用点只需把本件的结果并进 payload（见各 emit 处注释）。
    """
    extra = session_override_receipt(environ)
    if extra:
        payload.update(extra)
    return payload


def _reject_old_mode_flags(env) -> None:
    """环境里有旧**四枚**模式旗任一即红（报出旗名与改法）——旧旗彻底不读、不静默忽略。

    位置旗（SIH_LEDGER_HOME／SIH_LEDGER_DB）**不在此列**：它们答的是「账在哪」，
    照既有登记读（R97.4），不决定模式；经总台正门时由正门选项给、继承来的由正门拒。
    """
    for name in OLD_MODE_ENV_FLAGS:
        if name in env:
            raise PageLedgerError(
                f"旧模式旗已作废：{name}（不再由环境变量决定读面／写面）——"
                "改法：走法源 core/law/ledger-policy.toml 的 [page.mode] 段，"
                "或经正门 sih ledger-launch --ledger-mode 键=值 --ticket <授权单号>")


def _parse_session_override(raw: str, env_name: str) -> dict:
    """解析会话覆盖载荷（JSON 对象）：read_mode／write_mode／ticket／by／at。"""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PageLedgerError(f"{env_name} 内容不是合法 JSON：{exc}") from exc
    if not isinstance(payload, dict):
        raise PageLedgerError(f"{env_name} 内容必须是 JSON 对象")
    extra = sorted(set(payload) - {"read_mode", "write_mode", "ticket", "by", "at"})
    if extra:
        raise PageLedgerError(f"{env_name} 多键 {extra}（键闭集）")
    return payload


# ── 求值：模式来源（法源段 ／ 会话覆盖） ────────────────────────────────
def _page_section(policy) -> dict:
    """取 [page] 段：接受全文（有 "page" 键）或段本身（有 "kinds" 键）。"""
    if not isinstance(policy, dict):
        raise PageLedgerError(f"政策件不是表（实得 {type(policy).__name__}）")
    page = policy.get("page")
    if isinstance(page, dict):
        return page
    if "kinds" in policy and "version" in policy:
        return policy
    raise PageLedgerError("政策件缺 [page] 段（fail-closed）")


def kind_rule(policy: dict, kind: str) -> dict:
    """取某 kind 的规则表；kind 不在闭集即拒。"""
    page = _page_section(policy)
    kinds = page.get("kinds")
    if not isinstance(kinds, dict):
        raise PageLedgerError("政策件 [page.kinds] 缺段或不是表（fail-closed）")
    if not isinstance(kind, str) or kind not in kinds:
        raise PageLedgerError(f"kind 越闭集：{kind!r}（已声明：{sorted(kinds)}）")
    rule = kinds[kind]
    if not isinstance(rule, dict):
        raise PageLedgerError(f"[page.kinds.{kind}] 不是表（fail-closed）")
    return rule


def _fields(policy: dict, kind: str, key: str) -> tuple[str, ...]:
    rule = kind_rule(policy, kind)
    value = rule.get(key)
    if not isinstance(value, list) or not value or not all(isinstance(x, str) for x in value):
        raise PageLedgerError(
            f"[page.kinds.{kind}].{key} 缺键／为空／不是字符串列表（先过 load_policy）")
    return tuple(value)


def public_fields(policy: dict, kind: str) -> tuple[str, ...]:
    """该 kind 的页面公开键闭集（按政策件声明顺序）。"""
    return _fields(policy, kind, "public_fields")


def semantic_fields(policy: dict, kind: str) -> tuple[str, ...]:
    """该 kind 的 semantic_id 入算字段（按政策件声明顺序）。"""
    return _fields(policy, kind, "semantic_fields")


def decision_fields(policy: dict, kind: str) -> tuple[str, ...]:
    """该 kind 的 decision_hash 入算字段（按政策件声明顺序）。"""
    return _fields(policy, kind, "decision_fields")


# ── 装载即验：内部校验件 ───────────────────────────────────────────────────
def _name_list(cfg: dict, key: str, where: str, problems: list[str],
               *, allow_empty: bool = False) -> list[str] | None:
    """取字符串列表并验：非空、元素为非空字符串、无重复。坏形返回 None（不再做下游判断）。"""
    if key not in cfg:
        problems.append(f"{where} 缺键 {key}")
        return None
    value = cfg[key]
    if not isinstance(value, list):
        problems.append(f"{where}.{key} 不是列表")
        return None
    if not value and not allow_empty:
        problems.append(f"{where}.{key} 为空")
    seen: set[str] = set()
    bad = False
    for item in value:
        if not isinstance(item, str) or not item.strip():
            problems.append(f"{where}.{key} 含非字符串或空白元素：{item!r}")
            bad = True
        elif item in seen:
            problems.append(f"{where}.{key} 含重复元素 {item!r}")
            bad = True
        else:
            seen.add(item)
    return None if bad else list(value)


def _closed_constant(page: dict, key: str, allowed: tuple[str, ...],
                     problems: list[str]) -> None:
    value = page.get(key)
    if not isinstance(value, str) or value not in allowed:
        problems.append(f"[page].{key} 越闭集 {list(allowed)}：{value!r}")


def _expand_under_home(value: str, home: Path, where: str,
                       problems: list[str]) -> Path | None:
    """路径按**声明的 home**展开（绝不用进程 HOME／expanduser）。"""
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{where} 须为非空字符串：{value!r}")
        return None
    if value == "~":
        expanded = home
    elif value.startswith("~/"):
        expanded = home / value[2:]
    elif value.startswith("~"):
        problems.append(f"{where} 只认 ~ 与 ~/ 开头（不支持 ~user 形）：{value!r}")
        return None
    else:
        expanded = Path(value)
    if not expanded.is_absolute():
        problems.append(f"{where} 展开后不是绝对路径：{value!r} → {expanded}")
        return None
    return expanded


def _production_problems(page: dict, doc: dict) -> list[str]:
    """验 [page.production] 子表：键闭集＋声明 home＋路径＋与 [db].default_path 同源。

    **HOME 敏感性（Lead 复审 2026-12-07 抓的真缺陷）**：`[db].default_path` 是
    ``~/.sih/sihankor/ledger.sqlite``（HOME 敏感），`[page.production].db_path` 若是绝对
    字面量，则同一份政策件在不同 HOME 下「一致性」结论不同——只要把 HOME 重定向，配对
    护栏对「哪个是生产库」的判断就可能偏移，而护栏的全部意义正是不许被环境摆动。
    故生产对**自带「所属的家」**（``[page.production].home``）：本件的一切展开只按这个
    声明的 home，**绝不读进程 HOME**；符号链接解析仍走真实文件系统（那才是对的）。
    """
    problems: list[str] = []
    production = page.get("production")
    if not isinstance(production, dict):
        return ["[page.production] 缺段或不是表"]
    missing = [k for k in PRODUCTION_KEYS if k not in production]
    extra = sorted(set(production) - set(PRODUCTION_KEYS))
    if missing:
        problems.append(f"[page.production] 缺键 {missing}")
    if extra:
        problems.append(f"[page.production] 多键 {extra}（键闭集）")

    home: Path | None = None
    if "home" in production:
        raw_home = production.get("home")
        if not isinstance(raw_home, str) or not raw_home.strip():
            problems.append(f"[page.production].home 须为非空字符串：{raw_home!r}")
        elif not Path(raw_home).is_absolute():
            problems.append(
                f"[page.production].home 须为绝对路径（不按进程 HOME 展开）：{raw_home!r}")
        else:
            candidate = Path(raw_home)
            if not candidate.is_dir():
                problems.append(
                    f"[page.production].home 不在盘（须是真实存在的目录）：{raw_home!r}")
            else:
                home = candidate

    if home is None:
        return problems  # 家不可用：其余路径无从按它展开，不再猜

    page_root = _expand_under_home(production.get("page_root"),
                                   home, "[page.production].page_root", problems) \
        if "page_root" in production else None
    db_path = _expand_under_home(production.get("db_path"),
                                 home, "[page.production].db_path", problems) \
        if "db_path" in production else None

    db = doc.get("db")
    default_raw = db.get("default_path") if isinstance(db, dict) else None
    default = _expand_under_home(default_raw, home, "[db].default_path", problems) \
        if default_raw is not None else None
    if db_path is not None and default is not None and db_path != default:
        problems.append(
            "[page.production].db_path 与 [db].default_path 按 [page.production].home "
            f"展开后不是同一路径（两处会漂：{db_path} / {default}）")
    if page_root is not None and db_path is not None and page_root == db_path:
        problems.append(
            f"[page.production] page_root 与 db_path 是同一路径（页根不能是库）：{page_root}")
    return problems


def _page_problems(page: dict, doc: dict | None = None) -> list[str]:
    problems: list[str] = []
    missing = [k for k in PAGE_KEYS if k not in page]
    extra = sorted(set(page) - set(PAGE_KEYS) - set(PAGE_OPTIONAL_KEYS))
    if missing:
        problems.append(f"[page] 缺键 {missing}")
    if extra:
        problems.append(f"[page] 多键 {extra}（键闭集）")

    _closed_constant(page, "version", PAGE_VERSIONS, problems)
    _closed_constant(page, "canon", CANON_MODES, problems)
    _closed_constant(page, "hash", HASHES, problems)
    _closed_constant(page, "normalization_version", NORMALIZATION_VERSIONS, problems)

    batch_control = page.get("batch_control")
    if (not isinstance(batch_control, str) or not batch_control.strip()
            or not batch_control.startswith("batch:")):
        problems.append(f"[page].batch_control 须为非空且以 batch: 开头的串：{batch_control!r}")

    every = page.get("checkpoint_every_batches")
    if not isinstance(every, int) or isinstance(every, bool) or every < 1:
        problems.append(f"[page].checkpoint_every_batches 须为 ≥1 的整数：{every!r}")

    by_names = _name_list(page, "by_names", "[page]", problems)
    human_names = _name_list(page, "human_names", "[page]", problems)
    agent_names = _name_list(page, "agent_names", "[page]", problems)
    if by_names is not None and human_names is not None:
        outside = sorted(set(human_names) - set(by_names))
        if outside:
            problems.append(f"[page].human_names 不在 by_names 内：{outside}")

    kinds = page.get("kinds")
    kinds_ok = isinstance(kinds, dict)
    if not kinds_ok:
        problems.append("[page.kinds] 缺段或不是表")
    else:
        declared = set(kinds)
        undeclared = sorted(declared - set(KINDS))
        missing_kinds = sorted(set(KINDS) - declared)
        if undeclared:
            problems.append(f"[page.kinds] kind 越闭集 {list(KINDS)}：{undeclared}")
        if missing_kinds:
            problems.append(
                f"[page.kinds] kind 缺件（闭集要求恰 {len(KINDS)} 件）：{missing_kinds}")
        for name in sorted(declared & set(KINDS)):
            problems.extend(_kind_problems(name, kinds[name]))
        if not undeclared and not missing_kinds:
            for pointer in ("genesis_kind", "manifest_kind", "checkpoint_kind",
                            "conflict_kind", "cutover_kind"):
                value = page.get(pointer)
                if isinstance(value, str) and value not in declared:
                    problems.append(f"[page].{pointer} 指向未声明 kind：{value!r}")

    drawer = page.get("drawer")
    if not isinstance(drawer, dict):
        problems.append("[page.drawer] 缺段或不是表")
    else:
        missing = [k for k in DRAWER_KEYS if k not in drawer]
        extra = sorted(set(drawer) - set(DRAWER_KEYS))
        if missing:
            problems.append(f"[page.drawer] 缺键 {missing}")
        if extra:
            problems.append(f"[page.drawer] 多键 {extra}（键闭集）")
        for key in ("root_env", "key_env", "key_file_env", "default_root"):
            value = drawer.get(key)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"[page.drawer].{key} 须为非空字符串：{value!r}")
        root = drawer.get("default_root")
        if isinstance(root, str) and root.strip():
            try:
                expanded = str(Path(root).expanduser())
            except RuntimeError as exc:
                problems.append(f"[page.drawer].default_root 不可解析（~ 展开失败：{exc}）：{root!r}")
            else:
                if "~" in expanded:
                    problems.append(f"[page.drawer].default_root 不可解析（~ 展开失败）：{root!r}")

    export = page.get("export")
    if not isinstance(export, dict):
        problems.append("[page.export] 缺段或不是表")
    else:
        missing = [k for k in EXPORT_KEYS if k not in export]
        extra = sorted(set(export) - set(EXPORT_KEYS))
        if missing:
            problems.append(f"[page.export] 缺键 {missing}")
        if extra:
            problems.append(f"[page.export] 多键 {extra}（键闭集）")
        _name_list(export, "forbidden_patterns", "[page.export]", problems)
    problems.extend(_mode_problems(page))
    problems.extend(_production_problems(page, doc if isinstance(doc, dict) else {}))
    return problems


def _mode_problems(page: dict) -> list[str]:
    """验 [page.mode] 段：**段缺席＝装载即红**（R98.4）＋键闭集＋值域闭集。

    段缺席不再取缺省：法源没写就是没定，不许悄悄按旧路跑。段在但缺键同样红
    （read_mode／write_mode 必须写全）。
    """
    if "mode" not in page:
        return ["[page.mode] 段缺席（R98.4 缺席即红：法源没写就是没定）"]
    mode = page.get("mode")
    if not isinstance(mode, dict):
        return ["[page.mode] 不是表"]
    problems: list[str] = []
    missing = [k for k in MODE_KEYS if k not in mode]
    extra = sorted(set(mode) - set(MODE_KEYS))
    if missing:
        problems.append(f"[page.mode] 缺键 {missing}")
    if extra:
        problems.append(f"[page.mode] 多键 {extra}（键闭集）")
    read_mode = mode.get("read_mode")
    if read_mode is not None and read_mode not in READ_MODES:
        problems.append(f"[page.mode].read_mode 越闭集 {list(READ_MODES)}：{read_mode!r}")
    write_mode = mode.get("write_mode")
    if write_mode is not None:
        if write_mode not in WRITE_MODES:
            problems.append(f"[page.mode].write_mode 越闭集 {list(WRITE_MODES)}：{write_mode!r}")
        elif write_mode in UNWIRED_WRITE_MODES:
            problems.append(
                f"[page.mode].write_mode={write_mode!r} 未接线（本批只立值域）"
                "——装载即红，不许当成别的模式跑、不许静默回落")
    return problems


def _kind_problems(name: str, cfg) -> list[str]:
    problems: list[str] = []
    where = f"[page.kinds.{name}]"
    if not isinstance(cfg, dict):
        return [f"{where} 不是表"]
    is_event = name in EVENT_KINDS
    required = KIND_KEYS + (EVENT_KIND_KEYS if is_event else ())
    missing = [k for k in required if k not in cfg]
    extra = sorted(set(cfg) - set(required))
    if missing:
        problems.append(f"{where} 缺键 {missing}")
    if extra:
        problems.append(f"{where} 多键 {extra}（键闭集）")

    semantic = _name_list(cfg, "semantic_fields", where, problems)
    decision = _name_list(cfg, "decision_fields", where, problems)
    public = _name_list(cfg, "public_fields", where, problems)
    sensitive = _name_list(cfg, "sensitive_fields", where, problems, allow_empty=True)

    if public is not None and sensitive is not None:
        overlap = sorted(set(public) & set(sensitive))
        if overlap:
            problems.append(f"{where} public_fields 与 sensitive_fields 交叠：{overlap}")
    if semantic is not None and public is not None:
        outside = sorted(set(semantic) - set(public))
        if outside:
            problems.append(f"{where} semantic_fields 不在 public_fields 内：{outside}")
    if decision is not None and public is not None:
        outside = sorted(set(decision) - set(public))
        if outside:
            problems.append(f"{where} decision_fields 不在 public_fields 内：{outside}")

    mode = cfg.get("merge_mode")
    if not isinstance(mode, str) or mode not in MERGE_MODES:
        problems.append(f"{where}.merge_mode 越闭集 {list(MERGE_MODES)}：{mode!r}")
    elif mode == "observation" and semantic is not None and decision is not None:
        leaked = sorted(set(semantic) & set(decision))
        if leaked:
            problems.append(
                f"{where} 观察类 semantic_fields 不得含结果（与 decision_fields 交叠）：{leaked}")

    if not isinstance(cfg.get("human_by_required"), bool):
        problems.append(f"{where}.human_by_required 不是布尔：{cfg.get('human_by_required')!r}")

    refs = _name_list(cfg, "ref_prefixes", where, problems)
    if refs is not None:
        outside = sorted(set(refs) - set(REF_PREFIXES))
        if outside:
            problems.append(f"{where}.ref_prefixes 越闭集 {list(REF_PREFIXES)}：{outside}")

    if is_event:
        terminal = _name_list(cfg, "terminal_events", where, problems)
        pairs = cfg.get("conflict_pairs")
        if not isinstance(pairs, list) or not pairs:
            problems.append(f"{where}.conflict_pairs 须为非空列表")
        elif terminal is not None:
            seen_pairs: set[tuple[str, str]] = set()
            for pair in pairs:
                if (not isinstance(pair, list) or len(pair) != 2
                        or not all(isinstance(p, str) and p.strip() for p in pair)):
                    problems.append(f"{where}.conflict_pairs 含坏冲突对：{pair!r}")
                    continue
                first, second = pair
                if first == second:
                    problems.append(f"{where}.conflict_pairs 冲突对两元素相同：{pair!r}")
                outside = [p for p in pair if p not in terminal]
                if outside:
                    problems.append(
                        f"{where}.conflict_pairs 越 terminal_events 闭集 {terminal}：{pair!r}")
                normalized = (first, second) if first <= second else (second, first)
                if normalized in seen_pairs:
                    problems.append(f"{where}.conflict_pairs 重复冲突对：{pair!r}")
                seen_pairs.add(normalized)
    return problems
