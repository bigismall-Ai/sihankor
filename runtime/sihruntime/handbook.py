"""机械投影：把运行时的能力面／工具／法条／渲染策略／判据汇成一份手册。

本模块只读输入件、只生成文本。输出是投影，不是事实源：

    sih handbook                 # 写 docs/HANDBOOK.md
    sih handbook --check         # 现算与盘上逐字节比较，不一致退出 1
    sih handbook --out PATH      # 改输出位置
    sih handbook --root PATH     # 改输入根（默认本仓根）

纪律：
  - 所有列表按稳定键排序（能力面／工具名字典序，法条按编号前缀＋数值序）；
  - 不含时间戳、不含绝对路径、不含随机；
  - 同一输入两次生成逐字节相同；
  - 输入清单固定，`inputs_sha` 绑全部输入文件内容的规范拼接。
"""
from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import json

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .canon import sha16
from .budget_policy import BudgetPolicyError, resolve_budget_pointer
from .policy import canonical_capability

DEFAULT_OUT = "docs/HANDBOOK.md"

HEADER = (
    "<!-- 本件为机械投影，由 `sih handbook` 生成，勿手改；"
    "手改会在下次生成被覆盖。 -->"
)

#: 固定输入（全部只读）。signoff-policy 只用来定位包仓，不参与正文；
#: budget-policy 承能力面 budget_pointer 的正文数值（能力面表与第十节渲它）
#: ——读了的件必须在册，否则 inputs_sha 不绑真实输入（漏绑＝改册不换指纹）。
FIXED_INPUTS = (
    "runtime/agents/capabilities.toml",
    "runtime/agents/plan.toml",
    "runtime/agents/tasks.toml",
    "runtime/agents/render_policy.toml",
    "core/mathematical-model/context.toml",
    "core/mathematical-model/blobstore.toml",
    "core/law/signoffs.ndjson",
    "core/law/signoff-policy.toml",
    "core/law/assets.toml",
    "core/law/budget-policy.toml",
    "runtime/sihruntime/devices.py",
    "runtime/sihruntime/gates.py",
)

SIGNED_KINDS = frozenset({"human_signed", "auto_signed"})

SECTIONS = (
    "## 1. 概览",
    "## 2. 能力面表",
    "## 3. 工具表",
    "## 4. 法条表",
    "## 5. 渲染策略表",
    "## 6. 判据注册表",
    "## 7. 待签清单",
    "## 8. 资产表",
    "## 9. 题库跑批器",
    "## 10. 轮次预算与收口参数",
)

#: 题库册与题目册（第九节的输入——题库的事实面现读，不手写进文档）。
BENCH_INPUT = "runtime/bench/bank.toml"
BENCH_QUESTIONS_DIR = "runtime/bench/questions"


class HandbookError(Exception):
    """输入缺失或形状不合——失败关闭，不生成半份手册。"""


@dataclass(frozen=True)
class CheckResult:
    ok: bool
    missing: bool
    diff: str


_REPO_ROOT = boot.repo_root(Path(__file__))
_PATHS = boot.paths()


def repo_root() -> Path:
    """本仓根：经引导件取（R143.1 登记形）。"""
    return _REPO_ROOT


# ---------------------------------------------------------------------------
# 只读装载
# ---------------------------------------------------------------------------


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise HandbookError(f"读不了输入文件 {path}：{exc}") from exc


def _read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(_read_text(path))
    except tomllib.TOMLDecodeError as exc:
        raise HandbookError(f"输入不是合法 TOML {path}：{exc}") from exc


