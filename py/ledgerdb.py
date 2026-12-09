#!/usr/bin/env python3
"""台账 SQLite 底座（ledgerdb）——事务只追加＋哈希链＋旧账导入对表；S1 基建批，不切读者。

用法：
    python3 py/ledgerdb.py init [--db <路径>]
    python3 py/ledgerdb.py import --stream <流> --file <旧账文件> [--db <路径>]
    python3 py/ledgerdb.py verify --stream <流> [--db <路径>]
    python3 py/ledgerdb.py events [--stream <流>] [--db <路径>]     # 读面：列事件行
    python3 py/ledgerdb.py append --stream <流> --kind <型> --entity <键>
                             --payload <json> [--ts <时戳>] [--db <路径>]  # 写面：追一行
    python3 py/ledgerdb.py policy                                # 读面：现读政策件

判据住 core/law/ledger-policy.toml（数据件），本件只求值——代码零私设规则：
库路、链头、哈希算法、流清单、旧账字段映射全部现读政策件，改判据走数据件不走改码。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」＋「台账进 sqlite，用数据库排队
事务来管理」→ RUL ledger-sqlite-s1（施工微批 S1）→ 本件 → runtime/tests/test_ledgerdb.py。

本批边界（S1）：只交付库与对表物证，不切任何读者——gate/lease/taskbook/signoff 的现有读写
一行不改（读者切换在 S2，导出面在 S5）。旧账文件只作导入源与只读史，原件一字不改。

对外接口：
    load_policy(path=None) -> dict              # 装载即验；缺段／缺键／路径不可解析＝拒载
    connect(db_path=None, policy=None) -> sqlite3.Connection
    init_db(conn)                               # 事务内建表／升级／只追加触发器／状态表
    append_event(conn, stream, kind, entity_key, payload, *, ts=None,
                 origin="live", dedup_key=None, legacy_line=None,
                 policy=None, include_generation=False) -> dict  # 幂等追加
    iter_events(conn, stream=None, include_generation=False) -> Iterator[dict]
                                               # 按 seq 升序；缺省保持旧行形
    event_uid(row) -> str                       # 派生身份 g<代次>:s<序号>
    recover_generation(conn, generation, seq_floor) -> dict  # 恢复 finalize（幂等）
    import_archive(conn, path, policy=None) -> dict          # 档案重建，保留 seq／代次
    verify_chain(conn, stream, policy=None) -> list[str]  # 红单（空＝过）
    import_legacy(conn, stream, path, policy=None) -> dict # 旧账整批导入，坏行拒载

失败语义（fail-closed）：政策件不合／旧账坏行／链断／触发器被绕过留下的洞——一律抛
LedgerError 或返回红单，绝不返回空结果冒充成功。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import sys
import time
import tomllib
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

from ledgerdb_backup_guard import authorized_backup

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
POLICY_PATH = PATHS.join("core_law", "ledger-policy.toml")

REQUIRED_DB_KEYS = ("path_env", "default_path", "journal_mode", "busy_timeout_ms")
# 开库参数设置的重试键：可选（老政策件缺省时用代码缺省值），在册政策件显式声明。
OPTIONAL_DB_KEYS = ("setup_retry_attempts", "setup_retry_backoff_ms")
DEFAULT_SETUP_RETRY_ATTEMPTS = 10
DEFAULT_SETUP_RETRY_BACKOFF_MS = 50
REQUIRED_CHAIN_KEYS = ("genesis", "algorithm")
REQUIRED_STREAM_KEYS = ("legacy_path", "kind_key", "default_kind", "entity_key")
JOURNAL_MODES = ("wal", "delete", "truncate", "persist", "memory", "off")
ALGORITHMS = ("sha256",)
LEDGER_SCHEMA_VERSION = 2
EVENT_COLUMNS = (
    "seq", "ts", "stream", "kind", "entity_key", "payload", "prev_hash", "hash",
    "origin", "legacy_line", "dedup_key",
)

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
    dedup_key   TEXT,
    recovery_generation INTEGER NOT NULL DEFAULT 0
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
CREATE TABLE IF NOT EXISTS ledger_state (
    id             INTEGER PRIMARY KEY,
    current_generation INTEGER NOT NULL,
    seq_high_water INTEGER NOT NULL,
    schema_version INTEGER NOT NULL
);
"""

_POLICY_CACHE: dict[str, tuple[float, int, dict]] = {}


class LedgerError(RuntimeError):
    """台账底座失败关闭（fail-closed）——判据不合即拒，不猜、不兜底、不静默降级。"""


_WRITE_FENCE_MESSAGE = "生产库红停未授权写"
_WRITE_AUTHORIZATION_ENV = "SIH_LEDGER_WRITE_AUTHORIZED"
_SQLITE_WRITE_ACTIONS = frozenset({
    sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
    sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_INDEX, sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_CREATE_VTABLE,
    sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_INDEX, sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_DROP_VIEW, sqlite3.SQLITE_DROP_VTABLE,
    sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_REINDEX, sqlite3.SQLITE_ANALYZE,
    sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH,
})
_SQLITE_WRITE_PRAGMAS = frozenset({
    "application_id", "auto_vacuum", "cache_size", "encoding", "foreign_keys",
    "incremental_vacuum", "journal_mode", "legacy_file_format", "locking_mode",
    "mmap_size", "optimize", "page_size", "query_only", "recursive_triggers",
    "schema_version", "synchronous", "temp_store", "threads", "user_version",
    "wal_checkpoint",
})


def _write_authorized() -> bool:
    return os.environ.get(_WRITE_AUTHORIZATION_ENV) == "1"


def _authorize_default_db_write(action, arg1, arg2, database, source) -> int:
    """缺省库每次写操作现查授权；撤销后已开连接也不能落写。"""
    if _write_authorized():
        return sqlite3.SQLITE_OK
    enabling_query_only = (action == sqlite3.SQLITE_PRAGMA
                           and str(arg1).lower() == "query_only"
                           and arg2 is not None and str(arg2).upper() == "ON")
    write_pragma = (action == sqlite3.SQLITE_PRAGMA and arg2 is not None
                    and str(arg1).lower() in _SQLITE_WRITE_PRAGMAS
                    and not enabling_query_only)
    # COMMIT／END 与外层 SAVEPOINT 的 RELEASE 都会把已排队写入落盘；撤销后必须再核。
    # ROLLBACK 始终放行，供拒绝提交后清理事务，不能把库留在半开事务状态。
    transaction = action == sqlite3.SQLITE_TRANSACTION
    releasing_savepoint = (action == sqlite3.SQLITE_SAVEPOINT
                           and str(arg1).upper() == "RELEASE")
    commits_pending_write = (transaction and str(arg1).upper() in ("COMMIT", "END"))
    if ((action in _SQLITE_WRITE_ACTIONS or write_pragma or commits_pending_write
         or releasing_savepoint) and not _write_authorized()):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


