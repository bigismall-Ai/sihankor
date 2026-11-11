#!/usr/bin/env python3
"""席位册装载与统一解析器（seats）——模型接入仓配置面（.sih/seats.toml）的执法面；法源只留薄政策 seat-policy。

用法：
    python3 py/seats.py list                     # 全席位一表（名/类别/模型/角色/钥匙来源/解析来源/缺席原因）
    python3 py/seats.py probe [--seat <名>]      # 逐席真探活（openai 发 GET /models；local-runner 查模型件在不在）
    python3 py/seats.py --selftest               # 负例自证（离线＋mock transport，不打真端点）
退出码：0＝ok；1＝违例（装载拒/自检红）；2＝用法错。stdout 末行单行 JSON（CLI 惯例）。
探活不写任何账（只读探测，结果如实报，缺席态＝正常读数不是违例）。

两面分工（铁律：.sih/ 管这台机器的事，law 管这个仓的法）：
    法源薄政策 core/law/seat-policy.toml——判据面：解析序、闭集（kind/role/source/缺席
      原因）、缺席教义、册子落点、探活判据；加载即验失败关闭（代码零闭集字面量）。
    仓配置面 .sih/seats.toml——席位册本体：席位清单、端点、模型名、钥匙（可内联 api_key）；
      机器本地，整件不进 git（.gitignore 已册），钥匙值永不进 law 侧任何文件。
    册子落点缺席时走兼容道 legacy core/law/model-seats.toml（如在；source=legacy-law，
      输出带一行弃用提示）；两者皆不在场＝克隆态零席位＝如实缺席，工具照跑（剧本兜底），
      不许 fail 整个工具。册子根目录可由薄政策声明的环境变量覆盖（SIH_SEATS_ROOT——
      测试与多仓场景用；只换根，不换落点；缺省＝仓根）。

解析序（判据住 seat-policy [resolution].order，现读）：
    env（SIH_SEAT_<名>_BASE_URL/_MODEL/_API_KEY 与各席 legacy_env 旧名，向后兼容）
    → 席位册内联（.sih/seats.toml 行自带的 base_url/model/api_key）
    → 本地私密层（local_file+section，缺省 seats.local.toml [seat.<名>]；钥匙不入仓）
    → 缺省空＝如实缺席（缺席原因闭集：端点未配置／钥匙未配置／模型未配置／模型件不在场／
      席位停用）。隔离开关 SIH_EYE_OFFLINE=1＝env 与私密层两级一律空（测试不烧钱，照 eye 口径）。
    解析结果带 source 闭集（env／sih-file／local-file／legacy-law／absent）。

secret 卫生：钥匙值不进任何输出/日志/异常串（__repr__ 与探活摘要一律抹除；可印
sha256 前 12 位指纹）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POLICY_FILE = ROOT / "core" / "law" / "seat-policy.toml"

TOOL = "seats"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
OFFLINE_ENV = "SIH_EYE_OFFLINE"
DEFAULT_PROBE_TIMEOUT = 5


class SeatsError(Exception):
    """席位薄政策/席位册不合口径（装载即验失败关闭）／引用未注册席位——fail-closed。"""


# ==========================================================================
# 一、薄政策装载即验（判据全部从 core/law/seat-policy.toml 读，代码零闭集字面量）
# ==========================================================================
def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _dig(doc: dict, dotted: str):
    """按点分路径取嵌套表（[seat.<名>] 段名形）；任一级缺即 None。"""
    cur = doc
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur if isinstance(cur, dict) else None


def _strlist(v) -> list[str]:
    return v if isinstance(v, list) and all(isinstance(x, str) and x for x in v) else []


def policy_version(doc: dict, text: str) -> str:
    """政策指纹＝全文哈希＋件内声明的前缀（机器派生；代码不写字面量前缀）。"""
    prefix = str((doc.get("schema") or {}).get("fingerprint_prefix") or "")
    if not prefix:
        raise SeatsError("席位政策缺 [schema].fingerprint_prefix")
    return prefix + sha16(text)


def registry_version(schema: dict, text: str) -> str:
    """席位册指纹＝全文哈希＋政策声明的册子前缀（机器派生）。"""
    prefix = str(schema.get("registry_fingerprint_prefix") or "")
    if not prefix:
        raise SeatsError("席位政策缺 [schema].registry_fingerprint_prefix")
    return prefix + sha16(text)


POLICY_SCHEMA_FIELDS = (
    "id", "ruling", "fingerprint_prefix", "registry_fingerprint_prefix", "env_prefix",
    "default_local_file", "registry_rel", "legacy_rel", "registry_root_env",
    "registry_sources", "kinds",
    "roles", "sources", "absent_reasons", "probe_results", "legacy_sources",
    "legacy_env_keys", "probe_path", "probe_timeout_seconds", "auth_error_status",
    "auth_error_fields", "key_expired_marks", "key_invalid_marks",
)


def validate_policy(doc: dict, path: Path) -> None:
    """薄政策装载即验（失败关闭）：字段缺/闭集空/映射不齐即拒。"""
    schema = doc.get("schema")
    if not isinstance(schema, dict):
        raise SeatsError(f"席位政策缺 [schema] 头：{path}")
    for f in POLICY_SCHEMA_FIELDS:
        if f not in schema:
            raise SeatsError(f"席位政策 [schema] 缺 {f}")
    if schema["id"] != "seat-policy":
        raise SeatsError(f"席位政策 [schema] id 须为 seat-policy，收到 {schema['id']!r}")
    for f in ("kinds", "roles", "sources", "absent_reasons", "probe_results",
              "legacy_env_keys", "auth_error_fields"):
        if not _strlist(schema[f]):
            raise SeatsError(f"席位政策 [schema] {f} 须为非空字符串表")
    if not isinstance(schema["auth_error_status"], list) or not schema["auth_error_status"]:
        raise SeatsError("席位政策 [schema] auth_error_status 须为非空表")
    if (not isinstance(schema["legacy_sources"], dict)
            or set(schema["legacy_sources"]) != set(schema["sources"])):
        raise SeatsError("席位政策 [schema] legacy_sources 须为 sources 闭集到老词表的全映射")
    reg_sources = schema["registry_sources"]
    if not isinstance(reg_sources, dict) or not reg_sources:
        raise SeatsError("席位政策 [schema] registry_sources 缺（册子来源→source 名映射）")
    for k, v in reg_sources.items():
        if v not in schema["sources"]:
            raise SeatsError(f"席位政策 [schema] registry_sources[{k!r}]={v!r} 越 sources 闭集")
    if not (isinstance(schema["probe_timeout_seconds"], int)
            and not isinstance(schema["probe_timeout_seconds"], bool)
            and schema["probe_timeout_seconds"] >= 1):
        raise SeatsError("席位政策 [schema] probe_timeout_seconds 须 ≥1 整数")
    if not (isinstance(schema["probe_path"], str) and schema["probe_path"].startswith("/")):
        raise SeatsError("席位政策 [schema] probe_path 须以 / 起的路径（如 /models）")
    for f in ("registry_rel", "legacy_rel", "env_prefix", "default_local_file",
              "registry_root_env"):
        if not (isinstance(schema[f], str) and schema[f].strip()):
            raise SeatsError(f"席位政策 [schema] {f} 须为非空字符串")
    for f in ("fingerprint_prefix", "registry_fingerprint_prefix"):
        if not (isinstance(schema[f], str) and schema[f].strip()):
            raise SeatsError(f"席位政策 [schema] {f} 须为非空字符串")

    resolution = doc.get("resolution")
    if not isinstance(resolution, dict):
        raise SeatsError("席位政策缺 [resolution]（解析序）")
    order = _strlist(resolution.get("order"))
    if not order:
        raise SeatsError("席位政策 [resolution] order 须为非空字符串表")
    source_of = resolution.get("source_of")
    if not isinstance(source_of, dict) or not source_of:
        raise SeatsError("席位政策 [resolution] source_of 缺（各级→source 名映射）")
    for level in order:
        if level not in source_of:
            raise SeatsError(f"席位政策 [resolution] source_of 缺级 {level!r}")
        if source_of[level] not in schema["sources"]:
            raise SeatsError(f"席位政策 [resolution] source_of[{level!r}] 越 sources 闭集")
    if not (isinstance(resolution.get("absent_source"), str)
            and resolution["absent_source"] in schema["sources"]):
        raise SeatsError("席位政策 [resolution] absent_source 须在 sources 闭集内")
    reason_of = resolution.get("reason_of")
    if not isinstance(reason_of, dict) or not reason_of:
        raise SeatsError("席位政策 [resolution] reason_of 缺（缺席原因映射）")
    for k, v in reason_of.items():
        if v not in schema["absent_reasons"]:
            raise SeatsError(f"席位政策 [resolution] reason_of[{k!r}]={v!r} 越缺席原因闭集")

    probe = doc.get("probe")
    if not isinstance(probe, dict):
        raise SeatsError("席位政策缺 [probe]（探活结果词表）")
    results = probe.get("results")
    if not isinstance(results, dict) or not results:
        raise SeatsError("席位政策 [probe] results 缺")
    for k, v in results.items():
        if v not in schema["probe_results"]:
            raise SeatsError(f"席位政策 [probe] results[{k!r}]={v!r} 越探活结果闭集")

    clone = doc.get("clone")
    if not isinstance(clone, dict):
        raise SeatsError("席位政策缺 [clone]（克隆态教义）")
    if not str(clone.get("doctrine") or "").strip():
        raise SeatsError("席位政策 [clone] doctrine 缺（克隆态教义一句）")

    for i, s in enumerate(doc.get("superseded", []), start=1):
        fp = s.get("fingerprint")
        prefix = str(schema["fingerprint_prefix"])
        if not (isinstance(fp, str) and fp.startswith(prefix)
                and len(fp) == len(prefix) + 16):
            raise SeatsError(f"席位政策 [[superseded]] 第 {i} 条 fingerprint 须形如 "
                             f"{prefix}<16hex>，收到 {fp!r}")


def load_policy(path: Path = POLICY_FILE) -> dict:
    """装载＋即验薄政策（缺件/坏件＝拒载，失败关闭）。"""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SeatsError(f"席位薄政策缺件或读不了：{path}（{exc}）") from None
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise SeatsError(f"席位薄政策解析失败：{path}（{exc}）") from None
    validate_policy(doc, path)
    doc["_version"] = policy_version(doc, text)
    doc["_path"] = path
    doc["_root"] = path.resolve().parents[2]      # <root>/core/law/seat-policy.toml → 仓根
    return doc


# ==========================================================================
# 二、席位册装载即验（册子住 .sih/；缺席→legacy 兼容道→克隆态零席位）
# ==========================================================================
def validate_registry(doc: dict, path: Path, pol: dict) -> None:
    """席位册装载即验（失败关闭）：闭集越界/字段缺/同名撞/kind 混装即抛 SeatsError。"""
    schema = pol["schema"]
    kinds = _strlist(schema["kinds"])
    roles = _strlist(schema["roles"])
    legacy_env_keys = _strlist(schema["legacy_env_keys"])

    seats = doc.get("seat")
    if seats is None:
        seats = []
    if not isinstance(seats, list):
        raise SeatsError(f"席位册 [[seat]] 须为表数组：{path}")
    seen: set[str] = set()
    for i, row in enumerate(seats, start=1):
        tag = f"第 {i} 席 [[seat]]"
        if not isinstance(row, dict):
            raise SeatsError(f"{tag} 须为表")
        for f in ("name", "kind", "model", "roles", "enabled"):
            if f not in row:
                raise SeatsError(f"{tag} 缺 {f}（席位字段闭集）")
        name, kind = row["name"], row["kind"]
        if not isinstance(name, str) or not NAME_RE.match(name):
            raise SeatsError(f"{tag} name={name!r} 不合写法（连字符小写，照裁定 slug 同款）")
        if name in seen:
            raise SeatsError(f"{tag} name={name!r} 同名撞（仓内唯一）")
        seen.add(name)
        if kind not in kinds:
            raise SeatsError(f"{tag} kind={kind!r} 越闭集 {kinds}")
        if not isinstance(row["model"], str) or not row["model"].strip():
            raise SeatsError(f"{tag} model 为空")
        seat_roles = row["roles"]
        if (not isinstance(seat_roles, list) or not seat_roles
                or not all(isinstance(r, str) for r in seat_roles)):
            raise SeatsError(f"{tag} roles 须为非空字符串表")
        for r in seat_roles:
            if r not in roles:
                raise SeatsError(f"{tag} role={r!r} 越闭集 {roles}")
        if not isinstance(row["enabled"], bool):
            raise SeatsError(f"{tag} enabled 须为真布尔")
        for opt in ("local_file", "section", "api_key"):
            if opt in row and (not isinstance(row[opt], str) or not row[opt].strip()):
                raise SeatsError(f"{tag} {opt} 须为非空字符串")
        if kind == "local-runner":
            if str(row.get("auth_env", "")):
                raise SeatsError(f"{tag} local-runner 带 auth_env 即拒（本地模型件不验钥匙）")
            if "base_url" in row or "legacy_env" in row:
                raise SeatsError(f"{tag} local-runner 带 base_url/legacy_env 即拒（kind 混装）")
            files = row.get("files")
            if (not isinstance(files, list) or not files):
                raise SeatsError(f"{tag} local-runner files 须为非空表（模型件键）")
            fkeys: set[str] = set()
            for fr in files:
                if (not isinstance(fr, dict) or set(fr) != {"key", "env"}
                        or not isinstance(fr["key"], str) or not fr["key"].strip()
                        or not isinstance(fr["env"], str) or not fr["env"].strip()):
                    raise SeatsError(f"{tag} files 行须为 {{key, env}} 非空字符串对")
                if fr["key"] in fkeys:
                    raise SeatsError(f"{tag} files 键 {fr['key']!r} 重复")
                fkeys.add(fr["key"])
        else:  # openai-compatible
            if "files" in row:
                raise SeatsError(f"{tag} openai 席位带 files 即拒（kind 混装）")
            base = str(row.get("base_url", ""))
            if base and not (base.startswith("http://") or base.startswith("https://")):
                raise SeatsError(f"{tag} base_url 非空时须 http(s) 端点，收到 {base!r}")
            if not isinstance(row.get("auth_env", ""), str):
                raise SeatsError(f"{tag} auth_env 须为字符串（空＝不验钥匙）")
            le = row.get("legacy_env", {})
            if not isinstance(le, dict):
                raise SeatsError(f"{tag} legacy_env 须为表")
            for k, v in le.items():
                if k not in legacy_env_keys:
                    raise SeatsError(f"{tag} legacy_env 键 {k!r} 越形（只许 {legacy_env_keys}）")
                if not isinstance(v, str) or not v.strip():
                    raise SeatsError(f"{tag} legacy_env.{k} 须为非空环境变量名")

    defaults = _dig(doc, "defaults") or {}
    seat_of_role = defaults.get("seat_of_role", {})
    if not isinstance(seat_of_role, dict):
        raise SeatsError("席位册 [defaults] seat_of_role 须为表（角色→席位名）")
    for role, seat_name in seat_of_role.items():
        if role not in roles:
            raise SeatsError(f"席位册 [defaults] seat_of_role 角色 {role!r} 越闭集 {roles}")
        if seat_name not in seen:
            raise SeatsError(f"席位册 [defaults] seat_of_role[{role!r}] 指未注册席位 {seat_name!r}"
                             "（消费面引用未注册席位＝fail-closed 拒）")


def load_registry(*, policy: dict | None = None, root: Path | None = None) -> dict:
    """装载席位册：仓配置面 .sih/seats.toml → 兼容道 legacy core/law/model-seats.toml →
    克隆态零席位（不在场＝如实缺席，不 fail 整个工具）。"""
    pol = policy if policy is not None else load_policy()
    schema = pol["schema"]
    if root is None:
        env_name = str(schema.get("registry_root_env") or "").strip()
        env_root = str(os.environ.get(env_name, "") or "").strip() if env_name else ""
        root = Path(env_root) if env_root else Path(pol["_root"])
    base = Path(root)
    registry = base / schema["registry_rel"]
    legacy = base / schema["legacy_rel"]
    origin, path = "", None
    if registry.is_file():
        origin, path = "sih", registry
    elif legacy.is_file():
        origin, path = "legacy", legacy
    doc: dict = {"seat": [], "defaults": {}}
    version = ""
    if path is not None:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SeatsError(f"席位册读不了：{path}（{exc}）") from None
        try:
            raw = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise SeatsError(f"席位册 TOML 解析失败：{path}（{exc}）") from None
        validate_registry(raw, path, pol)
        doc = raw
        version = registry_version(schema, text)
    doc["_version"] = version
    doc["_path"] = path
    doc["_origin"] = origin                       # "sih"｜"legacy"｜""（克隆态）
    doc["_source"] = schema["registry_sources"].get(origin, "") if origin else ""
    doc["_clone"] = path is None                  # 克隆态＝零席位（如实缺席）
    doc["_policy"] = pol
    doc["schema"] = schema                        # 闭集面现读自薄政策
    doc["_root"] = base
    return doc


def seat_rows(doc: dict) -> list[dict]:
    return doc.get("seat") or []


def find_seat(doc: dict, name: str) -> dict:
    for row in seat_rows(doc):
        if row["name"] == name:
            return row
    raise SeatsError(f"未注册席位：{name!r}（在册：{[r['name'] for r in seat_rows(doc)]}）")


def default_seat(role: str, doc: dict | None = None) -> str:
    """角色缺省席（册子 [defaults].seat_of_role；未派席的角色如实拒——消费面零席位字面量）。"""
    d = doc if doc is not None else load_registry()
    m = (_dig(d, "defaults") or {}).get("seat_of_role", {})
    if role not in m:
        why = "克隆态零席位（册子与兼容道皆不在场）" if d.get("_clone") else f"在册派席：{m}"
        raise SeatsError(f"角色 {role!r} 未派缺省席（{why}）")
    return m[role]


def legacy_source(source: str, doc: dict | None = None) -> str:
    """新 source 闭集 → 老录音面 endpoint_source 词表（兼容映射，判据住薄政策）。"""
    d = doc if doc is not None else load_registry()
    m = d["schema"]["legacy_sources"]
    if source not in m:
        raise SeatsError(f"source={source!r} 越闭集 {list(m)}")
    return m[source]


# ==========================================================================
# 三、统一解析（解析序现读薄政策：env → 席位册内联 → 本地私密层 → 缺省空）
# ==========================================================================
@dataclass
class SeatResolution:
    """一次席位解析的结果面（api_key 绝不进 repr/日志——secret 卫生）。"""
    name: str
    kind: str
    enabled: bool
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    paths: dict = field(default_factory=dict)   # local-runner：模型件键→路径
    source: str = ""                            # 薄政策 sources 闭集
    absent_reason: str = ""                     # 薄政策 absent_reasons 闭集（空＝在场）

    def key_fingerprint(self) -> str:
        """钥匙指纹＝sha256 前 12 位（不泄值；空钥匙＝空串）。"""
        return hashlib.sha256(self.api_key.encode("utf-8")).hexdigest()[:12] if self.api_key else ""

    def __repr__(self) -> str:
        return (f"SeatResolution(name={self.name!r}, kind={self.kind!r}, "
                f"enabled={self.enabled!r}, base_url={self.base_url!r}, "
                f"model={self.model!r}, api_key=<redacted fp:{self.key_fingerprint() or '-'}>, "
                f"paths={self.paths!r}, source={self.source!r}, "
                f"absent_reason={self.absent_reason!r})")


def _offline(env: dict) -> bool:
    return env.get(OFFLINE_ENV) == "1"


def _read_local(root: Path, local_file: str, section: str) -> dict:
    """读本地私密层一段（坏件/缺件＝空段，照暗格先例——克隆者拿到不该是坏的）。"""
    p = root / local_file
    if not p.is_file():
        return {}
    try:
        d = _dig(tomllib.loads(p.read_text(encoding="utf-8")), section)
    except Exception:  # noqa: BLE001 — 坏件＝空段（不猜）
        return {}
    return d if isinstance(d, dict) else {}


def _level_env(row: dict, d: dict, env: dict, offline: bool) -> list[tuple]:
    """env 级：新名 SIH_SEAT_<名>_* 优先，各席 legacy_env 旧名继续认（向后兼容）。"""
    schema = d["schema"]
    source = d["_policy"]["resolution"]["source_of"]["env"]
    if offline:
        return [(source, "", "", "")]
    prefix = schema["env_prefix"]
    uname = row["name"].upper().replace("-", "_")
    out = [(source,
            env.get(f"{prefix}{uname}_BASE_URL", "").rstrip("/"),
            env.get(f"{prefix}{uname}_MODEL", "").strip(),
            env.get(f"{prefix}{uname}_API_KEY", ""))]
    le = row.get("legacy_env", {}) or {}
    if le:
        out.append((source,
                    env.get(le["base_url"], "").rstrip("/") if "base_url" in le else "",
                    env.get(le["model"], "").strip() if "model" in le else "",
                    env.get(le["api_key"], "") if "api_key" in le else ""))
    return out


def _level_registry(row: dict, d: dict, env: dict, offline: bool) -> list[tuple]:
    """席位册内联级：册子行自带的 base_url/model/api_key（.sih 内联；legacy 册同形）。"""
    resolution = d["_policy"]["resolution"]
    source = resolution["source_of"]["registry"]
    origin = d.get("_origin") or ""
    source = d["schema"]["registry_sources"].get(origin, source)
    return [(source,
             str(row.get("base_url", "")).strip().rstrip("/"),
             str(row.get("model", "")).strip(),
             str(row.get("api_key", "")).strip())]


def _level_local(row: dict, d: dict, env: dict, offline: bool) -> list[tuple]:
    """本地私密层：local_file+section（缺省 seats.local.toml [seat.<名>]）。"""
    schema = d["schema"]
    source = d["_policy"]["resolution"]["source_of"]["local-file"]
    if offline:
        return [(source, "", "", "")]
    loc = _read_local(d["_root"], row.get("local_file", schema["default_local_file"]),
                      row.get("section", f"seat.{row['name']}"))
    return [(source,
             str(loc.get("base_url", "")).strip().rstrip("/"),
             str(loc.get("model", "")).strip(),
             str(loc.get("api_key", "")).strip())]


LEVELS = {"env": _level_env, "registry": _level_registry, "local-file": _level_local}


def resolve(name: str, *, env: dict | None = None, doc: dict | None = None) -> SeatResolution:
    """席位解析（openai：解析序现读薄政策，一级内 base+model 齐才算成；
    local-runner：模型件键逐键 env→私密层）。缺席如实记 absent_reason（不静默）。"""
    d = doc if doc is not None else load_registry()
    row = find_seat(d, name)
    env = dict(os.environ) if env is None else dict(env)
    res = SeatResolution(name=name, kind=row["kind"], enabled=row["enabled"])
    resolution = d["_policy"]["resolution"]
    reasons = resolution["reason_of"]
    if not row["enabled"]:
        res.source, res.absent_reason = resolution["absent_source"], reasons["disabled"]
        return res
    schema = d["schema"]
    offline = _offline(env)
    if row["kind"] == "openai-compatible":
        levels: list[tuple] = []
        for level in resolution["order"]:
            builder = LEVELS.get(level)
            if builder is None:
                raise SeatsError(f"解析序含未知级 {level!r}（越薄政策闭集）")
            levels.extend(builder(row, d, env, offline))
        for source, base, model, key in levels:
            if base and model:
                res.source, res.absent_reason = source, ""
                res.base_url, res.model, res.api_key = base, model, key
                if row.get("auth_env") and not key:
                    res.absent_reason = reasons["no_key"]   # 端点在场钥匙缺席＝如实（探活/点名面可见）
                return res
        res.source = resolution["absent_source"]
        any_base = any(b for _, b, _, _ in levels)
        res.absent_reason = reasons["no_model"] if any_base else reasons["no_endpoint"]
        return res
    # local-runner：模型件键逐键 env（新名→旧名）→ 私密层
    prefix = schema["env_prefix"]
    uname = name.upper().replace("-", "_")
    loc = {} if offline else _read_local(d["_root"], row.get("local_file", schema["default_local_file"]),
                                         row.get("section", f"seat.{row['name']}"))
    from_env = True
    complete = True
    for fr in row["files"]:
        v = ""
        if not offline:
            v = (env.get(f"{prefix}{uname}_{fr['key'].upper()}", "").strip()
                 or env.get(fr["env"], "").strip())
        if not v:
            v = str(loc.get(fr["key"], "")).strip()
            from_env = False
        res.paths[fr["key"]] = v
        complete = complete and bool(v)
    res.model = row["model"]
    if complete:
        res.source = (resolution["source_of"]["env"] if from_env
                      else resolution["source_of"]["local-file"])
        res.absent_reason = ""
    else:
        res.source = resolution["absent_source"]
        res.absent_reason = reasons["no_model_file"]
    return res


# ==========================================================================
# 四、探活（openai：GET /models；local-runner：查模型件在不在；结果闭集住薄政策）
# ==========================================================================
class _Unreachable(Exception):
    """传输起不来/超时（curl 非零）——端点不可达。"""


def _curl_get_transport(url: str, headers: dict, timeout: int) -> tuple[int, str]:
    """curl 子进程 GET：返回 (HTTP 状态码, 正文)。非零退出码＝不可达（照 proposer 传输先例）。"""
    cmd = ["curl", "-sS", "--max-time", str(int(timeout)), "-w", "\n%{http_code}", url]
    for k, v in headers.items():
        cmd += ["-H", f"{k}: {v}"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
    except (subprocess.TimeoutExpired, OSError) as e:
        raise _Unreachable(str(e.__class__.__name__)) from e
    if proc.returncode != 0:
        raise _Unreachable(f"curl rc={proc.returncode}")
    out = proc.stdout.decode("utf-8", "replace")
    body, _, code = out.rpartition("\n")
    try:
        return int(code), body
    except ValueError as e:
        raise _Unreachable("响应无状态码") from e


def _scrub(text: str, secret: str) -> str:
    """secret 卫生：摘要里钥匙值一律抹除（双保险——正常错误体不含钥匙也不裸奔）。"""
    return text.replace(secret, "***") if secret else text


def _auth_error_text(body: str, fields: list[str]) -> str:
    """从 401/403 响应体抠钥匙面标记文本（error.{各字段}＋顶层同名字段拼串，小写）。

    依据真跑证据（2026-11-11 opencode 网关 401 实体：type=authentication_error、
    code=api_key_expired）——过期标记住 code 不住 type，须按薄政策 auth_error_fields
    扫 type/code/message 全字段；抠不出＝空串。"""
    try:
        d = json.loads(body)
    except (json.JSONDecodeError, ValueError):
        return ""
    if not isinstance(d, dict):
        return ""
    parts: list[str] = []
    for src in (d.get("error") if isinstance(d.get("error"), dict) else {}, d):
        for f in fields:
            v = src.get(f)
            if isinstance(v, str) and v:
                parts.append(v)
    return " ".join(parts).lower()


def _guard_url_block(url: str) -> str:
    """出网 URL 过路径级规则（守卫批一）：命中即不出网。返回拦截理由（空串＝放行）。

    **Bearer 头不扫**——那正是钥匙的合法用途（装配面的钥匙不外泄，只是不当秘密查）；
    URL 里的本地私密件路径才是泄露路径本身。守卫拒载＝拦（fail-closed：不出网）。
    """
    import guard as guardmod
    try:
        g = guardmod.load()
    except guardmod.GuardError as exc:
        return f"守卫拒载（词典漂了＝不出网）：{exc}"
    hits = g.scan("seats_probe.url", url)
    if hits:
        rules = "、".join(sorted({str(h.get("rule_id")) for h in hits}))
        return f"URL 含受保护本地路径（规则 {rules}），未出网（守卫拦截）"
    return ""


def probe(res: SeatResolution, *, transport=None, doc: dict | None = None) -> dict:
    """逐席真探活：返回 {"seat", "result", "detail"}——result 越闭集在装载即验面拦。"""
    d = doc if doc is not None else load_registry()
    schema = d["schema"]
    results = d["_policy"]["probe"]["results"]
    reasons = d["_policy"]["resolution"]["reason_of"]
    out = {"seat": res.name, "result": "", "detail": ""}
    if not res.enabled:
        out["result"], out["detail"] = results["unconfigured"], "席位停用（不探）"
        return out
    if res.absent_reason:
        out["result"], out["detail"] = results["unconfigured"], res.absent_reason
        return out
    if res.kind == "local-runner":
        missing = [k for k, v in res.paths.items() if not v or not Path(v).is_file()]
        if missing:
            out["result"] = results["unconfigured"]
            out["detail"] = f"{reasons['no_model_file']}：{','.join(missing)}"
        else:
            out["result"] = results["alive"]
            out["detail"] = f"模型件 {len(res.paths)} 件在场（真装载在桥件）"
        return out
    transport = transport or _curl_get_transport
    headers = {"User-Agent": "sih-seats/1"}
    if res.api_key:
        headers["Authorization"] = f"Bearer {res.api_key}"
    url = res.base_url + schema["probe_path"]
    blocked = _guard_url_block(url)
    if blocked:
        out["result"], out["detail"] = results["endpoint_error"], blocked
        return out
    try:
        status, body = transport(url, headers, int(schema["probe_timeout_seconds"]))
    except _Unreachable as e:
        out["result"], out["detail"] = results["unreachable"], _scrub(str(e), res.api_key)
        return out
    if status == 200:
        out["result"], out["detail"] = results["alive"], f"GET {schema['probe_path']} 200"
        return out
    if status in schema["auth_error_status"]:
        t = _auth_error_text(body, list(schema["auth_error_fields"]))
        marks_e = [m.lower() for m in schema["key_expired_marks"]]
        marks_i = [m.lower() for m in schema["key_invalid_marks"]]
        if any(m in t for m in marks_e):
            out["result"] = results["key_expired"]      # 过期优先判（真体 type 含 auth 也先判过期）
        elif any(m in t for m in marks_i) or not t:
            out["result"] = results["key_invalid"]
        else:
            out["result"] = results["key_invalid"]      # 401/403 本身即钥匙面失败；标记认不出的记原文摘要
        out["detail"] = _scrub(f"HTTP {status} {body[:120]}", res.api_key)
        return out
    out["result"] = results["endpoint_error"]
    out["detail"] = _scrub(f"HTTP {status} {body[:120]}", res.api_key)
    return out


# ==========================================================================
# 五、CLI 面（list／probe；绝不打印钥匙值）
# ==========================================================================
def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def _pad(s: str, width: int) -> str:
    """按显示宽右补空格（中日韩全角按 2 计），保表列对齐。"""
    w = sum(2 if ord(ch) > 0x2E80 else 1 for ch in s)
    return s + " " * max(0, width - w)


def cmd_list(doc: dict | None = None) -> int:
    d = doc if doc is not None else load_registry()
    schema = d["schema"]
    reasons = d["_policy"]["resolution"]["reason_of"]
    if d.get("_clone"):
        print(f"席位册缺席（{schema['registry_rel']} 与兼容道 {schema['legacy_rel']} 皆不在场）"
              f"——克隆态：零席位＝如实缺席（原因：{reasons['no_endpoint']}）")
        return emit("ok", {"version": "", "seats": 0, "absent": [], "clone": True,
                           "absent_reason": reasons["no_endpoint"]}, 0)
    if d.get("_origin") == "legacy":
        print(f"⚠ 弃用提示：席位册读自兼容道 {schema['legacy_rel']}（legacy-law）"
              f"——请迁到 {schema['registry_rel']}（仓配置面·整件不进 git）。")
    print(f"席位册 {d['_path']}（指纹 {d['_version']}·来源 {d['_source']}）")
    print("".join(_pad(h, w) for h, w in
                  (("席位", 16), ("类别", 19), ("模型", 21), ("角色", 44),
                   ("钥匙env", 18), ("本地层", 32), ("解析", 15), ("缺席原因", 12))))
    absent = []
    for row in seat_rows(d):
        res = resolve(row["name"], doc=d)
        roles = ",".join(row["roles"])
        key_env = row.get("auth_env", "") or "-"
        local = f"{row.get('local_file', schema['default_local_file'])}[{row.get('section', 'seat.' + row['name'])}]"
        fp = res.key_fingerprint()
        line = "".join(_pad(c, w) for c, w in
                       ((row["name"], 16), (row["kind"], 19), (row["model"], 21),
                        (roles, 44), (key_env, 18), (local, 32), (res.source, 15),
                        (res.absent_reason or "-", 12)))
        print(line + (f"（钥匙指纹 {fp}）" if fp else ""))
        if res.absent_reason:
            absent.append(f"{row['name']}:{res.absent_reason}")
    return emit("ok", {"version": d["_version"], "seats": len(seat_rows(d)),
                       "absent": absent}, 0)


def cmd_probe(argv: list[str], doc: dict | None = None) -> int:
    only = None
    if len(argv) == 2 and argv[0] == "--seat":
        only = argv[1]
    elif argv:
        return emit("usage", "probe [--seat <名>]", 2)
    d = doc if doc is not None else load_registry()
    results: dict[str, str] = {}
    details: dict[str, str] = {}
    for row in seat_rows(d):
        if only is not None and row["name"] != only:
            continue
        res = resolve(row["name"], doc=d)
        p = probe(res, doc=d)
        results[row["name"]] = p["result"]
        details[row["name"]] = p["detail"]
        print(f"{_pad(row['name'], 16)}{_pad(p['result'], 10)}{p['detail']}")
    if only is not None and only not in results:
        return emit("reject", f"未注册席位：{only!r}", 2)
    return emit("ok", {"probed": len(results), "results": results, "detail": details}, 0)


# ==========================================================================
# 六、自检（负例必须红得起来；全离线＋mock transport，不打真端点）
# ==========================================================================
def selftest() -> int:
    import io
    import tempfile
    from contextlib import redirect_stdout

    results: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    # ———————————————————— 席位册搬家批（2026-11-11）新考题 ————————————————————
    # 考题先写后码：这批新例在实现落地前必红（闸可杀，不自证）。
    FIXTURE_REGISTRY = """# 夹具席位册（合成件：非本机真席位清单；端点皆假域名）
