"""SDD 文档层（docstore）——spec／裁决／包清单走同一套内容寻址存储。

薄接口，不另造压缩：正文交给 `blobstore`（zstd＋字典＋去重），本件只存
「这是哪类文档、什么版本、谁写的」这些元数据，并提供三件 SDD 常要的动作：

  · `put_doc` / `get_doc`：按内容寻址存取；
  · `diff_docs(a, b)`：两份文档的行级 unified diff（审 spec 变更用）；
  · `manifest(doc_shas)`：把「这个包基于哪几版 spec 编的」钉成一张清单，
    清单本身也有 sha16——包清单里只记这个指纹，就能反查回每一版原文。

存储：同一个 blobstore 根目录下的 `docs.sqlite`：

    docs(sha16, kind, meta, created_at, PRIMARY KEY(sha16, kind))

同一份正文可以同时是 spec 与 wiki（不同 kind 各一行），正文只落一份。
kind 是闭集（`KINDS`），不认识即拒——免得「临时随手一个 kind」把清单面弄脏。
"""
from __future__ import annotations

import difflib
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .blobstore import BlobStore
from .canon import canonical_json, sha16 as canon_sha16

ENV_DIR = "SIH_DOCSTORE_DIR"
DB_NAME = "docs.sqlite"
KINDS = ("spec", "adr", "ruling", "pack-manifest", "wiki")


