#!/usr/bin/env python3
"""资料切换操作单（ledger-cutover）——把「旧账退役、活页账接管」的七步写成可打印的计划与可执行脚本。

用法：
    python3 tools/ledger_cutover.py --plan
        # 只打印计划：每步前置断言／命令原文／读数断言／回滚动作——不执行任何东西，退出码 2。
    SIH_CUTOVER_EXECUTE=1 \
    SIH_LEDGER_HOME=<活页根> SIH_LEDGER_DB=<旧库> \
    SIH_LEDGER_CUTOVER_AUTHORIZED=1 \
    python3 tools/ledger_cutover.py [--by <人名>] [--via <工具名>]
        # 逐步执行；任一步红即停（fail-closed），打印该步回滚动作，退出码 1。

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
    "  db_total=int(conn.execute('select count(*) from events').fetchone()[0])\n"
    "finally:\n"
    "  conn.close()\n"
    "rows=er._load_rows_default()\n"
    "read_off=not page_read.read_enabled()\n"
    "ok=read_off and len(rows)==db_total\n"
    "print(json.dumps({'tool':'cutover-flags-off','status':'ok' if ok else 'red',"
    "'detail':{'read_enabled':not read_off,'rows':len(rows),'db_rows':db_total}},"
    "ensure_ascii=False,sort_keys=True))"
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
    problems = _ok_status(result)
    if problems:
        return problems
    detail = result.payload.get("detail") or {}
    if detail.get("retired") is not True and detail.get("already_retired") is not True:
        problems.append(f"退役读数不合（retired/already_retired 均非 true）：{detail}")
    marker = Path(str(ctx.db) + ".retired")
    if not marker.is_file():
        problems.append(f"退役标记不在盘：{marker}")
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
    if detail.get("rows") != detail.get("db_rows"):
        problems.append(
            f"关旗后读面行数不符：{detail.get('rows')!r} != {detail.get('db_rows')!r}")
    return problems


def _archive_candidates(root: Path, db: Path) -> list[str]:
    """reconcile 的档案候选：<页根>/archive/*.ndjson ＋ <旧库目录>/archive/*.ndjson。

    CLI 的缺省候选面只扫「页根的父目录」与「旧库目录」，不扫页根自己的 archive/——
    生产活页根的 cutover 档案正住在 <页根>/archive/，故本工具显式补齐，避免假红。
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
            "前置：第 5 步绿；旧库仍只读可开。",
            f"{READ_ENV}=1 {ROOT_ENV}={root} {DB_ENV}={db} {py} -c '<三流合并读投影 vs 旧库行数>'",
            "读数：status=ok、all_equal=true（gate 含测试行增量，逐流比）。",
            "回滚：本步纯只读，无落盘改动——无需回滚。",
            (py, "-c", _PROJECTION), {**read_env},
            _no_precondition, _check_projection,
        ),
        Step(
            "7-flags-off", "关旗复原（读回旧路）",
            f"前置：第 6 步绿；读旗 {READ_ENV} 不传给本步。",
            f"{DB_ENV}={db} {py} -c '<核读旗关、_load_rows_default 行数==旧库>'",
            "读数：status=ok、read_enabled=false、rows == db_rows。",
            "回滚：本步即复原动作本身；若要重开双写/读，重新执行第 1 步即可。",
            (py, "-c", _FLAGS_OFF), {DB_ENV: db}, _no_precondition, _check_flags_off,
        ),
    ]


def _flags_env_off(base_env: Mapping[str, str]) -> dict[str, str]:
    """第 7 步的子进程 env：去读旗、去写旗，只留库路（核关旗后读面回旧路）。"""
    env = {k: v for k, v in base_env.items()
           if k not in (FLAG_ENV, ROOT_ENV, READ_ENV)}
    return env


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
    parser.add_argument("--by", default="moc", help="退役落名（写进 .retired 标记）")
    parser.add_argument("--via", default="ledger_cutover.py", help="退役工具名")
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    env = dict(os.environ if environ is None else environ)

    execute_mode = env.get(EXECUTE_ENV) == "1"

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
    for step in build_steps(ctx):
        pre_problems = step.check_precondition(ctx)
        if pre_problems:
            return _halt(ctx, step, records, pre_problems, note="前置断言红")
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
