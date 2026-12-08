#!/usr/bin/env python3
"""接入件与派席表的装载与统一解析器（seats）——模型接入两件终版执法面（.sih/keys.toml 接入件＋.sih/seats.toml 派席表）；法源只留薄政策 seat-policy。

用法：
    sih seats list                     # 总览：接入段（厂家/协议/模型）＋派席表
    sih seats probe [--access <名>]    # 逐接入段真探活＋逐角色解析读数
    sih seats --selftest               # 负例自证（离线＋mock transport，不打真端点）
退出码：0＝ok；1＝违例（装载拒/自检红）；2＝用法错。stdout 末行单行 JSON（CLI 惯例）。
探活不写任何账（只读探测，结果如实报，缺席态＝正常读数不是违例）。

两件终版模型（接入件格式终版批，用户 2026-11-11 两条修正：模型嵌进接入段；派席改纯
映射表；本地件与远端同构）：
    法源薄政策 seat-policy.toml（core_law 键）——判据面：解析序、闭集（protocol/role/source/
      钥匙来源/缺席原因）、缺席教义、两件落点、接入段结构条款、派席表结构条款、探活判据；
      加载即验失败关闭（代码零闭集字面量）。
    仓接入件面 .sih/keys.toml——一段＝一条通道：vendor（厂家）／protocol（协议）／base_url
      （端点）／api_key（钥匙）；模型嵌在段的 model 子表下（[段.model."带点模型名"]，引号
      键容带点名）；default_model 可选（派席引用不带模型名时用）；本地件同构——
      protocol=local-runner 段用 files 声明模型件路径（模型件不是钥匙）。机器本地，整件
      不进 git。
    仓派席面 .sih/seats.toml——派席表：只有 [seats] 一张 KV 映射，角色→"接入名"或
      "接入名/模型名"。旧 [[seat]] 数组形随终版批退役（出现即拒载，格式守卫）。机器本地，
      整件不进 git。
    缺席教义：两件皆不在场＝克隆态零席位＝如实缺席，工具照跑（剧本兜底）；接入件不在场
      而派席表在场＝派席引用的接入段不在＝装载拒（fail-closed）。册子根目录可由薄政策
      声明的环境变量覆盖（SIH_SEATS_ROOT——测试与多仓场景用；只换根，不换落点；缺省＝仓根）。

解析序（判据住 seat-policy [resolution]，现读；两级 env → 接入件）：
    env（SIH_SEAT_<接入段名>_BASE_URL/_MODEL/_API_KEY 新名约定 → 接入段 auth_env 钥匙引用
      → 接入段 legacy_env 旧名，照旧向后兼容）→ 接入件 .sih/keys.toml 里该段本身。
    端点面与钥匙面同走这两级，但一级内 base+model 齐才算成（不混源——env 缺一半即整级
      回落接入件）。回环端点不验钥匙（空钥匙不作缺席）。本地件：files 逐键 env→段声明，
      模型件不在场＝如实缺席。
    隔离开关 SIH_EYE_OFFLINE=1＝env 与接入件的端点/模型/钥匙一律空（离线＝整席拔线，
    真未配置语义：测试不烧钱，且不再拿真地址敲真端点；照 eye 口径）。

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

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（换根／覆盖根也经它取键）


def _paths_for(root: Path):
    """按根取逻辑句柄：仓根用本件句柄；覆盖根复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return PATHS
    return pathreg.Registry(root, registry_path=PATHS.registry_path)


def _self_rel() -> str:
    """本件相对串：按件级键 seats_src 取（不在代码里另拼 ── 位置串拆拼写）。"""
    return PATHS.rel("seats_src")


POLICY_FILE = PATHS.join("core_law", "seat-policy.toml")

TOOL = "seats"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
OFFLINE_ENV = "SIH_EYE_OFFLINE"
DEFAULT_PROBE_TIMEOUT = 5


class SeatsError(Exception):
    """接入件/派席表不合口径（装载即验失败关闭）／引用未注册——fail-closed。"""


# ==========================================================================
# 一、薄政策装载即验（判据全部从 core_law 键下的 seat-policy 数据件读，代码零闭集字面量）
# ==========================================================================
def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _dig(doc: dict, dotted: str):
    """按点分路径取嵌套表（[段.model."名"] 段名形）；任一级缺即 None。"""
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
    """派席表指纹＝全文哈希＋政策声明的册子前缀（机器派生）。"""
    prefix = str(schema.get("registry_fingerprint_prefix") or "")
    if not prefix:
        raise SeatsError("席位政策缺 [schema].registry_fingerprint_prefix")
    return prefix + sha16(text)