[defaults]
seat_of_role = { chat-decomposer = "fx-go", chat-router = "fx-go", chat-answerer = "fx-go", chat-worker = "fx-go", "eye-llm" = "fx-go" }

[[seat]]
name = "fx-go"
kind = "openai-compatible"
model = "fx-model"
base_url = ""
auth_env = "FX_GO_KEY"
local_file = "fx-secret.local.toml"
section = "llm"
roles = ["chat-decomposer", "chat-worker", "eye-llm"]
enabled = true
legacy_env = { base_url = "FX_LEGACY_BASE_URL", model = "FX_LEGACY_MODEL", api_key = "FX_LEGACY_API_KEY" }

[[seat]]
name = "fx-inline"
kind = "openai-compatible"
model = "fx-inline-model"
base_url = "https://inline.example/v1"
api_key = "k-inline-secret"
roles = ["engine"]
enabled = true

[[seat]]
name = "fx-local"
kind = "local-runner"
model = "fx-local-model"
local_file = "fx-models.local.toml"
section = "chat-models"
roles = ["chat-worker"]
enabled = true
files = [ { key = "model_onnx", env = "FX_MODEL_ONNX" }, { key = "model_tok", env = "FX_MODEL_TOK" } ]
"""

    FIXTURE_LEGACY = """# 夹具 legacy 席位册（兼容道专用：core/law/model-seats.toml 旧形状）
