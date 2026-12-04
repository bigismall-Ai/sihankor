#!/usr/bin/env python3
"""活页账外部独立验证器（page_ledger.extverify）——只凭导出物裸跑验真（spec v2 §7，C 席）。

输入只有两件公开面（不读抽屉、不读本机 ops、不读仓内政策件、无钥匙）：
    <export_dir>/pages.jsonl          整页体逐行 canonical JSON（export_ext 落盘）
    <export_dir>/policy-snapshot.json 政策快照（[page] 段去敏感/抽屉配置）

验真面（与仓内 verify 同口径，全部复算）：
  1. 快照装载即验（fail-closed）：键闭集、版本/规范形/哈希闭集、kinds 恰九件、
     每 kind 字段面闭集——**政策版本不认即拒验**（认 PAGE_VERSIONS 闭集）；
  2. 逐行 canonical 形＋逐页 validate_page（字段闭集/格式）＋
     **显式重算 page_id／semantic_id／decision_hash**；
  3. 账本级全套复用现成判定件：dag.validate＋conflict.unresolved＋
     verify_manifest（每非控制批恰一份、根与条数重算、parents 汇合）＋
     verify_checkpoint／verify_monotonic／uncovered（缺省查覆盖）；
  4. refs 解析（spec：commit/run/lease/packet/file 指纹等按前缀归类）：
     机械判「指空」三形——无 <前缀>:<值> 形、前缀后无值、page 引用不在账本；
     外部引用离线不可解，按前缀计数列入报告，供人顺着去原系统查
     （原系统自己的访问控制负责，账本不搬家）。

对外接口：
    load_snapshot(path) -> dict                        # {"page": 快照}，直喂各判定件
    verify_export(pages_path, snapshot_path=None, *,
                  require_checkpoint=True) -> dict     # 报告（ok/problems/…）
    main(argv) -> int                                  # CLI：0 绿／1 红／2 用法错

    python3 -m page_ledger.extverify <pages.jsonl|导出目录>
        [--snapshot <path>] [--no-require-checkpoint]
    stdout 末行单行 JSON {"tool":"page-ledger-extverify","status":"ok|red|usage|error",
    "detail":...}；快照不合（含版本不认）＝红 1，输入缺件＝用法 2。

授权链：用户裁定 2026-12-03（活页账 v2 四席并行）→
        experiments/rigs/spec-page-ledger-v2.md §7（C 席：导出 policy-snapshot、
        独立 extverify、裸跑验真）→ 本件
        → runtime/tests/test_page_ledger_extverify.py（考题面）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from . import dag
from .canon import canonical_json, tagged_hash
from .checkpoint import uncovered, verify_checkpoint, verify_monotonic
from .conflict import unresolved
from .errors import PageLedgerError
from .manifest import verify_manifest
from .page import PAGE_ID_FIELD, compute_page_id, validate_page
from .policy import (
    CANON_MODES,
    EVENT_KINDS,
    HASHES,
    KINDS,
    KIND_KEYS,
    MERGE_MODES,
    NORMALIZATION_VERSIONS,
    PAGE_VERSIONS,
    REF_PREFIXES,
)

TOOL = "page-ledger-extverify"
PAGES_FILENAME = "pages.jsonl"
SNAPSHOT_FILENAME = "policy-snapshot.json"

# 快照 [page] 段键闭集（=政策件 PAGE_KEYS 去 drawer/export；随政策件 [page] 键面
# 同步——v2 A2 批在 [page] 加 checkpoint_every_batches（每 N 批自动检查点），外验
# 快照照收同面：结构判读用不到它，但闭集与仓内政策件一致，「不认即拒验」口径不变）。
SNAPSHOT_PAGE_KEYS: tuple[str, ...] = (
    "version", "canon", "hash", "batch_control", "genesis_kind", "manifest_kind",
    "checkpoint_kind", "conflict_kind", "cutover_kind", "normalization_version",
    "checkpoint_every_batches", "by_names", "human_names", "agent_names", "kinds",
)
# 快照每 kind 键闭集＝政策件 KIND_KEYS 去 sensitive_fields；事件型另加终局闭集与冲突对
#（冲突判定要与仓内同口径，终局/冲突对是公开判据不是敏感配置）。
SNAPSHOT_KIND_KEYS: tuple[str, ...] = tuple(
    key for key in KIND_KEYS if key != "sensitive_fields")
SNAPSHOT_EVENT_KIND_KEYS: tuple[str, ...] = SNAPSHOT_KIND_KEYS + (
    "terminal_events", "conflict_pairs")


# ── 输入读取（fail-closed） ───────────────────────────────────────────────
def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise PageLedgerError(f"外验输入不可读（{path}）：{exc}") from exc


def _name_problems(snap: dict, key: str, where: str,
                   problems: list[str]) -> list[str] | None:
    """名单三件（by/human/agent）：非空字符串列表、无重复；坏形记红返 None。"""
    value = snap.get(key)
    if not isinstance(value, list) or not value:
        problems.append(f"{where}.{key} 缺键或为空")
        return None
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


def _str_list(rule: dict, key: str, where: str,
              problems: list[str]) -> list[str] | None:
    value = rule.get(key)
    if (not isinstance(value, list) or not value
            or not all(isinstance(item, str) and item for item in value)):
        problems.append(f"{where}.{key} 缺键／为空／含非字符串元素")
        return None
    return list(value)


def _snapshot_kind_problems(name, rule) -> list[str]:
    where = f"[page.kinds.{name}]"
    if not isinstance(rule, dict):
        return [f"{where} 不是表"]
    problems: list[str] = []
    required = SNAPSHOT_EVENT_KIND_KEYS if name in EVENT_KINDS else SNAPSHOT_KIND_KEYS
    missing = [key for key in required if key not in rule]
    extra = sorted(set(rule) - set(required))
    if missing:
        problems.append(f"{where} 缺键 {missing}")
    if extra:
        problems.append(f"{where} 多键 {extra}（快照键闭集；sensitive_fields 禁入）")

    semantic = _str_list(rule, "semantic_fields", where, problems)
    decision = _str_list(rule, "decision_fields", where, problems)
    public = _str_list(rule, "public_fields", where, problems)
    refs = _str_list(rule, "ref_prefixes", where, problems)
    if semantic is not None and public is not None:
        outside = sorted(set(semantic) - set(public))
        if outside:
            problems.append(f"{where} semantic_fields 不在 public_fields 内：{outside}")
    if decision is not None and public is not None:
        outside = sorted(set(decision) - set(public))
        if outside:
            problems.append(f"{where} decision_fields 不在 public_fields 内：{outside}")
    if refs is not None:
        outside = sorted(set(refs) - set(REF_PREFIXES))
        if outside:
            problems.append(f"{where} ref_prefixes 越闭集 {list(REF_PREFIXES)}：{outside}")

    mode = rule.get("merge_mode")
    if not isinstance(mode, str) or mode not in MERGE_MODES:
        problems.append(f"{where}.merge_mode 越闭集 {list(MERGE_MODES)}：{mode!r}")
    if not isinstance(rule.get("human_by_required"), bool):
        problems.append(
            f"{where}.human_by_required 不是布尔：{rule.get('human_by_required')!r}")

    if name in EVENT_KINDS:
        _str_list(rule, "terminal_events", where, problems)
        pairs = rule.get("conflict_pairs")
        if not isinstance(pairs, list) or not pairs:
            problems.append(f"{where}.conflict_pairs 须为非空列表")
        else:
            seen_pairs: set[tuple[str, str]] = set()
            for pair in pairs:
                if (not isinstance(pair, list) or len(pair) != 2
                        or not all(isinstance(p, str) and p.strip() for p in pair)):
                    problems.append(f"{where}.conflict_pairs 含坏冲突对：{pair!r}")
                    continue
                first, second = pair
                if first == second:
                    problems.append(f"{where}.conflict_pairs 冲突对两元素相同：{pair!r}")
                normalized = (first, second) if first <= second else (second, first)
                if normalized in seen_pairs:
                    problems.append(f"{where}.conflict_pairs 重复冲突对：{pair!r}")
                seen_pairs.add(normalized)
    return problems


def _snapshot_problems(snap: dict) -> list[str]:
    """快照装载即验红单（空＝过）；keys 与闭集全照政策件口径，公开面最小化。"""
    problems: list[str] = []
    where = "快照 [page]"
    missing = [key for key in SNAPSHOT_PAGE_KEYS if key not in snap]
    extra = sorted(set(snap) - set(SNAPSHOT_PAGE_KEYS))
    if missing:
        problems.append(f"{where} 缺键 {missing}")
    if extra:
        problems.append(f"{where} 多键 {extra}（键闭集；抽屉/导出扫描面禁入快照）")

    version = snap.get("version")
    if not isinstance(version, str) or version not in PAGE_VERSIONS:
        problems.append(
            f"政策版本不认，拒验（本验证器只认 {list(PAGE_VERSIONS)}）：{version!r}")
    for key, allowed in (("canon", CANON_MODES), ("hash", HASHES),
                         ("normalization_version", NORMALIZATION_VERSIONS)):
        value = snap.get(key)
        if not isinstance(value, str) or value not in allowed:
            problems.append(f"{where}.{key} 越闭集 {list(allowed)}：{value!r}")
    for key in ("batch_control", "genesis_kind", "manifest_kind",
                "checkpoint_kind", "conflict_kind", "cutover_kind"):
        value = snap.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{where}.{key} 须为非空字符串：{value!r}")
    batch_control = snap.get("batch_control")
    if isinstance(batch_control, str) and not batch_control.startswith("batch:"):
        problems.append(f"{where}.batch_control 须以 batch: 开头：{batch_control!r}")

    by = _name_problems(snap, "by_names", where, problems)
    human = _name_problems(snap, "human_names", where, problems)
    _name_problems(snap, "agent_names", where, problems)
    if by is not None and human is not None:
        outside = sorted(set(human) - set(by))
        if outside:
            problems.append(f"{where}.human_names 不在 by_names 内：{outside}")

    kinds = snap.get("kinds")
    if not isinstance(kinds, dict) or not kinds:
        problems.append(f"{where}.kinds 缺段或为空")
    else:
        declared = set(kinds)
        if declared != set(KINDS):
            problems.append(
                f"{where}.kinds 越闭集（应恰 {list(KINDS)}）："
                f"多 {sorted(declared - set(KINDS))}，缺 {sorted(set(KINDS) - declared)}")
        for pointer in ("genesis_kind", "manifest_kind",
                        "checkpoint_kind", "conflict_kind", "cutover_kind"):
            value = snap.get(pointer)
            if isinstance(value, str) and value not in kinds:
                problems.append(f"{where}.{pointer} 指向未声明 kind：{value!r}")
        for name in sorted(declared):
            problems.extend(_snapshot_kind_problems(name, kinds[name]))
    return problems


def load_snapshot(path) -> dict:
    """装载政策快照并即验（fail-closed）；返回 {"page": 快照}，可直喂 page_ledger 判定件。

    接受快照两种形（与包内 _page_section 约定一致）：[page] 段本身，或 {"page": 段}。
    政策版本不认（不在 PAGE_VERSIONS 闭集）在此拒验——抛 PageLedgerError。
    """
    raw = _read_bytes(Path(path))
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PageLedgerError(f"政策快照装载红（fail-closed）：JSON 解析失败：{exc}") from exc
    if isinstance(doc, dict) and isinstance(doc.get("page"), dict):
        snap = doc["page"]
    else:
        snap = doc
    if not isinstance(snap, dict):
        raise PageLedgerError("政策快照不是对象（fail-closed）")
    problems = _snapshot_problems(snap)
    if problems:
        raise PageLedgerError("政策快照装载红（fail-closed）：" + "；".join(problems))
    return {"page": snap}


# ── pages.jsonl 读取（坏行记红不中断；账本级全套只在页行齐时跑） ────────────
def _load_pages(raw: bytes) -> tuple[list[dict], list[str]]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], [f"pages.jsonl 不是 UTF-8 文本：{exc}"]
    pages: list[dict] = []
    problems: list[str] = []
    seen: dict[str, int] = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            problems.append(f"第 {number} 行为空行（导出物应为逐行 canonical JSON）")
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {number} 行不是合法 JSON：{exc.msg}")
            continue
        if not isinstance(record, dict):
            problems.append(
                f"第 {number} 行不是 JSON 对象（{type(record).__name__}）")
            continue
        try:
            canonical = canonical_json(record)
        except (TypeError, ValueError) as exc:
            problems.append(f"第 {number} 行含不可规范化值：{exc}")
            continue
        if canonical != line:
            problems.append(f"第 {number} 行不是规范形（canonical_json 重排不符）")
            continue
        pid = record.get("page_id")
        if not isinstance(pid, str) or not pid:
            problems.append(f"第 {number} 行缺合法 page_id")
            continue
        if pid in seen:
            problems.append(
                f"第 {number} 行 page_id 重复（{pid}，另见第 {seen[pid]} 行）")
            continue
        seen[pid] = number
        pages.append(record)
    return pages, problems


# ── ID 三重算（page_id／semantic_id／decision_hash，spec §7 明面 duty） ─────
def recompute_ids(record: dict, policy: dict) -> list[str]:
    """按快照政策件显式重算三个 ID；与页上值不符即红单（空＝全符）。"""
    problems: list[str] = []
    kind = record.get("kind")
    entity_key = record.get("entity_key")
    public = record.get("public")
    page_cfg = policy.get("page")
    rule = None
    if isinstance(page_cfg, dict) and isinstance(page_cfg.get("kinds"), dict):
        if isinstance(kind, str):
            candidate = page_cfg["kinds"].get(kind)
            rule = candidate if isinstance(candidate, dict) else None
    if rule is None:
        return [f"kind 不在快照政策件，ID 不复算：{kind!r}"]

    body = {key: value for key, value in record.items() if key != PAGE_ID_FIELD}
    try:
        expected_page_id = compute_page_id(body)
    except PageLedgerError as exc:
        problems.append(f"page_id 重算失败：{exc}")
    else:
        if record.get(PAGE_ID_FIELD) != expected_page_id:
            problems.append("page_id 与页体重算不符")

    semantic_fields = tuple(rule.get("semantic_fields", ()))
    decision_fields = tuple(rule.get("decision_fields", ()))
    if not (isinstance(public, dict) and isinstance(entity_key, str) and entity_key):
        return problems
    try:
        semantic = {field: public[field] for field in semantic_fields}
    except KeyError as exc:
        problems.append(f"public 缺语义字段，semantic_id 不复算：{exc}")
    else:
        expected_sid = tagged_hash(
            "sid", {"kind": kind, "entity_key": entity_key, **semantic})
        if record.get("semantic_id") != expected_sid:
            problems.append("semantic_id 与按 public 语义字段重算不符")
    if decision_fields:
        try:
            decision = {field: public[field] for field in decision_fields}
        except KeyError as exc:
            problems.append(f"public 缺决定字段，decision_hash 不复算：{exc}")
        else:
            expected_dh = tagged_hash("dh", {"kind": kind, **decision})
            if record.get("decision_hash") != expected_dh:
                problems.append("decision_hash 与按 public 决定字段重算不符")
    elif record.get("decision_hash") is not None:
        problems.append("该 kind 无决定字段，decision_hash 必须为 null")
    return problems


# ── refs 解析（commit/run/lease/packet/file 指纹等按前缀归类） ─────────────
def parse_refs(pages: list[dict]) -> tuple[list[str], dict[str, int]]:
    """解析各页 refs；返回（指空红单, 外部引用按前缀计数）。

    指空机械判据（外部离线可判的三形）：
      一、无 <前缀>:<值> 形；二、前缀后无值（如 commit:）；三、page 引用不在账本。
    外部引用（commit/run/lease/spec〔文件指纹〕/packet 等原系统指针）离线不可解，
    只计数列入报告，供人顺着引用去原系统查——账本不搬家、验证器无钥匙。
    """
    problems: list[str] = []
    counts: dict[str, int] = {}
    internal = {page["page_id"] for page in pages if "page_id" in page}
    for page in sorted(pages, key=lambda item: str(item.get("page_id"))):
        pid = page.get("page_id")
        refs = page.get("refs")
        if not isinstance(refs, list):
            continue  # 坏形归 validate_page 红
        for ref in refs:
            if not isinstance(ref, str) or not ref:
                continue  # 同上
            prefix, sep, value = ref.partition(":")
            if not sep:
                problems.append(f"{pid}: 引用无形（缺 <前缀>:<值> 形）：{ref!r}")
                continue
            if not value:
                problems.append(f"{pid}: 引用指空（{prefix}: 后无值）")
                continue
            if prefix == "page":
                if value not in internal:
                    problems.append(f"{pid}: 引用指空（page 引用不在账本）：{ref!r}")
                continue
            counts[prefix] = counts.get(prefix, 0) + 1
    return problems, {key: counts[key] for key in sorted(counts)}


# ── 主判定 ──────────────────────────────────────────────────────────────────
def verify_export(pages_path, snapshot_path=None, *,
                  require_checkpoint: bool = True) -> dict:
    """裸跑验真一份导出物；返回报告（ok/problems/…），输入缺件或快照不合抛 PageLedgerError。

    报告键：ok／pages／policy_version／pages_file／snapshot（path+sha256）／
    require_checkpoint／manifests／checkpoints／external_refs／problems。
    """
    pages_file = Path(pages_path).expanduser()
    if snapshot_path is None:
        snap_file = pages_file.parent / SNAPSHOT_FILENAME
    else:
        snap_file = Path(snapshot_path).expanduser()
    snapshot_raw = _read_bytes(snap_file)
    policy = load_snapshot(snap_file)
    snap_cfg = policy["page"]
    pages_raw = _read_bytes(pages_file)
    pages, load_problems = _load_pages(pages_raw)

    problems: list[str] = []
    seen: set[str] = set()

    def add(items) -> None:
        for item in items:
            text = str(item)
            if text and text not in seen:
                seen.add(text)
                problems.append(text)

    external_refs: dict[str, int] = {}
    manifest_count = sum(
        1 for page in pages
        if page.get("kind") == snap_cfg.get("manifest_kind"))
    checkpoint_count = sum(
        1 for page in pages
        if page.get("kind") == snap_cfg.get("checkpoint_kind"))

    if load_problems:
        # 页行不齐（坏 JSON／非规范形／重复 ID）：判定必须以同一份页集为准，
        # 账本级全套与 refs 解析都跳过——先修导出物，不给半份页集出「部分绿」。
        add(load_problems)
        add(["账本级判定跳过（页行不齐，先修导出物）"])
    else:
        add(_full_suite(pages, policy, snap_cfg,
                        require_checkpoint=require_checkpoint))
        ref_problems, external_refs = parse_refs(pages)
        add(ref_problems)

    return {
        "ok": not problems,
        "pages": len(pages),
        "policy_version": snap_cfg.get("version"),
        "pages_file": str(pages_file),
        "snapshot": {
            "path": str(snap_file),
            "sha256": hashlib.sha256(snapshot_raw).hexdigest(),
        },
        "require_checkpoint": bool(require_checkpoint),
        "manifests": manifest_count,
        "checkpoints": checkpoint_count,
        "external_refs": external_refs,
        "problems": problems,
    }


def _full_suite(pages: list[dict], policy: dict, snap_cfg: dict, *,
                require_checkpoint: bool) -> list[str]:
    """账本级全套：逐页 → DAG → 冲突 → 清单 → 检查点 → 覆盖；返回去重红单。

    判定件对坏形页可能抛 fail-closed 异常——外验要的是红单不是崩闸：
    异常落红并注明「账本级判定中止」，已收集的红单照常返回。
    """
    problems: list[str] = []
    seen: set[str] = set()

    def add(items) -> None:
        for item in items:
            text = str(item)
            if text and text not in seen:
                seen.add(text)
                problems.append(text)

    try:
        for page in pages:
            pid = page.get("page_id")
            label = pid if isinstance(pid, str) and pid else "?"
            add(f"{label}: {problem}" for problem in validate_page(page, policy))
            add(f"{label}: {problem}" for problem in recompute_ids(page, policy))
        add(dag.validate(pages))
        add(unresolved(pages, policy))

        manifest_kind = str(snap_cfg.get("manifest_kind", "batch_manifest"))
        checkpoint_kind = str(snap_cfg.get("checkpoint_kind", "checkpoint"))
        control_batch = str(snap_cfg.get("batch_control", "batch:control"))
        manifests = [p for p in pages if p.get("kind") == manifest_kind]
        if manifests:
            # 每份清单各验一遍（含「每非控制批恰一份」全账面），红单去重归 add。
            for manifest in manifests:
                add(verify_manifest(manifest, pages, policy))
        else:
            batches = sorted({
                p.get("batch_id") for p in pages
                if isinstance(p.get("batch_id"), str)
                and p.get("batch_id").startswith("batch:")
                and p.get("batch_id") != control_batch
            })
            add(f"批 {batch} 缺清单（账本无任何清单页）" for batch in batches)

        for checkpoint in (p for p in pages if p.get("kind") == checkpoint_kind):
            add(verify_checkpoint(checkpoint, pages, policy))
        add(verify_monotonic(pages, policy))
        if require_checkpoint:
            add(uncovered(pages, policy))
        return problems
    except PageLedgerError as exc:
        add([f"账本级判定中止：{exc}"])
        return problems


# ── CLI ────────────────────────────────────────────────────────────────────
def _emit(status: str, detail) -> None:
    """stdout 末行单行 JSON（与 page_ledger.cli 同约定）。"""
    payload = {"tool": TOOL, "status": status, "detail": detail}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _usage(message: str) -> int:
    _emit("usage", {"problems": [message]})
    return 2


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="page_ledger.extverify",
        description="活页账外部独立验证器（pages.jsonl＋policy-snapshot.json 裸跑验真）",
    )
    parser.add_argument("pages", help="导出的 pages.jsonl 路径（也可给导出目录）")
    parser.add_argument("--snapshot", default=None,
                        help="政策快照路径（缺省取同目录 policy-snapshot.json）")
    parser.add_argument("--no-require-checkpoint", action="store_true",
                        help="不查检查点覆盖（缺省查：每个非控制页须是某检查点头祖先）")
    return parser


def main(argv=None) -> int:
    """跑一次外验；返回退出码（0 绿／1 红／2 用法错或工具异常）。"""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse 用法错/--help：仍保证末行 JSON
        code = exc.code if isinstance(exc.code, int) else 2
        if code == 0:
            return 0
        return _usage("命令行参数不合（用法见 stderr）")

    pages_input = Path(args.pages).expanduser()
    if pages_input.is_dir():
        pages_input = pages_input / PAGES_FILENAME
    if not pages_input.is_file():
        return _usage(f"pages.jsonl 不可读（缺件或不是文件）：{pages_input}")
    snap_input = (Path(args.snapshot).expanduser() if args.snapshot
                  else pages_input.parent / SNAPSHOT_FILENAME)
    if not snap_input.is_file():
        return _usage(f"政策快照不可读（缺件或不是文件）：{snap_input}")
    try:
        report = verify_export(
            pages_input, snap_input,
            require_checkpoint=not args.no_require_checkpoint)
    except PageLedgerError as exc:
        # 快照不合（含政策版本不认）＝拒验＝红；文件级缺件已在上面按用法拦。
        _emit("red", {"pages_file": str(pages_input), "problems": [str(exc)]})
        return 1
    except OSError as exc:
        _emit("error", {"problems": [f"工具异常：{exc}"]})
        return 2
    _emit("ok" if report["ok"] else "red", report)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
