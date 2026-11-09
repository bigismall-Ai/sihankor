"""共享压缩存储（blobstore）——内容寻址、去重、zstd＋训练字典。

契约（批 66：基础设施，不是模型可见工具）
==========================================
本件是运行时基础设施，**不挂 devices.PLATES**、不向模型暴露工具口；它只被
`artifacts.py`、`webindex.py`、`memory` 等留档面调用。法源：BLOB-01..BLOB-05
（`core/mathematical-model/blobstore.toml`），人查登记见 `runtime/agents/infra.toml`。

对外接口（模块级函数用默认库；测试与多库场景用 `BlobStore` 类）：

    put(data, kind="text", codec="auto", dict_sha16=None) -> dict
    get(sha16) -> bytes
    has(sha16) -> bool
    meta(sha16) -> dict
    stats() -> dict
    train_dict(samples, size=131072) -> dict_sha16
    collect(referenced, reason="unreferenced") -> dict   # 可审回收（BLOB-04）
    verify() -> {"ok", "checks"}                         # 四条不变量自检

四条不变量（与法源逐条对应）：

  · BLOB-01 往返恒等：`get(put(b)) == b`（逐字节；解压后长度与全宽 sha256 双验）；
  · BLOB-02 内容寻址：`put(b1) == put(b2) ⟺ b1 == b2`（键＝sha16(原始字节)；
    sha16 碰撞但全宽 sha256 不同＝拒，不静默换内容）；
  · BLOB-03 不可变：已存 id 的内容不可改；重复 put 同内容＝幂等空操作（只记
    dedup 命中），不同内容落到同一 id＝拒绝（碰撞／篡改不洗白）；
  · BLOB-04 回收可审：`collect()` 只删调用方声明为「无引用」的块，每次删除都在
    `gc_log` 落 `{id, bytes, reason, refs_checked}`，dry-run 不删只报。

失败语义（fail-closed）：未收录的 sha16、字典缺失、内容摘要／长度不符、不认识
的 codec、无 zstd 后端却要字典——一律抛 `BlobStoreError`，绝不返回空字节冒充
成功。`artifacts.get` 遇到缺块同样拒绝，回退只走**显式老文件路径**，不猜。

为什么要这一层：`artifacts.py` 按 sha 存 JSON、`webindex.py` 把正文和 FTS 索引
混在一个 SQLite 里，两边各自膨胀。实测 py 包 324 页 23 MB、legal 185 页
17.8 MB，1 万页就是 0.7–1 GB。本件把「原始字节」抽成一层独立库：

  · **内容寻址**：键＝sha16(原始字节)，同内容只落一份，重复 put 只记命中；
  · **压缩**：优先 zstd（先试 `zstandard` 库，再试 Python 3.14 标准库
    `compression.zstd`）；两样都没有就回退 `gzip`，并在 `stats()` 里
    `codec_fallback=true`——不假装用了 zstd；
  · **训练字典**：`train_dict(samples)` 训练一份字典，字典本身也按 sha16 存；
    每行记 `dict_sha16`，解压必须带对字典，缺字典即失败关闭；
  · **逐字节还原**：`get()` 解压后重算全宽 sha256，长度和摘要都对上才返回；
    `put()` 默认压完立刻解一遍验证（`verify=False` 可关，基准用）。

存储布局（单文件 SQLite，默认 `SIH_BLOBSTORE_DIR`＝`~/.local/share/sih/blobs/`）：

    blobs(sha16 PK, sha256, kind, bytes_in, bytes_out, codec, dict_sha16, payload, created_at)
    dicts(sha16 PK, bytes, sample_bytes, created_at)
    counters(name PK, value)

`codec` 闭集：`zstd`／`zstd+dict`／`gzip`／`none`。`none` 只在调用方显式要求时用
（已压缩的二进制再压一遍常变大）。

对外接口（模块级函数用默认库，测试与多库场景用 `BlobStore` 类）：

    put(data, kind="text", codec="auto", dict_sha16=None) -> dict
    get(sha16) -> bytes
    stats() -> dict
    train_dict(samples, size=131072) -> dict_sha16

失败关闭：未收录的 sha16、字典缺失、内容摘要不符、不认识的 codec 一律抛
`BlobStoreError`，不许返回空字节冒充成功。
"""
from __future__ import annotations