POLICY_SCHEMA_FIELDS = (
    "id", "ruling", "fingerprint_prefix", "registry_fingerprint_prefix", "env_prefix",
    "registry_rel", "keys_rel", "registry_root_env",
    "protocols", "model_file_kind", "loopback_hosts", "roles", "sources", "key_sources",
    "absent_reasons", "probe_results", "legacy_sources", "legacy_env_keys",
    "local_env_prefix", "local_env_style",
    "probe_path", "probe_timeout_seconds", "auth_error_status",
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
    for f in ("protocols", "roles", "sources", "key_sources", "absent_reasons",
              "probe_results", "legacy_env_keys", "auth_error_fields"):
        if not _strlist(schema[f]):
            raise SeatsError(f"席位政策 [schema] {f} 须为非空字符串表")
    if schema["model_file_kind"] not in _strlist(schema["protocols"]):
        raise SeatsError("席位政策 [schema] model_file_kind 须在 protocols 闭集内")
    if not isinstance(schema["auth_error_status"], list) or not schema["auth_error_status"]:
        raise SeatsError("席位政策 [schema] auth_error_status 须为非空表")
    if (not isinstance(schema["legacy_sources"], dict)
            or set(schema["legacy_sources"]) != set(schema["sources"])):
        raise SeatsError("席位政策 [schema] legacy_sources 须为 sources 闭集到老词表的全映射")
    if not (isinstance(schema["probe_timeout_seconds"], int)
            and not isinstance(schema["probe_timeout_seconds"], bool)
            and schema["probe_timeout_seconds"] >= 1):
        raise SeatsError("席位政策 [schema] probe_timeout_seconds 须 ≥1 整数")
    if not (isinstance(schema["probe_path"], str) and schema["probe_path"].startswith("/")):
        raise SeatsError("席位政策 [schema] probe_path 须以 / 起的路径（如 /models）")
    for f in ("registry_rel", "keys_rel", "env_prefix", "registry_root_env",
              "local_env_prefix", "local_env_style"):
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
    endpoint_order = _strlist(resolution.get("endpoint_order"))
    if not endpoint_order:
        raise SeatsError("席位政策 [resolution] endpoint_order 须为非空字符串表")
    source_of = resolution.get("source_of")
    if not isinstance(source_of, dict) or not source_of:
        raise SeatsError("席位政策 [resolution] source_of 缺（端点级→来源名映射）")
    for level in endpoint_order:
        if level not in source_of:
            raise SeatsError(f"席位政策 [resolution] source_of 缺级 {level!r}")
        if source_of[level] not in schema["sources"]:
            raise SeatsError(f"席位政策 [resolution] source_of[{level!r}] 越 sources 闭集")
    key_source_of = resolution.get("key_source_of")
    if not isinstance(key_source_of, dict) or not key_source_of:
        raise SeatsError("席位政策 [resolution] key_source_of 缺（钥匙级→来源名映射）")
    for level in order:
        if level not in key_source_of:
            raise SeatsError(f"席位政策 [resolution] key_source_of 缺级 {level!r}")
        if key_source_of[level] not in schema["key_sources"]:
            raise SeatsError(f"席位政策 [resolution] key_source_of[{level!r}] 越 key_sources 闭集")
    if not (isinstance(resolution.get("absent_source"), str)
            and resolution["absent_source"] in schema["sources"]
            and resolution["absent_source"] in schema["key_sources"]):
        raise SeatsError("席位政策 [resolution] absent_source 须在 sources 与 key_sources 闭集内")
    reason_of = resolution.get("reason_of")
    if not isinstance(reason_of, dict) or not reason_of:
        raise SeatsError("席位政策 [resolution] reason_of 缺（缺席原因映射）")
    for k, v in reason_of.items():
        if v not in schema["absent_reasons"]:
            raise SeatsError(f"席位政策 [resolution] reason_of[{k!r}]={v!r} 越缺席原因闭集")

    # 接入段结构条款（终版批）：分段必键、禁带字段、模型子表、files 声明——缺即拒载。
    segment = doc.get("segment")
    if not isinstance(segment, dict):
        raise SeatsError("席位政策缺 [segment]（接入段结构条款）")
    for f in ("allowed_fields", "model_value_kinds", "files_value_kinds"):
        if not _strlist(segment.get(f)):
            raise SeatsError(f"席位政策 [segment] {f} 须为非空字符串表")
    for f in ("model_field", "files_field"):
        if not (isinstance(segment.get(f), str) and segment[f].strip()):
            raise SeatsError(f"席位政策 [segment] {f} 须为非空字符串")
    required_by = segment.get("required_by_protocol")
    if not isinstance(required_by, dict) or not required_by:
        raise SeatsError("席位政策 [segment] required_by_protocol 缺（分段必键映射）")
    for proto, fields in required_by.items():
        if proto not in _strlist(schema["protocols"]):
            raise SeatsError(f"席位政策 [segment] required_by_protocol 键 {proto!r} 越 protocols 闭集")
        if not _strlist(fields):
            raise SeatsError(f"席位政策 [segment] required_by_protocol[{proto!r}] 须为非空字符串表")
    forbidden_by = segment.get("protocol_forbidden_fields") or {}
    if not isinstance(forbidden_by, dict):
        raise SeatsError("席位政策 [segment] protocol_forbidden_fields 须为表")
    for proto, fields in forbidden_by.items():
        if proto not in _strlist(schema["protocols"]):
            raise SeatsError(f"席位政策 [segment] protocol_forbidden_fields 键 {proto!r} 越 protocols 闭集")
        if not _strlist(fields):
            raise SeatsError(f"席位政策 [segment] protocol_forbidden_fields[{proto!r}] 须为非空字符串表")

    # 派席表结构条款（终版批）：只有一张 KV 映射表；键＝角色；值＝接入引用。
    dispatch = doc.get("dispatch")
    if not isinstance(dispatch, dict):
        raise SeatsError("席位政策缺 [dispatch]（派席表结构条款）")
    for f in ("table", "ref_separator"):
        if not (isinstance(dispatch.get(f), str) and dispatch[f].strip()):
            raise SeatsError(f"席位政策 [dispatch] {f} 须为非空字符串")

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
    doc["_root"] = repo_root(Path(path))          # 政策件所在仓根（bootstrap 判，不数层级）
    return doc


# ==========================================================================
# 二、接入件装载即验（.sih/keys.toml：一段＝一条通道；模型嵌段下；本地件同构）
# ==========================================================================
def _value_kind_ok(value, kinds: list[str]) -> bool:
    """值类型校验（类型闭集读政策：model_value_kinds／files_value_kinds）。"""
    if "string" in kinds and isinstance(value, str):
        return True
    if "number" in kinds and isinstance(value, (int, float)) and not isinstance(value, bool):
        return True
    if "bool" in kinds and isinstance(value, bool):
        return True
    if "table" in kinds and isinstance(value, dict):
        return True
    return False


def _normalize_models(raw, pol: dict, name: str) -> dict:
    """模型子表归一（段的 model 子命名空间）：键＝模型名（可带点，引号键）；值须合规类型。"""
    segment = pol["segment"]
    kinds = _strlist(segment["model_value_kinds"])
    out: dict = {}
    if raw is not None and not isinstance(raw, dict):
        raise SeatsError(f"接入段 [{name}] 的模型子表须为表（键＝模型名，引号键容带点名）")
    for mname, body in (raw or {}).items():
        if not isinstance(mname, str) or not mname.strip():
            raise SeatsError(f"接入段 [{name}] 模型名 {mname!r} 不合写法")
        if not isinstance(body, dict):
            raise SeatsError(f"接入段 [{name}] 模型 {mname!r} 子表须为表")
        row: dict = {}
        for k, v in body.items():
            if not _value_kind_ok(v, kinds):
                raise SeatsError(f"接入段 [{name}] 模型 {mname!r}.{k} 值类型越界"
                                 f"（模型子表开放键集但值须 {kinds}）")
            row[k] = v
        out[mname] = row
    return out


def _normalize_files(raw, pol: dict, name: str) -> dict:
    """files 声明归一（本地件模型件路径）：值可为路径串，或声明 env 名的表。"""
    segment = pol["segment"]
    kinds = _strlist(segment["files_value_kinds"])
    out: dict = {}
    if raw is not None and not isinstance(raw, dict):
        raise SeatsError(f"接入段 [{name}].files 须为表（键＝模型件键）")
    for key, value in (raw or {}).items():
        if not isinstance(key, str) or not key.strip():
            raise SeatsError(f"接入段 [{name}].files 键 {key!r} 不合写法")
        if isinstance(value, str):
            if not value.strip():
                raise SeatsError(f"接入段 [{name}].files.{key} 须为非空路径"
                                 f"（或声明 env 名的表）")
            out[key] = {"path": value.strip(), "env": ""}
        elif isinstance(value, dict):
            env = value.get("env", "")
            path = value.get("path", "")
            if not isinstance(env, str) or not env.strip():
                raise SeatsError(f"接入段 [{name}].files.{key} 表须声明 env 名")
            if not isinstance(path, str):
                raise SeatsError(f"接入段 [{name}].files.{key}.path 须为字符串")
            out[key] = {"path": path.strip(), "env": env.strip()}
        else:
            raise SeatsError(f"接入段 [{name}].files.{key} 值形态越界（只许 {kinds}）")
    return out


def validate_access(doc: dict, path: Path, pol: dict) -> dict:
    """接入件装载即验（失败关闭）：一段＝一条通道；分段必键缺一＝拒载；protocol 越闭集＝拒；
    模型子表嵌段下（开放键集·值类型校验）；files 本地件声明。返回归一段表。"""
    schema = pol["schema"]
    segment = pol["segment"]
    protocols = _strlist(schema["protocols"])
    required_by = segment["required_by_protocol"]
    forbidden_by = segment.get("protocol_forbidden_fields") or {}
    allowed = _strlist(segment["allowed_fields"])
    model_field = str(segment["model_field"]).strip()
    files_field = str(segment["files_field"]).strip()
    legacy_env_keys = _strlist(schema["legacy_env_keys"])
    segments: dict = {}
    for name, body in doc.items():
        if not isinstance(body, dict):
            raise SeatsError(f"接入件段 [{name}] 须为表（一段＝一条通道）")
        if not NAME_RE.match(name):
            raise SeatsError(f"接入件段名 {name!r} 不合写法（连字符小写，照裁定 slug 同款）")
        for k in body:
            if k not in allowed:
                raise SeatsError(f"接入件段 [{name}] 键 {k!r} 越形（只许 {allowed}）")
        protocol = str(body.get("protocol", "") or "")
        if protocol not in protocols:
            raise SeatsError(f"接入件段 [{name}].protocol={protocol!r} 越协议闭集 {protocols}")
        for k in _strlist(required_by.get(protocol, [])):
            if k not in body:
                raise SeatsError(f"接入件段 [{name}] 缺 {k}（{protocol} 段必键齐——缺即拒载）")
        for k in _strlist(forbidden_by.get(protocol, [])):
            if k in body:
                raise SeatsError(f"接入件段 [{name}] 带 {k!r} 即拒（{protocol} 段禁带——kind 混装）")
        vendor = body.get("vendor", "")
        if not isinstance(vendor, str) or not vendor.strip():
            raise SeatsError(f"接入件段 [{name}].vendor 为空（厂家是接入身份的一半）")
        base = body.get("base_url", "")
        if not isinstance(base, str):
            raise SeatsError(f"接入件段 [{name}].base_url 须为字符串")
        base = base.strip().rstrip("/")
        if base and not (base.startswith("http://") or base.startswith("https://")):
            raise SeatsError(f"接入件段 [{name}].base_url 非空时须 http(s) 端点，收到 {base!r}")
        api_key = body.get("api_key", "")
        if not isinstance(api_key, str):
            raise SeatsError(f"接入件段 [{name}].api_key 须为字符串")
        default_model = body.get("default_model", "")
        if not isinstance(default_model, str):
            raise SeatsError(f"接入件段 [{name}].default_model 须为字符串")
        auth_env = body.get("auth_env", "")
        if not isinstance(auth_env, str):
            raise SeatsError(f"接入件段 [{name}].auth_env 须为字符串")
        legacy_env = body.get("legacy_env", {}) or {}
        if not isinstance(legacy_env, dict):
            raise SeatsError(f"接入件段 [{name}].legacy_env 须为表")
        for k, v in legacy_env.items():
            if k not in legacy_env_keys:
                raise SeatsError(f"接入件段 [{name}].legacy_env 键 {k!r} 越形（只许 {legacy_env_keys}）")
            if not isinstance(v, str) or not v.strip():
                raise SeatsError(f"接入件段 [{name}].legacy_env.{k} 须为非空环境变量名")
        segments[name] = {
            "vendor": vendor.strip(),
            "protocol": protocol,
            "base_url": base,
            "api_key": api_key.strip(),
            "default_model": default_model.strip(),
            "model": _normalize_models(body.get(model_field), pol, name),
            "files": _normalize_files(body.get(files_field), pol, name) if files_field in body else {},
            "auth_env": auth_env.strip(),
            "legacy_env": {k: v.strip() for k, v in legacy_env.items()},
        }
    return segments


def load_access(*, policy: dict | None = None, root: Path | None = None) -> dict:
    """装载接入件（.sih/keys.toml）：一段＝一条通道；装载即验失败关闭；不在场＝无接入段。

    返回 {"segments": {<接入段名>: {...}}, "_present": bool, "_path": Path|None, ...}。
    钥匙值只在内存里过——不进任何输出/日志（secret 卫生照旧）。
    """
    pol = policy if policy is not None else load_policy()
    schema = pol["schema"]
    if root is None:
        env_name = str(schema.get("registry_root_env") or "").strip()
        env_root = str(os.environ.get(env_name, "") or "").strip() if env_name else ""
        root = Path(env_root) if env_root else Path(pol["_root"])
    base = Path(root)
    path = _paths_for(base).resolve_declared(schema["keys_rel"])
    doc: dict = {"segments": {}, "_present": False, "_path": None,
                 "_root": base, "_policy": pol, "schema": schema}
    if not path.is_file():
        return doc
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SeatsError(f"接入件读不了：{path}（{exc}）") from None
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise SeatsError(f"接入件 TOML 解析失败：{path}（{exc}）") from None
    doc["segments"] = validate_access(raw, path, pol)
    doc["_present"] = True
    doc["_path"] = path
    return doc


# ==========================================================================
# 三、派席表装载即验（.sih/seats.toml：只有 [seats] 一张 KV 映射）
# ==========================================================================
def validate_dispatch(doc: dict, path: Path, pol: dict, segments: dict) -> dict:
    """派席表装载即验（失败关闭）：只有 [seats] 一段；键＝角色（闭集）；值＝接入引用；
    引用不在接入件在册＝拒载；旧 [[seat]] 数组形出现＝拒载（格式守卫）。"""
    schema = pol["schema"]
    dispatch = pol["dispatch"]
    roles = _strlist(schema["roles"])
    table_field = str(dispatch["table"]).strip()
    sep = str(dispatch["ref_separator"]).strip()
    retired = str(dispatch.get("retired_shape_field", "") or "").strip()
    if retired and retired in doc:
        raise SeatsError(f"派席表出现旧 [[{retired}]] 数组形（终版批退役——格式守卫："
                         f"只许 [{table_field}] 一张 KV 映射表）")
    for k in doc:
        if k != table_field:
            raise SeatsError(f"派席表顶层键 {k!r} 不合形（只许 [{table_field}] 一张映射表）")
    table = doc.get(table_field)
    if table is None:
        raise SeatsError(f"派席表缺 [{table_field}] 段（角色→接入引用的映射表）")
    if not isinstance(table, dict):
        raise SeatsError(f"派席表段 [{table_field}] 须为表")
    for role, ref in table.items():
        if role not in roles:
            raise SeatsError(f"派席表角色 {role!r} 越闭集 {roles}")
        if not isinstance(ref, str) or not ref.strip():
            raise SeatsError(f"派席表角色 {role!r} 的接入引用须为非空字符串")
        access, found, model = ref.strip().partition(sep)
        access, model = access.strip(), (model.strip() if found else "")
        if not access:
            raise SeatsError(f"派席表角色 {role!r} 的接入引用 {ref!r} 缺接入名")
        if found and not model:
            raise SeatsError(f"派席表角色 {role!r} 的接入引用 {ref!r} 模型名为空")
        seg = segments.get(access)
        if seg is None:
            raise SeatsError(f"派席表角色 {role!r} 引用的接入段 {access!r} 不在接入件在册"
                             f"（接入件落点 {schema['keys_rel']}；在册：{sorted(segments)}）")
        if model:
            if model not in seg["model"]:
                raise SeatsError(f"派席表角色 {role!r} 引用的模型 {model!r} 不在接入段 {access!r}"
                                 f" 的 models 内（在册：{sorted(seg['model'])}）")
        else:
            default = seg["default_model"]
            if not default:
                raise SeatsError(f"派席表角色 {role!r} 裸引用接入段 {access!r}，"
                                 f"但该段无 default_model（裸引用须有缺省模型）")
            if default not in seg["model"]:
                raise SeatsError(f"接入段 {access!r} 的 default_model={default!r} 不在其 models 内"
                                 f"（在册：{sorted(seg['model'])}）")
    return dict(table)


def load_registry(*, policy: dict | None = None, root: Path | None = None) -> dict:
    """装载派席表（.sih/seats.toml）＋接入件（.sih/keys.toml）：两件终版模型。

    接入件随派席表同载：派席引用的接入段须在接入件在册（装载即验，条目不在＝拒载）。
    派席表不在场＝克隆态零席位＝如实缺席（不 fail 整个工具）。
    """
    pol = policy if policy is not None else load_policy()
    schema = pol["schema"]
    if root is None:
        env_name = str(schema.get("registry_root_env") or "").strip()
        env_root = str(os.environ.get(env_name, "") or "").strip() if env_name else ""
        root = Path(env_root) if env_root else Path(pol["_root"])
    base = Path(root)
    access_doc = load_access(policy=pol, root=base)
    segments = access_doc.get("segments") or {}
    registry = _paths_for(base).resolve_declared(schema["registry_rel"])
    doc: dict = {"_dispatch": {}, "_version": "", "_path": None, "_origin": "", "_clone": True,
                 "_policy": pol, "schema": schema, "_root": base,
                 "_access": access_doc, "_segments": segments}
    if registry.is_file():
        try:
            text = registry.read_text(encoding="utf-8")
        except OSError as exc:
            raise SeatsError(f"派席表读不了：{registry}（{exc}）") from None
        try:
            raw = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise SeatsError(f"派席表 TOML 解析失败：{registry}（{exc}）") from None
        doc["_dispatch"] = validate_dispatch(raw, registry, pol, segments)
        doc["_version"] = registry_version(schema, text)
        doc["_path"] = registry
        doc["_origin"] = "sih"
        doc["_clone"] = False
    return doc


def seat_rows(doc: dict) -> list[dict]:
    """派席表行（角色→接入引用；消费面兼容面——克隆态为空表）。"""
    return [{"role": role, "ref": ref} for role, ref in (doc.get("_dispatch") or {}).items()]


# ==========================================================================
# 四、统一解析（角色 → 派席引用 → 接入段 → 合成解析结果）
# ==========================================================================
@dataclass
class SeatResolution:
    """一次解析的结果面（api_key 绝不进 repr/日志——secret 卫生）。"""
    name: str = ""          # 角色名（角色解析面）或接入段名（段解析面）
    access: str = ""        # 接入段名
    protocol: str = ""      # 接入协议
    vendor: str = ""        # 厂家
    model: str = ""         # 模型名
    base_url: str = ""
    api_key: str = ""
    files: dict = field(default_factory=dict)   # 本地件：键→路径
    source: str = ""        # 薄政策 sources 闭集（端点来源）
    key_source: str = ""    # 薄政策 key_sources 闭集（钥匙来源）
    absent_reason: str = ""  # 薄政策 absent_reasons 闭集（空＝在场）

    def key_fingerprint(self) -> str:
        """钥匙指纹＝sha256 前 12 位（不泄值；空钥匙＝空串）。"""
        return hashlib.sha256(self.api_key.encode("utf-8")).hexdigest()[:12] if self.api_key else ""

    def __repr__(self) -> str:
        return (f"SeatResolution(name={self.name!r}, access={self.access!r}, "
                f"protocol={self.protocol!r}, vendor={self.vendor!r}, "
                f"model={self.model!r}, base_url={self.base_url!r}, "
                f"api_key=<redacted fp:{self.key_fingerprint() or '-'}>, "
                f"files={self.files!r}, source={self.source!r}, "
                f"key_source={self.key_source!r}, "
                f"absent_reason={self.absent_reason!r})")


def _offline(env: dict) -> bool:
    return env.get(OFFLINE_ENV) == "1"


def _is_loopback(base_url: str, schema: dict) -> bool:
    """端点是否回环（回环不验钥匙——空钥匙不作缺席；主机闭集读薄政策）。"""
    if not base_url:
        return False
    host = base_url.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0].strip().lower()
    return host in {str(h).strip().lower() for h in schema.get("loopback_hosts") or []}


