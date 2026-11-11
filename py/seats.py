#!/usr/bin/env python3
"""席位册装载与统一解析器（seats）——模型接入的两件执法面（.sih/seats.toml 席位册＋.sih/keys.toml 接入件）；法源只留薄政策 seat-policy。

用法：
    python3 py/seats.py list                     # 全席位一表（名/类别/接入/厂家/协议/模型/角色/钥匙来源/解析来源/缺席原因）
    python3 py/seats.py probe [--seat <名>]      # 逐席真探活（openai 发 GET /models；local-runner 查模型件在不在）
    python3 py/seats.py --selftest               # 负例自证（离线＋mock transport，不打真端点）
退出码：0＝ok；1＝违例（装载拒/自检红）；2＝用法错。stdout 末行单行 JSON（CLI 惯例）。
探活不写任何账（只读探测，结果如实报，缺席态＝正常读数不是违例）。

两件分工（铁律：.sih/ 管这台机器的事，law 管这个仓的法）：
    法源薄政策 core/law/seat-policy.toml——判据面：解析序、闭集（kind/role/protocol/source/
      钥匙来源/缺席原因）、缺席教义、册子落点、两件职责、探活判据；加载即验失败关闭
      （代码零闭集字面量）。
    仓接入件面 .sih/keys.toml——模型接入件：一条＝一家完整接入，vendor（厂家）／protocol
      （协议）／base_url（端点）／model（模型）／api_key（钥匙）五键齐；五键缺一＝装载拒；
      api_key 值可空＝如实缺席（钥匙未配置）。机器本地，整件不进 git。
    仓席位册面 .sih/seats.toml——席位册（纯派席）：哪条接入干什么活（access 引用＋roles＋
      enabled）＋钥匙引用（auth_env／legacy_env 只存变量名不存值）。端点/模型/厂家/协议
      一律不装——openai 席位带其一＝越界拒载。机器本地，整件不进 git。
    两件皆不在场＝克隆态零席位＝如实缺席，工具照跑（剧本兜底），不许 fail 整个工具；
    席位册在场而接入件不在场＝条目不在接入件＝装载拒（fail-closed）。册子根目录可由薄政策
      声明的环境变量覆盖（SIH_SEATS_ROOT——测试与多仓场景用；只换根，不换落点；缺省＝仓根）。
    旧册 core/law/model-seats.toml（内联端点/模型的旧席位册）随接入件批退役——新两件模型
      下旧形状不再合法；其落点仍留：旧册可能含私货，守卫路径级规则仍须挡其路径。

解析序（判据住 seat-policy [resolution]，现读；两级 env → 接入件）：
    env（SIH_SEAT_<名>_BASE_URL/_MODEL/_API_KEY 新名约定 → 席位 auth_env 钥匙引用 → 各席
      legacy_env 旧名，照旧向后兼容）→ 接入件 .sih/keys.toml 里该席位 access 所指的那条接入
      → 缺省空＝如实缺席（端点未配置／模型未配置／钥匙未配置）。来源记 source 与 key_source
      （env/access-file/absent）。端点面与钥匙面同走这两级，但一级内 base+model 齐才算成
      （不混源——env 缺一半即整级回落接入件）。回环端点不验钥匙（空钥匙不作缺席）。
    隔离开关 SIH_EYE_OFFLINE=1＝env 与接入件的钥匙一律空（测试不烧钱，照 eye 口径）。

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
    "registry_rel", "keys_rel", "legacy_rel", "registry_root_env",
    "kinds", "model_file_kind",
    "roles", "protocols", "loopback_hosts", "sources", "key_sources",
    "absent_reasons", "probe_results", "legacy_sources",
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
    for f in ("kinds", "roles", "protocols", "loopback_hosts", "sources", "key_sources",
              "absent_reasons", "probe_results", "legacy_env_keys", "auth_error_fields"):
        if not _strlist(schema[f]):
            raise SeatsError(f"席位政策 [schema] {f} 须为非空字符串表")
    if schema["model_file_kind"] not in _strlist(schema["kinds"]):
        raise SeatsError("席位政策 [schema] model_file_kind 须在 kinds 闭集内")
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
    for f in ("registry_rel", "keys_rel", "legacy_rel", "env_prefix",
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

    # 两件职责（接入件批判据）：接入件五键齐／席位册越界拒——闭集与字段名缺即拒载。
    split = doc.get("split")
    if not isinstance(split, dict):
        raise SeatsError("席位政策缺 [split]（接入件/席位册职责校验）")
    for f in ("registry_forbidden_fields", "openai_forbidden_fields",
              "access_required_fields", "access_allowed_fields"):
        if not _strlist(split.get(f)):
            raise SeatsError(f"席位政策 [split] {f} 须为非空字符串表")
    for f in ("registry_role", "access_role", "access_ref_field"):
        if not (isinstance(split.get(f), str) and split[f].strip()):
            raise SeatsError(f"席位政策 [split] {f} 须为非空字符串")
    missing = [k for k in _strlist(split["access_required_fields"])
               if k not in _strlist(split["access_allowed_fields"])]
    if missing:
        raise SeatsError(f"席位政策 [split] access_required_fields 有键不在 access_allowed_fields：{missing}")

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
# 二、席位册装载即验（册子住 .sih/；纯派席；缺席＝克隆态零席位）
# ==========================================================================
def validate_registry(doc: dict, path: Path, pol: dict, access: dict) -> None:
    """席位册装载即验（失败关闭）：闭集越界/字段缺/同名撞/kind 混装/越界带端点/
    access 引用不在接入件即抛 SeatsError。"""
    schema = pol["schema"]
    kinds = _strlist(schema["kinds"])
    roles = _strlist(schema["roles"])
    legacy_env_keys = _strlist(schema["legacy_env_keys"])
    split = pol["split"]
    forbidden = _strlist(split["registry_forbidden_fields"])       # 钥匙值字段（两件通用）
    overreach = _strlist(split["openai_forbidden_fields"])          # 接入件字段（openai 席位禁带）
    ref_field = str(split["access_ref_field"]).strip()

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
        # 两件通用：席位册＝纯派席，钥匙值字段一律拒（钥匙住接入件 .sih/keys.toml）
        for f in forbidden:
            if f in row:
                raise SeatsError(f"{tag} 带 {f!r} 即拒（两件分工：席位册是纯派席，"
                                 "钥匙住 .sih/keys.toml 的接入件）")
        for f in ("name", "kind", "roles", "enabled"):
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
        seat_roles = row["roles"]
        if (not isinstance(seat_roles, list) or not seat_roles
                or not all(isinstance(r, str) for r in seat_roles)):
            raise SeatsError(f"{tag} roles 须为非空字符串表")
        for r in seat_roles:
            if r not in roles:
                raise SeatsError(f"{tag} role={r!r} 越闭集 {roles}")
        if not isinstance(row["enabled"], bool):
            raise SeatsError(f"{tag} enabled 须为真布尔")
        if kind == "local-runner":
            # local-runner 席位形态不动：自带 model 与模型件路径声明（那是模型件不是钥匙）
            if not isinstance(row.get("model"), str) or not row["model"].strip():
                raise SeatsError(f"{tag} model 为空")
            if str(row.get("auth_env", "")):
                raise SeatsError(f"{tag} local-runner 带 auth_env 即拒（本地模型件不验钥匙）")
            if ref_field in row:
                raise SeatsError(f"{tag} local-runner 带 {ref_field!r} 即拒（kind 混装："
                                 "本地模型件不经接入件）")
            for opt in ("local_file", "section"):
                if opt in row and (not isinstance(row[opt], str) or not row[opt].strip()):
                    raise SeatsError(f"{tag} {opt} 须为非空字符串")
            if "base_url" in row:
                raise SeatsError(f"{tag} local-runner 带 base_url 即拒（kind 混装）")
            if "local_file" not in row:
                raise SeatsError(f"{tag} local-runner 缺 local_file（模型件声明落点——"
                                 "代码不私设默认落点，路径须席位自报）")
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
        else:  # openai-compatible：纯派席——只说哪条接入干什么活
            # 越界拒：端点/模型/厂家/协议住接入件，席位册带其一即拒
            for f in overreach:
                if f in row:
                    raise SeatsError(f"{tag} 带 {f!r} 即拒（纯派席：端点/模型/厂家/协议"
                                     "住接入件 .sih/keys.toml）")
            for opt in ("local_file", "section"):
                if opt in row:
                    raise SeatsError(f"{tag} openai 席位带 {opt} 即拒（私密层已退役："
                                     "钥匙住接入件，端点/模型住接入件）")
            if "files" in row:
                raise SeatsError(f"{tag} openai 席位带 files 即拒（kind 混装）")
            ref = row.get(ref_field, "")
            if not isinstance(ref, str) or not ref.strip():
                raise SeatsError(f"{tag} 缺 {ref_field!r}（纯派席：须自报引用哪条接入）")
            if ref not in access:
                raise SeatsError(f"{tag} {ref_field}={ref!r} 不在接入件在册的接入条目"
                                 f"（接入件落点 .sih/keys.toml；在册：{sorted(access)}）")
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
    """装载席位册：仓派席面 .sih/seats.toml → 克隆态零席位（不在场＝如实缺席，不 fail 整个工具）。

    接入件（.sih/keys.toml）随册同载：席位自报的 access 引用须在接入件在册（装载即验，
    条目不在接入件＝拒载）。旧册兼容道（core/law/model-seats.toml）随接入件批退役——
    不再作席位册读（其落点仍留：路径级保护与迁移提示）。
    """
    pol = policy if policy is not None else load_policy()
    schema = pol["schema"]
    if root is None:
        env_name = str(schema.get("registry_root_env") or "").strip()
        env_root = str(os.environ.get(env_name, "") or "").strip() if env_name else ""
        root = Path(env_root) if env_root else Path(pol["_root"])
    base = Path(root)
    registry = base / schema["registry_rel"]
    legacy = base / schema["legacy_rel"]
    access_doc = load_access(policy=pol, root=base)
    doc: dict = {"seat": [], "defaults": {}}
    version = ""
    path = None
    if registry.is_file():
        path = registry
        try:
            text = registry.read_text(encoding="utf-8")
        except OSError as exc:
            raise SeatsError(f"席位册读不了：{registry}（{exc}）") from None
        try:
            raw = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise SeatsError(f"席位册 TOML 解析失败：{registry}（{exc}）") from None
        validate_registry(raw, registry, pol, access_doc.get("access") or {})
        doc = raw
        version = registry_version(schema, text)
    doc["_version"] = version
    doc["_path"] = path
    doc["_origin"] = "sih" if path is not None else ""      # "sih"｜""（克隆态）
    doc["_clone"] = path is None                              # 克隆态＝零席位（如实缺席）
    doc["_policy"] = pol
    doc["schema"] = schema                                    # 闭集面现读自薄政策
    doc["_root"] = base
    doc["_access"] = access_doc.get("access") or {}            # 接入件条目面（席位→接入→合成）
    doc["_access_present"] = bool(access_doc.get("_present"))
    doc["_access_path"] = access_doc.get("_path")
    doc["_legacy_present"] = legacy.is_file()                 # 旧册在场＝迁移未完（提示用）
    doc["_legacy_rel"] = schema["legacy_rel"]
    return doc


def seat_rows(doc: dict) -> list[dict]:
    return doc.get("seat") or []


# ==========================================================================
# 三、接入件装载即验（.sih/keys.toml：一条＝一家完整接入，五键齐）
# ==========================================================================
def validate_access(doc: dict, path: Path, pol: dict) -> None:
    """接入件装载即验（失败关闭）：五键缺一＝拒载；键越形＝拒；protocol 越闭集＝拒。

    接入件批（2026-11-11，RUL model-seats-law）：钥匙与接入身份本属一体——一条＝一家
    完整接入（vendor 厂家／protocol 协议／base_url 端点／model 模型／api_key 钥匙）。
    段形＝顶层段（[接入名]）；旧段形 [seat.<名>] 裸钥匙件随本批退役。
    """
    split = pol["split"]
    schema = pol["schema"]
    required = _strlist(split["access_required_fields"])
    allowed = _strlist(split["access_allowed_fields"])
    protocols = _strlist(schema["protocols"])
    for name, body in doc.items():
        if not isinstance(body, dict):
            raise SeatsError(f"接入件段 [{name}] 须为表（一条＝一家完整接入）")
        if not NAME_RE.match(name):
            raise SeatsError(f"接入件段名 {name!r} 不合写法（连字符小写，照裁定 slug 同款）")
        for k in body:
            if k not in allowed:
                raise SeatsError(f"接入件段 [{name}] 键 {k!r} 越形（只许 {allowed}）")
        for k in required:
            if k not in body:
                raise SeatsError(f"接入件段 [{name}] 缺 {k}（五键齐：一条＝一家完整接入——"
                                 f"缺即拒载）")
        for k, v in body.items():
            if not isinstance(v, str):
                raise SeatsError(f"接入件段 [{name}].{k} 须为字符串")
        vendor = body.get("vendor", "")
        if not vendor.strip():
            raise SeatsError(f"接入件段 [{name}].vendor 为空（厂家是接入身份的一半）")
        protocol = body.get("protocol", "")
        if protocol not in protocols:
            raise SeatsError(f"接入件段 [{name}].protocol={protocol!r} 越协议闭集 {protocols}")
        base = body.get("base_url", "").strip()
        if base and not (base.startswith("http://") or base.startswith("https://")):
            raise SeatsError(f"接入件段 [{name}].base_url 非空时须 http(s) 端点，收到 {base!r}")


def load_access(*, policy: dict | None = None, root: Path | None = None) -> dict:
    """装载接入件（.sih/keys.toml）：装载即验失败关闭；不在场＝无接入条目（不瘫工具）。

    返回 {"access": {<接入名>: {vendor, protocol, base_url, model, api_key}}, "_present": bool,
    "_path": Path|None, ...}。钥匙值只在内存里过——不进任何输出/日志（secret 卫生照旧）。
    """
    pol = policy if policy is not None else load_policy()
    schema = pol["schema"]
    if root is None:
        env_name = str(schema.get("registry_root_env") or "").strip()
        env_root = str(os.environ.get(env_name, "") or "").strip() if env_name else ""
        root = Path(env_root) if env_root else Path(pol["_root"])
    base = Path(root)
    path = base / schema["keys_rel"]
    doc: dict = {"access": {}, "_present": False, "_path": None,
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
    validate_access(raw, path, pol)
    doc["access"] = raw
    doc["_present"] = True
    doc["_path"] = path
    return doc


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
        why = "克隆态零席位（席位册不在场）" if d.get("_clone") else f"在册派席：{m}"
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
# 四、统一解析（两级 env → 接入件；席位→接入条目→合成解析结果）
# ==========================================================================
@dataclass
class SeatResolution:
    """一次席位解析的结果面（api_key 绝不进 repr/日志——secret 卫生）。"""
    name: str
    kind: str
    enabled: bool
    access: str = ""                            # 接入条目名（席位自报引用的那条接入）
    vendor: str = ""                            # 厂家（接入件字段）
    protocol: str = ""                          # 协议（接入件字段）
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    paths: dict = field(default_factory=dict)   # local-runner：模型件键→路径
    source: str = ""                            # 薄政策 sources 闭集（端点来源）
    key_source: str = ""                        # 薄政策 key_sources 闭集（钥匙来源）
    absent_reason: str = ""                     # 薄政策 absent_reasons 闭集（空＝在场）

    def key_fingerprint(self) -> str:
        """钥匙指纹＝sha256 前 12 位（不泄值；空钥匙＝空串）。"""
        return hashlib.sha256(self.api_key.encode("utf-8")).hexdigest()[:12] if self.api_key else ""

    def __repr__(self) -> str:
        return (f"SeatResolution(name={self.name!r}, kind={self.kind!r}, "
                f"enabled={self.enabled!r}, access={self.access!r}, "
                f"vendor={self.vendor!r}, protocol={self.protocol!r}, "
                f"base_url={self.base_url!r}, "
                f"model={self.model!r}, api_key=<redacted fp:{self.key_fingerprint() or '-'}>, "
                f"paths={self.paths!r}, source={self.source!r}, "
                f"key_source={self.key_source!r}, "
                f"absent_reason={self.absent_reason!r})")


def _offline(env: dict) -> bool:
    return env.get(OFFLINE_ENV) == "1"


def _read_model_files(root: Path, local_file: str, section: str) -> dict:
    """读模型件声明一段（local-runner 专用：模型件路径声明，不是钥匙；坏件/缺件＝空段）。"""
    p = root / local_file
    if not p.is_file():
        return {}
    try:
        d = _dig(tomllib.loads(p.read_text(encoding="utf-8")), section)
    except Exception:  # noqa: BLE001 — 坏件＝空段（不猜）
        return {}
    return d if isinstance(d, dict) else {}


def _env_values(row: dict, d: dict, env: dict, offline: bool) -> tuple[str, str, str]:
    """env 级取值（新名约定 → 席位 auth_env 钥匙引用 → legacy_env 旧名）：返回 (base, model, key)。

    向后兼容照旧：各席 legacy_env 旧名继续认；auth_env 是席位自报的钥匙引用（席位册只存
    变量名，不存值）——env 里认得出就用它。
    """
    if offline:
        return "", "", ""
    schema = d["schema"]
    prefix = schema["env_prefix"]
    uname = row["name"].upper().replace("-", "_")
    base = env.get(f"{prefix}{uname}_BASE_URL", "").rstrip("/")
    model = env.get(f"{prefix}{uname}_MODEL", "").strip()
    key = env.get(f"{prefix}{uname}_API_KEY", "")
    if not key:
        key = env.get(str(row.get("auth_env", "") or ""), "")     # 席位自报的钥匙引用
    le = row.get("legacy_env", {}) or {}
    if le:
        if not base and "base_url" in le:
            base = env.get(le["base_url"], "").rstrip("/")
        if not model and "model" in le:
            model = env.get(le["model"], "").strip()
        if not key and "api_key" in le:
            key = env.get(le["api_key"], "")
    return base, model, key


def _is_loopback(base_url: str, schema: dict) -> bool:
    """端点是否回环（回环不验钥匙——空钥匙不作缺席；主机闭集读薄政策）。"""
    if not base_url:
        return False
    host = base_url.split("//", 1)[-1].split("/", 1)[0].split(":", 1)[0].strip().lower()
    return host in {str(h).strip().lower() for h in schema.get("loopback_hosts") or []}


def resolve(name: str, *, env: dict | None = None, doc: dict | None = None) -> SeatResolution:
    """席位解析（openai：席位→接入条目→合成；两级 env→接入件；
    local-runner：模型件键逐键 env→模型件声明）。缺席如实记 absent_reason（不静默）。

    两面各记各的来源：source＝端点来源（env/access-file/absent）；
    key_source＝钥匙来源（env/access-file/absent）——两级相同但分开记才不骗人。
    """
    d = doc if doc is not None else load_registry()
    row = find_seat(d, name)
    env = dict(os.environ) if env is None else dict(env)
    res = SeatResolution(name=name, kind=row["kind"], enabled=row["enabled"])
    resolution = d["_policy"]["resolution"]
    reasons = resolution["reason_of"]
    if not row["enabled"]:
        res.source = resolution["absent_source"]
        res.key_source = resolution["absent_source"]
        res.absent_reason = reasons["disabled"]
        return res
    schema = d["schema"]
    offline = _offline(env)
    if row["kind"] == "openai-compatible":
        # 接入条目：席位自报 access 所指的那条接入（装载即验已保证它在接入件在册）
        ref_field = str(d["_policy"]["split"]["access_ref_field"]).strip()
        access_name = str(row.get(ref_field, "") or "").strip()
        entry = (d.get("_access") or {}).get(access_name) or {}
        res.access = access_name
        res.vendor = str(entry.get("vendor", "")).strip()
        res.protocol = str(entry.get("protocol", "")).strip()
        # 端点/模型面：按薄政策 endpoint_order 逐级取值（一级内 base+model 齐才算成——不混源）
        env_base, env_model, env_key = _env_values(row, d, env, offline)
        acc_base = str(entry.get("base_url", "")).strip().rstrip("/")
        acc_model = str(entry.get("model", "")).strip()
        base, model = "", ""
        ep_source = resolution["absent_source"]
        for level in resolution["endpoint_order"]:
            if level == "env":
                b, m = env_base, env_model
            elif level == "access":
                b, m = acc_base, acc_model
            else:
                raise SeatsError(f"端点解析序含未知级 {level!r}（越薄政策闭集）")
            if b and m:
                base, model, ep_source = b, m, resolution["source_of"][level]
                break
        # 钥匙面：env 级压过接入件（接入件的 api_key 值；隔离开关下一律空）
        acc_key = "" if offline else str(entry.get("api_key", "")).strip()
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
    # local-runner：模型件键逐键 env（新名→旧名）→ 模型件声明段
    prefix = schema["env_prefix"]
    uname = name.upper().replace("-", "_")
    loc = {} if offline else _read_model_files(d["_root"], row["local_file"],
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
                      else resolution["source_of"]["access"])
        res.key_source = resolution["absent_source"]   # local-runner 不涉钥匙（本地模型件）
        res.absent_reason = ""
    else:
        res.source = resolution["absent_source"]
        res.key_source = resolution["absent_source"]
        res.absent_reason = reasons["no_model_file"]
    return res


# ==========================================================================
# 五、探活（openai：GET /models；local-runner：查模型件在不在；结果闭集住薄政策）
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
        print(f"席位册缺席（{schema['registry_rel']} 不在场）"
              f"——克隆态：零席位＝如实缺席（原因：{reasons['no_endpoint']}）")
        return emit("ok", {"version": "", "seats": 0, "absent": [], "clone": True,
                           "absent_reason": reasons["no_endpoint"]}, 0)
    if d.get("_legacy_present"):
        print(f"⚠ 退役提示：旧册 {d['_legacy_rel']} 在场但已退役（接入件批：内联端点/模型"
              f"不再合法）——请迁到 {schema['registry_rel']}（席位册·纯派席）＋"
              f"{schema['keys_rel']}（接入件：厂家/协议/端点/模型/钥匙）。")
    print(f"席位册 {d['_path']}（指纹 {d['_version']}）")
    print(f"接入件 {d.get('_access_path')}（在场：{'是' if d.get('_access_present') else '否'}）")
    print("".join(_pad(h, w) for h, w in
                  (("席位", 16), ("类别", 19), ("接入", 16), ("厂家", 14), ("协议", 18),
                   ("模型", 20), ("角色", 40), ("钥匙env", 18), ("模型件", 22),
                   ("端点源", 12), ("钥匙源", 12), ("缺席原因", 12))))
    absent = []
    for row in seat_rows(d):
        res = resolve(row["name"], doc=d)
        roles = ",".join(row["roles"])
        key_env = row.get("auth_env", "") or "-"
        # 模型件列：local-runner 的模型件路径声明（那是模型件不是钥匙）；openai 席位无此项
        local = (f"{row['local_file']}[{row.get('section', 'seat.' + row['name'])}]"
                 if row.get("local_file") else "-")
        fp = res.key_fingerprint()
        line = "".join(_pad(c, w) for c, w in
                       ((row["name"], 16), (row["kind"], 19), (res.access or "-", 16),
                        (res.vendor or "-", 14), (res.protocol or "-", 18),
                        (res.model or "-", 20), (roles, 40), (key_env, 18), (local, 22),
                        (res.source, 12), (res.key_source, 12), (res.absent_reason or "-", 12)))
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

    def rec_try(name: str, fn) -> None:
        """考题自身崩＝红（记原因，不炸整轮自检）。"""
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001 — 崩了也是红，记原因
            ok, detail = False, f"{exc.__class__.__name__}: {exc}"
        rec(name, bool(ok), str(detail))

    # ———————————————————— 模型接入件批（2026-11-11）考题 ————————————————————
    # 考题先写后码（铁律五）：本批新考题在执法面落地前必红（闸可杀，不自证）。
    # 形状：.sih/keys.toml＝接入件（一条＝一家完整接入：厂家/协议/端点/模型/钥匙五键齐）；
    #       .sih/seats.toml＝席位册（纯派席：哪条接入干什么活——不装端点/模型/钥匙值）。
    FIXTURE_REGISTRY = """# 夹具席位册（纯派席·合成件：只说哪条接入干什么活；无端点无模型无钥匙值）
