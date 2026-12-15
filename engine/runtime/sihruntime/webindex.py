"""自研搜索索引——爬虫／索引／排序三层，全部标准库（sqlite3 FTS5）。

为什么不是「部署一个聚合器」：`local` 后端查的是**我们自己建的那份索引**，
不代理别人的搜索引擎。爬虫只抓用户显式加进来的源；索引落在用户目录，仓里
不存索引文件。

三层：
  爬虫层  add（url／sitemap／dir／seed）→ crawl（增量、去重、守 robots）
  索引层  SQLite 表 docs（只存 body_sha16）＋ FTS5 contentless（倒排）
  排序层  bm25 归一 ＋ 加权词覆盖 ＋ 标题命中 ＋ 域可信度 ＋ 新鲜度

正文存放（批 61）：正文压进卷旁的 blobstore（`<卷名>.blobs/`，zstd＋可选
训练字典），`docs` 只留 `body_sha16`；检索时按 sha16 取回、缺失即报错。
FTS 用 `content=''`（contentless）＋ `rowid＝docs.id`：倒排只存一份，正文
不再被 FTS 影子表抄第二遍；snippet 本来就是 Python 从正文截的，不受影响。
链接图（批 61）：不再落逐边 `page_links`，改 `doc_links` 每页一行压缩邻接
（zstd／gzip 一块）；检索不读它，只有爬虫扩散时 `_unpack_targets` 按需解包，
`webindex rebuild-links` 可重建。

抓取红线：
  · 尊重 robots.txt（urllib.robotparser）与 Crawl-delay；
  · 单域名并发 1、间隔 ≥1 秒（本实现串行，天然并发 1）；
  · 单次 crawl 页数默认上限 200、深度默认 2、单页体积上限 2MB；
  · 只收 text/html／text/plain／text/markdown，其余跳过并落账；
  · URL 规范化（去 fragment、去 utm_*），同内容 sha16 去重；
  · 每次抓取写 crawl_log（url、status、bytes、sha16、时间、结果）。

批 49 抓取／排序接线（BATCH49-CRAWL.md）：
  · 链接扩散：种子页与 sitemap 根页都从正文 `<a href>` BFS 同域扩散，
    深度 ≤ max_depth、页数 ≤ max_pages；链接集合落 `doc_links`（压缩邻接）；
  · 增量：crawl_log.visited_at 记最后一次成功抓取；未过
    `crawl.revisit_days`（默认 7 天）的 URL 不重抓，但**仍沿上次记下的
    链接继续扩散**（所以新增页只要被重抓的页链到就能发现）；
  · 排序：`rank.half_life_days`／`trust`／`trust_boost`／`title_boost`
    从包配置进打分（见 `_rank_config`），归一方式见 `local_search` 文档。

索引位置：默认 ~/.local/share/sih/webindex.sqlite；SIH_WEBINDEX_PATH 可覆盖。
包卷位置：SIH_WEBINDEX_DIR（默认 ~/.local/share/sih/）＋ webindex-<leaf>.sqlite；
`pack=` 参数把 lang／pack 两列与 pack_meta 写进卷，供跨包检索过滤与对表。
域可信度白名单：SIH_WEBINDEX_TRUST=example.com,docs.example.org（默认中性）。
"""
from __future__ import annotations

import gzip
import html
import html.parser
import json
import math
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from .canon import sha16
from . import blobstore as _blobs
from . import termcodec as _termcodec

MAX_PAGE_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_PAGES = 200
DEFAULT_DEPTH = 2
DEFAULT_REVISIT_DAYS = 7.0
DEFAULT_SITEMAP_MAX_ENTRIES = 5000
DEFAULT_HALF_LIFE_DAYS = 30.0
DEFAULT_TITLE_BOOST = 0.5
DEFAULT_TRUST_BOOST = 0.2
#: 加权词覆盖在总分里的系数（查询侧标识符 token 权重 ×3，见 `_query_terms`）。
COVERAGE_BOOST = 1.0
MIN_INTERVAL = 1.0
FETCH_TIMEOUT = 15
MAX_REDIRECTS = 3
USER_AGENT = "sih-webindex/1.0"
ALLOWED_TYPES = ("text/html", "application/xhtml+xml",
                 "text/plain", "text/markdown", "text/x-markdown")
TEXT_SUFFIXES = {".html": "text/html", ".htm": "text/html",
                 ".txt": "text/plain", ".md": "text/markdown",
                 ".markdown": "text/markdown"}
#: 目录遍历时跳过的目录（SPEC §2.1）。
SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "__pycache__"})
#: 建卷时允许的分词器闭集（jieba 未实现，加载器会拒）。
TOKENIZERS = ("unicode61", "trigram")

#: 批 72：词表（termcodec）——建索引与查询共用同一份，版本不符／缺件即失败关闭。
TERMS_LIMIT = 2000          # 统计生成时的词表上限
TERMS_MIN_FREQ = 2          # 统计生成的最低词频
TERMS_WIDTH = 3             # 标记 id 零填充宽度（`t007` 4 字符，trigram 可索引）
TERMS_META_KEY = "terms_sha16"
TERMS_PAYLOAD_KEY = "terms"
TERMS_VERSION_KEY = "terms_version"
TERMS_SOURCE_KEY = "terms_source"
TERMS_STATS_KEY = "terms_stats"
TERMS_FILE = "terms.toml"

#: 英文停用词（只用于打分权重置 0，**不删原词、不改查询字符串**）。
STOPWORDS_EN = frozenset("""
a an the and or but with as of to in on at for from by is are was were be
been being this that these those it its if then than so such not no do does
did can could should would may might will shall have has had i you he she we
they what which who whom whose when where why how all any both each few more
most other some only own same too very just about into over after before
under again further once here there also than upon within without between
during through above below up down out off
""".split())

#: 中文虚词（整段 CJK 只由这些字组成时才视为停用；不做分词）。
STOPWORDS_ZH_CHARS = frozenset(
    "的了和在与及或也就都而被把对从到为用由中上下里吗呢吧啊呀这那"
    "请说明什怎如何是否能否可以给出列出解释指出对比多少谁")

#: 测试可替换的时间／睡眠钩子（生产行为不变）。
_sleep = time.sleep
_monotonic = time.monotonic


class WebIndexError(Exception):
    """索引层错误（缺索引、SQLite 坏、源不存在等）。"""


class TermsError(WebIndexError):
    """词表错误：缺件／损坏／版本不符／摘要不符——一律失败关闭，不静默降级。"""