def _local_env_name(schema: dict, access: str, key: str) -> str:
    """本地件模型件的 env 覆盖名（判据住政策 local_env_prefix＋local_env_style）。

    style=tail：前缀＋段名末段大写＋"_"＋键末段大写（如段 chat-tower／键 tower_onnx
    → SIH_CHAT_TOWER_ONNX）。
    """
    style = str(schema.get("local_env_style") or "")
    if style != "tail":
        raise SeatsError(f"本地件 env 名算法 {style!r} 未立（越政策闭集）")
    prefix = str(schema.get("local_env_prefix") or "")
    seg_tail = access.rsplit("-", 1)[-1].upper()
    key_tail = key.rsplit("_", 1)[-1].upper()
    return f"{prefix}{seg_tail}_{key_tail}"


def _env_values(access: str, seg: dict, d: dict, env: dict, offline: bool) -> tuple[str, str, str]:
    """env 级取值（新名约定 → 接入段 auth_env 钥匙引用 → legacy_env 旧名）：返回 (base, model, key)。

    向后兼容照旧：接入段 legacy_env 旧名继续认；auth_env 是接入段自报的钥匙引用（只存
    变量名，不存值）——env 里认得出就用它。
    """
    if offline:
        return "", "", ""
    schema = d["schema"]
    prefix = schema["env_prefix"]
    uname = access.upper().replace("-", "_")
    base = env.get(f"{prefix}{uname}_BASE_URL", "").rstrip("/")
    model = env.get(f"{prefix}{uname}_MODEL", "").strip()
    key = env.get(f"{prefix}{uname}_API_KEY", "")
    if not key:
        key = env.get(str(seg.get("auth_env", "") or ""), "")     # 接入段自报的钥匙引用
    le = seg.get("legacy_env") or {}
    if le:
        if not base and "base_url" in le:
            base = env.get(le["base_url"], "").rstrip("/")
        if not model and "model" in le:
            model = env.get(le["model"], "").strip()
        if not key and "api_key" in le:
            key = env.get(le["api_key"], "")
    return base, model, key


