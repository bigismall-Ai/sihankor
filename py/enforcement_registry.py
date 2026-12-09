#!/usr/bin/env python3
"""执法登记册（enforcement-registry）——给每条法条立执法牌：扫描器出候选、三态登记、三查对表、门禁台账判读。

用法：
    python3 py/enforcement_registry.py scan      # 扫模型书全公式渲候选面（生成物，手改即红）＋种子召回观察项
    python3 py/enforcement_registry.py stats     # 登记册三态计数＋pure_law 占比（自报面口径）
    python3 py/enforcement_registry.py verify    # 第 24 道门：登记册装载即验＋三查对表＋台账判读，红点名
    python3 py/enforcement_registry.py --staged  # pre-commit 快面：暂存登记册 schema 校验（坏即拒＋单行 revert 指引）
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON。

判据住数据件（core/law/enforcement-registry.toml）：三态闭集／一期钉型闭集／upgrade_when
谓词闭集／错误码借用甄别规则／红条件闭集全在册，代码只求值。登记册不变量照 coverage
双向覆盖同款：**每条模型书公式恰一行登记**（三态任一），一行不少一行不多（R2-3：扫描器
是定性排序器不是覆盖守门人，召回自证降为观察项——漏种子记报告不红）。

震荡机制批（2026-11-16，exp-oscillation-SPEC.md）增两面：
  · 红清单差集（法→码完备性升格）：声明面（在册全法条）− enforced 面（有效承载）＝红清单，
    三态归因（显式登记＝有效承载／隐式如 borrow_only＝永不转绿只进升级队列／断链＝点名候办批）。
    归因规则与优先序住本件 [redlist] 段，代码只求值；红清单是观察面，不驱动门禁判词。
  · 锚核验通道（法源改行无人知）：登记册 [anchors] 段的 covers 面（哪条法由哪件忠实性
    锚见证）× 忠实性锚自己声明的 covers 行做切片核验——文件在／行在界内／上下文引文逐字在；
    法源改一行、锚未随 → 当场红（震荡探测的传感器）。锚表住本件 [anchors] 段；
    锚件的 covers 行由锚件自己声明（ANCHOR_COVERS 常量，AST 读取不执行）。

台账 SQLite 批（S2，2026-12-02，用户裁定「台账需要优化，并行推进是常态」「台账进 sqlite，
用数据库排队事务来管理」→ RUL ledger-sqlite-s1 基建批）：门禁账（core/law/gate-ledger.ndjson）
的**写与读切到 SQLite 流 gate**——旧文件自此只读史（原件一字不改），并行跑门不再产生文件级
合并冲突。判据住 core/law/ledger-policy.toml（[streams.gate]／[db]），本件只求值：
  · 读：load_ledger(LEDGER) 走 DB 流 gate 末行；显式路径（测试用）仍旧文件逐行读（旧测试零改）。
  · 写：append_ledger_row 写 DB 流 gate（origin=live），旧文件不再增长。
  · 迁移：首次读（流内 0 行且旧账在盘）自动 import_legacy 逐行导入，幂等不重复落。
  · 失败关闭：政策件缺段／库路不可解析 ⇒ LedgerError（不静默降级、不退回旧文件）。
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import ledgerdb  # noqa: E402  台账 SQLite 底座（S2：门禁账读写切库——判据住政策件，本件只求值）

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根与逻辑键一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
REGISTRY = ROOT / "core" / "law" / "enforcement-registry.toml"
LEDGER = ROOT / "core" / "law" / "gate-ledger.ndjson"
CANDIDATES = ROOT / "generated" / "model" / "enforcement-candidates.tsv"
MODEL_DIR = ROOT / "core" / "mathematical-model"
GATES_SRC = ROOT / "py" / "gates.py"
SELF_GATE = "执法登记"

# 扫描语料（执法点生态面）：py 全家＋钩子＋运行时源＋见证夹具。词表闭集住本件声明面。
SCAN_GLOBS = ("py/*.py", "py/hooks/*", "py/ironbird/*.py", "py/eyes/*.py",
              "py/witness/*.toml", "runtime/sihruntime/*.py")

# 召回种子集（只模型书条目，R2-3：全数真核后冻结；漏任一记观察项报告，不红）。
SEED_FACTS = ("AGT-05", "AGT-08", "AGT-12", "AGT-14", "AGT-18", "AGT-19", "AGT-20",
              "CTX-10", "CTX-15", "CTX-16", "CTX-18", "CTX-22", "CTX-23")

ENTRY_KEYS = frozenset({"fact_id", "book", "enforcers", "tests", "watchers",
                        "status", "note", "upgrade_when", "deadline", "ruling"})
TEST_KEYS = frozenset({"type", "ref", "runned_by"})


def anchor_table(doc: dict) -> dict[str, dict]:
    """忠实性锚表：锚 id → {file, ...}（判据住本件 [anchors] 段，代码只求值）。"""
    sec = doc.get("anchors") or {}
    out: dict[str, dict] = {}
    for row in sec.get("entry") or []:
        if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"].strip():
            out[row["id"].strip()] = row
    return out


def anchor_covers_of(path: Path) -> list[dict] | None:
    """读锚件的 covers 行（模块级 ANCHOR_COVERS 常量；AST 取值，不执行锚件）。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "ANCHOR_COVERS":
                    try:
                        val = ast.literal_eval(node.value)
                    except (ValueError, SyntaxError):
                        return None
                    if isinstance(val, (list, tuple)):
                        return [v for v in val if isinstance(v, dict)]
                    return None
    return None


