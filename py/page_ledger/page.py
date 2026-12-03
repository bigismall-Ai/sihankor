"""活页账 v1 页模型（page）——字段闭集、ID 公式、构建与校验。

按施工契约 §3 实现页体（存储／索引／DAG 不在此件）：
    PAGE_FIELDS        页字段闭集（必填 13＋选填 8；page_id 是自寻址字段，另算）
    build_page(...)    政策件字段声明 → 算 sid/dh → 组装页体 → 全量校验；不合即抛
    validate_page(...) 重算 sid/dh/page_id，查字段闭集／public 闭集／排序／格式；返回红单
    compute_page_id    页体（不含 page_id）→ "pg:" + sha256(canon(body))

硬规矩（spec §3.1／§3.2）：
  - semantic_key／decision 的键恰为政策件声明字段，且必须落在该 kind 的
    public_fields 闭集内（不得含敏感原文、不得含盐承诺）；
  - 观察类（merge_mode=observation）semantic_key 不含结果、不含运行身份，
    结果只进 decision（semantic/decision 字段不得交叠）；
  - public 一字段不多一字段不少；
  - refs／parents／resolves 按字典序排序去重；parents 只有 genesis 可空；
  - by 在 by_names；human_by_required 的 kind 还须落在 human_names；via 非空；
    on_behalf_of 若在必须在 human_names。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §3 → 本件
→ runtime/tests/test_page_ledger_page.py。
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from .canon import canonical_json, tagged_hash
from .errors import PageLedgerError

PAGE_ID_FIELD = "page_id"

PAGE_REQUIRED_FIELDS: tuple[str, ...] = (
    "v", "kind", "entity_key", "semantic_id", "decision_hash", "public",
    "refs", "parents", "by", "via", "ts", "origin", "batch_id",
)

PAGE_OPTIONAL_FIELDS: tuple[str, ...] = (
    "commitment", "content_ref", "derived_from", "attests", "supersedes",
    "resolves", "rerun_of", "on_behalf_of",
)

# 页字段闭集（不含自寻址的 page_id）：构建与校验都以它为准。
PAGE_FIELDS: tuple[str, ...] = PAGE_REQUIRED_FIELDS + PAGE_OPTIONAL_FIELDS

HASH_HEX_RE = re.compile(r"[0-9a-f]{64}")
TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
BATCH_PREFIX = "batch:"


# ── 政策件读取（只读，A2 的盘上政策件是唯一权威源；本件不另立判据） ──────────
def _page_cfg(policy: dict) -> dict:
    if not isinstance(policy, dict):
        raise PageLedgerError("政策件不是对象")
    cfg = policy.get("page")
    if not isinstance(cfg, dict):
        raise PageLedgerError("政策件缺 [page] 段")
    return cfg


def _kind_rule(policy: dict, kind: str) -> dict:
    cfg = _page_cfg(policy)
    kinds = cfg.get("kinds")
    if not isinstance(kinds, dict):
        raise PageLedgerError("政策件缺 [page.kinds] 段")
    rule = kinds.get(kind)
    if not isinstance(rule, dict):
        raise PageLedgerError(f"kind 不在政策件闭集：{kind!r}")
    return rule


def _declared(rule: dict, name: str) -> tuple[str, ...]:
    value = rule.get(name, ())
    if not isinstance(value, (list, tuple)):
        raise PageLedgerError(f"政策件字段 {name} 必须是字符串列表")
    return tuple(str(item) for item in value)


def _names(cfg: dict, name: str) -> tuple[str, ...]:
    value = cfg.get(name, ())
    if not isinstance(value, (list, tuple)):
        raise PageLedgerError(f"政策件 [page].{name} 必须是字符串列表")
    return tuple(str(item) for item in value)


def _sorted_str(values) -> list[str]:
    return sorted(str(value) for value in values)


# ── ID 公式 ───────────────────────────────────────────────────────────────
def _semantic_id(kind: str, entity_key: str, semantic_key: dict) -> str:
    """sid = "sid:" + sha256(canon({"kind":kind, "entity_key":entity_key, **semantic_key}))"""
    try:
        return tagged_hash(
            "sid", {"kind": kind, "entity_key": entity_key, **semantic_key}
        )
    except (TypeError, ValueError) as exc:
        raise PageLedgerError(f"semantic_key 含不可规范化值：{exc}") from exc


def _decision_hash(kind: str, decision: dict | None) -> str | None:
    """dh = "dh:" + sha256(canon({"kind":kind, **decision}))；无决定字段时为 None。"""
    if decision is None:
        return None
    try:
        return tagged_hash("dh", {"kind": kind, **decision})
    except (TypeError, ValueError) as exc:
        raise PageLedgerError(f"decision 含不可规范化值：{exc}") from exc


def compute_page_id(body_without_page_id: dict) -> str:
    """page_id = "pg:" + sha256(canon(body_without_page_id))；入参不得含 page_id。"""
    if not isinstance(body_without_page_id, dict):
        raise PageLedgerError("compute_page_id 的入参必须是对象")
    if PAGE_ID_FIELD in body_without_page_id:
        raise PageLedgerError("compute_page_id 的入参不得含 page_id（应为 body_without_page_id）")
    try:
        return tagged_hash("pg", body_without_page_id)
    except (TypeError, ValueError) as exc:
        raise PageLedgerError(f"页体含不可规范化值：{exc}") from exc


# ── 引用列表归一（排序去重） ───────────────────────────────────────────────
def _norm_ref_list(value, field: str) -> list[str]:
    """refs／parents／resolves：字符串列表 → 字典序去重排序后的列表。"""
    if value is None:
        return []
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise PageLedgerError(f"{field} 必须是字符串列表")
    unique: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not item:
            raise PageLedgerError(f"{field} 含非字符串或空串元素：{item!r}")
        unique.add(item)
    return sorted(unique)


def _norm_optional_ref_list(value, field: str) -> list[str] | None:
    if value is None:
        return None
    items = _norm_ref_list(value, field)
    return items or None


def _norm_optional_ref(value, field: str) -> str | list[str] | None:
    """derived_from／attests／supersedes／rerun_of：单个 ID 或 ID 列表；列表排序去重。"""
    if value is None:
        return None
    if isinstance(value, str):
        if not value:
            raise PageLedgerError(f"{field} 不得为空串")
        return value
    if isinstance(value, (list, tuple)):
        items = _norm_ref_list(value, field)
        return items or None
    raise PageLedgerError(f"{field} 必须是字符串或字符串列表")


# ── 格式检查小件（build 与 validate 共用口径） ─────────────────────────────
def _tag_format_ok(value, tag: str) -> bool:
    return (
        isinstance(value, str)
        and value.startswith(tag + ":")
        and HASH_HEX_RE.fullmatch(value[len(tag) + 1:]) is not None
    )


def _sorted_list_problem(value, field: str) -> str | None:
    if not isinstance(value, list):
        return f"{field} 必须是列表"
    for item in value:
        if not isinstance(item, str) or not item:
            return f"{field} 含非字符串或空串元素：{item!r}"
    if len(set(value)) != len(value):
        return f"{field} 含重复元素（必须排序去重）"
    if sorted(value) != value:
        return f"{field} 未按字典序排序"
    return None


def _optional_ref_problem(value, field: str) -> str | None:
    if isinstance(value, str):
        return None if value else f"{field} 不得为空串"
    if isinstance(value, list):
        for item in value:
            if not isinstance(item, str) or not item:
                return f"{field} 含非字符串或空串元素：{item!r}"
        return None
    return f"{field} 必须是字符串或字符串列表"


def _ts_problem(value) -> str | None:
    if not isinstance(value, str):
        return f"ts 必须是字符串，实得 {value!r}"
    if TS_RE.fullmatch(value) is None:
        return f"ts 形不合（应 YYYY-MM-DDTHH:MM:SSZ，UTC）：{value!r}"
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return f"ts 不是合法 UTC 时刻：{value!r}"
    return None


def _ref_allowed(ref: str, prefixes: tuple[str, ...]) -> bool:
    """refs 前缀精确匹配：必须形如 <prefix>:<value>，裸前缀不放行（"run" 不放 "runtime:"）。"""
    for prefix in prefixes:
        if prefix and ref.startswith(prefix + ":"):
            return True
    return False


# ── 构建 ──────────────────────────────────────────────────────────────────
def build_page(*, kind, entity_key, semantic_key: dict, decision: dict | None,
               public: dict, commitment: str | None, content_ref: str | None,
               refs=(), parents=(), derived_from=None, attests=None,
               supersedes=None, resolves=None, rerun_of=None,
               by, via, on_behalf_of=None, ts=None, origin="live",
               batch_id, policy: dict) -> dict:
    """按政策件声明组装一张页并返回（含自寻址 page_id）；任何不合规即抛 PageLedgerError。"""
    if not isinstance(kind, str) or not kind:
        raise PageLedgerError("kind 必须是非空字符串")
    rule = _kind_rule(policy, kind)
    sf = _declared(rule, "semantic_fields")
    df = _declared(rule, "decision_fields")
    pf = _declared(rule, "public_fields")
    merge_mode = rule.get("merge_mode")

    if not isinstance(entity_key, str) or not entity_key:
        raise PageLedgerError("entity_key 必须是非空字符串")
    if not isinstance(semantic_key, dict):
        raise PageLedgerError("semantic_key 必须是对象")
    if decision is not None and not isinstance(decision, dict):
        raise PageLedgerError("decision 必须是对象或 None")
    if not isinstance(public, dict):
        raise PageLedgerError("public 必须是对象")

    # 1) public 闭集：一字段不多一字段不少。
    if set(public) != set(pf):
        raise PageLedgerError(
            f"public 键必须恰为 public_fields 闭集 {sorted(pf)}"
            f"（缺 {sorted(set(pf) - set(public))}，"
            f"多 {_sorted_str(set(public) - set(pf))}）"
        )

    # 2) semantic_key／decision 键恰为政策件声明字段，且不越出 public 闭集。
    if set(semantic_key) != set(sf):
        raise PageLedgerError(
            f"semantic_key 键必须恰为政策件声明字段 {sorted(sf)}"
            f"（缺 {_sorted_str(set(sf) - set(semantic_key))}，"
            f"多 {_sorted_str(set(semantic_key) - set(sf))}）"
        )
    if df:
        if decision is None:
            raise PageLedgerError(f"kind {kind!r} 的 decision 必填（应恰为 {sorted(df)}）")
        if set(decision) != set(df):
            raise PageLedgerError(
                f"decision 键必须恰为政策件声明字段 {sorted(df)}"
                f"（缺 {_sorted_str(set(df) - set(decision))}，"
                f"多 {_sorted_str(set(decision) - set(df))}）"
            )
        decision_value: dict | None = decision
    else:
        if decision:
            raise PageLedgerError(f"kind {kind!r} 无 decision_fields，decision 必须为空")
        decision_value = None

    outside = sorted((set(sf) - set(pf)) | (set(df) - set(pf)))
    if outside:
        raise PageLedgerError(f"政策件语义/决定字段越出 public 闭集：{outside}")
    if {"kind", "entity_key"} & set(semantic_key):
        raise PageLedgerError("semantic_key 不得含 ID 公式键 kind／entity_key")
    if decision_value is not None and "kind" in decision_value:
        raise PageLedgerError("decision 不得含 ID 公式键 kind")

    # 3) 观察类：semantic_key 不含结果（不许与 decision 字段交叠）。
    if merge_mode == "observation" and set(sf) & set(df):
        raise PageLedgerError(
            f"观察类 semantic_key 不得含结果字段：{sorted(set(sf) & set(df))}"
        )

    # 4) semantic_key／decision 必须与 public 同名字段逐值一致（否则 sid/dh 不可重算）。
    for field in sf:
        try:
            same = canonical_json(public[field]) == canonical_json(semantic_key[field])
        except (TypeError, ValueError) as exc:
            raise PageLedgerError(f"字段 {field!r} 含不可规范化值：{exc}") from exc
        if not same:
            raise PageLedgerError(f"semantic_key[{field!r}] 与 public 同名字段不一致")
    if decision_value is not None:
        for field in df:
            try:
                same = canonical_json(public[field]) == canonical_json(decision_value[field])
            except (TypeError, ValueError) as exc:
                raise PageLedgerError(f"字段 {field!r} 含不可规范化值：{exc}") from exc
            if not same:
                raise PageLedgerError(f"decision[{field!r}] 与 public 同名字段不一致")

    # 5) ID 公式。
    semantic_id = _semantic_id(kind, entity_key, semantic_key)
    decision_hash = _decision_hash(kind, decision_value) if df else None

    # 6) 组装页体（排序去重后落字段）。
    if ts is None:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body: dict = {
        "v": str(_page_cfg(policy).get("version", "page-v1")),
        "kind": kind,
        "entity_key": entity_key,
        "semantic_id": semantic_id,
        "decision_hash": decision_hash,
        "public": dict(public),
        "refs": _norm_ref_list(refs, "refs"),
        "parents": _norm_ref_list(parents, "parents"),
        "by": by,
        "via": via,
        "ts": ts,
        "origin": origin,
        "batch_id": batch_id,
    }
    optional = {
        "commitment": commitment,
        "content_ref": content_ref,
        "derived_from": _norm_optional_ref(derived_from, "derived_from"),
        "attests": _norm_optional_ref(attests, "attests"),
        "supersedes": _norm_optional_ref(supersedes, "supersedes"),
        "resolves": _norm_optional_ref_list(resolves, "resolves"),
        "rerun_of": _norm_optional_ref(rerun_of, "rerun_of"),
        "on_behalf_of": on_behalf_of,
    }
    for name, value in optional.items():
        if value is not None:
            body[name] = value

    page = dict(body)
    page[PAGE_ID_FIELD] = compute_page_id(body)
    problems = validate_page(page, policy)
    if problems:
        raise PageLedgerError("页不合规：" + "；".join(problems))
    return page


# ── 校验 ──────────────────────────────────────────────────────────────────
def validate_page(page: dict, policy: dict) -> list[str]:
    """重算 sid／dh／page_id 并查全部格式；返回红单（空列表＝过）。"""
    if not isinstance(page, dict):
        return ["页必须是对象"]
    problems: list[str] = []
    try:
        cfg = _page_cfg(policy)
    except PageLedgerError as exc:
        return [f"政策件不合：{exc}"]

    # 1) 字段闭集。
    allowed = set(PAGE_FIELDS) | {PAGE_ID_FIELD}
    extra = _sorted_str(set(page) - allowed)
    if extra:
        problems.append(f"字段越闭集：{extra}")
    missing = [field for field in PAGE_REQUIRED_FIELDS if field not in page]
    if missing:
        problems.append(f"缺必填字段：{missing}")
    if PAGE_ID_FIELD not in page:
        problems.append("缺 page_id")

    # 2) 版本与 origin。
    version = str(cfg.get("version", "page-v1"))
    if page.get("v") != version:
        problems.append(f"v 必须为 {version!r}，实得 {page.get('v')!r}")
    origin = page.get("origin")
    if origin not in ("live", "legacy"):
        problems.append(f"origin 必须在 {{live, legacy}}，实得 {origin!r}")

    # 3) kind 与政策件规则。
    kinds = cfg.get("kinds")
    kind = page.get("kind")
    rule: dict | None = None
    if not isinstance(kinds, dict):
        problems.append("政策件缺 [page.kinds] 段")
    elif not isinstance(kind, str) or not kind:
        problems.append("kind 必须是非空字符串")
    elif kind not in kinds or not isinstance(kinds[kind], dict):
        problems.append(f"kind 不在政策件闭集：{kind!r}")
    else:
        rule = kinds[kind]

    sf: tuple[str, ...] = ()
    df: tuple[str, ...] = ()
    pf: tuple[str, ...] = ()
    ref_prefixes: tuple[str, ...] = ()
    human_by_required = False
    merge_mode = None
    if rule is not None:
        try:
            sf = _declared(rule, "semantic_fields")
            df = _declared(rule, "decision_fields")
            pf = _declared(rule, "public_fields")
            ref_prefixes = _declared(rule, "ref_prefixes")
        except PageLedgerError as exc:
            problems.append(f"政策件字段声明不合：{exc}")
        human_by_required = rule.get("human_by_required") is True
        merge_mode = rule.get("merge_mode")

    # 4) entity_key 与 public。
    entity_key = page.get("entity_key")
    if not isinstance(entity_key, str) or not entity_key:
        problems.append("entity_key 必须是非空字符串")
    public = page.get("public")
    if not isinstance(public, dict):
        problems.append("public 必须是对象")
    else:
        try:
            canonical_json(public)
        except (TypeError, ValueError) as exc:
            problems.append(f"public 含不可规范化值：{exc}")
        if rule is not None and set(public) != set(pf):
            miss = sorted(set(pf) - set(public))
            more = _sorted_str(set(public) - set(pf))
            problems.append(f"public 必须恰为 public_fields 闭集（缺 {miss}，多 {more}）")

    # 5) 列表排序去重。
    for field in ("refs", "parents", "resolves"):
        if field in page:
            problem = _sorted_list_problem(page.get(field), field)
            if problem:
                problems.append(problem)
    for field in ("derived_from", "attests", "supersedes", "rerun_of"):
        if field in page:
            problem = _optional_ref_problem(page.get(field), field)
            if problem:
                problems.append(problem)

    # 6) by／via／on_behalf_of。
    try:
        by_names = _names(cfg, "by_names")
        human_names = _names(cfg, "human_names")
    except PageLedgerError as exc:
        problems.append(f"政策件名单不合：{exc}")
        by_names = ()
        human_names = ()

    by = page.get("by")
    if not isinstance(by, str) or not by:
        problems.append("by 必须是非空字符串")
    elif by not in by_names:
        problems.append(f"by 不在 [page].by_names：{by!r}")
    elif human_by_required and by not in human_names:
        problems.append(
            f"kind {kind!r} human_by_required=true，by 必须在 [page].human_names：{by!r}"
        )

    via = page.get("via")
    if not isinstance(via, str) or not via.strip():
        problems.append("via 必须是非空字符串")

    if "on_behalf_of" in page:
        on_behalf_of = page.get("on_behalf_of")
        if not isinstance(on_behalf_of, str) or on_behalf_of not in human_names:
            problems.append(
                f"on_behalf_of 必须在 [page].human_names：{on_behalf_of!r}"
            )

    # 7) ts。
    problem = _ts_problem(page.get("ts"))
    if problem:
        problems.append(problem)

    # 8) batch_id 与控制页。
    batch_id = page.get("batch_id")
    control_batch = str(cfg.get("batch_control", "batch:control"))
    genesis_kind = str(cfg.get("genesis_kind", "genesis"))
    checkpoint_kind = str(cfg.get("checkpoint_kind", "checkpoint"))
    control_kinds = {genesis_kind, checkpoint_kind}
    if (
        not isinstance(batch_id, str)
        or not batch_id.startswith(BATCH_PREFIX)
        or not batch_id[len(BATCH_PREFIX):].strip()
    ):
        problems.append(f"batch_id 必须形如 batch:<非空>，实得 {batch_id!r}")
    elif isinstance(kind, str):
        if kind in control_kinds and batch_id != control_batch:
            problems.append(f"{kind} 是控制页，batch_id 必须为 {control_batch!r}")
        elif batch_id == control_batch and kind not in control_kinds:
            problems.append(
                f"batch_id {control_batch!r} 只用于控制页（{sorted(control_kinds)}）"
            )

    # 9) parents 只有 genesis 可空。
    parents = page.get("parents")
    if isinstance(parents, list):
        if kind == genesis_kind and parents:
            problems.append("genesis 的 parents 必须为空")
        elif rule is not None and kind != genesis_kind and not parents:
            problems.append(f"parents 只允许 genesis 为空，kind {kind!r} 不得空父")

    # 10) 承诺与内容引用：格式成对。
    has_cm = "commitment" in page
    has_dr = "content_ref" in page
    if has_cm != has_dr:
        problems.append("commitment 与 content_ref 必须同现")
    commitment = page.get("commitment")
    content_ref = page.get("content_ref")
    if has_cm and not _tag_format_ok(commitment, "cm"):
        problems.append(f"commitment 必须形如 cm:<64hex>，实得 {commitment!r}")
    if has_dr and not _tag_format_ok(content_ref, "dr"):
        problems.append(f"content_ref 必须形如 dr:<64hex>，实得 {content_ref!r}")
    if (
        _tag_format_ok(commitment, "cm")
        and _tag_format_ok(content_ref, "dr")
        and content_ref != "dr:" + commitment[3:]
    ):
        problems.append("content_ref 必须等于 commitment 去掉 cm: 前缀（dr:<同一 hex>）")

    # 11) refs 前缀闭集（政策件声明了才查）。
    if rule is not None and ref_prefixes:
        refs = page.get("refs")
        if isinstance(refs, list):
            for ref in refs:
                if isinstance(ref, str) and ref and not _ref_allowed(ref, ref_prefixes):
                    problems.append(
                        f"ref 前缀不在该 kind 的 ref_prefixes 闭集：{ref!r}"
                    )

    # 12) semantic_id／decision_hash 重算（语义与决定字段只能来自 public）。
    sid = page.get("semantic_id")
    if not _tag_format_ok(sid, "sid"):
        problems.append(f"semantic_id 必须形如 sid:<64hex>，实得 {sid!r}")
    dh = page.get("decision_hash")
    if dh is not None and not _tag_format_ok(dh, "dh"):
        problems.append(f"decision_hash 必须为 null 或形如 dh:<64hex>，实得 {dh!r}")

    if (
        rule is not None
        and isinstance(kind, str)
        and isinstance(entity_key, str)
        and entity_key
        and isinstance(public, dict)
    ):
        outside = sorted((set(sf) - set(pf)) | (set(df) - set(pf)))
        collide = sorted(({"kind", "entity_key"} & set(sf)) | ({"kind"} & set(df)))
        if outside:
            problems.append(f"政策件语义/决定字段越出 public 闭集：{outside}")
        elif collide:
            problems.append(f"政策件语义/决定字段与 ID 公式键冲突：{collide}")
        else:
            if merge_mode == "observation" and set(sf) & set(df):
                problems.append(
                    f"观察类 semantic_key 不得含结果字段：{sorted(set(sf) & set(df))}"
                )
            try:
                semantic = {field: public[field] for field in sf}
                decision = {field: public[field] for field in df} if df else None
            except KeyError as exc:
                problems.append(f"public 缺语义/决定字段：{exc}")
            else:
                try:
                    expected_sid = _semantic_id(kind, entity_key, semantic)
                    expected_dh = _decision_hash(kind, decision) if df else None
                except PageLedgerError as exc:
                    problems.append(str(exc))
                else:
                    if sid != expected_sid:
                        problems.append("semantic_id 与按 public 语义字段重算不符")
                    if dh != expected_dh:
                        problems.append("decision_hash 与按 public 决定字段重算不符")

    # 13) page_id 自寻址重算。
    if PAGE_ID_FIELD in page:
        page_id = page.get(PAGE_ID_FIELD)
        if not _tag_format_ok(page_id, "pg"):
            problems.append(f"page_id 必须形如 pg:<64hex>，实得 {page_id!r}")
        body = {key: value for key, value in page.items() if key != PAGE_ID_FIELD}
        try:
            expected_page_id = compute_page_id(body)
        except PageLedgerError as exc:
            problems.append(f"page_id 重算失败：{exc}")
        else:
            if page_id != expected_page_id:
                problems.append("page_id 与页体重算不符")

    return problems