def dispatch_ref(doc: dict, role: str) -> str:
    """角色→接入引用（派席表）；角色未派＝如实拒（合法态：探活/解析报未派）。"""
    table = doc.get("_dispatch") or {}
    if role not in table:
        raise SeatsError(f"角色 {role!r} 未派席（派席表 {doc.get('_path')}；在派：{sorted(table)}）")
    return str(table[role])


def split_ref(doc: dict, ref: str) -> tuple[str, str]:
    """接入引用 → (接入段名, 模型名)（模型名可空＝用该段缺省模型）。"""
    sep = str(doc["_policy"]["dispatch"]["ref_separator"]).strip()
    access, found, model = str(ref).strip().partition(sep)
    return access.strip(), (model.strip() if found else "")


def _resolve_segment(d: dict, access: str, model_name: str, env: dict, label: str,
                     need_model: bool) -> SeatResolution:
    """接入段解析（角色面与段面共用）：两级 env → 接入件；缺席如实记 absent_reason。"""
    seg = (d.get("_segments") or {}).get(access)
    if seg is None:
        raise SeatsError(f"接入段 {access!r} 不在接入件在册")
    schema = d["schema"]
    resolution = d["_policy"]["resolution"]
    reasons = resolution["reason_of"]
    res = SeatResolution(name=label, access=access, protocol=seg["protocol"],
                         vendor=seg["vendor"], model=model_name)
    if seg["protocol"] == schema["model_file_kind"]:
        # 本地件：files 逐键 env → 段声明；模型件不在场＝如实缺席
        from_env = True
        missing: list[str] = []
        for key, decl in (seg["files"] or {}).items():
            env_name = decl.get("env") or _local_env_name(schema, access, key)
            value = "" if _offline(env) else env.get(env_name, "").strip()
            if not value:
                value = decl.get("path", "")
                from_env = False
            res.files[key] = value
            if not value or not (d["_root"] / value).is_file():
                missing.append(key)
        if missing:
            res.source = resolution["absent_source"]
            res.key_source = resolution["absent_source"]
            res.absent_reason = reasons["no_model_file"]
        else:
            res.source = (resolution["source_of"]["env"] if from_env
                          else resolution["source_of"]["access"])
            res.key_source = resolution["absent_source"]      # 本地件不涉钥匙（本地模型件）
            res.absent_reason = ""
        return res
    offline = _offline(env)
    env_base, env_model, env_key = _env_values(access, seg, d, env, offline)
    # 隔离开关＝整席拔线（CHAT-1，2026-12-02）：接入级端点/模型/钥匙三值一起空。
    # 旧行为只清钥匙——端点留着＝离线考试仍拿着真地址去敲真端点（401 收场），
    # 缺席理由报「钥匙未配置」而非「端点未配置」，兜底考题听不到真未配置语义。
    # 本地模型件路径不受此分支管（本地件不涉端点，见上段 local 分支·行为照旧）。
    acc_base = "" if offline else seg["base_url"]
    acc_model = "" if offline else model_name
    acc_key = "" if offline else seg["api_key"]
    base, model = "", ""
    ep_source = resolution["absent_source"]
    for level in resolution["endpoint_order"]:
        if level == "env":
            b, m = env_base, env_model
        elif level == "access":
            b, m = acc_base, acc_model
        else:
            raise SeatsError(f"端点解析序含未知级 {level!r}（越薄政策闭集）")
        if b and (m or not need_model):
            base, model, ep_source = b, (m or acc_model), resolution["source_of"][level]
            break
    key, key_source = "", resolution["absent_source"]
    for level in resolution["order"]:
        if level == "env":
            k = env_key
        elif level == "access":
            k = acc_key
        else:
            raise SeatsError(f"钥匙解析序含未知级 {level!r}（越薄政策闭集）")
        if k:
            key, key_source = k, resolution["key_source_of"][level]
            break
    res.base_url, res.model, res.api_key = base, model, key
    res.key_source = key_source
    if base and model:
        res.source = ep_source
        res.absent_reason = ""
        if not key and not _is_loopback(base, schema):
            res.absent_reason = reasons["no_key"]   # 端点在场钥匙缺席＝如实（探活/点名面可见）
    else:
        res.source = resolution["absent_source"]
        res.absent_reason = (reasons["no_model"] if (base or env_base or acc_base)
                             else reasons["no_endpoint"])
    return res


def resolve(ref: str, *, env: dict | None = None, doc: dict | None = None) -> SeatResolution:
    """按派席引用解析（消费面兼容面）："接入名"或"接入名/模型名"→接入段（＋模型）→合成结果。

    缺席如实记 absent_reason（不静默）；引用不在接入件在册＝如实拒（fail-closed）。
    """
    d = doc if doc is not None else load_registry()
    env = dict(os.environ) if env is None else dict(env)
    access, model_name = split_ref(d, ref)
    if not model_name:
        seg = (d.get("_segments") or {}).get(access) or {}
        model_name = str(seg.get("default_model", "") or "")
    return _resolve_segment(d, access, model_name, env, str(ref), True)