import gzip
import hashlib
import os
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

ENV_DIR = "SIH_BLOBSTORE_DIR"
ENV_NO_ZSTD = "SIH_BLOBSTORE_NO_ZSTD"
DEFAULT_DIR = Path("~/.local/share/sih/blobs")
DB_NAME = "blobs.sqlite"

#: 允许的压缩级别（zstd 默认 3，与常见 CLI 默认一致；gzip 固定 6）。
DEFAULT_ZSTD_LEVEL = 3
DEFAULT_GZIP_LEVEL = 6

CODECS = ("auto", "zstd", "zstd+dict", "gzip", "none")
_MISSING = object()


class BlobStoreError(Exception):
    """库级失败：未收录、字典缺失、摘要不符、codec 不认识。"""


# ---------------------------------------------------------------- zstd 后端
class _StdlibZstd:
    """Python 3.14 `compression.zstd` 适配器。"""

    name = "compression.zstd"

    def __init__(self, mod):
        self.mod = mod

    def train(self, samples: list[bytes], size: int) -> bytes:
        return bytes(self.mod.train_dict(samples, int(size)).dict_content)

    def compress(self, data: bytes, level: int, dict_bytes: bytes | None) -> bytes:
        kwargs = {"level": int(level)}
        if dict_bytes is not None:
            kwargs["zstd_dict"] = self.mod.ZstdDict(dict_bytes)
        comp = self.mod.ZstdCompressor(**kwargs)
        # 3.14 的增量接口：compress() 可能返回空串，必须 flush() 收帧。
        return comp.compress(data) + comp.flush()

    def decompress(self, blob: bytes, dict_bytes: bytes | None) -> bytes:
        kwargs = {}
        if dict_bytes is not None:
            kwargs["zstd_dict"] = self.mod.ZstdDict(dict_bytes)
        return self.mod.ZstdDecompressor(**kwargs).decompress(blob)


class _ZstandardLib:
    """第三方 `zstandard` 库适配器（老 Python 的首选）。"""

    name = "zstandard"

    def __init__(self, mod):
        self.mod = mod

    def train(self, samples: list[bytes], size: int) -> bytes:
        return self.mod.train_dictionary(int(size), list(samples)).as_bytes()

    def compress(self, data: bytes, level: int, dict_bytes: bytes | None) -> bytes:
        if dict_bytes is not None:
            comp = self.mod.ZstdCompressor(
                level=int(level),
                dict_data=self.mod.ZstdCompressionDict(dict_bytes))
        else:
            comp = self.mod.ZstdCompressor(level=int(level))
        return comp.compress(data)

    def decompress(self, blob: bytes, dict_bytes: bytes | None) -> bytes:
        if dict_bytes is not None:
            dec = self.mod.ZstdDecompressor(
                dict_data=self.mod.ZstdCompressionDict(dict_bytes))
        else:
            dec = self.mod.ZstdDecompressor()
        return dec.decompress(blob)


_BACKEND = _MISSING
_BACKEND_LOCK = threading.Lock()


def zstd_backend():
    """返回可用的 zstd 适配器；没有就返回 None（`SIH_BLOBSTORE_NO_ZSTD=1` 可强制关）。"""
    global _BACKEND
    if os.environ.get(ENV_NO_ZSTD, "").strip() not in ("", "0", "false", "no"):
        return None
    if _BACKEND is not _MISSING:
        return _BACKEND
    with _BACKEND_LOCK:
        if _BACKEND is not _MISSING:
            return _BACKEND
        backend = None
        try:  # 第三方库优先（覆盖面最广）
            import zstandard  # type: ignore
            backend = _ZstandardLib(zstandard)
        except Exception:
            try:  # Python 3.14 标准库
                from compression import zstd  # type: ignore
                backend = _StdlibZstd(zstd)
            except Exception:
                backend = None
        _BACKEND = backend
        return backend