_BASE_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  locator TEXT NOT NULL,
  include TEXT,
  exclude TEXT,
  requires_auth INTEGER NOT NULL DEFAULT 0,
  pack TEXT NOT NULL DEFAULT '',
  lang TEXT NOT NULL DEFAULT '',
  max_depth INTEGER,
  added_at TEXT NOT NULL,
  updated_at TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  note TEXT,
  UNIQUE(kind, locator)
);
CREATE TABLE IF NOT EXISTS docs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER,
  url TEXT NOT NULL UNIQUE,
  domain TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  body_sha16 TEXT NOT NULL DEFAULT '',
  content_sha16 TEXT NOT NULL UNIQUE,
  lang TEXT NOT NULL DEFAULT '',
  pack TEXT NOT NULL DEFAULT '',
  fetched_at TEXT NOT NULL,
  published TEXT
);
CREATE TABLE IF NOT EXISTS crawl_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER,
  url TEXT NOT NULL,
  status INTEGER NOT NULL DEFAULT 0,
  bytes INTEGER NOT NULL DEFAULT 0,
  sha16 TEXT NOT NULL DEFAULT '',
  at TEXT NOT NULL,
  visited_at TEXT NOT NULL DEFAULT '',
  outcome TEXT NOT NULL,
  note TEXT
);
CREATE TABLE IF NOT EXISTS doc_links (
  source_id INTEGER NOT NULL DEFAULT 0,
  from_url TEXT NOT NULL,
  targets BLOB NOT NULL,
  seen_at TEXT NOT NULL,
  PRIMARY KEY(source_id, from_url)
);
CREATE TABLE IF NOT EXISTS doc_terms (
  doc_id INTEGER PRIMARY KEY,
  terms_sha16 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pack_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

#: 兼容旧调用方：默认分词器的完整建表脚本（真正建卷走 `_connect` 的参数化路径）。
SCHEMA = _BASE_SCHEMA + (
    "CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5("
    "title, body, content='', contentless_delete=1, tokenize='unicode61');"
    "CREATE VIRTUAL TABLE IF NOT EXISTS docs_vocab USING fts5vocab(docs_fts, 'row');"
)

#: 正文只进 blobstore：FTS 用 contentless（`content=''`）＋ rowid＝docs.id。
#: `contentless_delete=1` 让删除走普通 `DELETE ... WHERE rowid=?`（SQLite ≥3.43），
#: 不必把原文再喂回 FTS 做 'delete' 指令。
_FTS_SQL = ("CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5("
            "title, body, content='', contentless_delete=1, "
            "tokenize='{tokenizer}')")
#: 迁移期老卷（正文还在 docs.body）用 external content，先删影子副本再搬正文。
_FTS_EXTERNAL_SQL = ("CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5("
                     "title, body, content='docs', content_rowid='id', "
                     "tokenize='{tokenizer}')")
_VOCAB_SQL = "CREATE VIRTUAL TABLE IF NOT EXISTS docs_vocab USING fts5vocab(docs_fts, 'row')"

#: 老卷补列（批 42 建的卷没有 lang／pack／include 等列）。
_ADD_COLUMNS = {
    "docs": {"lang": "TEXT NOT NULL DEFAULT ''",
             "pack": "TEXT NOT NULL DEFAULT ''",
             "body_sha16": "TEXT NOT NULL DEFAULT ''"},
    "sources": {"include": "TEXT", "exclude": "TEXT",
                "requires_auth": "INTEGER NOT NULL DEFAULT 0",
                "pack": "TEXT NOT NULL DEFAULT ''",
                "lang": "TEXT NOT NULL DEFAULT ''",
                "max_depth": "INTEGER"},
    "crawl_log": {"visited_at": "TEXT NOT NULL DEFAULT ''"},
}


def index_path() -> Path:
    """默认索引路径：SIH_WEBINDEX_PATH 优先，否则 ~/.local/share/sih/webindex.sqlite。

    这个口**只服务无包运行**（SPEC §5.6）；包卷走 `pack_path`，不许被
    环境变量串到同一卷。
    """
    override = (os.environ.get("SIH_WEBINDEX_PATH") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path(os.path.expanduser("~")) / ".local" / "share" / "sih" / "webindex.sqlite"


def pack_path(pack: str) -> Path:
    """包卷路径：SIH_WEBINDEX_DIR（默认 ~/.local/share/sih/）＋ webindex-<leaf>.sqlite。"""
    base = (os.environ.get("SIH_WEBINDEX_DIR") or "").strip()
    root = (Path(base).expanduser() if base
            else Path(os.path.expanduser("~")) / ".local" / "share" / "sih")
    return root / f"webindex-{pack}.sqlite"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}


def _fts_tokenizer(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name='docs_fts'").fetchone()
    if not row or not row[0]:
        return ""
    match = re.search(r"tokenize\s*=\s*'([^']+)'", str(row[0]), re.I)
    if match:
        return match.group(1)
    match = re.search(r"tokenize\s*=\s*\"([^\"]+)\"", str(row[0]), re.I)
    if match:
        return match.group(1)
    match = re.search(r"tokenize\s*=\s*([\w]+)", str(row[0]), re.I)
    return match.group(1) if match else ""


def _fts_mode(conn: sqlite3.Connection) -> str:
    """docs_fts 的正文模式：contentless／external／legacy（默认影子副本）。"""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name='docs_fts'").fetchone()
    if not row or not row[0]:
        return ""
    sql = str(row[0]).lower()
    if "content=''" in sql.replace(" ", "") or 'content=""' in sql.replace(" ", ""):
        return "contentless"
    if re.search(r"content\s*=", sql):
        return "external"
    return "legacy"


def _fts_docid_column(conn: sqlite3.Connection) -> str:
    """FTS 里能直接对上 docs.id 的列名（老卷是 doc_id，新卷是 rowid）。"""
    return "doc_id" if _fts_mode(conn) == "legacy" else "rowid"


# ---------------------------------------------------------------------------
# 正文 blobstore（批 61）：docs 只存 body_sha16，正文经 blobstore 取回
# ---------------------------------------------------------------------------
def _db_path(conn: sqlite3.Connection) -> Path | None:
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            if str(row[1]) == "main" and row[2]:
                return Path(str(row[2]))
    except sqlite3.Error:
        pass
    return None


_STORES: dict[str, _blobs.BlobStore] = {}
_STORES_LOCK = threading.Lock()


def _blob_store(conn: sqlite3.Connection | None = None) -> _blobs.BlobStore:
    """卷旁的压缩库：`<卷名>.blobs/`；`SIH_BLOBSTORE_DIR` 设了就用全局库。

    跟卷同放是为了测试/分发不串用户目录，也便于整包一起搬。
    """
    env = (os.environ.get(_blobs.ENV_DIR) or "").strip()
    if env:
        return _blobs._default()
    db = _db_path(conn) if conn is not None else None
    if db is None:
        return _blobs._default()
    root = db.with_name(db.name + ".blobs")
    key = str(root.resolve())
    with _STORES_LOCK:
        store = _STORES.get(key)
        if store is None:
            store = _blobs.BlobStore(root)
            _STORES[key] = store
        return store


def _store_body(body: str, conn: sqlite3.Connection | None = None,
                dict_sha16: str | None = None) -> str:
    """把正文压进 blobstore，返回 sha16；失败一律抛，不许静默降级。"""
    try:
        info = _blob_store(conn).put(str(body or "").encode("utf-8"),
                                     kind="text", dict_sha16=dict_sha16)
    except _blobs.BlobStoreError as exc:
        raise WebIndexError(f"正文写入 blobstore 失败：{exc}") from exc
    return str(info["sha16"])


def _load_body(sha16: str, conn: sqlite3.Connection | None = None) -> str:
    """按 sha16 取回正文；缺失／损坏／非 UTF-8 都明确报错（失败关闭）。"""
    sha = str(sha16 or "")
    if not sha:
        raise WebIndexError(
            "正文缺失：docs 行没有 body_sha16（卷未迁移或数据损坏）")
    try:
        data = _blob_store(conn).get(sha)
    except _blobs.BlobStoreError as exc:
        raise WebIndexError(
            f"正文 blob 缺失或损坏：{sha}（{exc}）；先跑 webindex migrate 修复") from exc
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WebIndexError(f"正文 blob 不是合法 UTF-8：{sha}") from exc


def _row_body(row, conn: sqlite3.Connection | None = None) -> str:
    """从查询行取正文：新卷走 body_sha16→blobstore，老卷直接读 body。"""
    keys = row.keys() if hasattr(row, "keys") else ()
    sha = row["body_sha16"] if "body_sha16" in keys else ""
    if sha:
        return _load_body(sha, conn)
    if "body" in keys and row["body"]:
        return str(row["body"])
    raise WebIndexError("正文缺失：文档行既没有 body_sha16 也没有 body")


# ---------------------------------------------------------------------------
# 链接图（批 61）：每页一行压缩邻接，扩散时按需解包
# ---------------------------------------------------------------------------
_LINK_ZSTD = b"\x01"
_LINK_GZIP = b"\x02"
_LINK_RAW = b"\x00"


def _pack_targets(targets: list[str]) -> bytes:
    """一页的出链压成一块：zstd（有就用）／gzip 兜底，带 1 字节魔数。"""
    raw = "\n".join(dict.fromkeys(item for item in targets if item)).encode("utf-8")
    backend = _blobs.zstd_backend()
    if backend is not None:
        try:
            return _LINK_ZSTD + backend.compress(raw, 9, None)
        except Exception:  # noqa: BLE001 —— 压不了就走 gzip，不丢图
            pass
    return _LINK_GZIP + gzip.compress(raw, compresslevel=6, mtime=0)


def _unpack_targets(blob) -> list[str]:
    """解一页的出链块；格式不认／缺后端 → 明确报错，不返回空图冒充成功。"""
    if not blob:
        return []
    data = bytes(blob)
    magic, payload = data[:1], data[1:]
    if magic == _LINK_ZSTD:
        backend = _blobs.zstd_backend()
        if backend is None:
            raise WebIndexError("链接图是 zstd 压的，但本机没有 zstd 后端")
        try:
            raw = backend.decompress(payload, None)
        except Exception as exc:  # noqa: BLE001
            raise WebIndexError(f"链接图损坏：{exc}") from exc
    elif magic == _LINK_GZIP:
        try:
            raw = gzip.decompress(payload)
        except OSError as exc:
            raise WebIndexError(f"链接图损坏：{exc}") from exc
    elif magic == _LINK_RAW:
        raw = payload
    else:
        raise WebIndexError("链接图格式不认识（魔数缺失）")
    return [line for line in raw.decode("utf-8").split("\n") if line]


def read_pack_meta(path: str | Path) -> dict:
    """读卷的 pack_meta（只读，不建文件）；没有这张表或没写过返回 {}。"""
    db = Path(path).expanduser()
    if not db.is_file():
        raise WebIndexError(f"卷不存在：{db}")
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise WebIndexError(f"打不开卷：{db}（{exc}）") from exc
    try:
        rows = conn.execute("SELECT key, value FROM pack_meta").fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {str(key): str(value) for key, value in rows}


def _write_pack_meta(conn: sqlite3.Connection, pack: str, tokenizer: str,
                     schema_version, score_kind: str) -> None:
    try:
        rows = dict(conn.execute("SELECT key, value FROM pack_meta").fetchall())
    except sqlite3.Error:
        rows = {}
    current = rows.get("pack_name")
    if current and current != pack:
        raise WebIndexError(
            f"卷已属于包 {current!r}，不能当 {pack!r} 的卷用：{pack_path(pack)}")
    wanted = {"pack_name": pack, "tokenizer": tokenizer,
              "schema_version": str(schema_version),
              "score_kind": score_kind or "bm25"}
    if "built_at" not in rows:
        wanted["built_at"] = _now()
    for key, value in wanted.items():
        if rows.get(key) != value:
            conn.execute("INSERT OR REPLACE INTO pack_meta(key, value) "
                         "VALUES(?,?)", (key, value))


# ---------------------------------------------------------------------------
# 词表（批 72）：建索引与查询共用同一份 termcodec 词表
# ---------------------------------------------------------------------------
def _meta_rows(conn: sqlite3.Connection) -> dict:
    """读 pack_meta；老卷没这张表＝空表（＝旧库，走老路径）。"""
    try:
        return {str(key): str(value) for key, value in
                conn.execute("SELECT key, value FROM pack_meta").fetchall()}
    except sqlite3.Error:
        return {}


def _words_sha16(words) -> str:
    """规范词汇表指纹：id 结构只由这份词表决定（顺序敏感，先规范排序）。"""
    return sha16(json.dumps(list(words), ensure_ascii=False))


def _terms_payload(vocab) -> tuple[str, str]:
    """词表 → (canonical JSON 串, sha16)。同一份词表必得同一摘要。

    批 74：payload 只存**一份**规范词汇表（`words[]`，按 utf-8 字节序）＋它的
    指纹 `vocab_sha16`＋`id_rule`。id 从 `words[]` 的序位派生，索引侧与查询侧
    重建必得同一 id。别名另存 `aliases`（只影响匹配，不影响 id）。大小写变体
    不再靠小写别名，而由编码器统一折叠（`Patch`／`patch`／`PATCH` 同一 id）。
    """
    entries = _termcodec.normalize_vocab(vocab)
    words = _termcodec.canonical_words(entries)
    owner_of = {word.casefold(): word for word in words}
    alias_map: dict[str, list[str]] = {}
    for canonical, aliases in entries:
        canonical = str(canonical)
        if not canonical:
            continue
        owner = owner_of.get(canonical.casefold())
        if owner is None:
            continue
        bucket = alias_map.setdefault(owner, [])
        for alias in aliases:
            alias = str(alias)
            if alias and alias != owner and alias not in bucket:
                bucket.append(alias)
    aliases_out = {word: sorted(alias_map[word],
                                key=lambda item: item.encode("utf-8"))
                   for word in sorted(alias_map,
                                      key=lambda item: item.encode("utf-8"))}
    vocab_sha = _words_sha16(words)
    payload = json.dumps(
        {"v": _termcodec.VERSION, "name": "webindex-terms",
         "id_rule": _termcodec.ID_RULE, "vocab_sha16": vocab_sha,
         "words": words, "aliases": aliases_out},
        ensure_ascii=False, sort_keys=True)
    return payload, sha16(payload)


def _parse_terms(payload: str, expected_sha: str, version) -> _termcodec.TermCodec:
    """词表串 → 编码器；摘要／版本／结构任何一项不符都失败关闭。

    批 74：新 payload 必须有 `id_rule=="sorted-v1"` 且 `vocab_sha16` 与
    `words[]` 重算一致。旧 payload（无 `id_rule`、走 `terms` 字段）仍可读，
    标记 `legacy` 并按旧登记序建码器——旧索引不因升级而查不了。
    """
    if not payload:
        raise TermsError("词表缺失：卷声明了 terms_sha16 但没存词表（失败关闭）")
    if sha16(payload) != str(expected_sha or ""):
        raise TermsError("词表损坏：terms 内容与 terms_sha16 不符（失败关闭）")
    try:
        data = json.loads(payload)
        frame_version = int(data.get("v", -1))
    except Exception as exc:  # noqa: BLE001 —— 结构坏一律拒，不猜
        raise TermsError(f"词表结构损坏：{exc}") from exc
    if version is not None and int(version) != frame_version:
        raise TermsError(
            f"词表版本不符：卷 terms_version={version}，词表 v={frame_version}")
    if frame_version != _termcodec.VERSION:
        raise TermsError(
            f"词表版本不符：卷 v{frame_version}，本机 v{_termcodec.VERSION}（拒绝查询）")

    if "id_rule" not in data:
        # 旧卷：老 payload 只有 terms，id 按登记顺序；标 legacy 走老路径。
        try:
            rows = data["terms"]
            vocab = [(str(row[0]), [str(a) for a in (row[1] or [])])
                     for row in rows]
        except Exception as exc:  # noqa: BLE001
            raise TermsError(f"旧词表结构损坏：{exc}") from exc
        return _termcodec.TermCodec(vocab, version=frame_version,
                                    name="webindex-terms", id_rule="legacy")

    rule = str(data.get("id_rule") or "")
    if rule != _termcodec.ID_RULE:
        raise TermsError(
            f"id 规则不符：卷 {rule!r}，本机 {_termcodec.ID_RULE!r}（失败关闭）")
    try:
        words = data["words"]
        aliases = data.get("aliases") or {}
        if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
            raise TypeError("words 不是字符串列表")
        if not isinstance(aliases, dict):
            raise TypeError("aliases 不是对象")
        vocab_sha = str(data.get("vocab_sha16") or "")
    except Exception as exc:  # noqa: BLE001
        raise TermsError(f"词表结构损坏：{exc}") from exc
    if not vocab_sha:
        raise TermsError("词表缺 vocab_sha16（失败关闭）")
    if _words_sha16(words) != vocab_sha:
        raise TermsError("词表指纹不符：words 与 vocab_sha16 不一致（失败关闭）")
    if words != _termcodec.canonical_words(words):
        raise TermsError("词表不是规范序：words 未按 utf-8 排序／大小写折叠（失败关闭）")
    vocab = [(word, [str(a) for a in (aliases.get(word) or [])])
             for word in words]
    return _termcodec.TermCodec(vocab, version=frame_version,
                                name="webindex-terms")


def _read_terms(conn: sqlite3.Connection):
    """读卷里的词表 → (codec|None, meta)。无 terms_sha16＝旧库，返回 (None, meta)。

    声明了词表却缺件／损坏／版本不符 → 抛 `TermsError`（失败关闭，不静默降级）。
    """
    meta = _meta_rows(conn)
    sha = str(meta.get(TERMS_META_KEY) or "")
    if not sha:
        return None, meta
    codec = _parse_terms(meta.get(TERMS_PAYLOAD_KEY) or "", sha,
                         meta.get(TERMS_VERSION_KEY))
    return codec, meta


def _learn_terms(texts, limit: int = TERMS_LIMIT, min_freq: int = TERMS_MIN_FREQ,
                 seeds=()) -> list[tuple[str, list[str]]]:
    """从语料统计生成词表（高频中文 2–4 字词＋代码标识符，去停用词）。"""
    vocab = _termcodec.learn_vocab(texts, limit=max(1, int(limit)),
                                   seeds=seeds, min_freq=max(1, int(min_freq)))
    out: list[tuple[str, list[str]]] = []
    for surface, aliases in vocab:
        if not surface:
            continue
        if surface in set(seeds or ()):          # 种子强制留
            out.append((surface, aliases))
            continue
        if all(ch in STOPWORDS_ZH_CHARS for ch in surface):
            continue                              # 中文虚词整词是停用词
        if surface.lower() in STOPWORDS_EN:
            continue                              # 英文停用词
        out.append((surface, aliases))
    return out


def _terms_file(source=None, leaf=None) -> Path | None:
    """源的 `terms.toml`（先源目录，再包目录）；没有返回 None。"""
    candidates: list[Path] = []
    base = getattr(source, "path", None) if source is not None else None
    if base is not None:
        candidates.append(Path(base) / TERMS_FILE)
    if leaf is not None:
        candidates.append(Path(getattr(leaf, "path", "")).parent / TERMS_FILE)
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def _write_terms(conn: sqlite3.Connection, payload: str, sha: str,
                 source: str, codec: _termcodec.TermCodec) -> None:
    rows = {"terms_sha16": sha, "terms": payload,
            "terms_version": str(codec.version), "terms_source": source,
            "terms_id_rule": str(codec.id_rule)}
    for key, value in rows.items():
        conn.execute("INSERT OR REPLACE INTO pack_meta(key, value) VALUES(?,?)",
                     (key, value))


def _remask_docs(conn: sqlite3.Connection, codec: _termcodec.TermCodec,
                 sha: str, *, only_stale: bool = False) -> dict:
    """按词表重写 FTS 正文（原文仍只在 blobstore）；返回编码统计。"""
    done: set[int] = set()
    if only_stale:
        done = {int(row[0]) for row in conn.execute(
            "SELECT doc_id FROM doc_terms WHERE terms_sha16=?", (sha,))}
    stats = {"docs": 0, "skipped": 0, "replaced": 0, "saved_bytes": 0,
             "text_bytes_before": 0, "text_bytes_after": 0}
    rows = conn.execute(
        "SELECT id, title, body_sha16 FROM docs ORDER BY id").fetchall()
    for row in rows:
        doc_id = int(row["id"])
        if doc_id in done:
            stats["skipped"] += 1
            continue
        title = str(row["title"] or "")
        body = _load_body(row["body_sha16"], conn)
        local: dict = {}
        fts_title = codec.mask(title, TERMS_WIDTH, local, prefixes=True)
        fts_body = codec.mask(body, TERMS_WIDTH, local, prefixes=True)
        conn.execute("DELETE FROM docs_fts WHERE rowid=?", (doc_id,))
        conn.execute("INSERT INTO docs_fts(rowid, title, body) VALUES(?,?,?)",
                     (doc_id, fts_title, fts_body))
        conn.execute("INSERT OR REPLACE INTO doc_terms(doc_id, terms_sha16)"
                     " VALUES(?,?)", (doc_id, sha))
        stats["docs"] += 1
        stats["replaced"] += int(local.get("replaced") or 0)
        stats["saved_bytes"] += int(local.get("saved_bytes") or 0)
        stats["text_bytes_before"] += len((title + body).encode("utf-8"))
        stats["text_bytes_after"] += len((fts_title + fts_body).encode("utf-8"))
    return stats


def _finalize_terms(conn: sqlite3.Connection, *, terms=None, terms_path=None,
                    limit: int = TERMS_LIMIT, min_freq: int = TERMS_MIN_FREQ,
                    seeds=(), force: bool = False) -> dict:
    """定词表并重写 FTS：建索引侧的唯一入口（crawl 收尾 / rebuild-terms）。

    词表来源优先级：显式词表（dict／路径）→ `terms.toml` → 从卷内正文统计生成。
    """
    if terms is not None:
        vocab = _termcodec.load_vocab(terms)
        origin = "file"
    elif terms_path is not None and Path(terms_path).is_file():
        vocab = _termcodec.load_vocab(terms_path)
        origin = f"file:{Path(terms_path).name}"
    else:
        rows = conn.execute(
            "SELECT body_sha16 FROM docs ORDER BY id").fetchall()
        if not rows:
            # 空卷不写空词表（否则「有词表」与「无词表」混淆）。
            return {"status": "empty", "terms_sha16": "", "terms": 0,
                    "terms_source": "none", "terms_version": _termcodec.VERSION,
                    "docs": 0, "skipped": 0, "replaced": 0,
                    "saved_bytes": 0, "text_bytes_before": 0,
                    "text_bytes_after": 0}
        texts = [_load_body(row[0], conn) for row in rows]
        vocab = _learn_terms(texts, limit=limit, min_freq=min_freq, seeds=seeds)
        origin = "learned"
    payload, sha = _terms_payload(vocab)
    codec = _termcodec.TermCodec(vocab, version=_termcodec.VERSION,
                                 name="webindex-terms")
    meta = _meta_rows(conn)
    if not force and meta.get(TERMS_META_KEY) == sha:
        stats = _remask_docs(conn, codec, sha, only_stale=True)
        status = "unchanged" if stats["docs"] == 0 else "remasked"
    else:
        stats = _remask_docs(conn, codec, sha)
        status = "rebuilt"
    _write_terms(conn, payload, sha, origin, codec)
    report = {"status": status, "terms_sha16": sha,
              "terms": len(codec.words) if codec.words else len(vocab),
              "terms_source": origin, "terms_version": codec.version,
              "id_rule": codec.id_rule,
              "vocab_sha16": _words_sha16(codec.words) if codec.words else "",
              **stats}
    conn.execute("INSERT OR REPLACE INTO pack_meta(key, value) VALUES(?,?)",
                 (TERMS_STATS_KEY, json.dumps(
                     {key: report[key] for key in
                      ("docs", "replaced", "saved_bytes",
                       "text_bytes_before", "text_bytes_after")},
                     sort_keys=True)))
    return report


def rebuild_terms(path: str | Path | None = None, *, terms=None,
                  limit: int = TERMS_LIMIT, min_freq: int = TERMS_MIN_FREQ,
                  seeds=(), pack: str | None = None,
                  vacuum: bool = False) -> dict:
    """重建一卷的词表与 FTS（批 72）；旧库补词表也走这里。"""
    db = (Path(path).expanduser() if path
          else pack_path(pack) if pack else index_path())
    if not db.is_file():
        raise WebIndexError(f"卷不存在：{db}")
    limit = TERMS_LIMIT if limit is None else int(limit)
    min_freq = TERMS_MIN_FREQ if min_freq is None else int(min_freq)
    conn, db = _connect(db)
    try:
        with conn:
            report = _finalize_terms(conn, terms=terms, limit=limit,
                                     min_freq=min_freq, seeds=seeds,
                                     force=True)
        if vacuum:
            conn.execute("VACUUM")
        report["path"] = str(db)
        report["bytes"] = db.stat().st_size
        return report
    finally:
        conn.close()


def _connect(path: str | Path | None = None, *, tokenizer: str | None = None,
             pack: str | None = None, score_kind: str | None = None,
             schema_version=2) -> tuple[sqlite3.Connection, Path]:
    p = Path(path).expanduser() if path else index_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(p), timeout=15)
    except (OSError, sqlite3.Error) as exc:
        raise WebIndexError(f"打不开索引：{p}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.executescript(_BASE_SCHEMA)
            for table, columns in _ADD_COLUMNS.items():
                have = _columns(conn, table)
                for name, spec in columns.items():
                    if name not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {spec}")
            # 老卷（正文还在 docs.body）先降到 external content：删影子副本但不动正文；
            # 新卷正文只在 blobstore，FTS 走 contentless。
            has_body = "body" in _columns(conn, "docs")
            existing = conn.execute(
                "SELECT name FROM sqlite_master WHERE name='docs_fts'").fetchone()
            if existing is None:
                chosen = tokenizer or "unicode61"
                if chosen not in TOKENIZERS:
                    raise WebIndexError(
                        f"分词器未实现：{chosen}（已实现：{list(TOKENIZERS)}）")
                sql = _FTS_EXTERNAL_SQL if has_body else _FTS_SQL
                conn.execute(sql.format(tokenizer=chosen))
            else:
                built = _fts_tokenizer(conn)
                if tokenizer and built and tokenizer != built:
                    raise WebIndexError(
                        f"卷分词器不符：卷里是 {built}，包要求 {tokenizer}（换卷，不做原地迁移）")
                if _fts_mode(conn) == "legacy":
                    chosen = tokenizer or built or "unicode61"
                    conn.execute("DROP TABLE IF EXISTS docs_vocab")
                    conn.execute("DROP TABLE IF EXISTS docs_fts")
                    sql = _FTS_EXTERNAL_SQL if has_body else _FTS_SQL
                    conn.execute(sql.format(tokenizer=chosen))
                    if has_body:
                        conn.execute("INSERT INTO docs_fts(rowid,title,body) "
                                     "SELECT id,title,body FROM docs")
            conn.execute(_VOCAB_SQL)
            if pack:
                _write_pack_meta(conn, pack, tokenizer or "unicode61",
                                 schema_version, score_kind or "bm25")
    except sqlite3.Error as exc:
        conn.close()
        raise WebIndexError(
            f"建索引失败（需要 SQLite FTS5 支持）：{exc}") from exc
    except WebIndexError:
        conn.close()
        raise
    return conn, p



# ---------------------------------------------------------------------------
# URL 规范化
# ---------------------------------------------------------------------------
def normalize_url(url: str) -> str:
    """去 fragment、去 utm_*、小写 scheme/host、补根路径；非 http(s) 返回空串。"""
    text = str(url or "").strip()
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        return ""
    host = (parts.hostname or "").lower()
    if not host:
        return ""
    port = parts.port
    netloc = host
    if port and not ((scheme == "http" and port == 80)
                     or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    pairs = [(key, value) for key, value in
             urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if not key.lower().startswith("utm_")]
    query = urllib.parse.urlencode(pairs)
    path = parts.path or "/"
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def _domain(url: str) -> str:
    return (urllib.parse.urlsplit(url).hostname or "").lower()


# ---------------------------------------------------------------------------
# HTML → 标题／正文／链接
# ---------------------------------------------------------------------------
class _PageParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.chunks: list[str] = []
        self.links: list[str] = []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("script", "style", "noscript", "template"):
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)
        elif tag == "li":
            self.chunks.append("\n- ")
        elif tag in ("p", "div", "br", "tr", "h1", "h2", "h3", "h4",
                     "h5", "h6", "section", "article", "header", "footer",
                     "main", "pre", "blockquote", "ul", "ol", "table"):
            self.chunks.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style", "noscript", "template"):
            if self._skip:
                self._skip -= 1
        elif tag == "title":
            self._in_title = False
        elif tag in ("p", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
                     "li", "section", "article", "header", "footer", "main",
                     "pre", "blockquote", "ul", "ol", "table"):
            self.chunks.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.chunks.append(data)


def _clean_lines(text: str) -> str:
    lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip()
             for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip()


def _parse_page(text: str) -> tuple[str, str, list[str]]:
    parser = _PageParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        pass
    title = _clean_lines(" ".join(parser.title_parts))
    body = _clean_lines("".join(parser.chunks))
    return title, body, parser.links


def _plain_title(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:200]
    return ""


# ---------------------------------------------------------------------------
# HTTP 抓取（爬虫自己的口；不做公网限制——源是用户显式加的，测试也用本机服务）
# ---------------------------------------------------------------------------
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _fetch(url: str, timeout: int = FETCH_TIMEOUT) -> dict:
    current = url
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(), _NoRedirect)
    for _ in range(MAX_REDIRECTS + 1):
        req = urllib.request.Request(current, headers={"User-Agent": USER_AGENT})
        try:
            resp = opener.open(req, timeout=timeout)
            status = int(getattr(resp, "status", 0) or 0)
            headers = dict(resp.headers or {})
            body = resp.read(MAX_PAGE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            status = int(exc.code or 0)
            headers = dict(exc.headers or {})
            body = exc.read(MAX_PAGE_BYTES + 1)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {"status": 0, "headers": {}, "body": b"",
                    "final_url": current, "error": str(exc)}
        if status in (301, 302, 303, 307, 308):
            location = ""
            for key, value in headers.items():
                if str(key).lower() == "location":
                    location = str(value)
            if not location:
                break
            current = urllib.parse.urljoin(current, location)
            continue
        return {"status": status, "headers": headers, "body": body,
                "final_url": current, "error": ""}
    return {"status": 0, "headers": {}, "body": b"",
            "final_url": current, "error": "重定向过多"}


def _content_type(headers: dict) -> str:
    for key, value in headers.items():
        if str(key).lower() == "content-type":
            return str(value).split(";", 1)[0].strip().lower()
    return ""


def _charset(headers: dict) -> str:
    for key, value in headers.items():
        if str(key).lower() == "content-type":
            match = re.search(r"charset=([\w.-]+)", str(value), re.I)
            if match:
                return match.group(1)
    return "utf-8"


# ---------------------------------------------------------------------------
# 源管理
# ---------------------------------------------------------------------------
def _expect_one(**kwargs) -> tuple[str, str]:
    given = [(key, value) for key, value in kwargs.items()
             if value not in (None, "", [])]
    if len(given) != 1:
        raise WebIndexError("add 只接受 url／sitemap／dir／seed 四者之一")
    kind, value = given[0]
    if kind == "seed":
        items = [value] if isinstance(value, str) else list(value)
        urls = [normalize_url(item) for item in items]
        urls = [item for item in urls if item]
        if not urls:
            raise WebIndexError("seed 里没有合法的 http(s) URL")
        return "seed", "\n".join(dict.fromkeys(urls))
    if kind == "dir":
        path = Path(str(value)).expanduser()
        if not path.is_dir():
            raise WebIndexError(f"dir 不是目录：{value}")
        return "dir", str(path.resolve())
    norm = normalize_url(str(value))
    if not norm:
        raise WebIndexError(f"{kind} 需要合法的 http(s) URL：{value!r}")
    return kind, norm


def _add_row(conn, kind: str, locator: str, *, include=None, exclude=None,
             requires_auth: bool = False, pack: str = "",
             lang: str = "", max_depth: int | None = None) -> dict:
    row = conn.execute(
        "SELECT id FROM sources WHERE kind=? AND locator=?",
        (kind, locator)).fetchone()
    if row is not None:
        return {"source_id": int(row["id"]), "kind": kind, "locator": locator,
                "added": False}
    cur = conn.execute(
        "INSERT INTO sources(kind, locator, include, exclude, requires_auth,"
        " pack, lang, max_depth, added_at, status)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (kind, locator, include, exclude, 1 if requires_auth else 0,
         pack, lang, max_depth, _now(), "pending"))
    return {"source_id": int(cur.lastrowid), "kind": kind, "locator": locator,
            "added": True}


def _pack_for(name: str, root=None):
    from . import domainpacks
    return domainpacks.load_leaf(name, root)


def _pack_sources(leaf) -> list:
    """行业包引用的源（去重）——一个源只建一份卷，行业包本身不建卷。"""
    return list(getattr(leaf, "sources", []) or [])


def _one_source(leaf, root=None):
    sources = _pack_sources(leaf)
    if not sources:
        raise WebIndexError("行业包没有可用源：先写 uses = [{ source = ... }]")
    if len(sources) > 1:
        raise WebIndexError(
            "该行业引用多个源，请用 --source <源名> 指定单源操作（或按源分次跑）")
    return sources[0]


def add(url: str | None = None, sitemap: str | None = None,
        dir: str | None = None, seed=None,
        path: str | Path | None = None, *, pack: str | None = None,
        root=None, include: str | None = None,
        exclude: str | None = None) -> dict:
    """加一个源；已存在同 kind＋locator 时返回原 id（added=False）。

    `pack=<leaf>` 时：卷路径按包定（`SIH_WEBINDEX_DIR/webindex-<leaf>.sqlite`），
    分词器／score_kind／pack／lang 一并写进卷；省略 url／sitemap／dir／seed
    则把该包 `seeds[]` 全部登记（include／exclude／requires_authorization 一并落库）。

    `include`／`exclude`：抓取展开时的正则闸（只对本次登记的源生效）。
    """
    if pack:
        leaf = _pack_for(pack, root)
        sources = _pack_sources(leaf)
        if not sources:
            raise WebIndexError("行业包没有可用源：先写 uses = [{ source = ... }]")
        if all(value in (None, "", []) for value in (url, sitemap, dir, seed)):
            reports = []
            total = 0
            for source in sources:
                db = Path(path).expanduser() if path else source.volume_path()
                conn, db = _connect(db, tokenizer=source.tokenizer,
                                    pack=source.name,
                                    score_kind=source.score_kind,
                                    schema_version=2)
                try:
                    rows = []
                    with conn:
                        for item in source.seeds:
                            locator = (item.resolved if item.type == "dir"
                                       else item.value)
                            rows.append(_add_row(
                                conn, item.type, locator,
                                include=item.include, exclude=item.exclude,
                                requires_auth=item.requires_authorization,
                                pack=source.name, lang=source.language,
                                max_depth=item.max_depth))
                finally:
                    conn.close()
                added = sum(1 for row in rows if row["added"])
                total += added
                reports.append({"source": source.name, "path": str(db),
                                "added": added,
                                "sources": [row["source_id"] for row in rows]})
            first = reports[0]["path"] if len(reports) == 1 else [
                item["path"] for item in reports]
            return {"pack": leaf.name, "path": first, "kind": "pack",
                    "added": total,
                    "sources": [item["source"] for item in reports],
                    "source_ids": [sid for item in reports
                                   for sid in item["sources"]],
                    "volumes": reports}
        source = _one_source(leaf)
        db = Path(path).expanduser() if path else source.volume_path()
        conn, db = _connect(db, tokenizer=source.tokenizer, pack=source.name,
                            score_kind=source.score_kind, schema_version=2)
        try:
            kind, locator = _expect_one(url=url, sitemap=sitemap, dir=dir,
                                        seed=seed)
            with conn:
                row = _add_row(conn, kind, locator, include=include,
                               exclude=exclude, pack=source.name,
                               lang=source.language)
            row.update({"pack": leaf.name, "source": source.name,
                        "path": str(db)})
            return row
        finally:
            conn.close()
    kind, locator = _expect_one(url=url, sitemap=sitemap, dir=dir, seed=seed)
    conn, db = _connect(path)
    try:
        with conn:
            row = _add_row(conn, kind, locator, include=include,
                           exclude=exclude)
        row["path"] = str(db)
        return row
    finally:
        conn.close()


def drop(source_id: int | None = None, locator: str | None = None,
         url: str | None = None, path: str | Path | None = None, *,
         pack: str | None = None, root=None) -> dict:
    """删源并连带删它的文档；也可只给 url 删单篇。

    `pack=<leaf>`：在对应卷上操作；不给 source_id／locator／url 时删该包全部源。
    """
    db = None
    if pack:
        leaf = _pack_for(pack, root)
        sources = _pack_sources(leaf)
        if not sources:
            raise WebIndexError("行业包没有可用源")
        if len(sources) > 1 and path is None:
            total_sources = 0
            total_docs = 0
            for source in sources:
                one = drop(source_id=source_id, locator=locator, url=url,
                           path=source.volume_path(), root=root)
                total_sources += int(one.get("dropped_sources") or 0)
                total_docs += int(one.get("dropped_docs") or 0)
            return {"dropped_sources": total_sources,
                    "dropped_docs": total_docs}
        db = Path(path).expanduser() if path else sources[0].volume_path()
        pack_name = sources[0].name
    else:
        pack_name = None
    conn, _ = _connect(db if db is not None else path)
    try:
        ids: list[int] = []
        if source_id is not None:
            row = conn.execute("SELECT id FROM sources WHERE id=?",
                               (int(source_id),)).fetchone()
            if row is None:
                raise WebIndexError(f"源不存在：{source_id}")
            ids = [int(row["id"])]
        elif locator:
            rows = conn.execute("SELECT id FROM sources WHERE locator=?",
                                (str(locator),)).fetchall()
            ids = [int(row["id"]) for row in rows]
            if not ids:
                raise WebIndexError(f"源不存在：{locator}")
        elif url:
            norm = normalize_url(url)
            row = conn.execute("SELECT id FROM docs WHERE url=?",
                               (norm,)).fetchone()
            if row is None:
                raise WebIndexError(f"文档不存在：{url}")
            with conn:
                conn.execute("DELETE FROM docs_fts WHERE rowid=?", (row["id"],))
                conn.execute("DELETE FROM doc_terms WHERE doc_id=?", (row["id"],))
                conn.execute("DELETE FROM docs WHERE id=?", (row["id"],))
                conn.execute("DELETE FROM doc_links WHERE from_url=?", (norm,))
            return {"dropped_sources": 0, "dropped_docs": 1}
        elif pack_name:
            rows = conn.execute("SELECT id FROM sources WHERE pack=?",
                                (pack_name,)).fetchall()
            ids = [int(row["id"]) for row in rows]
            if not ids:
                raise WebIndexError(f"包没有已登记的源：{pack}")
        else:
            raise WebIndexError("drop 需要 source_id／locator／url 之一（或 pack 清包）")
        docs = 0
        with conn:
            for sid in ids:
                rows = conn.execute("SELECT id FROM docs WHERE source_id=?",
                                    (sid,)).fetchall()
                for row in rows:
                    conn.execute("DELETE FROM docs_fts WHERE rowid=?",
                                 (row["id"],))
                    conn.execute("DELETE FROM doc_terms WHERE doc_id=?",
                                 (row["id"],))
                    docs += 1
                conn.execute("DELETE FROM docs WHERE source_id=?", (sid,))
                conn.execute("DELETE FROM doc_links WHERE source_id=?", (sid,))
                conn.execute("DELETE FROM crawl_log WHERE source_id=?", (sid,))
                conn.execute("DELETE FROM sources WHERE id=?", (sid,))
        return {"dropped_sources": len(ids), "dropped_docs": docs}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 批 61：结构迁移（正文进 blobstore／FTS contentless／链接图压缩）与导出
# ---------------------------------------------------------------------------
def migrate(path: str | Path | None = None, *, vacuum: bool = True) -> dict:
    """把老卷迁到新结构：正文只留 blobstore、FTS 去影子副本、链接图压缩。

    幂等：已经迁过的卷再跑只会重压链接图并按需 VACUUM。
    """
    db = Path(path).expanduser() if path else index_path()
    if not db.is_file():
        raise WebIndexError(f"卷不存在：{db}")
    before = db.stat().st_size
    conn, _ = _connect(db)
    moved = 0
    try:
        columns = _columns(conn, "docs")
        if "body" in columns:
            rows = conn.execute(
                "SELECT id, body, body_sha16 FROM docs").fetchall()
            samples = [str(row["body"] or "").encode("utf-8") for row in rows
                       if str(row["body"] or "")]
            dict_sha16 = None
            if len(samples) >= 16 and sum(len(item) for item in samples) >= 65536:
                try:  # 迁移时整卷可训练字典；正文压得更狠（批 60 实测 3.38×）
                    dict_sha16 = _blob_store(conn).train_dict(samples, 131072)
                except _blobs.BlobStoreError:
                    dict_sha16 = None
            with conn:
                for row in rows:
                    sha = str(row["body_sha16"] or "")
                    if not sha:
                        sha = _store_body(str(row["body"] or ""), conn,
                                          dict_sha16)
                        conn.execute(
                            "UPDATE docs SET body_sha16=? WHERE id=?",
                            (sha, row["id"]))
                        moved += 1
                conn.execute("ALTER TABLE docs DROP COLUMN body")
        # FTS 重建成 contentless（正文从 blobstore 按 rowid 回查）
        tokenizer = _fts_tokenizer(conn) or "unicode61"
        with conn:
            conn.execute("DROP TABLE IF EXISTS docs_vocab")
            conn.execute("DROP TABLE IF EXISTS docs_fts")
            conn.execute(_FTS_SQL.format(tokenizer=tokenizer))
            for row in conn.execute(
                    "SELECT id, title, body_sha16 FROM docs").fetchall():
                conn.execute(
                    "INSERT INTO docs_fts(rowid,title,body) VALUES(?,?,?)",
                    (row["id"], row["title"], _load_body(row["body_sha16"], conn)))
            conn.execute(_VOCAB_SQL)
        # 老链接表 → 压缩邻接；有就从老表搬，没有就原地重压
        links = _migrate_links(conn)
        conn.commit()
    finally:
        conn.close()
    if vacuum:
        conn, _ = _connect(db)
        try:
            conn.execute("VACUUM")
        finally:
            conn.close()
    after = db.stat().st_size
    return {"path": str(db), "bytes_before": int(before),
            "bytes_after": int(after), "bytes_saved": int(before - after),
            "bodies_moved": moved, "links": links,
            "fts": "contentless", "vacuumed": bool(vacuum)}


def _migrate_links(conn: sqlite3.Connection) -> dict:
    """把 page_links（若有）搬进 doc_links 并删除老表；否则原地重压。"""
    edges = 0
    pages = 0
    try:
        legacy = conn.execute(
            "SELECT name FROM sqlite_master WHERE name='page_links'").fetchone()
    except sqlite3.Error:
        legacy = None
    with conn:
        if legacy is not None:
            rows = conn.execute(
                "SELECT source_id, from_url, to_url FROM page_links "
                "ORDER BY source_id, from_url").fetchall()
            grouped: dict[tuple[int, str], list[str]] = {}
            for row in rows:
                grouped.setdefault((int(row["source_id"]),
                                    str(row["from_url"])), []).append(
                                        str(row["to_url"]))
            stamp = _now()
            for (sid, from_url), targets in grouped.items():
                conn.execute(
                    "INSERT OR REPLACE INTO doc_links(source_id,from_url,"
                    "targets,seen_at) VALUES(?,?,?,?)",
                    (sid, from_url, _pack_targets(targets), stamp))
                pages += 1
                edges += len(targets)
            conn.execute("DROP TABLE page_links")
        else:
            rows = conn.execute(
                "SELECT rowid, source_id, from_url, targets FROM doc_links"
            ).fetchall()
            for row in rows:
                targets = _unpack_targets(row["targets"])
                conn.execute(
                    "UPDATE doc_links SET targets=? WHERE rowid=?",
                    (_pack_targets(targets), row["rowid"]))
                pages += 1
                edges += len(targets)
    return {"pages": pages, "edges": edges}


def rebuild_links(path: str | Path | None = None, *, vacuum: bool = False) -> dict:
    """按需重建链接图：把老表搬进来或把现有邻接重新压成规范块。

    检索不读链接图；只有爬虫扩散时才会 `_unpack_targets` 按需解包。
    """
    db = Path(path).expanduser() if path else index_path()
    if not db.is_file():
        raise WebIndexError(f"卷不存在：{db}")
    before = db.stat().st_size
    conn, _ = _connect(db)
    try:
        stats = _migrate_links(conn)
        conn.commit()
    finally:
        conn.close()
    if vacuum:
        conn, _ = _connect(db)
        try:
            conn.execute("VACUUM")
        finally:
            conn.close()
    after = db.stat().st_size
    return {"path": str(db), "pages": stats["pages"],
            "edges": stats["edges"], "bytes_before": int(before),
            "bytes_after": int(after)}


def export(path: str | Path | None = None, out: str | Path | None = None, *,
           codec: str = "zstd", level: int | None = None) -> dict:
    """把整卷压成一份冷档（导出/分发用）；支持 brotli-11，热路径不碰它。"""
    db = Path(path).expanduser() if path else index_path()
    if not db.is_file():
        raise WebIndexError(f"卷不存在：{db}")
    conn = sqlite3.connect(str(db), timeout=15)
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    raw = db.read_bytes()
    name = codec.lower()
    if name == "brotli":
        try:
            import brotli  # type: ignore
        except ImportError as exc:
            raise WebIndexError("导出 brotli 需要 `brotli` 库（未安装）") from exc
        payload = brotli.compress(raw, quality=int(level or 11))
        suffix = ".br"
    elif name == "zstd":
        backend = _blobs.zstd_backend()
        if backend is None:
            raise WebIndexError("导出 zstd 需要 zstd 后端（未安装）")
        payload = backend.compress(raw, int(level or 19), None)
        suffix = ".zst"
    elif name == "gzip":
        payload = gzip.compress(raw, compresslevel=int(level or 9), mtime=0)
        suffix = ".gz"
    elif name == "none":
        payload = raw
        suffix = ""
    else:
        raise WebIndexError(
            f"导出编码器未实现：{codec}（已实现：zstd／brotli／gzip／none）")
    target = (Path(out).expanduser() if out
              else db.with_name(db.name + suffix))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return {"path": str(target), "codec": name, "bytes_in": len(raw),
            "bytes_out": len(payload),
            "ratio": round(len(raw) / len(payload), 3) if payload else 0.0}


def _crawl_breakdown(conn: sqlite3.Connection) -> dict[int, dict]:
    """按源汇总 crawl_log（批 53：每源抓了多少／命中多少／跳过多少）。

    口径：
      · `pages`＝真的发过请求的页（indexed／duplicate／http-error／
        skipped-media／empty；robots／filtered／import-only 在取页前就被拦，不算）；
      · `skipped`＝取页前或解析阶段被跳过（fresh／robots／include／exclude／
        媒体／空页／import-only 等）；
      · `errors` 单列（http-error／read-error／sitemap-error），不混进 skipped。
    """
    buckets: dict[int, dict] = {}

    def bucket(sid: int) -> dict:
        return buckets.setdefault(sid, {
            "pages": 0, "indexed": 0, "duplicates": 0, "errors": 0,
            "skipped": 0, "skipped_fresh": 0, "skipped_robots": 0,
            "skipped_include": 0, "skipped_exclude": 0,
            "skipped_media": 0, "skipped_empty": 0, "skipped_other": 0})

    try:
        rows = conn.execute(
            "SELECT source_id, outcome, note FROM crawl_log").fetchall()
    except sqlite3.Error:
        rows = []
    for row in rows:
        sid = int(row["source_id"] or 0)
        item = bucket(sid)
        outcome = str(row["outcome"] or "")
        note = str(row["note"] or "")
        if outcome == "indexed":
            item["pages"] += 1
            item["indexed"] += 1
        elif outcome == "duplicate":
            item["pages"] += 1
            item["duplicates"] += 1
        elif outcome == "http-error":
            item["pages"] += 1
            item["errors"] += 1
        elif outcome == "skipped-media":
            item["pages"] += 1
            item["skipped"] += 1
            item["skipped_media"] += 1
        elif outcome == "empty":
            item["pages"] += 1
            item["skipped"] += 1
            item["skipped_empty"] += 1
        elif outcome == "robots-denied":
            item["skipped"] += 1
            item["skipped_robots"] += 1
        elif outcome == "skipped-fresh":
            item["skipped"] += 1
            item["skipped_fresh"] += 1
        elif outcome == "filtered-out":
            item["skipped"] += 1
            if note == "exclude":
                item["skipped_exclude"] += 1
            else:
                item["skipped_include"] += 1
        elif outcome in ("read-error", "sitemap-error"):
            item["errors"] += 1
        else:
            item["skipped"] += 1
            item["skipped_other"] += 1
    return buckets


def stats(path: str | Path | None = None, *, pack: str | None = None,
          root=None) -> dict:
    """文档数、词项数、最近更新时间、占用字节；包卷另报 pack_meta。

    批 53 起同一回执里给 `by_source[]`：每源 pages／indexed／duplicates／
    skipped（fresh／robots／include／exclude 分项）／errors。
    """
    db = None
    if pack:
        leaf = _pack_for(pack, root)
        sources = _pack_sources(leaf)
        if not sources:
            raise WebIndexError("行业包没有可用源")
        if len(sources) > 1 and path is None:
            volumes = []
            total = {"docs": 0, "sources": 0, "terms": 0, "crawl_log": 0,
                     "bytes": 0}
            for source in sources:
                one = stats(path=source.volume_path(), root=root)
                volumes.append({"source": source.name,
                                "path": one["path"], "docs": one["docs"],
                                "terms": one["terms"],
                                "bytes": one["bytes"]})
                for key in total:
                    total[key] += int(one.get(key) or 0)
            return {"path": [item["path"] for item in volumes],
                    "docs": total["docs"], "sources": total["sources"],
                    "terms": total["terms"], "latest": "",
                    "bytes": total["bytes"],
                    "crawl_log": total["crawl_log"],
                    "pack_meta": {}, "by_source": [],
                    "pack": leaf.name, "volumes": volumes}
        db = Path(path).expanduser() if path else sources[0].volume_path()
    conn, db = _connect(db if db is not None else path)
    try:
        docs = int(conn.execute("SELECT count(*) FROM docs").fetchone()[0])
        sources = int(conn.execute("SELECT count(*) FROM sources").fetchone()[0])
        try:
            terms = int(conn.execute("SELECT count(*) FROM docs_vocab").fetchone()[0])
        except sqlite3.Error:
            terms = 0
        latest = conn.execute("SELECT max(fetched_at) FROM docs").fetchone()[0] or ""
        log_rows = int(conn.execute("SELECT count(*) FROM crawl_log").fetchone()[0])
        try:
            meta = {str(key): str(value) for key, value in
                    conn.execute("SELECT key, value FROM pack_meta").fetchall()}
        except sqlite3.Error:
            meta = {}
        breakdown = _crawl_breakdown(conn)
        try:
            source_rows = conn.execute(
                "SELECT id, kind, locator, pack FROM sources ORDER BY id"
            ).fetchall()
        except sqlite3.Error:
            source_rows = []
        zero = {"pages": 0, "indexed": 0, "duplicates": 0, "errors": 0,
                "skipped": 0, "skipped_fresh": 0, "skipped_robots": 0,
                "skipped_include": 0, "skipped_exclude": 0,
                "skipped_media": 0, "skipped_empty": 0, "skipped_other": 0}
        by_source = []
        for row in source_rows:
            sid = int(row["id"])
            item = dict(zero)
            item.update(breakdown.get(sid, {}))
            item.update({"source_id": sid, "kind": str(row["kind"]),
                         "locator": str(row["locator"]),
                         "pack": str(row["pack"] or "")})
            by_source.append(item)
    finally:
        conn.close()
    size = db.stat().st_size if db.is_file() else 0
    wal = db.with_name(db.name + "-wal")
    if wal.is_file():
        size += wal.stat().st_size
    out = {"path": str(db), "docs": docs, "sources": sources, "terms": terms,
           "latest": latest, "bytes": int(size), "crawl_log": log_rows,
           "pack_meta": meta, "by_source": by_source}
    if meta.get("pack_name"):
        out["pack"] = meta["pack_name"]
    return out


# ---------------------------------------------------------------------------
# 索引可重渲（RET-07，R46-W38）：语料 → 确定性投影 → 逻辑指纹
#   投影   docs 行＋blobstore 正文 → 重算 FTS 倒排（同一词表、同一分词器）
#   幂等   同一卷两次重渲得同一 render_sha16（纯函数，不掺 mtime／页字节）
#   不进仓 in_repo 机械判断（卷路径任一祖先有 .git 即判不通过）
#   人改   actual（卷里现存的倒排）≠ rendered（现算重渲）即对不上
# ---------------------------------------------------------------------------
#: docs 投影字段：决定索引输出的语料面（id／source_id 不进指纹——与正则无关）。
_RENDER_DOC_FIELDS = ("url", "domain", "title", "body_sha16", "content_sha16",
                      "lang", "pack", "fetched_at", "published")


def _volume_path(path: str | Path | None, pack: str | None) -> Path:
    """卷路径：显式 `path` 优先，其次 `pack`→`pack_path`，否则 `index_path`。"""
    if path:
        return Path(path).expanduser()
    if pack:
        return pack_path(pack)
    return index_path()


def _open_volume_readonly(db: Path) -> sqlite3.Connection:
    """只读打开卷（`mode=ro`）：核验不写原卷，缺卷照实报错。"""
    if not db.is_file():
        raise WebIndexError(f"卷不存在：{db}")
    uri = "file:" + urllib.parse.quote(str(db), safe="/:") + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=15)
    except sqlite3.Error as exc:
        raise WebIndexError(f"打不开索引：{db}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    return conn


def _render_docs(conn: sqlite3.Connection) -> list[dict]:
    """语料投影：docs 行按 url 规范排序（不含 id／source_id，与文档身份无关）。"""
    try:
        rows = conn.execute(
            "SELECT url, domain, title, body_sha16, content_sha16, lang, pack,"
            " fetched_at, published FROM docs ORDER BY url").fetchall()
    except sqlite3.Error as exc:
        raise WebIndexError(f"读语料失败（docs 表不可用）：{exc}") from exc
    return [{key: ("" if row[key] is None else str(row[key]))
             for key in _RENDER_DOC_FIELDS} for row in rows]


def _fts_postings(conn: sqlite3.Connection) -> list[list]:
    """倒排统计（词项级）：term → 全卷出现次数。

    口径用 `sum(cnt)` 而非逐文档 docid：contentless 卷的内部 docid 会随
    删／插复用、并不等于 docs.id；词项总频次才是与文档身份无关的稳定读数
    （同一语料增量维护与整卷重渲必得同一张表）。
    """
    try:
        rows = conn.execute(
            "SELECT term, sum(cnt) FROM docs_vocab GROUP BY term"
            " ORDER BY term").fetchall()
    except sqlite3.Error as exc:
        raise WebIndexError(f"读倒排统计失败（docs_vocab 不可用）：{exc}") from exc
    return [[str(row[0]), int(row[1] or 0)] for row in rows]


def _logic_sha16(docs: list[dict], fts: list[list], terms_sha16: str) -> str:
    """逻辑指纹：语料投影＋倒排统计＋词表指纹的规范哈希（不掺文件／页字节）。"""
    payload = json.dumps({"docs": docs, "fts": fts, "terms_sha16": terms_sha16},
                         ensure_ascii=False, sort_keys=True)
    return sha16(payload)


def _render_projection(conn: sqlite3.Connection, codec, tokenizer: str,
                       docs: list[dict]) -> list[list]:
    """在 `:memory:` 里按建索引侧同一套逻辑重算倒排（不联网、不落盘、不动原卷）。

    复用现行件：词表编码 `codec.mask`（同 `_remask_docs` 的口径）＋FTS5 建表
    语句 `_FTS_SQL`／词项表 `_VOCAB_SQL`；正文按 body_sha16 从 blobstore 取回。
    """
    mem = sqlite3.connect(":memory:")
    try:
        mem.execute(_FTS_SQL.format(tokenizer=tokenizer or "unicode61"))
        mem.execute(_VOCAB_SQL)
        for index, doc in enumerate(docs, start=1):
            body = _load_body(doc["body_sha16"], conn)
            title = doc["title"]
            if codec is not None:
                title = codec.mask(title, TERMS_WIDTH, prefixes=True)
                body = codec.mask(body, TERMS_WIDTH, prefixes=True)
            mem.execute("INSERT INTO docs_fts(rowid,title,body) VALUES(?,?,?)",
                        (index, title, body))
        return _fts_postings(mem)
    finally:
        mem.close()


def _repo_root(path: Path) -> Path | None:
    """卷路径任一祖先含 `.git`（目录或 worktree 的 gitfile）即算「在仓里」。"""
    for parent in Path(path).expanduser().resolve().parents:
        if (parent / ".git").exists():
            return parent
    return None


def _terms_count(codec) -> int:
    if codec is None:
        return 0
    return len(codec.words) if codec.words else 0


def _write_render(out: str | Path, db: Path, src: sqlite3.Connection,
                  codec, meta: dict, tokenizer: str,
                  rendered_sha16: str) -> str:
    """把重渲投影落成一枚真卷（可选 `out`）：正文经 blobstore 重写、同正文同 sha16。

    不改原卷、不覆盖既有卷；落盘后自检「新卷 actual 指纹＝重渲指纹」，不符即抛。
    """
    target = Path(out).expanduser()
    if target.resolve() == db.resolve():
        raise WebIndexError(f"重渲落点不许是原卷：{target}")
    if target.exists():
        raise WebIndexError(f"重渲落点已存在（不改既有卷）：{target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    conn, written = _connect(target, tokenizer=tokenizer)
    try:
        with conn:
            for row in src.execute(
                    "SELECT id, kind, locator, include, exclude, requires_auth,"
                    " pack, lang, max_depth, added_at, updated_at, status, note"
                    " FROM sources ORDER BY id").fetchall():
                conn.execute(
                    "INSERT OR REPLACE INTO sources(id, kind, locator, include,"
                    " exclude, requires_auth, pack, lang, max_depth, added_at,"
                    " updated_at, status, note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    tuple(row))
            for row in src.execute(
                    "SELECT url, title, body_sha16, content_sha16, lang, pack,"
                    " fetched_at, published, source_id FROM docs ORDER BY url"
            ).fetchall():
                body = _load_body(row["body_sha16"], src)
                _index_doc(conn, row["source_id"], row["url"], row["title"],
                           body, row["content_sha16"], row["fetched_at"],
                           lang=row["lang"], pack=row["pack"])
                if row["published"] is not None:
                    conn.execute("UPDATE docs SET published=? WHERE url=?",
                                 (row["published"], row["url"]))
            for key, value in meta.items():
                conn.execute(
                    "INSERT OR REPLACE INTO pack_meta(key, value) VALUES(?,?)",
                    (key, value))
            if codec is not None:
                sha = str(meta.get(TERMS_META_KEY) or "")
                _remask_docs(conn, codec, sha)
                _write_terms(conn, str(meta.get(TERMS_PAYLOAD_KEY) or ""), sha,
                             str(meta.get(TERMS_SOURCE_KEY) or ""), codec)
        actual = _logic_sha16(_render_docs(conn), _fts_postings(conn),
                              str(meta.get(TERMS_META_KEY) or ""))
        if actual != rendered_sha16:
            raise WebIndexError(
                f"重渲落盘自检不符：{written}（actual={actual} render={rendered_sha16}）")
        return str(written)
    finally:
        conn.close()


def render_index(path: str | Path | None = None, *, pack: str | None = None,
                 out: str | Path | None = None) -> dict:
    """从卷内语料重渲一份索引投影并给逻辑指纹（RET-07「可重渲＋幂等」）。

    只读原卷；同一卷连跑两次返回同一 `render_sha16`。`out` 给了就把重渲
    结果落成一枚新卷（自检不符即抛，绝不覆盖原卷／既有卷）。
    """
    db = _volume_path(path, pack)
    conn = _open_volume_readonly(db)
    try:
        codec, meta = _read_terms(conn)
        tokenizer = _fts_tokenizer(conn) or "unicode61"
        docs = _render_docs(conn)
        fts = _render_projection(conn, codec, tokenizer, docs)
        terms_sha16 = str(meta.get(TERMS_META_KEY) or "")
        sha = _logic_sha16(docs, fts, terms_sha16)
        report = {"path": str(db), "render_sha16": sha, "docs": len(docs),
                  "terms": _terms_count(codec), "terms_sha16": terms_sha16,
                  "tokenizer": tokenizer, "fts_terms": len(fts),
                  "render_terms_source":
                      "volume" if codec is not None else "none"}
        if out:
            report["out"] = _write_render(out, db, conn, codec, meta,
                                          tokenizer, sha)
        return report
    finally:
        conn.close()


def verify_index(path: str | Path | None = None, *,
                 pack: str | None = None) -> dict:
    """核原卷：现存倒排指纹 vs 现算重渲指纹；且卷不许在仓内。

    `ok` 仅在 `actual == rendered` 且 `not in_repo` 时为 True。校验不过不吞：
    照实给两枚指纹与 `ok=False`；读盘／SQLite 错抛 `WebIndexError`。
    词表件本身被篡改（payload 与 terms_sha16 不符）属失败关闭：`_read_terms`
    抛 `TermsError`（`WebIndexError` 子类），不降级成「两枚指纹」。
    """
    db = _volume_path(path, pack)
    conn = _open_volume_readonly(db)
    try:
        codec, meta = _read_terms(conn)
        tokenizer = _fts_tokenizer(conn) or "unicode61"
        docs = _render_docs(conn)
        terms_sha16 = str(meta.get(TERMS_META_KEY) or "")
        actual = _logic_sha16(docs, _fts_postings(conn), terms_sha16)
        rendered_fts = _render_projection(conn, codec, tokenizer, docs)
    finally:
        conn.close()
    rendered = _logic_sha16(docs, rendered_fts, terms_sha16)
    root = _repo_root(db)
    in_repo = root is not None
    return {"ok": bool(actual == rendered and not in_repo),
            "path": str(db), "actual_sha16": actual,
            "rendered_sha16": rendered, "render_sha16": rendered,
            "in_repo": in_repo, "in_repo_root": str(root) if root else "",
            "docs": len(docs), "terms": _terms_count(codec),
            "terms_sha16": terms_sha16, "tokenizer": tokenizer,
            "fts_terms": len(rendered_fts)}


# ---------------------------------------------------------------------------
# 爬虫
# ---------------------------------------------------------------------------
class _Crawler:
    def __init__(self, conn: sqlite3.Connection, max_pages: int, depth: int,
                 *, min_interval: float = MIN_INTERVAL,
                 max_bytes: int = MAX_PAGE_BYTES, pack=None,
                 revisit_days: float = DEFAULT_REVISIT_DAYS,
                 codec=None):
        self.conn = conn
        self.codec = codec
        self.max_pages = max_pages
        self.depth = depth
        self.min_interval = max(MIN_INTERVAL, float(min_interval))
        self.max_bytes = int(max_bytes)
        self.pack = pack
        self.revisit_days = max(0.0, float(revisit_days))
        self.lang = pack.language if pack is not None else ""
        self.pack_name = pack.name if pack is not None else ""
        self.import_only = set((pack.rights or {}).get("import_only_hosts") or []
                               ) if pack is not None else set()
        self.pages = 0
        self.indexed = 0
        self.duplicates = 0
        self.skipped = 0
        self.errors = 0
        self.skipped_fresh = 0
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last: dict[str, float] = {}
        self._blocked: set[tuple[int, str]] = set()
        self._visited: dict[str, datetime] | None = None
        self._links: dict[tuple[int, str], list[str]] | None = None

    def log(self, source_id, url, status, nbytes, digest, outcome, note="",
            visited: bool = False):
        stamp = _now()
        self.conn.execute(
            "INSERT INTO crawl_log(source_id,url,status,bytes,sha16,at,"
            "visited_at,outcome,note) VALUES(?,?,?,?,?,?,?,?,?)",
            (source_id, url, int(status), int(nbytes), digest, stamp,
             stamp if visited else "", outcome, note[:300]))

    # ---- 增量状态 -----------------------------------------------------
    def _load_state(self) -> None:
        """一次 crawl 只读一次：每 URL 的最后成功访问时刻＋已记下的链接集合。"""
        if self._visited is not None:
            return
        visited: dict[str, datetime] = {}
        try:
            rows = self.conn.execute(
                "SELECT url, max(COALESCE(NULLIF(visited_at,''), at)) AS seen "
                "FROM crawl_log WHERE outcome IN ('indexed','duplicate') "
                "GROUP BY url").fetchall()
        except sqlite3.Error:
            rows = []
        for row in rows:
            when = _parse_time(row["seen"])
            if when is not None:
                visited[str(row["url"])] = when
        links: dict[tuple[int, str], list[str]] = {}
        try:
            rows = self.conn.execute(
                "SELECT source_id, from_url, targets FROM doc_links "
                "ORDER BY source_id, from_url").fetchall()
        except sqlite3.Error:
            rows = []
        for row in rows:
            links[(int(row["source_id"]), str(row["from_url"]))] = \
                _unpack_targets(row["targets"])
        self._visited = visited
        self._links = links

    def fresh(self, url: str) -> bool:
        """该 URL 上次成功抓取是否未过 `revisit_days`（0＝每次都抓）。"""
        if self.revisit_days <= 0:
            return False
        self._load_state()
        when = self._visited.get(normalize_url(url)) if self._visited else None
        if when is None:
            return False
        age = (datetime.now(timezone.utc) - when).total_seconds() / 86400.0
        return 0 <= age < self.revisit_days

    def stored_links(self, source_id: int, url: str) -> list[str]:
        """上次抓这一页时记下的同域链接（跳过重抓仍能沿旧边继续扩散）。"""
        self._load_state()
        if not self._links:
            return []
        return list(self._links.get((int(source_id), normalize_url(url)), []))

    def remember_links(self, source_id: int, url: str, links: list[str]) -> None:
        norm = normalize_url(url)
        if not norm:
            return
        self._load_state()
        uniq = list(dict.fromkeys(item for item in links if item))
        self.conn.execute(
            "INSERT OR REPLACE INTO doc_links(source_id,from_url,targets,"
            "seen_at) VALUES(?,?,?,?)",
            (int(source_id), norm, _pack_targets(uniq), _now()))
        if self._links is not None:
            self._links[(int(source_id), norm)] = uniq

    def block(self, source_id, subject: str, outcome: str, note: str = "") -> None:
        """记一次被拦（同一 (源,主体) 只记一次，免得日志刷屏）。"""
        key = (int(source_id or 0), str(subject))
        if key in self._blocked:
            return
        self._blocked.add(key)
        self.skipped += 1
        self.log(source_id, subject, 0, 0, "", outcome, note)

    def admit(self, source, subject: str, *, is_dir: bool = False) -> bool:
        """抓取展开的机械闸：import_only 主机 → 丢；include／exclude → 过滤。

        `import_only_hosts` 命中即丢并记 `rights-import-only`（SPEC §10.3），
        **不靠「没写进种子」这种君子协定**。
        """
        source_id = int(source["id"])
        if not is_dir:
            host = _domain(subject)
            if host and host in self.import_only:
                self.block(source_id, subject, "rights-import-only", host)
                return False
        include = source["include"] if "include" in source.keys() else None
        exclude = source["exclude"] if "exclude" in source.keys() else None
        if include:
            try:
                if not re.search(str(include), subject):
                    self.block(source_id, subject, "filtered-out", "include")
                    return False
            except re.error:
                pass
        if exclude:
            try:
                if re.search(str(exclude), subject):
                    self.block(source_id, subject, "filtered-out", "exclude")
                    return False
            except re.error:
                pass
        return True

    def _robots_for(self, url: str):
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin in self._robots:
            return self._robots[origin]
        parser = urllib.robotparser.RobotFileParser()
        resp = _fetch(origin + "/robots.txt")
        if resp["status"] == 200:
            text = resp["body"].decode("utf-8", errors="replace")
            parser.parse(text.splitlines())
        else:
            parser.parse([])
        self._robots[origin] = parser
        return parser

    def allowed(self, url: str) -> bool:
        try:
            return self._robots_for(url).can_fetch(USER_AGENT, url)
        except Exception:
            return True

    def _interval(self, url: str) -> float:
        try:
            delay = self._robots_for(url).crawl_delay(USER_AGENT)
        except Exception:
            delay = None
        try:
            delay = float(delay or 0)
        except (TypeError, ValueError):
            delay = 0.0
        return max(self.min_interval, delay)

    def _pace(self, url: str) -> None:
        domain = _domain(url)
        interval = self._interval(url)
        last = self._last.get(domain)
        now = _monotonic()
        if last is not None:
            wait = interval - (now - last)
            if wait > 0:
                _sleep(wait)
        self._last[domain] = _monotonic()

    def page(self, source_id, url: str, depth_left: int,
             source=None) -> list[str]:
        norm = normalize_url(url)
        if not norm:
            self.skipped += 1
            self.log(source_id, url, 0, 0, "", "bad-url")
            return []
        # 二次防线：展开时已拦过，这里再拦一次（防重定向后串到禁抓主机）。
        if _domain(norm) in self.import_only:
            self.block(source_id, norm, "rights-import-only", _domain(norm))
            return []
        if not self.allowed(norm):
            self.skipped += 1
            self.log(source_id, norm, 0, 0, "", "robots-denied")
            return []
        if self.pages >= self.max_pages:
            return []
        self._pace(norm)
        self.pages += 1
        resp = _fetch(norm)
        body = resp["body"]
        status = resp["status"]
        final = resp.get("final_url") or norm
        nbytes = len(body)
        if status != 200:
            self.errors += 1
            self.log(source_id, final, status, nbytes, "",
                     "http-error", resp.get("error", ""))
            return []
        ctype = _content_type(resp["headers"])
        if ctype not in ALLOWED_TYPES:
            self.skipped += 1
            self.log(source_id, final, status, nbytes, "",
                     "skipped-media", ctype)
            return []
        over = nbytes > self.max_bytes
        body = body[:self.max_bytes]
        text = body.decode(_charset(resp["headers"]), errors="replace")
        links: list[str] = []
        if ctype in ("text/html", "application/xhtml+xml"):
            title, content, raw_links = _parse_page(text)
            base = final
            for href in raw_links:
                joined = normalize_url(urllib.parse.urljoin(base, href))
                if joined and _domain(joined) == _domain(final):
                    links.append(joined)
        else:
            title, content, links = _plain_title(text), _clean_lines(text), []
        if not content:
            self.skipped += 1
            self.log(source_id, final, status, nbytes, "", "empty")
            return []
        digest = sha16(title + "\n" + content)
        outcome = _index_doc(self.conn, source_id, final, title, content,
                             digest, _now(), lang=self.lang,
                             pack=self.pack_name, codec=self.codec)
        if outcome == "indexed":
            self.indexed += 1
        else:
            self.duplicates += 1
        self.remember_links(source_id, final, links)
        self.log(source_id, final, status, nbytes, digest, outcome,
                 "truncated" if over else "", visited=True)
        return links


def _index_doc(conn, source_id, url, title, body, digest, fetched_at, *,
               lang: str = "", pack: str = "",
               codec: "_termcodec.TermCodec | None" = None) -> str:
    row = conn.execute("SELECT id, content_sha16 FROM docs WHERE url=?",
                       (url,)).fetchone()
    if row is not None:
        if row["content_sha16"] == digest:
            conn.execute("UPDATE docs SET lang=?, pack=? WHERE id=?",
                         (lang, pack, row["id"]))
            return "duplicate"
        conn.execute("DELETE FROM docs_fts WHERE rowid=?", (row["id"],))
        conn.execute("DELETE FROM doc_terms WHERE doc_id=?", (row["id"],))
        conn.execute("DELETE FROM docs WHERE id=?", (row["id"],))
    other = conn.execute("SELECT id FROM docs WHERE content_sha16=?",
                         (digest,)).fetchone()
    if other is not None:
        return "duplicate"
    body_sha16 = _store_body(body, conn)
    columns = _columns(conn, "docs")
    if "body" in columns:  # 老卷还没迁完：body 列 NOT NULL，只能写空串占位
        cur = conn.execute(
            "INSERT INTO docs(source_id,url,domain,title,body,body_sha16,"
            "content_sha16,lang,pack,fetched_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (source_id, url, _domain(url), title, "", body_sha16, digest,
             lang, pack, fetched_at))
    else:
        cur = conn.execute(
            "INSERT INTO docs(source_id,url,domain,title,body_sha16,"
            "content_sha16,lang,pack,fetched_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (source_id, url, _domain(url), title, body_sha16, digest, lang,
             pack, fetched_at))
    fts_title, fts_body = title, body
    if codec is not None:
        # 批 72：FTS 存编码后的文本（原文照旧只进 blobstore）。
        fts_title = codec.mask(title, TERMS_WIDTH, prefixes=True)
        fts_body = codec.mask(body, TERMS_WIDTH, prefixes=True)
    conn.execute("INSERT INTO docs_fts(rowid,title,body) VALUES(?,?,?)",
                 (cur.lastrowid, fts_title, fts_body))
    if codec is not None:
        try:
            sha = _meta_rows(conn).get(TERMS_META_KEY) or ""
        except sqlite3.Error:
            sha = ""
        if sha:
            conn.execute("INSERT OR REPLACE INTO doc_terms(doc_id, terms_sha16)"
                         " VALUES(?,?)", (cur.lastrowid, sha))
    return "indexed"


def _decode_sitemap(body: bytes, locator: str) -> str:
    """解 sitemap 正文：`.xml.gz` 或 gzip magic 自动解压（MDN 用）。"""
    path = urllib.parse.urlsplit(str(locator)).path.lower()
    if path.endswith(".gz") or body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)
        except (OSError, EOFError):
            pass
    return body.decode("utf-8", errors="replace")