def _read_ndjson(path: Path) -> list[dict]:
    rows = []
    for lineno, line in enumerate(_read_text(path).splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise HandbookError(f"{path} 第 {lineno} 行不是 JSON：{exc}") from exc
        if not isinstance(row, dict):
            raise HandbookError(f"{path} 第 {lineno} 行不是对象")
        rows.append(row)
    return rows


def _load_plates(path: Path) -> dict[str, dict]:
    """从 devices.py 的 PLATES 字面量取工具总表（不 import、不执行设备代码）。"""
    tree = ast.parse(_read_text(path), filename=str(path))
    for node in tree.body:
        target = None
        value = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            if isinstance(tgt, ast.Name):
                target, value = tgt.id, node.value
        if target == "PLATES" and value is not None:
            try:
                plates = ast.literal_eval(value)
            except (ValueError, SyntaxError) as exc:
                raise HandbookError(f"{path} 的 PLATES 不是字面量：{exc}") from exc
            if not isinstance(plates, dict):
                raise HandbookError(f"{path} 的 PLATES 不是表")
            return plates
    raise HandbookError(f"{path} 里找不到 PLATES")


def _load_gates(path: Path) -> dict[str, str]:
    """从 gates.py 取判据名 → 函数名，再从函数 docstring 取语义首句。"""
    tree = ast.parse(_read_text(path), filename=str(path))
    funcs: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs[node.name] = ast.get_docstring(node) or ""
    mapping = None
    for node in tree.body:
        target = None
        value = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target, value = node.target.id, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            if isinstance(tgt, ast.Name):
                target, value = tgt.id, node.value
        if target == "GATES" and value is not None:
            mapping = value
            break
    if not isinstance(mapping, ast.Dict):
        raise HandbookError(f"{path} 里找不到 GATES 字典")
    rows = {}
    for key_node, value_node in zip(mapping.keys, mapping.values):
        if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
            continue
        if not isinstance(value_node, ast.Name):
            continue
        rows[key_node.value] = _first_sentence(
            funcs.get(value_node.id, "")) or "—"
    return rows


# ---------------------------------------------------------------------------
# 稳定键与文本工具
# ---------------------------------------------------------------------------


def _first_sentence(text: str) -> str:
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    for sep in ("。", "！", "？"):
        pos = text.find(sep)
        if pos >= 0:
            return text[: pos + 1]
    match = re.search(r"\.(?:\s|$)", text)
    if match:
        return text[: match.end()].strip()
    return text


def _fact_key(fid: str) -> tuple:
    match = re.match(r"^([A-Za-z]+)-(\d+)$", fid)
    if match:
        return (match.group(1), int(match.group(2)), fid)
    return (fid, 10**9, fid)


def _cell(value) -> str:
    text = " ".join(str(value if value is not None else "").split())
    return text.replace("|", "\\|")


def _join(values, empty: str = "—") -> str:
    items = sorted({str(v) for v in values if str(v)})
    return "、".join(items) if items else empty


# ---------------------------------------------------------------------------
# 输入模型
# ---------------------------------------------------------------------------


def _packet_store(root: Path) -> Path:
    policy = _read_toml(root / "core/law/signoff-policy.toml")
    packet = policy.get("packet") or {}
    store = packet.get("store") or "generated/model/signoff-packets"
    return root / str(store)


def _packet_docs(root: Path) -> dict[str, dict]:
    """包仓全量：{packet_hash: doc}（只读；坏包即失败关闭）。"""
    store = _packet_store(root)
    packets: dict[str, dict] = {}
    if store.is_dir():
        for path in sorted(store.glob("*.json")):
            try:
                doc = json.loads(_read_text(path))
            except json.JSONDecodeError as exc:
                raise HandbookError(f"签核包不是合法 JSON {path}：{exc}") from exc
            if isinstance(doc, dict) and isinstance(doc.get("packet_hash"), str):
                packets[doc["packet_hash"]] = doc
    return packets


def _signed_facts(root: Path) -> set[str]:
    """已签法条：人签／自动签事件所指签核包里的 changes.fact_id 并集（资产条目另算）。"""
    events = _read_ndjson(root / "core/law/signoffs.ndjson")
    packets = _packet_docs(root)
    signed: set[str] = set()
    for event in events:
        if event.get("kind") not in SIGNED_KINDS:
            continue
        packet_hash = event.get("packet_hash")
        packet = packets.get(packet_hash)
        if packet is None:
            raise HandbookError(
                f"签核台账引用了包仓里没有的 packet_hash：{packet_hash}")
        for change in packet.get("changes") or []:
            fid = change.get("fact_id") if isinstance(change, dict) else None
            if isinstance(fid, str) and fid and not fid.startswith("assert:"):
                signed.add(fid)
    return signed


def _asset_detail(doc: dict) -> dict | None:
    """资产包内的签名记录（change_detail 的 detail）；非资产包＝None。"""
    for change in doc.get("changes") or []:
        if not isinstance(change, dict):
            continue
        fid = str(change.get("fact_id") or "")
        if not fid.startswith("assert:"):
            continue
        for row in doc.get("change_detail") or []:
            if isinstance(row, dict) and row.get("fact_id") == fid:
                detail = row.get("detail")
                if isinstance(detail, dict):
                    return detail
    return None


def _event_digest(ev: dict) -> str:
    """行指纹（与 py/signoff.event_digest 同式：规范形全文哈希，ev: 前缀）。"""
    return "ev:" + sha16(json.dumps(ev, ensure_ascii=False, sort_keys=True))


def _asset_now(root: Path, entry: dict) -> tuple[object, str]:
    """资产现盘现值与文件 sha256；path／pointer 不在场即失败关闭。"""
    path = root / str(entry.get("path") or "")
    if not path.is_file():
        raise HandbookError(f"资产 {entry.get('id')} 的 path 不在场：{entry.get('path')}")
    data = path.read_bytes()
    file_sha = hashlib.sha256(data).hexdigest()
    pointer = str(entry.get("pointer") or "")
    if pointer == "<whole-file>":
        return "sha256:" + file_sha, file_sha
    try:
        doc = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise HandbookError(f"资产 {entry.get('id')} 的 path 不是合法 TOML：{exc}") from exc
    cur = doc
    for part in pointer.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise HandbookError(f"资产 {entry.get('id')} 的 pointer 不在场：{pointer}")
        cur = cur[part]
    return cur, file_sha


def _asset_rows(root: Path) -> list[dict]:
    """资产表：声明 → 现盘 → 已签包，逐条算 已签／漂移／未签／缺失。"""
    doc = _read_toml(root / "core/law/assets.toml")
    raw = doc.get("asset") or []
    if not isinstance(raw, list):
        raise HandbookError("core/law/assets.toml 的 asset 不是表数组")
    events = _read_ndjson(root / "core/law/signoffs.ndjson")
    packets = _packet_docs(root)
    retracted = {ev["target"]["digest"] for ev in events
                 if ev.get("kind") == "signoff_retracted"
                 and isinstance(ev.get("target"), dict)
                 and isinstance(ev["target"].get("digest"), str)}
    latest: dict[str, int] = {}
    for i, ev in enumerate(events):
        if ev.get("kind") != "human_signed" or _event_digest(ev) in retracted:
            continue
        packet = packets.get(ev.get("packet_hash"))
        if packet is None:
            continue
        for change in packet.get("changes") or []:
            if not isinstance(change, dict):
                continue
            fid = str(change.get("fact_id") or "")
            if fid.startswith("assert:"):
                latest[fid[len("assert:"):]] = i
    rows = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise HandbookError("core/law/assets.toml 的 asset 条目不是表")
        aid = str(entry.get("id") or "")
        row = {"id": aid, "path": str(entry.get("path") or ""),
               "pointer": str(entry.get("pointer") or ""),
               "declared": entry.get("value"), "current": None,
               "basis": str(entry.get("basis") or ""), "status": "unsigned"}
        try:
            current, file_sha = _asset_now(root, entry)
        except HandbookError:
            row["status"] = "missing"
            rows.append(row)
            continue
        row["current"] = current
        if current != entry.get("value"):
            row["status"] = "drift"
        elif aid in latest:
            ev = events[latest[aid]]
            detail = _asset_detail(packets[ev["packet_hash"]]) or {}
            if (detail.get("value") == current
                    and detail.get("file_sha256") == file_sha
                    and detail.get("path") == entry.get("path")
                    and detail.get("pointer") == entry.get("pointer")):
                row["status"] = "signed"
            else:
                row["status"] = "drift"
        rows.append(row)
    rows.sort(key=lambda row: _fact_key(row["id"]))
    return rows


def _law_rows(root: Path, signed: set[str]) -> list[dict]:
    rows = []
    for rel in ("core/mathematical-model/context.toml",
                "core/mathematical-model/blobstore.toml"):
        doc = _read_toml(root / rel)
        for formula in doc.get("formula") or []:
            if not isinstance(formula, dict):
                continue
            fid = str(formula.get("fact_id") or "")
            if not fid:
                continue
            rows.append({
                "id": fid,
                "label": str(formula.get("semantic_label") or ""),
                "status": "已签" if fid in signed else "待签",
            })
    rows.sort(key=lambda row: _fact_key(row["id"]))
    return rows


def _capability_budget(root: Path, name: str, definition: dict) -> dict:
    """能力面的预算：现读能力面件（内联形）或法源预算册（指针形）。

    预算册归一批（2026-11-14）：数值住 `core/law/budget-policy.toml`，能力面件只留
    `budget_pointer` 指针——渲染面照旧渲出同一组数字（表版零漂移）。
    """
    budget = definition.get("budget")
    if isinstance(budget, dict) and budget:
        return dict(budget)
    pointer = definition.get("budget_pointer")
    if isinstance(pointer, str) and pointer.strip():
        path = root / "core" / "law" / "budget-policy.toml"
        try:
            return dict(resolve_budget_pointer(pointer, path))
        except BudgetPolicyError as exc:
            raise HandbookError(
                f"能力面 {name} 的 budget_pointer 读不出（fail-closed）：{exc}") from exc
    return {}


def _fixed_input_path(root: Path, rel: str) -> Path:
    """固定输入定位：现布局 root/rel 直读；目标布局按搬位落键（agents→runtime_config、
    树内件→engine_runtime）。两处都不在＝原样回 root/rel（报缺时路径语义不变）。
    """
    direct = root / rel
    if direct.is_file():
        return direct
    parts = Path(rel).parts
    if parts and parts[0] == "runtime":
        candidate = _PATHS.join("runtime_config", parts[-1])
        if candidate.is_file():
            return candidate
        candidate = _PATHS.join("engine_runtime", *parts[1:])
        if candidate.is_file():
            return candidate
    return direct


def _fixed_input_dir(root: Path, rel: str) -> Path:
    """同上，目录形（题库册目录等）。"""
    direct = root / rel
    if direct.is_dir():
        return direct
    parts = Path(rel).parts
    if parts and parts[0] == "runtime":
        return _PATHS.join("engine_runtime", *parts[1:])
    return direct


def _capability_rows(root: Path) -> list[dict]:
    caps_doc = _read_toml(_PATHS.join("runtime_config", "capabilities.toml"))
    raw_caps = caps_doc.get("capability") or {}
    caps: dict[str, dict] = {}
    for name, definition in raw_caps.items():
        if not isinstance(definition, dict):
            continue
        caps[canonical_capability(name)] = {
            "name": canonical_capability(name),
            "source_id": str(name),
            "tools": list(definition.get("tools") or []),
            "budget": _capability_budget(root, str(name), definition),
        }

    plans_doc = _read_toml(_fixed_input_path(root, "runtime/agents/plan.toml"))
    locations: dict[str, set[str]] = {name: set() for name in caps}
    criteria: dict[str, set[str]] = {name: set() for name in caps}
    for plan_id, plan in (plans_doc.get("plan") or {}).items():
        if not isinstance(plan, dict):
            continue
        for step in plan.get("step") or []:
            if not isinstance(step, dict):
                continue
            requested = step.get("capability") or step.get("agent")
            if not requested:
                continue
            cname = canonical_capability(requested)
            if cname not in caps:
                continue
            locations[cname].add(f"{plan_id}:{step.get('id', '?')}")
            if step.get("gate"):
                criteria[cname].add(str(step["gate"]))

    tasks_doc = _read_toml(_fixed_input_path(root, "runtime/agents/tasks.toml"))
    plan_gates: dict[str, set[str]] = {}
    for _task_id, task in (tasks_doc.get("task") or {}).items():
        if not isinstance(task, dict):
            continue
        plan_id = str(task.get("plan") or "")
        if task.get("gate"):
            plan_gates.setdefault(plan_id, set()).add(str(task["gate"]))
    for cname, locs in locations.items():
        for loc in locs:
            plan_id = loc.split(":", 1)[0]
            criteria[cname].update(plan_gates.get(plan_id, set()))

    rows = []
    for name in sorted(caps):
        budget = caps[name]["budget"]
        rows.append({
            "name": name,
            "tools": len(caps[name]["tools"]),
            "tool_list": list(caps[name]["tools"]),
            "budget": "/".join(str(budget.get(key, "—")) for key in
                               ("calls", "tokens", "context_tokens")),
            "criteria": _join(criteria[name]),
            "locations": _join(locations[name]),
        })
    return rows


def _budget_rows(root: Path) -> list[dict]:
    """轮次预算与收口参数（现读能力面工牌，代码零字面量）。

    每张能力面三格：轮数上限（max_turns）／收敛比例（investigation_converge_ratio，
    分数串）／停滞轮数（investigation_stall_rounds）。没声明的写「—」——缺键＝
    不投（失败关闭，不猜默认值）。
    """
    caps_doc = _read_toml(_fixed_input_path(root, "runtime/agents/capabilities.toml"))
    rows: list[dict] = []
    for name, definition in (caps_doc.get("capability") or {}).items():
        if not isinstance(definition, dict):
            continue
        ratio = str(definition.get("investigation_converge_ratio") or "").strip()
        rounds = definition.get("investigation_stall_rounds")
        rows.append({
            "name": canonical_capability(name),
            "max_turns": definition.get("max_turns"),
            "ratio": ratio or "—",
            "stall": rounds if isinstance(rounds, int) and not isinstance(rounds, bool)
            else "—",
        })
    rows.sort(key=lambda row: row["name"])
    return rows


def _plan_ratio_rows(root: Path) -> list[dict]:
    """计划级收口比例（现读计划件，代码零字面量）。

    无提案收口提醒批（2026-11-14）与交付面收口批（law/delivery-nudge，2026-11-15）
    的比例住 `runtime/agents/plan.toml` 的计划段（`no_proposal_nudge_ratio`／
    `delivery_nudge_ratio`）：本单计划没声明就沿用 `recreate_loop` 段（生产值
    所在段）。没声明的写「—」——缺段／值 "0"＝关（失败关闭，不猜默认值）。
    """
    plan_doc = _read_toml(_fixed_input_path(root, "runtime/agents/plan.toml"))
    rows: list[dict] = []
    for name, plan in (plan_doc.get("plan") or {}).items():
        if not isinstance(plan, dict):
            continue
        rows.append({
            "plan": str(name),
            "no_proposal":
                str(plan.get("no_proposal_nudge_ratio") or "").strip() or "—",
            "delivery":
                str(plan.get("delivery_nudge_ratio") or "").strip() or "—",
        })
    rows.sort(key=lambda row: row["plan"])
    return rows


def _tool_rows(root: Path, caps: list[dict]) -> list[dict]:
    plates = _load_plates(_fixed_input_path(root, "runtime/sihruntime/devices.py"))
    members: dict[str, set[str]] = {}
    for cap in caps:
        for tool in cap["tool_list"]:
            members.setdefault(str(tool), set()).add(cap["name"])
    rows = []
    for tool in sorted(plates):
        plate = plates[tool] if isinstance(plates[tool], dict) else {}
        rows.append({
            "name": tool,
            "purpose": _first_sentence(plate.get("spec") or "") or "—",
            "capabilities": _join(members.get(tool, set())),
        })
    return rows


def _render_rows(root: Path) -> list[dict]:
    doc = _read_toml(_fixed_input_path(root, "runtime/agents/render_policy.toml"))
    rows = []
    for slot in doc.get("slot") or []:
        if not isinstance(slot, dict):
            continue
        order = slot.get("order")
        rows.append({
            "kind": str(slot.get("kind") or ""),
            "to": str(slot.get("to") or ""),
            "order": int(order) if isinstance(order, int) else None,
        })
    rows.sort(key=lambda row: (row["to"], row["order"] is None,
                               row["order"] or 0, row["kind"]))
    return rows


# ---------------------------------------------------------------------------
# 指纹与渲染
# ---------------------------------------------------------------------------


def _join_dist(dist: dict) -> str:
    """分布表 → 一句（键字典序；空表＝—）。"""
    return "、".join(f"{key} {value}" for key, value in sorted(dist.items())) or "—"


def _bench_rows(root: Path) -> list[dict]:
    """题库跑批器的事实（现读册子与题目册；代码零字面量）。

    题数与三考场／类别／环境形的分布来自题目册（真读，不抄）；真模型档的护栏
    与成绩账字段闭集来自册子 [run]。
    """
    bench = _fixed_input_path(root, BENCH_INPUT)
    doc = _read_toml(bench)
    index = doc.get("question") or []
    run = doc.get("run") or {}
    venues: dict[str, int] = {}
    categories: dict[str, int] = {}
    envs: dict[str, int] = {}
    enabled = 0
    for row in index:
        if not isinstance(row, dict):
            continue
        book = bench.parent / str(row.get("book") or "")
        question = _read_toml(book).get("question") or {}
        if not isinstance(question, dict):
            continue
        source = question.get("source") or {}
        venue = str(source.get("origin") or "").split(":", 1)[0]
        venues[venue] = venues.get(venue, 0) + 1
        category = str(question.get("category") or "")
        categories[category] = categories.get(category, 0) + 1
        env = question.get("env") or {}
        form = str(env.get("form") or "")
        envs[form] = envs.get(form, 0) + 1
        if question.get("enabled") is True:
            enabled += 1
    fields = [str(name) for name in (run.get("scorecard_fields") or [])]
    verdicts = [str(name) for name in (run.get("verdicts") or [])]
    kinds = [str(name) for name in (run.get("abort_kinds") or [])]
    skips = [str(name) for name in (run.get("skip_terminals") or [])]
    return [
        {"item": "题库册", "value": BENCH_INPUT},
        {"item": "题数", "value": f"{len(index)}（在册 {enabled}）"},
        {"item": "考场分布", "value": _join_dist(venues)},
        {"item": "类别分布", "value": _join_dist(categories)},
        {"item": "环境形分布", "value": _join_dist(envs)},
        {"item": "真模型档护栏",
         "value": f"max_tokens={run.get('max_tokens')}｜max_rounds={run.get('max_rounds')}"},
        {"item": "成绩账字段闭集", "value": "、".join(fields) or "—"},
        {"item": "成绩行终态闭集", "value": "、".join(verdicts) or "—"},
        {"item": "坏收场死因闭集", "value": "、".join(kinds) or "—"},
        {"item": "前置闸终态闭集",
         "value": ("、".join(skips) or "—（闸关：终态不跳，照判）")},
    ]


def input_files(root: Path) -> list[Path]:
    """本次生成实际读取的全部输入（固定件＋签核包仓里的包＋题库册与题目册）。"""
    paths = []
    for rel in FIXED_INPUTS:
        path = _fixed_input_path(root, rel)
        if not path.is_file():
            raise HandbookError(f"缺输入文件：{rel}")
        paths.append(path)
    bench = _fixed_input_path(root, BENCH_INPUT)
    if not bench.is_file():
        raise HandbookError(f"缺输入文件：{BENCH_INPUT}")
    paths.append(bench)
    questions_dir = _fixed_input_dir(root, BENCH_QUESTIONS_DIR)
    books = sorted(path for path in questions_dir.rglob("*.toml")
                   if path.is_file())
    if not books:
        raise HandbookError(f"缺输入文件：{BENCH_QUESTIONS_DIR}/**/*.toml")
    paths.extend(books)
    store = _packet_store(root)
    if store.is_dir():
        paths.extend(sorted(path for path in store.glob("*.json") if path.is_file()))
    return paths


def inputs_sha(root: Path) -> str:
    """输入指纹：相对路径＋文件内容摘要的规范拼接，再取 sha16。"""
    lines = []
    for path in input_files(root):
        rel = path.relative_to(root).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{rel}\t{digest}")
    lines.sort()
    return sha16("\n".join(lines))


def build_model(root: Path) -> dict:
    """现算手册模型（测试可直接对模型断言，不必解析 Markdown）。"""
    caps = _capability_rows(root)
    signed = _signed_facts(root)
    laws = _law_rows(root, signed)
    assets = _asset_rows(root)
    counts = {"signed": 0, "drift": 0, "unsigned": 0, "missing": 0}
    for row in assets:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {
        "caps": caps,
        "tools": _tool_rows(root, caps),
        "laws": laws,
        "render": _render_rows(root),
        "gates": _load_gates(_fixed_input_path(root, "runtime/sihruntime/gates.py")),
        "signed": sum(1 for row in laws if row["status"] == "已签"),
        "unsigned": sum(1 for row in laws if row["status"] == "待签"),
        "assets": assets,
        "asset_counts": counts,
        "bench": _bench_rows(root),
        "budget": _budget_rows(root),
        "plan_ratios": _plan_ratio_rows(root),
    }


def render(root: Path | None = None) -> str:
    root = Path(root) if root is not None else repo_root()
    model = build_model(root)
    lines = [HEADER, f"<!-- inputs_sha: {inputs_sha(root)} -->", "",
             "# 运行时手册（机械投影）", ""]

    lines += [SECTIONS[0], ""]
    lines.append(f"- 工具总数：{len(model['tools'])}")
    lines.append(f"- 能力面数：{len(model['caps'])}")
    lines.append(f"- 法条数：{len(model['laws'])}")
    lines.append(f"- 已签：{model['signed']}")
    lines.append(f"- 未签：{model['unsigned']}")
    ac = model["asset_counts"]
    lines.append(f"- 资产数：{len(model['assets'])}")
    lines.append(f"- 资产已签：{ac.get('signed', 0)}")
    lines.append(f"- 资产漂移：{ac.get('drift', 0)}")
    lines.append(f"- 资产未签：{ac.get('unsigned', 0)}")
    lines.append(f"- 资产缺失：{ac.get('missing', 0)}")
    lines.append("")

    lines += [SECTIONS[1], "",
              "| 能力面 | 工具数 | 预算(calls/tokens/ctx) | 判据 | 挂在哪张计划的哪步 |",
              "|---|---|---|---|---|"]
    for row in model["caps"]:
        lines.append("| " + " | ".join((
            _cell(row["name"]), str(row["tools"]), _cell(row["budget"]),
            _cell(row["criteria"]), _cell(row["locations"]))) + " |")
    lines.append("")

    lines += [SECTIONS[2], "",
              "| 工具 | 一句话用途 | 出现在哪些能力面 |",
              "|---|---|---|"]
    for row in model["tools"]:
        lines.append("| " + " | ".join((
            _cell(row["name"]), _cell(row["purpose"]),
            _cell(row["capabilities"]))) + " |")
    lines.append("")

    lines += [SECTIONS[3], "",
              "| 编号 | 一句话 | 状态 |",
              "|---|---|---|"]
    for row in model["laws"]:
        lines.append("| " + " | ".join((
            _cell(row["id"]), _cell(row["label"]), row["status"])) + " |")
    lines.append("")

    lines += [SECTIONS[4], "",
              "| kind | 槽位 | 顺序 |",
              "|---|---|---|"]
    for row in model["render"]:
        lines.append("| " + " | ".join((
            _cell(row["kind"]), _cell(row["to"]),
            "—" if row["order"] is None else str(row["order"]))) + " |")
    lines.append("")

    lines += [SECTIONS[5], "",
              "| 名字 | 语义一句 |",
              "|---|---|"]
    for name in sorted(model["gates"]):
        lines.append("| " + " | ".join((
            _cell(name), _cell(model["gates"][name]))) + " |")
    lines.append("")

    lines += [SECTIONS[6], ""]
    pending = [row for row in model["laws"] if row["status"] == "待签"]
    if pending:
        for row in pending:
            lines.append(f"- {row['id']}　{row['label']}")
    else:
        lines.append("（无）")
    lines.append("")

    lines += [SECTIONS[7], "",
              "| 资产 | 路径 | 指针 | 现值 | 依据 | 状态 |",
              "|---|---|---|---|---|---|"]
    status_cn = {"signed": "已签", "drift": "漂移",
                 "unsigned": "未签", "missing": "缺失"}
    for row in model["assets"]:
        lines.append("| " + " | ".join((
            _cell(row["id"]), _cell(row["path"]), _cell(row["pointer"]),
            _cell(row["current"]), _cell(row["basis"]),
            status_cn.get(row["status"], row["status"]))) + " |")
    if not model["assets"]:
        lines.append("| — | — | — | — | — | — |")
    lines.append("")

    lines += [SECTIONS[8], "",
              "| 项 | 值 |",
              "|---|---|"]
    for row in model["bench"]:
        lines.append("| " + " | ".join((_cell(row["item"]), _cell(row["value"]))) + " |")
    lines.append("")

    lines += [SECTIONS[9], "",
              "| 能力面 | 轮数上限 | 收敛比例 | 停滞轮数 |",
              "|---|---|---|---|"]
    for row in model["budget"]:
        lines.append("| " + " | ".join((
            _cell(row["name"]), _cell(row["max_turns"]),
            _cell(row["ratio"]), _cell(row["stall"]))) + " |")
    lines.append("")
    lines.append("- 收敛提醒：步内预算已用比例达阈值、且本步尚无提案产物 → 恰投一次"
                 "（「预算已过三分之二，开始收敛」）。")
    lines.append("- 停滞提醒：连续若干轮无新证据（新文件读取或新搜索模式，按账本现算）"
                 "→ 恰投一次（「调查似在打转」）。")
    lines.append("- 两道提醒各自独立：谁先满足谁投，都满足各投一次，不互斥。")
    lines.append("- 三档数字未校准 v1（校准读数待补）；出处与注记见能力面工牌"
                 "runtime/agents/capabilities.toml。")
    lines.append("")
    lines += ["| 计划 | 无提案收口比例 | 交付收口比例 |",
              "|---|---|---|"]
    for row in model["plan_ratios"]:
        lines.append("| " + " | ".join((_cell(row["plan"]),
                                        _cell(row["no_proposal"]),
                                        _cell(row["delivery"]))) + " |")
    lines.append("")
    lines.append("- 无提案收口提醒：产提案步（能力面持有 propose_patch 的步——investigate／build 类）"
                 "轮数过半仍无一次成功补丁提案 → 恰投一次"
                 "（「请把当前诊断落成补丁提案——部分修复也可交付，空卷将按失败判」）。")
    lines.append("- 交付提醒：交付型步（能力面持有 present＋task_done 的步——build 类）"
                 "轮数过半仍无一次 present 声明（被拒不算——被拒＝没声明成）→ 恰投一次"
                 "（「请把已落盘的工作用 present 声明、task_done 收尾，让验收管线判定——"
                 "红了会打回重试，按失败点迭代；没做完的部分如实写进 summary」）。")
    lines.append("- 比例住计划件 runtime/agents/plan.toml；本单计划没声明就沿用 recreate_loop 段"
                 "（生产值所在段）；值 \"0\"／缺段＝关（行为逐字节不变）。")
    lines.append("- 无提案收口比例未校准 v1（20 题首分读数：空补丁 5 单 16-21 轮全在 30 轮上限内自然收口），"
                 "候 bench/chat 多样化后重校。")
    lines.append("- 交付比例未校准 v1（真活冒烟 s5da56876e1 读数：30 轮 24 shell 1 write 零交付"
                 "轮尽空卷），候施工多样化后重校。")
    lines.append("")
    return "\n".join(lines)


def write_document(root: Path | None = None, out: Path | None = None) -> Path:
    root = Path(root) if root is not None else repo_root()
    out = Path(out) if out is not None else root / DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(root), encoding="utf-8")
    return out