def anchor_slice_problems(doc: dict, root: Path = ROOT,
                           formulas: dict[str, str] | None = None) -> list[str]:
    """锚核验通道（切片核验）：登记册 [anchors] 段的 covers 面 × 忠实性锚的 covers 行。

    四查：①文件在（锚件与法源文件都在盘）；②行在界内（line ≤ 源文件行数）；
    ③上下文引文逐字在（引文落在锚行或其后 line_window 行内）；④法条在册＋登记册在册
    （fact_id 在模型册在册且登记册有该行——登记册每条的 covers 面由此表给出）。
    另查：锚表声明的 covers 集与锚件自己声明的 covers 行须一致（双向脱钩即红）。
    法源改一行、锚未随 → 当场红（震荡探测的传感器）。
    """
    problems: list[str] = []
    if formulas is None:
        formulas = load_formulas()
    sec = doc.get("anchors") or {}
    try:
        window = int(sec.get("line_window", 1))
    except (TypeError, ValueError):
        window = 1
    anchors = anchor_table(doc)
    rows = {r.get("fact_id"): r for r in (doc.get("entry") or []) if isinstance(r, dict)}
    if not anchors:
        return problems              # 锚面未部署（本册无 [anchors] 段）→ 无从核验，不判红

    for aid, a in sorted(anchors.items()):
        apath = root / str(a.get("file") or "")
        if not apath.is_file():
            problems.append(f"锚 {aid}：锚件不在场 {a.get('file')}")
            continue
        covers = anchor_covers_of(apath)
        if covers is None:
            problems.append(f"锚 {aid}：锚件无 ANCHOR_COVERS 声明（covers 行缺）")
            continue
        declared = {str(c) for c in (a.get("covers") or [])}
        in_file = {str(r.get("fact_id")) for r in covers}
        if declared != in_file:
            problems.append(f"锚 {aid}：covers 双向脱钩（锚表声明 {sorted(declared)}，"
                            f"锚件声明 {sorted(in_file)}）")
        for row in covers:
            fid = str(row.get("fact_id") or "?")
            f = str(row.get("file") or "")
            ln = row.get("line")
            quote = str(row.get("quote") or "")
            if fid not in formulas:
                problems.append(f"锚 {aid}：法条 {fid} 不在模型册在册")
            reg_row = rows.get(fid)
            if reg_row is None:
                problems.append(f"锚 {aid}：法条 {fid} 在登记册无行（登记册在册面缺）")
            elif not (reg_row.get("enforcers") or []):
                problems.append(f"锚 {aid}：登记册 {fid} 行无执法点（enforcers 空）")
            tpath = root / f
            if not tpath.is_file():
                problems.append(f"锚 {aid}：法源文件不在场 {f}")
                continue
            try:
                lines = tpath.read_text(encoding="utf-8").splitlines()
            except OSError as e:
                problems.append(f"锚 {aid}：法源文件读不了 {f}：{e}")
                continue
            if not isinstance(ln, int) or ln < 1 or ln > len(lines):
                problems.append(f"锚 {aid}：行号越界（{f} 共 {len(lines)} 行，锚 {ln!r}）")
                continue
            hay = "\n".join(lines[ln - 1: ln + window])
            if not quote:
                problems.append(f"锚 {aid}：covers 行缺引文（{fid}）")
            elif quote not in hay:
                problems.append(f"锚 {aid}：引文不在锚行窗口（{f}:{ln}）——法源改行、锚未随")
    # 锚表漏登即红：盘上忠实性锚件须全部登记（判据住登记册 [anchors] 段的
    # scan_dir／scan_glob——代码只求值，不私设扫描面）。
    scan_dir = str(sec.get("scan_dir") or "").strip()
    scan_glob = str(sec.get("scan_glob") or "").strip()
    if scan_dir and scan_glob:
        sdir = root / scan_dir
        if not sdir.is_dir():
            problems.append(f"锚表扫描面不在场：{scan_dir}")
        else:
            registered = {str(a.get("file") or "").replace("\\", "/")
                          for a in anchors.values()}
            for p in sorted(sdir.glob(scan_glob)):
                if not p.is_file():
                    continue
                rel = p.relative_to(root).as_posix()
                if rel not in registered:
                    problems.append(
                        f"锚 {p.stem}：锚件在场但锚表未登记（漏登即红）——"
                        f"{rel}")
    return problems


def emit(status: str, detail, code: int) -> int:
    from page_ledger.policy import receipt_with_mode  # noqa: PLC0415 晚加载：回执并会话覆盖字段
    payload = receipt_with_mode({"tool": "enforcement-registry", "status": status,
                                 "detail": detail, "forms_pending": []})
    print(json.dumps(payload, ensure_ascii=False))
    return code


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ==========================================================================
# 一、门名真身与甄别规则（真身住代码事实，照 coverage.load_watch_refs 先例）
# ==========================================================================
def gate_names(include_self: bool = True) -> tuple[str, ...]:
    """GATES 门名真身：从 py/gates.py 的 GATES 表机械抽（单一事实源＝gates.py）。"""
    src = GATES_SRC.read_text(encoding="utf-8")
    names = re.findall(r'\("([^"]+)",\s*"[a-z0-9-]+"', src)
    return tuple(names) if include_self else tuple(n for n in names if n != SELF_GATE)


def gate_names_excluding_self() -> tuple[str, ...]:
    """runned_by 闭集面：GATES 门名去掉执法登记门自己（循环自锁）。"""
    return gate_names(include_self=False)


def _discriminator_patterns(doc: dict | None = None) -> list[str]:
    """借用甄别规则住数据件 [discriminator].borrow_patterns；缺册即红（fail-closed）。"""
    if doc is None:
        doc = load_registry()
    pats = doc.get("discriminator", {}).get("borrow_patterns")
    if not pats:
        raise RuntimeError("登记册缺 [discriminator].borrow_patterns（甄别规则必须住数据件）")
    return list(pats)


def is_borrow_line(line: str, doc: dict | None = None) -> bool:
    """法 ID 出现在 Reject(...)／"rule": 字面量＝引用非执法（R2-7）。

    <ID> 占位在行判读时展开为通用法 ID 类（扫描器逐条判读时另按具体法 ID 定点展开）。"""
    return any(re.search(p.replace("<ID>", "[A-Z0-9][A-Z0-9-]*"), line)
               for p in _discriminator_patterns(doc))


# ==========================================================================
# 二、登记册装载（失败关闭）与 schema 校验（键闭集、三态、钉型、谓词、必带件）
# ==========================================================================
def load_registry(path: Path = REGISTRY) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def schema_problems(doc: dict) -> list[str]:
    """装载即验：段与键闭集＋逐条必带件（判据住 [schema]／[gate] 段，本函数只求值）。"""
    problems: list[str] = []
    schema = doc.get("schema") or {}
    statuses = set(schema.get("statuses") or [])
    nail_types = set(schema.get("nail_types") or [])
    predicates = set(schema.get("upgrade_predicates") or [])
    if not statuses or not nail_types or not predicates:
        return ["缺 [schema] 闭集（statuses／nail_types／upgrade_predicates）——判据面没了"]
    gates = set(gate_names(include_self=False))
    reg = doc.get("registry")
    if not isinstance(reg, dict) or not all(
            isinstance(reg.get(k), str) and reg[k].strip()
            for k in ("schema", "ruling")):
        problems.append("[registry] 缺 schema／ruling 指针")
    for sec in ("discriminator", "gate"):
        if not doc.get(sec):
            problems.append(f"缺 [{sec}] 段（判据住数据件，代码不私设）")

    rows = doc.get("entry")
    if not isinstance(rows, list) or not rows:
        return problems + ["登记册无任何 [[entry]]（空册不登记）"]
    seen: set[str] = set()
    for i, row in enumerate(rows, start=1):
        tag = f"[[entry]] 第 {i} 条 {row.get('fact_id', '?')}"
        if not isinstance(row, dict):
            problems.append(f"{tag} 不是表")
            continue
        extra = set(row) - ENTRY_KEYS
        if extra:
            problems.append(f"{tag} 多键 {sorted(extra)}（键闭集，防拼写走私）")
        fid = row.get("fact_id")
        if not (isinstance(fid, str) and fid.strip()):
            problems.append(f"{tag} 缺 fact_id")
            continue
        if fid in seen:
            problems.append(f"登记行 fact_id 重复：{fid}")
        seen.add(fid)
        if not (isinstance(row.get("book"), str) and row["book"].strip()):
            problems.append(f"{fid} 缺 book（来历书名）")
        if row.get("status") not in statuses:
            problems.append(f"{fid} status 不在状态闭集 {sorted(statuses)}")
        if not (isinstance(row.get("note"), str) and row["note"].strip()):
            problems.append(f"{fid} 缺 note（来历一句——每行定性必须留依据）")
        if not (isinstance(row.get("watchers"), list) and row["watchers"]):
            problems.append(f"{fid} 缺 watchers（凡设备必被盯）")

        status = row.get("status")
        if status == "broken":
            if not (isinstance(row.get("note"), str) and row["note"].strip()):
                problems.append(f"{fid} 裸 broken：缺 note（已认债须写明债是什么）")
            if not (isinstance(row.get("deadline"), str) and row["deadline"].strip()):
                problems.append(f"{fid} 裸 broken：缺 deadline（截止批号）")
        if status == "pure_law":
            pred = row.get("upgrade_when")
            if not (isinstance(pred, str) and pred.strip()):
                problems.append(f"{fid} pure_law 缺 upgrade_when（无钟的推延＝合法掏空）")
            elif pred not in predicates:
                problems.append(f"{fid} upgrade_when 不在谓词闭集 {sorted(predicates)}：{pred!r}")
        for k in ("enforcers", "tests"):
            if k in row and not isinstance(row[k], list):
                problems.append(f"{fid} {k} 须为列表")
        if status == "enforced":
            if not (row.get("enforcers") or []):
                problems.append(f"{fid} enforced 缺 enforcers（执法点不在场即谎报）")
            if not (row.get("tests") or []):
                problems.append(f"{fid} enforced 缺 tests（语义钉不在场即谎报）")
        for j, t in enumerate(row.get("tests") or [], start=1):
            tkey = f"{fid} tests[{j}]"
            if not isinstance(t, dict):
                problems.append(f"{tkey} 不是表")
                continue
            extra = set(t) - TEST_KEYS
            if extra:
                problems.append(f"{tkey} 多键 {sorted(extra)}")
            if t.get("type") not in nail_types:
                problems.append(f"{tkey} 钉型越闭集 {sorted(nail_types)}：{t.get('type')!r}")
            if not (isinstance(t.get("ref"), str) and t["ref"].strip()):
                problems.append(f"{tkey} 缺 ref")
            rb = t.get("runned_by")
            if not (isinstance(rb, str) and rb.strip()):
                problems.append(f"{tkey} runned_by 指空（∉GATES 门名＝假门）")
            elif rb not in gates:
                problems.append(f"{tkey} runned_by 指空：{rb!r} 不在 GATES 门名（真身住 gates.py）")
    return problems