class _LedgerConnection(sqlite3.Connection):
    """缺省库红停连接：SQLite 层动态拒写，Python 面把只读／未授权错误统一成 LedgerError。"""

    _sih_ledger_write_fenced = False
    _sih_ledger_write_authorization_required = False

    def _maybe_raise_write_fence(self, exc: sqlite3.Error) -> None:
        text = str(exc).lower().replace("-", "")
        authorization_missing = (self._sih_ledger_write_authorization_required
                                 and not _write_authorized())
        if (self._sih_ledger_write_fenced or authorization_missing) and (
                "readonly" in text or "not authorized" in text):
            raise LedgerError(f"{_WRITE_FENCE_MESSAGE}：缺 {_WRITE_AUTHORIZATION_ENV}=1") from exc

    def _rollback_after_fence(self) -> None:
        """绕过本次拒写 authorizer 回滚已排队写；ROLLBACK 本身不落数据。"""
        if self.in_transaction:
            super().execute("ROLLBACK")

    def _fence_error(self, exc: sqlite3.Error) -> LedgerError | None:
        try:
            self._maybe_raise_write_fence(exc)
        except LedgerError as fence_exc:
            self._rollback_after_fence()
            return fence_exc
        return None

    def backup(self, target, pages=-1, progress=None, name="main", sleep=0.250):
        return _backup_with_write_fence(self, target, pages=pages, progress=progress,
                                        name=name, sleep=sleep)

    def execute(self, sql, parameters=()):
        try:
            return super().execute(sql, parameters)
        except sqlite3.Error as exc:
            fence_exc = self._fence_error(exc)
            if fence_exc is not None:
                raise fence_exc from exc
            raise

    def executemany(self, sql, parameters):
        try:
            return super().executemany(sql, parameters)
        except sqlite3.Error as exc:
            fence_exc = self._fence_error(exc)
            if fence_exc is not None:
                raise fence_exc from exc
            raise

    def executescript(self, sql_script):
        # sqlite3.executescript 在待执行脚本前会隐式 COMMIT；不能等脚本内授权才检查。
        if self.in_transaction and _requires_write_authorization(self) and not _write_authorized():
            self._rollback_after_fence()
            raise LedgerError(f"{_WRITE_FENCE_MESSAGE}：缺 {_WRITE_AUTHORIZATION_ENV}=1")
        try:
            return super().executescript(sql_script)
        except sqlite3.Error as exc:
            fence_exc = self._fence_error(exc)
            if fence_exc is not None:
                raise fence_exc from exc
            raise



# backup 可由任意普通 sqlite3.Connection 发起，目标才是落写方；仅包装缺省连接会漏掉
# 「普通源 → 缺省目标」。sqlite3.Connection 类型不可改，故在本模块导入起给 connect 注入
# 包装工厂：此后新建的普通连接与缺省连接都经 backup 入口，仍按目标身份动态核授权。
_NATIVE_CONNECTION_BACKUP = sqlite3.Connection.backup
_NATIVE_CONNECT = sqlite3.connect

_BACKUP_PATH_ERROR = "backup 目标路径不安全"


def _backup_target_path(target) -> str:
    """取 backup 真正落写的 main 库路径；内存库／临时库的文件名为空。"""
    recorded = getattr(target, "_sih_ledger_database_path", None)
    if recorded is not None:
        return recorded
    # 导入本模块前已建立的连接没有记录项，退回 SQLite 自报路径。
    try:
        rows = target.execute("PRAGMA database_list").fetchall()
    except LedgerError:
        raise
    except Exception as exc:
        raise LedgerError(f"{_BACKUP_PATH_ERROR}：目标数据库路径不可判定（{exc}）") from exc
    for row in rows:
        if len(row) >= 3 and row[1] == "main":
            filename = row[2]
            if filename is None:
                return ""
            if not isinstance(filename, str):
                raise LedgerError(f"{_BACKUP_PATH_ERROR}：目标数据库路径不是文本")
            return filename
    raise LedgerError(f"{_BACKUP_PATH_ERROR}：目标缺 main 数据库项")


