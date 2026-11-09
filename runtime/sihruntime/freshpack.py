"""批 70：知识包新鲜度——清单版本、TTL 探活、增量更新、人签确认。

一句话：**包要知道自己是哪一版、源头的版本变没变；只在用前或显式命令时探，
不跑后台守护进程。**

三件东西：

  · **包清单（manifest）**：每个文档记 `etag`／`last_modified`／`sha16`／
    `fetched_at`；包级记 `built_at`／`pack_version`（`sha16(manifest)`）。
  · **探活（status）**：按 `refresh.ttl_days` 判 `fresh|stale|unknown`；
    只抽样（默认 5%）发 `HEAD`／`If-None-Match`，探不到就是 `unknown`（不猜）。
  · **增量更新（update）**：只重抓 `etag`／`lastmod` 变了的文档，新增文档才抓；
    重建索引只处理变了的块（正文走 CAS blobstore，重复内容不再存第二份）。
  · **人签确认（confirm）**：`refresh.requires_confirmation = true` 的源（法规类）
    没有本版确认记录就拒更新，先跑 `pack confirm`。

本模块**不做后台守护进程**：`status` 只在用前/显式调用时探活；`receipt()`
给检索回执只读 TTL，不联网。

清单落位：与源卷同目录，`webindex-src-<source>.manifest.json`；事件账
`pack-events.ndjson`（append-only，事件型 `pack.updated` / `pack.confirmed`）。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .canon import canonical_json, sha16

SCHEMA = 1
EVENTS_NAME = "pack-events.ndjson"
CHECK_MODES = ("etag", "lastmod", "version_page", "sitemap_lastmod")
#: 类型默认值写进各 `source.toml`（文档 7 天、法规 30 天、新闻 1 天）；
#: 没写 `refresh{}` 的源按文档类兜底。
REFRESH_DEFAULTS = {
    "ttl_days": 7.0,
    "check_mode": "etag",
    "sample_rate": 0.05,
    "requires_confirmation": False,
}
REFRESH_FIELDS = ("ttl_days", "check_mode", "sample_rate",
                  "requires_confirmation")
DEFAULT_SAMPLE_RATE = 0.05
USER_AGENT = "sih-freshpack/1.0"


class FreshpackError(Exception):
    """新鲜度层失败（失败关闭，不冒充成功）。`code` 是稳定错误码。"""

    def __init__(self, message: str, *, code: str = "freshness_error",
                 where: str = "") -> None:
        self.code = code
        self.where = where
        self.reason = message
        super().__init__(f"{where}: {message}" if where else message)


# ---------------------------------------------------------------------------
# 时间与小工具
# ---------------------------------------------------------------------------
def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(when: datetime) -> str:
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_dt(value=None) -> datetime:
    if value is None:
        return _now_dt()
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value)
    if not text:
        return _now_dt()
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return _now_dt()
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _age_days(when, now: datetime) -> float | None:
    if not when:
        return None
    try:
        moment = _as_dt(when)
    except (TypeError, ValueError):
        return None
    return max(0.0, (now - moment).total_seconds() / 86400.0)


def _refresh(source) -> dict:
    raw = getattr(source, "refresh", None)
    if raw is None and isinstance(source, dict):
        raw = source.get("refresh")
    out = dict(REFRESH_DEFAULTS)
    if isinstance(raw, dict):
        for key in REFRESH_FIELDS:
            if key in raw and raw[key] is not None:
                out[key] = raw[key]
    return out


def _manifest_path(source) -> Path:
    volume = Path(source.volume_path()).expanduser()
    return volume.with_name(volume.name.replace(".sqlite", ".manifest.json"))


def manifest_path(source) -> Path:
    """清单路径：`webindex-src-<source>.manifest.json`（与源卷同目录）。"""
    return _manifest_path(source)


def events_path(source) -> Path:
    """事件账：与清单同目录的 `pack-events.ndjson`（append-only）。"""
    return _manifest_path(source).with_name(EVENTS_NAME)


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        raise FreshpackError(f"清单读不了：{path}（{exc}）",
                             code="bad_manifest", where=str(path)) from exc
    if not isinstance(data, dict):
        raise FreshpackError(f"清单顶层不是对象：{path}",
                             code="bad_manifest", where=str(path))
    return data


def manifest_version(manifest: dict) -> str:
    """`pack_version = sha16(manifest)`——只算内容面，不含确认记录。"""
    payload = {
        "schema": int(manifest.get("schema") or SCHEMA),
        "pack": str(manifest.get("pack") or ""),
        "built_at": str(manifest.get("built_at") or ""),
        "refresh": dict(manifest.get("refresh") or REFRESH_DEFAULTS),
        "docs": dict(manifest.get("docs") or {}),
    }
    return sha16(canonical_json(payload))


def _empty_manifest(source, *, built_at: str | None = None) -> dict:
    manifest = {
        "schema": SCHEMA,
        "pack": getattr(source, "name", "") if not isinstance(source, dict)
                else source.get("name", ""),
        "built_at": built_at or _fmt(_now_dt()),
        "refresh": _refresh(source),
        "docs": {},
        "confirmations": [],
    }
    manifest["pack_version"] = manifest_version(manifest)
    return manifest


# ---------------------------------------------------------------------------
# 从卷里读已有文档（旧包没有清单时据此 bootstrap）
# ---------------------------------------------------------------------------
def _volume_docs(source) -> dict:
    path = Path(source.volume_path()).expanduser()
    if not path.is_file():
        return {}
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return {}
    conn.row_factory = sqlite3.Row
    try:
        columns = {str(row[1]) for row in
                   conn.execute("PRAGMA table_info(docs)").fetchall()}
        if not columns:
            return {}
        sha_col = "body_sha16" if "body_sha16" in columns else (
            "content_sha16" if "content_sha16" in columns else "")
        if not sha_col:
            return {}
        rows = conn.execute(
            f"SELECT url, {sha_col} AS digest, fetched_at FROM docs").fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {str(row["url"]): {
        "etag": None,
        "last_modified": None,
        "sha16": str(row["digest"] or ""),
        "fetched_at": str(row["fetched_at"] or ""),
    } for row in rows}


def build_manifest(source, docs: dict | None = None, *,
                   built_at: str | None = None) -> dict:
    """造一张清单；`docs=None` 时从卷里的文档 bootstrap（无 etag＝旧包）。"""
    if docs is None:
        docs = _volume_docs(source)
    clean: dict[str, dict] = {}
    newest = ""
    for url, meta in dict(docs or {}).items():
        meta = dict(meta or {})
        item = {
            "etag": meta.get("etag"),
            "last_modified": meta.get("last_modified"),
            "sha16": str(meta.get("sha16") or ""),
            "fetched_at": str(meta.get("fetched_at") or ""),
        }
        clean[str(url)] = item
        if item["fetched_at"] > newest:
            newest = item["fetched_at"]
    manifest = _empty_manifest(
        source, built_at=built_at or newest or _fmt(_now_dt()))
    manifest["docs"] = clean
    manifest["pack_version"] = manifest_version(manifest)
    return manifest


def load_manifest(source, *, now=None) -> dict:
    """读清单；没有就从卷 bootstrap（**不落盘**，旧包标 `etag=None`）。"""
    path = _manifest_path(source)
    data = _read_json(path)
    if data is None:
        return build_manifest(source, None, built_at=_fmt(_as_dt(now)))
    if not isinstance(data.get("docs"), dict):
        raise FreshpackError(f"清单缺 docs 表：{path}",
                             code="bad_manifest", where=str(path))
    data.setdefault("schema", SCHEMA)
    data.setdefault("pack", getattr(source, "name", ""))
    data.setdefault("refresh", _refresh(source))
    data.setdefault("confirmations", [])
    data["pack_version"] = manifest_version(data)
    return data


def save_manifest(source, manifest: dict) -> Path:
    path = _manifest_path(source)
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = dict(manifest)
    manifest["pack_version"] = manifest_version(manifest)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(canonical_json(manifest) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def _append_event(source, event: dict) -> None:
    path = events_path(source)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(canonical_json(event) + "\n")


# ---------------------------------------------------------------------------
# 探活（只抽样）
# ---------------------------------------------------------------------------
def _local_head(path) -> dict:
    """本地文件（`dir` 型语料）的等价版本头：mtime＋size 当 ETag。"""
    file = Path(str(path)).expanduser()
    try:
        stat = file.stat()
    except OSError as exc:
        return {"status": 0, "etag": "", "last_modified": "",
                "error": str(exc)}
    when = datetime.fromtimestamp(stat.st_mtime, timezone.utc)
    return {"status": 200, "etag": f'"{stat.st_mtime_ns}-{stat.st_size}"',
            "last_modified": _fmt(when), "error": ""}


def _local_get(path) -> dict:
    file = Path(str(path)).expanduser()
    try:
        body = file.read_bytes()
    except OSError as exc:
        return {"status": 0, "body": b"", "etag": "", "last_modified": "",
                "error": str(exc)}
    head = _local_head(path)
    return {"status": 200, "body": body, "etag": head["etag"],
            "last_modified": head["last_modified"], "error": ""}


class HttpTransport:
    """真网探活／抓取；测试用假 transport 替掉（不导入本类）。"""

    def __init__(self, *, timeout: float = 15.0, user_agent: str = USER_AGENT):
        self.timeout = timeout
        self.user_agent = user_agent

    def head(self, url: str, etag: str | None = None,
             last_modified: str | None = None) -> dict:
        if not str(url).lower().startswith(("http://", "https://")):
            return _local_head(url)
        headers = {"User-Agent": self.user_agent}
        if etag:
            headers["If-None-Match"] = str(etag)
        if last_modified:
            headers["If-Modified-Since"] = str(last_modified)
        req = urllib.request.Request(url, method="HEAD", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return {"status": int(getattr(resp, "status", 0) or 0),
                        "etag": resp.headers.get("ETag", ""),
                        "last_modified": resp.headers.get("Last-Modified", ""),
                        "error": ""}
        except urllib.error.HTTPError as exc:
            return {"status": int(exc.code or 0),
                    "etag": exc.headers.get("ETag", "") if exc.headers else "",
                    "last_modified": (exc.headers.get("Last-Modified", "")
                                      if exc.headers else ""),
                    "error": "" if int(exc.code or 0) == 304 else str(exc)}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {"status": 0, "etag": "", "last_modified": "",
                    "error": str(exc)}

    def get(self, url: str) -> dict:
        if not str(url).lower().startswith(("http://", "https://")):
            return _local_get(url)
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                body = resp.read()
                return {"status": int(getattr(resp, "status", 0) or 0),
                        "body": body,
                        "etag": resp.headers.get("ETag", ""),
                        "last_modified": resp.headers.get("Last-Modified", ""),
                        "error": ""}
        except urllib.error.HTTPError as exc:
            return {"status": int(exc.code or 0), "body": b"", "etag": "",
                    "last_modified": "", "error": str(exc)}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return {"status": 0, "body": b"", "etag": "", "last_modified": "",
                    "error": str(exc)}

    def urls(self, source) -> list[str] | None:
        """发现源当前 URL 集合：只展开 `sitemap`／`url` 种子，不深度爬。"""
        found: list[str] = []
        seeds = list(getattr(source, "seeds", []) or [])
        for seed in seeds:
            kind = getattr(seed, "type", "")
            value = getattr(seed, "value", "")
            if kind == "url":
                found.append(str(value))
            elif kind == "sitemap":
                resp = self.get(str(value))
                if int(resp.get("status") or 0) != 200:
                    continue
                text = _decode(resp.get("body") or b"", str(value))
                found.extend(urllib.parse.unquote(item.strip())
                             for item in re.findall(
                                 r"<loc>\s*(.*?)\s*</loc>", text, re.S))
            elif kind == "dir":
                base = Path(str(value)).expanduser()
                if base.is_dir():
                    for path in base.rglob("*"):
                        if path.is_file():
                            found.append(str(path))
        if not found:
            # 只有 seed 型（深度扩散）或 sitemap 暂不可达时，不能把「没发现」
            # 当成「源被删空」——返回 None 让 update 保留现有文档。
            return None
        return sorted(dict.fromkeys(found))


def _decode(body, locator: str = "") -> str:
    if isinstance(body, bytes):
        if body[:2] == b"\x1f\x8b" or str(locator).lower().endswith(".gz"):
            try:
                import gzip
                body = gzip.decompress(body)
            except (OSError, EOFError):
                pass
        return body.decode("utf-8", errors="replace")
    return str(body or "")


def _sample_urls(docs: dict, rate: float) -> list[str]:
    """确定性抽样：按 URL 的 sha16 排序，取前 floor(n×rate) 条（至少 1 条）。"""
    urls = sorted(docs, key=lambda url: (sha16(str(url)), str(url)))
    if not urls:
        return []
    rate = max(0.0, min(1.0, float(rate)))
    if rate <= 0:
        return []
    count = int(len(urls) * rate)
    if count < 1:
        count = 1
    return urls[:count]


def _metadata_missing(docs: dict, mode: str) -> bool:
    """旧包判定：清单所有文档都没有该模式的版本字段。"""
    if not docs:
        return True
    if mode == "etag":
        return all(not item.get("etag") for item in docs.values())
    if mode in ("lastmod", "sitemap_lastmod"):
        return all(not item.get("last_modified") for item in docs.values())
    if mode == "version_page":
        return all(not item.get("sha16") for item in docs.values())
    return False


def _probe(transport, mode: str, url: str, meta: dict) -> tuple[str, dict]:
    """返回 `(same|changed|error, response)`；探不到＝error（不猜）。"""
    try:
        if mode == "version_page":
            if not hasattr(transport, "get"):
                raise FreshpackError("transport 没有 get（version_page 需要）",
                                     code="bad_transport")
            resp = transport.get(url)
        else:
            if hasattr(transport, "head"):
                resp = transport.head(url, meta.get("etag"),
                                      meta.get("last_modified"))
            elif hasattr(transport, "get"):
                resp = transport.get(url)
            else:
                raise FreshpackError("transport 没有 head/get", code="bad_transport")
    except FreshpackError:
        raise
    except Exception as exc:  # noqa: BLE001 —— 探活失败一律 unknown
        return "error", {"status": 0, "error": str(exc)}
    status = int((resp or {}).get("status") or 0)
    if status == 304:
        return "same", resp or {}
    if status == 0 or status >= 400 or (status < 200 and status != 304):
        return "error", resp or {}
    if mode == "etag":
        new = str((resp or {}).get("etag") or "")
        old = str(meta.get("etag") or "")
        if not new:
            return "changed", resp or {}
        return ("same" if new == old else "changed"), resp or {}
    if mode == "lastmod":
        new = str((resp or {}).get("last_modified") or "")
        old = str(meta.get("last_modified") or "")
        if not new:
            return "changed", resp or {}
        return ("same" if new == old else "changed"), resp or {}
    if mode == "version_page":
        body = _decode((resp or {}).get("body") or b"")
        digest = sha16(_title_of(body) + "\n" + _text_of(body))
        old = str(meta.get("sha16") or "")
        return ("same" if digest == old else "changed"), resp or {}
    # sitemap_lastmod：把整张 sitemap 的 Last-Modified 当包级版本。
    new = str((resp or {}).get("last_modified") or "")
    old = str(meta.get("last_modified") or "")
    if not new:
        return "changed", resp or {}
    return ("same" if new == old else "changed"), resp or {}


# ---------------------------------------------------------------------------
# status：TTL 判fresh|stale|unknown；只抽样探活
# ---------------------------------------------------------------------------
def status(source, *, transport=None, now=None, sample_rate=None) -> dict:
    """按 TTL 判定，抽样式探活；输出每源一行所需的全部字段。"""
    now_dt = _as_dt(now)
    now_text = _fmt(now_dt)
    manifest = load_manifest(source, now=now_text)
    refresh = _refresh(source)
    ttl = float(refresh.get("ttl_days", REFRESH_DEFAULTS["ttl_days"]))
    mode = str(refresh.get("check_mode", REFRESH_DEFAULTS["check_mode"]))
    rate = (DEFAULT_SAMPLE_RATE if sample_rate is None
            else float(sample_rate))
    docs = dict(manifest.get("docs") or {})
    age = _age_days(manifest.get("built_at"), now_dt)

    verdict = "unknown"
    if docs and age is not None and not _metadata_missing(docs, mode):
        verdict = "fresh" if age <= ttl else "stale"

    sampled = _sample_urls(docs, rate) if transport is not None else []
    changed = 0
    errors: list[dict] = []
    for url in sampled:
        result, resp = _probe(transport, mode, url, docs.get(url) or {})
        if result == "error":
            errors.append({"url": url,
                           "error": str((resp or {}).get("error") or "probe failed")})
        elif result == "changed":
            changed += 1
    if errors:
        verdict = "unknown"
    elif changed:
        verdict = "stale"

    return {
        "pack": getattr(source, "name", ""),
        "source": getattr(source, "name", ""),
        "ttl_days": ttl,
        "age_days": age,
        "mode": mode,
        "sampled": bool(sampled),
        "sampled_docs": len(sampled),
        "changed": bool(changed),
        "changed_docs": changed,
        "verdict": verdict,
        "pack_version": manifest.get("pack_version", ""),
        "built_at": manifest.get("built_at", ""),
        "docs": len(docs),
        "errors": errors,
        "checked_at": now_text,
    }


def status_line(row: dict) -> str:
    """表格行：`source  ttl  age_days  mode  sampled  changed  verdict`。"""
    age = row.get("age_days")
    age_text = "—" if age is None else f"{float(age):.1f}"
    return (f"{row.get('source', ''):<16}  {float(row.get('ttl_days', 0)):>5.1f}  "
            f"{age_text:>8}  {row.get('mode', ''):<16}  "
            f"{str(bool(row.get('sampled'))).lower():<7}  "
            f"{str(bool(row.get('changed'))).lower():<7}  "
            f"{row.get('verdict', '')}")


# ---------------------------------------------------------------------------
# 确认闸
# ---------------------------------------------------------------------------
def _confirmations(manifest: dict) -> list[dict]:
    raw = manifest.get("confirmations")
    return [dict(item) for item in raw if isinstance(item, dict)] \
        if isinstance(raw, list) else []


def has_confirmation(manifest: dict) -> bool:
    """有本版（`at >= built_at`）的人签记录才算。"""
    built = str(manifest.get("built_at") or "")
    for item in _confirmations(manifest):
        if not str(item.get("by") or "").strip():
            continue
        if not str(item.get("note") or "").strip():
            continue
        if not built or str(item.get("at") or "") >= built:
            return True
    return False


def confirm(source, by: str, note: str, *, now=None) -> dict:
    """人签式确认：落 `pack.confirmed`，供 `update` 校验。"""
    if not str(by or "").strip():
        raise FreshpackError("确认必须写 --by（谁签）",
                             code="missing_confirmer")
    if not str(note or "").strip():
        raise FreshpackError("确认必须写 --note（为什么签）",
                             code="missing_note")
    now_text = _fmt(_as_dt(now))
    manifest = load_manifest(source, now=now_text)
    record = {"by": str(by), "note": str(note), "at": now_text}
    manifest.setdefault("confirmations", []).append(record)
    save_manifest(source, manifest)
    event = {
        "type": "pack.confirmed",
        "pack": manifest.get("pack", getattr(source, "name", "")),
        "by": record["by"],
        "note": record["note"],
        "at": now_text,
        "pack_version": manifest.get("pack_version", ""),
    }
    _append_event(source, event)
    return event


# ---------------------------------------------------------------------------
# 增量更新
# ---------------------------------------------------------------------------
def _title_of(body: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", str(body), re.I | re.S)
    if not match:
        return ""
    return re.sub(r"\s+", " ", match.group(1)).strip()


def _text_of(body: str) -> str:
    """与 webindex 的正文口径对齐：优先取可见文本，退化用原文。"""
    text = str(body or "")
    match = re.search(r"<body[^>]*>(.*?)</body>", text, re.I | re.S)
    if match:
        text = match.group(1)
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", text,
                  flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _sha_for(title: str, body: str) -> str:
    return sha16(f"{title}\n{body}")


def _default_index(source):
    """默认索引器：把变了的文档写进源卷（正文走 CAS blobstore）。"""
    from . import webindex

    def apply(items: list[dict], removed: list[str]) -> int:
        path = Path(source.volume_path()).expanduser()
        conn, _ = webindex._connect(
            path, tokenizer=getattr(source, "tokenizer", None),
            pack=getattr(source, "name", ""),
            score_kind=getattr(source, "score_kind", None), schema_version=2)
        try:
            row = conn.execute(
                "SELECT id FROM sources WHERE pack=? ORDER BY id LIMIT 1",
                (getattr(source, "name", ""),)).fetchone()
            if row is None:
                seeds = list(getattr(source, "seeds", []) or [])
                kind = getattr(seeds[0], "type", "pack") if seeds else "pack"
                locator = (getattr(seeds[0], "resolved", "")
                           if seeds else getattr(source, "name", ""))
                from . import webindex as wi
                added = wi._add_row(conn, kind, str(locator or source.name),
                                    pack=source.name,
                                    lang=getattr(source, "language", ""))
                sid = int(added["source_id"])
            else:
                sid = int(row["id"])
            for item in items:
                webindex._index_doc(
                    conn, sid, item["url"], item["title"], item["body"],
                    item["sha16"], item["fetched_at"],
                    lang=getattr(source, "language", ""),
                    pack=getattr(source, "name", ""))
            for url in removed:
                old = conn.execute("SELECT id FROM docs WHERE url=?",
                                   (url,)).fetchone()
                if old is not None:
                    conn.execute("DELETE FROM docs_fts WHERE rowid=?",
                                 (old["id"],))
                    conn.execute("DELETE FROM docs WHERE id=?", (old["id"],))
        finally:
            conn.close()
        return len(items)

    return apply


def update(source, *, transport=None, now=None, auto=False, index=None,
           mode=None) -> dict:
    """增量更新：只重抓变了的页；新增页才抓；未变跳过。

    `requires_confirmation = true` 且没有本版确认记录 → 拒更新
    （`FreshpackError.code = confirmation_required`），先跑 `pack confirm`。
    """
    started = time.monotonic()
    now_text = _fmt(_as_dt(now))
    manifest = load_manifest(source, now=now_text)
    refresh = _refresh(source)
    mode = str(mode or refresh.get("check_mode", REFRESH_DEFAULTS["check_mode"]))
    if mode not in CHECK_MODES:
        raise FreshpackError(f"未知 check_mode：{mode!r}", code="bad_check_mode")
    if refresh.get("requires_confirmation") and not has_confirmation(manifest):
        raise FreshpackError(
            f"{source.name} 是需人工确认的源（法规类）：先跑 "
            f"`pack confirm --pack {source.name} --by <who> --note <why>`",
            code="confirmation_required", where=str(source.name))
    if transport is None:
        transport = HttpTransport()

    docs = {str(url): dict(meta) for url, meta in
            (manifest.get("docs") or {}).items()}
    old_metadata_missing = _metadata_missing(docs, mode)

    current: list[str] | None = None
    if hasattr(transport, "urls"):
        try:
            current = transport.urls(source)
        except FreshpackError:
            raise
        except Exception as exc:  # noqa: BLE001 —— 发现失败不当作源被删空
            raise FreshpackError(f"发现源 URL 失败：{exc}",
                                 code="discover_failed") from exc
    if current is None:
        current = sorted(docs)
    current = sorted(dict.fromkeys(str(url) for url in current))

    added = [url for url in current if url not in docs]
    removed = [url for url in sorted(docs) if url not in set(current)]

    changed_urls: list[str] = []
    errors: list[dict] = []
    sitemap_changed = False
    if mode == "sitemap_lastmod" and docs and not old_metadata_missing:
        first = sorted(docs)[0]
        result, resp = _probe(transport, mode, first, docs[first])
        if result == "error":
            errors.append({"url": first,
                           "error": str((resp or {}).get("error") or "probe failed")})
        elif result == "changed":
            sitemap_changed = True

    for url in sorted(docs):
        if url in removed:
            continue
        meta = docs[url]
        if old_metadata_missing or not meta.get("etag") and not meta.get(
                "last_modified"):
            changed_urls.append(url)
            continue
        if sitemap_changed:
            changed_urls.append(url)
            continue
        result, resp = _probe(transport, mode, url, meta)
        if result == "error":
            errors.append({"url": url,
                           "error": str((resp or {}).get("error") or "probe failed")})
        elif result == "changed":
            changed_urls.append(url)

    fetched: list[dict] = []
    for url in sorted(dict.fromkeys(changed_urls + added)):
        resp = transport.get(url)
        status_code = int((resp or {}).get("status") or 0)
        if status_code != 200:
            errors.append({"url": url,
                           "error": str((resp or {}).get("error")
                                        or f"HTTP {status_code}")})
            continue
        body = _decode((resp or {}).get("body") or b"", url)
        title = _title_of(body)
        digest = _sha_for(title, _text_of(body))
        old = docs.get(url) or {}
        if url not in added and old.get("sha16") == digest:
            # ETag 变了但正文没变：不重建索引，只更新版本字段。
            docs[url] = {**old,
                         "etag": (resp or {}).get("etag") or old.get("etag"),
                         "last_modified": ((resp or {}).get("last_modified")
                                           or old.get("last_modified")),
                         "fetched_at": now_text}
            continue
        fetched.append({
            "url": url,
            "title": title,
            "body": _text_of(body),
            "raw": body,
            "sha16": digest,
            "etag": str((resp or {}).get("etag") or ""),
            "last_modified": str((resp or {}).get("last_modified") or ""),
            "fetched_at": now_text,
            "added": url in added,
        })

    indexer = index or _default_index(source)
    reindexed = int(indexer(fetched, removed) or len(fetched))
    for item in fetched:
        docs[item["url"]] = {
            "etag": item["etag"],
            "last_modified": item["last_modified"],
            "sha16": item["sha16"],
            "fetched_at": item["fetched_at"],
        }
    for url in removed:
        docs.pop(url, None)

    before = str(manifest.get("pack_version") or "")
    manifest["docs"] = docs
    manifest["built_at"] = now_text
    manifest["refresh"] = refresh
    manifest["pack_version"] = manifest_version(manifest)
    save_manifest(source, manifest)

    event = {
        "type": "pack.updated",
        "pack": manifest.get("pack", getattr(source, "name", "")),
        "before_version": before,
        "after_version": manifest["pack_version"],
        "changed_docs": len(fetched),
        "added": len(added),
        "removed": len(removed),
        "elapsed_s": round(max(0.0, time.monotonic() - started), 6),
        "at": now_text,
        "reindexed": reindexed,
        "errors": errors,
        "auto": bool(auto),
    }
    _append_event(source, event)
    return event


# ---------------------------------------------------------------------------
# 检索回执（只读 TTL，不联网）
# ---------------------------------------------------------------------------
def receipt(source, *, now=None) -> dict:
    """给检索结果带的四字段：`pack_version`／`built_at`／`stale`／`age_days`。

    查不到清单／旧包无版本字段 → `stale = true`（保守：不知道就当可能过期）。
    """
    now_dt = _as_dt(now)
    try:
        manifest = load_manifest(source, now=_fmt(now_dt))
    except FreshpackError:
        return {"pack_version": "", "built_at": "", "stale": True,
                "age_days": None}
    refresh = _refresh(source)
    ttl = float(refresh.get("ttl_days", REFRESH_DEFAULTS["ttl_days"]))
    mode = str(refresh.get("check_mode", REFRESH_DEFAULTS["check_mode"]))
    docs = dict(manifest.get("docs") or {})
    age = _age_days(manifest.get("built_at"), now_dt)
    stale = True
    if docs and age is not None and not _metadata_missing(docs, mode):
        stale = age > ttl
    return {
        "pack_version": str(manifest.get("pack_version") or ""),
        "built_at": str(manifest.get("built_at") or ""),
        "stale": bool(stale),
        "age_days": age,
    }