def resolve_role(role: str, *, env: dict | None = None, doc: dict | None = None) -> SeatResolution:
    """角色解析（探活/读数面）：角色→派席引用→合成（席面带角色名；角色未派＝如实拒）。"""
    d = doc if doc is not None else load_registry()
    env = dict(os.environ) if env is None else dict(env)
    ref = dispatch_ref(d, role)
    access, model_name = split_ref(d, ref)
    if not model_name:
        seg = (d.get("_segments") or {}).get(access) or {}
        model_name = str(seg.get("default_model", "") or "")
    return _resolve_segment(d, access, model_name, env, role, True)


def resolve_access(access: str, *, model: str = "", env: dict | None = None,
                   doc: dict | None = None) -> SeatResolution:
    """接入段解析（探活面）：段→（可选模型）→合成；段无人引用也可解析（探活面独立存在）。"""
    d = doc if doc is not None else load_registry()
    env = dict(os.environ) if env is None else dict(env)
    seg = (d.get("_segments") or {}).get(access)
    if seg is None:
        raise SeatsError(f"接入段 {access!r} 不在接入件在册")
    model_name = model or str(seg.get("default_model", "") or "")
    return _resolve_segment(d, access, model_name, env, access, False)


def default_seat(role: str, doc: dict | None = None) -> str:
    """角色缺省席＝该角色在派席表里的接入引用（终版：席位身份＝角色，派席＝接入引用）。

    未派的角色＝如实拒（合法态；消费面零席位字面量）。
    """
    d = doc if doc is not None else load_registry()
    return dispatch_ref(d, role)


def legacy_source(source: str, doc: dict | None = None) -> str:
    """新 source 闭集 → 老录音面 endpoint_source 词表（兼容映射，判据住薄政策）。"""
    d = doc if doc is not None else load_registry()
    m = d["schema"]["legacy_sources"]
    if source not in m:
        raise SeatsError(f"source={source!r} 越闭集 {list(m)}")
    return m[source]


# ==========================================================================
# 五、探活（openai：GET /models；本地件：查模型件在不在；结果闭集住薄政策）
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
    """逐接入段真探活：返回 {"access", "result", "detail"}——result 越闭集在装载即验面拦。"""
    d = doc if doc is not None else load_registry()
    schema = d["schema"]
    results = d["_policy"]["probe"]["results"]
    reasons = d["_policy"]["resolution"]["reason_of"]
    out = {"access": res.access, "result": "", "detail": ""}
    if res.absent_reason:
        out["result"], out["detail"] = results["unconfigured"], res.absent_reason
        return out
    if res.protocol == schema["model_file_kind"]:
        missing = [k for k, v in res.files.items()
                   if not v or not (d["_root"] / v).is_file()]
        if missing:
            out["result"] = results["unconfigured"]
            out["detail"] = f"{reasons['no_model_file']}：{','.join(missing)}"
        else:
            out["result"] = results["alive"]
            out["detail"] = f"模型件 {len(res.files)} 件在场（真装载在桥件）"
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
# 六、CLI 面（list＝接入段+模型+派席总览；probe＝逐段探活+逐角色读数；绝不打印钥匙值）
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
    segments = d.get("_segments") or {}
    dispatch = d.get("_dispatch") or {}
    if d.get("_clone"):
        print(f"派席表缺席（{schema['registry_rel']} 不在场）"
              f"——克隆态：零席位＝如实缺席（原因：{reasons['no_endpoint']}）")
        return emit("ok", {"version": "", "segments": len(segments), "dispatch": 0,
                           "absent": [], "clone": True,
                           "absent_reason": reasons["no_endpoint"]}, 0)
    print(f"接入件 {d['_access'].get('_path')}（在场：{'是' if d['_access'].get('_present') else '否'}）")
    print("".join(_pad(h, w) for h, w in
                  (("接入段", 16), ("厂家", 14), ("协议", 18), ("默认模型", 18), ("模型", 30),
                   ("端点源", 12), ("钥匙源", 12), ("缺席原因", 12))))
    absent = []
    for name in segments:
        res = resolve_access(name, doc=d)
        models = ",".join(sorted((segments[name].get("model") or {}).keys())) or "-"
        fp = res.key_fingerprint()
        line = "".join(_pad(c, w) for c, w in
                       ((name, 16), (segments[name]["vendor"], 14),
                        (segments[name]["protocol"], 18),
                        (segments[name]["default_model"] or "-", 18), (models, 30),
                        (res.source, 12), (res.key_source, 12), (res.absent_reason or "-", 12)))
        print(line + (f"（钥匙指纹 {fp}）" if fp else ""))
        if res.absent_reason:
            absent.append(f"{name}:{res.absent_reason}")
    print(f"派席表 {d['_path']}（指纹 {d['_version']}）")
    print("".join(_pad(h, w) for h, w in (("角色", 20), ("接入引用", 44))))
    for role, ref in dispatch.items():
        print(_pad(role, 20) + ref)
    return emit("ok", {"version": d["_version"], "segments": len(segments),
                       "dispatch": len(dispatch), "absent": absent}, 0)


def cmd_probe(argv: list[str], doc: dict | None = None) -> int:
    only = None
    if len(argv) == 2 and argv[0] == "--access":
        only = argv[1]
    elif argv:
        return emit("usage", "probe [--access <接入段名>]", 2)
    d = doc if doc is not None else load_registry()
    segments = d.get("_segments") or {}
    results: dict[str, str] = {}
    details: dict[str, str] = {}
    for name in segments:
        if only is not None and name != only:
            continue
        res = resolve_access(name, doc=d)
        p = probe(res, doc=d)
        results[name] = p["result"]
        details[name] = p["detail"]
        print(f"{_pad(name, 16)}{_pad(p['result'], 10)}{p['detail']}")
    if only is not None and only not in results:
        return emit("reject", f"未注册接入段：{only!r}", 2)
    print("—— 逐角色解析读数 ——")
    for role, ref in (d.get("_dispatch") or {}).items():
        try:
            r = resolve_role(role, doc=d)
        except SeatsError as exc:
            print(f"{_pad(role, 16)}未派：{exc}")
            continue
        print("".join(_pad(c, w) for c, w in
                       ((role, 16), (r.access + ("/" + r.model if r.model else ""), 28),
                        (r.source, 12), (r.key_source, 12), (r.absent_reason or "-", 12))))
    return emit("ok", {"probed": len(results), "results": results, "detail": details}, 0)