def _sitemap_entries(text: str) -> list[tuple[str, str, object]]:
    """解析 sitemap：返回 `[(kind, loc, lastmod_dt|None)]`。

    kind 为 `url`（正文页）或 `sitemap`（子图）。没有 `<lastmod>` 的条目
    返回 None；排序时排在 dated 条目之后（保持原顺序）。
    """
    entries: list[tuple[str, str, object]] = []
    seen: set[tuple[str, str]] = set()
    for kind, body in re.findall(
            r"<(url|sitemap)\b[^>]*>(.*?)</\1>", text, re.S | re.I):
        kinds = kind.lower()
        loc_match = re.search(r"<loc>\s*(.*?)\s*</loc>", body, re.S | re.I)
        if not loc_match:
            continue
        loc = html.unescape(loc_match.group(1).strip())
        if not loc:
            continue
        when = None
        lastmod = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>",
                            body, re.S | re.I)
        if lastmod:
            when = _parse_time(html.unescape(lastmod.group(1).strip()))
        key = (kinds, loc)
        if key in seen:
            continue
        seen.add(key)
        entries.append((kinds, loc, when))
    if entries:
        return entries
    # 兼容极简 sitemap：只有 <loc>，没有 <url> 包裹。
    return [("url", html.unescape(item.strip()), None)
            for item in re.findall(r"<loc>\s*(.*?)\s*</loc>", text, re.S)]