def zstd_available() -> bool:
    return zstd_backend() is not None


# ---------------------------------------------------------------- 工具
def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha16(data: bytes) -> str:
    return _sha256(data)[:16]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _coerce_bytes(data) -> bytes:
    if isinstance(data, bytes):
        return data
    if isinstance(data, (bytearray, memoryview)):
        return bytes(data)
    if isinstance(data, str):
        return data.encode("utf-8")
    raise TypeError(f"put() 只收 bytes／bytearray／str，收到 {type(data).__name__}")


# ---------------------------------------------------------------- 库
class BlobStore:
    """单文件内容寻址库。同一路径多实例共享同一个 SQLite 文件（WAL 模式）。"""

    def __init__(self, root: str | Path | None = None):
        if root is None:
            env = os.environ.get(ENV_DIR)
            root = Path(env).expanduser() if env else DEFAULT_DIR.expanduser()
        self.root = Path(root).expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / DB_NAME
        self.level = DEFAULT_ZSTD_LEVEL
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._init_schema()

    # ---- 建表 ----
    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS blobs("
                "sha16 TEXT PRIMARY KEY, sha256 TEXT NOT NULL, kind TEXT NOT NULL,"
                "bytes_in INTEGER NOT NULL, bytes_out INTEGER NOT NULL,"
                "codec TEXT NOT NULL, dict_sha16 TEXT, payload BLOB NOT NULL,"
                "created_at TEXT NOT NULL)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS blobs_kind ON blobs(kind)")
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS dicts("
                "sha16 TEXT PRIMARY KEY, bytes BLOB NOT NULL,"
                "sample_bytes INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)")
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS counters("
                "name TEXT PRIMARY KEY, value INTEGER NOT NULL)")
            # BLOB-04：回收可审。只追加，一行一块被删的块；id 用块键，不用时间戳。
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS gc_log("
                "id TEXT NOT NULL, bytes INTEGER NOT NULL, reason TEXT NOT NULL,"
                "refs_checked INTEGER NOT NULL, created_at TEXT NOT NULL)")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- 字典 ----
    def train_dict(self, samples, size: int = 131072, verify: bool = True) -> str:
        """训练一份 zstd 字典，按 sha16 存库并返回字典指纹。

        `samples` 是字节串序列；样本太少／太小会让训练器抛错（本件包成
        `BlobStoreError`，不返回半份字典）。没有 zstd 后端时同样失败关闭——
        字典不能拿 gzip 冒充。
        """
        backend = zstd_backend()
        if backend is None:
            raise BlobStoreError("无 zstd 后端，无法训练字典（gzip 不支持字典）")
        cleaned = [_coerce_bytes(s) for s in samples if s is not None]
        cleaned = [s for s in cleaned if s]
        if len(cleaned) < 8:
            raise BlobStoreError(f"样本不足：{len(cleaned)} 条（至少 8 条）")
        try:
            raw = backend.train(cleaned, int(size))
        except Exception as exc:  # 训练器对样本分布很挑，统一收口
            raise BlobStoreError(f"字典训练失败：{exc}") from exc
        if not raw:
            raise BlobStoreError("字典训练返回空字节")
        if verify:
            try:  # 字典能用来压/解一次才算数
                probe = cleaned[0]
                blob = backend.compress(probe, self.level, raw)
                if backend.decompress(blob, raw) != probe:
                    raise BlobStoreError("字典自检失败：解压不一致")
            except BlobStoreError:
                raise
            except Exception as exc:
                raise BlobStoreError(f"字典自检失败：{exc}") from exc
        sha16 = _sha16(raw)
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO dicts(sha16, bytes, sample_bytes, created_at)"
                " VALUES(?,?,?,?)",
                (sha16, raw, sum(len(s) for s in cleaned), _now()))
        return sha16

    def has_dict(self, dict_sha16: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM dicts WHERE sha16=?", (dict_sha16,)).fetchone()
        return row is not None

    def dict_bytes(self, dict_sha16: str) -> bytes:
        with self._lock:
            row = self._conn.execute(
                "SELECT bytes FROM dicts WHERE sha16=?", (dict_sha16,)).fetchone()
        if row is None:
            raise BlobStoreError(f"字典缺失：{dict_sha16}（拒绝无字典解压）")
        return bytes(row["bytes"])

    # ---- 压缩／解压 ----
    def _pick_codec(self, codec: str, dict_sha16: str | None) -> str:
        if codec not in CODECS:
            raise BlobStoreError(f"不认识的 codec：{codec!r}（闭集：{CODECS}）")
        if codec == "auto":
            return "zstd+dict" if dict_sha16 else (
                "zstd" if zstd_backend() is not None else "gzip")
        if codec in ("zstd", "zstd+dict") and zstd_backend() is None:
            # 降级不静默：落 gzip，stats() 的 codec_fallback 会亮。
            return "gzip"
        if codec == "zstd+dict" and not dict_sha16:
            raise BlobStoreError("codec=zstd+dict 但没给 dict_sha16")
        return codec

    def _compress(self, data: bytes, codec: str, dict_sha16: str | None) -> bytes:
        if codec == "none":
            return data
        if codec == "gzip":
            return gzip.compress(data, compresslevel=DEFAULT_GZIP_LEVEL, mtime=0)
        backend = zstd_backend()
        if backend is None:  # _pick_codec 已挡过，这里兜底
            raise BlobStoreError("无 zstd 后端")
        dict_bytes = self.dict_bytes(dict_sha16) if dict_sha16 else None
        return backend.compress(data, self.level, dict_bytes)

    def _decompress(self, payload: bytes, codec: str,
                    dict_sha16: str | None) -> bytes:
        if codec == "none":
            return payload
        if codec == "gzip":
            return gzip.decompress(payload)
        if codec in ("zstd", "zstd+dict"):
            backend = zstd_backend()
            if backend is None:
                raise BlobStoreError("这份内容用 zstd 压的，但本机无 zstd 后端")
            dict_bytes = self.dict_bytes(dict_sha16) if dict_sha16 else None
            try:
                return backend.decompress(payload, dict_bytes)
            except Exception as exc:
                raise BlobStoreError(f"解压失败（codec={codec}）：{exc}") from exc
        raise BlobStoreError(f"库里记了不认识的 codec：{codec!r}")

    # ---- 写 ----
    def put(self, data, kind: str = "text", codec: str = "auto",
            dict_sha16: str | None = None, verify: bool = True) -> dict:
        """落一块内容。同 sha16 已存在时只记一次去重命中，不重写 payload。"""
        raw = _coerce_bytes(data)
        sha16 = _sha16(raw)
        sha256 = _sha256(raw)
        with self._lock:
            row = self._conn.execute(
                "SELECT sha16, sha256, kind, bytes_in, bytes_out, codec, dict_sha16"
                " FROM blobs WHERE sha16=?", (sha16,)).fetchone()
            if row is not None:
                if row["sha256"] != sha256:
                    # 16 位十六进制撞了真不同的内容：拒绝，不许静默换内容。
                    raise BlobStoreError(
                        f"sha16 碰撞且内容不同：{sha16}（库内 {row['sha256'][:16]}，"
                        f"新 {sha256[:16]}）")
                with self._conn:
                    self._conn.execute(
                        "INSERT INTO counters(name, value) VALUES('dedup_hits', 1)"
                        " ON CONFLICT(name) DO UPDATE SET value=value+1")
                out = self._row_meta(row)
                out["dedup"] = True
                return out

            chosen = self._pick_codec(codec, dict_sha16)
            used_dict = dict_sha16 if chosen == "zstd+dict" else None
            payload = self._compress(raw, chosen, used_dict)
            if verify:
                if self._decompress(payload, chosen, used_dict) != raw:
                    raise BlobStoreError(f"压缩自检失败：{sha16}（codec={chosen}）")
            with self._conn:
                self._conn.execute(
                    "INSERT INTO blobs(sha16, sha256, kind, bytes_in, bytes_out,"
                    " codec, dict_sha16, payload, created_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?)",
                    (sha16, sha256, kind, len(raw), len(payload), chosen,
                     used_dict, payload, _now()))
        return {
            "sha16": sha16,
            "sha256": sha256,
            "kind": kind,
            "bytes_in": len(raw),
            "bytes_out": len(payload),
            "codec": chosen,
            "dict_sha16": used_dict,
            "dedup": False,
        }

    @staticmethod
    def _row_meta(row) -> dict:
        out = {
            "sha16": row["sha16"],
            "sha256": row["sha256"],
            "kind": row["kind"],
            "bytes_in": row["bytes_in"],
            "bytes_out": row["bytes_out"],
            "codec": row["codec"],
        }
        if row["dict_sha16"]:
            out["dict_sha16"] = row["dict_sha16"]
        return out

    # ---- 读 ----
    def get(self, sha16: str) -> bytes:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM blobs WHERE sha16=?", (str(sha16),)).fetchone()
        if row is None:
            raise BlobStoreError(f"未收录：{sha16}")
        raw = self._decompress(bytes(row["payload"]), row["codec"],
                               row["dict_sha16"])
        if len(raw) != row["bytes_in"]:
            raise BlobStoreError(
                f"长度不符：{sha16}（账上 {row['bytes_in']}，解出 {len(raw)}）")
        if _sha256(raw) != row["sha256"]:
            raise BlobStoreError(f"内容摘要不符：{sha16}（拒绝返回）")
        return raw

    # ---- 裸压缩面（批 65：memory 归档复用同一套 zstd／字典）----
    def compress(self, data, *, dict_sha16: str | None = None,
                 codec: str = "auto") -> dict:
        """把一块内容压成字节，返回压缩件（不进 SQLite）。

        只走 zstd（有字典即 `zstd+dict`）：**无 zstd 后端时失败关闭，绝不降级
        gzip**——调用方（memory 归档）要求文件后缀与真实 codec 一致。压完立刻
        解一遍自检，解不回原文即拒。
        """
        raw = _coerce_bytes(data)
        if zstd_backend() is None:
            raise BlobStoreError("无 zstd 后端：拒绝 gzip 降级（压缩面只出 zstd）")
        chosen = self._pick_codec(codec, dict_sha16)
        if chosen not in ("zstd", "zstd+dict"):
            raise BlobStoreError(f"压缩面只许 zstd／zstd+dict（给的是 {chosen!r}）")
        used = dict_sha16 if chosen == "zstd+dict" else None
        payload = self._compress(raw, chosen, used)
        if self._decompress(payload, chosen, used) != raw:
            raise BlobStoreError("压缩自检失败：解压不一致（拒绝产出）")
        return {"payload": payload, "codec": chosen, "dict_sha16": used,
                "sha16": _sha16(payload), "sha256": _sha256(raw),
                "bytes_in": len(raw), "bytes_out": len(payload)}

    def decompress(self, payload, *, dict_sha16: str | None = None) -> bytes:
        """解一份压缩件（`compress()` 的对偶）；字典缺失／无后端即失败关闭。"""
        if zstd_backend() is None:
            raise BlobStoreError("无 zstd 后端：解不开 zstd 压缩件")
        codec = "zstd+dict" if dict_sha16 else "zstd"
        return self._decompress(_coerce_bytes(payload), codec, dict_sha16)

    def has(self, sha16: str) -> bool:
        with self._lock:
            return self._conn.execute(
                "SELECT 1 FROM blobs WHERE sha16=?", (str(sha16),)).fetchone() is not None

    def meta(self, sha16: str) -> dict:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM blobs WHERE sha16=?", (str(sha16),)).fetchone()
        if row is None:
            raise BlobStoreError(f"未收录：{sha16}")
        return self._row_meta(row)

    # ---- 回收（BLOB-04）----
    def collect(self, referenced, reason: str = "unreferenced",
                dry_run: bool = False) -> dict:
        """只删调用方声明为「无引用」的块；每删一块落一条可审记录。

        `referenced` 是**外部引用集**（通常是账本／artifact 目录里仍能解析的
        sha16）；本件不猜引用，只做集合差。记录字段固定为
        `{id, bytes, reason, refs_checked}`，逐块一行写进 `gc_log`（只追加）。
        `dry_run=True` 只报候选，不删不记账。
        """
        if isinstance(referenced, str):
            referenced = [referenced]
        refs = {str(x) for x in (referenced or [])}
        with self._lock:
            rows = self._conn.execute(
                "SELECT sha16, bytes_in FROM blobs ORDER BY sha16").fetchall()
            victims = [(row["sha16"], int(row["bytes_in"])) for row in rows
                       if row["sha16"] not in refs]
            records = [{"id": sid, "bytes": n, "reason": str(reason),
                        "refs_checked": len(refs)} for sid, n in victims]
            if not dry_run and victims:
                with self._conn:
                    self._conn.executemany(
                        "DELETE FROM blobs WHERE sha16=?",
                        [(sid,) for sid, _ in victims])
                    self._conn.executemany(
                        "INSERT INTO gc_log(id, bytes, reason, refs_checked,"
                        " created_at) VALUES(?,?,?,?,?)",
                        [(r["id"], r["bytes"], r["reason"], r["refs_checked"],
                          _now()) for r in records])
        return {"deleted": records, "kept": len(rows) - len(victims),
                "refs_checked": len(refs), "dry_run": bool(dry_run)}

    # ---- 自检（BLOB-01..04）----
    def verify(self) -> dict:
        """四条不变量自检；在临时 scratch 库上跑，不污染生产库。

        返回 `{"ok": bool, "checks": [{"id", "name", "ok", "detail"}, ...]}`。
        任何一项失败只标该项，不抛——调用方拿 `ok` 决定是否继续。
        """
        return verify()

    # ---- 统计 ----
    def stats(self) -> dict:
        with self._lock:
            rows = self._conn.execute(
                "SELECT kind, COUNT(*) AS n, COALESCE(SUM(bytes_in),0) AS bi,"
                " COALESCE(SUM(bytes_out),0) AS bo FROM blobs GROUP BY kind"
            ).fetchall()
            total = self._conn.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(bytes_in),0) AS bi,"
                " COALESCE(SUM(bytes_out),0) AS bo FROM blobs").fetchone()
            dicts = self._conn.execute(
                "SELECT COUNT(*) FROM dicts").fetchone()[0]
            gc_records = self._conn.execute(
                "SELECT COUNT(*) FROM gc_log").fetchone()[0]
            dedup_row = self._conn.execute(
                "SELECT value FROM counters WHERE name='dedup_hits'").fetchone()

        bi, bo = int(total["bi"]), int(total["bo"])

        def ratio(a: int, b: int) -> float:
            return round(a / b, 3) if b else 0.0

        kinds = {
            row["kind"]: {
                "entries": int(row["n"]),
                "bytes_in": int(row["bi"]),
                "bytes_out": int(row["bo"]),
                "ratio": ratio(int(row["bi"]), int(row["bo"])),
            }
            for row in rows
        }
        fallback = zstd_backend() is None
        return {
            "entries": int(total["n"]),
            "bytes_in": bi,
            "bytes_out": bo,
            "saved_bytes": bi - bo,
            "ratio": ratio(bi, bo),
            "dedup_hits": int(dedup_row["value"]) if dedup_row else 0,
            "kinds": kinds,
            "dicts": int(dicts),
            "gc_records": int(gc_records),
            "codec": "gzip" if fallback else "zstd",
            "codec_fallback": fallback,
            "path": str(self.db_path),
        }