def _validate_backup_target_path(path) -> None:
    """拒绝经符号链接或非普通文件落写的 backup 目标。

    父目录逐级以 ``O_DIRECTORY｜O_NOFOLLOW`` 打开，目标用 ``lstat`` 取类型；
    因此路径中的任一层符号链接都不会被跟随。目标不存在时只要求其父目录是
    真实普通目录，本函数不创建目标。``:memory:`` 与 SQLite 临时库保持原生语义。
    """
    raw = os.fspath(path)
    if not isinstance(raw, str):
        raise LedgerError(f"{_BACKUP_PATH_ERROR}：目标数据库路径不是文本")
    if raw in ("", ":memory:") or raw.startswith("file::memory:"):
        return
    if "\x00" in raw:
        raise LedgerError(f"{_BACKUP_PATH_ERROR}：目标数据库路径含 NUL")

    directory_flag = getattr(os, "O_DIRECTORY", 0)
    nofollow_flag = getattr(os, "O_NOFOLLOW", 0)
    if not directory_flag or not nofollow_flag:
        raise LedgerError(f"{_BACKUP_PATH_ERROR}：当前平台不支持安全目录遍历")
    flags = os.O_RDONLY | directory_flag | nofollow_flag

    raw_parts = raw.split(os.path.sep)
    if raw_parts[-1] in ("", ".", ".."):
        raise LedgerError(f"{_BACKUP_PATH_ERROR}：{raw}（目标不是普通文件路径）")
    parts = [part for part in raw_parts if part not in ("", ".")]
    if not parts:
        raise LedgerError(f"{_BACKUP_PATH_ERROR}：{raw}（目标不是普通文件路径）")

    try:
        if os.path.isabs(raw):
            dir_fd = os.open(os.path.sep, flags)
        else:
            dir_fd = os.open(".", flags)
    except OSError as exc:
        raise LedgerError(f"{_BACKUP_PATH_ERROR}：{raw}（{exc}）") from exc

    try:
        for part in parts[:-1]:
            try:
                next_fd = os.open(part, flags, dir_fd=dir_fd)
            except OSError as exc:
                raise LedgerError(
                    f"{_BACKUP_PATH_ERROR}：{raw}（父目录不是真实普通目录：{exc}）"
                ) from exc
            os.close(dir_fd)
            dir_fd = next_fd

        try:
            target_stat = os.stat(parts[-1], dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            # 调用方已持有目标连接；此处只核“将来创建”的父目录，不代 SQLite 建文件。
            return
        except OSError as exc:
            raise LedgerError(f"{_BACKUP_PATH_ERROR}：{raw}（{exc}）") from exc

        if stat.S_ISLNK(target_stat.st_mode):
            raise LedgerError(f"{_BACKUP_PATH_ERROR}：{raw}（目标是符号链接）")
        if not stat.S_ISREG(target_stat.st_mode):
            raise LedgerError(f"{_BACKUP_PATH_ERROR}：{raw}（目标不是普通文件）")
    finally:
        os.close(dir_fd)


def _backup_with_write_fence(self, target, pages=-1, progress=None, name="main", sleep=0.250):
    _require_writable(target)
    _validate_backup_target_path(_backup_target_path(target))
    return authorized_backup(
        self, target,
        is_default_target=_requires_write_authorization(target),
        pages=pages, progress=progress, name=name, sleep=sleep,
    )


_BACKUP_FACTORY_WRAPPERS: dict[type, type] = {}


def _connect_database_path(args, kwargs) -> str | None:
    """取出 SQLite 实际要打开的目标；URI 只按 SQLite 的 uri=True 语义解释。"""
    if not args:
        return None
    database = args[0]
    if not isinstance(database, (str, os.PathLike)):
        return None
    database = os.fspath(database)
    if not kwargs.get("uri", False) or not database.startswith("file:"):
        return database
    parsed = urlsplit(database)
    path = unquote(parsed.path)
    if parsed.netloc and parsed.netloc.lower() != "localhost":
        # SQLite 不接受非本机 authority；保持原样交给原生工厂报错。
        return database
    return path


def _is_policy_default_path(database: str | None) -> bool:
    if database is None or database == ":memory:" or database.startswith("file::memory:"):
        return False
    path = Path(database).expanduser()
    # 普通 connect 没有 policy 参数：现读仓内缺省件，并纳入本进程已装载的政策件，
    # 使隔离考题／显式政策调用与 ledgerdb.connect 使用同一缺省库同一性口径。
    policies = [load_policy(), *(hit[2] for hit in tuple(_POLICY_CACHE.values()))]
    try:
        target = _canonical_db_path(path)
        return any(target == _canonical_db_path(Path(str(pol["db"]["default_path"])))
                   for pol in policies)
    except (OSError, RuntimeError) as exc:
        raise LedgerError(f"库路径不可解析：{database}（{exc}）") from exc


def _recorded_database_path(database: str | None) -> str | None:
    """保留建连时的词法绝对路径，避免 SQLite 自报路径把符号链接洗白。"""
    if database is None or not isinstance(database, str):
        return database
    if database in ("", ":memory:") or database.startswith("file::memory:"):
        return database
    return database if os.path.isabs(database) else os.path.join(os.getcwd(), database)


def _connect_with_backup_fence(*args, **kwargs):
    factory = kwargs.get("factory")
    if factory is None or factory is sqlite3.Connection:
        kwargs["factory"] = _LedgerConnection
    elif isinstance(factory, type) and issubclass(factory, sqlite3.Connection):
        if not issubclass(factory, _LedgerConnection):
            wrapped = _BACKUP_FACTORY_WRAPPERS.get(factory)
            if wrapped is None:
                wrapped = type(f"{factory.__name__}BackupFence", (factory,),
                               {"backup": _LedgerConnection.backup})
                _BACKUP_FACTORY_WRAPPERS[factory] = wrapped
            kwargs["factory"] = wrapped
    database_path = _connect_database_path(args, kwargs)
    requires_authorization = _is_policy_default_path(database_path)
    conn = _NATIVE_CONNECT(*args, **kwargs)
    conn._sih_ledger_database_path = _recorded_database_path(database_path)
    if requires_authorization:
        try:
            conn._sih_ledger_write_authorization_required = True
            conn.set_authorizer(_authorize_default_db_write)
        except Exception:
            conn.close()
            raise
    return conn


sqlite3.connect = _connect_with_backup_fence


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
    return p if p.is_absolute() else PATHS.root / p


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


def _canonical_db_path(path: Path) -> Path:
    """库路同一性口径：展开 ~、相对路径转绝对，并解析软链接。"""
    return Path(path).expanduser().resolve()


def _is_write_fenced(conn: sqlite3.Connection) -> bool:
    return bool(getattr(conn, "_sih_ledger_write_fenced", False))


def _requires_write_authorization(conn: sqlite3.Connection) -> bool:
    return bool(getattr(conn, "_sih_ledger_write_authorization_required", False))


def _require_writable(conn: sqlite3.Connection) -> None:
    if _is_write_fenced(conn) or (_requires_write_authorization(conn) and not _write_authorized()):
        raise LedgerError(f"{_WRITE_FENCE_MESSAGE}：缺 {_WRITE_AUTHORIZATION_ENV}=1")


def _reject_retired_db(conn: sqlite3.Connection, policy: dict) -> None:
    """退役库不许写（R97.6）：旧库旁有 `<db>.retired` 标记 ⇒ 落行红停。

    标记路径口径与 page_ledger.read.retire_marker_path 同源（旁挂 `<db>.retired`），
    但**本件不导入 page_ledger**（旧底座不硬依赖页账包）——口径只此一份字符串常量，
    两处各自以同名字面写死（跨包零 import 是本仓家法：两处真相须同形，见配对护栏口径）。
    标记坏 JSON 不算退役（fail-closed 不猜：只认 `retired: true`）。

    查的是**连接实际所在的库**（连接记着它开在哪个文件），不是政策件解析出的缺省库路
    ——否则副本库上的写会拿缺省库（或环境旗指的库）的标记判，判错对象。
    """
    db_path = getattr(conn, "_sih_ledger_db_path", None)
    if db_path is None:
        db_path = resolve_db_path(policy, None)
    marker = Path(str(db_path) + ".retired")
    if not marker.is_file():
        return
    try:
        detail = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(detail, dict) and detail.get("retired") is True:
        raise LedgerError(
            f"旧库已退役（{marker} 在场）——不许再往它落行（旧库只作只读档案）")


def _is_locked_error(exc: BaseException) -> bool:
    """库锁竞态的唯一识别口径：OperationalError 且消息含 database is locked。"""
    return (isinstance(exc, sqlite3.OperationalError)
            and "database is locked" in str(exc).lower())


def _setup_connection(conn: sqlite3.Connection, db_cfg: dict, *, read_only: bool = False) -> None:
    """开库参数设置：先 busy_timeout（让后续锁等待走 busy 处理器），再 journal_mode／synchronous。

    两进程同时打开新库设 PRAGMA 会撞 database is locked（SQLite 在日志模式切换时可能绕过
    busy 处理器直接返回 SQLITE_BUSY）——对锁竞态做有界重试：次数与间隔现读政策件 [db]
    （setup_retry_attempts／setup_retry_backoff_ms，老政策件缺省时用代码缺省值）。
    重试耗尽仍 fail-closed；journal_mode 未达政策值即拒（不吞、不静默降级）。
    """
    busy_ms = max(0, int(db_cfg["busy_timeout_ms"]))
    if read_only:
        # mode=ro 上不能切 journal_mode；只设连接级参数，读路不因写侧设置失败。
        conn.execute(f"PRAGMA busy_timeout={busy_ms}")
        conn.execute("PRAGMA query_only=ON")
        return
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


_READ_ONLY_PATH_ERROR = "只读库路径不安全"
_WRITABLE_PATH_ERROR = "可写库路径不安全"


@contextmanager
def _writable_db_input(path: Path):
    """安全持有可写库的真实父目录，并在连接前后复核同一普通文件。

    父目录逐级以 ``O_DIRECTORY｜O_NOFOLLOW`` 打开；缺失目录只在这条逐级路径上
    创建，任一层符号链接、非目录或不可判定即拒绝。目标用 ``lstat`` 取类型，
    只允许普通文件；不存在时只允许在真实普通目录下建新库。连接后再次核对
    目标类型与 inode，防止检查／开库之间把目标换成别名或特殊文件。
    ``:memory:`` 保持 SQLite 原生语义。
    """
    display = Path(path).expanduser()
    raw = os.fspath(display)
    if raw == ":memory:":
        yield raw, lambda: None
        return
    if "\x00" in raw:
        raise LedgerError(f"{_WRITABLE_PATH_ERROR}：{display}（路径含 NUL）")
    try:
        # 不做 abspath 的 ``..`` 折叠：``link/../db`` 必须先逐级 no-follow
        # 走完，避免校验路径与 SQLite 实际路径不是同一个。
        absolute = display if display.is_absolute() else Path.cwd() / display
    except (OSError, RuntimeError) as exc:
        raise LedgerError(
            f"{_WRITABLE_PATH_ERROR}：{display}（路径不可判定：{exc}）") from exc
    if absolute.name in ("", ".", ".."):
        raise LedgerError(f"{_WRITABLE_PATH_ERROR}：{display}（目标不是普通文件路径）")
    if not getattr(os, "O_DIRECTORY", 0) or not getattr(os, "O_NOFOLLOW", 0):
        raise LedgerError(f"{_WRITABLE_PATH_ERROR}：当前平台不支持安全目录遍历")

    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    dir_fd = -1
    try:
        try:
            dir_fd = os.open(absolute.anchor, dir_flags)
        except OSError as exc:
            raise LedgerError(
                f"{_WRITABLE_PATH_ERROR}：{display}（根目录不可安全打开：{exc}）") from exc
        for part in absolute.parent.parts[1:]:
            if part in ("", "."):
                continue
            try:
                next_fd = os.open(part, dir_flags, dir_fd=dir_fd)
            except FileNotFoundError:
                try:
                    os.mkdir(part, dir_fd=dir_fd)
                except FileExistsError:
                    # 与另一创建者竞态时仍以随后的 no-follow 打开结果为准。
                    pass
                except OSError as exc:
                    raise LedgerError(
                        f"库目录不可建：{display}（{exc}）") from exc
                try:
                    next_fd = os.open(part, dir_flags, dir_fd=dir_fd)
                except OSError as exc:
                    raise LedgerError(
                        f"{_WRITABLE_PATH_ERROR}：{display}"
                        f"（父目录含符号链接或不是真实目录：{exc}）") from exc
            except OSError as exc:
                raise LedgerError(
                    f"{_WRITABLE_PATH_ERROR}：{display}"
                    f"（父目录含符号链接或不是真实目录：{exc}）") from exc
            os.close(dir_fd)
            dir_fd = next_fd

        try:
            before = os.stat(absolute.name, dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError:
            before = None
        except OSError as exc:
            raise LedgerError(f"{_WRITABLE_PATH_ERROR}：{display}（{exc}）") from exc
        if before is not None:
            if stat.S_ISLNK(before.st_mode):
                raise LedgerError(f"{_WRITABLE_PATH_ERROR}：{display}（目标是符号链接）")
            if not stat.S_ISREG(before.st_mode):
                raise LedgerError(f"{_WRITABLE_PATH_ERROR}：{display}（目标不是普通文件）")

        def verify_after_connect() -> None:
            try:
                current = os.stat(absolute.name, dir_fd=dir_fd, follow_symlinks=False)
            except FileNotFoundError as exc:
                raise LedgerError(
                    f"{_WRITABLE_PATH_ERROR}：{display}（连接后库文件缺件）") from exc
            except OSError as exc:
                raise LedgerError(
                    f"{_WRITABLE_PATH_ERROR}：{display}（连接后不可复核：{exc}）") from exc
            if stat.S_ISLNK(current.st_mode):
                raise LedgerError(f"{_WRITABLE_PATH_ERROR}：{display}（连接后目标是符号链接）")
            if not stat.S_ISREG(current.st_mode):
                raise LedgerError(
                    f"{_WRITABLE_PATH_ERROR}：{display}（连接后目标不是普通文件）")
            if before is not None and (
                    current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
                raise LedgerError(
                    f"{_WRITABLE_PATH_ERROR}：{display}（连接后目标已替换）")

        yield str(absolute), verify_after_connect
    finally:
        if dir_fd >= 0:
            os.close(dir_fd)


@contextmanager
def _read_only_db_input(path: Path):
    """安全持有只读旧库句柄，并在 SQLite 连接前后复核同一普通文件。

    父目录逐级 ``O_DIRECTORY｜O_NOFOLLOW``，末级先 ``lstat`` 再以
    ``O_RDONLY｜O_NOFOLLOW｜O_NONBLOCK`` 打开；``fstat`` 复核普通文件与 inode。
    连接后再次 ``fstat``，并复查路径仍指向同一普通文件，拒绝检查／开库之间被替换。
    """
    display = Path(path).expanduser()
    raw = os.fspath(display)
    if "\x00" in raw:
        raise LedgerError(f"{_READ_ONLY_PATH_ERROR}：{display}（路径含 NUL）")
    try:
        # 不做 abspath 的 ``..`` 折叠：``link/../db`` 必须先逐级 no-follow
        # 走完，避免校验路径与 SQLite 实际路径不是同一个。
        absolute = display if display.is_absolute() else Path.cwd() / display
    except (OSError, RuntimeError) as exc:
        raise LedgerError(
            f"{_READ_ONLY_PATH_ERROR}：{display}（路径不可判定：{exc}）") from exc
    if not absolute.name:
        raise LedgerError(f"{_READ_ONLY_PATH_ERROR}：{display}（目标不是普通文件路径）")
    if not getattr(os, "O_DIRECTORY", 0) or not getattr(os, "O_NOFOLLOW", 0):
        raise LedgerError(f"{_READ_ONLY_PATH_ERROR}：当前平台不支持安全目录遍历")

    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
    dir_fd = -1
    file_fd = -1
    try:
        try:
            dir_fd = os.open(absolute.anchor, dir_flags)
        except OSError as exc:
            raise LedgerError(
                f"{_READ_ONLY_PATH_ERROR}：{display}（根目录不可安全打开：{exc}）") from exc
        for part in absolute.parent.parts[1:]:
            try:
                next_fd = os.open(part, dir_flags, dir_fd=dir_fd)
            except OSError as exc:
                raise LedgerError(
                    f"{_READ_ONLY_PATH_ERROR}：{display}"
                    f"（父目录含符号链接或不是真实目录：{exc}）") from exc
            os.close(dir_fd)
            dir_fd = next_fd

        try:
            before = os.stat(absolute.name, dir_fd=dir_fd, follow_symlinks=False)
        except FileNotFoundError as exc:
            raise LedgerError(f"{_READ_ONLY_PATH_ERROR}：{display}（旧库缺件）") from exc
        except OSError as exc:
            raise LedgerError(
                f"{_READ_ONLY_PATH_ERROR}：{display}（路径不可判定：{exc}）") from exc
        if stat.S_ISLNK(before.st_mode):
            raise LedgerError(f"{_READ_ONLY_PATH_ERROR}：{display}（目标是符号链接）")
        if not stat.S_ISREG(before.st_mode):
            raise LedgerError(f"{_READ_ONLY_PATH_ERROR}：{display}（目标不是普通文件）")

        try:
            file_fd = os.open(absolute.name, file_flags, dir_fd=dir_fd)
        except FileNotFoundError as exc:
            raise LedgerError(f"{_READ_ONLY_PATH_ERROR}：{display}（旧库缺件）") from exc
        except OSError as exc:
            raise LedgerError(
                f"{_READ_ONLY_PATH_ERROR}：{display}（不可安全只读打开：{exc}）") from exc
        try:
            opened = os.fstat(file_fd)
        except OSError as exc:
            raise LedgerError(
                f"{_READ_ONLY_PATH_ERROR}：{display}（打开后不可复核：{exc}）") from exc
        if not stat.S_ISREG(opened.st_mode) or (
                opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise LedgerError(
                f"{_READ_ONLY_PATH_ERROR}：{display}（打开后不是同一普通文件）")

        def verify_after_connect() -> None:
            """SQLite 连接后复核持有句柄与当前路径仍是同一普通文件。"""
            try:
                current_fd = os.fstat(file_fd)
            except OSError as exc:
                raise LedgerError(
                    f"{_READ_ONLY_PATH_ERROR}：{display}（连接后句柄不可复核：{exc}）") from exc
            if not stat.S_ISREG(current_fd.st_mode) or (
                    current_fd.st_dev, current_fd.st_ino) != (opened.st_dev, opened.st_ino):
                raise LedgerError(
                    f"{_READ_ONLY_PATH_ERROR}：{display}（连接后句柄不再是同一普通文件）")
            try:
                current_path = os.stat(
                    absolute.name, dir_fd=dir_fd, follow_symlinks=False)
            except OSError as exc:
                raise LedgerError(
                    f"{_READ_ONLY_PATH_ERROR}：{display}（连接后路径不可复核：{exc}）") from exc
            if not stat.S_ISREG(current_path.st_mode) or (
                    current_path.st_dev, current_path.st_ino) != (opened.st_dev, opened.st_ino):
                raise LedgerError(
                    f"{_READ_ONLY_PATH_ERROR}：{display}"
                    "（连接后路径已替换或不再是同一普通文件）")

        yield absolute.as_uri() + "?mode=ro", verify_after_connect
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        if dir_fd >= 0:
            os.close(dir_fd)


def connect(db_path=None, policy: dict | None = None, *,
            read_only: bool = False) -> sqlite3.Connection:
    """开库：手动事务（isolation_level=None）、WAL、busy_timeout——并发写入靠写锁排队。

    read_only=True 时对缺省库与非缺省库一律以 SQLite URI mode=ro 打开，并设
    query_only=ON；不建目录、不执行 DDL。目标库与政策缺省库同一且未显式授权时，
    普通调用也自动走同一只读形态；所有写入口统一报「生产库红停未授权写」。
    授权开关只取环境变量 SIH_LEDGER_WRITE_AUTHORIZED=1，不改政策件语义；缺省库的
    已开连接也按该变量动态核验，撤销授权后不能继续写。
    """
    pol = policy if policy is not None else load_policy()
    path = resolve_db_path(pol, db_path)
    default_path = Path(str(pol["db"]["default_path"]))
    try:
        same_as_default = _canonical_db_path(path) == _canonical_db_path(default_path)
    except (OSError, RuntimeError) as exc:
        raise LedgerError(f"库路径不可解析：{path}（{exc}）") from exc
    requires_write_authorization = same_as_default
    read_only = bool(read_only) or (requires_write_authorization and not _write_authorized())
    timeout = max(0, int(pol["db"]["busy_timeout_ms"])) / 1000.0
    conn = None
    try:
        if read_only:
            with _read_only_db_input(path) as (uri, verify_after_connect):
                conn = sqlite3.connect(uri, timeout=timeout, isolation_level=None,
                                       uri=True, factory=_LedgerConnection)
                verify_after_connect()
        else:
            with _writable_db_input(path) as (writable_path, verify_after_connect):
                if requires_write_authorization:
                    conn = sqlite3.connect(writable_path, timeout=timeout, isolation_level=None,
                                           factory=_LedgerConnection)
                else:
                    conn = sqlite3.connect(writable_path, timeout=timeout, isolation_level=None)
                verify_after_connect()
    except sqlite3.Error as exc:
        if conn is not None:
            conn.close()
        raise LedgerError(f"开库失败：{path}（{exc}）") from exc
    except LedgerError:
        if conn is not None:
            conn.close()
        raise
    if requires_write_authorization:
        conn._sih_ledger_write_authorization_required = True
    if read_only:
        conn._sih_ledger_write_fenced = True
    # 记下连接实际开在哪个库文件（退役闸查这个，不查政策件解析出的缺省库路）。
    try:
        conn._sih_ledger_db_path = str(path)
    except Exception:  # noqa: BLE001 记路径失败不许影响开库（退役闸退化为查缺省库路）
        pass
    conn.row_factory = sqlite3.Row
    try:
        _setup_connection(conn, pol["db"], read_only=read_only)
        if requires_write_authorization:
            conn.set_authorizer(_authorize_default_db_write)
    except LedgerError:
        conn.close()
        raise
    except sqlite3.Error as exc:
        conn.close()
        raise LedgerError(f"库参数设置失败：{exc}") from exc
    return conn


def _rollback(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:
        conn.execute("ROLLBACK")


def _ddl_statements(script: str):
    """把建表脚本拆成完整语句；触发器内部的分号不作为语句边界。"""
    buf = ""
    for line in script.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            statement = buf.strip()
            if statement:
                yield statement
            buf = ""
    if buf.strip():
        raise LedgerError("建表脚本不是完整 SQL 语句")


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _nonnegative_int(value, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise LedgerError(f"{where} 须为非负整数：{value!r}")
    return value


def _sqlite_sequence_value(conn: sqlite3.Connection) -> int:
    if not _table_exists(conn, "sqlite_sequence"):
        return 0
    row = conn.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM sqlite_sequence WHERE name='events'"
    ).fetchone()
    return 0 if row is None else int(row[0])


def _sync_sqlite_sequence(conn: sqlite3.Connection, high_water: int) -> None:
    """把 AUTOINCREMENT 内部水位抬到给定高水位；只升不降。"""
    if not _table_exists(conn, "sqlite_sequence"):
        raise LedgerError("sqlite_sequence 缺件（events 不是 AUTOINCREMENT？）")
    current = _sqlite_sequence_value(conn)
    if high_water <= current:
        return
    row = conn.execute(
        "SELECT 1 FROM sqlite_sequence WHERE name='events'"
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO sqlite_sequence(name, seq) VALUES ('events', ?)", (high_water,)
        )
    else:
        conn.execute(
            "UPDATE sqlite_sequence SET seq=? WHERE name='events'", (high_water,)
        )


def _observed_seq_high_water(conn: sqlite3.Connection) -> int:
    max_seq = int(conn.execute("SELECT COALESCE(MAX(seq), 0) FROM events").fetchone()[0])
    return max(max_seq, _sqlite_sequence_value(conn))


def _observed_event_state(conn: sqlite3.Connection) -> tuple[int, int]:
    """返回 events 已见的最大代次与最大序号；表坏或值坏即失败关闭。"""
    try:
        row = conn.execute(
            "SELECT COALESCE(MAX(recovery_generation), 0), COALESCE(MAX(seq), 0)"
            " FROM events"
        ).fetchone()
    except sqlite3.Error as exc:
        raise LedgerError(f"events 状态不可判定（fail-closed）：{exc}") from exc
    return (
        _nonnegative_int(row[0], "events.recovery_generation"),
        _nonnegative_int(row[1], "events.seq"),
    )


def _read_state(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT id, current_generation, seq_high_water, schema_version"
        " FROM ledger_state"
    ).fetchall()
    if len(rows) != 1 or int(rows[0][0]) != 1:
        raise LedgerError("ledger_state 必须是 id=1 的单例行")
    row = rows[0]
    state = {
        "id": 1,
        "current_generation": _nonnegative_int(row[1], "ledger_state.current_generation"),
        "seq_high_water": _nonnegative_int(row[2], "ledger_state.seq_high_water"),
        "schema_version": _nonnegative_int(row[3], "ledger_state.schema_version"),
    }
    if state["schema_version"] != LEDGER_SCHEMA_VERSION:
        raise LedgerError(
            "ledger_state.schema_version 不合（拒绝降级／未升级）："
            f"{state['schema_version']}（期望 {LEDGER_SCHEMA_VERSION}）")
    max_generation, max_seq = _observed_event_state(conn)
    if max_generation > state["current_generation"]:
        raise LedgerError(
            "events 代次高于 ledger_state（状态不一致，拒绝静默补代次）")
    if max_seq > state["seq_high_water"]:
        raise LedgerError(
            "events 序号高于 ledger_state（状态不一致，拒绝静默补高水位）")
    return state


def _ensure_schema_locked(conn: sqlite3.Connection) -> dict:
    """BEGIN IMMEDIATE 已持有后的建表／升级；返回规范化单例状态。"""
    for statement in _ddl_statements(TABLE_DDL):
        conn.execute(statement)
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(events)")}
    if "recovery_generation" not in columns:
        conn.execute(
            "ALTER TABLE events ADD COLUMN"
            " recovery_generation INTEGER NOT NULL DEFAULT 0"
        )
    max_generation, max_seq = _observed_event_state(conn)
    observed_high = _observed_seq_high_water(conn)
    rows = conn.execute(
        "SELECT id, current_generation, seq_high_water, schema_version"
        " FROM ledger_state"
    ).fetchall()
    if not rows:
        conn.execute(
            "INSERT INTO ledger_state"
            " (id, current_generation, seq_high_water, schema_version)"
            " VALUES (1, ?, ?, ?)",
            (max_generation, observed_high, LEDGER_SCHEMA_VERSION),
        )
    else:
        if len(rows) != 1 or int(rows[0][0]) != 1:
            raise LedgerError("ledger_state 必须是 id=1 的单例行")
        current_generation = _nonnegative_int(
            rows[0][1], "ledger_state.current_generation")
        high_water = _nonnegative_int(rows[0][2], "ledger_state.seq_high_water")
        schema_version = _nonnegative_int(rows[0][3], "ledger_state.schema_version")
        if schema_version > LEDGER_SCHEMA_VERSION:
            raise LedgerError(
                "ledger_state.schema_version 高于本代码（拒绝降级）："
                f"{schema_version}（本代码 {LEDGER_SCHEMA_VERSION}）")
        if max_generation > current_generation:
            raise LedgerError(
                "events 代次高于 ledger_state（状态不一致，拒绝静默补代次）")
        if max_seq > high_water:
            raise LedgerError(
                "events 序号高于 ledger_state（状态不一致，拒绝静默补高水位）")
        new_high = max(high_water, observed_high)
        conn.execute(
            "UPDATE ledger_state SET current_generation=?, seq_high_water=?,"
            " schema_version=? WHERE id=1",
            (current_generation, new_high, LEDGER_SCHEMA_VERSION),
        )
    state = _read_state(conn)
    _sync_sqlite_sequence(conn, state["seq_high_water"])
    return state


def ensure_schema(conn: sqlite3.Connection, *, for_write: bool = True) -> None:
    """事务内建表／升级：旧 events 补代次列，单例状态高水位只升不降。

    【只读连接不建表（R97.5②）】只读连接（未授权写生产库时 `connect` 自动转只读）**不再走
    建表升级**：只核验表结构在位（events／ledger_state 与关键列），缺件才红（红＝"库结构
    缺表缺列"，不是"不许写"）；不跑 DDL、不跑 BEGIN IMMEDIATE 建表事务。
    没设写授权旗的会话**读旧库照常读到**（旧口径：连读都红停——本批修掉）。

    `for_write=True`（写路径：init_db／append_event 等）时**写闸照旧**：只读连接上一律
    红停「生产库红停未授权写」——R97.5② 放开的是**读**，不是写闸本身。
    """
    if _is_write_fenced(conn):
        if for_write:
            _require_writable(conn)     # 写路径：只读连接红停（写闸不因「只读核验」而松开）
        _verify_schema_present(conn)
        return
    _require_writable(conn)
    if conn.in_transaction:
        raise LedgerError("ensure_schema 需在独立事务内运行（调用方已有未提交事务）")
    conn.execute("BEGIN IMMEDIATE")
    try:
        _ensure_schema_locked(conn)
        conn.execute("COMMIT")
    except sqlite3.Error as exc:
        _rollback(conn)
        raise LedgerError(f"建库／升级失败：{exc}") from exc
    except Exception:
        _rollback(conn)
        raise


def _verify_schema_present(conn: sqlite3.Connection) -> None:
    """只读连接的表结构核验：events／ledger_state 在位＋关键列在位；缺件＝红。

    缺件时报人话（请用有写权的会话建库），不静默建表——只读连接建不了表。
    """
    try:
        tables = {str(row[0]) for row in
                  conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error as exc:
        raise LedgerError(f"只读连接读表清单失败：{exc}") from exc
    missing_tables = sorted({"events", "ledger_state"} - tables)
    if missing_tables:
        raise LedgerError(
            f"库结构缺表 {missing_tables}（只读连接不建表）——"
            "请用有写权的会话（SIH_LEDGER_WRITE_AUTHORIZED=1）先建库")
    try:
        columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(events)")}
    except sqlite3.Error as exc:
        raise LedgerError(f"只读连接读 events 列清单失败：{exc}") from exc
    # `id` 是 SQLite 的 rowid 别名（PRAGMA table_info 不列它）——不列入必检列。
    required = {"stream", "kind", "entity_key", "payload", "ts", "origin", "seq"}
    missing_columns = sorted(required - columns)
    if missing_columns:
        raise LedgerError(
            f"库结构缺列 {missing_columns}（events 表）——只读连接不升级；"
            "请用有写权的会话先升级库结构")


def init_db(conn: sqlite3.Connection, *, for_write: bool = True) -> None:
    """建表＋事务升级＋只追加触发器＋部分唯一索引＋单例状态表。

    `for_write=False`＝**只读核验面**（读路径只需确认表在位，不建表不升级）：
    只读连接上不红停（R97.5②：没设写授权旗的会话读旧库照常读到）；
    写路径（缺省 True）照旧过写闸——只读连接上一律红停。
    """
    ensure_schema(conn, for_write=for_write)


# ── 写入（事务内取上一行、算链、分配高水位、插行、提交） ────────────────────
def event_uid(row) -> str:
    """派生事件身份；缺 recovery_generation 的旧行／旧档案按代次 0 解释。"""
    try:
        generation = row["recovery_generation"]
    except (IndexError, KeyError, TypeError):
        generation = 0
    seq = row["seq"]
    generation = _nonnegative_int(generation, "recovery_generation")
    seq = _nonnegative_int(seq, "seq")
    return f"g{generation}:s{seq}"


def _row_to_dict(row: sqlite3.Row | None, *, include_generation: bool = False) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    if isinstance(d["payload"], str):
        d["payload"] = json.loads(d["payload"])
    generation = _nonnegative_int(d.get("recovery_generation", 0), "recovery_generation")
    if include_generation:
        d["recovery_generation"] = generation
        d["event_uid"] = event_uid(d)
        return d
    return {key: d[key] for key in EVENT_COLUMNS}


def _append_event_locked(conn: sqlite3.Connection, pol: dict, stream: str, kind: str,
                         entity_key: str, payload, *, ts: str | None, origin: str,
                         dedup_key: str | None, legacy_line: int | None,
                         state: dict | None = None) -> tuple[dict, bool, dict]:
    """BEGIN IMMEDIATE 已持有后追加一行；事件与 ledger_state 同事务推进。"""
    state = state if state is not None else _read_state(conn)
    if dedup_key is not None:
        existing = conn.execute(
            "SELECT * FROM events WHERE stream=? AND dedup_key=? LIMIT 1",
            (str(stream), str(dedup_key)),
        ).fetchone()
        if existing is not None:
            return _row_to_dict(existing, include_generation=True), False, state

    next_seq = state["seq_high_water"] + 1
    prev_row = conn.execute(
        "SELECT hash FROM events WHERE stream=? ORDER BY seq DESC LIMIT 1",
        (str(stream),),
    ).fetchone()
    prev_hash = str(prev_row["hash"]) if prev_row is not None else str(pol["chain"]["genesis"])
    payload_text = canonical_json(payload)
    ts_text = str(ts) if ts is not None else datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    origin_text = str(origin)
    entity_text = "" if entity_key is None else str(entity_key)
    row = {
        "stream": str(stream), "kind": str(kind), "entity_key": entity_text,
        "payload": payload_text, "ts": ts_text, "origin": origin_text,
        "legacy_line": legacy_line,
    }
    digest = compute_hash(prev_hash, row, str(pol["chain"]["algorithm"]))
    conn.execute(
        "INSERT INTO events (seq, ts, stream, kind, entity_key, payload, prev_hash, hash,"
        " origin, legacy_line, dedup_key, recovery_generation)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (next_seq, ts_text, str(stream), str(kind), entity_text, payload_text, prev_hash,
         digest, origin_text, legacy_line,
         None if dedup_key is None else str(dedup_key), state["current_generation"]),
    )
    conn.execute(
        "UPDATE ledger_state SET seq_high_water=? WHERE id=1", (next_seq,)
    )
    _sync_sqlite_sequence(conn, next_seq)
    state["seq_high_water"] = next_seq
    inserted = conn.execute("SELECT * FROM events WHERE seq=?", (next_seq,)).fetchone()
    return _row_to_dict(inserted, include_generation=True), True, state


def recover_generation(conn: sqlite3.Connection, generation: int, seq_floor: int) -> dict:
    """恢复 finalize：显式推进代次并抬高全库序号地板；同次重跑幂等。"""
    _require_writable(conn)
    generation = _nonnegative_int(generation, "generation")
    seq_floor = _nonnegative_int(seq_floor, "seq_floor")
    conn.execute("BEGIN IMMEDIATE")
    try:
        _ensure_schema_locked(conn)
        state = _read_state(conn)
        if generation < state["current_generation"]:
            raise LedgerError(
                "恢复代次回退被拒："
                f"{generation} < {state['current_generation']}")
        new_high = max(state["seq_high_water"], _observed_seq_high_water(conn), seq_floor)
        conn.execute(
            "UPDATE ledger_state SET current_generation=?, seq_high_water=? WHERE id=1",
            (generation, new_high),
        )
        _sync_sqlite_sequence(conn, new_high)
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        _rollback(conn)
        raise
    except sqlite3.Error as exc:
        _rollback(conn)
        raise LedgerError(f"恢复代次落账失败：{exc}") from exc
    except Exception:
        _rollback(conn)
        raise
    state["current_generation"] = generation
    state["seq_high_water"] = new_high
    return state


def append_event(conn: sqlite3.Connection, stream: str, kind: str, entity_key: str,
                 payload, *, ts: str | None = None, origin: str = "live",
                 dedup_key: str | None = None, legacy_line: int | None = None,
                 policy: dict | None = None, include_generation: bool = False) -> dict:
    """追加一行事件（只追加、幂等）。

    幂等口径：同 (stream, dedup_key) 第二次追加＝返回已有行，行数不变；dedup_key=None 时
    不参与判重（门禁账同 commit 可多行）。写入在 BEGIN IMMEDIATE 事务内完成：读单例状态、
    取同流上一行 hash、按全库高水位分配 seq、插行、同事务推进 ledger_state 后提交。
    include_generation=True 时返回 recovery_generation 与派生 event_uid；缺省保持旧行形。

    【退役库不许写（R97.6）】落行前查旧库旁的退役标记 `<db>.retired`：标记在场＝红停，
    不许再往退役的旧库落行（旧库已冻结，只作只读档案）。
    """
    _require_writable(conn)
    pol = policy if policy is not None else load_policy()
    _reject_retired_db(conn, pol)
    if not str(stream).strip():
        raise LedgerError("流名不可为空")
    if not str(kind).strip():
        raise LedgerError("事件型不可为空")

    conn.execute("BEGIN IMMEDIATE")
    try:
        row, _inserted, _state = _append_event_locked(
            conn, pol, stream, kind, entity_key, payload, ts=ts, origin=origin,
            dedup_key=dedup_key, legacy_line=legacy_line,
        )
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        _rollback(conn)
        raise
    except sqlite3.Error as exc:
        _rollback(conn)
        raise LedgerError(f"追加失败：{exc}") from exc
    except Exception:
        _rollback(conn)
        raise
    # _append_event_locked 已把 payload JSON 文本解析为 Python 值；这里只按读视图
    # 选择是否附代次，不能再次 json.loads，否则字符串 payload 会被二次解释。
    if include_generation:
        return row
    return {key: row[key] for key in EVENT_COLUMNS}


# ── 读面 ──────────────────────────────────────────────────────────────────
def _raw_rows(conn: sqlite3.Connection, stream: str | None = None) -> list[sqlite3.Row]:
    if stream is None:
        return conn.execute("SELECT * FROM events ORDER BY seq ASC").fetchall()
    return conn.execute("SELECT * FROM events WHERE stream=? ORDER BY seq ASC",
                        (str(stream),)).fetchall()


def iter_events(conn: sqlite3.Connection, stream: str | None = None,
                include_generation: bool = False):
    """按 seq 升序遍历事件（payload 已解析成对象）；stream=None ＝全流。

    缺省返回原 11 列旧行形；include_generation=True 时附 recovery_generation 与派生
    event_uid。旧库缺列时按代次 0 解释。
    """
    for row in _raw_rows(conn, stream):
        yield _row_to_dict(row, include_generation=include_generation)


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
def _read_legacy_regular_file(src: Path) -> list[str]:
    """只从无软链接的普通文件读取；父目录逐级 nofollow，读前读后各核一次文件类型。

    用目录文件描述符逐级定位，避免仅靠先 stat 再 open 的检查竞态。O_NONBLOCK 防止
    检查失效时 FIFO 阻塞打开；最终仍以 fstat 的普通文件判定为准。
    """
    parts = src.parts
    if src.is_absolute():
        parts = parts[1:]
    if not parts:
        raise LedgerError(f"旧账文件不是普通文件：{src}")
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    dir_fd = None
    file_fd = None
    try:
        if src.is_absolute():
            dir_fd = os.open("/", dir_flags)
        for part in parts[:-1]:
            if not part or part == ".":
                continue
            next_fd = os.open(part, dir_flags, dir_fd=dir_fd)
            if dir_fd is not None:
                os.close(dir_fd)
            dir_fd = next_fd
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        file_fd = os.open(parts[-1], flags, dir_fd=dir_fd)
        before = os.fstat(file_fd)
        if not stat.S_ISREG(before.st_mode):
            raise LedgerError(f"旧账文件不是普通文件：{src}")
        with os.fdopen(file_fd, "r", encoding="utf-8") as handle:
            file_fd = None  # fdopen 接管；读取仍锁定同一 inode。
            lines = handle.read().splitlines()
            after = os.fstat(handle.fileno())
            if not stat.S_ISREG(after.st_mode):
                raise LedgerError(f"旧账读取后复核不是普通文件：{src}")
        return lines
    except LedgerError:
        raise
    except OSError as exc:
        raise LedgerError(f"旧账文件不可读或路径不安全：{src}（{exc}）") from exc
    finally:
        if file_fd is not None:
            os.close(file_fd)
        if dir_fd is not None:
            os.close(dir_fd)


def import_legacy(conn: sqlite3.Connection, stream: str, path,
                  policy: dict | None = None) -> dict:
    """把旧账文件逐行导入同流：行序即 legacy_line（从 1 起），origin="legacy"。

    两段式：先全量解析（任一行坏即拒载，一行不落），再逐行入链（幂等：同流同 legacy 行号
    已有行则返回该行，不重复落）。
    """
    _require_writable(conn)
    pol = policy if policy is not None else load_policy()
    streams = pol.get("streams", {})
    if stream not in streams:
        raise LedgerError(f"流未在政策件声明：{stream!r}（已声明：{sorted(streams)}）")
    spec = streams[stream]
    src = Path(path)
    lines = _read_legacy_regular_file(src)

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
    conn.execute("BEGIN IMMEDIATE")
    try:
        state = _read_state(conn)
        for line_no, obj in parsed:
            kind = str(obj.get(kind_key)) if kind_key and obj.get(kind_key) else default_kind
            entity = str(obj.get(entity_key, "")) if entity_key else ""
            ts = str(obj.get("ts", "") or "")
            row, inserted, state = _append_event_locked(
                conn, pol, stream, kind, entity, obj, ts=ts, origin="legacy",
                dedup_key=f"legacy:{stream}:{line_no}", legacy_line=line_no, state=state,
            )
            if inserted:
                imported += 1
            else:
                reused += 1
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        _rollback(conn)
        raise
    except sqlite3.Error as exc:
        _rollback(conn)
        raise LedgerError(f"旧账导入失败：{exc}") from exc
    except Exception:
        _rollback(conn)
        raise
    return {"stream": stream, "file": str(src), "lines": len(parsed),
            "imported": imported, "reused": reused,
            "total": count_events(conn, stream)}


# ── 档案重建（保留原 seq／代次；整批一个事务） ─────────────────────────────
def _read_archive_regular_file(src: Path) -> list[str]:
    """只从无软链接的普通档案读取；父目录逐级 nofollow，读前读后各核一次类型。

    目录文件描述符锁定父目录，末级以 ``O_NOFOLLOW | O_NONBLOCK`` 打开，避免检查与
    打开之间被换成符号链接，也避免 FIFO 阻塞打开；最终以同一 fd 的 fstat 为准。
    """
    parts = src.parts
    if src.is_absolute():
        parts = parts[1:]
    if not parts:
        raise LedgerError(f"档案不是普通文件：{src}")
    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    dir_fd = None
    file_fd = None
    try:
        if src.is_absolute():
            dir_fd = os.open("/", dir_flags)
        for part in parts[:-1]:
            if not part or part == ".":
                continue
            next_fd = os.open(part, dir_flags, dir_fd=dir_fd)
            if dir_fd is not None:
                os.close(dir_fd)
            dir_fd = next_fd
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        file_fd = os.open(parts[-1], flags, dir_fd=dir_fd)
        before = os.fstat(file_fd)
        if not stat.S_ISREG(before.st_mode):
            raise LedgerError(f"档案不是普通文件：{src}")
        with os.fdopen(file_fd, "r", encoding="utf-8") as handle:
            file_fd = None  # fdopen 接管；读取仍锁定同一 inode。
            lines = handle.read().splitlines()
            after = os.fstat(handle.fileno())
            if not stat.S_ISREG(after.st_mode):
                raise LedgerError(f"档案读取后复核不是普通文件：{src}")
        return lines
    except LedgerError:
        raise
    except OSError as exc:
        raise LedgerError(f"档案不可读或路径不安全：{src}（{exc}）") from exc
    finally:
        if file_fd is not None:
            os.close(file_fd)
        if dir_fd is not None:
            os.close(dir_fd)


def import_archive(conn: sqlite3.Connection, path, policy: dict | None = None) -> dict:
    """把规范 JSONL 档案重建到空库：保留原 seq、hash 与代次，高水位取最大导入 seq。

    缺 recovery_generation 的旧档案按代次 0；payload 可为任意合法 JSON 值，链体按
    原档案文本承诺复算。同一 stream 的档案行序必须按 seq 严格递增；任何坏行／
    链断／非空库都整批拒载，不落半套。
    """
    _require_writable(conn)
    pol = policy if policy is not None else load_policy()
    src = Path(path)
    lines = _read_archive_regular_file(src)

    records: list[dict] = []
    seen_seq: set[int] = set()
    last_seq_by_stream: dict[str, int] = {}
    for lineno, line in enumerate(lines, start=1):
        if not line.strip():
            raise LedgerError(f"档案第 {lineno} 行为空（拒载）")
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise LedgerError(f"档案第 {lineno} 行 JSON 坏（拒载）：{exc}") from exc
        if not isinstance(row, dict):
            raise LedgerError(f"档案第 {lineno} 行不是对象（拒载）")
        missing = [key for key in EVENT_COLUMNS if key not in row]
        if missing:
            raise LedgerError(f"档案第 {lineno} 行缺键 {missing}（拒载）")
        seq = _nonnegative_int(row["seq"], f"档案第 {lineno} 行 seq")
        stream = str(row["stream"])
        if seq in seen_seq:
            raise LedgerError(f"档案 seq 重复（拒载）：{seq}")
        previous_seq = last_seq_by_stream.get(stream)
        if previous_seq is not None and seq < previous_seq:
            raise LedgerError(
                f"档案流 {stream!r} seq 倒退（拒载）：{previous_seq} -> {seq}")
        seen_seq.add(seq)
        last_seq_by_stream[stream] = seq
        row["recovery_generation"] = _nonnegative_int(
            row.get("recovery_generation", 0), f"档案第 {lineno} 行 recovery_generation")
        records.append(row)

    records.sort(key=lambda row: (str(row["stream"]), int(row["seq"])))
    imported = 0
    max_seq = 0
    max_generation = 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        if count_events(conn) != 0:
            raise LedgerError("档案重建只许对空库（fail-closed：不叠账）")
        state = _read_state(conn)
        prev_by_stream: dict[str, str] = {}
        for row in records:
            stream = str(row["stream"])
            kind = str(row["kind"])
            if not stream.strip() or not kind.strip():
                raise LedgerError("档案 stream／kind 不可为空（拒载）")
            prev_hash = prev_by_stream.get(stream, str(pol["chain"]["genesis"]))
            if str(row["prev_hash"]) != prev_hash:
                raise LedgerError(
                    f"档案流 {stream!r} seq {row['seq']} prev 链断（拒载）")
            payload_text = canonical_json(row["payload"])
            digest = compute_hash(prev_hash, {
                "stream": stream,
                "kind": kind,
                "entity_key": str(row["entity_key"]),
                "payload": payload_text,
                "ts": str(row["ts"]),
                "origin": str(row["origin"]),
                "legacy_line": row["legacy_line"],
            }, str(pol["chain"]["algorithm"]))
            if str(row["hash"]) != digest:
                raise LedgerError(
                    f"档案流 {stream!r} seq {row['seq']} hash 对不上（拒载）")
            seq = int(row["seq"])
            generation = int(row["recovery_generation"])
            conn.execute(
                "INSERT INTO events (seq, ts, stream, kind, entity_key, payload, prev_hash,"
                " hash, origin, legacy_line, dedup_key, recovery_generation)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (seq, str(row["ts"]), stream, kind, str(row["entity_key"]), payload_text,
                 prev_hash, digest, str(row["origin"]), row["legacy_line"],
                 row["dedup_key"], generation),
            )
            prev_by_stream[stream] = digest
            imported += 1
            max_seq = max(max_seq, seq)
            max_generation = max(max_generation, generation)
        new_high = max(state["seq_high_water"], max_seq)
        new_generation = max(state["current_generation"], max_generation)
        conn.execute(
            "UPDATE ledger_state SET current_generation=?, seq_high_water=?,"
            " schema_version=? WHERE id=1",
            (new_generation, new_high, LEDGER_SCHEMA_VERSION),
        )
        _sync_sqlite_sequence(conn, new_high)
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        _rollback(conn)
        raise
    except sqlite3.Error as exc:
        _rollback(conn)
        raise LedgerError(f"档案重建失败：{exc}") from exc
    except Exception:
        _rollback(conn)
        raise
    return {"file": str(src), "lines": len(records), "imported": imported,
            "max_seq": max_seq, "current_generation": new_generation,
            "seq_high_water": new_high}


# ── CLI（init／import／verify／events／append／policy；导出面在 S5 再议） ──────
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


def _opt_flag(argv: list[str], name: str) -> str | None:
    """可选参数：缺省返回 None（不给值即红，不吃下一个位置参数当值）。"""
    key = name if name.startswith("-") else "--" + name
    if key not in argv:
        return None
    i = argv.index(key)
    if i + 1 >= len(argv):
        raise LedgerError(f"{key} 缺值")
    return argv[i + 1]


def _emit(status: str, detail, code: int) -> int:
    """末行单行 JSON：tool/status/detail/forms_pending 齐（与其余设备同款信封）。"""
    print(json.dumps({"tool": "ledgerdb", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def cmd_events(conn, policy: dict, rest: list[str]) -> int:
    """读面：列某流（或全流）的事件行。

    只读——不建表不写账（库不在盘即红，不静默建空库）；行形照 EVENT_COLUMNS。
    """
    stream = _opt_flag(rest, "--stream")
    if stream is not None and stream not in policy["streams"]:
        raise LedgerError(f"流名不在政策声明内：{stream!r}（声明 {sorted(policy['streams'])}）")
    rows = list(iter_events(conn, stream))
    return _emit("ok", {"count": len(rows), "rows": rows}, 0)


def cmd_append(conn, policy: dict, rest: list[str]) -> int:
    """写面：追一行事件（只追加、幂等、哈希链接现有链）。

    payload 走 JSON 文本入参（跨进程边界的唯一中立载体）；解析失败即红，不吃半截。
    """
    stream = _flag(rest, "--stream")
    if stream not in policy["streams"]:
        raise LedgerError(f"流名不在政策声明内：{stream!r}（声明 {sorted(policy['streams'])}）")
    kind = _flag(rest, "--kind")
    entity = _flag(rest, "--entity")
    raw = _flag(rest, "--payload")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LedgerError(f"--payload 不是合法 JSON：{exc}") from exc
    ts = _opt_flag(rest, "--ts")
    row = append_event(conn, stream, kind, entity, payload, ts=ts, policy=policy)
    return _emit("ok", {"stream": stream, "kind": kind, "entity_key": entity,
                        "seq": row["seq"], "hash": row["hash"]}, 0)


def cmd_policy(policy: dict) -> int:
    """读面：现读政策件（流声明／链参数／库路缺省）——调用方据此知道能往哪写。"""
    return _emit("ok", {"streams": sorted(policy["streams"]), "chain": policy["chain"],
                        "db": policy["db"]}, 0)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    cmd = argv[0]
    rest, db_path = _db_arg(argv[1:])
    try:
        policy = load_policy()
        if cmd == "policy":
            # 只读面：不连库（政策件在盘即够，不建空库）。
            return cmd_policy(policy)
        if cmd == "events":
            # 只读面：只读连库——库不在盘即红，不静默建空库、不建表。
            conn = connect(db_path, policy, read_only=True)
            try:
                return cmd_events(conn, policy, rest)
            finally:
                conn.close()
        conn = connect(db_path, policy)
        try:
            # 只读红停库仍须能 verify；init/import 的写入口由 init_db 统一拒绝。
            if cmd != "verify" or not _is_write_fenced(conn):
                init_db(conn)
            if cmd == "append":
                return cmd_append(conn, policy, rest)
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
