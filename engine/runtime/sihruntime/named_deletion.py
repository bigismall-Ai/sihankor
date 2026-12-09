#!/usr/bin/env python3
"""点名删除律（MEM-07）执法面——memory 册新条（2026-11-20 用户裁定「删除立法」）。

法条面：core/mathematical-model/memory.toml MEM-07「点名删除」
  法条原文（人读口径）：delete(x) ⇔ x ∈ named(Δ) ∧ absent(x,L′) ∧ x ∈ L ∧ x ∉ named(Δ) → ⊥
  机器口径（解析器子集内，与法条原文同义——符号归一：⟺ 改蕴含、⊥ 改否定子式、
  Δ／L／L′ 改谓词名，因为潮汐解析器只认 Σ⟺→∧∨¬≠≤≥∈∉⊆∪∩∀∃ 与 ASCII 算子）：
    (delete(x) → named(x))
      ∧ ((present_before(x) ∧ absent_after(x)) → named(x))
      ∧ (not_evictable(x) → ¬delete(x))
  三 conjunct 分别是：删除必来自点名事件；复述缺位必被点名事件兜住；永记类不许被删
  （MEM-05 承重条优先于 MEM-07——点名删除亦不得越过 not_evictable）。
参数面：core/law/memory-policy.toml [named_deletion]（法条号／墓碑标记）。
结构面：MEM-05 用途分层（[usage].permanent_classes＝audit／control 恒值类，永记）。
执法面：runtime/sihruntime/devices.py（记忆机关快照重写：消失集 ⊆ 墓碑集）
        py/chat_entry.py（chat-memory 全量重渲：全量重渲从「碰巧安全」升格为执法面要求）。
代码零私设规则：法条号、墓碑标记、豁免面全现读政策件／法条册，代码里零字面量。

失败关闭：法条不在册／锚不在册／政策段缺 一律抛 NamedDeletionError（拒载，不猜不默认）。
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402

#: 法条册相对仓根路径（随仓走，不靠环境变量）。
LAW_REL = "core/mathematical-model/memory.toml"
#: 政策件相对仓根路径。
POLICY_REL = "core/law/memory-policy.toml"
#: 法条册里法条表的段名（schema 同他册）。
FORMULA_SECTION = "formula"


class NamedDeletionError(Exception):
    """点名删除律（MEM-07）拒载／违例——失败关闭，不猜不默认。"""


_REPO_ROOT = boot.repo_root(Path(__file__))


def repo_root() -> Path:
    """仓根：经引导件取（R143.1 登记形）。"""
    return _REPO_ROOT


def load_policy_doc(root: Path | None = None) -> dict:
    """读整份记忆政策件（读不了＝拒载）。"""
    root = Path(root) if root is not None else repo_root()
    path = root / POLICY_REL
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise NamedDeletionError(f"记忆政策件读不了：{path}：{exc}") from exc


def named_deletion_section(root: Path | None = None) -> dict:
    """政策件 [named_deletion] 段（判据参数面）：缺段／缺键＝拒载。"""
    doc = load_policy_doc(root)
    section = doc.get("named_deletion")
    if not isinstance(section, dict):
        raise NamedDeletionError(f"政策件缺 [named_deletion] 段：{POLICY_REL}")
    for key in ("law_fact_id", "tombstone_verdict"):
        value = section.get(key)
        if not isinstance(value, str) or not value.strip():
            raise NamedDeletionError(f"[named_deletion] 缺 {key}（判据不在册）")
    return section


def tombstone_verdict(root: Path | None = None) -> str:
    """墓碑标记（清单面上点名删除事件的 verdict 值）——住政策件，代码零字面量。"""
    return named_deletion_section(root)["tombstone_verdict"].strip()


def permanent_classes(root: Path | None = None) -> list[str]:
    """结构性禁删的用途闭集（MEM-05 承重条：恒值类 audit／control 永记）。"""
    doc = load_policy_doc(root)
    usage = doc.get("usage")
    if not isinstance(usage, dict):
        raise NamedDeletionError("政策件缺 [usage] 段（MEM-05 用途闭集不在册）")
    classes = usage.get("permanent_classes")
    if not isinstance(classes, list) or not classes:
        raise NamedDeletionError("[usage].permanent_classes 缺（恒值类闭集不在册）")
    return [str(v) for v in classes]


def _fact_ids(root: Path) -> set[str]:
    """全模型册的 fact_id 集合（推导锚可解性对表——照潮汐门同口径）。"""
    ids: set[str] = set()
    model_dir = Path(root) / "core" / "mathematical-model"
    for path in sorted(model_dir.glob("*.toml")):
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            continue
        for rec in doc.get(FORMULA_SECTION, []) or []:
            if isinstance(rec, dict) and rec.get("fact_id"):
                ids.add(str(rec["fact_id"]))
    return ids


def load_law(root: Path | None = None, book_path: Path | None = None) -> dict:
    """装载即验法条 MEM-07：在册＋derived_from 锚在册＋axiom_context 非空。

    缺一即抛 NamedDeletionError（拒载）——MEM-07 缺锚＝法条无出处，不许静默跑。
    """
    root = Path(root) if root is not None else repo_root()
    section = named_deletion_section(root)
    law_id = section["law_fact_id"].strip()
    path = Path(book_path) if book_path is not None else Path(root) / LAW_REL
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise NamedDeletionError(f"法条册读不了：{path}：{exc}") from exc
    rec = None
    for item in doc.get(FORMULA_SECTION, []) or []:
        if isinstance(item, dict) and str(item.get("fact_id")) == law_id:
            rec = item
            break
    if rec is None:
        raise NamedDeletionError(f"法条册缺 {law_id}（点名删除律不在册）")
    derived = [str(d) for d in (rec.get("derived_from") or []) if str(d).strip()]
    if not derived:
        raise NamedDeletionError(f"{law_id} 缺 derived_from 锚（法条无出处）")
    known = _fact_ids(root)
    if book_path is not None:
        # 自带法条册副本（变异对照用）：本册内的条也算在册
        for item in doc.get(FORMULA_SECTION, []) or []:
            if isinstance(item, dict) and item.get("fact_id"):
                known.add(str(item["fact_id"]))
    dangling = [d for d in derived if d not in known]
    if dangling:
        raise NamedDeletionError(
            f"{law_id} 的 derived_from 锚不在册：{'、'.join(dangling)}")
    if not (rec.get("axiom_context") or []):
        raise NamedDeletionError(f"{law_id} 缺 axiom_context（法条无公理挂靠）")
    return rec


def reconcile(*, before_ids, after_ids, tombstoned_ids, protected_ids=()) -> list[str]:
    """清单重写对账（MEM-07 执法面）：消失集必须 ⊆ 点名删除集。

    复述缺位≠删除、沉默≠删除——清单重写后条目消失而没有对应点名删除事件（墓碑）即红，
    违例点名具体条目。结构性禁删优先（MEM-05）：not_evictable 类即使被点名也判红。
    返回违例清单（空＝绿）。
    """
    before = {str(i) for i in before_ids if str(i)}
    after = {str(i) for i in after_ids if str(i)}
    tombstoned = {str(i) for i in tombstoned_ids if str(i)}
    protected = {str(i) for i in protected_ids if str(i)}
    problems: list[str] = []
    for entry in sorted(before - after):
        if entry in protected:
            problems.append(f"结构性禁删被越过（MEM-05 优先于 MEM-07）：{entry}")
        elif entry not in tombstoned:
            problems.append(
                f"复述缺位≠删除（MEM-07）：条目 {entry} 消失但无点名删除事件")
    return problems


def assert_reconcile(*, before_ids, after_ids, tombstoned_ids,
                      protected_ids=()) -> None:
    """对账并失败关闭：违例即抛 NamedDeletionError（点名违例条目）。"""
    problems = reconcile(before_ids=before_ids, after_ids=after_ids,
                         tombstoned_ids=tombstoned_ids, protected_ids=protected_ids)
    if problems:
        raise NamedDeletionError("点名删除律违例：" + "；".join(problems))