[defaults]
seat_of_role = { chat-decomposer = "fx-go", chat-router = "fx-go", chat-answerer = "fx-go", chat-worker = "fx-go", "eye-llm" = "fx-go" }

[[seat]]
name = "fx-go"
kind = "openai-compatible"
access = "fx-cloud"
roles = ["chat-decomposer", "chat-router", "chat-answerer", "chat-worker", "eye-llm"]
enabled = true
auth_env = "FX_GO_KEY"
legacy_env = { base_url = "FX_LEGACY_BASE_URL", model = "FX_LEGACY_MODEL", api_key = "FX_LEGACY_API_KEY" }

[[seat]]
name = "fx-inline"
kind = "openai-compatible"
access = "fx-inline-access"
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

    FIXTURE_ACCESS = """# 夹具接入件（一条＝一家完整接入：厂家/协议/端点/模型/钥匙五键齐；端点皆假域名）
[fx-cloud]
vendor = "FxCloud"
protocol = "openai-compatible"
base_url = "https://cloud.example/v1"
model = "fx-cloud-model"
api_key = "k-cloud-secret"

[fx-inline-access]
vendor = "FxInline"
protocol = "openai-compatible"
base_url = "https://inline.example/v1"
model = "fx-inline-model"
api_key = "k-inline-secret"
"""

    def _fx_root(td: str, registry_text: str = FIXTURE_REGISTRY,
                 access_text: str | None = None) -> Path:
        """造夹具两面：.sih/seats.toml（席位册·派席）＋可选 .sih/keys.toml（接入件）。"""
        p = Path(td) / ".sih"
        p.mkdir(parents=True, exist_ok=True)
        (p / "seats.toml").write_text(registry_text, encoding="utf-8")
        if access_text is not None:
            (p / "keys.toml").write_text(access_text, encoding="utf-8")
        return Path(td)

    # ① 接入件装载即验：五键齐过
    def _access_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            adoc = load_access(root=Path(td))
            entry = (adoc.get("access") or {}).get("fx-cloud") or {}
            ok = (adoc.get("_present") is True
                  and entry.get("vendor") == "FxCloud"
                  and entry.get("protocol") == "openai-compatible"
                  and entry.get("base_url") == "https://cloud.example/v1"
                  and entry.get("model") == "fx-cloud-model"
                  and entry.get("api_key") == "k-cloud-secret")
            return ok, f"entry={sorted(entry)}"
    rec_try("接入件·五键齐装载即验过（一条＝一家完整接入：厂家/协议/端点/模型/钥匙）", _access_ok)

    # ② 负例①：接入条目缺键——五键缺一＝拒载
    def _access_missing_field_rejected() -> tuple[bool, str]:
        for field in ("vendor", "protocol", "base_url", "model", "api_key"):
            bad = "\n".join(l for l in FIXTURE_ACCESS.splitlines()
                            if not l.startswith(f"{field} "))
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, FIXTURE_REGISTRY, bad)
                try:
                    load_access(root=Path(td))
                    return False, f"接入条目缺 {field} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例①·接入条目缺五键任一装载必拒（缺键拒）", _access_missing_field_rejected)

    # ③ 负例：接入条目 protocol 越闭集（闭集从政策件读）
    def _access_protocol_closed() -> tuple[bool, str]:
        bad = FIXTURE_ACCESS.replace('protocol = "openai-compatible"',
                                      'protocol = "anthropic-magic"')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, bad)
            try:
                load_access(root=Path(td))
                return False, "protocol 越闭集未拒"
            except SeatsError:
                return True, ""
    rec_try("负例·接入条目 protocol 越闭集装载必拒（闭集从政策件读）", _access_protocol_closed)

    # ④ 负例：旧段形（[seat.<名>] 裸钥匙件）与非表顶层＝拒载
    def _access_shape_rejected() -> tuple[bool, str]:
        for label, text in (("旧段形", '[seat.fx-go]\napi_key = "k-old-secret"\n'),
                            ("顶层裸键", 'api_key = "k-old-secret"\n'),
                            ("顶层非表", 'fx-cloud = "not-a-table"\n')):
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, FIXTURE_REGISTRY, text)
                try:
                    load_access(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例·接入件非接入条目段形装载必拒（旧 [seat.<名>] 裸钥匙件退役）",
            _access_shape_rejected)

    # ⑤ 负例②：席位册越界——带 base_url/model/vendor/protocol 任一＝拒载
    def _registry_overreach_rejected() -> tuple[bool, str]:
        for field, value in (("base_url", '"https://leak.example/v1"'), ("model", '"leak-model"'),
                             ("vendor", '"LeakVendor"'), ("protocol", '"openai-compatible"')):
            bad = FIXTURE_REGISTRY.replace(
                'access = "fx-inline-access"',
                f'access = "fx-inline-access"\n{field} = {value}')
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, bad, FIXTURE_ACCESS)
                try:
                    load_registry(root=Path(td))
                    return False, f"席位册带 {field} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例②·席位册带 base_url/model/vendor/protocol 装载必拒（越界拒）",
            _registry_overreach_rejected)

    # ⑥ 负例③：席位引用不存在的接入条目＝拒载
    def _unknown_access_rejected() -> tuple[bool, str]:
        bad = FIXTURE_REGISTRY.replace('access = "fx-inline-access"',
                                       'access = "fx-ghost-access"')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, bad, FIXTURE_ACCESS)
            try:
                load_registry(root=Path(td))
                return False, "席位引用不存在接入条目未拒"
            except SeatsError:
                return True, ""
    rec_try("负例③·席位引用不存在接入条目装载必拒（fail-closed）", _unknown_access_rejected)

    # ⑦ 负例：席位册在场而接入件整件不在场＝条目不在接入件＝拒载
    def _access_absent_rejected() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td)                      # 有席位册、无接入件
            try:
                load_registry(root=Path(td))
                return False, "接入件不在场未拒"
            except SeatsError:
                return True, ""
    rec_try("负例·席位册在场而接入件不在场＝装载拒（条目不在接入件）", _access_absent_rejected)

    # ⑧ 纯派席形态装载即验过
    def _registry_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            names = [r["name"] for r in seat_rows(doc)]
            prefix = load_policy()["schema"]["registry_fingerprint_prefix"]
            ok = (names == ["fx-go", "fx-inline", "fx-local"]
                  and doc["_version"].startswith(prefix))
            return ok, f"names={names}"
    rec_try("席位·纯派席形态装载即验过（席位册不装端点/模型/钥匙值）", _registry_ok)

    # ⑨ 解析：席位→接入条目→合成
    def _compose_hit() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            r = resolve("fx-inline", env={}, doc=doc)
            ok = (r.base_url == "https://inline.example/v1" and r.model == "fx-inline-model"
                  and r.api_key == "k-inline-secret" and r.source == "access-file"
                  and r.key_source == "access-file" and r.access == "fx-inline-access"
                  and r.vendor == "FxInline" and r.protocol == "openai-compatible"
                  and not r.absent_reason)
            return ok, (f"source={r.source} key_source={r.key_source} "
                        f"access={getattr(r, 'access', '')}")
    rec_try("解析·席位→接入条目→合成命中（source=access-file，key_source=access-file）",
            _compose_hit)

    # ⑩ 解析序第一级：env 压过接入件
    def _env_over_access() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            prefix = load_policy()["schema"]["env_prefix"]
            env = {f"{prefix}FX_INLINE_BASE_URL": "https://env.example/v1",
                   f"{prefix}FX_INLINE_MODEL": "env-model",
                   f"{prefix}FX_INLINE_API_KEY": "k-env-secret"}
            r = resolve("fx-inline", env=env, doc=doc)
            ok = (r.base_url == "https://env.example/v1" and r.model == "env-model"
                  and r.api_key == "k-env-secret" and r.source == "env"
                  and r.key_source == "env")
            return ok, f"source={r.source} key_source={r.key_source}"
    rec_try("解析·env 压过接入件（第一级命中：source=env，key_source=env）", _env_over_access)

    # ⑪ 席位自报的钥匙引用（auth_env）从 env 认
    def _auth_env_hit() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            r = resolve("fx-go", env={"FX_GO_KEY": "k-authenv-secret"}, doc=doc)
            ok = (r.api_key == "k-authenv-secret" and r.key_source == "env"
                  and r.base_url == "https://cloud.example/v1" and r.source == "access-file")
            return ok, f"key_source={r.key_source} source={r.source}"
    rec_try("解析·席位 auth_env 钥匙引用从 env 认（key_source=env）", _auth_env_hit)

    # ⑫ 兼容：各席 legacy_env 旧名照旧认
    def _legacy_env_hit() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            env = {"FX_LEGACY_BASE_URL": "https://legacyenv.example/v1",
                   "FX_LEGACY_MODEL": "legacyenv-model",
                   "FX_LEGACY_API_KEY": "k-legacyenv-secret"}
            r = resolve("fx-go", env=env, doc=doc)
            ok = (r.source == "env" and r.base_url == "https://legacyenv.example/v1"
                  and r.model == "legacyenv-model" and r.key_source == "env")
            return ok, f"source={r.source} key_source={r.key_source}"
    rec_try("兼容·席位 legacy_env 旧名继续认（source=env）", _legacy_env_hit)

    # ⑬ 端点面整级回落：env 只给端点不给模型时不与接入件混源
    def _no_mixing() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            prefix = load_policy()["schema"]["env_prefix"]
            env = {f"{prefix}FX_INLINE_BASE_URL": "https://env.example/v1"}
            r = resolve("fx-inline", env=env, doc=doc)
            ok = (r.source == "access-file" and r.base_url == "https://inline.example/v1"
                  and r.model == "fx-inline-model")
            return ok, f"source={r.source} base={r.base_url} model={r.model}"
    rec_try("解析·端点面整级回落（env 缺一半时不与接入件混源）", _no_mixing)

    # ⑭ 负例④：空钥匙非回环端点＝结构合法但探活如实报「钥匙未配置」
    def _empty_key_non_loopback() -> tuple[bool, str]:
        access_text = FIXTURE_ACCESS.replace('api_key = "k-inline-secret"', 'api_key = ""')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, access_text)
            doc = load_registry(root=Path(td))         # 结构合法＝装载过
            r = resolve("fx-inline", env={}, doc=doc)
            p = probe(r, transport=lambda u, h, t: (200, '{"data": []}'), doc=doc)
            ok = (not r.api_key and r.key_source == "absent"
                  and r.absent_reason == "钥匙未配置"
                  and p["result"] == "未配置" and "钥匙未配置" in p["detail"])
            return ok, f"reason={r.absent_reason} probe={p['result']}／{p['detail']}"
    rec_try("负例④·空钥匙非回环端点＝结构合法但探活报「钥匙未配置」（如实缺席）",
            _empty_key_non_loopback)

    # ⑮ 回环端点空钥匙：结构合法且不记缺席（回环不验钥匙）——探活真跑
    def _loopback_empty_key_ok() -> tuple[bool, str]:
        access_text = """[fx-cloud]
vendor = "FxCloud"
protocol = "openai-compatible"
base_url = "https://cloud.example/v1"
model = "fx-cloud-model"
api_key = "k-cloud-secret"

[fx-loop]
vendor = "FxLoop"
protocol = "openai-compatible"
base_url = "http://127.0.0.1:8220/v1"
model = "fx-loop-model"
api_key = ""
"""
        registry_text = FIXTURE_REGISTRY.replace('access = "fx-inline-access"',
                                                  'access = "fx-loop"')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, registry_text, access_text)
            doc = load_registry(root=Path(td))
            r = resolve("fx-inline", env={}, doc=doc)
            p = probe(r, transport=lambda u, h, t: (200, '{"data": []}'), doc=doc)
            ok = (not r.api_key and not r.absent_reason and p["result"] == "alive")
            return ok, f"reason={r.absent_reason or '-'} probe={p['result']}"
    rec_try("合法·回环端点空钥匙装载过且探活真跑（alive：回环不验钥匙）",
            _loopback_empty_key_ok)

    # ⑯ 接入件端点空串＝如实「端点未配置」
    def _no_endpoint() -> tuple[bool, str]:
        access_text = FIXTURE_ACCESS.replace('base_url = "https://inline.example/v1"',
                                              'base_url = ""')
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, access_text)
            doc = load_registry(root=Path(td))
            r = resolve("fx-inline", env={}, doc=doc)
            ok = (r.source == "absent" and r.absent_reason == "端点未配置" and not r.base_url)
            return ok, f"source={r.source} reason={r.absent_reason}"
    rec_try("缺席·接入件端点空串如实报「端点未配置」（source=absent，不静默）", _no_endpoint)

    # ⑰ 词表新两级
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

    # ⑱ 兼容：source 老词表映射（access-file→sih-file 录音兼容）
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

    # ⑲ 隔离开关：env 与接入件的钥匙一律空（端点面照旧）
    def _offline_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            r = resolve("fx-inline", env={OFFLINE_ENV: "1"}, doc=doc)
            ok = (r.source == "access-file" and r.base_url == "https://inline.example/v1"
                  and not r.api_key and r.key_source == "absent"
                  and r.absent_reason == "钥匙未配置")
            return ok, f"source={r.source} reason={r.absent_reason} key_source={r.key_source}"
    rec_try("缺席·隔离开关 SIH_EYE_OFFLINE=1 时 env 与接入件钥匙一律空", _offline_ok)

    # ⑳ 卫生：接入件的钥匙值不进 repr/输出（只有指纹）
    def _hygiene() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            leak = False
            for row in seat_rows(doc):
                r = resolve(row["name"], env={}, doc=doc)
                leak = leak or ("k-cloud-secret" in repr(r))
                pv = probe(r, doc=doc,
                           transport=(lambda u, h, t: (200, '{"data": []}'))
                           if r.kind == "openai-compatible" and not r.absent_reason else None)
                leak = leak or ("k-cloud-secret" in json.dumps(pv, ensure_ascii=False))
            buf = io.StringIO()
            with redirect_stdout(buf):
                cmd_list(doc=doc)
            leak = leak or ("k-cloud-secret" in buf.getvalue())
            return (not leak), ("泄露" if leak else "")
    rec_try("卫生·接入件钥匙值不进 repr/探活/list 面（只有指纹）", _hygiene)

    # ㉑ 政策装载即验过（指纹前缀 sp:＋闭集＋解析序＋职责二分＋克隆态教义）
    def _policy_ok() -> tuple[bool, str]:
        pol = load_policy()
        sch = pol["schema"]
        split = pol["split"]
        ok = (pol["_version"].startswith("sp:")
              and sch["registry_rel"] == ".sih/seats.toml"
              and sch["keys_rel"] == ".sih/keys.toml"
              and sch["legacy_rel"] == "core/law/model-seats.toml"
              and bool(sch["kinds"]) and bool(sch["roles"]) and bool(sch["absent_reasons"])
              and bool(sch["protocols"]) and bool(sch["loopback_hosts"])
              and pol["resolution"]["order"] == ["env", "access"]
              and pol["resolution"]["endpoint_order"] == ["env", "access"]
              and bool(pol["resolution"]["key_source_of"])
              and bool(split["registry_forbidden_fields"])
              and bool(split["openai_forbidden_fields"])
              and bool(split["access_required_fields"])
              and bool(split["access_allowed_fields"])
              and bool(pol["clone"]["doctrine"]))
        return ok, ""
    rec_try("政策·薄政策装载即验过（指纹前缀 sp:＋闭集＋解析序两级＋两件职责）", _policy_ok)

    # ㉒ 政策坏件必拒（加载即验失败关闭）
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

    # ㉓ 克隆态：无 .sih＝零席位＝如实缺席，工具照跑（引用仍拒）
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
                resolve("no-such-seat", env={}, doc=doc)
                return False, "克隆态引用未注册席位未拒"
            except SeatsError:
                pass
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cmd_list(doc=doc)
            return code == 0, f"list 退出码 {code}"
    rec_try("克隆态·无 .sih＝零席位（如实缺席，工具照跑，引用仍拒）", _clone_ok)

    # ㉔ 缺省席可解
    def _default_seat_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
            doc = load_registry(root=Path(td))
            ok = (default_seat("chat-decomposer", doc=doc) == default_seat("eye-llm", doc=doc)
                  and default_seat("chat-worker", doc=doc)
                  in [r["name"] for r in seat_rows(doc)])
            return ok, ""
    rec_try("装载·角色缺省席可解（chat 四席与 eye-llm 同席）", _default_seat_ok)

    # ㉕ 负例：引用未注册席位名/未派席角色必拒
    def _unregistered_ok() -> tuple[bool, str]:
        with tempfile.TemporaryDirectory() as td:
            _fx_root(td, FIXTURE_REGISTRY, FIXTURE_ACCESS)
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

    # ㉖ 坏册必拒（同名撞／local-runner 带 auth_env／坏 TOML／openai 席位缺 access／
    #     local-runner 席位带 access＝kind 混装）
    def _malformed_ok() -> tuple[bool, str]:
        broken = {
            "同名撞": FIXTURE_REGISTRY + '\n[[seat]]\nname = "fx-go"\nkind = "openai-compatible"\n'
                                    'access = "fx-cloud"\nroles = ["chat-worker"]\nenabled = true\n',
            "local-runner 带 auth_env": FIXTURE_REGISTRY.replace(
                'name = "fx-local"\nkind = "local-runner"',
                'name = "fx-local"\nkind = "local-runner"\nauth_env = "SHOULD_NOT_EXIST"', 1),
            "坏 TOML": "seat = [[[",
            "openai 席位缺 access": FIXTURE_REGISTRY.replace('access = "fx-inline-access"\n', "", 1),
            "local-runner 带 access": FIXTURE_REGISTRY.replace(
                'name = "fx-local"\nkind = "local-runner"',
                'name = "fx-local"\nkind = "local-runner"\naccess = "fx-cloud"', 1),
        }
        for label, text in broken.items():
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, text, FIXTURE_ACCESS)
                try:
                    load_registry(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("负例②·坏席位册必拒（同名撞／local-runner 带 auth_env／坏 TOML／缺 access／混装）",
            _malformed_ok)

    # ㉗ 篡改负例：越闭集（未知 kind）／角色越闭集／缺省席指未注册席位
    def _tamper_ok() -> tuple[bool, str]:
        broken = {
            "未知 kind": FIXTURE_REGISTRY.replace('kind = "openai-compatible"',
                                                  'kind = "anthropic-magic"', 1),
            "角色越闭集": FIXTURE_REGISTRY.replace(
                'roles = ["chat-decomposer", "chat-router", "chat-answerer", "chat-worker", "eye-llm"]',
                'roles = ["chat-decomposer", "oracle"]', 1),
            "缺省席指未注册席位": FIXTURE_REGISTRY.replace('chat-decomposer = "fx-go"',
                                                            'chat-decomposer = "ghost-seat"', 1),
        }
        for label, text in broken.items():
            with tempfile.TemporaryDirectory() as td:
                _fx_root(td, text, FIXTURE_ACCESS)
                try:
                    load_registry(root=Path(td))
                    return False, f"{label} 未拒"
                except SeatsError:
                    pass
        return True, ""
    rec_try("篡改负例·席位册越闭集/缺省席指未注册席位装载必拒", _tamper_ok)

    # ㉘ 盘面：本机席位册在场则装载即验过；不在场则克隆态（如实缺席，不红）
    def _live_ok() -> tuple[bool, str]:
        doc = load_registry()
        if doc.get("_clone"):
            return True, "克隆态零席位（如实缺席）"
        return bool(doc["_version"]), f"版本 {doc.get('_version')}"
    rec_try("盘面·本机席位册在场则装载即验过／不在场则克隆态如实缺席", _live_ok)

    doc = load_registry()

    # ㉙ 探活面（mock transport，不打真端点）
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

    # ㉚ secret 卫生：repr 不带钥匙子串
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
    print("用法：python3 py/seats.py list｜probe [--seat <名>]｜--selftest", file=sys.stderr)
    return emit("usage", "list／probe／--selftest", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