def _sitemap_sort(entries: list[tuple]):
    """lastmod 倒序；无 lastmod 的条目保持原顺序排在后面。"""
    dated = [item for item in entries if item[-1] is not None]
    undated = [item for item in entries if item[-1] is None]
    dated.sort(key=lambda item: item[-1], reverse=True)
    return dated + undated


def _sitemap_urls(locator: str, max_urls: int = 5000, *,
                  include: re.Pattern | None = None,
                  exclude: re.Pattern | None = None,
                  max_children: int = 10) -> list[str]:
    """展开 sitemap：先过滤（include/exclude），再按 lastmod 倒序截断。"""
    resp = _fetch(locator)
    if resp["status"] != 200:
        raise WebIndexError(f"sitemap 抓取失败 HTTP {resp['status']}：{locator}")
    text = _decode_sitemap(resp["body"], locator)
    entries = _sitemap_entries(text)
    pages = [(loc, when) for kind, loc, when in entries if kind == "url"]
    nested = [(loc, when) for kind, loc, when in entries if kind == "sitemap"]
    for child, _when in _sitemap_sort(nested)[:max_children]:
        resp = _fetch(child)
        if resp["status"] != 200:
            continue
        child_text = _decode_sitemap(resp["body"], child)
        pages.extend((loc, when) for kind, loc, when in
                     _sitemap_entries(child_text) if kind == "url")
    urls: list[str] = []
    seen: set[str] = set()
    for loc, _when in _sitemap_sort(pages):
        norm = normalize_url(loc)
        if not norm or norm in seen:
            continue
        if include is not None and not include.search(norm):
            continue
        if exclude is not None and exclude.search(norm):
            continue
        seen.add(norm)
        urls.append(norm)
        if len(urls) >= max_urls:
            break
    return urls