# ==========================================================================
# 三、三查对表（纯函数为主；AST 存在性照 platec.symbols_in 先例）
# ==========================================================================
def load_formulas(model_dir: Path = MODEL_DIR) -> set[str]:
    out: set[str] = set()
    for path in sorted(model_dir.glob("*.toml")):
        for f in tomllib.loads(path.read_text(encoding="utf-8")).get("formula", []):
            out.add(f["fact_id"])
    return out


def _symbols_in(path: Path) -> set[str] | None:
    """顶层符号存在性（照 py/platec.symbols_in 同款 AST 读法；非 .py 返回 None 放行）。"""
    if path.suffix != ".py":
        return None
    try:
        import ast
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return set()
    out: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    out.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
    return out


def enforcer_problems(row: dict, root: Path = ROOT) -> list[str]:
    """三查①执法点在场：file:symbol 逐个解析，文件缺／符号不在顶层即红。

    两种合法形：file:symbol（AST 顶层符号）与整文件路径（非 .py 执法面如 py/hooks/pre-commit
    shell 钩子——无符号可解，只验在场）；plate:<id> 引用形（真身由覆盖门盯）。"""
    problems: list[str] = []
    for ref in row.get("enforcers") or []:
        if isinstance(ref, str) and ref.startswith("plate:"):
            continue  # plate 引用形：有牌借牌（铭牌索引的真身由覆盖门盯）
        path_s, sep, sym = str(ref).rpartition(":")
        if not sep or not path_s or not sym:
            p = root / str(ref)
            if p.is_file() and p.suffix != ".py":
                continue  # 整文件执法面（shell 钩子等）：只验在场
            problems.append(f"{row['fact_id']} 执法点形不合（须 file:symbol 或 plate:<id>）：{ref!r}")
            continue
        p = root / path_s
        if not p.is_file():
            problems.append(f"{row['fact_id']} 执法点不在场（文件缺）：{ref}")
            continue
        names = _symbols_in(p)
        if names is not None and sym not in names:
            problems.append(f"{row['fact_id']} 执法点不在场（符号不在顶层）：{ref}")
    return problems


def ledger_freshness_problems(ledger_path: Path | None, head: str,
                              needed_gates: set[str] | None = None) -> list[str]:
    """红条件⑥：台账缺席／最新行 commit≠HEAD／dirty=true／钉所指门在最新行 reject 即红。

    自门列（执法登记）不计入「钉所指门全绿」——本门自己写台账，计入即循环自锁；
    dirty 只看已跟踪件（worktree 未跟踪在制件不入判读——照本批施工边界）。

    台账最新行取自 DB 流 gate（默认门禁账形态，S2）；显式路径形态仍旧文件末行。
    读不出来（政策件不合／库路不可解析）＝红单，不静默降级。
    """
    if ledger_path is None:
        return ["门禁台账缺席（fail-closed）：core/law/gate-ledger.ndjson 不在场——先跑 py/gates.py"]
    path = Path(ledger_path)
    if not _is_default_ledger(path) and not path.is_file():
        return ["门禁台账缺席（fail-closed）：core/law/gate-ledger.ndjson 不在场——先跑 py/gates.py"]
    try:
        rows = _load_rows_default(path)
    except ledgerdb.LedgerError as exc:
        return [f"门禁台账读不了（fail-closed）：{exc}"]
    if not rows:
        return ["门禁台账为空（fail-closed）——先跑 py/gates.py"]
    last = rows[-1]
    if last.get("commit") != head:
        return [f"门禁台账过旧：最新行 commit {str(last.get('commit'))[:12]} ≠ HEAD {head[:12]}"
                f"——在 HEAD 干净树上重跑 py/gates.py"]
    if last.get("dirty") is True:
        return ["门禁台账过旧：最新行 dirty=true（跑门时工作区有未提交改动）——提交后重跑"]
    problems: list[str] = []
    gate_results = last.get("gates") or {}
    for rb in sorted(needed_gates or set()):
        verdict = gate_results.get(rb)
        if verdict != "ok":
            problems.append(f"三查②败：语义钉所指门「{rb}」在台账最新行为 {verdict!r}"
                            f"（不是 ok）——钉面不真绿，相关 enforced 行是谎报")
    return problems


# ── 门禁账 SQLite 流（S2：读写切库；旧文件变只读史） ──────────────────────
# 流名与事件型现读政策件 [streams.gate]（default_kind＝gate_run）；本处常量只作
# 缺省口径的记号，判据仍在 core/law/ledger-policy.toml。
GATE_STREAM = "gate"
GATE_KIND = "gate_run"


def _is_default_ledger(path: Path) -> bool:
    """默认门禁账路径判定（＝LEDGER 本体）：真＝DB 流形态；其余显式路径＝旧文件形态。"""
    try:
        return Path(path).expanduser().resolve() == LEDGER.resolve()
    except OSError:
        return False


def _gate_conn(*, for_write: bool = True):
    """开门禁账的 SQLite 连接（流 gate）：政策件装载即验 → 开库 → 建表 → 首次自动导入旧账。

    首次自动导入的触发口径：同流行数为 0 且旧账文件在盘 → import_legacy 逐行导入
    （幂等：同流同 legacy 行号已有行则复用，不重复落；坏行拒载，不静默跳过）。
    旧账文件自此只读——本函数是它唯一的入口，之后不再增长。

    `for_write=False`＝读路径：只核验表在位，不建表不升级（R97.5②：没设写授权旗的
    会话读旧库照常读到）；写路径（缺省 True）照旧过写闸。
    """
    policy = ledgerdb.load_policy()
    conn = ledgerdb.connect(policy=policy)
    try:
        ledgerdb.init_db(conn, for_write=for_write)
        if ledgerdb.count_events(conn, GATE_STREAM) == 0 and LEDGER.is_file():
            ledgerdb.import_legacy(conn, GATE_STREAM, LEDGER, policy)
    except Exception:
        conn.close()
        raise
    return conn


