"""行业包（domain pack）加载器——source → domain → bundle 三层，配置错一律失败关闭。

口径见 `experiments/domainpacks/SPEC.md`（v3 含 §11「源与行业的拆分」）：
  · **源（source）** 住 `sources/<name>/source.toml`：抓什么、怎么抓、许可、
    更新节奏、健康策略。一个源只抓一次、只存一份卷
    `webindex-src-<source>.sqlite`。
  · **行业包（domain/leaf）** 住 `domains/<name>/domain.toml`：只用
    `uses = [{source, weight, half_life_days, filter}]` 声明订阅与查询期权重，
    **不存 seeds、不建卷**。
  · **哨符包（bundle）** 住 `domains/<name>/bundle.toml`：声明成员 domain 与
    合并规则，解析链是 bundle → domains → sources。
  · **配置错 = 拒绝加载**（抛 `DomainPackError`），不建索引、不抓网页；
    **运行期错（卷缺失／统计不足）= 降级并标注**，绝不冒充成功。
  · 加载阶段零副作用：打开卷只发生在检索时。

本模块只认字段名与枚举值，**不认任何行业名**；`py`／`cn-law` 之类只出现在数据里面。

对外接口：
    load_pack(name, root=None)        -> Leaf | Bundle
    load_source(name, root=None)      -> Source
    load_bundle / load_leaf           （内部同名包装，测试与工具可直接用）
    search_packs(query, packs, k, lang) -> 合并后的检索回执
    normalize_url_key(url)            -> §10.8 的 URL 归一键

环境变量：
    SIH_DOMAIN_ROOT   数据根（含 `domains/` 与 `sources/`），缺省 `./domains`
    SIH_SOURCE_ROOT   源根，缺省 `<数据根>/sources`
    SIH_WEBINDEX_DIR  卷目录，缺省 `~/.local/share/sih`（见 webindex.py）

失败关闭的错误码（`DomainPackError.code`，测试与报告对表用）：
    pack_not_found / both_forms / unknown_field / bad_schema_version / bad_kind
    bad_name / missing_field / bad_language / bad_seed_type / bad_seed_value
    bad_regex / duplicate_seed / bad_range / robots_required / bad_trust
    bad_index_path / tokenizer_unsupported / tokenizer_language_mismatch
    unknown_tool / duplicate_tool / unknown_gate / bad_gate_params
    bad_task_id / duplicate_task / missing_task / bad_task
    gate_not_declared / gate_class_mismatch / gate_command_placeholder
    bad_provenance / bad_rights
    missing_member / nested_bundle / source_cycle / duplicate_leaf_name
    score_kind_mismatch / bundle_forbidden_field
    legacy_seeds / legacy_field / unknown_source / bad_use / bad_fetch / bad_health
 检索期（`search_packs`）：no_usable_volume / score_kind_mismatch / degraded_leaves
"""
from __future__ import annotations

import math
import os
import re
import tomllib

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_ROOT = "./domains"
ROOT_ENV = "SIH_DOMAIN_ROOT"

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
TASK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
INCLUDE_RE = re.compile(r"^[a-z0-9][a-z0-9-]*/[a-z][a-z0-9-]{1,31}$")
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")

SOURCE_KINDS = ("web", "corpus")
SEED_TYPES = ("url", "sitemap", "dir", "seed")
LANGUAGES = ("en", "zh")
#: 规格 §2.4 的闭集；`jieba` 先在闭集里保留，但运行时还没实现（见下）。
TOKENIZERS = ("unicode61", "trigram", "jieba")
AVAILABLE_TOKENIZERS = ("unicode61", "trigram")
TOKENIZER_BY_LANGUAGE = {"en": ("unicode61", "trigram"),
                         "zh": ("trigram", "jieba")}
SCORE_KINDS = ("bm25", "bm25-trigram", "hybrid")

LEAF_FIELDS = ("schema_version", "kind", "name", "description", "language",
               "uses", "tools", "gates", "tasks", "rights")
#: 旧写法（seeds／crawl／rank／index）留在 domain.toml 时逐字段给迁移提示，不静默兼容。
LEGACY_LEAF_FIELDS = {
    "seeds": "种子已迁到 sources/<source>/source.toml；domain.toml 改用 "
             "uses = [{ source = ..., weight = ..., half_life_days = ... }]",
    "crawl": "抓取参数属于源：迁到 sources/<source>/source.toml 的 [crawl]",
    "rank": "trust 属于源：迁到 sources/<source>/source.toml 的 [rank]；"
            "半衰期属于行业订阅：写在 uses[].half_life_days",
    "index": "卷与分词器属于源：删掉 domain.toml 的 [index]；源语言决定分词器"
             "（en→unicode61，zh→trigram），卷名 webindex-src-<source>.sqlite",
}
BUNDLE_FIELDS = ("schema_version", "kind", "name", "description", "includes",
                 "index", "merge", "tools", "tasks", "gates")
SOURCE_FIELDS = ("schema_version", "kind", "name", "description", "language",
                 "license", "seeds", "crawl", "sitemap", "fetch", "health",
                 "rank", "rights", "refresh")
SOURCE_RIGHTS_FIELDS = ("import_only_hosts",)
USE_FIELDS = ("source", "weight", "half_life_days", "filter")
FETCH_FIELDS = ("timeout_s", "retries", "backoff_s", "respect_retry_after",
                "user_agent", "proxy_env")
HEALTH_FIELDS = ("failure_threshold", "cooldown_s")
SEED_FIELDS = ("type", "value", "include", "exclude", "requires_authorization",
               "max_depth")
CRAWL_FIELDS = ("max_pages", "max_depth", "per_domain_delay_s",
                "max_bytes_per_page", "obey_robots", "revisit_days",
                "per_source_max_pages")
RANK_FIELDS = ("half_life_days", "trust", "title_boost", "length_penalty",
               "trust_boost")
#: 批 70：源刷新策略（按类型写进各 source.toml：文档 7 天／法规 30 天／新闻 1 天）。
REFRESH_FIELDS = ("ttl_days", "check_mode", "sample_rate",
                  "requires_confirmation")
REFRESH_MODES = ("etag", "lastmod", "version_page", "sitemap_lastmod")
REFRESH_DEFAULTS = {"ttl_days": 7.0, "check_mode": "etag",
                    "sample_rate": 0.05, "requires_confirmation": False}
INDEX_FIELDS_V1 = ("path", "tokenizer")
INDEX_FIELDS_V2 = ("path", "tokenizer", "score_kind")
RIGHTS_FIELDS = ("import_only_hosts", "requires_authorization")
MERGE_FIELDS = ("dedup_by", "order", "normalize", "per_leaf_k",
                "min_results_for_stats", "sigma_floor", "allow_mixed_scores",
                "on_degraded")
TASK_FIELDS = ("id", "question", "task_class", "gate", "gate_params",
               "answer_path", "expect", "standard", "confidence",
               "provenance", "notes")
EXPECT_FIELDS = ("answer_must_include", "url_domains")

CRAWL_DEFAULTS = {"max_pages": 200, "max_depth": 2,
                  "per_domain_delay_s": 1.0,
                  "max_bytes_per_page": 2 * 1024 * 1024,
                  "obey_robots": True, "revisit_days": 7,
                  #: 0／None＝自动：ceil(max_pages / 本次源数)，轮转调度（批 53）
                  "per_source_max_pages": None}
RANK_DEFAULTS = {"half_life_days": 30, "trust": [],
                 "title_boost": 0.5, "length_penalty": 0.0,
                 "trust_boost": 0.2}
#: 源内只声明可信域与标题权重／降权；半衰期/权重属于行业订阅（uses[]）。
SOURCE_RANK_FIELDS = ("trust", "title_penalty", "title_boost")
SOURCE_RANK_DEFAULTS = {"trust": [], "title_penalty": None,
                        "title_boost": None}
#: sitemap 展开上限（批 75）：先按 include/exclude 过滤，再按 lastmod 倒序截断。
SITEMAP_FIELDS = ("max_entries",)
SITEMAP_DEFAULTS = {"max_entries": 5000}
#: fetch／health 本批只定义与校验；运行时行为留批 58（失败关闭，不许静默忽略）。
FETCH_DEFAULTS = {"timeout_s": 15, "retries": 2, "backoff_s": 1.0,
                  "respect_retry_after": True,
                  "user_agent": "sih-webindex/1.0", "proxy_env": ""}
HEALTH_DEFAULTS = {"failure_threshold": 3, "cooldown_s": 3600}
#: 行业订阅的查询期权重默认值。
USE_DEFAULTS = {"weight": 1.0, "half_life_days": 30.0, "filter": None}
MERGE_DEFAULTS = {"dedup_by": "url|sha16", "order": "score-desc",
                  "normalize": "zscore", "per_leaf_k": 50,
                  "min_results_for_stats": 5, "sigma_floor": 1e-6,
                  "allow_mixed_scores": False, "on_degraded": "degrade"}

#: 规格给的任务题面最低约束（「纯标题指代正文＝零要点」口径）。
_QUESTION_HINTS = ("?", "？", "请", "说明", "给出", "什么", "哪", "如何",
                   "为什么", "解释", "列出", "指出", "对比", "是否", "多少")


class DomainPackError(Exception):
    """行业包配置错（失败关闭）。`code` 是稳定错误码，`where` 是文件:字段。"""

    def __init__(self, message: str, *, code: str = "invalid_pack",
                 where: str = "") -> None:
        self.code = code
        self.where = where
        self.reason = message
        super().__init__(f"{where}: {message}" if where else message)