def _crawl_dir_files(source, root: Path) -> list[Path]:
    """列出目录种子要收的文件（跳过 SKIP_DIRS 与不收的后缀）。"""
    root = root.resolve()
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        files.append(path)
    return files


def _crawl_dir_one(crawler: _Crawler, source, root: Path, path: Path) -> None:
    """收目录种子里的一篇（批 53：由轮转调度器逐篇驱动）。"""
    source_id = int(source["id"])
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        rel = path.name
    if not crawler.admit(source, rel, is_dir=True):
        return
    crawler.pages += 1
    ctype = TEXT_SUFFIXES[path.suffix.lower()]
    try:
        raw = path.read_bytes()
    except OSError as exc:
        crawler.errors += 1
        crawler.log(source_id, path.as_uri(), 0, 0, "", "read-error", str(exc))
        return
    over = len(raw) > crawler.max_bytes
    raw = raw[:crawler.max_bytes]
    text = raw.decode("utf-8", errors="replace")
    url = path.resolve().as_uri()
    if ctype == "text/html":
        title, content, _ = _parse_page(text)
    else:
        title, content = _plain_title(text), _clean_lines(text)
    if not content:
        crawler.skipped += 1
        crawler.log(source_id, url, 200, len(raw), "", "empty")
        return
    digest = sha16(title + "\n" + content)
    outcome = _index_doc(crawler.conn, source_id, url, title, content,
                         digest, _now(), lang=crawler.lang,
                         pack=crawler.pack_name, codec=crawler.codec)
    if outcome == "indexed":
        crawler.indexed += 1
    else:
        crawler.duplicates += 1
    crawler.log(source_id, url, 200, len(raw), digest, outcome,
                "truncated" if over else "")