def _gate_rows_db() -> list[dict]:
    """DB 流 gate 的行面（payload＝旧行同形对象 {ts,commit,dirty,gates,gates_sha}）。

    去重口径照旧文件读法：同 payload 只留一条（并行分支合并取并集），冲突行全保留、末行为准。
    """
    conn = _gate_conn(for_write=False)   # 读路径：只核验表在位（R97.5②）
    try:
        events = list(ledgerdb.iter_events(conn, GATE_STREAM))
    finally:
        conn.close()
    rows: list[dict] = []
    seen: set[str] = set()
    for ev in events:
        payload = ev.get("payload")
        if not isinstance(payload, dict):
            continue
        key = ledgerdb.canonical_json(payload)
        if key in seen:
            continue
        seen.add(key)
        rows.append(payload)
    return rows


def load_ledger(path: Path) -> list[dict]:
    """只追加台账读法：默认门禁账（＝LEDGER）走 SQLite 流 gate；显式路径仍旧文件逐行读。

    旧读法（逐字节相同行去重；冲突行同 commit 不同 gates_sha 全保留，末行为准）在两形态下一致。
    """
    p = Path(path)
    if _is_default_ledger(p):
        return _gate_rows_db()
    rows: list[dict] = []
    seen: set[str] = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line in seen:
            continue
        seen.add(line)
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            rows.append({"corrupt": line})
    return rows


def ledger_needed_gates(doc: dict) -> set[str]:
    """三查②的对象门集＝enforced 条目语义钉所指的门（自门除外）。"""
    needed: set[str] = set()
    for row in doc.get("entry") or []:
        if row.get("status") != "enforced":
            continue
        for t in row.get("tests") or []:
            rb = t.get("runned_by")
            if isinstance(rb, str) and rb and rb != SELF_GATE:
                needed.add(rb)
    return needed


def verify_problems(registry_path: Path, model_dir: Path, ledger_path: Path | None,
                    head: str, borrow_ids: frozenset[str] | set[str] = frozenset(),
                    candidates_path: Path | None = None,
                    stats: dict[str, dict] | None = None) -> list[str]:
    """第 24 道门全判读：schema＋不变量＋三查＋台账＋候选面新鲜（判据住 [gate].red_conditions）。"""
    try:
        doc = load_registry(registry_path)
    except (OSError, tomllib.TOMLDecodeError) as e:
        return [f"登记册读不了（fail-closed，防 jam）：{e}"]
    problems = schema_problems(doc)
    if any("缺 [schema] 闭集" in p or "不是表" in p for p in problems):
        return problems  # 判据面没了，后面的判读全是空转

    formulas = load_formulas(model_dir)
    rows = doc.get("entry") or []
    ids = [r.get("fact_id") for r in rows if isinstance(r, dict)]
    missing = sorted(formulas - set(ids))
    if missing:
        problems.append(f"不变量破：{len(missing)} 条公式无登记行（一行不少）："
                        f"{'、'.join(missing[:8])}{'…' if len(missing) > 8 else ''}")
    unknown = sorted(set(ids) - formulas)
    if unknown:
        problems.append(f"登记面指向不在册公式（一行不多）：{'、'.join(unknown[:8])}")

    gates = set(gate_names(include_self=False))
    for row in rows:
        if not isinstance(row, dict):
            continue
        fid = row.get("fact_id", "?")
        status = row.get("status")
        # 三查①执法点在场
        if status == "enforced":
            problems += enforcer_problems(row)
            # 错误码借用甄别（R2-7）：borrow-only 的法 ID 不许登记 enforced（引用非执法）
            if fid in borrow_ids:
                problems.append(f"{fid} status 谎报：执法面只有 Reject／rule 字面量借用"
                                f"（引用非执法）——真执法点缺位，应登记 broken-with-note")
            # 三查②语义钉在门禁台账最近行真绿
            for t in row.get("tests") or []:
                rb = t.get("runned_by")
                if rb == SELF_GATE:
                    problems.append(f"{fid} runned_by 指到执法登记门自己（循环自锁）")
        # runned_by 真身二次对表（schema 已查闭集，这里查门名真身未抽到时的兜底）
        for t in row.get("tests") or []:
            if isinstance(t, dict) and t.get("runned_by") and t["runned_by"] not in gates \
                    and t["runned_by"] != SELF_GATE:
                pass  # schema_problems 已点名，不叠红

    # 三查②＋红条件⑥：台账新鲜（最新行）＋钉所指门在最新行真绿
    problems += ledger_freshness_problems(ledger_path, head,
                                          needed_gates=ledger_needed_gates(doc))

    # 候选面新鲜（生成物手改即红——自报门同款纪律）
    if candidates_path is not None and Path(candidates_path).is_file():
        stale = candidates_freshness_problems(Path(candidates_path), model_dir, stats=stats)
        problems += stale
    elif candidates_path is not None:
        problems.append(f"候选面不在场：{candidates_path}——先跑 enforcement_registry.py scan")

    # 锚核验通道（切片核验）：登记册 covers 面 × 忠实性锚 covers 行——
    # 法源改一行、锚未随 → 当场红（震荡探测的传感器；判据住 [anchors] 段）。
    problems += anchor_slice_problems(doc, ROOT, formulas)
    return problems


# ==========================================================================
# 四、扫描器：候选＝排序器（R2-3），种子召回＝观察项（漏一记报告不红）
# ==========================================================================
def _scan_sites() -> list[Path]:
    out: list[Path] = []
    for pattern in SCAN_GLOBS:
        out += sorted(ROOT.glob(pattern))
    return out


_ID_LEFT_CHARS = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-")


def _formula_id_trie(formula_ids) -> dict:
    """法 ID 字典树；terminal 存于 None 键，前缀重叠 ID 各自保留。"""
    root: dict = {}
    for fid in formula_ids:
        node = root
        for ch in fid:
            node = node.setdefault(ch, {})
        node.setdefault(None, []).append(fid)
    return root


def scan_formulas(model_dir: Path = MODEL_DIR) -> tuple[dict[str, str], dict[str, dict]]:
    """返回 (fact_id→book, fact_id→命中统计)。borrow 判读用登记册 [discriminator] 规则。"""
    doc = load_registry()
    patterns = _discriminator_patterns(doc)
    books: dict[str, str] = {}
    for path in sorted(model_dir.glob("*.toml")):
        for f in tomllib.loads(path.read_text(encoding="utf-8")).get("formula", []):
            books[f["fact_id"]] = path.name
    sites = []
    for p in _scan_sites():
        try:
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                sites.append((p, i, line))
        except (OSError, UnicodeDecodeError):
            continue
    trie = _formula_id_trie(books)
    # 借用形只认「本行同时含法 ID 与 Reject(...)／"rule": 字面量」（甄别规则住数据件）
    borrow_pats = {
        fid: [re.compile(p.replace("<ID>", re.escape(fid))) for p in patterns]
        for fid in books
    }
    stats: dict[str, dict] = {
        fid: {"book": book, "hits": 0, "borrow": 0, "example": ""}
        for fid, book in books.items()
    }
    for p, i, line in sites:
        # 旧实现每个 ID 每行最多计一次；字典树可能在同一行多次走到同一 terminal。
        matched: set[str] = set()
        for start, ch in enumerate(line):
            if start and line[start - 1] in _ID_LEFT_CHARS:
                continue
            node = trie.get(ch)
            if node is None:
                continue
            end = start + 1
            while True:
                for fid in node.get(None, ()):
                    if fid in matched:
                        continue
                    if end < len(line) and "0" <= line[end] <= "9":
                        continue
                    matched.add(fid)
                    s = stats[fid]
                    s["hits"] += 1
                    if any(bp.search(line) for bp in borrow_pats[fid]):
                        s["borrow"] += 1
                    if not s["example"]:
                        s["example"] = f"{p.relative_to(ROOT)}:{i}"
                if end >= len(line):
                    break
                node = node.get(line[end])
                if node is None:
                    break
                end += 1
    return books, stats