def _fail(code: str, where: str, message: str):
    raise DomainPackError(message, code=code, where=where)


# ---------------------------------------------------------------------------
# 小工具：读表、字段白名单、类型与范围
# ---------------------------------------------------------------------------
def domain_root(root=None) -> Path:
    raw = root if root is not None else (os.environ.get(ROOT_ENV) or DEFAULT_ROOT)
    return Path(str(raw)).expanduser()


def _packs_root(root: Path) -> Path:
    """行业/哨符包所在目录：新布局 `<root>/domains`，旧布局直接 `<root>`。"""
    candidate = root / "domains"
    return candidate if candidate.is_dir() else root


def source_root(root=None) -> Path:
    """源根：`SIH_SOURCE_ROOT` > `<数据根>/sources` > `<数据根>/../sources`。"""
    raw = (os.environ.get("SIH_SOURCE_ROOT") or "").strip()
    if raw:
        return Path(raw).expanduser()
    base = domain_root(root)
    candidates = [base / "sources", base.parent / "sources"]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


def _read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        _fail("pack_not_found", str(path), "文件不存在")
    except tomllib.TOMLDecodeError as exc:
        _fail("bad_toml", str(path), f"不是合法 TOML（{exc}）")
    except OSError as exc:
        _fail("bad_toml", str(path), f"读不了（{exc}）")
    if not isinstance(data, dict):
        _fail("bad_toml", str(path), "顶层不是表")
    return data


def _table(data, where: str) -> dict:
    if not isinstance(data, dict):
        _fail("bad_type", where, "必须是表")
    return data


def _fields(data: dict, where: str, allowed) -> None:
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        _fail("unknown_field", where,
              f"未知字段 {unknown}（允许：{list(allowed)}）")


def _required(data: dict, where: str, key: str):
    if key not in data or data[key] in (None, "", []):
        _fail("missing_field", f"{where}.{key}", "必填字段缺失")
    return data[key]


def _string(value, where: str, *, allow_empty=False) -> str:
    if not isinstance(value, str):
        _fail("bad_type", where, f"必须是字符串（收到 {type(value).__name__}）")
    if not allow_empty and not value.strip():
        _fail("missing_field", where, "不能为空")
    return value


def _bool(value, where: str) -> bool:
    if not isinstance(value, bool):
        _fail("bad_type", where, "必须是布尔值")
    return value