def selftest() -> int:
    import io
    import tempfile
    from contextlib import redirect_stdout

    results: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    def rec_try(name: str, fn) -> None:
        """考题自身崩＝红（记原因，不炸整轮自检）。"""
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001 — 崩了也是红，记原因
            ok, detail = False, f"{exc.__class__.__name__}: {exc}"
        rec(name, bool(ok), str(detail))

    # ———————————————————— 接入件格式终版批（2026-11-11）考题 ————————————————————
    # 考题先写后码（铁律五）：本批新考题在执法面落地前必红（闸可杀，不自证）。
    # 形状（终版）：.sih/keys.toml＝接入件，一段＝一条通道，模型嵌在段的 model 子表下
    #   （带点模型名用引号键）；本地件＝同构接入段（protocol=local-runner，files 声明模型件）；
    #   .sih/seats.toml＝派席表，只有 [seats] 一张 KV 映射：角色→"接入名"或"接入名/模型名"。
    FIXTURE_ACCESS = """# 夹具接入件（合成件：一条＝一条通道；厂家/协议/端点/模型/钥匙＋模型子表；端点皆假域名）
[fx-cloud]
vendor        = "FxCloud"
protocol      = "openai-compatible"
base_url      = "https://cloud.example/v1"
api_key       = "k-cloud-secret"
default_model = "fx.cloud-v1"

[fx-cloud.model."fx.cloud-v1"]
note = "主力拆解"

[fx-cloud.model."fx.cloud-v2"]
note = "备用"

[fx-inline]
vendor        = "FxInline"
protocol      = "openai-compatible"
base_url      = "https://inline.example/v1"
api_key       = "k-inline-secret"
default_model = "fx-inline-model"

[fx-inline.model."fx-inline-model"]
note = "内联"

[fx-local]
vendor        = "FxLocal"
protocol      = "local-runner"
files         = { tower_onnx = "fx-tower-weights", tower_tok = "fx-tower-vocab" }
default_model = "fx-local-model"

[fx-local.model."fx-local-model"]
note = "本地件"
"""

    FIXTURE_SEATS = """# 夹具派席表（纯映射表：角色→接入名 或 接入名/模型名；无 [[seat]] 数组形）
[seats]
chat-decomposer = "fx-cloud/fx.cloud-v1"
chat-router     = "fx-cloud"
chat-answerer   = "fx-cloud/fx.cloud-v2"
chat-worker     = "fx-inline"
eye-llm         = "fx-cloud/fx.cloud-v1"
engine          = "fx-local"
"""

    def _fx_root(td: str, seats_text: str = FIXTURE_SEATS,
                 access_text: str | None = FIXTURE_ACCESS) -> Path:
        """造夹具两面：.sih/seats.toml（派席表）＋可选 .sih/keys.toml（接入件）。"""
        p = Path(td) / ".sih"
        p.mkdir(parents=True, exist_ok=True)
        (p / "seats.toml").write_text(seats_text, encoding="utf-8")
        if access_text is not None:
            (p / "keys.toml").write_text(access_text, encoding="utf-8")
        return Path(td)

    # ① 负例：接入段缺必键＝拒载（按 protocol 各有必键）
    def _segment_missing_key_rejected() -> tuple[bool, str]:
        cases = {
            "openai 缺 vendor": FIXTURE_ACCESS.replace('vendor        = "FxCloud"\n', "", 1),
            "openai 缺 protocol": FIXTURE_ACCESS.replace('protocol      = "openai-compatible"\n', "", 1),
            "openai 缺 base_url": FIXTURE_ACCESS.replace('base_url      = "https://cloud.example/v1"\n', "", 1),
            "openai 缺 api_key": FIXTURE_ACCESS.replace('api_key       = "k-cloud-secret"\n', "", 1),
            "本地件缺 files": FIXTURE_ACCESS.replace(
                'files         = { tower_onnx = "fx-tower-weights", tower_tok = "fx-tower-vocab" }\n', "", 1),
        }
        for label, text in cases.items():
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, FIXTURE_SEATS, text)
                try:
                    load_access(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例①·接入段缺必键装载必拒（openai 四键／本地件三键）", _segment_missing_key_rejected)

    # ② 正例：带点模型名（引号键）装载过＋派席引用命中
    def _dotted_model_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            segs = (doc.get("_access") or {}).get("segments") or {}
            entry = ((segs.get("fx-cloud") or {}).get("model") or {}).get("fx.cloud-v1") or {}
            r = resolve_role("chat-decomposer", env={}, doc=doc)
            ok = (bool(entry) and entry.get("note") == "主力拆解"
                  and r.access == "fx-cloud" and r.model == "fx.cloud-v1"
                  and r.vendor == "FxCloud" and r.protocol == "openai-compatible"
                  and r.base_url == "https://cloud.example/v1" and r.api_key == "k-cloud-secret"
                  and r.source == "access-file" and r.key_source == "access-file"
                  and not r.absent_reason)
            return ok, f"entry={sorted(entry)} access={getattr(r, 'access', '')} model={getattr(r, 'model', '')}"
    rec_try("正例·带点模型名（引号键）装载过且派席引用命中该模型", _dotted_model_ok)

    # ③ 负例：引用不存在＝拒载（接入名不在／模型名不在该段 models）
    def _unknown_ref_rejected() -> tuple[bool, str]:
        cases = {
            "接入名不存在": FIXTURE_SEATS.replace('chat-worker     = "fx-inline"',
                                                  'chat-worker     = "fx-ghost"'),
            "模型名不存在": FIXTURE_SEATS.replace('chat-decomposer = "fx-cloud/fx.cloud-v1"',
                                                  'chat-decomposer = "fx-cloud/fx.ghost-model"'),
            "模型名不在该段": FIXTURE_SEATS.replace('chat-worker     = "fx-inline"',
                                                    'chat-worker     = "fx-inline/fx.cloud-v1"'),
        }
        for label, text in cases.items():
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, text)
                try:
                    load_registry(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例②·派席引用不存在的接入名/模型名装载必拒", _unknown_ref_rejected)

    # ④ 负例：段无 default_model 而派席裸引用＝拒载
    def _no_default_rejected() -> tuple[bool, str]:
        access_text = "\n".join(l for l in FIXTURE_ACCESS.splitlines()
                                 if not l.startswith("default_model"))
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_SEATS, access_text)
            try:
                load_registry(root=Path(td))
                return False, "无缺省裸引用未拒"
            except SeatsError:
                return True, ""
    rec_try("负例③·接入段无 default_model 而派席裸引用装载必拒", _no_default_rejected)

    # ⑤ 负例：旧 [[seat]] 数组形＝拒载（格式守卫）
    def _old_shape_rejected() -> tuple[bool, str]:
        old = """[[seat]]
name = "fx-go"
kind = "openai-compatible"
access = "fx-cloud"
roles = ["chat-decomposer"]
enabled = true
"""
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, old)
            try:
                load_registry(root=Path(td))
                return False, "旧 [[seat]] 数组形未拒"
            except SeatsError:
                return True, ""
    rec_try("负例④·旧 [[seat]] 数组形装载必拒（格式守卫）", _old_shape_rejected)

    # ⑥ 负例：角色越集＝拒载
    def _role_closed_rejected() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_SEATS.replace('engine          = "fx-local"',
                                               'oracle          = "fx-local"'))
            try:
                load_registry(root=Path(td))
                return False, "角色越集未拒"
            except SeatsError:
                return True, ""
    rec_try("负例⑤·派席表角色越闭集装载必拒", _role_closed_rejected)

    # ⑦ 负例：派席表只有 [seats] 一段（多顶层键／非表值＝拒）
    def _dispatch_shape_rejected() -> tuple[bool, str]:
        cases = {
            "多顶层键": FIXTURE_SEATS + '\n[extra]\nfoo = "bar"\n',
            "值非字符串": FIXTURE_SEATS.replace('chat-worker     = "fx-inline"',
                                                'chat-worker     = 42'),
        }
        for label, text in cases.items():
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, text)
                try:
                    load_registry(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例·派席表非单段/值非字符串装载必拒", _dispatch_shape_rejected)

    # ⑧ 派席表装载即验过＋指纹＋角色可解
    def _dispatch_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            prefix = load_policy()["schema"]["registry_fingerprint_prefix"]
            rows = seat_rows(doc)
            ok = (doc["_version"].startswith(prefix)
                  and [r["role"] for r in rows] == ["chat-decomposer", "chat-router",
                                                    "chat-answerer", "chat-worker",
                                                    "eye-llm", "engine"]
                  and default_seat("chat-decomposer", doc=doc) == "fx-cloud/fx.cloud-v1")
            return ok, f"rows={len(rows)}"
    rec_try("派席表·[seats] 单段映射装载即验过（角色→接入引用）", _dispatch_ok)

    # ⑨ 角色未派＝合法态（该角色未派，如实拒，不崩工具）
    def _role_undispatched_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            try:
                resolve_role("roundtable", env={}, doc=doc)
                return False, "未派角色未拒"
            except SeatsError:
                pass
            try:
                default_seat("roundtable", doc=doc)
                return False, "未派角色缺省席未拒"
            except SeatsError:
                return True, ""
    rec_try("缺席·角色未派＝合法态（如实拒；探活/解析报未派，不崩）", _role_undispatched_ok)

    # ⑩ 接入段允许无人引用（探活面独立存在）
    def _unreferenced_segment_ok() -> tuple[bool, str]:
        access_text = FIXTURE_ACCESS + """
[fx-solo]
vendor        = "FxSolo"
protocol      = "openai-compatible"
base_url      = "https://solo.example/v1"
api_key       = "k-solo-secret"
default_model = "fx-solo-model"

[fx-solo.model."fx-solo-model"]
note = "没人引用"
"""
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_SEATS, access_text)
            doc = load_registry(root=Path(td))
            segs = (doc.get("_access") or {}).get("segments") or {}
            ok = "fx-solo" in segs
            return ok, f"segments={sorted(segs)}"
    rec_try("接入件·允许无人引用的接入段（探活面独立存在）", _unreferenced_segment_ok)

    # ⑪ env 覆盖：新名约定（段名）压过接入件
    def _env_over_segment() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            prefix = load_policy()["schema"]["env_prefix"]
            env = {f"{prefix}FX_CLOUD_BASE_URL": "https://env.example/v1",
                   f"{prefix}FX_CLOUD_MODEL": "env-model",
                   f"{prefix}FX_CLOUD_API_KEY": "k-env-secret"}
            r = resolve_role("chat-router", env=env, doc=doc)
            ok = (r.base_url == "https://env.example/v1" and r.model == "env-model"
                  and r.api_key == "k-env-secret" and r.source == "env"
                  and r.key_source == "env")
            return ok, f"source={r.source} key_source={r.key_source}"
    rec_try("解析·env（新名约定）压过接入件（source=env，key_source=env）", _env_over_segment)

    # ⑫ auth_env／legacy_env 声明挂在接入段，照旧认
    def _auth_env_hit() -> tuple[bool, str]:
        access_text = FIXTURE_ACCESS.replace(
            'api_key       = "k-cloud-secret"',
            'api_key       = ""\nauth_env       = "FX_CLOUD_KEY"\n'
            'legacy_env    = { base_url = "FX_LEGACY_BASE_URL", model = "FX_LEGACY_MODEL",'
            ' api_key = "FX_LEGACY_API_KEY" }')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_SEATS, access_text)
            doc = load_registry(root=Path(td))
            r = resolve_role("chat-router", env={"FX_CLOUD_KEY": "k-authenv-secret"}, doc=doc)
            ok = (r.api_key == "k-authenv-secret" and r.key_source == "env"
                  and r.base_url == "https://cloud.example/v1" and r.source == "access-file")
            if not ok:
                return ok, f"key_source={r.key_source} source={r.source}"
            r2 = resolve_role("chat-router", env={"FX_LEGACY_BASE_URL": "https://legacyenv.example/v1",
                                              "FX_LEGACY_MODEL": "legacyenv-model",
                                              "FX_LEGACY_API_KEY": "k-legacyenv-secret"}, doc=doc)
            ok2 = (r2.source == "env" and r2.base_url == "https://legacyenv.example/v1"
                   and r2.model == "legacyenv-model" and r2.key_source == "env")
            return ok2, f"source={r2.source} key_source={r2.key_source}"
    rec_try("解析·接入段 auth_env／legacy_env 照旧认（env 级命中）", _auth_env_hit)

    # ⑬ 端点面整级回落：env 缺一半时不与接入件混源
    def _no_mixing() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            prefix = load_policy()["schema"]["env_prefix"]
            env = {f"{prefix}FX_INLINE_BASE_URL": "https://env.example/v1"}
            r = resolve_role("chat-worker", env=env, doc=doc)
            ok = (r.source == "access-file" and r.base_url == "https://inline.example/v1"
                  and r.model == "fx-inline-model")
            return ok, f"source={r.source} base={r.base_url} model={r.model}"
    rec_try("解析·端点面整级回落（env 缺一半时不与接入件混源）", _no_mixing)

    # ⑭ 负例：空钥匙非回环端点＝结构合法但如实「钥匙未配置」
    def _empty_key_non_loopback() -> tuple[bool, str]:
        access_text = FIXTURE_ACCESS.replace('api_key       = "k-cloud-secret"',
                                              'api_key       = ""')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_SEATS, access_text)
            doc = load_registry(root=Path(td))          # 结构合法＝装载过
            r = resolve_role("chat-router", env={}, doc=doc)
            p = probe(r, transport=lambda u, h, t: (200, '{"data": []}'), doc=doc)
            ok = (not r.api_key and r.key_source == "absent"
                  and r.absent_reason == "钥匙未配置"
                  and p["result"] == "未配置" and "钥匙未配置" in p["detail"])
            return ok, f"reason={r.absent_reason} probe={p['result']}／{p['detail']}"
    rec_try("负例·空钥匙非回环端点＝结构合法但探活报「钥匙未配置」（如实缺席）",
            _empty_key_non_loopback)

    # ⑮ 回环端点空钥匙：结构合法且不记缺席（回环不验钥匙）——探活真跑
    def _loopback_empty_key_ok() -> tuple[bool, str]:
        access_text = FIXTURE_ACCESS.replace(
            'base_url      = "https://cloud.example/v1"',
            'base_url      = "http://127.0.0.1:8220/v1"').replace(
            'api_key       = "k-cloud-secret"', 'api_key       = ""')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_SEATS, access_text)
            doc = load_registry(root=Path(td))
            r = resolve_role("chat-router", env={}, doc=doc)
            p = probe(r, transport=lambda u, h, t: (200, '{"data": []}'), doc=doc)
            ok = (not r.api_key and not r.absent_reason and p["result"] == "alive")
            return ok, f"reason={r.absent_reason or '-'} probe={p['result']}"
    rec_try("合法·回环端点空钥匙装载过且探活真跑（alive：回环不验钥匙）",
            _loopback_empty_key_ok)

    # ⑯ 接入段端点空串＝如实「端点未配置」
    def _no_endpoint() -> tuple[bool, str]:
        access_text = FIXTURE_ACCESS.replace(
            'base_url      = "https://inline.example/v1"', 'base_url      = ""')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_SEATS, access_text)
            doc = load_registry(root=Path(td))
            r = resolve_role("chat-worker", env={}, doc=doc)
            ok = (r.source == "absent" and r.absent_reason == "端点未配置" and not r.base_url)
            return ok, f"source={r.source} reason={r.absent_reason}"
    rec_try("缺席·接入段端点空串如实报「端点未配置」（source=absent，不静默）", _no_endpoint)

    # ⑰ 本地件：files 声明的路径不在场＝如实「模型件不在场」
    def _local_files_absent() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            r = resolve_role("engine", env={}, doc=doc)
            ok = (r.protocol == "local-runner" and r.absent_reason == "模型件不在场"
                  and r.source == "absent" and r.files)
            return ok, f"reason={r.absent_reason} source={r.source} files={r.files}"
    rec_try("缺席·本地件模型件不在场如实报「模型件不在场」", _local_files_absent)

    # ⑱ 词表新两级
    def _vocab_ok() -> tuple[bool, str]:
        pol = load_policy()
        sch = pol["schema"]
        res = pol["resolution"]
        ok = (sch["sources"] == ["env", "access-file", "absent"]
              and sch["key_sources"] == ["env", "access-file", "absent"]
              and res["order"] == ["env", "access"]
              and res["endpoint_order"] == ["env", "access"]
              and "sih-file" not in sch["sources"] and "keys-file" not in sch["key_sources"]
              and "legacy-law" not in sch["sources"])
        return ok, f"sources={sch['sources']} key_sources={sch['key_sources']}"
    rec_try("词表·source/key_source 新两级（env/access-file/absent；旧词已退）", _vocab_ok)

    # ⑲ 兼容：source 老词表映射（access-file→sih-file 录音兼容）
    def _legacy_map_ok() -> tuple[bool, str]:
        doc = load_registry()
        ok = (legacy_source("env", doc=doc) == "runtime-env"
              and legacy_source("access-file", doc=doc) == "sih-file"
              and legacy_source("absent", doc=doc) == "unconfigured")
        if not ok:
            return False, "老词表映射不齐"
        for retired in ("sih-file", "keys-file", "legacy-law", "policy-default", "local-file"):
            try:
                legacy_source(retired, doc=doc)
                return False, f"旧 source 值 {retired} 仍认（闭集未收窄）"
            except SeatsError:
                pass
        return True, ""
    rec_try("兼容·source 老词表映射（access-file→sih-file 录音兼容；旧值已退）", _legacy_map_ok)

    # ⑳ 隔离开关：env 与接入段的端点＋钥匙一律空（离线＝整席拔线·真未配置语义；
    #     原考题只断钥匙——端点留着＝离线仍拿真地址敲真端点，缺席理由说错）
    def _offline_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            r = resolve_role("chat-router", env={OFFLINE_ENV: "1"}, doc=doc)
            ok = (r.source == "absent" and not r.base_url and not r.model
                  and not r.api_key and r.key_source == "absent"
                  and r.absent_reason == "端点未配置")
            if not ok:
                return ok, (f"source={r.source} base={r.base_url!r} model={r.model!r} "
                            f"key_source={r.key_source} reason={r.absent_reason}")
            # 防修过头：不离线时接入级三值照旧有值（端点/模型/钥匙各归各源）
            r2 = resolve_role("chat-router", env={}, doc=doc)
            ok2 = (r2.source == "access-file" and r2.base_url == "https://cloud.example/v1"
                   and r2.model == "fx.cloud-v1" and r2.api_key == "k-cloud-secret"
                   and r2.key_source == "access-file" and not r2.absent_reason)
            return ok2, ("" if ok2 else
                         f"在线面被误清：source={r2.source} base={r2.base_url!r} "
                         f"model={r2.model!r} key_source={r2.key_source} "
                         f"reason={r2.absent_reason}")
    rec_try("缺席·隔离开关 SIH_EYE_OFFLINE=1 时 env 与接入段端点＋钥匙一律空（离线＝整席拔线）",
            _offline_ok)

    # ㉑ 卫生：接入段的钥匙值不进 repr/输出（只有指纹）
    def _hygiene() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
            doc = load_registry(root=Path(td))
            leak = False
            for row in seat_rows(doc):
                r = resolve_role(row["role"], env={}, doc=doc)
                leak = leak or ("k-cloud-secret" in repr(r))
                pv = probe(r, doc=doc,
                           transport=(lambda u, h, t: (200, '{"data": []}'))
                           if r.protocol == "openai-compatible" and not r.absent_reason else None)
                leak = leak or ("k-cloud-secret" in json.dumps(pv, ensure_ascii=False))
            buf = io.StringIO()
            with redirect_stdout(buf):
                cmd_list(doc=doc)
            leak = leak or ("k-cloud-secret" in buf.getvalue())
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                cmd_probe(["--access", "fx-local"], doc=doc)   # 本地件：不打真端点
            leak = leak or ("k-cloud-secret" in buf2.getvalue())
            return (not leak), ("泄露" if leak else "")
    rec_try("卫生·接入段钥匙值不进 repr/探活/list/probe 面（只有指纹）", _hygiene)

    # ㉒ 政策装载即验过（指纹前缀 sp:＋闭集＋解析序＋两件职责）
    def _policy_ok() -> tuple[bool, str]:
        pol = load_policy()
        sch = pol["schema"]
        seg = pol["segment"]
        ok = (pol["_version"].startswith("sp:")
              and sch["registry_rel"] == PATHS.rel("state_config_seats")
              and sch["keys_rel"] == PATHS.rel("state_config_secrets")
              and bool(sch["protocols"]) and bool(sch["roles"]) and bool(sch["absent_reasons"])
              and sch["sources"] == ["env", "access-file", "absent"]
              and sch["key_sources"] == ["env", "access-file", "absent"]
              and pol["resolution"]["order"] == ["env", "access"]
              and pol["resolution"]["endpoint_order"] == ["env", "access"]
              and bool(seg["required_by_protocol"]) and bool(seg["allowed_fields"])
              and bool(pol["dispatch"]["table"])
              and bool(pol["clone"]["doctrine"]))
        return ok, ""
    rec_try("政策·薄政策装载即验过（指纹前缀 sp:＋闭集＋接入段结构＋派席表）", _policy_ok)

    # ㉓ 政策坏件必拒（加载即验失败关闭）
    def _policy_tamper_ok() -> tuple[bool, str]:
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

    # ㉓b 政策件所在根：由 bootstrap 判（不数层级、不靠猜父目录）；非仓树即失败关闭。
    #    有意行为（R77.1-1：root 设备是根判别唯一事实源）：没有完整标志件的树不是一个仓，
    #    从它装载政策件必须红而不是从文件层级往上数出一格假根。此例钉住该行为。
    def _policy_root_fail_closed() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "seat-policy.toml"
            p.write_text(POLICY_FILE.read_text(encoding="utf-8"), encoding="utf-8")
            try:
                load_policy(p)
            except SystemExit as exc:
                return ("root_not_found" in str(exc)), str(exc)
            return False, "非仓树里装载政策件未失败关闭"
    rec_try("政策·非仓树装载失败关闭（根由 bootstrap 判，不数层级）",
            _policy_root_fail_closed)

    # ㉔ 克隆态：无 .sih＝零席位＝如实缺席，工具照跑（引用仍拒）
    def _clone_ok() -> tuple[bool, str]:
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
                resolve_role("chat-decomposer", env={}, doc=doc)
                return False, "克隆态引用未注册席位未拒"
            except SeatsError:
                pass
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cmd_list(doc=doc)
            return code == 0, f"list 退出码 {code}"
    rec_try("克隆态·无 .sih＝零席位（如实缺席，工具照跑，引用仍拒）", _clone_ok)

    # ㉕ 负例：引用未注册席位名/未派席角色必拒
    def _unregistered_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)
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
    rec_try("负例⑥·引用未注册席位名/未派席角色必拒（fail-closed）", _unregistered_ok)

    # ㉖ 坏件必拒（坏 TOML／接入段名不合写法／段内键越形／模型子表值非字符串）
    def _malformed_ok() -> tuple[bool, str]:
        cases = {
            "坏 TOML": ("FIXTURE_SEATS", "seat = [[["),
            "接入段名不合写法": ("FIXTURE_SEATS",
                                FIXTURE_ACCESS.replace("[fx-cloud]", "[FX Cloud]")),
            "段内键越形": ("FIXTURE_SEATS",
                          FIXTURE_ACCESS.replace('vendor        = "FxCloud"',
                                                 'vendor        = "FxCloud"\nsecret = "x"')),
            "模型子表值非字符串": ("FIXTURE_SEATS",
                                  FIXTURE_ACCESS.replace('note = "主力拆解"',
                                                         'note = 42')),
        }
        for label, (seats_text, access_text) in cases.items():
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, seats_text, access_text)
                try:
                    if label == "坏 TOML":
                        load_registry(root=Path(td))
                    else:
                        load_access(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例⑦·坏件必拒（坏 TOML／段名不合写法／键越形／模型子表值非字符串）",
            _malformed_ok)

    # ㉗ 盘面：本机派席表在场则装载即验过；不在场则克隆态（如实缺席，不红）
    def _live_ok() -> tuple[bool, str]:
        doc = load_registry()
        if doc.get("_clone"):
            return True, "克隆态零席位（如实缺席）"
        return bool(doc["_version"]), f"版本 {doc.get('_version')}"
    rec_try("盘面·本机派席表在场则装载即验过／不在场则克隆态如实缺席", _live_ok)

    doc = load_registry()

    # ㉘ 探活面（mock transport，不打真端点）
    try:
        res_ok = SeatResolution(name="t", access="fx-cloud", protocol="openai-compatible",
                                vendor="FxCloud", base_url="https://t.example/v1",
                                model="t-model", api_key="k-mock-secret", source="env")
    except Exception as exc:  # noqa: BLE001 — 考题自身崩＝红（记原因，不炸整轮自检）
        rec("探活面·SeatResolution 构造（终版形状）", False, f"{exc.__class__.__name__}: {exc}")
        res_ok = None

    def _mock_401_expired(url, headers, timeout):
        return 401, '{"error": {"type": "api_key_expired", "message": "key expired"}}'

    if res_ok is not None:
        p3 = probe(res_ok, transport=_mock_401_expired, doc=doc)
        rec("探活·mock 401 api_key_expired 分类「钥匙过期」",
            p3["result"] == "钥匙过期" and "api_key_expired" in p3["detail"])

    if res_ok is not None:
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

        # ㉙ secret 卫生：repr 不带钥匙子串
        rec("卫生·SeatResolution repr 不带钥匙值（只有指纹）",
            "k-mock-secret" not in repr(res_ok) and "fp:" in repr(res_ok))
        p3e = probe(res_ok, transport=_mock_401_expired, doc=doc)
        rec("卫生·探活摘要不带钥匙子串", "k-mock-secret" not in p3e["detail"])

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
    print("用法：python3 " + _self_rel() + " list｜probe [--seat <名>]｜--selftest", file=sys.stderr)
    return emit("usage", "list／probe／--selftest", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
