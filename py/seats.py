#!/usr/bin/env python3
"""席位注册件装载与统一解析器（seats）——模型接入唯一配置面（core/law/model-seats.toml）的执法面。

用法：
    python3 py/seats.py list                     # 全席位一表（名/类别/模型/角色/钥匙来源/解析来源/缺席原因）
    python3 py/seats.py probe [--seat <名>]      # 逐席真探活（openai 发 GET /models；local-runner 查模型件在不在）
    python3 py/seats.py --selftest               # 负例五型自证（离线＋mock transport，不打真端点）
退出码：0＝ok；1＝违例（装载拒/自检红）；2＝用法错。stdout 末行单行 JSON（CLI 惯例）。
探活不写任何账（只读探测，结果如实报，缺席态＝正常读数不是违例）。

三级解析（全席统一，判据住注册件 [schema] 与各席行；RUL model-seats-law）：
    env（SIH_SEAT_<名>_* 新名优先，各席 legacy_env 旧名继续认——向后兼容）
    → 本地私密层（local_file+section，缺省 seats.local.toml [seat.<名>]；钥匙不入仓）
    → 注册件缺省（base_url 半私密可留空，空＝该级不成立）。
    隔离开关 SIH_EYE_OFFLINE=1＝env 与本地两级一律空（测试不烧钱，照 eye 口径）。
    解析结果带 source 闭集（env/local-file/policy-default/absent）＋缺席原因闭集
    （承 DecomposerAbsent 口径：如实记，不静默）。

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
REGISTRY = ROOT / "core" / "law" / "model-seats.toml"

TOOL = "seats"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
LEGACY_ENV_KEYS = ("base_url", "model", "api_key")
OFFLINE_ENV = "SIH_EYE_OFFLINE"
DEFAULT_PROBE_TIMEOUT = 5


class SeatsError(Exception):
    """席位注册件不合口径（装载即验失败关闭）／引用未注册席位——fail-closed。"""


# ==========================================================================
# 一、装载即验（判据全部从注册件读，代码零闭集字面量）
# ==========================================================================
def registry_version(text: str) -> str:
    """注册件指纹＝全文哈希（机器派生；注册件不写字面量 version，照公理册规矩）。"""
    return "ms:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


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


def validate_registry(doc: dict, path: Path) -> None:
    """加载即验（失败关闭）：闭集越界/字段缺/同名撞/kind 混装即抛 SeatsError。"""
    schema = doc.get("schema")
    if not isinstance(schema, dict):
        raise SeatsError("缺 [schema] 头（id/ruling/env_prefix/闭集面）")
    for f in ("id", "ruling", "env_prefix", "default_local_file",
              "kinds", "roles", "sources", "absent_reasons", "probe_results",
              "legacy_sources", "probe_path", "probe_timeout_seconds"):
        if f not in schema:
            raise SeatsError(f"[schema] 缺 {f}")
    if schema["id"] != "model-seats":
        raise SeatsError(f"[schema] id 须为 model-seats，收到 {schema['id']!r}")
    kinds, roles = _strlist(schema["kinds"]), _strlist(schema["roles"])
    sources = _strlist(schema["sources"])
    if len(kinds) < 1 or len(roles) < 1 or len(sources) < 1:
        raise SeatsError("[schema] kinds/roles/sources 须为非空字符串表")
    if not isinstance(schema["absent_reasons"], list) or not schema["absent_reasons"]:
        raise SeatsError("[schema] absent_reasons 须为非空表")
    if not isinstance(schema["probe_results"], list) or not schema["probe_results"]:
        raise SeatsError("[schema] probe_results 须为非空表")
    legacy_sources = schema["legacy_sources"]
    if (not isinstance(legacy_sources, dict)
            or set(legacy_sources) != set(sources)):
        raise SeatsError("[schema] legacy_sources 须为 sources 闭集到老词表的全映射")
    if not (isinstance(schema["probe_timeout_seconds"], int)
            and not isinstance(schema["probe_timeout_seconds"], bool)
            and schema["probe_timeout_seconds"] >= 1):
        raise SeatsError("[schema] probe_timeout_seconds 须 ≥1 整数")
    if not (isinstance(schema["probe_path"], str) and schema["probe_path"].startswith("/")):
        raise SeatsError("[schema] probe_path 须以 / 起的路径（如 /models）")
    for mk in ("key_expired_marks", "key_invalid_marks", "auth_error_status"):
        if mk not in schema:
            raise SeatsError(f"[schema] 缺 {mk}（探活分类判据住注册件）")

    seats = doc.get("seat")
    if not isinstance(seats, list) or not seats:
        raise SeatsError("注册件零席位——[[seat]] 至少一行（fail-closed，不猜）")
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
        for opt in ("local_file", "section"):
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
                if k not in LEGACY_ENV_KEYS:
                    raise SeatsError(f"{tag} legacy_env 键 {k!r} 越形（只许 {list(LEGACY_ENV_KEYS)}）")
                if not isinstance(v, str) or not v.strip():
                    raise SeatsError(f"{tag} legacy_env.{k} 须为非空环境变量名")

    defaults = _dig(doc, "defaults") or {}
    seat_of_role = defaults.get("seat_of_role", {})
    if not isinstance(seat_of_role, dict):
        raise SeatsError("[defaults] seat_of_role 须为表（角色→席位名）")
    for role, seat_name in seat_of_role.items():
        if role not in roles:
            raise SeatsError(f"[defaults] seat_of_role 角色 {role!r} 越闭集 {roles}")
        if seat_name not in seen:
            raise SeatsError(f"[defaults] seat_of_role[{role!r}] 指未注册席位 {seat_name!r}"
                             "（消费面引用未注册席位＝fail-closed 拒）")

    for i, s in enumerate(doc.get("superseded", []), start=1):
        fp = s.get("fingerprint")
        if not (isinstance(fp, str) and fp.startswith("ms:") and len(fp) == 19):
            raise SeatsError(f"[[superseded]] 第 {i} 条 fingerprint 须形如 ms:<16hex>，收到 {fp!r}")


def load_registry(path: Path = REGISTRY) -> dict:
    """装载＋即验；本地私密层落点按注册件所在仓根解析（<root>/local_file）。"""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise SeatsError(f"席位注册件不在场：{path}") from e
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise SeatsError(f"席位注册件 TOML 解析失败：{e}") from e
    validate_registry(doc, path)
    doc["_version"] = registry_version(text)
    doc["_path"] = path
    doc["_root"] = path.resolve().parents[2]     # <root>/core/law/model-seats.toml → 仓根
    return doc


def seat_rows(doc: dict) -> list[dict]:
    return doc["seat"]


def find_seat(doc: dict, name: str) -> dict:
    for row in seat_rows(doc):
        if row["name"] == name:
            return row
    raise SeatsError(f"未注册席位：{name!r}（在册：{[r['name'] for r in seat_rows(doc)]}）")


def default_seat(role: str, doc: dict | None = None) -> str:
    """角色缺省席（[defaults].seat_of_role；未派席的角色如实拒——消费面零席位字面量）。"""
    d = doc if doc is not None else load_registry()
    m = (_dig(d, "defaults") or {}).get("seat_of_role", {})
    if role not in m:
        raise SeatsError(f"角色 {role!r} 未派缺省席（在册派席：{m}）")
    return m[role]


def legacy_source(source: str, doc: dict | None = None) -> str:
    """新 source 闭集 → 老录音面 endpoint_source 词表（兼容映射，判据住 [schema]）。"""
    d = doc if doc is not None else load_registry()
    m = d["schema"]["legacy_sources"]
    if source not in m:
        raise SeatsError(f"source={source!r} 越闭集 {list(m)}")
    return m[source]


# ==========================================================================
# 二、统一解析（三级：env → 本地私密层 → 注册件缺省）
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
    source: str = ""                            # [schema].sources 闭集
    absent_reason: str = ""                     # [schema].absent_reasons 闭集（空＝在场）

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
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def resolve(name: str, *, env: dict | None = None, doc: dict | None = None) -> SeatResolution:
    """席位三级解析（openai：env→本地→缺省，一级内 base+model 齐才算成；
    local-runner：模型件键逐键 env→本地）。缺席如实记 absent_reason（不静默）。"""
    d = doc if doc is not None else load_registry()
    row = find_seat(d, name)
    env = dict(os.environ) if env is None else dict(env)
    res = SeatResolution(name=name, kind=row["kind"], enabled=row["enabled"])
    if not row["enabled"]:
        res.source, res.absent_reason = "absent", "席位停用"
        return res
    schema = d["schema"]
    prefix = schema["env_prefix"]
    uname = name.upper().replace("-", "_")
    root = d["_root"]
    if row["kind"] == "openai-compatible":
        offline = _offline(env)
        levels: list[tuple[str, str, str, str]] = []   # (source, base, model, key)
        if not offline:
            new_base = env.get(f"{prefix}{uname}_BASE_URL", "").rstrip("/")
            new_model = env.get(f"{prefix}{uname}_MODEL", "").strip()
            new_key = env.get(f"{prefix}{uname}_API_KEY", "")
            levels.append(("env", new_base, new_model, new_key))
            le = row.get("legacy_env", {})
            if le:
                levels.append(("env", env.get(le["base_url"], "").rstrip("/") if "base_url" in le else "",
                               env.get(le["model"], "").strip() if "model" in le else "",
                               env.get(le["api_key"], "") if "api_key" in le else ""))
        if not offline:
            loc = _read_local(root, row.get("local_file", schema["default_local_file"]),
                              row.get("section", f"seat.{name}"))
            levels.append(("local-file",
                           str(loc.get("base_url", "")).strip().rstrip("/"),
                           str(loc.get("model", "")).strip(),
                           str(loc.get("api_key", "")).strip()))
        levels.append(("policy-default",
                       str(row.get("base_url", "")).strip().rstrip("/"),
                       str(row.get("model", "")).strip(), ""))
        for source, base, model, key in levels:
            if base and model:
                res.source, res.absent_reason = source, ""
                res.base_url, res.model, res.api_key = base, model, key
                if row.get("auth_env") and not key:
                    res.absent_reason = "钥匙未配置"    # 端点在场钥匙缺席＝如实（探活/点名面可见）
                return res
        res.source = "absent"
        any_base = any(b for _, b, _, _ in levels)
        res.absent_reason = "模型未配置" if any_base else "端点未配置"
        return res
    # local-runner：模型件键逐键 env（新名→旧名）→ 本地段
    offline = _offline(env)
    loc = {} if offline else _read_local(root, row.get("local_file", schema["default_local_file"]),
                                         row.get("section", f"seat.{name}"))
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
        res.source, res.absent_reason = ("env" if from_env else "local-file"), ""
    else:
        res.source, res.absent_reason = "absent", "模型件不在场"
    return res


# ==========================================================================
# 三、探活（openai：GET /models；local-runner：查模型件在不在；结果闭集住注册件）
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
    code=api_key_expired）——过期标记住 code 不住 type，须按注册件 auth_error_fields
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
    out = {"seat": res.name, "result": "", "detail": ""}
    if not res.enabled:
        out["result"], out["detail"] = "未配置", "席位停用（不探）"
        return out
    if res.absent_reason:
        out["result"], out["detail"] = "未配置", res.absent_reason
        return out
    if res.kind == "local-runner":
        missing = [k for k, v in res.paths.items() if not v or not Path(v).is_file()]
        if missing:
            out["result"], out["detail"] = "未配置", f"模型件不在场：{','.join(missing)}"
        else:
            out["result"] = "alive"
            out["detail"] = f"模型件 {len(res.paths)} 件在场（真装载在桥件）"
        return out
    transport = transport or _curl_get_transport
    headers = {"User-Agent": "sih-seats/1"}
    if res.api_key:
        headers["Authorization"] = f"Bearer {res.api_key}"
    url = res.base_url + schema["probe_path"]
    blocked = _guard_url_block(url)
    if blocked:
        out["result"], out["detail"] = "端点报错", blocked
        return out
    try:
        status, body = transport(url, headers, int(schema["probe_timeout_seconds"]))
    except _Unreachable as e:
        out["result"], out["detail"] = "端点不可达", _scrub(str(e), res.api_key)
        return out
    if status == 200:
        out["result"], out["detail"] = "alive", f"GET {schema['probe_path']} 200"
        return out
    if status in schema["auth_error_status"]:
        t = _auth_error_text(body, list(schema["auth_error_fields"]))
        marks_e = [m.lower() for m in schema["key_expired_marks"]]
        marks_i = [m.lower() for m in schema["key_invalid_marks"]]
        if any(m in t for m in marks_e):
            out["result"] = "钥匙过期"      # 过期优先判（真体 type 含 auth 也先判过期）
        elif any(m in t for m in marks_i) or not t:
            out["result"] = "钥匙无效"
        else:
            out["result"] = "钥匙无效"      # 401/403 本身即钥匙面失败；标记认不出的记原文摘要
        out["detail"] = _scrub(f"HTTP {status} {body[:120]}", res.api_key)
        return out
    out["result"] = "端点报错"
    out["detail"] = _scrub(f"HTTP {status} {body[:120]}", res.api_key)
    return out


# ==========================================================================
# 四、CLI 面（list／probe；绝不打印钥匙值）
# ==========================================================================
def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def _pad(s: str, width: int) -> str:
    """按显示宽右补空格（中日韩全角按 2 计），保表列对齐。"""
    w = sum(2 if ord(ch) > 0x2E80 else 1 for ch in s)
    return s + " " * max(0, width - w)


def cmd_list() -> int:
    doc = load_registry()
    schema = doc["schema"]
    print(f"席位注册件 {doc['_path'].relative_to(ROOT)}（指纹 {doc['_version']}）")
    print("".join(_pad(h, w) for h, w in
                  (("席位", 16), ("类别", 19), ("模型", 21), ("角色", 44),
                   ("钥匙env", 18), ("本地层", 32), ("解析", 15), ("缺席原因", 12))))
    absent = []
    for row in seat_rows(doc):
        res = resolve(row["name"], doc=doc)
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
    return emit("ok", {"version": doc["_version"], "seats": len(seat_rows(doc)),
                       "absent": absent}, 0)


def cmd_probe(argv: list[str]) -> int:
    only = None
    if len(argv) == 2 and argv[0] == "--seat":
        only = argv[1]
    elif argv:
        return emit("usage", "probe [--seat <名>]", 2)
    doc = load_registry()
    results: dict[str, str] = {}
    details: dict[str, str] = {}
    for row in seat_rows(doc):
        if only is not None and row["name"] != only:
            continue
        res = resolve(row["name"], doc=doc)
        p = probe(res, doc=doc)
        results[row["name"]] = p["result"]
        details[row["name"]] = p["detail"]
        print(f"{_pad(row['name'], 16)}{_pad(p['result'], 10)}{p['detail']}")
    if only is not None and only not in results:
        return emit("reject", f"未注册席位：{only!r}", 2)
    return emit("ok", {"probed": len(results), "results": results, "detail": details}, 0)


# ==========================================================================
# 五、自检（负例五型必须红得起来；全离线＋mock transport，不打真端点）
# ==========================================================================
def selftest() -> int:
    import io
    import tempfile
    from contextlib import redirect_stdout

    results: list[tuple[str, bool, str]] = []

    def rec(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), str(detail)))

    def capture(fn) -> str:
        buf = io.StringIO()
        with redirect_stdout(buf):
            fn()
        return buf.getvalue()

    base_text = REGISTRY.read_text(encoding="utf-8")
    doc = load_registry()
    offline_env = {OFFLINE_ENV: "1"}

    # 正例：装载即验与指纹
    rec("装载·注册件装载即验过＋指纹前缀 ms:",
        doc["_version"].startswith("ms:") and len(doc["_version"]) == 19)
    rec("装载·角色缺省席可解（chat 四席/eye-llm 同席）",
        default_seat("chat-decomposer", doc=doc) == default_seat("eye-llm", doc=doc)
        and default_seat("chat-worker", doc=doc) in
        [r["name"] for r in seat_rows(doc)])

    # ② enabled 的 openai 席位三级解析全空 → 缺席闭集原因如实（不静默）
    r2 = resolve("opencode-go", env=offline_env, doc=doc)
    rec("缺席·openai 席位三级全空如实报「端点未配置」（source=absent，不静默）",
        r2.source == "absent" and r2.absent_reason == "端点未配置" and not r2.base_url)
    r2b = resolve("minimax", env=offline_env, doc=doc)
    rec("缺席·minimax 端点在场钥匙缺席如实报「钥匙未配置」",
        r2b.source == "policy-default" and r2b.absent_reason == "钥匙未配置"
        and r2b.base_url.startswith("https://"))
    r2c = resolve("local-qwen", env=offline_env, doc=doc)
    rec("缺席·local-qwen 本地地址可进注册件缺省（policy-default 在场、不验钥匙）",
        r2c.source == "policy-default" and r2c.absent_reason == ""
        and r2c.base_url.startswith("http://127.0.0.1:"))

    # 旧 env 名兼容：legacy_env 映射到对应席位
    legacy_env = {"SIH_BASE_URL": "https://legacy.example/v1",
                  "SIH_MODEL": "legacy-model", "SIH_API_KEY": "k-legacy-secret"}
    r3 = resolve("opencode-go", env=legacy_env, doc=doc)
    rec("兼容·旧 SIH_* 名继续认（env 级旧名组命中，source=env）",
        r3.source == "env" and r3.base_url == "https://legacy.example/v1"
        and r3.model == "legacy-model" and r3.api_key == "k-legacy-secret")
    new_env = {"SIH_SEAT_OPENCODE_GO_BASE_URL": "https://new.example/v1",
               "SIH_SEAT_OPENCODE_GO_MODEL": "new-model",
               "SIH_SEAT_OPENCODE_GO_API_KEY": "k-new-secret"}
    r3b = resolve("opencode-go", env=new_env, doc=doc)
    rec("兼容·新名优先于旧名（SIH_SEAT_<名>_* 命中）",
        r3b.source == "env" and r3b.model == "new-model")
    rec("兼容·source 老词表映射（录音面 endpoint_source 兼容）",
        legacy_source("env", doc=doc) == "runtime-env"
        and legacy_source("policy-default", doc=doc) == "policy"
        and legacy_source("absent", doc=doc) == "unconfigured")

    # 本地私密层：夹具仓（tmp/core/law/model-seats.toml＋tmp/暗格）
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        (tdp / "core" / "law").mkdir(parents=True)
        (tdp / "core" / "law" / "model-seats.toml").write_text(base_text, encoding="utf-8")
        fdoc = load_registry(tdp / "core" / "law" / "model-seats.toml")
        (tdp / "eye-fixture.local.toml").write_text(
            '[llm]\nbase_url = "https://fixture.example/v1"\nmodel = "fixture-model"\n'
            'api_key = "k-fixture-secret"\n', encoding="utf-8")
        ftext = base_text.replace('local_file = "eye-secret.local.toml"',
                                  'local_file = "eye-fixture.local.toml"')
        (tdp / "core" / "law" / "model-seats.toml").write_text(ftext, encoding="utf-8")
        fdoc = load_registry(tdp / "core" / "law" / "model-seats.toml")
        rf = resolve("opencode-go", env={}, doc=fdoc)
        rec("三级·本地私密层命中（source=local-file，暗格三键全取）",
            rf.source == "local-file" and rf.base_url == "https://fixture.example/v1"
            and rf.model == "fixture-model" and rf.api_key == "k-fixture-secret")
        # ① 消费面引用未注册席位名 → fail-closed 拒
        try:
            resolve("no-such-seat", env={}, doc=fdoc)
            rec("负例①·引用未注册席位名必拒（fail-closed）", False, "未拒")
        except SeatsError:
            rec("负例①·引用未注册席位名必拒（fail-closed）", True)
        try:
            default_seat("roundtable", doc=fdoc)     # 未派席角色＝引用面同理拒
            rec("负例①·未派席角色必拒（roundtable 现空置）", False, "未拒")
        except SeatsError:
            rec("负例①·未派席角色必拒（roundtable 现空置）", True)

    # ⑤ 注册件 malformed（未知 kind／撞名／local-runner 带 auth_env）→ 装载拒
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        (tdp / "core" / "law").mkdir(parents=True)
        broken = {
            "未知 kind": base_text.replace('kind = "openai-compatible"\nmodel = "deepseek-v4.1-flash"',
                                            'kind = "anthropic-magic"\nmodel = "deepseek-v4.1-flash"', 1),
            "同名撞": base_text + '\n[[seat]]\nname = "opencode-go"\nkind = "openai-compatible"\n'
                                 'model = "x"\nroles = ["engine"]\nenabled = true\n',
            "local-runner 带 auth_env": base_text.replace(
                'name = "chat-tower"\nkind = "local-runner"',
                'name = "chat-tower"\nkind = "local-runner"\nauth_env = "SHOULD_NOT_EXIST"', 1),
            "角色越闭集": base_text.replace('roles = ["chat-decomposer", "chat-worker", "eye-llm"]',
                                            'roles = ["chat-decomposer", "oracle"]', 1),
            "缺省席指未注册席位": base_text.replace('chat-decomposer = "opencode-go"',
                                                 'chat-decomposer = "ghost-seat"', 1),
        }
        for label, text in broken.items():
            p = tdp / "core" / "law" / "model-seats.toml"
            p.write_text(text, encoding="utf-8")
            try:
                load_registry(p)
                rec(f"负例⑤·malformed 装载必拒（{label}）", False, "未拒")
            except SeatsError:
                rec(f"负例⑤·malformed 装载必拒（{label}）", True)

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
    # list/probe 真跑输出断言（夹具仓：钥匙来自夹具暗格）
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        (tdp / "core" / "law").mkdir(parents=True)
        (tdp / "eye-fixture.local.toml").write_text(
            '[llm]\nbase_url = "https://fixture.example/v1"\nmodel = "fixture-model"\n'
            'api_key = "k-fixture-secret"\n', encoding="utf-8")
        (tdp / "core" / "law" / "model-seats.toml").write_text(
            base_text.replace('local_file = "eye-secret.local.toml"',
                              'local_file = "eye-fixture.local.toml"'), encoding="utf-8")
        fdoc2 = load_registry(tdp / "core" / "law" / "model-seats.toml")
        leak = False
        for row in seat_rows(fdoc2):
            r = resolve(row["name"], env={}, doc=fdoc2)
            leak = leak or ("k-fixture-secret" in repr(r))
            pv = probe(r, doc=fdoc2,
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
    if argv[:1] == ["list"]:
        return cmd_list()
    if argv[:1] == ["probe"]:
        return cmd_probe(argv[1:])
    print(__doc__.splitlines()[0])
    print("用法：python3 py/seats.py list｜probe [--seat <名>]｜--selftest", file=sys.stderr)
    return emit("usage", "list／probe／--selftest", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