def borrow_only_ids(stats: dict[str, dict], doc: dict | None = None) -> set[str]:
    """引用非执法集（R2-7）：borrow_exemplars（E13 双证实冻结，数据件说了算）
    ∪ 命中全为借用形的 ID（机械候选信号——Reject 形也可能是真执法，故只作并集来源）。"""
    if doc is None:
        doc = load_registry()
    exemplars = set(doc.get("discriminator", {}).get("borrow_exemplars") or [])
    pure = {fid for fid, s in stats.items() if s["hits"] > 0 and s["hits"] == s["borrow"]}
    return exemplars | pure


# 归因条件闭集（代码只认这四个条件名；条件与状态映射、优先序住数据件 [redlist] 段）。
RED_CONDITIONS = ("borrow-only", "status-enforced", "status-pure-law", "status-broken")


def redlist_diff(registry_doc: dict, formulas: dict[str, str],
                 borrow_ids: set[str] | frozenset[str] | None = None,
                 rules: list[dict] | None = None) -> dict:
    """红清单差集（法→码完备性升格）：声明面（全法条）− enforced 面（有效承载）
    ＝红清单＋三态归因。

    三态（判据住本件 [redlist] 段，代码只求值）：
      explicit  显式登记＝有效承载 → 绿，不进红清单；
      implicit  隐式承载（如法 ID 只在错误路径借用／pure_law 认输态）→ 永不转绿，只进升级队列；
      broken    断链 → 点名候办批（触发条件随行）。
    规则自上而下、先中即停（borrow-only 优先于 status——AGT-05/08 因此落升级队列而非候办批）。
    """
    if rules is None:
        rules = (registry_doc.get("redlist") or {}).get("rule") or []
    out: dict = {"explicit": [], "implicit": [], "broken": [], "red": [],
                 "counts": {"explicit": 0, "implicit": 0, "broken": 0}}
    if not rules:
        out["error"] = "登记册缺 [redlist].rule（归因规则必须住数据件，代码不私设）"
        return out
    rows = {r.get("fact_id"): r for r in (registry_doc.get("entry") or []) if isinstance(r, dict)}
    borrow = set(borrow_ids or ())
    for fid in sorted(formulas):
        row = rows.get(fid)
        if row is None:
            continue                      # 不在册的行不归因（登记册缺行是另一道门的事）
        state = "broken"                  # 兜底 fail-closed：未显式承载即不算绿
        cond = ""
        for rule in rules:
            c = str(rule.get("condition") or "")
            if c not in RED_CONDITIONS:
                continue
            hit = ((c == "borrow-only" and fid in borrow)
                   or (c == "status-enforced" and row.get("status") == "enforced")
                   or (c == "status-pure-law" and row.get("status") == "pure_law")
                   or (c == "status-broken" and row.get("status") == "broken"))
            if hit:
                state = str(rule.get("state") or "broken")
                cond = c
                break
        if state == "explicit":
            out["explicit"].append(fid)
            out["counts"]["explicit"] += 1
            continue
        if state == "implicit":
            trigger = str(row.get("upgrade_when") or "") or (cond or "")
        else:
            trigger = str(row.get("deadline") or "") or "未具名候办批"
        rec = {"fact_id": fid, "book": formulas[fid], "state": state,
               "condition": cond, "trigger": trigger,
               "deadline": str(row.get("deadline") or ""),
               "upgrade_when": str(row.get("upgrade_when") or "")}
        out[state].append(rec)
        out["counts"][state] += 1
        out["red"].append(fid)
    return out


def render_candidates(model_dir: Path = MODEL_DIR,
                      stats: dict[str, dict] | None = None) -> str:
    """候选面（生成物）：全公式逐行渲出——它同时是「每条公式一行登记」不变量的证据面。"""
    if stats is None:
        _, stats = scan_formulas(model_dir)
    lines = ["fact_id\tbook\thits\tborrow\texample"]
    for fid in sorted(stats):
        s = stats[fid]
        lines.append(f"{fid}\t{s['book']}\t{s['hits']}\t{s['borrow']}\t{s['example']}")
    return "\n".join(lines) + "\n"


def candidates_freshness_problems(path: Path, model_dir: Path = MODEL_DIR,
                                  stats: dict[str, dict] | None = None) -> list[str]:
    want = render_candidates(model_dir, stats=stats)
    try:
        have = path.read_text(encoding="utf-8")
    except OSError as e:
        return [f"候选面读不了：{e}"]
    if have != want:
        return ["候选面被手改（生成物手改即红）：重跑 python3 py/enforcement_registry.py scan 重渲"]
    return []


def seed_recall_report(model_dir: Path = MODEL_DIR,
                       seeds: tuple[str, ...] = SEED_FACTS,
                       stats: dict[str, dict] | None = None) -> dict:
    """召回自证＝观察项（R2-3）：漏任一种子记报告不红（覆盖不变量已由逐条登记兜底）。"""
    if stats is None:
        _, stats = scan_formulas(model_dir)
    misses = [{"fact_id": fid, "hits": stats.get(fid, {}).get("hits", -1)}
              for fid in seeds if stats.get(fid, {}).get("hits", 0) <= 0]
    return {"seeds": list(seeds), "misses": misses, "red": False}