class _SourceState:
    """一个源在一次 crawl 里的调度状态（批 53：轮转用）。"""

    __slots__ = ("source", "sid", "kind", "limit_depth", "queue", "seen",
                 "files", "root", "file_index", "pages", "done")

    def __init__(self, source, kind: str, limit_depth: int):
        self.source = source
        self.sid = int(source["id"])
        self.kind = kind
        self.limit_depth = max(0, int(limit_depth))
        self.queue: deque[tuple[str, int]] = deque()
        self.seen: set[str] = set()
        self.files: list[Path] = []
        self.root: Path | None = None
        self.file_index = 0
        self.pages = 0
        self.done = False


def crawl(source_id: int | None = None, max_pages: int | None = None,
          depth: int | None = None, path: str | Path | None = None, *,
          pack: str | None = None, root=None,
          revisit_days: float | None = None,
          per_source_max_pages: int | None = None,
          _leaf=None) -> dict:
    """对已加源抓取（增量）。`max_pages` 是本次总硬顶；串行＝单域名并发 1。

    `pack=<leaf>`：在包卷上抓该包登记的源，参数缺省值取自 `domain.toml`
    的 `crawl{}`；`rights.import_only_hosts` 与种子 `requires_authorization`
    在这里机械拦截（分别记 `rights-import-only`／`import-only`）。

    批 53 调度（每源配额＋轮转）：
      · `per_source_max_pages`＝每源配额；不给时取 `max_pages / 本次源数`
        向上取整（也可在包 `crawl.per_source_max_pages` 显式给）；
      · 各源队列轮流取一页（round-robin），单源用尽配额即暂停、其它源继续，
        因此多源包不会被第一个源吃光预算；
      · 深度按源覆盖：`seeds[].max_depth` 优先，缺省沿用 `crawl.max_depth`
        （`url` 型单页恒为 0）。

    `revisit_days`：增量窗口（缺省取包的 `crawl.revisit_days`，无包＝7 天，
    0＝每轮都重抓）。窗口内的 URL 不重抓（记 `skipped-fresh`），但仍沿
    `page_links` 里上次记下的链接继续扩散。
    """
    leaf = None
    db = None
    if _leaf is not None:
        # 内部：按源分卷抓（每个源只抓一次、只存一份卷）。
        leaf = _leaf
        db = Path(path).expanduser() if path else leaf.volume_path()
        if max_pages is None:
            max_pages = leaf.crawl["max_pages"]
        if depth is None:
            depth = leaf.crawl["max_depth"]
        if revisit_days is None:
            revisit_days = leaf.crawl.get("revisit_days", DEFAULT_REVISIT_DAYS)
        if per_source_max_pages is None:
            per_source_max_pages = leaf.crawl.get("per_source_max_pages")
    elif pack:
        domain = _pack_for(pack, root)
        sources = _pack_sources(domain)
        if not sources:
            raise WebIndexError("行业包没有可用源")
        if len(sources) > 1 and path is None:
            parts = []
            for source in sources:
                parts.append(crawl(source_id=source_id, max_pages=max_pages,
                                   depth=depth, pack=None, root=root,
                                   revisit_days=revisit_days,
                                   per_source_max_pages=per_source_max_pages,
                                   _leaf=source))
            total = {key: sum(int(part.get(key) or 0) for part in parts)
                     for key in ("pages", "indexed", "duplicates",
                                 "skipped", "errors", "skipped_fresh")}
            by_source = [row for part in parts
                         for row in (part.get("by_source") or [])]
            failures = [row for part in parts
                        for row in (part.get("failures") or [])]
            return {"path": [part["path"] for part in parts],
                    "sources": sum(int(part.get("sources") or 0)
                                   for part in parts),
                    **total,
                    "max_pages": max_pages, "depth": depth,
                    "per_source_max_pages": None,
                    "revisit_days": revisit_days, "pack": domain.name,
                    "ok": all(bool(part.get("ok")) for part in parts),
                    "failures": failures, "by_source": by_source,
                    "volumes": [{"source": source.name,
                                 "path": part["path"]}
                                for source, part in zip(sources, parts)],
                    "stats": {"docs": sum(int(
                        (part.get("stats") or {}).get("docs") or 0)
                        for part in parts)}}
        leaf = sources[0]
        db = Path(path).expanduser() if path else leaf.volume_path()
        if max_pages is None:
            max_pages = leaf.crawl["max_pages"]
        if depth is None:
            depth = leaf.crawl["max_depth"]
        if revisit_days is None:
            revisit_days = leaf.crawl.get("revisit_days", DEFAULT_REVISIT_DAYS)
        if per_source_max_pages is None:
            per_source_max_pages = leaf.crawl.get("per_source_max_pages")
    if max_pages is None:
        max_pages = DEFAULT_MAX_PAGES
    if depth is None:
        depth = DEFAULT_DEPTH
    if revisit_days is None:
        revisit_days = DEFAULT_REVISIT_DAYS
    try:
        max_pages = int(max_pages)
        depth = int(depth)
        revisit_days = float(revisit_days)
        per_source_max_pages = (None if per_source_max_pages in (None, "", 0)
                                else int(per_source_max_pages))
    except (TypeError, ValueError) as exc:
        raise WebIndexError(
            "max_pages／depth／revisit_days／per_source_max_pages 必须是数字") from exc
    if max_pages < 1:
        raise WebIndexError("max_pages 必须 ≥ 1")
    if depth < 0:
        raise WebIndexError("depth 必须 ≥ 0")
    if revisit_days < 0:
        raise WebIndexError("revisit_days 必须 ≥ 0")
    if per_source_max_pages is not None and per_source_max_pages < 1:
        raise WebIndexError("per_source_max_pages 必须 ≥ 1")
    conn, db = _connect(db if db is not None else path,
                        tokenizer=leaf.tokenizer if leaf else None,
                        pack=leaf.name if leaf else None,
                        score_kind=leaf.score_kind if leaf else None,
                        schema_version=leaf.schema_version if leaf else 2)
    # 批 72：卷里已有词表就用同一份编码新页；收尾再定词表并补齐旧页。
    codec, _ = _read_terms(conn)
    crawler = _Crawler(
        conn, max_pages, depth,
        min_interval=(leaf.crawl["per_domain_delay_s"] if leaf else MIN_INTERVAL),
        max_bytes=(leaf.crawl["max_bytes_per_page"] if leaf else MAX_PAGE_BYTES),
        pack=leaf, revisit_days=revisit_days, codec=codec)
    try:
        if source_id is not None:
            rows = conn.execute("SELECT * FROM sources WHERE id=?",
                                (int(source_id),)).fetchall()
            if not rows:
                raise WebIndexError(f"源不存在：{source_id}")
        else:
            rows = conn.execute("SELECT * FROM sources ORDER BY id").fetchall()
        if not rows:
            raise WebIndexError("没有可抓的源：先 webindex add ..."
                                + (f" {pack}" if pack else ""))
        failures: list[dict] = []
        states: list[_SourceState] = []

        def _seed_depth(source) -> int:
            """每源深度：sources.max_depth（种子覆盖）> 全局 depth。"""
            try:
                own = source["max_depth"]
            except (IndexError, KeyError):
                own = None
            if own is None:
                return depth
            return max(0, int(own))

        with conn:
            for source in rows:
                kind = source["kind"]
                locator = source["locator"]
                sid = int(source["id"])
                if leaf is not None and ("requires_auth" in source.keys()) \
                        and int(source["requires_auth"] or 0):
                    # 人工导入种子：crawl 阶段跳过，记 import-only（SPEC §10.3）
                    crawler.block(sid, locator, "import-only",
                                  "requires_authorization")
                    conn.execute(
                        "UPDATE sources SET updated_at=?, status=? WHERE id=?",
                        (_now(), "import-only", sid))
                    continue
                state = _SourceState(
                    source, kind,
                    0 if kind == "url" else _seed_depth(source))
                if kind == "dir":
                    directory = Path(locator)
                    if not directory.is_dir():
                        crawler.block(sid, locator, "dir-missing")
                        continue
                    state.root = directory.resolve()
                    state.files = _crawl_dir_files(source, state.root)
                    if not state.files:
                        state.done = True
                    states.append(state)
                    continue
                if kind == "sitemap":
                    try:
                        include_re = (re.compile(source["include"])
                                      if source["include"] else None)
                        exclude_re = (re.compile(source["exclude"])
                                      if source["exclude"] else None)
                        max_entries = (leaf.sitemap["max_entries"]
                                       if leaf is not None else
                                       DEFAULT_SITEMAP_MAX_ENTRIES)
                        seeds = _sitemap_urls(
                            locator, max_entries,
                            include=include_re, exclude=exclude_re)
                    except (WebIndexError, re.error) as exc:
                        # 单个源失败不许整次 crawl 崩掉（SPEC §6.3）
                        crawler.errors += 1
                        failures.append({"source_id": sid,
                                         "locator": locator,
                                         "reason": str(exc)})
                        crawler.log(sid, locator, 0, 0, "",
                                    "sitemap-error", str(exc))
                        conn.execute(
                            "UPDATE sources SET updated_at=?, status=? "
                            "WHERE id=?", (_now(), "incomplete", sid))
                        continue
                elif kind == "seed":
                    seeds = [u for u in locator.splitlines() if u]
                else:
                    seeds = [locator]
                for seed in seeds:
                    norm_seed = normalize_url(seed)
                    if not norm_seed or not crawler.admit(source, norm_seed):
                        continue
                    state.queue.append((norm_seed, 0))
                if not state.queue:
                    state.done = True
                states.append(state)

            # ---- 每源配额（缺省：总预算 ÷ 源数，向上取整）----------------
            if per_source_max_pages is not None:
                quota = per_source_max_pages
            elif states:
                quota = max(1, math.ceil(max_pages / len(states)))
            else:
                quota = max_pages

            def _advance(state: _SourceState) -> bool:
                """推进该源一步；返回 False 表示该源已无活可干。"""
                if state.done:
                    return False
                if state.kind == "dir":
                    if state.file_index >= len(state.files):
                        return False
                    current = state.files[state.file_index]
                    state.file_index += 1
                    _crawl_dir_one(crawler, state.source, state.root, current)
                    return True
                if not state.queue:
                    return False
                current, level = state.queue.popleft()
                if current in state.seen:
                    return True
                state.seen.add(current)
                if crawler.fresh(current):
                    # 未过期：不重抓，但仍沿上次的链接集合继续扩散。
                    crawler.skipped_fresh += 1
                    crawler.log(state.sid, current, 0, 0, "",
                                "skipped-fresh")
                    links = crawler.stored_links(state.sid, current)
                else:
                    links = crawler.page(state.sid, current,
                                         state.limit_depth - level,
                                         source=state.source)
                if level >= state.limit_depth:
                    return True
                for link in links:
                    if link in state.seen:
                        continue
                    if not crawler.admit(state.source, link):
                        continue
                    state.queue.append((link, level + 1))
                return True

            # ---- 轮转调度（round-robin）-------------------------------
            pointer = 0
            while states and crawler.pages < max_pages:
                if all(state.done or state.pages >= quota for state in states):
                    break
                state = states[pointer % len(states)]
                pointer += 1
                if state.done or state.pages >= quota:
                    continue
                before = crawler.pages
                alive = _advance(state)
                if crawler.pages > before:
                    state.pages += crawler.pages - before
                if not alive:
                    state.done = True
            for state in states:
                conn.execute("UPDATE sources SET updated_at=?, status=? WHERE id=?",
                             (_now(), "ok", state.sid))
            terms_report = _finalize_terms(
                conn, terms_path=_terms_file(
                    _pack_sources(leaf)[0] if leaf is not None
                    and _pack_sources(leaf) else None, leaf))
        by_source = stats(db)["by_source"]
        return {"path": str(db), "sources": len(rows), "pages": crawler.pages,
                "indexed": crawler.indexed, "duplicates": crawler.duplicates,
                "skipped": crawler.skipped, "errors": crawler.errors,
                "skipped_fresh": crawler.skipped_fresh,
                "max_pages": max_pages, "depth": depth,
                "per_source_max_pages": quota,
                "revisit_days": revisit_days,
                "pack": leaf.name if leaf else "",
                "ok": not failures, "failures": failures,
                "by_source": by_source,
                "terms": terms_report,
                "stats": stats(db)}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 检索与排序
