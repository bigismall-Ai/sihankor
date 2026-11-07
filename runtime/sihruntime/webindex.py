"""自研搜索索引——爬虫／索引／排序三层，全部标准库（sqlite3 FTS5）。

为什么不是「部署一个聚合器」：`local` 后端查的是**我们自己建的那份索引**，
不代理别人的搜索引擎。爬虫只抓用户显式加进来的源；索引落在用户目录，仓里
不存索引文件。

三层：
  爬虫层  add（url／sitemap／dir／seed）→ crawl（增量、去重、守 robots）
  索引层  SQLite 表 docs＋FTS5 虚表 docs_fts（标题、正文两列）
  排序层  bm25() ＋ 标题命中 0.5 ＋ 新鲜度 0.3*exp(-age/30) ＋ 域可信度

抓取红线：
  · 尊重 robots.txt（urllib.robotparser）与 Crawl-delay；
  · 单域名并发 1、间隔 ≥1 秒（本实现串行，天然并发 1）；
  · 单次 crawl 页数默认上限 200、深度默认 2、单页体积上限 2MB；
  · 只收 text/html／text/plain／text/markdown，其余跳过并落账；
  · URL 规范化（去 fragment、去 utm_*），同内容 sha16 去重；
  · 每次抓取写 crawl_log（url、status、bytes、sha16、时间、结果）。

索引位置：默认 ~/.local/share/sih/webindex.sqlite；SIH_WEBINDEX_PATH 可覆盖。
域可信度白名单：SIH_WEBINDEX_TRUST=example.com,docs.example.org（默认中性）。
"""
from __future__ import annotations

import html
import html.parser
import json
import math
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from .canon import sha16

MAX_PAGE_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_PAGES = 200
DEFAULT_DEPTH = 2
MIN_INTERVAL = 1.0
FETCH_TIMEOUT = 15
MAX_REDIRECTS = 3
USER_AGENT = "sih-webindex/1.0"
ALLOWED_TYPES = ("text/html", "application/xhtml+xml",
                 "text/plain", "text/markdown", "text/x-markdown")
TEXT_SUFFIXES = {".html": "text/html", ".htm": "text/html",
                 ".txt": "text/plain", ".md": "text/markdown",
                 ".markdown": "text/markdown"}

#: 测试可替换的时间／睡眠钩子（生产行为不变）。
_sleep = time.sleep
_monotonic = time.monotonic


class WebIndexError(Exception):
    """索引层错误（缺索引、SQLite 坏、源不存在等）。"""


SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  locator TEXT NOT NULL,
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
  body TEXT NOT NULL,
  content_sha16 TEXT NOT NULL UNIQUE,
  fetched_at TEXT NOT NULL,
  published TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(
  doc_id UNINDEXED, title, body, tokenize='unicode61'
);
CREATE VIRTUAL TABLE IF NOT EXISTS docs_vocab USING fts5vocab(docs_fts, 'row');
CREATE TABLE IF NOT EXISTS crawl_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER,
  url TEXT NOT NULL,
  status INTEGER NOT NULL DEFAULT 0,
  bytes INTEGER NOT NULL DEFAULT 0,
  sha16 TEXT NOT NULL DEFAULT '',
  at TEXT NOT NULL,
  outcome TEXT NOT NULL,
  note TEXT
);
"""


def index_path() -> Path:
    """索引路径：SIH_WEBINDEX_PATH 优先，否则 ~/.local/share/sih/webindex.sqlite。"""
    override = (os.environ.get("SIH_WEBINDEX_PATH") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path(os.path.expanduser("~")) / ".local" / "share" / "sih" / "webindex.sqlite"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _connect(path: str | Path | None = None) -> tuple[sqlite3.Connection, Path]:
    p = Path(path).expanduser() if path else index_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(p), timeout=15)
    except (OSError, sqlite3.Error) as exc:
        raise WebIndexError(f"打不开索引：{p}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
    except sqlite3.Error as exc:
        conn.close()
        raise WebIndexError(
            f"建索引失败（需要 SQLite FTS5 支持）：{exc}") from exc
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


def add(url: str | None = None, sitemap: str | None = None,
        dir: str | None = None, seed=None,
        path: str | Path | None = None) -> dict:
    """加一个源；已存在同 kind＋locator 时返回原 id（added=False）。"""
    kind, locator = _expect_one(url=url, sitemap=sitemap, dir=dir, seed=seed)
    conn, db = _connect(path)
    try:
        with conn:
            row = conn.execute(
                "SELECT id FROM sources WHERE kind=? AND locator=?",
                (kind, locator)).fetchone()
            if row is not None:
                return {"source_id": int(row["id"]), "kind": kind,
                        "locator": locator, "added": False,
                        "path": str(db)}
            cur = conn.execute(
                "INSERT INTO sources(kind, locator, added_at, status) "
                "VALUES(?,?,?,?)", (kind, locator, _now(), "pending"))
            return {"source_id": int(cur.lastrowid), "kind": kind,
                    "locator": locator, "added": True, "path": str(db)}
    finally:
        conn.close()


def drop(source_id: int | None = None, locator: str | None = None,
         url: str | None = None, path: str | Path | None = None) -> dict:
    """删源并连带删它的文档；也可只给 url 删单篇。"""
    conn, _ = _connect(path)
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
                conn.execute("DELETE FROM docs_fts WHERE doc_id=?", (row["id"],))
                conn.execute("DELETE FROM docs WHERE id=?", (row["id"],))
            return {"dropped_sources": 0, "dropped_docs": 1}
        else:
            raise WebIndexError("drop 需要 source_id／locator／url 之一")
        docs = 0
        with conn:
            for sid in ids:
                rows = conn.execute("SELECT id FROM docs WHERE source_id=?",
                                    (sid,)).fetchall()
                for row in rows:
                    conn.execute("DELETE FROM docs_fts WHERE doc_id=?",
                                 (row["id"],))
                    docs += 1
                conn.execute("DELETE FROM docs WHERE source_id=?", (sid,))
                conn.execute("DELETE FROM crawl_log WHERE source_id=?", (sid,))
                conn.execute("DELETE FROM sources WHERE id=?", (sid,))
        return {"dropped_sources": len(ids), "dropped_docs": docs}
    finally:
        conn.close()


def stats(path: str | Path | None = None) -> dict:
    """文档数、词项数、最近更新时间、占用字节。"""
    conn, db = _connect(path)
    try:
        docs = int(conn.execute("SELECT count(*) FROM docs").fetchone()[0])
        sources = int(conn.execute("SELECT count(*) FROM sources").fetchone()[0])
        try:
            terms = int(conn.execute("SELECT count(*) FROM docs_vocab").fetchone()[0])
        except sqlite3.Error:
            terms = 0
        latest = conn.execute("SELECT max(fetched_at) FROM docs").fetchone()[0] or ""
        log_rows = int(conn.execute("SELECT count(*) FROM crawl_log").fetchone()[0])
    finally:
        conn.close()
    size = db.stat().st_size if db.is_file() else 0
    wal = db.with_name(db.name + "-wal")
    if wal.is_file():
        size += wal.stat().st_size
    return {"path": str(db), "docs": docs, "sources": sources, "terms": terms,
            "latest": latest, "bytes": int(size), "crawl_log": log_rows}


# ---------------------------------------------------------------------------
# 爬虫
# ---------------------------------------------------------------------------
class _Crawler:
    def __init__(self, conn: sqlite3.Connection, max_pages: int, depth: int):
        self.conn = conn
        self.max_pages = max_pages
        self.depth = depth
        self.pages = 0
        self.indexed = 0
        self.duplicates = 0
        self.skipped = 0
        self.errors = 0
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last: dict[str, float] = {}

    def log(self, source_id, url, status, nbytes, digest, outcome, note=""):
        self.conn.execute(
            "INSERT INTO crawl_log(source_id,url,status,bytes,sha16,at,outcome,note)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (source_id, url, int(status), int(nbytes), digest, _now(),
             outcome, note[:300]))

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
        return max(MIN_INTERVAL, delay)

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

    def page(self, source_id, url: str, depth_left: int) -> list[str]:
        norm = normalize_url(url)
        if not norm:
            self.skipped += 1
            self.log(source_id, url, 0, 0, "", "bad-url")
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
        over = nbytes > MAX_PAGE_BYTES
        body = body[:MAX_PAGE_BYTES]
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
                             digest, _now())
        if outcome == "indexed":
            self.indexed += 1
        else:
            self.duplicates += 1
        self.log(source_id, final, status, nbytes, digest, outcome,
                 "truncated" if over else "")
        return links if depth_left > 0 else []


def _index_doc(conn, source_id, url, title, body, digest, fetched_at) -> str:
    row = conn.execute("SELECT id, content_sha16 FROM docs WHERE url=?",
                       (url,)).fetchone()
    if row is not None:
        if row["content_sha16"] == digest:
            return "duplicate"
        conn.execute("DELETE FROM docs_fts WHERE doc_id=?", (row["id"],))
        conn.execute("DELETE FROM docs WHERE id=?", (row["id"],))
    other = conn.execute("SELECT id FROM docs WHERE content_sha16=?",
                         (digest,)).fetchone()
    if other is not None:
        return "duplicate"
    cur = conn.execute(
        "INSERT INTO docs(source_id,url,domain,title,body,content_sha16,fetched_at)"
        " VALUES(?,?,?,?,?,?,?)",
        (source_id, url, _domain(url), title, body, digest, fetched_at))
    conn.execute("INSERT INTO docs_fts(doc_id,title,body) VALUES(?,?,?)",
                 (cur.lastrowid, title, body))
    return "indexed"


def _sitemap_urls(locator: str, max_urls: int = 1000) -> list[str]:
    resp = _fetch(locator)
    if resp["status"] != 200:
        raise WebIndexError(f"sitemap 抓取失败 HTTP {resp['status']}：{locator}")
    text = resp["body"].decode("utf-8", errors="replace")
    locs = [html.unescape(item.strip())
            for item in re.findall(r"<loc>\s*(.*?)\s*</loc>", text, re.S)]
    urls: list[str] = []
    nested: list[str] = []
    for item in locs:
        if item.lower().endswith(".xml"):
            nested.append(item)
        else:
            urls.append(item)
    for child in nested[:10]:
        resp = _fetch(child)
        if resp["status"] != 200:
            continue
        child_text = resp["body"].decode("utf-8", errors="replace")
        urls.extend(html.unescape(item.strip()) for item in
                    re.findall(r"<loc>\s*(.*?)\s*</loc>", child_text, re.S))
        if len(urls) >= max_urls:
            break
    return [item for item in (normalize_url(u) for u in urls) if item][:max_urls]


def _crawl_dir(crawler: _Crawler, source_id: int, root: Path) -> None:
    for path in sorted(root.rglob("*")):
        if crawler.pages >= crawler.max_pages:
            break
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        crawler.pages += 1
        ctype = TEXT_SUFFIXES[path.suffix.lower()]
        try:
            raw = path.read_bytes()
        except OSError as exc:
            crawler.errors += 1
            crawler.log(source_id, path.as_uri(), 0, 0, "", "read-error", str(exc))
            continue
        over = len(raw) > MAX_PAGE_BYTES
        raw = raw[:MAX_PAGE_BYTES]
        text = raw.decode("utf-8", errors="replace")
        url = path.resolve().as_uri()
        if ctype == "text/html":
            title, content, _ = _parse_page(text)
        else:
            title, content = _plain_title(text), _clean_lines(text)
        if not content:
            crawler.skipped += 1
            crawler.log(source_id, url, 200, len(raw), "", "empty")
            continue
        digest = sha16(title + "\n" + content)
        outcome = _index_doc(crawler.conn, source_id, url, title, content,
                             digest, _now())
        if outcome == "indexed":
            crawler.indexed += 1
        else:
            crawler.duplicates += 1
        crawler.log(source_id, url, 200, len(raw), digest, outcome,
                    "truncated" if over else "")


def crawl(source_id: int | None = None, max_pages: int = DEFAULT_MAX_PAGES,
          depth: int = DEFAULT_DEPTH, path: str | Path | None = None) -> dict:
    """对已加源抓取（增量）。页数／深度是本次硬顶；串行＝单域名并发 1。"""
    try:
        max_pages = int(max_pages)
        depth = int(depth)
    except (TypeError, ValueError) as exc:
        raise WebIndexError("max_pages／depth 必须是整数") from exc
    if max_pages < 1:
        raise WebIndexError("max_pages 必须 ≥ 1")
    if depth < 0:
        raise WebIndexError("depth 必须 ≥ 0")
    conn, db = _connect(path)
    crawler = _Crawler(conn, max_pages, depth)
    try:
        if source_id is not None:
            rows = conn.execute("SELECT * FROM sources WHERE id=?",
                                (int(source_id),)).fetchall()
            if not rows:
                raise WebIndexError(f"源不存在：{source_id}")
        else:
            rows = conn.execute("SELECT * FROM sources ORDER BY id").fetchall()
        if not rows:
            raise WebIndexError("没有可抓的源：先 webindex add ...")
        with conn:
            for source in rows:
                kind = source["kind"]
                locator = source["locator"]
                sid = int(source["id"])
                if kind == "dir":
                    _crawl_dir(crawler, sid, Path(locator))
                else:
                    if kind == "sitemap":
                        seeds = _sitemap_urls(locator)
                    elif kind == "seed":
                        seeds = [u for u in locator.splitlines() if u]
                    else:
                        seeds = [locator]
                    # 单页与 sitemap 列出的 URL 都当叶子；seed 才按 depth 扩散。
                    limit_depth = 0 if kind in ("url", "sitemap") else depth
                    for seed in seeds:
                        queue: deque[tuple[str, int]] = deque([(seed, 0)])
                        seen: set[str] = set()
                        while queue and crawler.pages < max_pages:
                            current, level = queue.popleft()
                            if current in seen:
                                continue
                            seen.add(current)
                            links = crawler.page(sid, current,
                                                 limit_depth - level)
                            if crawler.pages >= max_pages:
                                break
                            if level < limit_depth:
                                for link in links:
                                    if link not in seen:
                                        queue.append((link, level + 1))
                conn.execute("UPDATE sources SET updated_at=?, status=? WHERE id=?",
                             (_now(), "ok", sid))
        return {"path": str(db), "sources": len(rows), "pages": crawler.pages,
                "indexed": crawler.indexed, "duplicates": crawler.duplicates,
                "skipped": crawler.skipped, "errors": crawler.errors,
                "max_pages": max_pages, "depth": depth,
                "stats": stats(path)}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 检索与排序
# ---------------------------------------------------------------------------
def _terms(query: str) -> list[str]:
    return [t for t in re.findall(r"[\w]+", str(query or "").lower())
            if len(t) > 1]


def _match_expr(query: str) -> str:
    terms = _terms(query)
    if not terms:
        raise WebIndexError("搜索词里没有可检索的词项")
    quoted = ['"' + term.replace('"', '""') + '"' for term in terms]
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


def _title_hit(query: str, title: str) -> float:
    terms = _terms(query)
    if not terms:
        return 0.0
    hay = str(title or "").lower()
    return sum(1 for term in terms if term in hay) / len(terms)


def _trusted() -> set[str]:
    raw = (os.environ.get("SIH_WEBINDEX_TRUST") or "").strip()
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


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
                 path: str | Path | None = None) -> list[dict]:
    """查本地索引：bm25 ＋ 标题命中 ＋ 新鲜度 ＋ 域可信度。空索引明确报错。"""
    db = Path(path).expanduser() if path else index_path()
    if not db.is_file():
        raise WebIndexError(
            f"local 索引不存在：{db}；先跑 webindex add ... 再 crawl"
            "（或用 SIH_WEBINDEX_PATH 指定）")
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise WebIndexError(f"打不开索引：{db}（{exc}）") from exc
    conn.row_factory = sqlite3.Row
    try:
        total = int(conn.execute("SELECT count(*) FROM docs").fetchone()[0])
        if total == 0:
            raise WebIndexError("local 索引为空：先跑 webindex add ... 再 crawl")
        expr = _match_expr(query)
        try:
            rows = conn.execute(
                "SELECT d.*, bm25(docs_fts) AS rank FROM docs_fts "
                "JOIN docs d ON d.id = docs_fts.doc_id "
                "WHERE docs_fts MATCH ? ORDER BY rank LIMIT ?",
                (expr, max(k * 5, 20))).fetchall()
        except sqlite3.Error as exc:
            raise WebIndexError(f"检索失败：{exc}") from exc
    finally:
        conn.close()
    max_days = _freshness_days(freshness)
    trusted = _trusted()
    out: list[dict] = []
    for row in rows:
        age = _age_days(row["fetched_at"])
        if max_days is not None and age > max_days:
            continue
        base = -float(row["rank"] or 0.0)
        fresh = math.exp(-age / 30.0)
        trust = 0.2 if row["domain"] in trusted else 0.0
        score = base + 0.5 * _title_hit(query, row["title"]) + 0.3 * fresh + trust
        out.append({
            "title": row["title"],
            "url": row["url"],
            "snippet": _snippet(row["body"], query),
            "score": round(score, 4),
            "published": row["published"],
            "fetched_at": row["fetched_at"],
            "sha16": row["content_sha16"],
            "engine": "local",
            "domain": row["domain"],
        })
    out.sort(key=lambda item: item["score"], reverse=True)
    return out[:k]