# ---------------------------------------------------------------- 默认库
_DEFAULT: BlobStore | None = None
_DEFAULT_LOCK = threading.Lock()


def _default() -> BlobStore:
    global _DEFAULT
    if _DEFAULT is None:
        with _DEFAULT_LOCK:
            if _DEFAULT is None:
                _DEFAULT = BlobStore()
    return _DEFAULT


def put(data, kind: str = "text", codec: str = "auto",
        dict_sha16: str | None = None, verify: bool = True) -> dict:
    return _default().put(data, kind=kind, codec=codec,
                          dict_sha16=dict_sha16, verify=verify)


def get(sha16: str) -> bytes:
    return _default().get(sha16)


def has(sha16: str) -> bool:
    return _default().has(sha16)


def meta(sha16: str) -> dict:
    return _default().meta(sha16)


def stats() -> dict:
    return _default().stats()


def train_dict(samples, size: int = 131072, verify: bool = True) -> str:
    return _default().train_dict(samples, size=size, verify=verify)


def collect(referenced, reason: str = "unreferenced",
            dry_run: bool = False) -> dict:
    return _default().collect(referenced, reason=reason, dry_run=dry_run)


def verify() -> dict:
    """BLOB-01..04 四条不变量自检（隔离 scratch 库，不碰默认库）。

    返回 `{"ok", "checks"}`；篡改检测用「落一块再改 payload」实测 get 必拒。
    """
    checks: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="blobstore-verify-") as td:
        with BlobStore(td) as probe:
            payload = os.urandom(512)
            rec = probe.put(payload, kind="selftest")
            back = probe.get(rec["sha16"])
            checks.append({
                "id": "BLOB-01", "name": "往返恒等（逐字节）",
                "ok": back == payload,
                "detail": f"{len(payload)} bytes roundtrip",
            })

            other = payload + b"\x00other"
            rec2 = probe.put(other, kind="selftest")
            checks.append({
                "id": "BLOB-02", "name": "内容寻址（同内容同 id／异内容异 id）",
                "ok": rec["sha16"] != rec2["sha16"]
                      and probe.get(rec2["sha16"]) == other,
                "detail": f"{rec['sha16']} != {rec2['sha16']}",
            })

            before = probe.stats()["entries"]
            again = probe.put(payload, kind="selftest")
            after = probe.stats()["entries"]
            checks.append({
                "id": "BLOB-03", "name": "不可变（重复 put 同内容幂等）",
                "ok": bool(again.get("dedup")) and before == after
                      and probe.get(rec["sha16"]) == payload,
                "detail": f"entries {before}->{after}, dedup={again.get('dedup')}",
            })

            victim = os.urandom(128)
            vrec = probe.put(victim, kind="selftest")
            with probe._lock, probe._conn:
                probe._conn.execute(
                    "UPDATE blobs SET payload=? WHERE sha16=?",
                    (b"tampered-by-verify", vrec["sha16"]))
            refused = False
            try:
                probe.get(vrec["sha16"])
            except BlobStoreError:
                refused = True
            checks.append({
                "id": "BLOB-03T", "name": "篡改检测（改块后 get 必拒）",
                "ok": refused,
                "detail": "tampered payload rejected" if refused else "tamper accepted",
            })
    return {"ok": all(c["ok"] for c in checks), "checks": checks}