# ---------------------------------------------------------------------------
_CJK_TOKEN = re.compile(r"[\u3400-\u9fff]+")


def _terms(query: str) -> list[str]:
    """切检索词（snippet／旧调用用；不含权重）。"""
    return [t for t in re.findall(r"[\w]+", str(query or "").lower())
            if len(t) > 1]


def _is_identifier(raw: str) -> bool:
    """代码标识符形状：dunder／snake_case／dotted／字母数字混排（PEP440）。"""
    core = raw.strip("._")
    if not core:
        return False
    if "_" in raw or "." in raw.strip("."):
        return True
    return bool(re.search(r"[a-z]\d|\d[a-z]", core))


def _query_terms(query: str, tokenizer: str = "unicode61",
                 codec=None) -> list[dict]:
    """查询 → 带权词表（`[{"token", "weight", "match"}]`）。

    权重口径：代码标识符 ×3；英文停用词 0（仍留在表里，只是不打分也不进
    MATCH 式，除非整句都是停用词）；中文虚词整段为 0。trigram 卷整段保留
    （不切英文标点），unicode61 卷按 `[^a-z0-9]` 切开再入表。

    批 72：给了词表 `codec` 时，**整块命中词表的 query 片段**换成编码标记
    （`token` 保留原文供打分与 snippet，`match` 是进 MATCH 的串）；没命中
    词表的片段走老口径（原样匹配，英文／代码不受影响）。
    """
    text = str(query or "").lower()
    terms: list[dict] = []
    index: dict[str, int] = {}

    def remember(token: str, weight: float, match: str | None = None) -> None:
        if len(token) < 2:
            return
        if token in index:
            slot = terms[index[token]]
            if weight > slot["weight"]:
                slot["weight"] = weight
            if match is not None:
                slot["match"] = match
            return
        index[token] = len(terms)
        terms.append({"token": token, "weight": float(weight),
                      "match": match if match is not None else token})

    for match in re.finditer(r"[a-z0-9_.]+|[\u3400-\u9fff]+", text):
        raw = match.group(0)
        if not any(ch.isalnum() for ch in raw):
            continue
        if codec is not None:
            masked = codec.mask(raw, TERMS_WIDTH)
            if masked != raw:
                if _CJK_TOKEN.fullmatch(raw):
                    stop = all(ch in STOPWORDS_ZH_CHARS for ch in raw)
                    remember(raw, 0.0 if stop else 1.0, masked)
                else:
                    weight = 0.0 if raw in STOPWORDS_EN else 3.0
                    remember(raw, weight, masked)
                continue
        if _CJK_TOKEN.fullmatch(raw):
            stop = all(ch in STOPWORDS_ZH_CHARS for ch in raw)
            remember(raw, 0.0 if stop else 1.0)
            continue
        ident = _is_identifier(raw)
        if tokenizer == "trigram":
            weight = 0.0 if raw in STOPWORDS_EN else (3.0 if ident else 1.0)
            remember(raw, weight)
            continue
        parts = [part for part in re.split(r"[^a-z0-9]+", raw) if part]
        weight = (3.0 if ident else
                  (0.0 if raw in STOPWORDS_EN else 1.0))
        for part in parts:
            remember(part, weight)
    return terms


