#!/usr/bin/env python3
"""资料切换操作单（ledger-cutover）——把「旧账退役、活页账接管」的七步写成可打印的计划与可执行脚本。

用法：
    python3 tools/ledger_cutover.py --plan
        # 只打印计划：每步前置断言／命令原文／读数断言／回滚动作——不执行任何东西，退出码 2。
    python3 tools/ledger_cutover.py --production-plan
        # 只打印**生产计划** P0–P6（同样四件／每步），零执行、退 2；打印面不含任何合成行。
    SIH_CUTOVER_EXECUTE=1 \
    SIH_LEDGER_HOME=<活页根> SIH_LEDGER_DB=<旧库> \
    SIH_LEDGER_CUTOVER_AUTHORIZED=1 \
    python3 tools/ledger_cutover.py [--by <人名>] [--via <工具名>]
        # 逐步执行；任一步红即停（fail-closed），打印该步回滚动作，退出码 1。
        # 带 SIH_CUTOVER_PRODUCTION=1 时，第 2 步（写测试行）拒执行并退 1——
        # 生产上不许出现合成行；生产请走 --production-plan 的 P4 用户第一条真实写入。

七步（顺序固定，对表 spec 的「开双写→测试行→页生成→对账→退役→读投影对数→关旗」）：

    1 开旗      SIH_PAGE_LEDGER=1＋SIH_LEDGER_HOME 落进子进程 env；核旗真生效
    2 测试行    经 py/enforcement_registry.py 的 append_ledger_row 写一条门禁测试行（DB 落行）
    3 页生成    page_ledger verify-pages：页数 = 原页数 + 1、problems=[]
    4 对账      page_ledger reconcile --db <旧库>：status=ok、三流 post_freeze.missing_entities=0
    5 退役      page_ledger retire-old（须 SIH_LEDGER_CUTOVER_AUTHORIZED=1）：retired=true
    6 读投影    三流合并读投影行数 == 旧库行数（gate 含测试行增量，逐流比）
    7 关旗      读回旧路：SIH_PAGE_LEDGER_READ 关、_load_rows_default 行数 == 旧库行数

退出码：0＝七步全绿；1＝有红（停在红步）；2＝用法错／缺 env／计划模式。
stdout 末行单行 JSON（tool/status/detail），status ∈ ok|plan|usage|red。

判不出红绿＝判红（fail-closed）：任何一步的读数断言解析不出、exit 非 0、JSON 末行缺失，
一律按红处理，绝不「大概对」放行。

边界：本件只按传入的环境做计划与执行，不自行猜路径、不碰 ~/.sih；计划模式零执行、
零开库、零写盘。所有子进程都带 PYTHONPATH=<仓根>/py、PYTHONDONTWRITEBYTECODE=1。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
PY_DIR = ROOT / "py"

TOOL = "ledger-cutover"
EXECUTE_ENV = "SIH_CUTOVER_EXECUTE"
FLAG_ENV = "SIH_PAGE_LEDGER"
ROOT_ENV = "SIH_LEDGER_HOME"
DB_ENV = "SIH_LEDGER_DB"
AUTH_ENV = "SIH_LEDGER_CUTOVER_AUTHORIZED"
READ_ENV = "SIH_PAGE_LEDGER_READ"
STREAMS = ("gate", "lease", "taskbook-runs")

# 生产模式（2a 追加项）：七步里第 2 步「写测试行」在生产上＝往生产库写合成行，
# 直接违反 ZCode 裁定「切换组不向生产库写任何一行——合成行不许进生产」。
# 两个机关：① `--production-plan` 打印不含合成行的 P0–P6；② `SIH_CUTOVER_PRODUCTION=1`
# 时七步的第 2 步拒执行（红单退 1），即便有人误用七步也不至于落到生产。
PRODUCTION_ENV = "SIH_CUTOVER_PRODUCTION"
PRODUCTION_BRANCH = "law/main-aligned-20261207"
PRODUCTION_BASE_BRANCH = "master"
PRODUCTION_ROLLBACK_BRANCH = "fix/best-snapshot-smoke15"
WRITER_WRAPPER = "tools/ledger_writer.sh"
PREFLIGHT_TOOL = "tools/ledger_production_preflight.py"
WRITE_AUTH_ENV = "SIH_LEDGER_WRITE_AUTHORIZED"
SIGNOFF_READ_ENV = "SIH_SIGNOFF_PAGE_READ"


class CutoverError(Exception):
    """计划或执行形状不合（缺 env／解析不出末行 JSON）——按用法错或红处理。"""


# ── 子进程读数 ────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class StepResult:
    exit_code: int
    payload: dict[str, Any] | None
    last_line: str
    stderr: str = ""


def _last_json(stdout: str) -> dict[str, Any] | None:
    """取 stdout 末行 JSON（空输出／解析失败＝None，上层按红判）。"""
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            return None
        return value if isinstance(value, dict) else None
    return None


def subprocess_runner(argv: Sequence[str], environ: Mapping[str, str]) -> StepResult:
    """默认执行器：真跑子进程，回末行 JSON。"""
    proc = subprocess.run(list(argv), capture_output=True, text=True,
                          env=dict(environ), cwd=str(ROOT))
    return StepResult(proc.returncode, _last_json(proc.stdout),
                      proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "",
                      proc.stderr)


Runner = Callable[[Sequence[str], Mapping[str, str]], StepResult]


# ── 每步四件：前置断言／命令／读数断言／回滚 ──────────────────────────────
@dataclass(frozen=True)
class Step:
    step_id: str
    title: str
    precondition_text: str
    command_text: str
    assertion_text: str
    rollback: str
    argv: tuple[str, ...]
    env_overrides: Mapping[str, str]
    check_precondition: Callable[["Context"], list[str]]
    check_readings: Callable[[StepResult, "Context"], list[str]]


@dataclass
class Context:
    root: Path
    db: Path
    by: str
    via: str
    environ: Mapping[str, str] = field(default_factory=dict)
    pages_before: int | None = None
    observations: dict[str, Any] = field(default_factory=dict)


def _count_pages(root: Path) -> int:
    pages_dir = root / "pages"
    if not pages_dir.is_dir():
        return 0
    return sum(1 for entry in pages_dir.iterdir()
               if entry.is_file() and entry.name.endswith(".json"))


def _base_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PY_DIR)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


# 第 1、6、7 步用的小探针（零写、只读；打印单行 JSON）。
_FLAGS_PROBE = (
    "import json,os\n"
    "from page_ledger import writer, read\n"
    "print(json.dumps({'tool':'cutover-flags','status':'ok','detail':"
    "{'write_enabled':writer.page_ledger_enabled(),'read_enabled':read.read_enabled(),"
    "'root':str(writer.shadow_root())}},ensure_ascii=False))"
)
_TEST_ROW = (
    "import json\n"
    "import enforcement_registry as er\n"
    "row=er.append_ledger_row({'迁移测试行':'ok'})\n"
    "print(json.dumps({'tool':'cutover-test-row','status':'ok',"
    "'detail':{'row':row}},ensure_ascii=False,sort_keys=True))"
)
_PROJECTION = (
    "import json,os,sqlite3\n"
    "from pathlib import Path\n"
    "from page_ledger import read as page_read\n"
    "root=Path(os.environ['SIH_LEDGER_HOME'])\n"
    "db=Path(os.environ['SIH_LEDGER_DB'])\n"
    "conn=sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)\n"
    "try:\n"
    "  db_counts=dict(conn.execute('select stream,count(*) from events group by stream').fetchall())\n"
    "finally:\n"
    "  conn.close()\n"
    "streams={}\n"
    "for s in ('gate','lease','taskbook-runs'):\n"
    "  rows=page_read.rows_if_available(root,s)\n"
    "  streams[s]={'projection':0 if rows is None else len(rows),'db':int(db_counts.get(s,0))}\n"
    "ok=all(v['projection']==v['db'] for v in streams.values())\n"
    "print(json.dumps({'tool':'cutover-projection','status':'ok' if ok else 'red',"
    "'detail':{'streams':streams,'all_equal':ok}},ensure_ascii=False,sort_keys=True))"
)
_FLAGS_OFF = (
    "import json,os,sqlite3\n"
    "from pathlib import Path\n"
    "import enforcement_registry as er\n"
    "from page_ledger import read as page_read\n"
    "db=Path(os.environ['SIH_LEDGER_DB'])\n"
    "conn=sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)\n"
    "try:\n"
    "  gate_db=sum(1 for r in conn.execute('select stream from events')"
    " if r[0]=='gate')\n"
    "  db_total=int(conn.execute('select count(*) from events').fetchone()[0])\n"
    "finally:\n"
    "  conn.close()\n"
    "rows=er._load_rows_default()\n"
    "read_off=not page_read.read_enabled()\n"
    # 关旗口径：读旗确实关、门禁读面（gate）回旧路且行数与旧库 gate 流一致。
    # 不比「全部三流总行数」——默认读面只管 gate 一流，拿它比总行数必假红。
    "ok=read_off and len(rows)==gate_db\n"
    "print(json.dumps({'tool':'cutover-flags-off','status':'ok' if ok else 'red',"
    "'detail':{'read_enabled':not read_off,'rows':len(rows),'db_rows':gate_db,"
    "'db_total':db_total}},ensure_ascii=False,sort_keys=True))"
)


def _ok_status(result: StepResult) -> list[str]:
    if result.payload is None:
        return [f"末行不是 JSON（exit={result.exit_code}）：{result.last_line[:200]!r}"]
    if result.exit_code != 0:
        detail = result.payload.get("detail")
        return [f"exit={result.exit_code} status={result.payload.get('status')!r}：{detail}"]
    if result.payload.get("status") != "ok":
        return [f"status 不是 ok：{result.payload.get('status')!r}"]
    return []


def _check_flags(result: StepResult, ctx: Context) -> list[str]:
    problems = _ok_status(result)
    if problems:
        return problems
    detail = result.payload.get("detail") or {}
    if detail.get("write_enabled") is not True:
        problems.append("双写旗没有生效（write_enabled != true）")
    if str(detail.get("root") or "") != str(ctx.root):
        problems.append(f"页根不符：{detail.get('root')!r} != {str(ctx.root)!r}")
    return problems


def _check_test_row(result: StepResult, ctx: Context) -> list[str]:
    problems = _ok_status(result)
    if problems:
        return problems
    row = (result.payload.get("detail") or {}).get("row")
    if not isinstance(row, dict) or not row.get("ts"):
        problems.append(f"测试行读数不合：{row!r}")
    else:
        ctx.observations["test_row"] = row
    return problems


def _check_pages(result: StepResult, ctx: Context) -> list[str]:
    problems = _ok_status(result)
    if problems:
        return problems
    detail = result.payload.get("detail") or {}
    # 页只增不删：一行门禁行的双写会落 gate_run 页，并可能同笔落批清单页、触发周期
    # 检查点页（政策件 [page].checkpoint_every_batches）——故「原 + 1」不是真契约；
    # 真契约是「页数严格增加」＋「problems=[]」。增量如实记进 detail。
    pages = detail.get("pages")
    if not isinstance(pages, int):
        problems.append(f"pages 读数缺失：{pages!r}")
    else:
        if ctx.pages_before is not None and pages <= ctx.pages_before:
            problems.append(
                f"页数未增加：原 {ctx.pages_before}，现 {pages}（测试行未双写成页）")
        ctx.observations["pages_delta"] = (None if ctx.pages_before is None
                                          else pages - ctx.pages_before)
        ctx.observations["pages_after"] = pages
    if detail.get("problems"):
        problems.append(f"verify-pages 报告问题：{detail.get('problems')}")
    return problems


def _check_reconcile(result: StepResult, ctx: Context) -> list[str]:
    problems = _ok_status(result)
    if problems:
        return problems
    detail = result.payload.get("detail") or {}
    if detail.get("problems"):
        problems.append(f"reconcile 报告问题：{detail.get('problems')}")
    streams = detail.get("streams")
    if not isinstance(streams, dict):
        problems.append(f"reconcile 缺三流读数：{streams!r}")
        return problems
    for stream in STREAMS:
        face = streams.get(stream)
        if not isinstance(face, dict):
            problems.append(f"{stream}：reconcile 缺该流读数")
            continue
        if face.get("problems"):
            problems.append(f"{stream}：{face.get('problems')}")
        post = face.get("post_freeze")
        if not isinstance(post, dict):
            problems.append(f"{stream}：缺 post_freeze 读数")
            continue
        missing = post.get("missing_entities")
        if missing != 0:
            problems.append(f"{stream}：post_freeze.missing_entities={missing!r}（须为 0）")
    return problems


def _check_retire(result: StepResult, ctx: Context) -> list[str]:
    """退役读数：CLI 首次退役报 `already_retired=false`、重放报 `true`（两者都绿）。

    真在盘证据是 <db>.retired 里的 `"retired": true`——比 payload 字段更能证「已退役」，
    故以标记内容为准，payload 只核 status=ok 且 `already_retired` 是布尔。
    """
    problems = _ok_status(result)
    if problems:
        return problems
    detail = result.payload.get("detail") or {}
    if detail.get("retired") is not True and not isinstance(
            detail.get("already_retired"), bool):
        problems.append(
            f"退役读数不合（retired 须为 true 或 already_retired 须为布尔）：{detail}")
    marker = Path(str(ctx.db) + ".retired")
    if not marker.is_file():
        problems.append(f"退役标记不在盘：{marker}")
        return problems
    try:
        body = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"退役标记不可解析：{marker}（{exc}）")
        return problems
    if not isinstance(body, dict) or body.get("retired") is not True:
        problems.append(f"退役标记内容不合（retired 须为 true）：{body!r}")
        return problems
    ctx.observations["retired_by"] = body.get("by")
    ctx.observations["already_retired"] = detail.get("already_retired")
    return problems


def _check_projection(result: StepResult, ctx: Context) -> list[str]:
    problems = _ok_status(result)
    if problems:
        return problems
    detail = result.payload.get("detail") or {}
    if detail.get("all_equal") is not True:
        problems.append(f"读投影行数与旧库不等：{detail.get('streams')}")
    return problems


def _check_flags_off(result: StepResult, ctx: Context) -> list[str]:
    problems = _ok_status(result)
    if problems:
        return problems
    detail = result.payload.get("detail") or {}
    if detail.get("read_enabled") is not False:
        problems.append(f"读旗未复原：read_enabled={detail.get('read_enabled')!r}")
    # 默认读面只承 gate 一流：比「门禁读面行数 vs 旧库 gate 流行数」，不比三流总数。
    if detail.get("rows") != detail.get("db_rows"):
        problems.append(
            f"关旗后门禁读面行数不符：{detail.get('rows')!r} != {detail.get('db_rows')!r}")
    return problems


def _archive_candidates(root: Path, db: Path) -> list[str]:
    """reconcile 的档案候选：<页根>/archive/*.ndjson ＋ <旧库目录>/archive/*.ndjson。

    2c 批 F3／B-02 之后 CLI 自己的候选面（``py/page_ledger/cli._archive_candidates``）
    已含「页根自己的 archive/」——即 ``archive_read._candidate_directories`` 那三处同口径。
    本工具这里**照旧显式传**（`--archive` 是显式面、优先级最高），作双保险＋让切换日志里
    看见到底读了哪几份档案；不再是「补 CLI 的缺口」。
    只列目录（零写、零开库）；目录不在＝跳过。
    """
    out: list[str] = []
    for directory in (root / "archive", db.parent / "archive"):
        try:
            if not directory.is_dir():
                continue
            for entry in sorted(directory.iterdir(), key=lambda item: item.name):
                if entry.is_file() and entry.suffix == ".ndjson":
                    text = str(entry)
                    if text not in out:
                        out.append(text)
        except OSError:
            continue
    return out


def _archive_flag(ctx: Context) -> list[str]:
    """把档案候选展开成 CLI 的 `--archive <path>` 参数组。"""
    args: list[str] = []
    for path in _archive_candidates(ctx.root, ctx.db):
        args.extend(["--archive", path])
    return args


def _cutover_anchor(root: Path) -> str | None:
    """页根里最近一张 cutover 页的 archive_root（无 cutover＝None，影子期）。"""
    pages_dir = root / "pages"
    if not pages_dir.is_dir():
        return None
    newest: tuple[str, str] | None = None
    chosen: dict[str, Any] | None = None
    for entry in pages_dir.iterdir():
        if not (entry.is_file() and entry.name.endswith(".json")):
            continue
        try:
            page = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(page, dict) or page.get("kind") != "cutover":
            continue
        key = (str(page.get("ts") or ""), str(page.get("page_id") or ""))
        if newest is None or key > newest:
            newest = key
            chosen = page
    if chosen is None:
        return None
    public = chosen.get("public")
    if not isinstance(public, dict):
        return None
    anchor = public.get("archive_root")
    return anchor if isinstance(anchor, str) else None


def _sha256_of(path: Path) -> str | None:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _read_archive_candidate_dirs(ctx: Context) -> list[Path]:
    """第 6 步前置与读投影**共用同一份**候选目录规则（唯一出处）。

    候选顺序＝旧库同目录 ``archive/`` → 页根自己的 ``archive/`` → 页根上一级 ``archive/``
    （字符串去重、先到先得），直接复用 ``page_ledger.archive_read._candidate_directories``。
    从前本件自写「只扫前两处」——读投影补了「页根自己的 archive/」以后，这里就成了
    第二份规则，生产摆法（旧档案在库位、现行档案在页根里）下第 6 步必假红。
    """
    sys.path.insert(0, str(PY_DIR))
    try:
        from page_ledger.archive_read import _candidate_directories  # noqa: PLC0415
    finally:
        sys.path.pop(0)
    return list(_candidate_directories(ctx.root, ctx.db))


def _check_read_archive_available(ctx: Context) -> list[str]:
    """第 6 步前置：按读投影的同一份候选面找 cutover 锚定的档案。

    档案是内容寻址的（页上只写 sha 锚、不写路径），故按锚算 sha 找件；候选面全找不到
    即报红并给出可操作的安置办法——不静默、不猜、不「大概对」。
    """
    anchor = _cutover_anchor(ctx.root)
    if anchor is None:
        return []  # 影子期：无 cutover 页，读投影不需要档案
    if not anchor.startswith("ar:"):
        return [f"cutover 页的 archive_root 形不合（须为 ar:<sha256>）：{anchor!r}"]
    want = anchor[3:]
    directories = _read_archive_candidate_dirs(ctx)
    for directory in directories:
        if not directory.is_dir():
            continue
        for entry in sorted(directory.iterdir(), key=lambda item: item.name):
            if not (entry.is_file() and entry.suffix == ".ndjson"):
                continue
            if _sha256_of(entry) == want:
                ctx.observations["read_archive"] = str(entry)
                return []
    searched = [str(d) for d in directories]
    page_archive = ctx.root / "archive"
    return [
        f"读投影找不到 cutover 锚定的档案 {anchor}（候选面共 {len(searched)} 处：{searched}）"
        f"——把该档案按字节放到页根自己的 archive 目录 {page_archive} 下再跑"
        "（读投影与本前置共用同一候选规则，无 --archive 入口）"
    ]


def _no_precondition(_ctx: Context) -> list[str]:
    return []


def build_steps(ctx: Context) -> list[Step]:
    """七步固定表（命令原文与断言都是数据，执行时才真跑）。"""
    root = str(ctx.root)
    db = str(ctx.db)
    write_env = {FLAG_ENV: "1", ROOT_ENV: root, DB_ENV: db}
    read_env = {READ_ENV: "1", ROOT_ENV: root, DB_ENV: db}
    py = sys.executable
    return [
        Step(
            "1-flags-on", "开双写旗",
            f"前置：页根在盘且是目录（{root}）；旧库在盘（{db}）。",
            f"{FLAG_ENV}=1 {ROOT_ENV}={root} {py} -c '<核实旗生效>'",
            "读数：末行 JSON status=ok、write_enabled=true、root 与传入页根逐字相符。",
            "回滚：本步只在本进程 env 内翻旗，未落任何持久状态——复原＝不把旗传给后续步骤（关旗即复原）。",
            (py, "-c", _FLAGS_PROBE), write_env, _no_precondition, _check_flags,
        ),
        Step(
            "2-test-row", "写一条测试门禁行",
            f"前置：第 1 步绿；SIH_LEDGER_DB 指向旧库（{db}），双写旗开着。",
            f"{FLAG_ENV}=1 {ROOT_ENV}={root} {DB_ENV}={db} {py} -c '<append_ledger_row 写测试行>'",
            "读数：末行 JSON status=ok、detail.row 带 ts（DB 已落行，页随后双写）。",
            "回滚：只追加账本不可删行——该测试行永久留账（授权单须记明）；复原＝关旗并回退读源（第 7 步）。",
            (py, "-c", _TEST_ROW), {**write_env}, _no_precondition, _check_test_row,
        ),
        Step(
            "3-page-gen", "页生成（测试行双写成页）",
            "前置：第 2 步绿（测试行已落）；页根页数记下原值。",
            f"{py} -m page_ledger.cli verify-pages --root {root}",
            "读数：status=ok、pages 严格大于原页数（双写落 gate_run 页；同笔还可能落批清单页与检查点页）、problems=[]。",
            "回滚：页只追加不可删——新页作为双写证据保留；复原＝关旗并回退读源。",
            (py, "-m", "page_ledger.cli", "verify-pages", "--root", root),
            {}, _no_precondition, _check_pages,
        ),
        Step(
            "4-reconcile", "对账零差",
            "前置：第 3 步绿；旧库与页账同水位（cutover 页在盘）。",
            f"{py} -m page_ledger.cli reconcile --root {root} --db {db} --require-checkpoint",
            "读数：status=ok、problems=[]、三流 post_freeze.missing_entities=0。",
            "回滚：本步纯只读（含索引副本读取），无落盘改动——无需回滚。",
            (py, "-m", "page_ledger.cli", "reconcile", "--root", root,
             "--db", db, "--require-checkpoint", *_archive_flag(ctx)),
            {}, _no_precondition, _check_reconcile,
        ),
        Step(
            "5-retire", "旧库退役（写 <db>.retired 旁挂标记）",
            f"前置：第 4 步零差；{AUTH_ENV}=1（本工具已在执行前核）。",
            f"{AUTH_ENV}=1 {py} -m page_ledger.cli retire-old --root {root} --db {db} "
            f"--by {ctx.by} --via {ctx.via}",
            "读数：status=ok、retired=true（或 already_retired=true）、<db>.retired 在盘。",
            f"回滚：删除旁挂标记 {db}.retired（旧库本体一字未改）即恢复「未退役」读法。",
            (py, "-m", "page_ledger.cli", "retire-old", "--root", root, "--db", db,
             "--by", ctx.by, "--via", ctx.via),
            {AUTH_ENV: "1"}, _no_precondition, _check_retire,
        ),
        Step(
            "6-read-projection", "读投影行数对表",
            "前置：第 5 步绿；旧库仍只读可开；cutover 锚定的档案在 <旧库目录>/archive "
            "或 <页根>.parent/archive 里（读面只扫这两处，无 --archive 入口）。",
            f"{READ_ENV}=1 {ROOT_ENV}={root} {DB_ENV}={db} {py} -c '<三流合并读投影 vs 旧库行数>'",
            "读数：status=ok、all_equal=true（gate 含测试行增量，逐流比）。",
            "回滚：本步纯只读，无落盘改动——无需回滚。",
            (py, "-c", _PROJECTION), {**read_env},
            _check_read_archive_available, _check_projection,
        ),
        Step(
            "7-flags-off", "关旗复原（读回旧路）",
            f"前置：第 6 步绿；读旗 {READ_ENV} 不传给本步。",
            f"{DB_ENV}={db} {py} -c '<核读旗关、_load_rows_default 行数==旧库>'",
            "读数：status=ok、read_enabled=false、门禁读面行数 == 旧库 gate 流行数（不比三流总行数）。",
            "回滚：本步即复原动作本身；若要重开双写/读，重新执行第 1 步即可。",
            (py, "-c", _FLAGS_OFF), {DB_ENV: db}, _no_precondition, _check_flags_off,
        ),
    ]


def _flags_env_off(base_env: Mapping[str, str]) -> dict[str, str]:
    """第 7 步的子进程 env：去读旗、去写旗，只留库路（核关旗后读面回旧路）。"""
    env = {k: v for k, v in base_env.items()
           if k not in (FLAG_ENV, ROOT_ENV, READ_ENV)}
    return env


# ── 生产计划（P0–P6，零执行）─────────────────────────────────────────────
@dataclass(frozen=True)
class ProductionStep:
    """生产步骤：同样四件（前置断言／命令原文／读数断言／回滚动作），但不可执行。

    生产面一律由人按步手跑、每步四件照抄；本工具只打印计划，绝不自己执行——
    生产动作（含不可逆的首次真实写入）由用户本人触发，代理不代跑。
    """
    step_id: str
    title: str
    precondition_text: str
    command_text: str
    assertion_text: str
    rollback: str


def build_production_steps(ctx: Context) -> list[ProductionStep]:
    """生产七步（P0–P6）：与副本七步并列，不是它的子集；零合成行、零测试行。"""
    root = str(ctx.root)
    return [
        ProductionStep(
            "P0-preflight", "只读预检五项（纯读）",
            "前置：停写窗口已开；四类写者命令（py/gates.py／py/taskbook.py／py/lease.py／"
            "py/signoff.py）在 ps 里为零。",
            f"{sys.executable} {PREFLIGHT_TOOL}",
            "读数：五项（哨兵 sha／写者锁／DB holder／页账／master 三档锚）逐项 ok，"
            "任一 fail 即不得开工；本步零写。",
            "回滚：本步纯读，无落盘改动——无需回滚；有 fail 即停在 P0。",
        ),
        ProductionStep(
            "P1-main-switch", "主检出切到新代码面",
            "前置：P0 五项全绿；主检出已跟踪 0 脏、未跟踪 312、与 master 跟踪树交集 0。",
            f"git switch -c {PRODUCTION_BRANCH} {PRODUCTION_BASE_BRANCH}",
            "读数：HEAD=48fecb8d、已跟踪 0 脏、未跟踪仍 312、ledger/ 四件 sha 不变、"
            "py/ledgerdb.py 里有 SIH_LEDGER_WRITE_AUTHORIZED 写闸。",
            f"回滚：git switch {PRODUCTION_ROLLBACK_BRANCH}（新建的分支留着不删，"
            "切换不动 master 引用、不改写历史）。",
        ),
        ProductionStep(
            "P2-writer-wrapper", "写者统一走包装脚本（只含模式旗）",
            "前置：P1 核对全过；包装脚本在盘且 grep 无任何 *_AUTHORIZED。",
            f"{WRITER_WRAPPER} {sys.executable} py/gates.py   # 其余三件同形："
            f"lease／taskbook／signoff",
            f"读数：子进程 env 有 {FLAG_ENV}=1 与 {ROOT_ENV}={root}，无任何 *_AUTHORIZED；"
            "授权旗由请求方逐条命令前缀，不进 shell profile。",
            "回滚：不用包装＝直接跑原命令即回旧行为（旧路一字不变）。",
        ),
        ProductionStep(
            "P3-optional-upgrade", "（可选，须 ZCode 明确点头）受控升级",
            "前置：P2 就位；已对旧库做字节备份并记下备份 sha；ZCode 在 2b 明确点头本步。",
            f"{WRITER_WRAPPER} {sys.executable} -c '<connect＋ensure_schema＋"
            "wal_checkpoint(TRUNCATE)>'",
            "读数：库 sha bea06cd3…fdafd、1650688 字节、events 12 列、"
            "ledger_state=[1,0,1442,2]；旧 1442 行零差。",
            "回滚：从字节备份恢复整个库（sha 回到 e157ccb4…948c9）；同一文件上不可就地降级。",
        ),
        ProductionStep(
            "P4-first-real-write", "用户第一条真实写入（不可逆那一步在这里触发）",
            "前置：P3 若做则其读数全对；若不做则直接接本步（首写自带同一升级）；"
            f"用户本人在场并给 {WRITE_AUTH_ENV}=1。",
            f"{WRITE_AUTH_ENV}=1 {WRITER_WRAPPER} {sys.executable} py/gates.py",
            "读数：exit 0、末行 JSON status=ok；库行数 1442→1443、"
            "ledger_state 高水位 1443；页账整批 3 页（gate_run＋清单＋检查点）。",
            "回滚：字节备份恢复整个库（含升级前的 11 列与 1442 行）；此后旧代码不得再写该库。",
        ),
        ProductionStep(
            "P5-post-write-check", "写后立刻核对（六项）",
            "前置：P4 exit 0；库与页账同水位。",
            f"{sys.executable} tools/ledger_baseline_snapshot.py   # ＋ "
            "page-ledger verify-pages／reconcile --db／ledgerdb.verify_chain",
            "读数：库 sha／字节／列数／ledger_state／integrity 五项与预期逐项相符；"
            "verify_chain 红单为空；verify-pages problems=[]；reconcile 三流零差。",
            "回滚：任一红即停在 P5、保现场；按 P4 回滚动作恢复字节备份。",
        ),
        ProductionStep(
            "P6-read-flag-deferred", "读旗留到第三批（本批不开）",
            f"前置：P5 全绿；本批不设 {READ_ENV}／{SIGNOFF_READ_ENV}。",
            f"（本批不执行任何命令：{READ_ENV}／{SIGNOFF_READ_ENV} 一律不设）",
            "读数：读面仍走旧路（read_enabled=false）；开读旗是第三批的事。",
            "回滚：本步即是「不做」，无状态可回。",
        ),
    ]


def _production_plan_text(ctx: Context, steps: Sequence[ProductionStep]) -> list[str]:
    lines: list[str] = []
    for step in steps:
        lines.append(f"=== {step.step_id}  {step.title}")
        lines.append(f"  前置断言：{step.precondition_text}")
        lines.append(f"  命令原文：{step.command_text}")
        lines.append(f"  读数断言：{step.assertion_text}")
        lines.append(f"  回滚动作：{step.rollback}")
    return lines


# ── 输出 ──────────────────────────────────────────────────────────────────
def _emit(status: str, detail: Any) -> None:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail},
                     ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _plan_text(ctx: Context, steps: Sequence[Step]) -> list[str]:
    lines: list[str] = []
    for step in steps:
        lines.append(f"=== {step.step_id}  {step.title}")
        lines.append(f"  前置断言：{step.precondition_text}")
        lines.append(f"  命令原文：{step.command_text}")
        lines.append(f"  读数断言：{step.assertion_text}")
        lines.append(f"  回滚动作：{step.rollback}")
        if step.env_overrides:
            env_text = " ".join(f"{k}={v}" for k, v in step.env_overrides.items())
            lines.append(f"  子进程 env：{env_text}")
    return lines


def _resolve_targets(env: Mapping[str, str]) -> tuple[Path, Path]:
    raw_root = env.get(ROOT_ENV, "").strip()
    raw_db = env.get(DB_ENV, "").strip()
    if not raw_root:
        raise CutoverError(f"缺 {ROOT_ENV}（活页账根）——不猜路径")
    if not raw_db:
        raise CutoverError(f"缺 {DB_ENV}（旧库路径）——不猜路径")
    root = Path(raw_root).expanduser()
    db = Path(raw_db).expanduser()
    if not root.is_dir():
        raise CutoverError(f"页根不是现存目录：{root}")
    if not db.is_file():
        raise CutoverError(f"旧库不是现存文件：{db}")
    return root.resolve(), db.resolve()


def _build_context(args, env: Mapping[str, str]) -> Context:
    root = Path(env.get(ROOT_ENV, "<SIH_LEDGER_HOME>")).expanduser()
    db = Path(env.get(DB_ENV, "<SIH_LEDGER_DB>")).expanduser()
    return Context(root=root, db=db, by=args.by, via=args.via, environ=env)


def main(argv: Sequence[str] | None = None, *,
         runner: Runner | None = None,
         environ: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="旧账退役／活页账接管七步操作单")
    parser.add_argument("--plan", action="store_true", help="只打印计划（不执行任何东西）")
    parser.add_argument("--production-plan", action="store_true",
                        help="只打印生产计划 P0–P6（七步含合成行，不用于生产；零执行）")
    parser.add_argument("--by", default="moc", help="退役落名（写进 .retired 标记）")
    parser.add_argument("--via", default="ledger_cutover.py", help="退役工具名")
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    env = dict(os.environ if environ is None else environ)

    execute_mode = env.get(EXECUTE_ENV) == "1"

    # 生产计划模式：零执行、零开库、零写盘，退出码 2；打印面不含任何合成行。
    if args.production_plan:
        ctx = _build_context(args, env)
        print(f"{TOOL}：生产计划模式——不执行任何东西；生产动作由人按步手跑，本工具绝不代跑")
        for line in _production_plan_text(ctx, build_production_steps(ctx)):
            print(line)
        _emit("production-plan", {"execute": False, "synthetic_rows": False,
                                  "steps": [s.step_id for s in build_production_steps(ctx)]})
        return 2

    # 计划模式：零执行、零开库、零写盘，退出码 2。
    if not execute_mode:
        ctx = _build_context(args, env)
        if ctx.root.is_dir():
            ctx.pages_before = _count_pages(ctx.root)
        print(f"{TOOL}：计划模式——不执行任何东西（设 {EXECUTE_ENV}=1 才真跑）")
        for line in _plan_text(ctx, build_steps(ctx)):
            print(line)
        _emit("plan", {"execute": False, "steps": [s.step_id for s in build_steps(ctx)]})
        return 2

    # 【模式旗已作废（R97.1／R97.2）】本单的七步口径建立在旧模式旗上（开旗／关旗两步）——
    # 模式现由法源政策件的 [page.mode] 段决定，会话级覆盖走总台正门
    # （sih ledger-launch --ledger-mode 键=值 --ticket <授权单号> -- …）。
    # 本批**未改口径**（改口径＝七步重写，另立一批），故**自检拒跑**：见旧旗即报人话，
    # 不许带着作废的旗跑（否则是「以为旗还能用」的半成品）。
    old_flags = [name for name in (FLAG_ENV, READ_ENV, SIGNOFF_READ_ENV)
                 if str(env.get(name, "") or "").strip()]
    if old_flags:
        print(f"{TOOL}：模式旗已作废，待改口径——本单执行路径依赖旧模式旗"
              f"（{', '.join(old_flags)} 在环境里）。"
              "模式现由法源 core/law/ledger-policy.toml 的 [page.mode] 段决定；"
              "会话级覆盖走总台正门：sih ledger-launch --ledger-mode 键=值 --ticket <授权单号> -- …。"
              "本工具的七步口径改写另立一批——本批只报「待改口径」，不执行任何东西。")
        _emit("reject", {"reason": "模式旗已作废，待改口径", "flags": old_flags,
                         "execute": False})
        return 2

    # 执行模式：缺 env 即拒（fail-closed）。
    if env.get(AUTH_ENV) != "1":
        _emit("usage", {"problems": [f"执行模式须 {AUTH_ENV}=1（本工具会写旧库测试行）"]})
        return 2
    try:
        root, db = _resolve_targets(env)
    except CutoverError as exc:
        _emit("usage", {"problems": [str(exc)]})
        return 2

    ctx = Context(root=root, db=db, by=args.by, via=args.via, environ=env)
    ctx.pages_before = _count_pages(root)
    run = runner if runner is not None else subprocess_runner
    base = {**env, "PYTHONPATH": str(PY_DIR), "PYTHONDONTWRITEBYTECODE": "1"}
    base.pop(READ_ENV, None)  # 第 6 步显式带读旗，其余步骤读旗关着

    records: list[dict[str, Any]] = []
    production_mode = env.get(PRODUCTION_ENV) == "1"
    for step in build_steps(ctx):
        pre_problems = step.check_precondition(ctx)
        if pre_problems:
            return _halt(ctx, step, records, pre_problems, note="前置断言红")
        # 生产模式硬闸：第 2 步是「往旧库写一条合成测试行」，生产上＝往生产库写合成行，
        # 直接违反「切换组不向生产库写任何一行」（ZCode 裁定）。拒执行、不动子进程。
        if production_mode and step.step_id.startswith("2-"):
            return _halt(ctx, step, records, [
                f"生产模式禁止合成行：{PRODUCTION_ENV}=1 时第 2 步（写测试行）不许执行——"
                "本步会往旧库插一条合成行，违反「切换组不向生产库写任何一行」；"
                f"请走 --production-plan 的 P4 用户第一条真实写入（经包装＋{WRITE_AUTH_ENV}=1）。",
                "未启动任何子进程，库与页账一字未动。",
            ], note="生产模式禁止合成行")
        if step.step_id.startswith("7-"):
            child_env = _flags_env_off({**base, **step.env_overrides})
        else:
            child_env = {**base, **step.env_overrides}
        result = run(step.argv, child_env)
        problems = step.check_readings(result, ctx)
        if problems:
            return _halt(ctx, step, records, problems, note="读数断言红")
        records.append({
            "step": step.step_id,
            "exit": result.exit_code,
            "status": (result.payload or {}).get("status"),
        })
        print(f"  [PASS] {step.step_id} {step.title}")
    _emit("ok", {"steps": records, "root": str(root), "db": str(db),
                 "pages_before": ctx.pages_before,
                 "pages_after": ctx.observations.get("pages_after")})
    return 0


def _halt(ctx: Context, step: Step, records: list[dict[str, Any]],
          problems: list[str], *, note: str) -> int:
    print(f"  [RED] {step.step_id} {step.title} —— {note}")
    for index, problem in enumerate(problems, start=1):
        print(f"    {index}. {problem}")
    print(f"  该步回滚动作：{step.rollback}")
    _emit("red", {"stopped_at": step.step_id, "note": note, "problems": problems,
                  "completed": records, "rollback": step.rollback})
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