class DocStoreError(Exception):
    """文档层失败：kind 不认识、文档没收录、清单引用了缺件。"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(text) -> str:
    if isinstance(text, bytes):
        return text.decode("utf-8")
    return str(text)


class DocStore:
    def __init__(self, root: str | Path | None = None,
                 blobs: BlobStore | None = None):
        if root is None:
            env = os.environ.get(ENV_DIR) or os.environ.get("SIH_BLOBSTORE_DIR")
            root = Path(env).expanduser() if env else Path("~/.local/share/sih/blobs")
        self.root = Path(root).expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.blobs = blobs or BlobStore(self.root)
        self.db_path = self.root / DB_NAME
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            with self._conn:
                self._conn.execute(
                    "CREATE TABLE IF NOT EXISTS docs("
                    "sha16 TEXT NOT NULL, kind TEXT NOT NULL,"
                    "meta TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL,"
                    "PRIMARY KEY(sha16, kind))")
                self._conn.execute(
                    "CREATE INDEX IF NOT EXISTS docs_kind ON docs(kind)")

    def close(self) -> None:
        with self._lock:
            self._conn.close()
            self.blobs.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- 写 ----
    def put_doc(self, text, kind: str = "spec", meta: dict | None = None,
                codec: str = "auto") -> dict:
        if kind not in KINDS:
            raise DocStoreError(f"不认识的文档 kind：{kind!r}（闭集：{KINDS}）")
        if meta is not None and not isinstance(meta, dict):
            raise DocStoreError("meta 必须是 dict")
        body = _text(text)
        raw = body.encode("utf-8")
        stored = self.blobs.put(raw, kind=kind, codec=codec)
        meta_json = canonical_json(meta or {})
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO docs(sha16, kind, meta, created_at) VALUES(?,?,?,?)"
                " ON CONFLICT(sha16, kind) DO UPDATE SET meta=excluded.meta",
                (stored["sha16"], kind, meta_json, _now()))
        return {
            "sha16": stored["sha16"],
            "kind": kind,
            "meta": meta or {},
            "bytes_in": stored["bytes_in"],
            "bytes_out": stored["bytes_out"],
            "codec": stored["codec"],
            "dedup": stored.get("dedup", False),
        }

    # ---- 读 ----
    def get_doc(self, sha16: str, kind: str | None = None) -> dict:
        with self._lock:
            if kind is None:
                rows = self._conn.execute(
                    "SELECT * FROM docs WHERE sha16=? ORDER BY kind",
                    (str(sha16),)).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM docs WHERE sha16=? AND kind=?",
                    (str(sha16), kind)).fetchall()
        if not rows:
            raise DocStoreError(f"文档未收录：{sha16}"
                                + (f"（kind={kind}）" if kind else ""))
        row = rows[0]
        raw = self.blobs.get(str(sha16))
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocStoreError(f"文档不是 UTF-8：{sha16}（{exc}）") from exc
        return {
            "sha16": row["sha16"],
            "kind": row["kind"],
            "meta": json.loads(row["meta"] or "{}"),
            "text": text,
            "bytes": raw,
            "created_at": row["created_at"],
            "kinds": [r["kind"] for r in rows],
        }

    def list_docs(self, kind: str | None = None) -> list[dict]:
        if kind is not None and kind not in KINDS:
            raise DocStoreError(f"不认识的文档 kind：{kind!r}（闭集：{KINDS}）")
        with self._lock:
            if kind is None:
                rows = self._conn.execute(
                    "SELECT * FROM docs ORDER BY created_at, sha16, kind"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM docs WHERE kind=? ORDER BY created_at, sha16",
                    (kind,)).fetchall()
        return [{
            "sha16": row["sha16"],
            "kind": row["kind"],
            "meta": json.loads(row["meta"] or "{}"),
            "created_at": row["created_at"],
        } for row in rows]

    # ---- 比对 ----
    def diff_docs(self, sha_a: str, sha_b: str, context: int = 3) -> str:
        left = self.get_doc(sha_a)["text"]
        right = self.get_doc(sha_b)["text"]
        diff = difflib.unified_diff(
            left.splitlines(keepends=True),
            right.splitlines(keepends=True),
            fromfile=f"a/{sha_a}", tofile=f"b/{sha_b}", n=int(context))
        return "".join(diff)

    # ---- 包清单 ----
    def manifest(self, doc_shas) -> dict:
        """把一组文档钉成清单：每条带 kind／version／sha16，清单自身也有指纹。"""
        docs = []
        seen = set()
        for sha in doc_shas:
            sha = str(sha)
            if sha in seen:
                continue
            seen.add(sha)
            meta = self.blobs.meta(sha) if self.blobs.has(sha) else None
            if meta is None:
                raise DocStoreError(f"清单引用了未收录文档：{sha}")
            with self._lock:
                rows = self._conn.execute(
                    "SELECT kind, meta FROM docs WHERE sha16=? ORDER BY kind",
                    (sha,)).fetchall()
            kinds = [{"kind": row["kind"],
                      "meta": json.loads(row["meta"] or "{}")}
                     for row in rows]
            docs.append({
                "sha16": sha,
                "kind": meta["kind"],
                "kinds": [entry["kind"] for entry in kinds],
                "version": next(
                    (entry["meta"].get("version") for entry in kinds
                     if entry["meta"].get("version") is not None), None),
                "meta": kinds[0]["meta"] if kinds else {},
                "bytes_in": meta["bytes_in"],
            })
        docs.sort(key=lambda d: d["sha16"])
        payload = {"v": 1, "docs": docs}
        return {"docs": docs, "sha16": canon_sha16(canonical_json(payload))}


# ---------------------------------------------------------------- 默认库
_DEFAULT: DocStore | None = None
_DEFAULT_LOCK = threading.Lock()


def _default() -> DocStore:
    global _DEFAULT
    if _DEFAULT is None:
        with _DEFAULT_LOCK:
            if _DEFAULT is None:
                _DEFAULT = DocStore()
    return _DEFAULT


def put_doc(text, kind: str = "spec", meta: dict | None = None,
            codec: str = "auto") -> dict:
    return _default().put_doc(text, kind=kind, meta=meta, codec=codec)


def get_doc(sha16: str, kind: str | None = None) -> dict:
    return _default().get_doc(sha16, kind=kind)


def list_docs(kind: str | None = None) -> list[dict]:
    return _default().list_docs(kind=kind)


def diff_docs(sha_a: str, sha_b: str, context: int = 3) -> str:
    return _default().diff_docs(sha_a, sha_b, context=context)


def manifest(doc_shas) -> dict:
    return _default().manifest(doc_shas)