def _match_expr(query: str, tokenizer: str = "unicode61", codec=None) -> str:
    terms = _query_terms(query, tokenizer, codec)
    if not terms:
        raise WebIndexError("搜索词里没有可检索的词项")
    chosen = [item for item in terms if item["weight"] > 0] or terms
    quoted = ['"' + item["match"].replace('"', '""') + '"' for item in chosen]
    return " OR ".join(dict.fromkeys(quoted))


def _parse_time(text: str) -> datetime | None:
    if not text:
        return None
    try:
        when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _age_days(text: str) -> float:
    when = _parse_time(text)
    if when is None:
        return 3650.0
    return max(0.0, (datetime.now(timezone.utc) - when).total_seconds() / 86400.0)


def _freshness_days(freshness: str | None) -> float | None:
    table = {"day": 1, "d": 1, "week": 7, "w": 7, "month": 30, "m": 30,
             "year": 365, "y": 365}
    return table.get(str(freshness or "").strip().lower())


def _weighted_hit(terms: list[dict], haystack: str) -> float:
    """加权命中率：命中词的权重和 ÷ 全部正权词的权重和（0..1）。"""
    positive = [item for item in terms if item["weight"] > 0]
    total = sum(item["weight"] for item in positive)
    if total <= 0:
        return 0.0
    hay = str(haystack or "").lower()
    got = sum(item["weight"] for item in positive
              if item["token"] in hay)
    return got / total


def _title_hit(query: str, title: str) -> float:
    """兼容旧调用：未加权标题命中率（新排序走 `_weighted_hit`）。"""
    terms = _terms(query)
    if not terms:
        return 0.0
    hay = str(title or "").lower()
    return sum(1 for term in terms if term in hay) / len(terms)


def _trusted() -> set[str]:
    raw = (os.environ.get("SIH_WEBINDEX_TRUST") or "").strip()
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def _trust_hit(domain: str, trust) -> bool:
    """域命中 trust 白名单：`host == 项` 或 `host.endswith("." + 项)`。"""
    host = str(domain or "").lower()
    if not host:
        return False
    for item in trust or []:
        item = str(item).strip().lower()
        if item and (host == item or host.endswith("." + item)):
            return True
    return False


def _rank_config(rank: dict | None) -> dict:
    """包级排序参数 → 运行时配置；无包时用默认＋`SIH_WEBINDEX_TRUST`。

    批 75：`title_penalty` 为可选的标题降权规则；数据缺省为空（不惩罚）。
    """
    cfg = {"half_life_days": DEFAULT_HALF_LIFE_DAYS,
           "trust": [], "title_boost": DEFAULT_TITLE_BOOST,
           "trust_boost": DEFAULT_TRUST_BOOST, "title_penalty": None}
    if rank:
        try:
            value = float(rank.get("half_life_days", cfg["half_life_days"]))
            if value > 0:
                cfg["half_life_days"] = value
        except (TypeError, ValueError):
            pass
        try:
            value = float(rank.get("title_boost", cfg["title_boost"]))
            if value >= 0:
                cfg["title_boost"] = value
        except (TypeError, ValueError):
            pass
        try:
            value = float(rank.get("trust_boost", cfg["trust_boost"]))
            if value >= 0:
                cfg["trust_boost"] = value
        except (TypeError, ValueError):
            pass
        cfg["trust"] = [str(item).strip().lower()
                        for item in (rank.get("trust") or []) if str(item).strip()]
        cfg["title_penalty"] = _compile_title_penalty(
            rank.get("title_penalty"))
    else:
        cfg["trust"] = sorted(_trusted())
    return cfg


def _compile_title_penalty(raw) -> tuple[re.Pattern, float] | None:
    """把 `title_penalty` 数据（字符串或 {pattern, factor}）编译成规则。"""
    if raw in (None, "", {}):
        return None
    if isinstance(raw, str):
        pattern, factor = raw, 0.6
    elif isinstance(raw, dict):
        pattern = str(raw.get("pattern") or "")
        try:
            factor = float(raw.get("factor", 0.6))
        except (TypeError, ValueError) as exc:
            raise WebIndexError(f"title_penalty.factor 必须是数字：{raw!r}") from exc
    else:
        raise WebIndexError(
            f"title_penalty 必须是字符串或 {{pattern, factor}}：{raw!r}")
    if not pattern.strip():
        return None
    if not 0.0 <= factor <= 1.0:
        raise WebIndexError(f"title_penalty.factor 必须在 0..1：{factor}")
    try:
        return re.compile(pattern, re.I), factor
    except re.error as exc:
        raise WebIndexError(f"title_penalty.pattern 非法正则：{exc}") from exc


def _snippet(body: str, query: str, width: int = 240) -> str:
    text = re.sub(r"\s+", " ", str(body or "")).strip()
    if not text:
        return ""
    low = text.lower()
    for term in _terms(query):
        pos = low.find(term)
        if pos >= 0:
            start = max(0, pos - width // 3)
            return text[start:start + width]
    return text[:width]


def local_search(query: str, k: int = 8, freshness: str | None = None,
                 path: str | Path | None = None, *, lang: str | None = None,
                 pack: str | None = None, rank: dict | None = None) -> list[dict]:
    """查本地索引；排序参数来自 `rank{}`（批 49 接线）。

    打分（越大越好，全在候选池 `max(k*5,20)` 内算）：

        bm25_norm = (raw - min) / (max - min)         raw = -bm25()
                     全部相等时取 1.0                  （bm25() 是负值：越负越好）
        title_hit = Σ(命中标题的词权重) / Σ(正权词权重)
        coverage  = Σ(命中标题或正文的词权重) / Σ(正权词权重)
        freshness = exp(-age_days / half_life_days)   age 取 docs.fetched_at
        trust_hit = 1 当域名命中 rank.trust（host==项 或 .项 结尾），否则 0

        score = bm25_norm + 1.0*coverage + title_boost*title_hit
                + trust_boost*trust_hit + 1.0*freshness
        # 批 75：标题命中 title_penalty.pattern 时整分 × factor（数据配置，默认不惩罚）。
        title_penalty = 1.0（未配置）／factor（命中）

    标识符加权（查询侧 ×3）通过 `coverage`／`title_hit` 生效；停用词权重 0，
    只从 MATCH 式里去掉，不改原 query 字符串。

    `lang`／`pack` 过滤在 SQL 层做（不取回来再筛）；`pack` 不给路径时按
    SIH_WEBINDEX_DIR/webindex-<pack>.sqlite 取卷。
    """
    if path is None and pack:
        db = pack_path(pack)
    else:
        db = Path(path).expanduser() if path else index_path()
    if not db.is_file():
        raise WebIndexError(
            f"local 索引不存在：{db}；先跑 webindex add ... 再 crawl"
            "（或用 SIH_WEBINDEX_DIR／SIH_WEBINDEX_PATH 指定）")
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise WebIndexError(f"打不开索引：{db}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    try:
        total = int(conn.execute("SELECT count(*) FROM docs").fetchone()[0])
        if total == 0:
            raise WebIndexError("local 索引为空：先跑 webindex add ... 再 crawl")
        tokenizer = _fts_tokenizer(conn)
        codec, _meta = _read_terms(conn)
        if codec is None:
            terms_state = "absent"
        elif codec.id_rule == "legacy":
            terms_state = "legacy"
        else:
            terms_state = "present"
        terms = _query_terms(query, tokenizer, codec)
        expr = _match_expr(query, tokenizer, codec)
        sql = ("SELECT d.*, bm25(docs_fts) AS rank FROM docs_fts "
               "JOIN docs d ON d.id = docs_fts." + _fts_docid_column(conn) +
               " WHERE docs_fts MATCH ?")
        params: list = [expr]
        if lang:
            sql += " AND d.lang = ?"
            params.append(str(lang))
        if pack:
            sql += " AND d.pack = ?"
            params.append(str(pack))
        sql += " ORDER BY rank LIMIT ?"
        params.append(max(k * 5, 20))
        try:
            rows = conn.execute(sql, params).fetchall()
            # 正文在 conn 关掉前取回（blobstore 路径要从连接里解析）
            bodies = [_row_body(row, conn) for row in rows]
        except sqlite3.Error as exc:
            raise WebIndexError(f"检索失败：{exc}") from exc
    finally:
        conn.close()
    max_days = _freshness_days(freshness)
    cfg = _rank_config(rank)
    raw_scores = [-float(row["rank"] or 0.0) for row in rows]
    lo = min(raw_scores) if raw_scores else 0.0
    hi = max(raw_scores) if raw_scores else 0.0
    out: list[dict] = []
    for i, row in enumerate(rows):
        body = bodies[i]
        age = _age_days(row["fetched_at"])
        if max_days is not None and age > max_days:
            continue
        if hi > lo:
            bm25_norm = (raw_scores[i] - lo) / (hi - lo)
        else:
            bm25_norm = 1.0
        title_hit = _weighted_hit(terms, row["title"])
        coverage = _weighted_hit(terms, f"{row['title']} {body}")
        fresh = math.exp(-age / float(cfg["half_life_days"]))
        trust_hit = _trust_hit(row["domain"], cfg["trust"])
        score = (bm25_norm
                 + COVERAGE_BOOST * coverage
                 + float(cfg["title_boost"]) * title_hit
                 + (float(cfg["trust_boost"]) if trust_hit else 0.0)
                 + fresh)
        penalty = 1.0
        rule = cfg.get("title_penalty")
        if rule is not None and rule[0].search(str(row["title"] or "")):
            penalty = float(rule[1])
            score *= penalty
        item = {
            "title": row["title"],
            "url": row["url"],
            "snippet": _snippet(body, query),
            # 12 位：跨包 z 归一看卷内相对差；4 位会把 bm25 的微小差值抹平
            # （FTS5 的 bm25 在卷内常在 1e-6 量级），抹平后 σ≈0 → 假 no_stats。
            "score": round(score, 12),
            "title_penalty": round(penalty, 6),
            "bm25_norm": round(bm25_norm, 6),
            "coverage": round(coverage, 6),
            "title_hit": round(title_hit, 6),
            "trust_hit": bool(trust_hit),
            "freshness": round(fresh, 6),
            "published": row["published"],
            "fetched_at": row["fetched_at"],
            "sha16": row["content_sha16"],
            "engine": "local",
            "domain": row["domain"],
            "terms": terms_state,
        }
        keys = row.keys()
        if "leaf" not in item and "pack" in keys:
            item["pack"] = row["pack"]
        if "lang" in keys:
            item["lang"] = row["lang"]
        out.append(item)
    out.sort(key=lambda item: (item["score"], item["url"]), reverse=True)
    return out[:k]