[schema]
id = "model-seats"
ruling = "model-seats-law"
env_prefix = "SIH_SEAT_"
default_local_file = "seats.local.toml"
kinds = ["openai-compatible", "local-runner"]
roles = ["chat-decomposer", "chat-router", "chat-answerer", "chat-worker", "eye-llm", "roundtable", "engine"]

[defaults]
seat_of_role = { chat-decomposer = "fx-go", "eye-llm" = "fx-go" }

[[seat]]
name = "fx-go"
kind = "openai-compatible"
model = "fx-legacy-model"
base_url = "https://legacy.example/v1"
auth_env = "FX_LEGACY_KEY"
roles = ["chat-decomposer", "eye-llm"]
enabled = true
"""

    def rec_try(name: str, fn) -> None:
        """考题自身崩＝红（记原因，不炸整轮自检）。"""
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001 — 崩了也是红，记原因
            ok, detail = False, f"{exc.__class__.__name__}: {exc}"
        rec(name, bool(ok), str(detail))

    def _fx_root(td: str, text: str) -> Path:
        p = Path(td) / ".sih" / "seats.toml"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return Path(td)

    def _policy_ok() -> tuple[bool, str]:
        pol = load_policy()
        sch = pol["schema"]
        ok = (pol["_version"].startswith("sp:")
              and sch["registry_rel"] == ".sih/seats.toml"
              and sch["legacy_rel"] == "core/law/model-seats.toml"
              and "sih-file" in sch["sources"] and "legacy-law" in sch["sources"]
              and "policy-default" not in sch["sources"]
              and bool(sch["kinds"]) and bool(sch["roles"]) and bool(sch["absent_reasons"])
              and bool(pol["resolution"]["order"]) and bool(pol["clone"]["doctrine"]))
        return ok, ""

    rec_try("政策·薄政策装载即验过（指纹前缀 sp:＋闭集＋解析序＋克隆态教义）", _policy_ok)

    def _policy_tamper_ok() -> tuple[bool, str]:
        """薄政策坏件必拒（加载即验失败关闭）：解析序缺＝拒。"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "seat-policy.toml"
            text = POLICY_FILE.read_text(encoding="utf-8")
            p.write_text(text.split("\n[resolution]")[0], encoding="utf-8")
            try:
                load_policy(p)
                return False, "政策缺 [resolution] 未拒"
            except SeatsError:
                return True, ""

    rec_try("政策·薄政策坏件必拒（缺解析序＝加载即验失败关闭）", _policy_tamper_ok)

    def _clone_ok() -> tuple[bool, str]:
        """克隆态：无 .sih 无 legacy＝零席位＝如实缺席，工具照跑（不许 fail 整个工具）。"""
        with tempfile.TemporaryDirectory() as td:
            doc = load_registry(root=Path(td))
            if not (doc.get("_clone") is True and seat_rows(doc) == []
                    and doc["_origin"] == "" and doc["_path"] is None):
                return False, f"clone={doc.get('_clone')} rows={len(seat_rows(doc))}"
            try:
                default_seat("chat-decomposer", doc=doc)
                return False, "克隆态引用未派席角色未拒"
            except SeatsError:
                pass
            try:
                resolve("no-such-seat", env={}, doc=doc)
                return False, "克隆态引用未注册席位未拒"
            except SeatsError:
                pass
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cmd_list(doc=doc)
            return code == 0, f"list 退出码 {code}"

    rec_try("克隆态·无 .sih 无 legacy＝零席位（如实缺席，工具照跑，引用仍拒）", _clone_ok)

    def _inline_ok() -> tuple[bool, str]:
        """`.sih/seats.toml` 内联 api_key/base_url/model 命中（source=sih-file）。"""
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            doc = load_registry(root=Path(td))
            r = resolve("fx-inline", env={}, doc=doc)
            ok = (r.source == "sih-file" and r.base_url == "https://inline.example/v1"
                  and r.model == "fx-inline-model" and r.api_key == "k-inline-secret"
                  and not r.absent_reason)
            return ok, f"source={r.source} base={r.base_url} reason={r.absent_reason}"

    rec_try("内联·.sih 席位册内联 api_key/base_url/model 命中（source=sih-file）", _inline_ok)

    def _env_first_ok() -> tuple[bool, str]:
        """解析序第一级：env 压过册内联。"""
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            doc = load_registry(root=Path(td))
            prefix = load_policy()["schema"]["env_prefix"]
            env = {f"{prefix}FX_INLINE_BASE_URL": "https://env.example/v1",
                   f"{prefix}FX_INLINE_MODEL": "env-model",
                   f"{prefix}FX_INLINE_API_KEY": "k-env-secret"}
            r = resolve("fx-inline", env=env, doc=doc)
            return (r.source == "env" and r.model == "env-model"
                    and r.base_url == "https://env.example/v1"), f"source={r.source} model={r.model}"

    rec_try("解析序·env 压过册内联（第一级命中）", _env_first_ok)

    def _inline_over_local_ok() -> tuple[bool, str]:
        """解析序第二级：册内联压过本地私密层。"""
        with tempfile.TemporaryDirectory() as td:
            text = FIXTURE_REGISTRY.replace('base_url = ""', 'base_url = "https://inline2.example/v1"', 1)
            _fx_root(td, text)
            (Path(td) / "fx-secret.local.toml").write_text(
                '[llm]\nbase_url = "https://private.example/v1"\nmodel = "private-model"\n'
                'api_key = "k-private-secret"\n', encoding="utf-8")
            doc = load_registry(root=Path(td))
            r = resolve("fx-go", env={}, doc=doc)
            return (r.source == "sih-file" and r.base_url == "https://inline2.example/v1"), \
                f"source={r.source} base={r.base_url}"

    rec_try("解析序·册内联压过本地私密层（第二级命中）", _inline_over_local_ok)

    def _local_ok() -> tuple[bool, str]:
        """解析序第三级：本地私密层（local_file+section）。"""
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            (Path(td) / "fx-secret.local.toml").write_text(
                '[llm]\nbase_url = "https://private.example/v1"\nmodel = "private-model"\n'
                'api_key = "k-private-secret"\n', encoding="utf-8")
            doc = load_registry(root=Path(td))
            r = resolve("fx-go", env={}, doc=doc)
            ok = (r.source == "local-file" and r.base_url == "https://private.example/v1"
                  and r.model == "private-model" and r.api_key == "k-private-secret")
            return ok, f"source={r.source} base={r.base_url}"

    rec_try("解析序·本地私密层命中（第三级，source=local-file）", _local_ok)

    def _legacy_env_ok() -> tuple[bool, str]:
        """旧 env 名继续认（向后兼容）。"""
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            doc = load_registry(root=Path(td))
            env = {"FX_LEGACY_BASE_URL": "https://legacyenv.example/v1",
                   "FX_LEGACY_MODEL": "legacyenv-model",
                   "FX_LEGACY_API_KEY": "k-legacyenv-secret"}
            r = resolve("fx-go", env=env, doc=doc)
            ok = (r.source == "env" and r.base_url == "https://legacyenv.example/v1"
                  and r.model == "legacyenv-model")
            return ok, f"source={r.source} base={r.base_url}"

    rec_try("兼容·席位 legacy_env 旧名继续认（source=env）", _legacy_env_ok)

    def _legacy_law_ok() -> tuple[bool, str]:
        """兼容道：.sih 缺席而 legacy 在场＝读 legacy（source=legacy-law，输出带弃用提示）。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "core" / "law").mkdir(parents=True)
            (td / "core" / "law" / "model-seats.toml").write_text(FIXTURE_LEGACY, encoding="utf-8")
            doc = load_registry(root=td)
            r = resolve("fx-go", env={}, doc=doc)
            ok = (doc["_origin"] == "legacy" and doc["_source"] == "legacy-law"
                  and r.source == "legacy-law" and r.base_url == "https://legacy.example/v1")
            buf = io.StringIO()
            with redirect_stdout(buf):
                cmd_list(doc=doc)
            ok = ok and "弃用" in buf.getvalue()
            return ok, f"origin={doc['_origin']} source={r.source}"

    rec_try("兼容道·legacy 席位册在场面（source=legacy-law＋输出带弃用提示）", _legacy_law_ok)

    def _tamper_kind_ok() -> tuple[bool, str]:
        """篡改负例：.sih 席位册越闭集（未知 kind）＝装载拒（fail-closed）。"""
        with tempfile.TemporaryDirectory() as td:
            bad = FIXTURE_REGISTRY.replace('kind = "openai-compatible"',
                                            'kind = "anthropic-magic"', 1)
            _fx_root(td, bad)
            try:
                load_registry(root=Path(td))
                return False, "越闭集（未知 kind）未拒"
            except SeatsError:
                return True, ""

    rec_try("篡改负例·.sih 席位册越闭集（未知 kind）装载必拒", _tamper_kind_ok)

    def _tamper_role_ok() -> tuple[bool, str]:
        """篡改负例：席位角色越闭集＝装载拒。"""
        with tempfile.TemporaryDirectory() as td:
            bad = FIXTURE_REGISTRY.replace('roles = ["chat-decomposer", "chat-worker", "eye-llm"]',
                                            'roles = ["chat-decomposer", "oracle"]', 1)
            _fx_root(td, bad)
            try:
                load_registry(root=Path(td))
                return False, "角色越闭集未拒"
            except SeatsError:
                return True, ""

    rec_try("篡改负例·.sih 席位册角色越闭集装载必拒", _tamper_role_ok)

    def _tamper_default_ok() -> tuple[bool, str]:
        """篡改负例：缺省席指未注册席位＝装载拒。"""
        with tempfile.TemporaryDirectory() as td:
            bad = FIXTURE_REGISTRY.replace('chat-decomposer = "fx-go"',
                                            'chat-decomposer = "ghost-seat"', 1)
            _fx_root(td, bad)
            try:
                load_registry(root=Path(td))
                return False, "缺省席指未注册席位未拒"
            except SeatsError:
                return True, ""

    rec_try("篡改负例·缺省席指未注册席位装载必拒", _tamper_default_ok)

    def _live_ok() -> tuple[bool, str]:
        """盘上实况：席位册在场则装载即验过；不在场则克隆态（如实缺席，不红）。"""
        doc = load_registry()
        if doc.get("_clone"):
            return True, "克隆态零席位（如实缺席）"
        return bool(doc["_version"]), f"版本 {doc.get('_version')}"

    rec_try("盘面·本机席位册在场则装载即验过／不在场则克隆态如实缺席", _live_ok)

    # ———————————————————— 旧例（改挂夹具：真册子已搬进 .sih/，盘上可能没有）————————————————————
    def _reg_version_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            doc = load_registry(root=Path(td))
            prefix = load_policy()["schema"]["registry_fingerprint_prefix"]
            ok = (doc["_version"].startswith(prefix) and len(doc["_version"]) == len(prefix) + 16
                  and doc["_origin"] == "sih" and doc["_source"] == "sih-file")
            return ok, f"版本 {doc.get('_version')}"

    rec_try("装载·席位册装载即验过＋指纹前缀（册子住 .sih/）", _reg_version_ok)

    def _default_seat_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            doc = load_registry(root=Path(td))
            ok = (default_seat("chat-decomposer", doc=doc) == default_seat("eye-llm", doc=doc)
                  and default_seat("chat-worker", doc=doc)
                  in [r["name"] for r in seat_rows(doc)])
            return ok, ""

    rec_try("装载·角色缺省席可解（chat 四席与 eye-llm 同席）", _default_seat_ok)

    def _absent_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            doc = load_registry(root=Path(td))
            r = resolve("fx-go", env={}, doc=doc)
            ok = (r.source == "absent" and r.absent_reason == "端点未配置" and not r.base_url)
            return ok, f"source={r.source} reason={r.absent_reason}"

    rec_try("缺席·openai 席位解析序全空如实报「端点未配置」（source=absent，不静默）", _absent_ok)

    def _nokey_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            text = FIXTURE_REGISTRY.replace('base_url = ""',
                                             'base_url = "https://nokey.example/v1"', 1)
            _fx_root(td, text)
            doc = load_registry(root=Path(td))
            r = resolve("fx-go", env={}, doc=doc)
            ok = (r.source == "sih-file" and r.absent_reason == "钥匙未配置"
                  and r.base_url.startswith("https://"))
            return ok, f"source={r.source} reason={r.absent_reason}"

    rec_try("缺席·端点在场钥匙缺席如实报「钥匙未配置」", _nokey_ok)

    def _offline_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            (Path(td) / "fx-secret.local.toml").write_text(
                '[llm]\nbase_url = "https://private.example/v1"\nmodel = "private-model"\n'
                'api_key = "k-private-secret"\n', encoding="utf-8")
            doc = load_registry(root=Path(td))
            r = resolve("fx-go", env={OFFLINE_ENV: "1"}, doc=doc)
            ok = (r.source == "absent" and r.absent_reason == "端点未配置" and not r.base_url)
            return ok, f"source={r.source} reason={r.absent_reason}"

    rec_try("缺席·隔离开关 SIH_EYE_OFFLINE=1 时 env 与私密层两级一律空", _offline_ok)

    def _legacy_map_ok() -> tuple[bool, str]:
        doc = load_registry()
        ok = (legacy_source("env", doc=doc) == "runtime-env"
              and legacy_source("sih-file", doc=doc) == "sih-file"
              and legacy_source("legacy-law", doc=doc) == "legacy-law"
              and legacy_source("absent", doc=doc) == "unconfigured")
        if ok:
            try:
                legacy_source("policy-default", doc=doc)
                return False, "旧 source 值 policy-default 仍认（闭集未收窄）"
            except SeatsError:
                return True, ""
        return False, "老词表映射不齐"

    rec_try("兼容·source 老词表映射（录音面 endpoint_source 兼容，旧值 policy-default 已退）",
            _legacy_map_ok)

    def _unregistered_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY)
            doc = load_registry(root=Path(td))
            try:
                resolve("no-such-seat", env={}, doc=doc)
                return False, "未拒"
            except SeatsError:
                pass
            try:
                default_seat("roundtable", doc=doc)     # 未派席角色＝引用面同理拒
                return False, "未拒"
            except SeatsError:
                return True, ""

    rec_try("负例①·引用未注册席位名/未派席角色必拒（fail-closed）", _unregistered_ok)

    def _malformed_ok() -> tuple[bool, str]:
        """坏册必拒（fail-closed）：同名撞／local-runner 带 auth_env／坏 TOML。"""
        broken = {
            "同名撞": FIXTURE_REGISTRY + '\n[[seat]]\nname = "fx-go"\nkind = "openai-compatible"\n'
                                    'model = "x"\nroles = ["chat-worker"]\nenabled = true\n',
            "local-runner 带 auth_env": FIXTURE_REGISTRY.replace(
                'name = "fx-local"\nkind = "local-runner"',
                'name = "fx-local"\nkind = "local-runner"\nauth_env = "SHOULD_NOT_EXIST"', 1),
            "坏 TOML": "seat = [[[",
        }
        for label, text in broken.items():
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, text)
                try:
                    load_registry(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""

    rec_try("负例②·坏席位册必拒（同名撞／local-runner 带 auth_env／坏 TOML）", _malformed_ok)

    doc = load_registry()
    offline_env = {OFFLINE_ENV: "1"}

    # ③ probe 面对模拟 401 api_key_expired → 分类「钥匙过期」（mock transport，不打真端点）
    res_ok = SeatResolution(name="t", kind="openai-compatible", enabled=True,
                            base_url="https://t.example/v1", model="m",
                            api_key="k-mock-secret", source="env")

    def _mock_401_expired(url, headers, timeout):
        return 401, '{"error": {"type": "api_key_expired", "message": "key expired"}}'

    p3 = probe(res_ok, transport=_mock_401_expired, doc=doc)
    rec("探活·mock 401 api_key_expired 分类「钥匙过期」",
        p3["result"] == "钥匙过期" and "api_key_expired" in p3["detail"])

    def _mock_401_invalid(url, headers, timeout):
        return 401, '{"error": {"type": "invalid_api_key"}}'

    p3b = probe(res_ok, transport=_mock_401_invalid, doc=doc)
    rec("探活·mock 401 invalid_api_key 分类「钥匙无效」", p3b["result"] == "钥匙无效")

    def _mock_401_real_shape(url, headers, timeout):
        # 真跑证据实体（2026-11-11 opencode 网关 401：type=authentication_error、
        # code=api_key_expired——过期标记住 code 不住 type，只扫 type 必误判「钥匙无效」）
        return 401, ('{"error": {"type": "authentication_error", "code": "api_key_expired",'
                     ' "message": "This API key has expired. Create a new API key at ..."}}')

    p3r = probe(res_ok, transport=_mock_401_real_shape, doc=doc)
    rec("探活·真体形态 401（type=authentication_error＋code=api_key_expired）分类「钥匙过期」",
        p3r["result"] == "钥匙过期" and "api_key_expired" in p3r["detail"])

    def _mock_500(url, headers, timeout):
        return 500, '{"boom": true}'

    p3c = probe(res_ok, transport=_mock_500, doc=doc)
    rec("探活·mock 500 分类「端点报错」留原文摘要", p3c["result"] == "端点报错" and "500" in p3c["detail"])

    def _mock_dead(url, headers, timeout):
        raise _Unreachable("refused")

    p3d = probe(res_ok, transport=_mock_dead, doc=doc)
    rec("探活·传输起不来分类「端点不可达」", p3d["result"] == "端点不可达")

    # ④ secret 卫生：任何 list/probe 输出与 repr 不含钥匙子串
    rec("卫生·SeatResolution repr 不带钥匙值（只有指纹）",
        "k-mock-secret" not in repr(res_ok) and "fp:" in repr(res_ok))
    p3e = probe(res_ok, transport=_mock_401_expired, doc=doc)
    rec("卫生·探活摘要不带钥匙子串", "k-mock-secret" not in p3e["detail"])
    # list/probe 真跑输出断言（夹具册：钥匙来自夹具私密层）
    with tempfile.TemporaryDirectory() as td:
        _fx_root(td, FIXTURE_REGISTRY)
        (Path(td) / "fx-secret.local.toml").write_text(
            '[llm]\nbase_url = "https://private.example/v1"\nmodel = "private-model"\n'
            'api_key = "k-fixture-secret"\n', encoding="utf-8")
        fdoc = load_registry(root=Path(td))
        leak = False
        for row in seat_rows(fdoc):
            r = resolve(row["name"], env={}, doc=fdoc)
            leak = leak or ("k-fixture-secret" in repr(r))
            pv = probe(r, doc=fdoc,
                       transport=(lambda u, h, t: (200, '{"data": []}'))
                       if r.kind == "openai-compatible" and not r.absent_reason else None)
            leak = leak or ("k-fixture-secret" in json.dumps(pv, ensure_ascii=False))
        rec("卫生·全席解析+探活产物不含钥匙子串（repr 与 JSON 面）", not leak)

    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(f"  [{'ok' if ok else 'RED'}] {name}" + (f"——{detail}" if detail and not ok else ""))
    print(f"selftest: {passed}/{len(results)} 绿")
    if passed != len(results):
        return 1
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["--selftest"]:
        return selftest()
    try:
        if argv[:1] == ["list"]:
            return cmd_list()
        if argv[:1] == ["probe"]:
            return cmd_probe(argv[1:])
    except SeatsError as exc:
        # 装载拒＝违例（退出码 1）：如实报理由，不裸崩（CLI 惯例：末行单行 JSON）
        return emit("reject", str(exc), 1)
    print(__doc__.splitlines()[0])
    print("用法：python3 py/seats.py list｜probe [--seat <名>]｜--selftest", file=sys.stderr)
    return emit("usage", "list／probe／--selftest", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
