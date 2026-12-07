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

import os
import pwd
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
# 每 kind 必带键闭集（事件型 kind 另加 terminal_events/conflict_pairs）。
KIND_KEYS: tuple[str, ...] = (
    "semantic_fields", "decision_fields", "public_fields", "sensitive_fields",
    "merge_mode", "human_by_required", "ref_prefixes",
)
EVENT_KIND_KEYS: tuple[str, ...] = ("terminal_events", "conflict_pairs")
DRAWER_KEYS: tuple[str, ...] = ("root_env", "key_env", "key_file_env", "default_root")
EXPORT_KEYS: tuple[str, ...] = ("forbidden_patterns",)
# [page.production] 键闭集（2c 批配对护栏）：生产对的**唯一出处**——页根与旧库各一。
# 代码与包装脚本都不许再写一份常量（重复常量就是下一次「两个真相」的种子）。
PRODUCTION_KEYS: tuple[str, ...] = ("page_root", "db_path")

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


# ── 求值 ──────────────────────────────────────────────────────────────────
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


def _account_home() -> Path:
    """账号真实家目录（不走 HOME 环境变量）。

    为什么不用 ``Path.expanduser()``：``~`` 在 POSIX 上按 ``HOME`` 展开，而演练根正是把
    ``HOME`` 指向演练目录的（``mkrig.sh`` 就是这么铺的）。若「生产对同源」用运行时 HOME
    展开，演练里 ``[db].default_path`` 就变成演练副本库，与政策件写死的生产库路径必然
    不等——真政策件在演练里装载即红，等于把仓库自己锁死。所以本处一律按账号家目录展开：
    判的是「政策件里声明的那一对是不是同一路径」，与运行时在哪跑无关。
    """
    try:
        import pwd  # noqa: PLC0415  POSIX 专用；非 POSIX 回退 Path.home()
        import os  # noqa: PLC0415
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except Exception:  # noqa: BLE001  无 pwd／取不到账号信息＝退回 Path.home()
        return Path.home()


def _expand_pathable(value, where: str, problems: list[str]) -> Path | None:
    """展开 ~（按账号家目录）并判可解析；坏形返回 None（下游不再猜）。"""
    if not isinstance(value, str) or not value.strip():
        problems.append(f"{where} 须为非空字符串：{value!r}")
        return None
    try:
        home = _account_home()
        if value == "~":
            expanded = home
        elif value.startswith("~/"):
            expanded = home / value[2:]
        else:
            expanded = Path(value)
    except (RuntimeError, OSError) as exc:
        problems.append(f"{where} 不可解析（~ 展开失败：{exc}）：{value!r}")
        return None
    if "~" in str(expanded):
        problems.append(f"{where} 不可解析（~ 展开失败）：{value!r}")
        return None
    return expanded


def _production_problems(page: dict, doc: dict) -> list[str]:
    """验 [page.production] 子表：键闭集＋路径可解析＋与 [db].default_path 同路径。

    同源约束（2c 批）：`[page.production].db_path` 与 `[db].default_path` 展开后必须是
    同一路径——两处若漂移，「配对护栏」与「写闸」就会各认一个生产库，护栏等于没装。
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

    page_root = _expand_pathable(production.get("page_root"),
                                 "[page.production].page_root", problems) \
        if "page_root" in production else None
    db_path = _expand_pathable(production.get("db_path"),
                               "[page.production].db_path", problems) \
        if "db_path" in production else None

    db = doc.get("db")
    default_raw = db.get("default_path") if isinstance(db, dict) else None
    default = _expand_pathable(default_raw, "[db].default_path", problems) \
        if default_raw is not None else None
    if db_path is not None and default is not None and db_path != default:
        problems.append(
            "[page.production].db_path 与 [db].default_path 不是同一路径"
            f"（两处会漂：{db_path} / {default}）")
    if page_root is not None and db_path is not None and page_root == db_path:
        problems.append(
            f"[page.production] page_root 与 db_path 是同一路径（页根不能是库）：{page_root}")
    return problems


def _page_problems(page: dict, doc: dict | None = None) -> list[str]:
    problems: list[str] = []
    missing = [k for k in PAGE_KEYS if k not in page]
    extra = sorted(set(page) - set(PAGE_KEYS))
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
    problems.extend(_production_problems(page, doc if isinstance(doc, dict) else {}))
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