def check_document(root: Path | None = None, out: Path | None = None) -> CheckResult:
    root = Path(root) if root is not None else repo_root()
    out = Path(out) if out is not None else root / DEFAULT_OUT
    expected = render(root)
    if not out.is_file():
        return CheckResult(ok=False, missing=True, diff="")
    actual = out.read_text(encoding="utf-8")
    if actual == expected:
        return CheckResult(ok=True, missing=False, diff="")
    diff_lines = list(difflib.unified_diff(
        actual.splitlines(), expected.splitlines(),
        fromfile="disk", tofile="computed", lineterm="", n=3))
    return CheckResult(ok=False, missing=False,
                       diff="\n".join(diff_lines[:20]))


def display_path(path: Path, root: Path) -> str:
    """命令行回执里尽量写相对路径，不把绝对路径带进用户面。"""
    try:
        return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except (ValueError, OSError):
        return Path(path).name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sih handbook",
                                     description="机械投影运行时手册")
    parser.add_argument("--out", default=None, help=f"输出路径（默认 {DEFAULT_OUT}）")
    parser.add_argument("--check", action="store_true",
                        help="现算与盘上逐字节比较，不一致退出 1")
    parser.add_argument("--root", default=None, help="输入根（默认本仓根）")
    args = parser.parse_args(argv)
    root = Path(args.root) if args.root else repo_root()
    out = Path(args.out) if args.out else root / DEFAULT_OUT
    try:
        if args.check:
            result = check_document(root, out)
            if result.ok:
                print(f"一致：{display_path(out, root)}")
                return 0
            if result.missing:
                print(f"缺文件：{display_path(out, root)}（先跑 sih handbook 生成）",
                      file=sys.stderr)
                return 2
            print(result.diff)
            return 1
        written = write_document(root, out)
        print(f"已生成：{display_path(written, root)}")
        return 0
    except HandbookError as exc:
        print(f"出错：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
