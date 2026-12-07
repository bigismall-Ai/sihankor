#!/usr/bin/env python3
"""生产基线快照（ledger-baseline-snapshot）——只读拍一份旧库基线到 JSON。

只用 ``mode=ro&immutable=1`` 打开源库，零写；输出一份指纹：sha256、字节数、行数、
列数、user_version、三流计数、integrity、档案 sha／字节／行数（可显式给档案）。

用法：
    python3 tools/ledger_baseline_snapshot.py --db <旧库> --out <json> [--archive <档案>…]
    python3 tools/ledger_baseline_snapshot.py --plan    # 列将拍的面，不碰文件

退出码：0＝已拍并写 out；1＝源库读不出／断言失败（红，不写 out）；2＝用法错。
stdout 末行单行 JSON（tool/status/detail），status ∈ ok|red|usage|plan。

边界：本批只允许在副本上试它；绝不碰 /Users/moc/.sih。源库只读、out 由调用方给
（写 out 是本工具唯一写动作，且只写指定路径）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

TOOL = "ledger-baseline-snapshot"
STREAMS = ("gate", "lease", "taskbook-runs")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _emit(status: str, detail: Any) -> None:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail},
                     ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def snapshot(db: Path, *, archives: Sequence[Path] = ()) -> tuple[dict[str, Any], list[str]]:
    """只读拍基线；返回（面, 问题表）。问题非空即判红（fail-closed）。"""
    face: dict[str, Any] = {"db": str(db), "archives": {}}
    problems: list[str] = []
    if not db.is_file():
        return face, [f"旧库缺件或不是文件：{db}"]
    try:
        face["bytes"] = db.stat().st_size
        face["sha256"] = _sha256(db)
    except OSError as exc:
        return face, [f"旧库读不出：{exc}"]
    wal = Path(str(db) + "-wal")
    try:
        face["wal_bytes"] = wal.stat().st_size if wal.is_file() else 0
    except OSError as exc:
        problems.append(f"WAL 状态不可读：{exc}")
    if face["wal_bytes"]:
        problems.append(f"旧库 WAL 非空（{face['wal_bytes']} 字节）：immutable 只读视图不完整")
    try:
        conn = sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)
        try:
            conn.execute("PRAGMA query_only = ON")
            face["user_version"] = int(conn.execute("PRAGMA user_version").fetchone()[0])
            face["integrity"] = [str(row[0]) for row in
                                 conn.execute("PRAGMA integrity_check").fetchall()]
            face["columns"] = len(conn.execute("PRAGMA table_info(events)").fetchall())
            face["rows"] = int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
            face["counts"] = {
                str(stream): int(count)
                for stream, count in conn.execute(
                    "SELECT stream, COUNT(*) FROM events GROUP BY stream ORDER BY stream"
                ).fetchall()
            }
        finally:
            conn.close()
    except sqlite3.Error as exc:
        problems.append(f"旧库不可读：{exc}")
        return face, problems
    if face["integrity"] != ["ok"]:
        problems.append(f"integrity_check 非 ok：{face['integrity']}")
    extra = sorted(set(face["counts"]) - set(STREAMS))
    if extra:
        problems.append(f"三流闭集外出现记录：{extra}")
    for raw in archives:
        path = Path(raw)
        entry: dict[str, Any] = {"path": str(path)}
        if not path.is_file():
            entry["problems"] = [f"档案缺件：{path}"]
            problems.append(f"档案缺件：{path}")
            face["archives"][str(path)] = entry
            continue
        try:
            entry["bytes"] = path.stat().st_size
            entry["sha256"] = _sha256(path)
            entry["rows"] = sum(1 for line in path.read_text(encoding="utf-8").splitlines()
                                if line.strip())
        except OSError as exc:
            entry["problems"] = [f"档案读不出：{exc}"]
            problems.append(f"档案读不出：{path}（{exc}）")
        face["archives"][str(path)] = entry
    return face, problems


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生产旧库只读基线快照（零写源库）")
    parser.add_argument("--db", type=Path, default=None, help="旧库路径")
    parser.add_argument("--out", type=Path, default=None, help="输出 JSON 路径")
    parser.add_argument("--archive", action="append", default=[],
                        help="档案路径（可重复）；缺省不拍档案面")
    parser.add_argument("--plan", action="store_true", help="列将拍的面，不碰文件")
    return parser


_PLAN = ("db：bytes／sha256／user_version／integrity／events 列数／总行数／三流计数／WAL 字节",
         "archives（可选）：每份档案 bytes／sha256／行数",
         "out：一份 JSON（本工具唯一的写动作，只写调用方指定路径）")


def main(argv: Sequence[str] | None = None, *,
         environ: Mapping[str, str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.plan:
        print(f"{TOOL}：计划模式——不打开、不写任何文件")
        for index, text in enumerate(_PLAN, start=1):
            print(f"  {index}. {text}")
        _emit("plan", {"execute": False, "faces": ["db", "archives", "out"]})
        return 2
    if args.db is None or args.out is None:
        _emit("usage", {"problems": ["须同时给 --db 与 --out"]})
        return 2
    db = args.db.expanduser().resolve()
    out = args.out.expanduser()
    face, problems = snapshot(db, archives=[*args.archive])
    if problems:
        _emit("red", {"face": face, "problems": problems})
        return 1
    body = json.dumps({"tool": TOOL, "status": "ok", "detail": face},
                      ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(body, encoding="utf-8")
    except OSError as exc:
        _emit("red", {"face": face, "problems": [f"out 写不进：{exc}"]})
        return 1
    _emit("ok", {"out": str(out), "db": str(db),
                 "sha256": face["sha256"], "rows": face["rows"],
                 "counts": face["counts"], "archives": face["archives"]})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