# ==========================================================================
# 五、双面校验：pre-commit 快面（staged schema）＋HEAD 面（改登记必挂已签裁定）
# ==========================================================================
def staged_check(staged_paths: str, registry_bytes: bytes) -> tuple[bool, str]:
    """暂存面只判 schema（R2-11：快面管形状；authority 归 HEAD 面）。坏即拒＋单行 revert 指引。"""
    if "core/law/enforcement-registry.toml" not in staged_paths:
        return True, ""
    try:
        doc = tomllib.loads(registry_bytes.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        return False, f"[执法登记拦] 登记册 schema 坏（{e}）——git restore --staged --worktree core/law/enforcement-registry.toml 后照 [schema] 闭集修册"
    problems = schema_problems(doc)
    if problems:
        head = problems[0].replace("\n", " ")
        return False, f"[执法登记拦] 登记册 schema 坏：{head}——git restore --staged --worktree core/law/enforcement-registry.toml 后修册重 add"
    return True, ""


def authority_problems(old_doc: dict | None, new_doc: dict,
                       signed_rulings: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """HEAD 面（R2-11）：status/enforcers/tests 相对上一签核快照变更的 entry 必挂已签裁定。
    出生批（快照不存在）豁免——全部条目是新户，挂 [registry].ruling。"""
    if old_doc is None:
        return []
    problems: list[str] = []
    old_by_id = {r.get("fact_id"): r for r in (old_doc.get("entry") or [])
                 if isinstance(r, dict)}
    for row in (new_doc.get("entry") or []):
        if not isinstance(row, dict):
            continue
        fid = row.get("fact_id")
        prev = old_by_id.get(fid)
        if prev is None:
            continue  # 新户＝出生批面，不追裁
        keys = ("status", "enforcers", "tests")
        if any(prev.get(k) != row.get(k) for k in keys):
            ruling = row.get("ruling")
            if not (isinstance(ruling, str) and ruling.strip()):
                problems.append(f"{fid} 改登记（status/enforcers/tests）未挂 ruling"
                                f"——改登记必挂裁定（platec 改牌同款）")
            elif ruling not in signed_rulings:
                problems.append(f"{fid} 所挂 ruling {ruling!r} 未签发（待签不算已签）")
    return problems


# ==========================================================================
# 六、台账写手（gates.py 每跑落一行；只追加）
# ==========================================================================
def gates_sha() -> str:
    import gates as gates_mod  # noqa: PLC0415  py 家族同包 import（照 cli_registry 先例）
    canon = json.dumps([[n, c, a] for n, c, a in gates_mod.GATES],
                       ensure_ascii=False, sort_keys=True)
    return sha16(canon)


def git_head(root: Path = ROOT) -> str:
    proc = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                          capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def git_dirty(root: Path = ROOT) -> bool:
    """dirty 只看已跟踪件（--untracked-files=no）：worktree 未跟踪在制件不入判读。

    台账本件（core/law/gate-ledger.ndjson）自 S2 起只读史（跑门落行进 SQLite 流 gate），
    但仍保留排除：谁再动它（含历史重渲）都不该把「跑门即脏」的自锁引进判读面。"""
    proc = subprocess.run(["git", "-C", str(root), "status", "--porcelain",
                           "--untracked-files=no"], capture_output=True, text=True)
    for line in proc.stdout.splitlines():
        if line.strip() and not line.endswith("core/law/gate-ledger.ndjson"):
            return True
    return False


def append_ledger_row(results: dict[str, str], ledger_path: Path | None = None,
                      root: Path = ROOT) -> dict:
    """跑门落一行（append-only）：{ts, commit, dirty, gates, gates_sha}。

    默认门禁账形态（S2）＝写 SQLite 流 gate（origin=live，同 commit 可多行），旧文件
    不再增长（只读史）；显式路径形态（测试用）仍旧文件追加。写不进＝抛错，不冒充落行。

    ledger_path 缺省在调用时现取模块级 LEDGER（不在定义时绑定）——默认门禁账的判定
    与政策件声明同源，改判据走数据件不走改码。

    活页账页写（F，spec-page-ledger-v1 §11；R98.5 三态）：write_mode＝dual_write 时
    DB 落行后再 emit 一张 gate_run 页；＝page_ledger_only 时**只发页、不开旧库**
    （行是页草稿的原料，不落库）；＝legacy_only 时旧行为一字不变。页发射失败即抛
    （不静默吞）——双写形态下 DB 行已落，属于双写的 fail-closed 语义（宁可调用方
    看到红，也不许账面两本悄悄分叉）。

    配对护栏（2c）：页写开且页根已设时，先核「库↔页根同属一对」，错配在任何行写入
    之前就拒（2026-12-07T10:22Z 的根因；判据住政策件 [page.production]）。
    """
    from datetime import datetime, timezone  # noqa: PLC0415
    from page_ledger import pairing  # noqa: PLC0415 晚加载：包装 off 时零导入成本
    row = {"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "commit": git_head(root), "dirty": git_dirty(root),
           "gates": dict(results), "gates_sha": gates_sha()}
    path = Path(ledger_path) if ledger_path is not None else Path(LEDGER)
    if _is_default_ledger(path):
        from page_ledger import writer as _writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
        # 写页前置校验（R97.5①）：**在动库之前**核页根在位可写——页根缺/不可写此刻红停，
        # 不许留下「库已多一行、页没有」的半截写。页写没开 ⇒ 走旧路，行为一字不变。
        _writer.precheck_page_write()
        pairing.guard_ledger_write()
        if _writer.page_only_write_enabled():
            # 只写页账（R98.5）：门禁行不发旧库——页是唯一账面；
            # 行号/批号只由行内容派生（batch_key_gate 取 ts＋gates_sha＋行指纹），不读旧库。
            _page_ledger_emit_gate(row)
            return row
        conn = _gate_conn()
        try:
            ledgerdb.append_event(conn, GATE_STREAM, GATE_KIND, row["commit"], row,
                                  ts=row["ts"], origin="live")
        finally:
            conn.close()
        _page_ledger_emit_gate(row)
        return row
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


# ── 活页账双写（v2 A2 脱敏口径；spec-page-ledger-v2 §2／§4；缺省 off 零行为变化） ──
def _gate_row_digest(row: dict) -> str:
    """门禁行指纹首 8 位（批号唯一性键；F5 修 2026-12-07）。

    取整行（ts/commit/dirty/gates/gates_sha）的 canonical JSON 的 sha256 前 8 位：
    同一行重放＝同批（幂等），不同行（哪怕同秒同门表）＝不同批。
    """
    return sha16(ledgerdb.canonical_json(row))[:8]


def gate_batch_key(row: dict) -> str:
    """门禁行的页批键（**每行一批**；F5 修 2026-12-07）。

    公开面：测试与修复入口（page-ledger repair-batch）据此机械复算批号，
    不必抄批键拼法（拼法只有一个源＝writer.batch_key_gate）。
    """
    from page_ledger import writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
    return writer.batch_key_gate(str(row["ts"]), str(row["gates_sha"]),
                                 _gate_row_digest(row))


def _gate_page_draft(row: dict) -> dict:
    """门禁行 → gate_run 页草稿（emit 与 close_batch replay 共用；公开四键闭集）。

    batch＝单行批 batch:gate:<ts>-<gates_sha8>-<行指纹8>（writer.batch_key_gate）：
    每行一批，同秒并发多行互不撞批（F5 修；旧形无行指纹只剩 ts 秒级＋门表指纹，
    同秒多行并批 ⇒ 清单只盖先到几页，其余页判 grown 永不收口）。
    gate 无操作字段（work_key 是公开哈希、gates 是判定面——都不进本机工作台）。
    """
    from page_ledger import writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
    commit = str(row["commit"])
    gates_sha = str(row["gates_sha"])
    return {
        "kind": "gate_run",
        "entity_key": commit,
        "semantic_key": {"commit": commit, "gates_sha": gates_sha},
        "decision": {"dirty": row["dirty"], "gates": row["gates"]},
        "payload": {"commit": commit, "dirty": row["dirty"],
                    "gates": row["gates"], "gates_sha": gates_sha},
        "refs": [f"commit:{commit}", f"gates_sha:{gates_sha}"],
        "by": "gate",
        "via": "gates.py",
        "batch_id": writer.batch_key_gate(str(row["ts"]), gates_sha,
                                          _gate_row_digest(row)),
        "ts": str(row["ts"]),
    }


def _gate_batch_settlement(root, batch_id: str, policy: dict) -> str:
    """批结算态（与 lease/taskbook 同口径）：empty／open／settled／grown。"""
    from page_ledger.canon import tagged_hash  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    store = PageStore(root, policy=policy)
    manifest_kind = str((policy.get("page") or policy).get("manifest_kind", "batch_manifest"))
    pages = [p for p in store.iter_pages() if p.get("batch_id") == batch_id]
    if not pages:
        return "empty"
    ids = sorted(p["page_id"] for p in pages if p.get("kind") != manifest_kind)
    manifests = [p for p in pages if p.get("kind") == manifest_kind]
    if not manifests:
        return "open"
    roots = {p.get("public", {}).get("page_ids_root") for p in manifests}
    if len(manifests) == 1 and roots == {tagged_hash("pr", ids)}:
        return "settled"
    return "grown"


def _page_ledger_emit_gate(row: dict) -> None:
    """页写开着（双写或只写页，R98.5）才把本次门禁行写成 gate_run 页＋行后收口；失败即抛，不吞。

    页面投影（政策件 [page.kinds.gate_run]）：public＝{commit,dirty,gates,gates_sha}；
    v2 脱敏后敏感面恒空 ⇒ 无抽屉、无承诺、无本机 ops。by="gate"、via="gates.py"；
    refs＝commit:／gates_sha:；批＝单行批（batch_key_gate），行后 close_batch 落清单；
    批已收口未增长（同秒同 gates_sha 撞批重放）则跳过，收口后增长不二次收口
    （verify 点名——不造第二份清单）。缺 SIH_LEDGER_HOME（页根）即抛——fail-closed。
    """
    from page_ledger import writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
    if not writer.page_write_enabled():
        return
    policy = writer.load_policy()
    draft = _gate_page_draft(row)
    root = writer.shadow_root()
    writer.emit(root=root, policy=policy, **draft)
    # 行后收口（单行批）：清单盖住本批恰一页；重放同草稿 sid 在账即跳过（幂等）。
    if _gate_batch_settlement(root, draft["batch_id"], policy) == "open":
        writer.close_batch(root=root, batch_id=draft["batch_id"], replay=[draft],
                           by="gate", via="gates.py", policy=policy)


def read_pages_for_stream(stream: str) -> list[dict]:
    """只读投影：SIH_LEDGER_HOME 页集合里流 stream（gate）的行。

    默认读面不切换（读分流见 _load_rows_default）——本函数只供测试与一致对表用。
    """
    from page_ledger import writer  # noqa: PLC0415
    return writer.read_pages_for_stream(writer.shadow_root(), stream)


# ── 默认读面分流（v2 A2，spec-page-ledger-v2 §4；R102.1 起页账读面不碰旧库） ──
def _load_rows_default(path=None) -> list[dict]:
    """门禁账默认读法：read_mode=legacy（缺省）＝旧路一字不变。

    read_mode=page_ledger ⇒ 只读页账（档案面＋活动页），**一次都不打开旧库文件**
    ——「页账该流缺席 → 看退役标记 → 不在就回退读旧库」的影子回退分支已删
    （R102.1）：页账缺席＝明报「页账该流缺席」，不回退、不猜。只在档案里才有的
    行走页账自己的档案面（rows_if_available 有 cutover 即含档案行）。
    """
    target = Path(path) if path is not None else LEDGER
    if _is_default_ledger(target):
        from page_ledger import read as page_read  # noqa: PLC0415
        from page_ledger.errors import PageLedgerError  # noqa: PLC0415
        if page_read.read_enabled():
            try:
                root = page_read.page_root()
                rows = page_read.rows_if_available(root, "gate")
            except PageLedgerError as exc:
                raise ledgerdb.LedgerError(f"页账读源红（fail-closed）：{exc}") from exc
            if rows is not None:
                return rows
            raise ledgerdb.LedgerError(
                "页账该流缺席（gate）：页账读面不回退旧库（R102.1）——"
                "法源 read_mode=page_ledger 时只认页账；先切正（migrate/freeze）或改法源")
    return load_ledger(target)


def sum_events_like_gateway(events: list[dict], actor: str = "a") -> int:
    """py 侧口径镜（AGT-14）：账面实付逐条相加、无自报——与 runtime Gateway._spent_tokens
    同口径（实付制批 2026-11-15 升级：用户裁定「一本账（实付制，估算只预警不判死）」已裁
    同意，upgrade_when=ruling-issued 挂钟已兑）。只认 model.responded(tokens)／
    external.called(tokens) 两实付型；model.requested(input_tokens) 是估算，出判死面
    （只进网关预警面）；其余事件型（含 spend.total 自报面）一律不入账。"""
    spend = 0
    for ev in events:
        p = ev.get("payload") or {}
        if p.get("actor") != actor:
            continue
        t = ev.get("type")
        if t in ("model.responded", "external.called"):
            spend += int(p.get("tokens", 0))
    return spend


# ==========================================================================
# 七、CLI
# ==========================================================================
def cmd_verify_at(argv: list[str]) -> int:
    """读面：在**指定**仓根／账路／登记册／模型目录下做全判读（可传仓根与账路）。

    参数：`--registry <登记册> --model-dir <模型目录> --ledger <账路> --candidates <候选面>`。
    缺省＝本仓现值（与既有 `verify` 同口径）；给了即按给的判读（判据仍住同一批数据件）。
    """
    registry = _arg_value(argv, "--registry")
    model_dir = _arg_value(argv, "--model-dir")
    ledger = _arg_value(argv, "--ledger")
    candidates = _arg_value(argv, "--candidates")
    reg_path = Path(registry) if registry else REGISTRY
    mdir = Path(model_dir) if model_dir else MODEL_DIR
    led = Path(ledger) if ledger else LEDGER
    cand = Path(candidates) if candidates else CANDIDATES
    try:
        doc = load_registry(reg_path)
        _, stats = scan_formulas(mdir)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return emit("reject", {"problems": [f"判读面读不了（fail-closed，防 jam）：{exc}"]}, 1)
    borrow_ids = borrow_only_ids(stats)
    problems = verify_problems(reg_path, mdir, led, git_head(), borrow_ids=borrow_ids,
                               candidates_path=cand, stats=stats)
    rows = doc.get("entry") or []
    counts = {"enforced": 0, "pure_law": 0, "broken": 0}
    for r in rows:
        if isinstance(r, dict) and r.get("status") in counts:
            counts[r["status"]] += 1
    detail = {"registry": str(reg_path), "model_dir": str(mdir), "ledger": str(led),
              "problems": problems, "counts": counts}
    if problems:
        for p in problems:
            print(f"  [RED] {p}")
        return emit("reject", detail, 1)
    return emit("ok", detail, 0)


def cmd_ledger_read(argv: list[str]) -> int:
    """读面：装载**指定**账路的门禁台账（默认门禁账走 SQLite 流 gate；显式路径走文件读法）。"""
    ledger = _arg_value(argv, "--ledger")
    path = Path(ledger) if ledger else LEDGER
    try:
        rows = load_ledger(path)
    except OSError as exc:
        return emit("reject", {"reason": f"账路读不了（fail-closed）：{exc}"}, 1)
    return emit("ok", {"ledger": str(path), "rows": len(rows), "events": rows}, 0)


def cmd_ledger_append(argv: list[str]) -> int:
    """写面：追一行门禁台账（只追加；`--results <json>` 是各门结果映射）。"""
    ledger = _arg_value(argv, "--ledger")
    raw = _arg_value(argv, "--results")
    if not raw:
        return emit("usage", "用法：enforcement-registry ledger-append --results <json>", 2)
    try:
        results = json.loads(raw)
    except json.JSONDecodeError as exc:
        return emit("reject", {"reason": f"--results 不是合法 JSON：{exc}"}, 2)
    if not isinstance(results, dict):
        return emit("reject", {"reason": "--results 必须是 JSON 对象"}, 2)
    try:
        row = append_ledger_row({str(k): str(v) for k, v in results.items()},
                                 Path(ledger) if ledger else None)
    except (OSError, ValueError) as exc:
        return emit("reject", {"reason": f"台账行落不下去：{exc}"}, 1)
    return emit("ok", {"row": row}, 0)


def _arg_value(argv: list[str], name: str) -> str:
    """取一个具名参数的值（缺参数返回空串；给了值缺值即红）。"""
    key = name if name.startswith("-") else "--" + name
    if key not in argv:
        return ""
    i = argv.index(key)
    if i + 1 >= len(argv):
        raise ValueError(f"{key} 缺值")
    return argv[i + 1]


def cmd_scan() -> int:
    books, stats = scan_formulas()
    CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
    CANDIDATES.write_text(render_candidates(stats=stats), encoding="utf-8")
    report = seed_recall_report(stats=stats)
    borrow = sorted(borrow_only_ids(stats))
    hit = sum(1 for s in stats.values() if s["hits"] > 0)
    print(f"  候选面已渲 {CANDIDATES}：公式 {len(stats)}｜有命中 {hit}｜"
          f"借用甄别集 {len(borrow)}{'（' + '、'.join(borrow[:6]) + '…）' if len(borrow) > 6 else ''}")
    if report["misses"]:
        print(f"  [观察项] 种子召回漏 {len(report['misses'])}："
              + "、".join(m['fact_id'] for m in report['misses'])
              + "（R2-3：漏一记报告不红——覆盖由逐条登记兜底）")
    # 红清单差集（法→码完备性升格）：声明面 − enforced 面 ＝ 红清单＋三态归因。
    doc = load_registry()
    diff = redlist_diff(doc, books, set(borrow))
    if diff.get("error"):
        print(f"  [RED] {diff['error']}")
    else:
        print(f"  红清单（声明面 − enforced 面）：{len(diff['red'])} 项"
              f"｜有效承载 {diff['counts']['explicit']}"
              f"｜隐式·升级队列 {diff['counts']['implicit']}（永不转绿）"
              f"｜断链·候办批 {diff['counts']['broken']}")
        borrow_imp = [r for r in diff["implicit"] if r["condition"] == "borrow-only"]
        if borrow_imp:
            print("  [升级队列·borrow-only] "
                  + "、".join(r["fact_id"] for r in borrow_imp)
                  + "（法 ID 只在错误路径借用＝引用非执法：永不转绿，只进升级队列）")
        by_batch: dict[str, list[str]] = {}
        for r in diff["broken"]:
            by_batch.setdefault(str(r["trigger"]), []).append(str(r["fact_id"]))
        for batch, ids in sorted(by_batch.items()):
            print(f"  [候办批·{batch}] {len(ids)} 项："
                  + "、".join(ids[:8]) + ("…" if len(ids) > 8 else ""))
    broken_rows = diff.get("broken") or []
    broken_batches = sorted({str(r.get("trigger")) for r in broken_rows})
    print(json.dumps({"tool": "enforcement-registry", "status": "ok",
                      "detail": {"formulas": len(stats), "hit": hit,
                                 "borrow_only": borrow,
                                 "redlist": {"red": len(diff.get("red") or []),
                                             "counts": diff.get("counts") or {},
                                             "implicit_ids": [r["fact_id"]
                                                              for r in (diff.get("implicit") or [])],
                                             "broken_by_batch": {
                                                 b: [r["fact_id"] for r in broken_rows
                                                     if str(r.get("trigger")) == b]
                                                 for b in broken_batches}},
                                 "seed_misses": [m["fact_id"] for m in report["misses"]]},
                      "forms_pending": []}, ensure_ascii=False))
    return 0


def cmd_stats() -> int:
    doc = load_registry()
    rows = doc.get("entry") or []
    counts = {"enforced": 0, "pure_law": 0, "broken": 0}
    for r in rows:
        if isinstance(r, dict) and r.get("status") in counts:
            counts[r["status"]] += 1
    total = sum(counts.values())
    share = (counts["pure_law"] / total * 100) if total else 0.0
    print(f"  登记行 {total}｜enforced {counts['enforced']}｜pure_law {counts['pure_law']}"
          f"（{share:.1f}%）｜broken {counts['broken']}")
    print(json.dumps({"tool": "enforcement-registry", "status": "ok",
                      "detail": {"total": total, **counts,
                                 "pure_law_share": round(share, 1)},
                      "forms_pending": []}, ensure_ascii=False))
    return 0


def cmd_verify() -> int:
    doc = load_registry()
    _, stats = scan_formulas()
    problems = verify_problems(REGISTRY, MODEL_DIR, LEDGER, git_head(),
                               borrow_ids=borrow_only_ids(stats), candidates_path=CANDIDATES,
                               stats=stats)
    rows = doc.get("entry") or []
    counts = {"enforced": 0, "pure_law": 0, "broken": 0}
    for r in rows:
        if isinstance(r, dict) and r.get("status") in counts:
            counts[r["status"]] += 1
    for p in problems:
        print(f"  [RED] {p}")
    mark = "绿" if not problems else f"红 {len(problems)} 处"
    print(f"  第 24 道门·执法登记：登记行 {len(rows)}（enforced {counts['enforced']}"
          f"／pure_law {counts['pure_law']}／broken {counts['broken']}）——{mark}")
    print(json.dumps({"tool": "enforcement-registry", "status": "ok" if not problems else "reject",
                      "detail": {"problems": problems, "counts": counts},
                      "forms_pending": []}, ensure_ascii=False))
    return 0 if not problems else 1


def cmd_staged() -> int:
    proc = subprocess.run(["git", "diff", "--cached", "--name-only"],
                          capture_output=True, text=True, cwd=str(ROOT))
    if proc.returncode != 0:
        return emit("reject", f"git diff 失败：{proc.stderr[:120]}", 1)
    if "core/law/enforcement-registry.toml" not in proc.stdout.splitlines():
        return emit("ok", {"staged_registry": False}, 0)
    show = subprocess.run(["git", "show", ":core/law/enforcement-registry.toml"],
                          capture_output=True, cwd=str(ROOT))
    ok, message = staged_check(proc.stdout, show.stdout)
    if not ok:
        print(message)
        return emit("reject", message, 1)
    return emit("ok", {"staged_registry": True}, 0)


def main(argv: list[str]) -> int:
    if argv == ["scan"]:
        return cmd_scan()
    if argv == ["stats"]:
        return cmd_stats()
    if argv == ["verify"]:
        return cmd_verify()
    if argv == ["--staged"]:
        return cmd_staged()
    if argv and argv[0] == "verify-at":
        return cmd_verify_at(argv[1:])
    if argv and argv[0] == "ledger-read":
        return cmd_ledger_read(argv[1:])
    if argv and argv[0] == "ledger-append":
        return cmd_ledger_append(argv[1:])
    return emit("usage", "enforcement_registry.py scan｜stats｜verify｜verify-at｜"
                         "ledger-read｜ledger-append｜--staged", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
