"""搜索后端注册表——默认查**我们自己的索引**（local），外部 API 可选。

设计口径（批 42 修订）：
  · 默认后端是 `local`：查 `webindex` 自建的 SQLite＋FTS5 索引，不代理别人的
    搜索引擎。索引由 `webindex add → crawl` 建（爬虫层见 webindex.py）。
  · `searxng` 仍保留为可选后端（自建实例地址来自 SIH_SEARCH_URL），商业 API
    （tavily／brave／exa／serper）同样可选。
  · **后端地址一律来自环境变量**，代码里不写死任何内部主机；默认值只能是
    `localhost` 或空。缺配置就抛 `SearchBackendError`（由 devices.websearch
    转成 DeviceError），**绝不静默返回空**。
  · 归一结构：
        {title, url, snippet, published, engine, snippet_sha16}
    `published` 未知时为 None（键始终在，结构可对表）。local 另带 score。
  · 选择顺序：入参 backend > 环境变量 SIH_SEARCH_BACKEND > 默认 local。
  · SIH_SEARCH_RERANK=1 时再做一次朴素重排：
        rerank_score = 0.6*词面命中 + 0.3*新鲜度 + 0.1*短链偏好
    结果按分数降序；local 原有的 score 保留，不覆盖。
  · HTTP 走系统代理（urllib 默认读 HTTP_PROXY／HTTPS_PROXY）；测试可注入
    transport（method, url, headers, body, timeout）→ {status, headers, body}。

环境变量清单：
    SIH_WEBINDEX_PATH     local 索引文件（默认 ~/.local/share/sih/webindex.sqlite）
    SIH_WEBINDEX_TRUST    local 域可信度白名单（逗号分隔，默认中性）
    SIH_SEARCH_URL        searxng 自建实例根地址（例 http://localhost:8080）
    TAVILY_API_KEY        tavily
    BRAVE_API_KEY         brave
    EXA_API_KEY           exa
    SERPER_API_KEY        serper
    SIH_SEARCH_BACKEND    全局默认后端名（可被入参 backend 覆盖）
    SIH_SEARCH_RERANK     "1"/"true" 时开启重排
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from .canon import sha16


class SearchBackendError(Exception):
    """后端不可用（缺环境变量、HTTP 错、返回体坏）。"""


DEFAULT_BACKEND = "local"
SEARCH_TIMEOUT = 20
MAX_RESULTS = 50
_RERANK_TRUTHY = frozenset({"1", "true", "yes", "on"})

#: 新鲜度词 → 各后端自己的取值。不认识的词原样忽略（不猜）。
_FRESHNESS_DAYS = {"day": 1, "d": 1, "1d": 1,
                   "week": 7, "w": 7, "7d": 7,
                   "month": 30, "m": 30, "30d": 30,
                   "year": 365, "y": 365, "365d": 365}
_SEARX_TIME_RANGE = {"day": "day", "d": "day", "1d": "day",
                     "week": "week", "w": "week", "7d": "week",
                     "month": "month", "m": "month", "30d": "month",
                     "year": "year", "y": "year", "365d": "year"}
_BRAVE_FRESHNESS = {"day": "pd", "d": "pd", "1d": "pd",
                    "week": "pw", "w": "pw", "7d": "pw",
                    "month": "pm", "m": "pm", "30d": "pm",
                    "year": "py", "y": "py", "365d": "py"}
_SERPER_TBS = {"day": "qdr:d", "d": "qdr:d", "1d": "qdr:d",
               "week": "qdr:w", "w": "qdr:w", "7d": "qdr:w",
               "month": "qdr:m", "m": "qdr:m", "30d": "qdr:m",
               "year": "qdr:y", "y": "qdr:y", "365d": "qdr:y"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_WHITESPACE_RE = re.compile(r"\s+")


def canon_query(query: str) -> str:
    """RET-02 查询规范形：任意连续空白折叠成单个空格并去首尾。

    只按 Python ``\\s``（含全角空格等 Unicode 空白）折叠；不改大小写、不做
    同义词／标点替换。幂等：``canon_query(canon_query(x)) == canon_query(x)``；
    空串保持空串。
    """
    return _WHITESPACE_RE.sub(" ", str(query or "")).strip()


def _url_key(url: str) -> str:
    """去重键：优先复用 ``webindex.normalize_url``；它返回空串时退回原 strip 值。"""
    text = str(url or "").strip()
    if not text:
        return ""
    from . import webindex
    return webindex.normalize_url(text) or text


def _dedupe_by_url(rows: list[dict]) -> tuple[list[dict], int]:
    """按规范化 URL 去重（保留首次出现）；无 url 的行原样保留，不额外丢。"""
    seen: set[str] = set()
    kept: list[dict] = []
    for row in rows:
        key = _url_key(row.get("url"))
        if key:
            if key in seen:
                continue
            seen.add(key)
        kept.append(row)
    return kept, len(rows) - len(kept)


def _default_transport(method: str, url: str, headers: dict | None = None,
                       body: bytes | None = None, timeout: int = SEARCH_TIMEOUT) -> dict:
    """默认出网口（urllib；系统代理照环境变量走）。"""
    req = urllib.request.Request(url, data=body, method=method.upper(),
                                 headers=dict(headers or {}))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"status": int(getattr(resp, "status", 0) or 0),
                    "headers": dict(resp.headers or {}),
                    "body": resp.read(4 * 1024 * 1024)}
    except urllib.error.HTTPError as exc:
        return {"status": int(exc.code or 0),
                "headers": dict(exc.headers or {}),
                "body": exc.read() or b""}
    except urllib.error.URLError as exc:
        raise SearchBackendError(f"搜索请求失败：{exc.reason}") from exc


def _post_json(method: str, url: str, payload: dict, headers: dict | None,
               transport) -> dict:
    merged = {"Content-Type": "application/json", "Accept": "application/json"}
    merged.update(headers or {})
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return (transport or _default_transport)(method, url, merged, body, SEARCH_TIMEOUT)


def _get_json(url: str, headers: dict | None, transport) -> dict:
    merged = {"Accept": "application/json"}
    merged.update(headers or {})
    return (transport or _default_transport)("GET", url, merged, None, SEARCH_TIMEOUT)


def _payload(resp: dict, backend: str) -> dict:
    status = int(resp.get("status") or 0)
    if status >= 400:
        raise SearchBackendError(f"{backend} 后端返回 HTTP {status}")
    body = resp.get("body")
    if isinstance(body, dict):
        return body
    if isinstance(body, bytes):
        text = body.decode("utf-8", errors="replace")
    else:
        text = str(body or "")
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SearchBackendError(f"{backend} 后端返回的不是 JSON") from exc
    if not isinstance(doc, dict):
        raise SearchBackendError(f"{backend} 后端返回体不是对象")
    return doc


def _norm(title, url, snippet, published, engine) -> dict:
    title = str(title or "").strip()
    url = str(url or "").strip()
    snippet = str(snippet or "").strip()
    return {"title": title, "url": url, "snippet": snippet,
            "published": (str(published).strip() or None) if published else None,
            "engine": engine, "snippet_sha16": sha16(snippet)}


def _required_env(name: str, backend: str) -> str:
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise SearchBackendError(
            f"{backend} 后端需要设置环境变量 {name}"
            + ("（自建 SearXNG 根地址，例 http://localhost:8080）"
               if name == "SIH_SEARCH_URL" else "（到对应服务申请 API key）"))
    return value


def _search_local(query: str, k: int, freshness: str | None, transport) -> list[dict]:
    """查自建索引（不经 HTTP，transport 用不上）。"""
    _ = transport
    from . import webindex
    try:
        return webindex.local_search(query, k=k, freshness=freshness)
    except webindex.WebIndexError as exc:
        raise SearchBackendError(str(exc)) from exc


def _search_searxng(query: str, k: int, freshness: str | None, transport) -> list[dict]:
    base = _required_env("SIH_SEARCH_URL", "searxng")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme.lower() not in ("http", "https"):
        raise SearchBackendError(
            "SIH_SEARCH_URL 必须以 http:// 或 https:// 开头")
    params = {"q": query, "format": "json", "safesearch": "0"}
    fresh = _SEARX_TIME_RANGE.get(str(freshness or "").lower())
    if fresh:
        params["time_range"] = fresh
    url = base.rstrip("/") + "/search?" + urllib.parse.urlencode(params)
    doc = _payload(_get_json(url, None, transport), "searxng")
    rows = []
    for item in doc.get("results") or []:
        if not isinstance(item, dict):
            continue
        rows.append(_norm(item.get("title"), item.get("url"),
                          item.get("content"), item.get("publishedDate")
                          or item.get("published"),
                          item.get("engine") or "searxng"))
    return rows


def _search_tavily(query: str, k: int, freshness: str | None, transport) -> list[dict]:
    key = _required_env("TAVILY_API_KEY", "tavily")
    payload = {"api_key": key, "query": query, "max_results": k,
               "search_depth": "basic", "include_answer": False}
    days = _FRESHNESS_DAYS.get(str(freshness or "").lower())
    if days:
        payload["days"] = days
    resp = _post_json("POST", "https://api.tavily.com/search", payload, None, transport)
    doc = _payload(resp, "tavily")
    rows = []
    for item in doc.get("results") or []:
        if not isinstance(item, dict):
            continue
        rows.append(_norm(item.get("title"), item.get("url"),
                          item.get("content"), item.get("published_date"),
                          "tavily"))
    return rows


def _search_brave(query: str, k: int, freshness: str | None, transport) -> list[dict]:
    key = _required_env("BRAVE_API_KEY", "brave")
    params = {"q": query, "count": k}
    fresh = _BRAVE_FRESHNESS.get(str(freshness or "").lower())
    if fresh:
        params["freshness"] = fresh
    url = ("https://api.search.brave.com/res/v1/web/search?"
           + urllib.parse.urlencode(params))
    headers = {"X-Subscription-Token": key,
               "Accept": "application/json"}
    doc = _payload(_get_json(url, headers, transport), "brave")
    web = doc.get("web") or {}
    rows = []
    for item in web.get("results") or []:
        if not isinstance(item, dict):
            continue
        rows.append(_norm(item.get("title"), item.get("url"),
                          item.get("description"), item.get("page_age"),
                          "brave"))
    return rows


def _search_exa(query: str, k: int, freshness: str | None, transport) -> list[dict]:
    key = _required_env("EXA_API_KEY", "exa")
    payload = {"query": query, "numResults": k,
               "contents": {"text": {"maxCharacters": 1200}}}
    days = _FRESHNESS_DAYS.get(str(freshness or "").lower())
    if days:
        start = datetime.now(timezone.utc) - timedelta(days=days)
        payload["startPublishedDate"] = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    headers = {"x-api-key": key, "Content-Type": "application/json"}
    resp = _post_json("POST", "https://api.exa.ai/search", payload, headers, transport)
    doc = _payload(resp, "exa")
    rows = []
    for item in doc.get("results") or []:
        if not isinstance(item, dict):
            continue
        rows.append(_norm(item.get("title"), item.get("url"),
                          item.get("text") or item.get("snippet"),
                          item.get("publishedDate"), "exa"))
    return rows


def _search_serper(query: str, k: int, freshness: str | None, transport) -> list[dict]:
    key = _required_env("SERPER_API_KEY", "serper")
    payload = {"q": query, "num": k}
    tbs = _SERPER_TBS.get(str(freshness or "").lower())
    if tbs:
        payload["tbs"] = tbs
    headers = {"X-API-KEY": key, "Content-Type": "application/json"}
    resp = _post_json("POST", "https://google.serper.dev/search", payload,
                      headers, transport)
    doc = _payload(resp, "serper")
    rows = []
    for item in doc.get("organic") or []:
        if not isinstance(item, dict):
            continue
        rows.append(_norm(item.get("title"), item.get("link"),
                          item.get("snippet"), item.get("date"), "serper"))
    return rows


#: 注册表：名字 → 需要的环境变量＋取数函数。加后端只加一行，不改分发逻辑。
BACKENDS: dict[str, dict] = {
    "local": {"env": ("SIH_WEBINDEX_PATH",), "run": _search_local,
              "note": "自建索引，默认"},
    "searxng": {"env": ("SIH_SEARCH_URL",), "run": _search_searxng,
                "note": "自建实例（可选）"},
    "tavily": {"env": ("TAVILY_API_KEY",), "run": _search_tavily, "note": ""},
    "brave": {"env": ("BRAVE_API_KEY",), "run": _search_brave, "note": ""},
    "exa": {"env": ("EXA_API_KEY",), "run": _search_exa, "note": ""},
    "serper": {"env": ("SERPER_API_KEY",), "run": _search_serper, "note": ""},
}

_BACKEND_NAMES = tuple(BACKENDS)


def pick_backend(backend: str | None = None) -> str:
    """入参 > SIH_SEARCH_BACKEND > 默认；不认识的名字失败关闭并列出可选值。"""
    name = str(backend or "").strip().lower()
    if not name:
        name = (os.environ.get("SIH_SEARCH_BACKEND") or "").strip().lower()
    if not name:
        name = DEFAULT_BACKEND
    if name not in BACKENDS:
        raise SearchBackendError(
            f"未知搜索后端：{name!r}（可选：{'、'.join(_BACKEND_NAMES)}）")
    return name


def rerank_enabled() -> bool:
    return (os.environ.get("SIH_SEARCH_RERANK") or "").strip().lower() in _RERANK_TRUTHY


def _lexical(query: str, row: dict) -> float:
    terms = [t for t in re.findall(r"[\w]+", query.lower()) if len(t) > 1]
    if not terms:
        return 0.0
    hay = (row.get("title", "") + " " + row.get("snippet", "")).lower()
    return sum(1 for t in terms if t in hay) / len(terms)


def _freshness(published) -> float:
    if not published:
        return 0.5
    text = str(published).strip().replace("Z", "+00:00")
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return 0.5
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    days = max(0.0, (datetime.now(timezone.utc) - when).total_seconds() / 86400.0)
    return 1.0 / (1.0 + days / 30.0)


def _short_link(url: str) -> float:
    return 1.0 / (1.0 + len(str(url or "")) / 80.0)


def score_rows(query: str, rows: list[dict]) -> list[dict]:
    """朴素重排：0.6 词面 + 0.3 新鲜度 + 0.1 短链；返回带 score 的降序副本。

    RET-04：同分时按 ``url``／``title``／``snippet_sha16`` 升序确定性兜底，
    结果与输入行顺序无关。
    """
    scored = []
    for row in rows:
        score = (0.6 * _lexical(query, row)
                 + 0.3 * _freshness(row.get("published"))
                 + 0.1 * _short_link(row.get("url")))
        item = dict(row)
        item["rerank_score"] = round(score, 4)
        # local 的 score 是 bm25＋三项加权算出来的，重排不覆盖它。
        if "score" not in item:
            item["score"] = item["rerank_score"]
        scored.append(item)
    scored.sort(key=lambda item: (
        -item["rerank_score"],
        str(item.get("url") or ""),
        str(item.get("title") or ""),
        str(item.get("snippet_sha16") or ""),
    ))
    return scored


def search(query: str, k: int = 8, backend: str | None = None,
           freshness: str | None = None, *, packs=None, lang: str | None = None,
           transport=None) -> dict:
    """跑一次搜索并归一。缺配置／后端错一律抛 SearchBackendError（不返回空）。

    `packs=[...]`（leaf 名或 bundle 名）走跨包检索：各卷独立查 → 去重 →
    z-score 归一 → 重排（SPEC v2 §10）；降级由回执的 `partial`／
    `missing_leaves`／`no_stats` 标注，只有全部卷不可用才报错。
    """
    text = canon_query(query)
    if not text:
        raise SearchBackendError("websearch 缺 query（搜索词不能为空）")
    try:
        cap = int(k)
    except (TypeError, ValueError) as exc:
        raise SearchBackendError(f"websearch 的 k 必须是整数：{k!r}") from exc
    if cap < 1 or cap > MAX_RESULTS:
        raise SearchBackendError(f"websearch 的 k 必须在 1..{MAX_RESULTS}：{cap}")
    if packs:
        name = pick_backend(backend)
        if name != "local":
            raise SearchBackendError(
                f"packs 只支持 local 后端（收到 backend={name!r}）")
        from . import domainpacks
        try:
            out = domainpacks.search_packs(text, packs, k=cap, lang=lang)
        except domainpacks.DomainPackError as exc:
            raise SearchBackendError(str(exc)) from exc
        except Exception as exc:
            raise SearchBackendError(f"跨包检索失败：{exc}") from exc
        text_rows, dropped = _dedupe_by_url(out.get("results") or [])
        out["results"] = text_rows
        out.update({"backend": "local", "query": text, "k": cap,
                    "count": len(text_rows), "fetched_at": _now_iso(),
                    "dropped_duplicates": dropped})
        if rerank_enabled():
            text_rows = score_rows(text, text_rows)
            out["results"] = text_rows
            out["count"] = len(text_rows)
        out["reranked"] = rerank_enabled()
        # 截断留痕：`domainpacks.search_packs` 在内部按 k 截断且不回传截断前
        # 总数，本条分支只能看到切片后的条数——如实报回执可见条数，不臆造
        # 截断前总数（要真总数须改 domainpacks，不在本单范围）。
        out["total_seen"] = len(out.get("results") or [])
        out["truncated"] = False
        return out
    name = pick_backend(backend)
    try:
        rows = BACKENDS[name]["run"](text, cap, freshness, transport)
    except SearchBackendError:
        raise
    except Exception as exc:  # 后端解析等意外统一归一
        raise SearchBackendError(f"{name} 后端失败：{exc}") from exc
    rows = [row for row in rows if row.get("url")]
    rows, dropped = _dedupe_by_url(rows)
    total_seen = len(rows)
    rows = rows[:cap]
    reranked = rerank_enabled()
    if reranked:
        rows = score_rows(text, rows)
    return {"backend": name, "query": text, "fetched_at": _now_iso(),
            "results": rows, "count": len(rows), "k": cap,
            "reranked": reranked, "status": "ok",
            "total_seen": total_seen, "truncated": total_seen > len(rows),
            "dropped_duplicates": dropped}