def _int(value, where: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail("bad_range", where, f"必须是整数（收到 {value!r}）")
    if value < lo or value > hi:
        _fail("bad_range", where, f"必须在 {lo}..{hi}（收到 {value}）")
    return value


def _number(value, where: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail("bad_range", where, f"必须是数字（收到 {value!r}）")
    number = float(value)
    if number < lo or number > hi:
        _fail("bad_range", where, f"必须在 {lo}..{hi}（收到 {number}）")
    return number


def _regex(pattern, where: str) -> str:
    text = _string(pattern, where, allow_empty=True)
    try:
        re.compile(text)
    except re.error as exc:
        _fail("bad_regex", where, f"正则编译失败（{exc}）")
    return text


def _host(value, where: str) -> str:
    text = _string(value, where)
    low = text.lower()
    if text != low:
        _fail("bad_trust", where, f"主机名必须小写（{text!r}）")
    if any(ch in text for ch in "/:@?#") or not HOST_RE.match(text):
        _fail("bad_trust", where, f"不是纯主机名（{text!r}）")
    return text


def _is_http_url(value: str) -> bool:
    parts = urllib.parse.urlsplit(value)
    if parts.scheme.lower() not in ("http", "https"):
        return False
    return bool(parts.netloc) and "@" not in parts.netloc


# ---------------------------------------------------------------------------
# 数据物件
# ---------------------------------------------------------------------------
@dataclass
class Seed:
    type: str
    value: str
    include: str = ".*"
    exclude: str | None = None
    requires_authorization: bool = False
    #: 本种子的深度覆盖（None＝沿用 `crawl.max_depth`，批 53）
    max_depth: int | None = None
    #: `dir` 型解析后的绝对路径（其它型为空）
    resolved: str = ""
    _include_re: re.Pattern = field(repr=False, default=re.compile(".*"))
    _exclude_re: re.Pattern | None = field(repr=False, default=None)

    def matches(self, subject: str) -> bool:
        """先 include 后 exclude（exclude 优先）。"""
        if not self._include_re.search(subject):
            return False
        if self._exclude_re is not None and self._exclude_re.search(subject):
            return False
        return True

    def as_row(self) -> dict:
        return {"type": self.type, "value": self.value,
                "include": self.include, "exclude": self.exclude,
                "requires_authorization": self.requires_authorization,
                "max_depth": self.max_depth,
                "resolved": self.resolved}


@dataclass
class Source:
    """一个可抓/可导入的语料源：只抓一次、只存一份卷。"""
    name: str
    path: Path
    path_id: str
    kind: str = "web"
    description: str = ""
    language: str = "en"
    license: str = ""
    seeds: list[Seed] = field(default_factory=list)
    crawl: dict = field(default_factory=lambda: dict(CRAWL_DEFAULTS))
    sitemap: dict = field(default_factory=lambda: dict(SITEMAP_DEFAULTS))
    fetch: dict = field(default_factory=lambda: dict(FETCH_DEFAULTS))
    health: dict = field(default_factory=lambda: dict(HEALTH_DEFAULTS))
    rank: dict = field(default_factory=lambda: dict(SOURCE_RANK_DEFAULTS))
    rights: dict = field(default_factory=lambda: {
        "import_only_hosts": [], "requires_authorization": False})
    refresh: dict = field(default_factory=lambda: dict(REFRESH_DEFAULTS))
    schema_version: int = 2

    @property
    def short(self) -> str:
        return self.name

    @property
    def tokenizer(self) -> str:
        """源语言决定分词器：zh→trigram，en→unicode61。"""
        return "trigram" if self.language == "zh" else "unicode61"

    @property
    def score_kind(self) -> str:
        return "bm25-trigram" if self.language == "zh" else "bm25"

    def volume_path(self) -> Path:
        """源卷：`webindex-src-<source>.sqlite`（一个源只有这一份卷）。"""
        base = (os.environ.get("SIH_WEBINDEX_DIR") or "").strip()
        if base:
            return Path(base).expanduser() / f"webindex-src-{self.name}.sqlite"
        from . import webindex
        return webindex.pack_path(f"src-{self.name}")


@dataclass
class Use:
    """行业对源的订阅：查询期权重、半衰期与栏目过滤（抓取期不重复抓）。"""
    source: str
    weight: float = 1.0
    half_life_days: float = 30.0
    filter: str | None = None
    resolved: Source | None = field(default=None, repr=False)
    _filter_re: re.Pattern | None = field(default=None, repr=False)

    def matches(self, url: str) -> bool:
        if self._filter_re is None:
            return True
        return bool(self._filter_re.search(str(url or "")))


@dataclass
class Leaf:
    name: str
    path: Path
    path_id: str
    description: str = ""
    language: str = "en"
    uses: list[Use] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    gates: dict = field(default_factory=dict)
    tasks: list[dict] = field(default_factory=list)
    rights: dict = field(default_factory=dict)
    schema_version: int = 1
    kind: str = "leaf"

    @property
    def short(self) -> str:
        return self.name

    @property
    def sources(self) -> list[Source]:
        """本行业引用的源（按首次出现去重，保持声明顺序）。"""
        seen: list[Source] = []
        for use in self.uses:
            if use.resolved is not None and use.resolved not in seen:
                seen.append(use.resolved)
        return seen

    @property
    def seeds(self) -> list[Seed]:
        """兼容面：本行业所有源种子的并集（抓取器按源分卷后仍可用）。"""
        out: list[Seed] = []
        for source in self.sources:
            for seed in source.seeds:
                if seed not in out:
                    out.append(seed)
        return out

    @property
    def crawl(self) -> dict:
        """兼容面：单源行业返回该源的 crawl；多源行业返回默认值。"""
        sources = self.sources
        if len(sources) == 1:
            return sources[0].crawl
        return dict(CRAWL_DEFAULTS)

    @property
    def rank(self) -> dict:
        """兼容面：trust＝所用源 trust 的并集；半衰期取第一条订阅。"""
        trust: list[str] = []
        for source in self.sources:
            for host in source.rank.get("trust") or []:
                if host not in trust:
                    trust.append(host)
        half_life = (self.uses[0].half_life_days if self.uses
                     else RANK_DEFAULTS["half_life_days"])
        return dict(RANK_DEFAULTS, trust=trust, half_life_days=half_life)

    @property
    def tokenizer(self) -> str:
        sources = self.sources
        return sources[0].tokenizer if sources else "unicode61"

    @property
    def score_kind(self) -> str:
        sources = self.sources
        return sources[0].score_kind if sources else "bm25"

    def volume_path(self) -> Path:
        """兼容面：单源行业的源卷；多源行业返回第一份源卷（检索按 uses 逐源走）。"""
        sources = self.sources
        if not sources:
            _fail("missing_field", str(self.path), "行业没有任何可用源")
        return sources[0].volume_path()

    @property
    def task_ids(self) -> list[str]:
        return [task["id"] for task in self.tasks]


@dataclass
class Bundle:
    name: str
    path: Path
    path_id: str
    description: str = ""
    includes: list[str] = field(default_factory=list)
    leaves: list[Leaf] = field(default_factory=list)
    merge: dict = field(default_factory=lambda: dict(MERGE_DEFAULTS))
    tools: list[str] = field(default_factory=list)
    tasks: list[str] = field(default_factory=list)
    gates: dict = field(default_factory=dict)
    schema_version: int = 2
    kind: str = "bundle"

    @property
    def short(self) -> str:
        return self.name

    @property
    def trust(self) -> list[str]:
        """有效 trust ＝ 成员所用源 rank.trust 的并集（只读派生，不可覆盖）。"""
        seen: list[str] = []
        for leaf in self.leaves:
            for source in leaf.sources:
                for host in source.rank.get("trust") or []:
                    if host not in seen:
                        seen.append(host)
        return seen

    @property
    def sources(self) -> list:
        """成员所用源的并集（bundle → domains → sources 的第三层）。"""
        seen: list = []
        for leaf in self.leaves:
            for source in leaf.sources:
                if source not in seen:
                    seen.append(source)
        return seen


# ---------------------------------------------------------------------------
# leaf 校验
# ---------------------------------------------------------------------------
def _load_seeds(data: dict, file: Path, pack_dir: Path) -> list[Seed]:
    raw = data.get("seeds")
    if not isinstance(raw, list) or not raw:
        _fail("missing_field", f"{file}.seeds", "至少要有 1 项种子")
    seeds: list[Seed] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(raw):
        where = f"{file}.seeds[{index}]"
        _table(item, where)
        _fields(item, where, SEED_FIELDS)
        type_ = _string(_required(item, where, "type"), f"{where}.type")
        if type_ not in SEED_TYPES:
            _fail("bad_seed_type", f"{where}.type",
                  f"只允许 {list(SEED_TYPES)}（收到 {type_!r}）")
        value = _string(_required(item, where, "value"), f"{where}.value")
        include = _regex(item.get("include", ".*"), f"{where}.include")
        exclude = item.get("exclude")
        exclude = (None if exclude is None
                   else _regex(exclude, f"{where}.exclude"))
        requires_auth = _bool(item.get("requires_authorization", False),
                              f"{where}.requires_authorization")
        max_depth = None
        if "max_depth" in item:
            max_depth = _int(item["max_depth"], f"{where}.max_depth", 0, 8)
        resolved = ""
        if type_ == "dir":
            candidate = Path(value).expanduser()
            if not candidate.is_absolute():
                candidate = pack_dir / candidate
            candidate = candidate.resolve() if candidate.exists() else candidate
            if candidate.exists() and not candidate.is_dir():
                _fail("bad_seed_value", f"{where}.value",
                      f"dir 不是目录：{value}")
            if not candidate.exists() and not requires_auth:
                _fail("bad_seed_value", f"{where}.value",
                      f"dir 不存在：{candidate}（人工导入种子可写 requires_authorization=true）")
            resolved = str(candidate)
            key = (type_, resolved)
        else:
            if not _is_http_url(value):
                _fail("bad_seed_value", f"{where}.value",
                      f"{type_} 需要绝对 http(s) URL（收到 {value!r}）")
            key = (type_, value)
        if key in seen:
            _fail("duplicate_seed", f"{where}",
                  f"重复种子（{type_}: {key[1]}）")
        seen.add(key)
        seeds.append(Seed(type=type_, value=value, include=include,
                          exclude=exclude,
                          requires_authorization=requires_auth,
                          max_depth=max_depth,
                          resolved=resolved,
                          _include_re=re.compile(include),
                          _exclude_re=(re.compile(exclude)
                                       if exclude is not None else None)))
    return seeds


def _load_crawl(data: dict, file: Path) -> dict:
    where = f"{file}.crawl"
    raw = data.get("crawl", {})
    _table(raw, where)
    _fields(raw, where, CRAWL_FIELDS)
    out = dict(CRAWL_DEFAULTS)
    if "max_pages" in raw:
        out["max_pages"] = _int(raw["max_pages"], f"{where}.max_pages",
                                1, 10000)
    if "max_depth" in raw:
        out["max_depth"] = _int(raw["max_depth"], f"{where}.max_depth", 0, 8)
    if "per_domain_delay_s" in raw:
        out["per_domain_delay_s"] = _number(
            raw["per_domain_delay_s"], f"{where}.per_domain_delay_s", 1.0, 60.0)
    if "max_bytes_per_page" in raw:
        out["max_bytes_per_page"] = _int(
            raw["max_bytes_per_page"], f"{where}.max_bytes_per_page",
            1024, 10 * 1024 * 1024)
    if "obey_robots" in raw:
        if _bool(raw["obey_robots"], f"{where}.obey_robots") is not True:
            _fail("robots_required", f"{where}.obey_robots",
                  "只许 true（不许把违规抓取写进数据件）")
        out["obey_robots"] = True
    if "revisit_days" in raw:
        out["revisit_days"] = _int(raw["revisit_days"],
                                   f"{where}.revisit_days", 0, 3650)
    if "per_source_max_pages" in raw:
        out["per_source_max_pages"] = _int(
            raw["per_source_max_pages"], f"{where}.per_source_max_pages", 1,
            10000)
    return out


def _load_sitemap(data: dict, file: Path) -> dict:
    """sitemap 展开上限；缺省 5000。"""
    where = f"{file}.sitemap"
    raw = data.get("sitemap", {})
    if not isinstance(raw, dict):
        _fail("bad_type", where, "必须是表")
    _fields(raw, where, SITEMAP_FIELDS)
    out = dict(SITEMAP_DEFAULTS)
    if "max_entries" in raw:
        out["max_entries"] = _int(raw["max_entries"],
                                  f"{where}.max_entries", 1, 200000)
    return out


def _load_rank(data: dict, file: Path) -> dict:
    where = f"{file}.rank"
    raw = data.get("rank", {})
    _table(raw, where)
    _fields(raw, where, RANK_FIELDS)
    out = dict(RANK_DEFAULTS)
    if "half_life_days" in raw:
        out["half_life_days"] = _number(raw["half_life_days"],
                                        f"{where}.half_life_days",
                                        1e-9, 3650.0)
    if "trust" in raw:
        items = raw["trust"]
        if not isinstance(items, list) or len(items) > 100:
            _fail("bad_trust", f"{where}.trust",
                  "必须是 ≤100 项的数组")
        seen: list[str] = []
        for index, item in enumerate(items):
            host = _host(item, f"{where}.trust[{index}]")
            if host in seen:
                _fail("bad_trust", f"{where}.trust[{index}]",
                      f"重复主机名（{host}）")
            seen.append(host)
        out["trust"] = seen
    if "title_boost" in raw:
        out["title_boost"] = _number(raw["title_boost"],
                                     f"{where}.title_boost", 0.0, 5.0)
    if "length_penalty" in raw:
        value = _number(raw["length_penalty"], f"{where}.length_penalty",
                        0.0, 5.0)
        if value != 0.0:
            _fail("bad_range", f"{where}.length_penalty",
                  "运行时未实现长度惩罚，只许 0.0（失败关闭，不静默忽略）")
        out["length_penalty"] = 0.0
    if "trust_boost" in raw:
        out["trust_boost"] = _number(raw["trust_boost"],
                                     f"{where}.trust_boost", 0.0, 5.0)
    return out


def _load_index(data: dict, file: Path, version: int,
                language: str, name: str) -> dict:
    where = f"{file}.index"
    raw = data.get("index", {})
    _table(raw, where)
    _fields(raw, where, INDEX_FIELDS_V2 if version >= 2 else INDEX_FIELDS_V1)
    tokenizer = raw.get("tokenizer", "unicode61")
    tokenizer = _string(tokenizer, f"{where}.tokenizer")
    if tokenizer not in TOKENIZERS:
        _fail("tokenizer_unsupported", f"{where}.tokenizer",
              f"只允许 {list(TOKENIZERS)}（收到 {tokenizer!r}）")
    if tokenizer not in AVAILABLE_TOKENIZERS:
        _fail("tokenizer_unsupported", f"{where}.tokenizer",
              f"运行时还没有 {tokenizer}（已实现：{list(AVAILABLE_TOKENIZERS)}）")
    allowed = TOKENIZER_BY_LANGUAGE.get(language, ())
    if tokenizer not in allowed:
        _fail("tokenizer_language_mismatch", f"{where}.tokenizer",
              f"language={language!r} 只许 {list(allowed)}（收到 {tokenizer!r}）")
    score_kind = raw.get("score_kind", "bm25")
    score_kind = _string(score_kind, f"{where}.score_kind")
    if score_kind not in SCORE_KINDS:
        _fail("bad_type", f"{where}.score_kind",
              f"只允许 {list(SCORE_KINDS)}（收到 {score_kind!r}）")
    path_raw = raw.get("path")
    if path_raw is None:
        from . import webindex
        path = webindex.pack_path(name)
    else:
        text = _string(path_raw, f"{where}.path")
        path = Path(text).expanduser()
        if not path.is_absolute():
            _fail("bad_index_path", f"{where}.path",
                  f"必须是绝对路径（收到 {text!r}）")
        if path.suffix != ".sqlite":
            _fail("bad_index_path", f"{where}.path",
                  f"后缀必须是 .sqlite（收到 {path.name!r}）")
        if path.is_dir():
            _fail("bad_index_path", f"{where}.path",
                  f"指向的是目录：{path}")
    return {"path": str(path), "tokenizer": tokenizer,
            "score_kind": score_kind}


def _load_tools(data: dict, file: Path) -> list[str]:
    from .devices import PLATES
    raw = data.get("tools")
    if not isinstance(raw, list) or not raw:
        _fail("missing_field", f"{file}.tools", "至少要有 1 项工具")
    out: list[str] = []
    for index, item in enumerate(raw):
        where = f"{file}.tools[{index}]"
        tool = _string(item, where)
        if tool not in PLATES:
            _fail("unknown_tool", where,
                  f"工具不在 devices.PLATES：{tool!r}")
        if tool in out:
            _fail("duplicate_tool", where, f"重复工具（{tool}）")
        out.append(tool)
    return out


def _load_gates(data: dict, file: Path) -> dict:
    from .gates import GATES
    raw = data.get("gates", {})
    _table(raw, f"{file}.gates")
    out: dict[str, dict] = {}
    for name, params in raw.items():
        where = f"{file}.gates.{name}"
        if name not in GATES:
            _fail("unknown_gate", where, f"判据不在 gates.GATES：{name!r}")
        _table(params, where)
        out[name] = _gate_params(name, params, where, pack_level=True)
    return out


def _gate_params(name: str, params: dict, where: str, *,
                 pack_level: bool) -> dict:
    if name == "tests_pass":
        if params:
            _fail("bad_gate_params", where, "tests_pass 不接受任何参数")
        return {}
    if name == "nodes_pass":
        _fields(params, where, ("selector",))
        selector = params.get("selector", "")
        selector = _string(selector, f"{where}.selector", allow_empty=True)
        if "\n" in selector:
            _fail("bad_gate_params", f"{where}.selector", "不得含换行")
        return {"selector": selector}
    # command
    _fields(params, where, ("command",))
    if "command" not in params:
        # 包级允许空表：命令由任务级 gate_params 提供；最终合并后再验。
        if pack_level:
            return {}
        _fail("gate_command_placeholder", f"{where}.command",
              "command 判据必须有命令")
    command = _string(params["command"], f"{where}.command").strip()
    if not command or command == "true":
        _fail("gate_command_placeholder", f"{where}.command",
              "最终命令为空或占位 true")
    return {"command": command}


def _load_tasks(data: dict, file: Path, pack_dir: Path,
                gates: dict, catalog: dict) -> list[dict]:
    raw = data.get("tasks")
    if not isinstance(raw, list) or not raw:
        _fail("missing_field", f"{file}.tasks", "至少要有 1 条任务")
    out: list[dict] = []
    seen: list[str] = []
    for index, item in enumerate(raw):
        where = f"{file}.tasks[{index}]"
        task_id = _string(item, where)
        if not TASK_ID_RE.match(task_id):
            _fail("bad_task_id", where, f"id 形如 ^[a-z0-9][a-z0-9-]{{1,63}}$（收到 {task_id!r}）")
        if task_id in seen:
            _fail("duplicate_task", where, f"重复任务（{task_id}）")
        seen.append(task_id)
        task_file = pack_dir / "tasks" / f"{task_id}.toml"
        if not task_file.is_file():
            _fail("missing_task", str(task_file), "任务件不存在")
        task = _load_task(task_file, task_id, gates, catalog)
        out.append(task)
    return out


def _load_task(task_file: Path, task_id: str, gates: dict,
               catalog: dict) -> dict:
    from .gates import GATES
    data = _read_toml(task_file)
    _fields(data, str(task_file), TASK_FIELDS)
    got_id = _string(_required(data, str(task_file), "id"),
                     f"{task_file}.id")
    if got_id != task_id:
        _fail("bad_task", f"{task_file}.id",
              f"id 与文件名不一致（文件中是 {got_id!r}）")
    question = _string(_required(data, str(task_file), "question"),
                       f"{task_file}.question")
    if len(question) > 4000:
        _fail("bad_task", f"{task_file}.question", "超过 4000 字符")
    if not any(hint in question for hint in _QUESTION_HINTS):
        _fail("bad_task", f"{task_file}.question",
              "题面没有问句或指令词（纯标题式空话＝零要点）")
    task_class = _string(_required(data, str(task_file), "task_class"),
                         f"{task_file}.task_class")
    if task_class not in catalog:
        _fail("bad_task", f"{task_file}.task_class",
              f"任务类别不在 agents/tasks.toml：{task_class!r}")
    gate = _string(_required(data, str(task_file), "gate"),
                   f"{task_file}.gate")
    if gate not in GATES:
        _fail("unknown_gate", f"{task_file}.gate",
              f"判据不在 gates.GATES：{gate!r}")
    if gate not in gates:
        _fail("gate_not_declared", f"{task_file}.gate",
              f"任务引用的判据未在 domain.gates 声明：{gate}")
    class_gate = catalog[task_class].get("gate")
    if class_gate and gate != class_gate:
        _fail("gate_class_mismatch", f"{task_file}.gate",
              f"类别 {task_class} 的判据是 {class_gate!r}，任务写的是 {gate!r}")
    params = data.get("gate_params", {})
    _table(params, f"{task_file}.gate_params")
    if gate == "command":
        if "command" in params:
            merged = _gate_params("command", params,
                                  f"{task_file}.gate_params",
                                  pack_level=False)
        else:
            # 任务没给命令时用包级默认；两者都没有＝占位 true，必须拒载。
            inherited = gates.get(gate) or {}
            command = str(inherited.get("command") or "").strip()
            if not command or command == "true":
                _fail("gate_command_placeholder",
                      f"{task_file}.gate_params",
                      "任务与包级都没有可用的 command")
            merged = {"command": command}
    else:
        merged = dict(gates.get(gate) or {})
        merged.update(_gate_params(gate, params,
                                   f"{task_file}.gate_params",
                                   pack_level=False))

    answer_path = data.get("answer_path", "answer.md")
    answer_path = _string(answer_path, f"{task_file}.answer_path")
    if ".." in Path(answer_path).parts or Path(answer_path).is_absolute():
        _fail("bad_task", f"{task_file}.answer_path",
              f"必须是工作区内的相对路径（收到 {answer_path!r}）")
    expect = data.get("expect", {})
    _table(expect, f"{task_file}.expect")
    _fields(expect, f"{task_file}.expect", EXPECT_FIELDS)
    for key in ("answer_must_include", "url_domains"):
        if key in expect:
            items = expect[key]
            if not isinstance(items, list) or not all(
                    isinstance(one, str) for one in items):
                _fail("bad_task", f"{task_file}.expect.{key}",
                      "必须是字符串数组")
    standard = data.get("standard", "silver")
    standard = _string(standard, f"{task_file}.standard")
    if standard not in ("gold", "silver"):
        _fail("bad_task", f"{task_file}.standard",
              f"只允许 gold／silver（收到 {standard!r}）")
    confidence = data.get("confidence", "medium")
    confidence = _string(confidence, f"{task_file}.confidence")
    if confidence not in ("high", "medium", "low"):
        _fail("bad_task", f"{task_file}.confidence",
              f"只允许 high／medium／low（收到 {confidence!r}）")
    provenance = data.get("provenance", [])
    if not isinstance(provenance, list) or not all(
            isinstance(one, str) for one in provenance):
        _fail("bad_provenance", f"{task_file}.provenance", "必须是字符串数组")
    if standard in ("gold", "silver") and not provenance:
        _fail("bad_provenance", f"{task_file}.provenance",
              f"standard={standard} 时 provenance 必须非空")
    for index, item in enumerate(provenance):
        if not (_is_http_url(item) or item.startswith("file:")):
            _fail("bad_provenance", f"{task_file}.provenance[{index}]",
                  f"必须是 http(s) URL 或 file: 路径（收到 {item!r}）")
    notes = data.get("notes", "")
    notes = _string(notes, f"{task_file}.notes", allow_empty=True)
    if len(notes) > 1000:
        _fail("bad_task", f"{task_file}.notes", "超过 1000 字符")
    return {"id": task_id, "question": question, "task_class": task_class,
            "gate": gate, "gate_params": merged,
            "answer_path": answer_path, "expect": expect,
            "standard": standard, "confidence": confidence,
            "provenance": provenance, "notes": notes,
            "file": str(task_file)}


def _load_rights(data: dict, file: Path, version: int) -> dict:
    raw = data.get("rights", {})
    _table(raw, f"{file}.rights")
    _fields(raw, f"{file}.rights", RIGHTS_FIELDS)
    out = {"import_only_hosts": [], "requires_authorization": False}
    if "import_only_hosts" in raw:
        items = raw["import_only_hosts"]
        if not isinstance(items, list):
            _fail("bad_rights", f"{file}.rights.import_only_hosts",
                  "必须是主机名数组")
        hosts: list[str] = []
        for index, item in enumerate(items):
            host = _host(item, f"{file}.rights.import_only_hosts[{index}]")
            if host in hosts:
                _fail("bad_rights",
                      f"{file}.rights.import_only_hosts[{index}]",
                      f"重复主机名（{host}）")
            hosts.append(host)
        out["import_only_hosts"] = hosts
    if "requires_authorization" in raw:
        out["requires_authorization"] = _bool(
            raw["requires_authorization"], f"{file}.rights.requires_authorization")
    return out


def _load_title_penalty(raw, where: str):
    """标题降权规则：字符串（默认 factor=0.6）或 {pattern, factor} 表。

    返回 `None` 表示不惩罚。正则先编译，坏正则失败关闭。
    """
    if raw is None:
        return None
    factor = 0.6
    if isinstance(raw, str):
        pattern = raw
    elif isinstance(raw, dict):
        _fields(raw, where, ("pattern", "factor"))
        pattern = _string(_required(raw, where, "pattern"),
                          f"{where}.pattern")
        if "factor" in raw:
            factor = _number(raw["factor"], f"{where}.factor", 0.0, 1.0)
    else:
        _fail("bad_type", where, "title_penalty 必须是字符串或表")
    if not pattern.strip():
        return None
    try:
        re.compile(pattern)
    except re.error as exc:
        _fail("bad_regex", f"{where}.pattern", f"非法正则：{exc}")
    return {"pattern": pattern, "factor": float(factor)}


def _load_source_rank(data: dict, file: Path) -> dict:
    where = f"{file}.rank"
    raw = data.get("rank", {})
    _table(raw, where)
    _fields(raw, where, SOURCE_RANK_FIELDS)
    out = dict(SOURCE_RANK_DEFAULTS)
    if "trust" in raw:
        items = raw["trust"]
        if not isinstance(items, list) or len(items) > 100:
            _fail("bad_trust", f"{where}.trust", "必须是 ≤100 项的数组")
        seen: list[str] = []
        for index, item in enumerate(items):
            host = _host(item, f"{where}.trust[{index}]")
            if host in seen:
                _fail("bad_trust", f"{where}.trust[{index}]",
                      f"重复主机名（{host}）")
            seen.append(host)
        out["trust"] = seen
    if "title_penalty" in raw:
        out["title_penalty"] = _load_title_penalty(
            raw["title_penalty"], f"{where}.title_penalty")
    if "title_boost" in raw:
        out["title_boost"] = _number(raw["title_boost"],
                                     f"{where}.title_boost", 0.0, 5.0)
    return out


def _load_source_rights(data: dict, file: Path) -> dict:
    """源级许可硬约束：import-only 主机在抓取面机械拦截。"""
    where = f"{file}.rights"
    raw = data.get("rights", {})
    _table(raw, where)
    _fields(raw, where, SOURCE_RIGHTS_FIELDS)
    out = {"import_only_hosts": [], "requires_authorization": False}
    if "import_only_hosts" in raw:
        items = raw["import_only_hosts"]
        if not isinstance(items, list):
            _fail("bad_rights", f"{where}.import_only_hosts",
                  "必须是主机名数组")
        hosts: list[str] = []
        for index, item in enumerate(items):
            host = _host(item, f"{where}.import_only_hosts[{index}]")
            if host in hosts:
                _fail("bad_rights", f"{where}.import_only_hosts[{index}]",
                      f"重复主机名（{host}）")
            hosts.append(host)
        out["import_only_hosts"] = hosts
    return out


def _load_refresh(data: dict, file: Path) -> dict:
    """批 70：源刷新策略；未知键／越界值一律拒（失败关闭）。"""
    where = f"{file}.refresh"
    raw = data.get("refresh", {})
    if not isinstance(raw, dict):
        _fail("bad_type", where, "必须是表")
    unknown = sorted(set(raw) - set(REFRESH_FIELDS))
    if unknown:
        _fail("unknown_field", where,
              f"未知字段 {unknown}（允许：{list(REFRESH_FIELDS)}）")
    out = dict(REFRESH_DEFAULTS)
    if "ttl_days" in raw:
        out["ttl_days"] = _number(raw["ttl_days"], f"{where}.ttl_days",
                                  0.01, 3650.0)
    if "check_mode" in raw:
        mode = _string(raw["check_mode"], f"{where}.check_mode")
        if mode not in REFRESH_MODES:
            _fail("bad_check_mode", f"{where}.check_mode",
                  f"只允许 {list(REFRESH_MODES)}（收到 {mode!r}）")
        out["check_mode"] = mode
    if "sample_rate" in raw:
        out["sample_rate"] = _number(raw["sample_rate"],
                                     f"{where}.sample_rate", 0.0, 1.0)
    if "requires_confirmation" in raw:
        out["requires_confirmation"] = _bool(
            raw["requires_confirmation"], f"{where}.requires_confirmation")
    return out


def _load_fetch(data: dict, file: Path) -> dict:
    """fetch 本批只定义/校验（批 58 才接运行时）。任何非法值＝拒载。"""
    where = f"{file}.fetch"
    raw = data.get("fetch", {})
    _table(raw, where)
    _fields(raw, where, FETCH_FIELDS)
    out = dict(FETCH_DEFAULTS)
    if "timeout_s" in raw:
        out["timeout_s"] = _int(raw["timeout_s"], f"{where}.timeout_s", 1, 600)
    if "retries" in raw:
        out["retries"] = _int(raw["retries"], f"{where}.retries", 0, 10)
    if "backoff_s" in raw:
        out["backoff_s"] = _number(raw["backoff_s"], f"{where}.backoff_s",
                                   0.0, 600.0)
    if "respect_retry_after" in raw:
        out["respect_retry_after"] = _bool(
            raw["respect_retry_after"], f"{where}.respect_retry_after")
    if "user_agent" in raw:
        text = _string(raw["user_agent"], f"{where}.user_agent")
        if len(text) > 200 or any(ord(ch) < 32 for ch in text):
            _fail("bad_fetch", f"{where}.user_agent",
                  "≤200 字符且不含控制字符")
        out["user_agent"] = text
    if "proxy_env" in raw:
        text = _string(raw["proxy_env"], f"{where}.proxy_env",
                       allow_empty=True)
        if text and not re.match(r"^[A-Z][A-Z0-9_]*$", text):
            _fail("bad_fetch", f"{where}.proxy_env",
                  f"必须是环境变量名（大写字母/数字/下划线，收到 {text!r}）")
        out["proxy_env"] = text
    return out


def _load_health(data: dict, file: Path) -> dict:
    """health 本批只定义/校验（批 58 才接运行时）。任何非法值＝拒载。"""
    where = f"{file}.health"
    raw = data.get("health", {})
    _table(raw, where)
    _fields(raw, where, HEALTH_FIELDS)
    out = dict(HEALTH_DEFAULTS)
    if "failure_threshold" in raw:
        out["failure_threshold"] = _int(
            raw["failure_threshold"], f"{where}.failure_threshold", 1, 100)
    if "cooldown_s" in raw:
        out["cooldown_s"] = _int(raw["cooldown_s"], f"{where}.cooldown_s",
                                 0, 86400)
    return out


def _source_dir(root: Path, name: str) -> tuple[Path, str]:
    base = source_root(root)
    given = Path(str(name)).expanduser()
    direct = given if given.is_absolute() else base / given
    try:
        path_id = direct.resolve().relative_to(base.resolve()).as_posix()
    except (ValueError, OSError):
        path_id = str(name)
    return direct, path_id


def load_source(name: str, root=None, *, stack: tuple[str, ...] = ()) -> Source:
    """加载 `sources/<name>/source.toml`；未知源/环一律拒。"""
    if str(name) in stack:
        _fail("source_cycle", str(name),
              "源引用成环：" + " → ".join((*stack, str(name))))
    base = source_root(root)
    source_dir, path_id = _source_dir(domain_root(root), name)
    file = source_dir / "source.toml"
    if not file.is_file():
        _fail("unknown_source", str(file),
              f"未知源 {name!r}：先建 sources/{name}/source.toml"
              "（domain.toml 的 uses[].source 必须指向已存在的源）")
    data = _read_toml(file)
    where = str(file)
    _fields(data, where, SOURCE_FIELDS)
    version = data.get("schema_version", 2)
    if isinstance(version, bool) or version not in (1, 2):
        _fail("bad_schema_version", f"{where}.schema_version",
              f"只认 1 或 2（收到 {version!r}）")
    kind = _string(_required(data, where, "kind"), f"{where}.kind")
    if kind not in SOURCE_KINDS:
        _fail("bad_kind", f"{where}.kind",
              f"源 kind 只允许 {list(SOURCE_KINDS)}（收到 {kind!r}）")
    got = _string(_required(data, where, "name"), f"{where}.name")
    if not NAME_RE.match(got):
        _fail("bad_name", f"{where}.name",
              f"形如 ^[a-z][a-z0-9-]{{1,31}}$（收到 {got!r}）")
    if got != source_dir.name:
        _fail("bad_name", f"{where}.name",
              f"必须等于源目录名 {source_dir.name!r}（收到 {got!r}）")
    description = _string(data.get("description", ""), f"{where}.description",
                          allow_empty=True)
    language = _string(_required(data, where, "language"), f"{where}.language")
    if language not in LANGUAGES:
        _fail("bad_language", f"{where}.language",
              f"只允许 {list(LANGUAGES)}（收到 {language!r}）")
    license_ = _string(_required(data, where, "license"), f"{where}.license")
    if len(license_) > 100:
        _fail("bad_fetch", f"{where}.license", "license ≤100 字符")
    seeds = _load_seeds(data, file, source_dir)
    crawl = _load_crawl(data, file)
    sitemap = _load_sitemap(data, file)
    fetch = _load_fetch(data, file)
    health = _load_health(data, file)
    rank = _load_source_rank(data, file)
    rights = _load_source_rights(data, file)
    refresh = _load_refresh(data, file)
    return Source(name=got, path=source_dir, path_id=path_id, kind=kind,
                  description=description, language=language, license=license_,
                  seeds=seeds, crawl=crawl, sitemap=sitemap, fetch=fetch,
                  health=health, rank=rank, rights=rights, refresh=refresh,
                  schema_version=version)


def _load_uses(data: dict, file: Path, root: Path) -> list[Use]:
    raw = data.get("uses")
    if not isinstance(raw, list) or not raw:
        _fail("missing_field", f"{file}.uses",
              "至少要有 1 条订阅（uses = [{ source = ..., weight = ... }]）")
    uses: list[Use] = []
    seen: list[str] = []
    for index, item in enumerate(raw):
        where = f"{file}.uses[{index}]"
        _table(item, where)
        _fields(item, where, USE_FIELDS)
        name = _string(_required(item, where, "source"), f"{where}.source")
        if not NAME_RE.match(name):
            _fail("bad_use", f"{where}.source",
                  f"源名形如 ^[a-z][a-z0-9-]{{1,31}}$（收到 {name!r}）")
        if name in seen:
            _fail("bad_use", where, f"同一行业重复订阅源（{name}）")
        seen.append(name)
        weight = _number(item.get("weight", USE_DEFAULTS["weight"]),
                         f"{where}.weight", 1e-9, 100.0)
        half_life = _number(
            item.get("half_life_days", USE_DEFAULTS["half_life_days"]),
            f"{where}.half_life_days", 1e-9, 3650.0)
        pattern = item.get("filter")
        if pattern is None:
            compiled = None
            pattern = None
        else:
            pattern = _regex(pattern, f"{where}.filter")
            compiled = re.compile(pattern)
        source = load_source(name, root)
        uses.append(Use(source=name, weight=weight,
                        half_life_days=half_life, filter=pattern,
                        resolved=source, _filter_re=compiled))
    return uses


def _load_leaf(pack_dir: Path, *, path_id: str, catalog: dict,
               root: Path | None = None) -> Leaf:
    file = pack_dir / "domain.toml"
    data = _read_toml(file)
    where = str(file)
    for legacy, hint in LEGACY_LEAF_FIELDS.items():
        if legacy in data:
            _fail("legacy_seeds" if legacy == "seeds" else "legacy_field",
                  f"{where}.{legacy}",
                  f"旧写法 {legacy} 已迁出行业包：{hint}")
    _fields(data, where, LEAF_FIELDS)
    version = data.get("schema_version", 1)
    if isinstance(version, bool) or version not in (1, 2):
        _fail("bad_schema_version", f"{where}.schema_version",
              f"只认 1 或 2（收到 {version!r}）")
    kind = data.get("kind")
    if kind is not None and kind != "leaf":
        _fail("bad_kind", f"{where}.kind",
              f"schema_version={version} 只允许 kind=\"leaf\"（收到 {kind!r}）")
    if version == 2 and kind != "leaf":
        _fail("bad_kind", f"{where}.kind",
              "schema_version=2 必须显式写 kind=\"leaf\"")
    name = _string(_required(data, where, "name"), f"{where}.name")
    if not NAME_RE.match(name):
        _fail("bad_name", f"{where}.name",
              f"形如 ^[a-z][a-z0-9-]{{1,31}}$（收到 {name!r}）")
    if name != pack_dir.name:
        _fail("bad_name", f"{where}.name",
              f"必须等于包目录名 {pack_dir.name!r}（收到 {name!r}）")
    description = data.get("description", "")
    description = _string(description, f"{where}.description",
                          allow_empty=True)
    if len(description) > 500 or any(ord(ch) < 32 and ch not in "\t"
                                    for ch in description):
        _fail("bad_type", f"{where}.description",
              "≤500 字符且不含控制字符")
    language = _string(_required(data, where, "language"),
                       f"{where}.language")
    if language not in LANGUAGES:
        _fail("bad_language", f"{where}.language",
              f"只允许 {list(LANGUAGES)}（收到 {language!r}）")
    if root is None:
        root = pack_dir.parent
    uses = _load_uses(data, file, root)
    tools = _load_tools(data, file)
    gates = _load_gates(data, file)
    tasks = _load_tasks(data, file, pack_dir, gates, catalog)
    rights = _load_rights(data, file, version) if version >= 2 else {
        "import_only_hosts": [], "requires_authorization": False}
    return Leaf(name=name, path=pack_dir, path_id=path_id,
                description=description, language=language, uses=uses,
                tools=tools, gates=gates, tasks=tasks, rights=rights,
                schema_version=version, kind="leaf")


# ---------------------------------------------------------------------------
# bundle 校验
# ---------------------------------------------------------------------------
def _load_merge(data: dict, file: Path) -> dict:
    raw = data.get("merge", {})
    where = f"{file}.merge"
    _table(raw, where)
    _fields(raw, where, MERGE_FIELDS)
    out = dict(MERGE_DEFAULTS)
    if "dedup_by" in raw:
        value = _string(raw["dedup_by"], f"{where}.dedup_by")
        if value not in ("url", "sha16", "url|sha16"):
            _fail("bad_range", f"{where}.dedup_by",
                  f"只允许 url／sha16／url|sha16（收到 {value!r}）")
        out["dedup_by"] = value
    if "order" in raw:
        value = _string(raw["order"], f"{where}.order")
        if value != "score-desc":
            _fail("bad_range", f"{where}.order",
                  f"v2 只允许 score-desc（收到 {value!r}）")
        out["order"] = value
    if "normalize" in raw:
        value = _string(raw["normalize"], f"{where}.normalize")
        if value not in ("zscore", "minmax"):
            _fail("bad_range", f"{where}.normalize",
                  f"只允许 zscore／minmax（收到 {value!r}）")
        out["normalize"] = value
    if "per_leaf_k" in raw:
        out["per_leaf_k"] = _int(raw["per_leaf_k"], f"{where}.per_leaf_k",
                                 1, 500)
    if "min_results_for_stats" in raw:
        out["min_results_for_stats"] = _int(
            raw["min_results_for_stats"], f"{where}.min_results_for_stats",
            1, 100)
    if "sigma_floor" in raw:
        value = _number(raw["sigma_floor"], f"{where}.sigma_floor", 0.0, 1e9)
        if value <= 0:
            _fail("bad_range", f"{where}.sigma_floor", "必须 > 0")
        out["sigma_floor"] = value
    if "allow_mixed_scores" in raw:
        out["allow_mixed_scores"] = _bool(raw["allow_mixed_scores"],
                                          f"{where}.allow_mixed_scores")
    if "on_degraded" in raw:
        value = _string(raw["on_degraded"], f"{where}.on_degraded")
        if value not in ("degrade", "fail"):
            _fail("bad_range", f"{where}.on_degraded",
                  f"只允许 degrade／fail（收到 {value!r}）")
        out["on_degraded"] = value
    return out


def _load_bundle(pack_dir: Path, *, path_id: str, catalog: dict,
                 root: Path, stack: tuple[Path, ...] = ()) -> Bundle:
    file = pack_dir / "bundle.toml"
    data = _read_toml(file)
    where = str(file)
    _fields(data, where, BUNDLE_FIELDS)
    for key in ("seeds", "crawl", "rank", "language"):
        if key in data:
            _fail("bundle_forbidden_field", f"{where}.{key}",
                  "bundle 不抓、不排、不设语言（成员各自为政）")
    version = _required(data, where, "schema_version")
    if isinstance(version, bool) or version != 2:
        _fail("bad_schema_version", f"{where}.schema_version",
              f"bundle 必须 schema_version=2（收到 {version!r}）")
    kind = _string(_required(data, where, "kind"), f"{where}.kind")
    if kind != "bundle":
        _fail("bad_kind", f"{where}.kind",
              f"bundle.toml 的 kind 必须是 \"bundle\"（收到 {kind!r}）")
    name = _string(_required(data, where, "name"), f"{where}.name")
    if not NAME_RE.match(name):
        _fail("bad_name", f"{where}.name",
              f"形如 ^[a-z][a-z0-9-]{{1,31}}$（收到 {name!r}）")
    if name != pack_dir.name:
        _fail("bad_name", f"{where}.name",
              f"必须等于包目录名 {pack_dir.name!r}（收到 {name!r}）")
    description = data.get("description", "")
    description = _string(description, f"{where}.description",
                          allow_empty=True)

    raw_index = data.get("index")
    if not isinstance(raw_index, dict):
        _fail("missing_field", f"{where}.index", "bundle 必须写 [index]")
    _fields(raw_index, f"{where}.index", ("mode",))
    mode = _string(_required(raw_index, f"{where}.index", "mode"),
                   f"{where}.index.mode")
    if mode != "per-leaf":
        _fail("bad_range", f"{where}.index.mode",
              f"bundle 只许 per-leaf（收到 {mode!r}）")

    merge = _load_merge(data, file)

    includes = data.get("includes")
    if not isinstance(includes, list) or not includes:
        _fail("missing_field", f"{where}.includes", "至少要有 1 个成员")
    seen_includes: list[str] = []
    for index, item in enumerate(includes):
        inc = _string(item, f"{where}.includes[{index}]")
        if not INCLUDE_RE.match(inc):
            _fail("bad_name", f"{where}.includes[{index}]",
                  f"形如 ^[a-z0-9][a-z0-9-]*/[a-z][a-z0-9-]{{1,31}}$（收到 {inc!r}）")
        if inc in seen_includes:
            _fail("duplicate_seed", f"{where}.includes[{index}]",
                  f"重复成员（{inc}）")
        seen_includes.append(inc)

    stack = (*stack, pack_dir.resolve())
    leaves: list[Leaf] = []
    for inc in includes:
        member_dir = (root / inc).expanduser()
        if member_dir.resolve() in stack:
            _fail("source_cycle", str(member_dir),
                  f"bundle 成员引用成环：{inc} 回到已加载的 {pack_dir}")
        has_domain = (member_dir / "domain.toml").is_file()
        has_bundle = (member_dir / "bundle.toml").is_file()
        if has_bundle:
            _fail("nested_bundle", str(member_dir),
                  f"{inc} 是 bundle；v2 不做树，成员必须是 leaf")
        if not has_domain:
            _fail("missing_member", str(member_dir),
                  f"成员 {inc} 缺 domain.toml")
        head = _read_toml(member_dir / "domain.toml")
        if head.get("kind") == "bundle":
            _fail("nested_bundle", str(member_dir / "domain.toml"),
                  f"{inc} 的 kind=bundle；v2 不做树，成员必须是 leaf")
        leaves.append(_load_leaf(member_dir, path_id=inc, catalog=catalog,
                                 root=root))

    # 跨成员约束：短名唯一；源卷可以共享（同一源只建一份卷，正是本版目标）。
    shorts: list[str] = []
    for leaf in leaves:
        if leaf.name in shorts:
            _fail("duplicate_leaf_name", str(leaf.path),
                  f"成员短名重复：{leaf.name}")
        shorts.append(leaf.name)
    kinds = sorted({source.score_kind for leaf in leaves
                    for source in leaf.sources})
    if len(kinds) > 1 and not merge["allow_mixed_scores"]:
        _fail("score_kind_mismatch", where,
              f"成员 score_kind 不一致 {kinds}；确需混合请显式写 "
              "allow_mixed_scores = true")

    union_tools: list[str] = []
    for leaf in leaves:
        for tool in leaf.tools:
            if tool not in union_tools:
                union_tools.append(tool)
    if "tools" in data:
        raw_tools = data["tools"]
        if not isinstance(raw_tools, list) or not raw_tools:
            _fail("bad_type", f"{where}.tools", "必须是工具名数组")
        tools: list[str] = []
        for index, item in enumerate(raw_tools):
            tool = _string(item, f"{where}.tools[{index}]")
            if tool not in union_tools:
                _fail("unknown_tool", f"{where}.tools[{index}]",
                      f"不在成员并集里：{tool!r}")
            if tool in tools:
                _fail("duplicate_tool", f"{where}.tools[{index}]",
                      f"重复工具（{tool}）")
            tools.append(tool)
    else:
        tools = union_tools

    union_tasks: list[str] = []
    for leaf in leaves:
        for task_id in leaf.task_ids:
            if task_id not in union_tasks:
                union_tasks.append(task_id)
    if "tasks" in data:
        raw_tasks = data["tasks"]
        if not isinstance(raw_tasks, list) or not raw_tasks:
            _fail("bad_type", f"{where}.tasks", "必须是任务 id 数组")
        tasks: list[str] = []
        for index, item in enumerate(raw_tasks):
            task_id = _string(item, f"{where}.tasks[{index}]")
            extra = pack_dir / "tasks" / f"{task_id}.toml"
            if task_id not in union_tasks and not extra.is_file():
                _fail("missing_task", f"{where}.tasks[{index}]",
                      f"不在成员任务并集里，也没有 bundle 级任务件：{task_id}")
            if task_id in tasks:
                _fail("duplicate_task", f"{where}.tasks[{index}]",
                      f"重复任务（{task_id}）")
            tasks.append(task_id)
    else:
        tasks = union_tasks

    gates = _load_gates(data, file)
    return Bundle(name=name, path=pack_dir, path_id=path_id,
                  description=description, includes=seen_includes,
                  leaves=leaves, merge=merge, tools=tools, tasks=tasks,
                  gates=gates)


# ---------------------------------------------------------------------------
# 对外加载口
# ---------------------------------------------------------------------------
def _catalog(tasks_catalog=None) -> dict:
    """读任务类别表（agents/tasks.toml），返回 类别 → 配置 的映射。"""
    path = (Path(tasks_catalog).expanduser() if tasks_catalog
            else boot.paths().join("runtime_config", "tasks.toml"))
    data = _read_toml(path)
    table = data.get("task")
    if not isinstance(table, dict):
        _fail("bad_task", str(path), "缺 [task] 表")
    return table


def _locate(root: Path, name: str) -> tuple[Path, str]:
    """把包名解析成目录。短名（`py`）允许落在 `root/<组>/<短名>`（一层）。

    返回 (目录, path_id)；path_id 是相对包根的 POSIX 路径（`<组>/<短名>`），
    检索回执的 missing／degraded 列表用它，短名只用于卷名与结果 `leaf` 字段。
    """
    given = Path(str(name)).expanduser()
    if given.is_absolute():
        direct = given
    elif "/" in str(name).strip("/"):
        direct = root / given
    else:
        direct = root / given
        if not ((direct / "domain.toml").is_file()
                or (direct / "bundle.toml").is_file()):
            # 一层发现：leaf 短名全局唯一（SPEC §10.4），组目录不固定。
            hits = sorted(child / given.name for child in root.iterdir()
                          if child.is_dir()
                          and (child / given.name / "domain.toml").is_file())
            if len(hits) > 1:
                _fail("duplicate_leaf_name", str(root),
                      f"短名 {name!r} 在多个组下出现："
                      + "、".join(str(hit) for hit in hits))
            if len(hits) == 1:
                direct = hits[0]
    try:
        path_id = direct.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        path_id = str(name)
    return direct, path_id


def load_pack(name: str, root=None, *, tasks_catalog=None):
    """按名字或相对路径加载一个包：`domain.toml` → Leaf，`bundle.toml` → Bundle。

    `name` 可以是短名（包根下一层自动发现）、组内路径（`<组>/<短名>`）
    或组名（加载该组的 bundle）。
    """
    data_root = domain_root(root)
    packs_root = _packs_root(data_root)
    pack_dir, path_id = _locate(packs_root, name)
    pack_dir = pack_dir.resolve() if pack_dir.exists() else pack_dir
    has_leaf = (pack_dir / "domain.toml").is_file()
    has_bundle = (pack_dir / "bundle.toml").is_file()
    if has_leaf and has_bundle:
        _fail("both_forms", str(pack_dir),
              "同一目录不得同时存在 domain.toml 与 bundle.toml")
    if not has_leaf and not has_bundle:
        _fail("pack_not_found", str(pack_dir),
              f"既没有 domain.toml 也没有 bundle.toml")
    catalog = _catalog(tasks_catalog)
    if has_bundle:
        return _load_bundle(pack_dir, path_id=path_id, catalog=catalog,
                            root=packs_root)
    return _load_leaf(pack_dir, path_id=path_id, catalog=catalog,
                      root=packs_root)


def load_leaf(name: str, root=None, *, tasks_catalog=None) -> Leaf:
    pack = load_pack(name, root, tasks_catalog=tasks_catalog)
    if not isinstance(pack, Leaf):
        _fail("bad_kind", str(pack.path), f"{name} 是 bundle，不是 leaf")
    return pack


# ---------------------------------------------------------------------------
# 跨包检索：去重 → 归一 → 重排（SPEC §10.5–§10.9）
# ---------------------------------------------------------------------------
def normalize_url_key(url: str) -> str:
    """§10.8 的 URL 归一键：小写 scheme/host、去 fragment、去跟踪参数、
    去尾部 `/`、`http`→`https`；**不合并** `www.` 与非 `www.`。"""
    text = str(url or "").strip()
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").lower()
    if not host:
        return text
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/")
    pairs = [(key, value) for key, value in
             urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if not key.lower().startswith("utm_")
             and key.lower() not in ("gclid", "fbclid")]
    query = urllib.parse.urlencode(pairs)
    return urllib.parse.urlunsplit(("https", host, path, query, ""))


def _trust_hit(url: str, trust: list[str]) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if not host:
        return False
    for item in trust:
        if host == item or host.endswith("." + item):
            return True
    return False


def _collect_packs(packs, root, tasks_catalog) -> tuple[list[Leaf], dict, list[str]]:
    names = [packs] if isinstance(packs, str) else list(packs or [])
    if not names:
        _fail("pack_not_found", "", "packs 不能为空")
    leaves: list[Leaf] = []
    merge = dict(MERGE_DEFAULTS)
    bundles: list[Bundle] = []
    seen_paths: set[str] = set()
    for name in names:
        pack = load_pack(str(name), root, tasks_catalog=tasks_catalog)
        if isinstance(pack, Bundle):
            bundles.append(pack)
            members = pack.leaves
        else:
            members = [pack]
        for leaf in members:
            key = str(leaf.path.resolve())
            if key in seen_paths:
                continue
            seen_paths.add(key)
            leaves.append(leaf)
    if bundles:
        merge = dict(bundles[0].merge)
    trust: list[str] = []
    for leaf in leaves:
        for source in leaf.sources:
            for host in source.rank.get("trust") or []:
                if host not in trust:
                    trust.append(host)
    return leaves, merge, trust


def _source_rows(source: Source, query: str, k: int, lang: str | None,
                 half_life_days: float) -> tuple[list[dict], str, str]:
    """查一个**源卷**（只读一次）。返回 (rows, reason, score_kind)。

    半衰期来自行业订阅（`uses[].half_life_days`），因此同一源被两个行业
    引用时各用各的时效；卷本身只有一份，路径恒为
    `webindex-src-<source>.sqlite`。
    """
    from . import webindex
    volume = source.volume_path()
    if not Path(volume).is_file():
        return [], "volume_missing", ""
    try:
        meta = webindex.read_pack_meta(volume)
    except webindex.WebIndexError:
        return [], "volume_unreadable", ""
    if not meta:
        return [], "meta_mismatch", ""
    if (meta.get("pack_name") not in (None, "", source.name)
            or meta.get("tokenizer") != source.tokenizer
            or str(meta.get("schema_version")) != "2"
            or meta.get("score_kind") != source.score_kind):
        return [], "meta_mismatch", str(meta.get("score_kind") or "")
    rank = {"half_life_days": half_life_days,
            "trust": list(source.rank.get("trust") or []),
            "title_penalty": source.rank.get("title_penalty")}
    if source.rank.get("title_boost") is not None:
        rank["title_boost"] = source.rank["title_boost"]
    try:
        rows = webindex.local_search(query, k=k, path=volume, lang=lang,
                                     pack=source.name, rank=rank)
    except webindex.WebIndexError:
        return [], "volume_unreadable", ""
    except Exception:  # 单卷检索抛异常 → 该卷记 error，其余继续（§10.9 第 11 条）
        return [], "error", ""
    return rows, "", source.score_kind


def _use_scores(leaf: Leaf, use: Use, rows: list[dict]) -> list[dict]:
    """把源卷行按订阅的 filter 收窄，并盖上 domain/source/weight 三枚章。"""
    source = use.resolved
    if source is None:
        return []
    out: list[dict] = []
    for row in rows:
        url = row.get("url", "")
        if not use.matches(url):
            continue
        out.append({"leaf": leaf.name, "leaf_path": leaf.path_id,
                    "source": source.name, "source_path": source.path_id,
                    "weight": float(use.weight),
                    "title": row.get("title", ""), "url": url,
                    "snippet": row.get("snippet", ""),
                    "published": row.get("published"),
                    "fetched_at": row.get("fetched_at", ""),
                    "sha16": row.get("sha16", ""),
                    "score_raw": float(row.get("score") or 0.0),
                    "domain": row.get("domain", ""),
                    "terms": row.get("terms", "")})
    return out


def _zscore(rows: list[dict], min_n: int, sigma_floor: float) -> bool:
    """按卷算 z（就地写 `z`）。统计不足返回 False（调用方打 no_stats）。"""
    scores = [row["score_raw"] for row in rows]
    n = len(scores)
    if n == 0:
        return True
    if n < min_n:
        for row in rows:
            row["z"] = 0.0
        return False
    mu = sum(scores) / n
    var = sum((score - mu) ** 2 for score in scores) / n
    sigma = math.sqrt(var)
    if sigma <= sigma_floor:
        for row in rows:
            row["z"] = 0.0
        return False
    for row in rows:
        row["z"] = (row["score_raw"] - mu) / sigma
    return True


def _dedup(rows: list[dict], by: str) -> tuple[list[dict], bool]:
    """§10.8 两遍去重。返回 (合并后的条目, 是否降级)。"""
    degraded = False
    entries: list[dict] = [dict(row, hits=[row["leaf"]], duplicates=[],
                                flags=list(row.get("flags") or []))
                           for row in rows]

    def better(left: dict, right: dict) -> dict:
        # 源权重进最终得分：score_weighted = z × weight（同一文档在两个
        # 行业里 weight 不同 → 得分不同；去重时保留得分更高的那条）。
        left_score = left.get("score_weighted", left["z"])
        right_score = right.get("score_weighted", right["z"])
        if right_score > left_score:
            winner, loser = right, left
        elif right_score < left_score:
            winner, loser = left, right
        else:
            winner, loser = (left, right) if left["url"] <= right["url"] \
                else (right, left)
        merged = dict(winner)
        merged["hits"] = sorted(set(left["hits"]) | set(right["hits"]))
        merged["duplicates"] = (left["duplicates"] + right["duplicates"]
                                + [loser["url"]])
        merged["flags"] = sorted(set(left["flags"]) | set(right["flags"]))
        return merged

    if by in ("url", "url|sha16"):
        bucket: dict[str, dict] = {}
        for entry in entries:
            key = normalize_url_key(entry["url"])
            if not key:
                key = entry["url"]
            if key in bucket:
                bucket[key] = better(bucket[key], entry)
            else:
                bucket[key] = entry
        entries = list(bucket.values())

    if by in ("sha16", "url|sha16"):
        if any(not entry["sha16"] for entry in entries):
            degraded = True
        else:
            bucket2: dict[str, dict] = {}
            for entry in entries:
                key = entry["sha16"]
                if key in bucket2:
                    bucket2[key] = better(bucket2[key], entry)
                else:
                    bucket2[key] = entry
            entries = list(bucket2.values())
    return entries, degraded


def search_packs(query: str, packs, k: int = 8, lang: str | None = None, *,
                 root=None, tasks_catalog=None) -> dict:
    """跨包检索：各卷独立查 → 去重 → z-score 归一 → 分降序重排。

    降级不报错（`partial`／`missing_leaves`／`no_stats`）；全部卷不可用才抛
    `DomainPackError(code="no_usable_volume")`。
    """
    try:
        limit = int(k)
    except (TypeError, ValueError):
        _fail("bad_type", "k", f"k 必须是整数（收到 {k!r}）")
    if limit < 1:
        _fail("bad_type", "k", f"k 必须 ≥ 1（收到 {limit}）")
    leaves, merge, trust = _collect_packs(packs, root, tasks_catalog)
    if not leaves:
        _fail("no_usable_volume", "", "成员列表为空")

    rows: list[dict] = []
    missing: list[str] = []
    degraded: list[dict] = []
    no_stats: list[str] = []
    usable = 0
    kinds: list[str] = []
    # 同一源卷在一次检索里只读一次（同一源被两个行业引用时尤其重要）；
    # 半衰期不同则分开取数——卷还是那一份，只是时效项按订阅各算。
    cache: dict[tuple[str, float], tuple[list[dict], str, str]] = {}
    sources_hit: list[str] = []
    for leaf in leaves:
        for use in leaf.uses:
            source = use.resolved
            if source is None:
                continue
            if source.name not in sources_hit:
                sources_hit.append(source.name)
            key = (source.name, float(use.half_life_days))
            if key not in cache:
                cache[key] = _source_rows(
                    source, query, merge["per_leaf_k"], lang,
                    use.half_life_days)
            volume_rows, reason, score_kind = cache[key]
            if reason:
                degraded.append({"leaf": leaf.path_id,
                                 "source": source.name, "reason": reason})
                if reason == "volume_missing" and leaf.path_id not in missing:
                    missing.append(leaf.path_id)
                continue
            usable += 1
            if score_kind:
                kinds.append(score_kind)
            scoped = _use_scores(leaf, use, volume_rows)
            if not scoped:
                # 卷可用但这道题在该行业栏目里没有命中：不算降级。
                continue
            if not _zscore(scoped, merge["min_results_for_stats"],
                           merge["sigma_floor"]):
                if leaf.path_id not in no_stats:
                    no_stats.append(leaf.path_id)
                for row in scoped:
                    row["flags"] = list(row.get("flags") or []) + ["no_stats"]
            for row in scoped:
                row["score_weighted"] = row["z"] * float(use.weight)
            rows.extend(scoped)

    if usable == 0:
        _fail("no_usable_volume", "",
              "所有源卷都不可用：" + "、".join(
                  f"{item['leaf']}[{item['source']}]({item['reason']})"
                  for item in degraded))

    distinct = sorted(set(kinds))
    mixed = len(distinct) > 1
    if mixed and not merge["allow_mixed_scores"]:
        _fail("score_kind_mismatch", "",
              f"可用卷 score_kind 不一致 {distinct}；"
              "确需混合请显式 allow_mixed_scores = true")

    entries, dedup_degraded = _dedup(rows, merge["dedup_by"])
    for entry in entries:
        entry["trust_hit"] = _trust_hit(entry["url"], trust)

    entries.sort(key=lambda entry: (
        -round(entry["score_weighted"], 12),
        0 if entry["trust_hit"] else 1,
        len(entry["url"]),
        entry["leaf"],
        entry["url"],
    ))

    # 批 70：检索回执带清单版本与新鲜度（只读 TTL，不联网）。
    from . import freshpack
    receipts: dict[str, dict] = {}
    for leaf in leaves:
        for use in leaf.uses:
            source = use.resolved
            if source is None or source.name in receipts:
                continue
            receipts[source.name] = freshpack.receipt(source)

    results = []
    for entry in entries[:limit]:
        fresh = receipts.get(entry.get("source", ""), {
            "pack_version": "", "built_at": "", "stale": True,
            "age_days": None})
        results.append({
            "title": entry["title"],
            "url": entry["url"],
            "snippet": entry["snippet"],
            "published": entry["published"],
            "fetched_at": entry["fetched_at"],
            "engine": "local",
            "leaf": entry["leaf"],
            "leaf_path": entry["leaf_path"],
            "source": entry.get("source", ""),
            "source_path": entry.get("source_path", ""),
            "weight": round(float(entry.get("weight", 1.0)), 6),
            "score_raw": round(entry["score_raw"], 6),
            "score": round(entry["score_weighted"], 6),
            "score_z": round(entry["z"], 6),
            "sha16": entry["sha16"],
            "domain": entry["domain"],
            "terms": entry.get("terms", ""),
            "trust": bool(entry["trust_hit"]),
            "hits": entry["hits"],
            "duplicates": entry["duplicates"],
            "flags": entry["flags"],
            "pack_version": fresh["pack_version"],
            "built_at": fresh["built_at"],
            "stale": fresh["stale"],
            "age_days": fresh["age_days"],
        })

    partial = bool(missing or no_stats)
    if merge["on_degraded"] == "fail" and (missing or no_stats):
        _fail("degraded_leaves", "",
              f"on_degraded=fail，但有降级卷：缺失 {missing}，统计不足 {no_stats}")
    return {
        "query": str(query),
        "packs": [pack.path_id for pack in leaves],
        "sources": sources_hit,
        "results": results,
        "count": len(results),
        "k": limit,
        "engine": "local",
        "partial": partial,
        "missing_leaves": missing,
        "degraded_leaves": degraded,
        "no_stats": no_stats,
        "normalize_degraded": bool(no_stats),
        "mixed_scores": bool(mixed),
        "dedup_degraded": bool(dedup_degraded),
        "freshness": receipts,
        "stale": any(item.get("stale") for item in receipts.values()),
        "status": "degraded" if partial else "ok",
    }
