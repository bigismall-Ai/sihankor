#!/usr/bin/env python3
"""生产只读预检（ledger-production-preflight）——切换/恢复写之前五项纯读机核。

五项（docs/production-write-recovery.md §2、i7 PREFLIGHT-CHECKLIST H09–H13）：

    1 哨兵     生产旧库字节与三流计数与基线一致（mode=ro&immutable=1 打开，零写）
    2 写者锁   页根 `.emit-lock` 可取得（无未知持有者）；探测后立即释放
    3 DB holder 旧库无活跃写者句柄（lsof 只读查，无进程持有＝clear）；WAL/SHM 为 0 或空
    4 页账     page-ledger verify-pages / verify 纯读绿（页根 290 页、problems=[]）
    5 master   旧库同级 archive/ 的档案锚在盘、哈希与行数相符（DOM 之外的 master 前置）

每项输出 `ok`/`fail`＋证据；任一 fail 即退出码 1（fail-closed）。缺件／读不出＝fail。
本件**只读**：不 reindex（reindex 重建 `<活页根>/index.sqlite` 属写，不进本预检）、
不 migrate、不 freeze、不 retire；索引一律复制到临时目录读，绝不打开源索引。

用法：
    SIH_LEDGER_DB=<旧库> SIH_LEDGER_HOME=<页根> \\
      python3 tools/ledger_production_preflight.py [--sentinel-sha256 <hex>] \\
      [--expect-rows <int>] [--expect-count gate=917 …]
    python3 tools/ledger_production_preflight.py --plan    # 只列五项与断言，不碰文件

退出码：0＝五项全 ok；1＝任一 fail；2＝用法错／缺必填参数。
stdout 末行单行 JSON（tool/status/detail），status ∈ ok|red|usage。
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[1]
PY_DIR = REPO / "py"
TOOLS_DIR = REPO / "tools"
if str(PY_DIR) not in sys.path:
    sys.path.insert(0, str(PY_DIR))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from page_ledger import cli as page_cli  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

from cutover_preflight import (  # noqa: E402
    EXPECTED_B15_COUNTS,
    EXPECTED_B15_ROWS,
    EXPECTED_B15_SHA256,
    STREAMS,
    _read_only_index_access,
)

TOOL = "ledger-production-preflight"
DB_ENV = "SIH_LEDGER_DB"
ROOT_ENV = "SIH_LEDGER_HOME"
EMIT_LOCK = ".emit-lock"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


# ── 共用小件 ──────────────────────────────────────────────────────────────
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _emit(status: str, detail: Any) -> None:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail},
                     ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _item(name: str, ok: bool, evidence: dict[str, Any],
          problems: Sequence[str] | None = None) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "evidence": evidence,
            "problems": list(problems or ())}


# ── 一、哨兵：旧库字节与三流计数 ───────────────────────────────────────────
def check_sentinel(db: Path, *, expected_sha256: str, expected_rows: int,
                   expected_counts: Mapping[str, int]) -> dict[str, Any]:
    evidence: dict[str, Any] = {"db": str(db), "expected_sha256": expected_sha256,
                                "expected_rows": expected_rows,
                                "expected_counts": dict(expected_counts)}
    problems: list[str] = []
    if not db.is_file():
        return _item("sentinel", False, evidence, [f"旧库缺件或不是文件：{db}"])
    wal = Path(str(db) + "-wal")
    try:
        wal_bytes = wal.stat().st_size if wal.is_file() else 0
    except OSError as exc:
        problems.append(f"WAL 状态不可读：{exc}")
        wal_bytes = None
    evidence["wal_bytes"] = wal_bytes
    if wal_bytes:
        problems.append(f"旧库 WAL 非空（{wal_bytes} 字节）：immutable 只读视图不完整")
    try:
        evidence["sha256"] = _sha256(db)
    except OSError as exc:
        return _item("sentinel", False, evidence, [*problems, f"哈希不可读：{exc}"])
    if evidence["sha256"] != expected_sha256:
        problems.append(f"SHA-256 不符：期望 {expected_sha256}，实得 {evidence['sha256']}")
    try:
        conn = sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            conn.execute("PRAGMA query_only = ON")
            integrity = conn.execute("PRAGMA integrity_check").fetchall()
            rows = conn.execute(
                "SELECT stream, COUNT(*) FROM events GROUP BY stream ORDER BY stream"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return _item("sentinel", False, evidence, [*problems, f"旧库不可读：{exc}"])
    evidence["integrity"] = [str(row[0]) for row in integrity]
    if evidence["integrity"] != ["ok"]:
        problems.append(f"integrity_check 非 ok：{evidence['integrity']}")
    counts = {str(stream): int(value) for stream, value in rows}
    evidence["counts"] = counts
    evidence["rows"] = sum(counts.values())
    if evidence["rows"] != expected_rows:
        problems.append(f"总行数不符：期望 {expected_rows}，实得 {evidence['rows']}")
    for stream in STREAMS:
        if counts.get(stream) != expected_counts[stream]:
            problems.append(
                f"{stream} 计数不符：期望 {expected_counts[stream]}，实得 {counts.get(stream)}")
    extra = sorted(set(counts) - set(STREAMS))
    if extra:
        problems.append(f"三流闭集外出现记录：{extra}")
    return _item("sentinel", not problems, evidence, problems)


# ── 二、写者锁：页根 .emit-lock 可取得 ─────────────────────────────────────
def _fcntl():
    try:
        import fcntl  # noqa: PLC0415  POSIX 专用；非 POSIX 平台按 fail-closed
    except ImportError:
        return None
    return fcntl


def check_writer_lock(root: Path) -> dict[str, Any]:
    lock_path = root / EMIT_LOCK
    evidence: dict[str, Any] = {"root": str(root), "lock_path": str(lock_path)}
    if not root.is_dir():
        return _item("writer_lock", False, evidence, [f"页根缺件或不是目录：{root}"])
    if not lock_path.is_file():
        # 页根从没被写过时 .emit-lock 可以不在；首次写入会建它。锁不存在＝无持有者。
        evidence["lock_present"] = False
        evidence["note"] = "页根从未写入（.emit-lock 尚未创建）——无持有者，可取得"
        return _item("writer_lock", True, evidence)
    evidence["lock_present"] = True
    fcntl = _fcntl()
    if fcntl is None:
        return _item("writer_lock", False, evidence, ["当前平台无 fcntl：锁态不可判定（fail-closed）"])
    try:
        fd = os.open(str(lock_path), os.O_RDWR)
    except OSError as exc:
        return _item("writer_lock", False, evidence, [f".emit-lock 不可开：{exc}"])
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return _item("writer_lock", False, evidence,
                         ["页根写者锁被持有（有未知写者持 .emit-lock flock）——不判绿"])
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            evidence["acquired"] = True
            return _item("writer_lock", True, evidence)
    finally:
        os.close(fd)


# ── 三、DB holder：旧库无活跃写者句柄 ──────────────────────────────────────
def _lsof_holders(db: Path) -> tuple[list[dict[str, Any]] | None, str]:
    """以 lsof 只读列持有该文件的进程；返回（列表, 错误说明）。列表 None＝查不成。"""
    lsof = shutil.which("lsof")
    if lsof is None:
        return None, "PATH 里没有 lsof，持有者不可判定（fail-closed）"
    try:
        proc = subprocess.run([lsof, "-F", "pc", "--", str(db)],
                              capture_output=True, text=True)
    except OSError as exc:
        return None, f"lsof 跑不起来：{exc}"
    if proc.returncode not in (0, 1):
        return None, f"lsof 非零退出（{proc.returncode}）：{proc.stderr.strip()[:200]}"
    holders: list[dict[str, Any]] = []
    pid = None
    for line in proc.stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:]) if line[1:].isdigit() else line[1:]
        elif line.startswith("c"):
            holders.append({"pid": pid, "command": line[1:]})
    return holders, ""


def check_db_holder(db: Path, *, own_pid: int | None = None) -> dict[str, Any]:
    evidence: dict[str, Any] = {"db": str(db), "own_pid": own_pid}
    if not db.is_file():
        return _item("db_holder", False, evidence, [f"旧库缺件或不是文件：{db}"])
    holders, note = _lsof_holders(db)
    if holders is None:
        evidence["lsof_error"] = note
        return _item("db_holder", False, evidence, [note])
    # 只把「非本进程、非只读瞬时探针」当写者；本预检进程自己也会开库读，
    # 故排除自身 pid。WAL/SHM 状态另核（非空 WAL＝有未收口写入）。
    external = [h for h in holders if h.get("pid") != own_pid]
    evidence["holders"] = holders
    evidence["external_holders"] = external
    problems: list[str] = []
    if external:
        problems.append(
            f"旧库被外部进程持有（{len(external)} 个）——holder 非 clear：{external}")
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(db) + suffix)
        try:
            size = sidecar.stat().st_size if sidecar.is_file() else 0
        except OSError as exc:
            problems.append(f"{suffix} 状态不可读：{exc}")
            continue
        evidence[suffix.lstrip("-") + "_bytes"] = size
        if suffix == "-wal" and size:
            problems.append(f"WAL 非空（{size} 字节）——有未收口写入，holder 不 clear")
    return _item("db_holder", not problems, evidence, problems)


# ── 四、页账：纯读 verify-pages / verify ───────────────────────────────────
def check_page_ledger(root: Path, policy: dict, *,
                      expected_pages: int | None = None) -> dict[str, Any]:
    evidence: dict[str, Any] = {"root": str(root)}
    if not root.is_dir():
        return _item("page_ledger", False, evidence, [f"页根缺件或不是目录：{root}"])

    # ① verify-pages（纯读；只扫页文件，不碰索引）——正路包里直接调 CLI。
    import io  # noqa: PLC0415

    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = page_cli.main(["verify-pages", "--root", str(root)])
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    problems: list[str] = []
    if not lines:
        problems.append(err.getvalue().strip() or "verify-pages 未输出 JSON")
    else:
        try:
            payload = json.loads(lines[-1])
        except json.JSONDecodeError as exc:
            problems.append(f"verify-pages 输出不是 JSON：{exc}")
            payload = None
        if isinstance(payload, dict):
            detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}
            evidence["verify_pages_exit"] = code
            evidence["verify_pages"] = {
                "status": payload.get("status"),
                "pages": detail.get("pages"),
                "problems": detail.get("problems"),
            }
            if code != 0 or payload.get("status") != "ok":
                raw = detail.get("problems")
                problems.append(f"verify-pages 红（exit={code}）：{raw or detail}")
            pages = detail.get("pages")
            if isinstance(pages, int):
                evidence["pages"] = pages
                if expected_pages is not None and pages != expected_pages:
                    problems.append(f"页数不符：期望 {expected_pages}，实得 {pages}")

    # ② 页集合可读（只读索引副本读 ops，不打开源索引）——防「verify-pages 绿但合并读面坏」。
    try:
        with _read_only_index_access():
            pages_read = len(list(PageStore(root, policy=policy).iter_pages()))
        evidence["pages_read"] = pages_read
    except Exception as exc:  # noqa: BLE001  坏页须落红
        problems.append(f"页根不可读（只读索引副本读 ops 失败）：{exc}")
    return _item("page_ledger", not problems, evidence, problems)


# ── 五、master：档案锚在盘、哈希与行数相符 ─────────────────────────────────
def check_master(root: Path, db: Path, policy: dict, *,
                 explicit: Sequence[str] = ()) -> dict[str, Any]:
    evidence: dict[str, Any] = {"root": str(root), "explicit": list(explicit)}
    if not root.is_dir():
        return _item("master", False, evidence, [f"页根缺件或不是目录：{root}"])
    # 页根自己 archive/ 的档案是活页账 cutover 的正路锚——CLI 的候选面只扫
    # root 的父目录 archive/，本预检把 <root>/archive/*.ndjson 也作为显式候选补齐。
    candidates = list(explicit)
    own_archive = root / "archive"
    if own_archive.is_dir():
        for entry in sorted(own_archive.iterdir(), key=lambda item: item.name):
            if entry.is_file() and entry.suffix == ".ndjson":
                text = str(entry)
                if text not in candidates:
                    candidates.append(text)
    evidence["candidates"] = candidates
    try:
        pages = list(PageStore(root, policy=policy).iter_pages())
        with _read_only_index_access():
            face = page_cli._archive_face(
                root, policy, db_path=db, explicit=candidates,
                require_archive=False, pages=pages,
            )
    except Exception as exc:  # noqa: BLE001  档案坏须落红
        return _item("master", False, evidence, [f"档案锚检查失败：{exc}"])
    cutover_kind = str((policy.get("page") or policy).get("cutover_kind", "cutover"))
    anchors = [item for item in face.get("anchors", [])
               if item.get("kind") == cutover_kind]
    live = [item for item in anchors
            if item.get("state") == "present" and item.get("count_ok") is True]
    evidence.update({
        "state": face.get("state"),
        "cutover_anchors": live,
        "dangling_history": face.get("dangling_history", []),
    })
    problems = [str(item) for item in face.get("problems", [])]
    if not live:
        problems.append("档案锚：无已解析且行数相符的 cutover 活锚（master 前置不成立）")
    if face.get("state") != "ok" and not problems:
        problems.append(f"档案锚状态为红：{face.get('state')}")
    return _item("master", not problems, evidence, problems)


# ── 主流程 ────────────────────────────────────────────────────────────────
_ITEMS = ("sentinel", "writer_lock", "db_holder", "page_ledger", "master")


def _parse_count_overrides(values: Sequence[str]) -> dict[str, int]:
    counts = dict(EXPECTED_B15_COUNTS)
    for raw in values:
        stream, _, value = raw.partition("=")
        if stream not in STREAMS or not value.isdigit():
            raise ValueError(f"--expect-count 须为 gate=<int>／lease=<int>／taskbook-runs=<int>：{raw!r}")
        counts[stream] = int(value)
    return counts


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生产只读预检（五项）")
    parser.add_argument("--db", type=Path, default=None,
                        help=f"旧库路径（缺省取 {DB_ENV}）")
    parser.add_argument("--page-root", type=Path, default=None,
                        help=f"页根（缺省取 {ROOT_ENV}）")
    parser.add_argument("--sentinel-sha256", default=EXPECTED_B15_SHA256,
                        help="哨兵：旧库期望 SHA-256")
    parser.add_argument("--expect-rows", type=int, default=EXPECTED_B15_ROWS)
    parser.add_argument("--expect-count", action="append", default=[],
                        help="覆盖单流期望计数，例如 gate=917；可重复")
    parser.add_argument("--expect-pages", type=int, default=None,
                        help="页账：期望页数（缺省不判绝对值，只判 problems=[]）")
    parser.add_argument("--archive", action="append", default=[],
                        help="显式档案候选；可重复")
    parser.add_argument("--plan", action="store_true",
                        help="只列五项与断言，不打开任何文件")
    return parser


_PLAN = (
    ("sentinel", "旧库 SHA-256／总行数／三流计数／integrity 与基线逐项相符（mode=ro&immutable=1）"),
    ("writer_lock", "页根 .emit-lock 可取得（无未知持有者；探测后立即释放）"),
    ("db_holder", "旧库无外部持有进程（lsof 只读查），WAL 为空"),
    ("page_ledger", "page-ledger verify-pages 纯读绿、页集合可读（只读索引副本）"),
    ("master", "旧库同级 archive/ 的 cutover 档案锚在盘、哈希与行数相符"),
)


def main(argv: Sequence[str] | None = None, *,
         environ: Mapping[str, str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    env = dict(os.environ if environ is None else environ)

    if args.plan:
        print(f"{TOOL}：计划模式——只列五项与断言，不打开任何文件")
        for index, (name, text) in enumerate(_PLAN, start=1):
            print(f"  {index}. {name}：{text}")
        _emit("plan", {"execute": False, "items": [name for name, _ in _PLAN]})
        return 2

    if not _SHA256_RE.fullmatch(args.sentinel_sha256):
        _emit("usage", {"problems": ["--sentinel-sha256 须为 64 位小写十六进制"]})
        return 2
    if args.expect_rows < 0:
        _emit("usage", {"problems": ["--expect-rows 须为非负整数"]})
        return 2
    try:
        expected_counts = _parse_count_overrides(args.expect_count)
    except ValueError as exc:
        _emit("usage", {"problems": [str(exc)]})
        return 2

    raw_db = args.db if args.db is not None else env.get(DB_ENV, "")
    raw_root = args.page_root if args.page_root is not None else env.get(ROOT_ENV, "")
    db_text = str(raw_db).strip()
    root_text = str(raw_root).strip()
    problems: list[str] = []
    if not db_text:
        problems.append(f"缺旧库路径（--db 或 {DB_ENV}）")
    if not root_text:
        problems.append(f"缺页根（--page-root 或 {ROOT_ENV}）")
    if problems:
        _emit("usage", {"problems": problems})
        return 2
    db = Path(db_text).expanduser().resolve()
    root = Path(root_text).expanduser().resolve()

    try:
        policy = load_policy()
        policy_problems: list[str] = []
    except Exception as exc:  # noqa: BLE001  政策件坏＝fail-closed
        policy = {}
        policy_problems = [f"页账政策件不可用：{exc}"]

    results: dict[str, Any] = {}
    results["sentinel"] = check_sentinel(
        db, expected_sha256=args.sentinel_sha256, expected_rows=args.expect_rows,
        expected_counts=expected_counts,
    )
    results["writer_lock"] = check_writer_lock(root)
    results["db_holder"] = check_db_holder(db, own_pid=os.getpid())
    if policy_problems:
        results["page_ledger"] = _item("page_ledger", False,
                                       {"root": str(root)}, policy_problems)
        results["master"] = _item("master", False, {"root": str(root)}, policy_problems)
    else:
        results["page_ledger"] = check_page_ledger(root, policy,
                                                   expected_pages=args.expect_pages)
        results["master"] = check_master(root, db, policy, explicit=args.archive)

    failed = [name for name in _ITEMS if not results[name]["ok"]]
    status = "red" if failed else "ok"
    _emit(status, {"items": {name: results[name] for name in _ITEMS},
                   "failed": failed, "db": str(db), "root": str(root)})
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
