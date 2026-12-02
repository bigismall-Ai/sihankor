#!/usr/bin/env python3
"""台账 SQLite 底座（ledgerdb）——事务只追加＋哈希链＋旧账导入对表；S1 基建批，不切读者。

用法：
    python3 py/ledgerdb.py init [--db <路径>]
    python3 py/ledgerdb.py import --stream <流> --file <旧账文件> [--db <路径>]
    python3 py/ledgerdb.py verify --stream <流> [--db <路径>]

判据住 core/law/ledger-policy.toml（数据件），本件只求值——代码零私设规则：
库路、链头、哈希算法、流清单、旧账字段映射全部现读政策件，改判据走数据件不走改码。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」＋「台账进 sqlite，用数据库排队
事务来管理」→ RUL ledger-sqlite-s1（施工微批 S1）→ 本件 → runtime/tests/test_ledgerdb.py。

本批边界（S1）：只交付库与对表物证，不切任何读者——gate/lease/taskbook/signoff 的现有读写
一行不改（读者切换在 S2，导出面在 S5）。旧账文件只作导入源与只读史，原件一字不改。

对外接口：
    load_policy(path=None) -> dict              # 装载即验；缺段／缺键／路径不可解析＝拒载
    connect(db_path=None, policy=None) -> sqlite3.Connection
    init_db(conn)                               # 建表＋只追加触发器＋部分唯一索引
    append_event(conn, stream, kind, entity_key, payload, *, ts=None,
                 origin="live", dedup_key=None, legacy_line=None,
                 policy=None) -> dict            # 幂等（同 dedup_key 返回已有行）
    iter_events(conn, stream=None) -> Iterator[dict]   # 按 seq 升序；payload 已解析
    verify_chain(conn, stream, policy=None) -> list[str]  # 红单（空＝过）
    import_legacy(conn, stream, path, policy=None) -> dict # 旧账逐行导入，坏行拒载

失败语义（fail-closed）：政策件不合／旧账坏行／链断／触发器被绕过留下的洞——一律抛
LedgerError 或返回红单，绝不返回空结果冒充成功。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY_PATH = ROOT / "core" / "law" / "ledger-policy.toml"

REQUIRED_DB_KEYS = ("path_env", "default_path", "journal_mode", "busy_timeout_ms")
# 开库参数设置的重试键：可选（老政策件缺省时用代码缺省值），在册政策件显式声明。
OPTIONAL_DB_KEYS = ("setup_retry_attempts", "setup_retry_backoff_ms")
DEFAULT_SETUP_RETRY_ATTEMPTS = 10
DEFAULT_SETUP_RETRY_BACKOFF_MS = 50
REQUIRED_CHAIN_KEYS = ("genesis", "algorithm")
REQUIRED_STREAM_KEYS = ("legacy_path", "kind_key", "default_kind", "entity_key")
JOURNAL_MODES = ("wal", "delete", "truncate", "persist", "memory", "off")
ALGORITHMS = ("sha256",)

TABLE_DDL = """
CREATE TABLE IF NOT EXISTS events (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT    NOT NULL,
    stream      TEXT    NOT NULL,
    kind        TEXT    NOT NULL,
    entity_key  TEXT    NOT NULL DEFAULT '',
    payload     TEXT    NOT NULL,
    prev_hash   TEXT    NOT NULL,
    hash        TEXT    NOT NULL,
    origin      TEXT    NOT NULL DEFAULT 'live',
    legacy_line INTEGER,
    dedup_key   TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_stream_dedup
    ON events(stream, dedup_key) WHERE dedup_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_events_stream_seq ON events(stream, seq);
CREATE TRIGGER IF NOT EXISTS trg_events_block_update
BEFORE UPDATE ON events
BEGIN
    SELECT RAISE(ABORT, 'events 只追加：UPDATE 被拒（账面不可改）');
END;
CREATE TRIGGER IF NOT EXISTS trg_events_block_delete
BEFORE DELETE ON events
BEGIN
    SELECT RAISE(ABORT, 'events 只追加：DELETE 被拒（账面不可删）');
END;
"""

_POLICY_CACHE: dict[str, tuple[float, int, dict]] = {}


class LedgerError(RuntimeError):
    """台账底座失败关闭（fail-closed）——判据不合即拒，不猜、不兜底、不静默降级。"""


# ── 规范化与哈希（链的唯一算式，参数住政策件） ────────────────────────────
def canonical_json(obj) -> str:
    """规范化 JSON 文本：UTF-8、键序升序、无多余空白、非 ASCII 不转义。链与重放都以它为准。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compute_hash(prev_hash: str, row: dict, algorithm: str = "sha256") -> str:
    """算一行的事件哈希：sha256(prev_hash ‖ canonical_json(链体))。

    链体键闭集＝{stream,kind,entity_key,payload,ts,origin,legacy_line}——payload 以
    规范化 JSON 文本入算（链承诺的是文本，不承诺对象语义）。
    """
    if algorithm not in ALGORITHMS:
        raise LedgerError(f"链算法越闭集 {list(ALGORITHMS)}：{algorithm!r}")
    body = {
        "stream": str(row["stream"]),
        "kind": str(row["kind"]),
        "entity_key": str(row["entity_key"]),
        "payload": str(row["payload"]),
        "ts": str(row["ts"]),
        "origin": str(row["origin"]),
        "legacy_line": row["legacy_line"],
    }
    material = str(prev_hash) + canonical_json(body)
    if algorithm == "sha256":
        return hashlib.sha256(material.encode("utf-8")).hexdigest()
    raise LedgerError(f"链算法越闭集 {list(ALGORITHMS)}：{algorithm!r}")


# ── 政策件装载（即验，缺段／缺键／路径不可解析即拒载） ─────────────────────
def _read_policy_doc(path: Path) -> dict:
    if not path.is_file():
        raise LedgerError(f"政策件缺件：{path}")
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise LedgerError(f"政策件 TOML 解析失败：{exc}") from exc


def _resolve_legacy(rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else (ROOT / p)


def _policy_problems(doc: dict) -> list[str]:
    problems: list[str] = []

    db = doc.get("db")
    if not isinstance(db, dict):
        problems.append("缺 [db] 段")
    else:
        missing = [k for k in REQUIRED_DB_KEYS if k not in db]
        extra = sorted(set(db) - set(REQUIRED_DB_KEYS) - set(OPTIONAL_DB_KEYS))
        if missing:
            problems.append(f"[db] 缺键 {missing}")
        if extra:
            problems.append(f"[db] 多键 {extra}（键闭集）")
        if "journal_mode" in db and str(db["journal_mode"]) not in JOURNAL_MODES:
            problems.append(f"[db].journal_mode 越闭集 {list(JOURNAL_MODES)}：{db['journal_mode']!r}")
        if "busy_timeout_ms" in db and not isinstance(db["busy_timeout_ms"], int):
            problems.append("[db].busy_timeout_ms 不是整数")
        if "setup_retry_attempts" in db and (
                not isinstance(db["setup_retry_attempts"], int) or db["setup_retry_attempts"] < 1):
            problems.append("[db].setup_retry_attempts 须为 ≥1 的整数")
        if "setup_retry_backoff_ms" in db and (
                not isinstance(db["setup_retry_backoff_ms"], int) or db["setup_retry_backoff_ms"] < 0):
            problems.append("[db].setup_retry_backoff_ms 须为 ≥0 的整数")
        if "path_env" in db and not str(db["path_env"]).strip():
            problems.append("[db].path_env 为空")
        if "default_path" in db:
            raw = str(db["default_path"])
            if not raw.strip():
                problems.append("[db].default_path 为空")
            else:
                try:
                    expanded = str(Path(raw).expanduser())
                except RuntimeError as exc:
                    problems.append(f"[db].default_path 不可解析（~ 展开失败：{exc}）：{raw!r}")
                else:
                    if "~" in expanded:
                        problems.append(f"[db].default_path 不可解析（~ 展开失败）：{raw!r}")

    chain = doc.get("chain")
    if not isinstance(chain, dict):
        problems.append("缺 [chain] 段")
    else:
        missing = [k for k in REQUIRED_CHAIN_KEYS if k not in chain]
        extra = sorted(set(chain) - set(REQUIRED_CHAIN_KEYS))
        if missing:
            problems.append(f"[chain] 缺键 {missing}")
        if extra:
            problems.append(f"[chain] 多键 {extra}（键闭集）")
        if "genesis" in chain and not str(chain["genesis"]).strip():
            problems.append("[chain].genesis 为空")
        if "algorithm" in chain and str(chain["algorithm"]) not in ALGORITHMS:
            problems.append(f"[chain].algorithm 越闭集 {list(ALGORITHMS)}：{chain['algorithm']!r}")

    streams = doc.get("streams")
    if not isinstance(streams, dict) or not streams:
        problems.append("缺 [streams] 段（或为空）")
    else:
        for name, spec in sorted(streams.items()):
            if not isinstance(spec, dict):
                problems.append(f"[streams].{name} 不是表")
                continue
            missing = [k for k in REQUIRED_STREAM_KEYS if k not in spec]
            extra = sorted(set(spec) - set(REQUIRED_STREAM_KEYS))
            if missing:
                problems.append(f"[streams].{name} 缺键 {missing}")
            if extra:
                problems.append(f"[streams].{name} 多键 {extra}（键闭集）")
            if "legacy_path" in spec:
                rel = str(spec["legacy_path"])
                if not rel.strip():
                    problems.append(f"[streams].{name}.legacy_path 为空")
                elif not _resolve_legacy(rel).is_file():
                    problems.append(f"[streams].{name}.legacy_path 不可解析（不在盘）：{rel!r}")
    return problems


def load_policy(path=None) -> dict:
    """装载政策件并即验；不合即抛 LedgerError（fail-closed，不返回半份政策）。

    path=None ＝读仓内默认件 core/law/ledger-policy.toml；给路径则读该件（测试与多库场景）。
    """
    p = Path(path) if path is not None else POLICY_PATH
    p = p if p.is_absolute() else (Path.cwd() / p)
    try:
        st = p.stat()
    except OSError as exc:
        raise LedgerError(f"政策件缺件：{p}（{exc}）") from exc
    key = str(p)
    hit = _POLICY_CACHE.get(key)
    if hit is not None and hit[0] == st.st_mtime and hit[1] == st.st_size:
        return hit[2]
    doc = _read_policy_doc(p)
    problems = _policy_problems(doc)
    if problems:
        raise LedgerError("政策件装载红（fail-closed）：" + "；".join(problems))
    _POLICY_CACHE[key] = (st.st_mtime, st.st_size, doc)
    return doc


# ── 连接与建库 ────────────────────────────────────────────────────────────
def resolve_db_path(policy: dict, db_path=None) -> Path:
    """库路解析：显式路径 ＞ 环境变量（[db].path_env）＞ 政策缺省路径。"""
    if db_path is not None:
        return Path(db_path).expanduser()
    env_name = str(policy["db"]["path_env"])
    env_val = os.environ.get(env_name, "").strip()
    if env_val:
        return Path(env_val).expanduser()
    return Path(str(policy["db"]["default_path"])).expanduser()


def _is_locked_error(exc: BaseException) -> bool:
    """库锁竞态的唯一识别口径：OperationalError 且消息含 database is locked。"""
    return (isinstance(exc, sqlite3.OperationalError)
            and "database is locked" in str(exc).lower())


def _setup_connection(conn: sqlite3.Connection, db_cfg: dict) -> None:
    """开库参数设置：先 busy_timeout（让后续锁等待走 busy 处理器），再 journal_mode／synchronous。

    两进程同时打开新库设 PRAGMA 会撞 database is locked（SQLite 在日志模式切换时可能绕过
    busy 处理器直接返回 SQLITE_BUSY）——对锁竞态做有界重试：次数与间隔现读政策件 [db]
    （setup_retry_attempts／setup_retry_backoff_ms，老政策件缺省时用代码缺省值）。
    重试耗尽仍 fail-closed；journal_mode 未达政策值即拒（不吞、不静默降级）。
    """
    busy_ms = max(0, int(db_cfg["busy_timeout_ms"]))
    mode = str(db_cfg["journal_mode"])
    attempts = max(1, int(db_cfg.get("setup_retry_attempts", DEFAULT_SETUP_RETRY_ATTEMPTS)))
    backoff_ms = max(0, int(db_cfg.get("setup_retry_backoff_ms", DEFAULT_SETUP_RETRY_BACKOFF_MS)))
    last_exc: sqlite3.OperationalError | None = None
    for attempt in range(1, attempts + 1):
        try:
            conn.execute(f"PRAGMA busy_timeout={busy_ms}")
            got = conn.execute(f"PRAGMA journal_mode={mode}").fetchone()
            got_mode = "" if got is None else str(got[0]).lower()
            if got_mode != mode.lower():
                raise LedgerError(
                    f"journal_mode 未达政策值（拒绝静默降级）：{got_mode!r}（期望 {mode!r}）")
            conn.execute("PRAGMA synchronous=FULL")
            return
        except sqlite3.OperationalError as exc:
            if not _is_locked_error(exc):
                raise
            last_exc = exc
            if attempt >= attempts:
                break
            time.sleep(backoff_ms / 1000.0)
    raise LedgerError(
        f"库参数设置失败（database-is-locked 重试 {attempts} 次耗尽）：{last_exc}") from last_exc


def connect(db_path=None, policy: dict | None = None) -> sqlite3.Connection:
    """开库：手动事务（isolation_level=None）、WAL、busy_timeout——并发写入靠写锁排队。"""
    pol = policy if policy is not None else load_policy()
    path = resolve_db_path(pol, db_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise LedgerError(f"库目录不可建：{path.parent}（{exc}）") from exc
    timeout = max(0, int(pol["db"]["busy_timeout_ms"])) / 1000.0
    try:
        conn = sqlite3.connect(str(path), timeout=timeout, isolation_level=None)
    except sqlite3.Error as exc:
        raise LedgerError(f"开库失败：{path}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    try:
        _setup_connection(conn, pol["db"])
    except LedgerError:
        conn.close()
        raise
    except sqlite3.Error as exc:
        conn.close()
        raise LedgerError(f"库参数设置失败：{exc}") from exc
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """建表＋只追加触发器＋部分唯一索引（同 stream 同 dedup_key 唯一，NULL 可多行）。"""
    try:
        conn.executescript(TABLE_DDL)
    except sqlite3.Error as exc:
        raise LedgerError(f"建库失败：{exc}") from exc


# ── 写入（事务内取上一行、算链、插行、提交） ───────────────────────────────
def _row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    d["payload"] = json.loads(d["payload"])
    return d


def append_event(conn: sqlite3.Connection, stream: str, kind: str, entity_key: str,
                 payload, *, ts: str | None = None, origin: str = "live",
                 dedup_key: str | None = None, legacy_line: int | None = None,
                 policy: dict | None = None) -> dict:
    """追加一行事件（只追加、幂等）。

    幂等口径：同 (stream, dedup_key) 第二次追加＝返回已有行，行数不变；dedup_key=None 时
    不参与判重（门禁账同 commit 可多行）。写入在 BEGIN IMMEDIATE 事务内完成：取同流上一行
    的 hash → 算链 → 插行 → 提交；并发写入靠写锁排队（busy_timeout 等待）。
    """
    pol = policy if policy is not None else load_policy()
    if not str(stream).strip():
        raise LedgerError("流名不可为空")
    if not str(kind).strip():
        raise LedgerError("事件型不可为空")
    payload_text = canonical_json(payload)
    ts_text = str(ts) if ts is not None else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    origin_text = str(origin)
    algorithm = str(pol["chain"]["algorithm"])
    genesis = str(pol["chain"]["genesis"])
    entity_text = "" if entity_key is None else str(entity_key)

    conn.execute("BEGIN IMMEDIATE")
    try:
        if dedup_key is not None:
            existing = conn.execute(
                "SELECT * FROM events WHERE stream=? AND dedup_key=? LIMIT 1",
                (str(stream), str(dedup_key))).fetchone()
            if existing is not None:
                conn.execute("COMMIT")
                return _row_to_dict(existing)
        prev_row = conn.execute(
            "SELECT hash FROM events WHERE stream=? ORDER BY seq DESC LIMIT 1",
            (str(stream),)).fetchone()
        prev_hash = str(prev_row["hash"]) if prev_row is not None else genesis
        row = {
            "stream": str(stream), "kind": str(kind), "entity_key": entity_text,
            "payload": payload_text, "ts": ts_text, "origin": origin_text,
            "legacy_line": legacy_line,
        }
        digest = compute_hash(prev_hash, row, algorithm)
        cur = conn.execute(
            "INSERT INTO events (ts, stream, kind, entity_key, payload, prev_hash, hash,"
            " origin, legacy_line, dedup_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (ts_text, str(stream), str(kind), entity_text, payload_text, prev_hash, digest,
             origin_text, legacy_line, None if dedup_key is None else str(dedup_key)))
        inserted_seq = int(cur.lastrowid)
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        raise
    except sqlite3.Error as exc:
        conn.execute("ROLLBACK")
        raise LedgerError(f"追加失败：{exc}") from exc
    except Exception:
        conn.execute("ROLLBACK")
        raise
    last = conn.execute(
        "SELECT * FROM events WHERE seq=?", (inserted_seq,)).fetchone()
    return _row_to_dict(last)


# ── 读面 ──────────────────────────────────────────────────────────────────
def _raw_rows(conn: sqlite3.Connection, stream: str | None = None) -> list[sqlite3.Row]:
    if stream is None:
        return conn.execute("SELECT * FROM events ORDER BY seq ASC").fetchall()
    return conn.execute("SELECT * FROM events WHERE stream=? ORDER BY seq ASC",
                        (str(stream),)).fetchall()


def iter_events(conn: sqlite3.Connection, stream: str | None = None):
    """按 seq 升序遍历事件（payload 已解析成对象）；stream=None ＝全流。"""
    for row in _raw_rows(conn, stream):
        yield _row_to_dict(row)


def count_events(conn: sqlite3.Connection, stream: str | None = None) -> int:
    """行数（stream=None ＝全库）。"""
    if stream is None:
        return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
    return int(conn.execute("SELECT COUNT(*) FROM events WHERE stream=?",
                             (str(stream),)).fetchone()[0])


def verify_chain(conn: sqlite3.Connection, stream: str,
                 policy: dict | None = None) -> list[str]:
    """验同流哈希链——返回红单（空＝过）。链断／hash 对不上／首行链头不对＝红。"""
    pol = policy if policy is not None else load_policy()
    algorithm = str(pol["chain"]["algorithm"])
    genesis = str(pol["chain"]["genesis"])
    problems: list[str] = []
    prev = genesis
    rows = _raw_rows(conn, stream)
    for i, row in enumerate(rows, start=1):
        if str(row["prev_hash"]) != prev:
            problems.append(
                f"第 {i} 行 prev 链断（期望 {prev[:12]}…，实得 {str(row['prev_hash'])[:12]}…）")
        expect = compute_hash(str(row["prev_hash"]), {
            "stream": str(row["stream"]), "kind": str(row["kind"]),
            "entity_key": str(row["entity_key"]), "payload": str(row["payload"]),
            "ts": str(row["ts"]), "origin": str(row["origin"]),
            "legacy_line": row["legacy_line"]}, algorithm)
        if str(row["hash"]) != expect:
            problems.append(f"第 {i} 行 hash 对不上（账本被改过）")
        prev = str(row["hash"])
    return problems


# ── 旧账导入（坏行拒载，不静默跳过） ─────────────────────────────────────
def import_legacy(conn: sqlite3.Connection, stream: str, path,
                  policy: dict | None = None) -> dict:
    """把旧账文件逐行导入同流：行序即 legacy_line（从 1 起），origin="legacy"。

    两段式：先全量解析（任一行坏即拒载，一行不落），再逐行入链（幂等：同流同 legacy 行号
    已有行则返回该行，不重复落）。
    """
    pol = policy if policy is not None else load_policy()
    streams = pol.get("streams", {})
    if stream not in streams:
        raise LedgerError(f"流未在政策件声明：{stream!r}（已声明：{sorted(streams)}）")
    spec = streams[stream]
    src = Path(path)
    if not src.is_file():
        raise LedgerError(f"旧账文件缺件：{src}")
    try:
        lines = src.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise LedgerError(f"旧账文件不可读：{src}（{exc}）") from exc

    parsed: list[tuple[int, dict]] = []
    for i, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LedgerError(f"旧账第 {i} 行不是 JSON（拒载，不静默跳过）：{exc}") from exc
        if not isinstance(obj, dict):
            raise LedgerError(f"旧账第 {i} 行不是 JSON 对象（拒载，不静默跳过）")
        parsed.append((i, obj))

    kind_key = str(spec.get("kind_key", ""))
    entity_key = str(spec.get("entity_key", ""))
    default_kind = str(spec.get("default_kind", ""))
    imported = 0
    reused = 0
    for line_no, obj in parsed:
        kind = str(obj.get(kind_key)) if kind_key and obj.get(kind_key) else default_kind
        entity = str(obj.get(entity_key, "")) if entity_key else ""
        ts = str(obj.get("ts", "") or "")
        row = append_event(conn, stream, kind, entity, obj, ts=ts, origin="legacy",
                           dedup_key=f"legacy:{stream}:{line_no}", legacy_line=line_no,
                           policy=pol)
        if row.get("legacy_line") == line_no and row.get("origin") == "legacy":
            imported += 1
        else:
            reused += 1
    return {"stream": stream, "file": str(src), "lines": len(parsed),
            "imported": imported, "reused": reused,
            "total": count_events(conn, stream)}


# ── CLI（init／import／verify；导出面在 S5 再议） ─────────────────────────
def _db_arg(argv: list[str]) -> tuple[list[str], str | None]:
    db_path = None
    rest: list[str] = []
    i = 0
    while i < len(argv):
        if argv[i] == "--db":
            if i + 1 >= len(argv):
                raise LedgerError("--db 缺参数")
            db_path = argv[i + 1]
            i += 2
            continue
        rest.append(argv[i])
        i += 1
    return rest, db_path


def _flag(argv: list[str], name: str) -> str:
    key = name if name.startswith("-") else "--" + name
    if key not in argv:
        raise LedgerError(f"缺参数 {key}")
    i = argv.index(key)
    if i + 1 >= len(argv):
        raise LedgerError(f"{key} 缺值")
    return argv[i + 1]


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    cmd = argv[0]
    rest, db_path = _db_arg(argv[1:])
    try:
        policy = load_policy()
        conn = connect(db_path, policy)
        try:
            init_db(conn)
            if cmd == "init":
                info = {"db": str(resolve_db_path(policy, db_path)),
                        "journal_mode": policy["db"]["journal_mode"],
                        "busy_timeout_ms": policy["db"]["busy_timeout_ms"],
                        "streams": sorted(policy["streams"]),
                        "events": count_events(conn)}
                print(canonical_json(info))
                return 0
            if cmd == "import":
                stream = _flag(rest, "stream")
                src = _flag(rest, "file")
                out = import_legacy(conn, stream, src, policy)
                print(canonical_json(out))
                return 0
            if cmd == "verify":
                stream = _flag(rest, "stream")
                problems = verify_chain(conn, stream, policy)
                if problems:
                    print(canonical_json({"stream": stream, "ok": False, "problems": problems}))
                    return 1
                print(canonical_json({"stream": stream, "ok": True,
                                      "events": count_events(conn, stream), "problems": []}))
                return 0
            print(f"不认得子命令 {cmd!r}（本批只做 init／import／verify；导出面在 S5 再议）")
            return 2
        finally:
            conn.close()
    except LedgerError as exc:
        print(canonical_json({"ok": False, "error": str(exc)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
