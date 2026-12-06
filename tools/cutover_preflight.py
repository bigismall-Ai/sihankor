#!/usr/bin/env python3
"""切换前只读预检（cutover-preflight）。

检查四件事，任一不符即输出红单并退出 1：

1. 旧库路径、SHA-256、总行数与 gate／lease／taskbook-runs 三流计数；
2. 页根 ``page-ledger verify-pages``；
3. 新合并读投影三流可读，且不少于冻结前旧库行数；
4. cutover 档案锚在盘、哈希相符、行数相符。

被检旧库以 SQLite ``mode=ro&immutable=1`` 打开；页文件与档案只读。页根索引
可能带未收口的 WAL，直接只读打开会改 ``-shm``，因此读投影所需的 ops 改从
系统临时目录的索引副本读取；旧库、页根与生产目录始终零写入。
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterator, Sequence

REPO = Path(__file__).resolve().parents[1]
PY_DIR = REPO / "py"
if str(PY_DIR) not in sys.path:
    sys.path.insert(0, str(PY_DIR))

from page_ledger import cli as page_cli  # noqa: E402
from page_ledger import read as page_read  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

TOOL = "cutover-preflight"
STREAMS = ("gate", "lease", "taskbook-runs")
EXPECTED_B15_SHA256 = "e157ccb492bec4f361d81a2cbde797d1c1b10676e7a561c60975a262464948c9"
EXPECTED_B15_ROWS = 1442
EXPECTED_B15_COUNTS = {"gate": 917, "lease": 321, "taskbook-runs": 204}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class _ReadOnlyPageIndex:
    """page_read 所需的最小索引读面：只读复制索引后查询，绝不打开源索引。"""

    def __init__(self, db_path: Path):
        source = Path(db_path)
        self._tmp = tempfile.TemporaryDirectory(prefix="cutover-preflight-index-")
        self._conn: sqlite3.Connection | None = None
        try:
            target = Path(self._tmp.name) / source.name
            shutil.copy2(source, target)
            for suffix in ("-wal", "-shm"):
                sidecar = Path(str(source) + suffix)
                if sidecar.is_file():
                    shutil.copy2(sidecar, Path(str(target) + suffix))
            self._conn = sqlite3.connect(str(target))
            self._conn.execute("PRAGMA query_only = ON")
        except Exception:
            self.close()
            raise

    def read_ops(self, page_id: str) -> dict:
        if not isinstance(page_id, str) or not page_id:
            raise PageLedgerError(f"page_id 必须是非空字符串，实得 {page_id!r}")
        if self._conn is None:
            raise PageLedgerError("只读索引副本已关闭")
        rows = self._conn.execute(
            "SELECT key, value FROM ops WHERE page_id = ? ORDER BY key", (page_id,)
        ).fetchall()
        result: dict[str, Any] = {}
        for key, raw in rows:
            try:
                result[key] = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise PageLedgerError(
                    f"ops 值不是合法 JSON（page_id={page_id}，key={key!r}）：{exc}"
                ) from exc
        return result

    def close(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            conn.close()
        tmp = getattr(self, "_tmp", None)
        if tmp is not None:
            tmp.cleanup()
            self._tmp = None


@contextlib.contextmanager
def _read_only_index_access() -> Iterator[None]:
    """让真实合并读投影只经索引副本读取 ops。"""
    original = page_read.PageIndex
    page_read.PageIndex = _ReadOnlyPageIndex
    try:
        yield
    finally:
        page_read.PageIndex = original


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _unique(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _check_db(
    db: Path,
    *,
    expected_db: Path | None,
    expected_sha256: str,
    expected_rows: int,
    expected_counts: dict[str, int],
) -> tuple[dict, list[str]]:
    problems: list[str] = []
    detail: dict[str, Any] = {
        "path": str(db),
        "expected_path": str(expected_db) if expected_db is not None else None,
        "expected_sha256": expected_sha256,
        "expected_rows": expected_rows,
        "expected_counts": expected_counts,
        "sha256": None,
        "wal_bytes": None,
        "rows": None,
        "counts": {},
    }
    if expected_db is not None and db != expected_db:
        problems.append(f"旧库路径不符：期望 {expected_db}，实得 {db}")
    if not db.is_file():
        problems.append(f"旧库缺件或不是文件：{db}")
        return detail, problems

    try:
        wal = Path(str(db) + "-wal")
        detail["wal_bytes"] = wal.stat().st_size if wal.is_file() else 0
        if detail["wal_bytes"]:
            problems.append(
                f"旧库 WAL 非空（{detail['wal_bytes']} 字节）：immutable 只读视图不完整，拒绝判绿"
            )
    except OSError as exc:
        problems.append(f"旧库 WAL 状态不可读：{db}（{exc}）")

    try:
        actual_sha256 = _sha256(db)
        detail["sha256"] = actual_sha256
        if actual_sha256 != expected_sha256:
            problems.append(
                f"旧库 SHA-256 不符：期望 {expected_sha256}，实得 {actual_sha256}"
            )
    except OSError as exc:
        problems.append(f"旧库哈希不可读：{db}（{exc}）")
        return detail, problems

    try:
        conn = sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            conn.execute("PRAGMA query_only = ON")
            rows = conn.execute(
                "SELECT stream, COUNT(*) FROM events GROUP BY stream ORDER BY stream"
            ).fetchall()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        problems.append(f"旧库三流计数不可读：{db}（{exc}）")
        return detail, problems

    counts = {str(stream): int(count) for stream, count in rows}
    detail["counts"] = counts
    detail["rows"] = sum(counts.values())
    if detail["rows"] != expected_rows:
        problems.append(f"旧库总行数不符：期望 {expected_rows}，实得 {detail['rows']}")
    for stream in STREAMS:
        actual = counts.get(stream)
        if actual != expected_counts[stream]:
            problems.append(
                f"旧库三流计数不符（{stream}）：期望 {expected_counts[stream]}，实得 {actual}"
            )
    extra = sorted(set(counts) - set(STREAMS))
    if extra:
        problems.append(f"旧库出现三流闭集外记录：{extra}")
    return detail, problems


def _run_verify_pages(root: Path) -> tuple[dict, list[str]]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = page_cli.main(["verify-pages", "--root", str(root)])
    lines = [line for line in stdout.getvalue().splitlines() if line.strip()]
    detail: dict[str, Any] = {"exit_code": code}
    problems: list[str] = []
    if not lines:
        problems.append(stderr.getvalue().strip() or "verify-pages 未输出 JSON")
        return detail, problems
    try:
        payload = json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        problems.append(f"verify-pages 输出不是 JSON：{exc}")
        return detail, problems
    detail.update(payload.get("detail") if isinstance(payload.get("detail"), dict) else {})
    if code != 0:
        raw_problems = detail.get("problems")
        if isinstance(raw_problems, list) and raw_problems:
            problems.extend(str(item) for item in raw_problems)
        else:
            problems.append(f"verify-pages 红（exit={code}）：{payload.get('detail')}")
    return detail, problems


def _load_pages(root: Path, policy: dict) -> list[dict]:
    return list(PageStore(root, policy=policy).iter_pages())


def _check_pages(root: Path, policy: dict) -> tuple[dict, list[str], list[dict] | None]:
    detail: dict[str, Any] = {"root": str(root)}
    if not root.is_dir():
        problem = f"页根缺件或不是目录：{root}"
        detail["problems"] = [problem]
        return detail, [problem], None
    detail, problems = _run_verify_pages(root)
    pages: list[dict] | None = None
    try:
        pages = _load_pages(root, policy)
        detail["pages_read"] = len(pages)
    except Exception as exc:  # noqa: BLE001  坏页须落红单，不能中断其余检查
        if not problems:
            problems.append(f"页根不可读：{exc}")
    detail["problems"] = problems
    return detail, problems, pages


def _check_read_projection(
    root: Path,
    policy: dict,
    expected_counts: dict[str, int],
) -> tuple[dict, list[str]]:
    detail: dict[str, Any] = {"streams": {}}
    problems: list[str] = []
    if not root.is_dir():
        problem = f"页根缺件或不是目录，合并读投影不可验：{root}"
        detail["problems"] = [problem]
        return detail, [problem]
    with _read_only_index_access():
        for stream in STREAMS:
            stream_detail: dict[str, Any] = {"rows": None}
            try:
                rows = page_read.rows_if_available(root, stream, policy=policy)
                if rows is None:
                    problem = f"{stream}：合并读投影不可用（无 cutover 或页根为空）"
                else:
                    stream_detail["rows"] = len(rows)
                    if len(rows) < expected_counts[stream]:
                        problem = (
                            f"{stream}：合并读投影行数不足：期望至少 "
                            f"{expected_counts[stream]}，实得 {len(rows)}"
                        )
                    else:
                        problem = ""
            except Exception as exc:  # noqa: BLE001  读投影失败必须落红单
                problem = f"{stream}：合并读投影失败：{exc}"
            if problem:
                problems.append(problem)
                stream_detail["problem"] = problem
            detail["streams"][stream] = stream_detail
    detail["problems"] = problems
    return detail, problems


def _check_archive(
    root: Path,
    db: Path,
    policy: dict,
    explicit: Sequence[str],
    pages: list[dict] | None,
) -> tuple[dict, list[str]]:
    detail: dict[str, Any] = {"root": str(root), "cutover_anchors": []}
    if not root.is_dir():
        problem = f"页根缺件或不是目录，档案锚不可验：{root}"
        detail["problems"] = [problem]
        return detail, [problem]
    try:
        if pages is None:
            pages = _load_pages(root, policy)
        face = page_cli._archive_face(
            root,
            policy,
            db_path=db,
            explicit=list(explicit),
            require_archive=False,
            pages=pages,
        )
    except Exception as exc:  # noqa: BLE001  档案坏须落红单
        problem = f"档案锚检查失败：{exc}"
        detail["problems"] = [problem]
        return detail, [problem]

    cutover_kind = str((policy.get("page") or policy).get("cutover_kind", "cutover"))
    anchors = [
        item for item in face.get("anchors", [])
        if item.get("kind") == cutover_kind
    ]
    live = [
        item for item in anchors
        if item.get("state") == "present" and item.get("count_ok") is True
    ]
    detail.update({
        "state": face.get("state"),
        "anchors": anchors,
        "cutover_anchors": live,
        "dangling_history": face.get("dangling_history", []),
        "candidates": face.get("candidates", []),
    })
    problems = [str(item) for item in face.get("problems", [])]
    if not live:
        problems.append("档案锚：无已解析且行数相符的 cutover 活锚")
    if face.get("state") != "ok" and not problems:
        problems.append(f"档案锚状态为红：{face.get('state')}")
    detail["problems"] = _unique(problems)
    return detail, detail["problems"]


def _parse_count_overrides(values: Sequence[str]) -> dict[str, int]:
    counts = dict(EXPECTED_B15_COUNTS)
    for raw in values:
        stream, sep, value = raw.partition("=")
        if not sep or stream not in STREAMS or not value.isdigit():
            raise ValueError(f"--expect-count 须为 gate=<int>／lease=<int>／taskbook-runs=<int>：{raw!r}")
        counts[stream] = int(value)
    return counts


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path, help="只读旧 SQLite 库路径")
    parser.add_argument("--page-root", required=True, type=Path, help="只读活页账根")
    parser.add_argument("--expect-db", type=Path, default=None, help="可选：旧库路径须等于此路径")
    parser.add_argument("--expect-sha256", default=EXPECTED_B15_SHA256, help="旧库期望 SHA-256")
    parser.add_argument("--expect-rows", type=int, default=EXPECTED_B15_ROWS, help="旧库期望总行数")
    parser.add_argument(
        "--expect-count",
        action="append",
        default=[],
        help="覆盖单流期望计数，例如 taskbook-runs=204；可重复",
    )
    parser.add_argument(
        "--archive",
        action="append",
        default=[],
        help="显式档案候选路径；可重复。另自动扫旧库旁与页根旁 archive/",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not _SHA256_RE.fullmatch(args.expect_sha256):
        parser.error("--expect-sha256 须为 64 位小写十六进制")
    if args.expect_rows < 0:
        parser.error("--expect-rows 须为非负整数")
    try:
        expected_counts = _parse_count_overrides(args.expect_count)
    except ValueError as exc:
        parser.error(str(exc))

    db = args.db.expanduser().resolve()
    root = args.page_root.expanduser().resolve()
    expected_db = args.expect_db.expanduser().resolve() if args.expect_db is not None else None
    explicit = [str(Path(raw).expanduser().resolve()) for raw in args.archive]

    db_detail, db_problems = _check_db(
        db,
        expected_db=expected_db,
        expected_sha256=args.expect_sha256,
        expected_rows=args.expect_rows,
        expected_counts=expected_counts,
    )
    try:
        policy = load_policy()
        policy_problems: list[str] = []
    except Exception as exc:  # noqa: BLE001  政策件坏同样 fail-closed
        policy = {}
        policy_problems = [f"页账政策件不可用：{exc}"]

    if policy_problems:
        pages_detail = {"root": str(root), "problems": list(policy_problems)}
        pages_problems = list(policy_problems)
        pages = None
        read_detail = {"streams": {}, "problems": list(policy_problems)}
        read_problems = list(policy_problems)
        archive_detail = {"root": str(root), "problems": list(policy_problems)}
        archive_problems = list(policy_problems)
    else:
        pages_detail, pages_problems, pages = _check_pages(root, policy)
        read_detail, read_problems = _check_read_projection(root, policy, expected_counts)
        archive_detail, archive_problems = _check_archive(
            root, db, policy, explicit, pages
        )

    problems = _unique([
        *db_problems,
        *pages_problems,
        *read_problems,
        *archive_problems,
    ])
    status = "red" if problems else "ok"
    payload = {
        "tool": TOOL,
        "status": status,
        "detail": {
            "db": db_detail,
            "pages": pages_detail,
            "read_projection": read_detail,
            "archive": archive_detail,
            "problems": problems,
        },
    }
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
