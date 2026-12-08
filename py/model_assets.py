"""模型资产装载校验（model_assets）——指纹清单的 py 面执法模块（runtime 面同文持有）。

判据住数据件（core/law/model-assets.toml）：结构／大小界／动作闭集全现读，
代码零闭集字面量。runtime 面同文持有件 runtime/bench/model_assets.py（py 不被
runtime import、runtime 不 import py——两根纪律；两面同读一份数据件不会漂成两本账）。

py 面消费链（照施工图 experiments/exp-model-assets-SPEC.md）：
  * 三 runner（chat_tower/chat_fill/chat_judge）：装载前守卫——仓外绝对路径＝
    退出码 3＋stderr 点名（env 覆盖机制保留，值须仓内相对或 SIH_MODELS_ROOT 根下）；
  * chat_entry 三桥（TowerBridge/FillBridge/JudgeBridge）：创建（懒启动一次）即对
    消费面验 sha256（进程内缓存不重复算）；缺件／指纹不符／仓外绝对路径＝拒载点名，
    缺席闭集照 chat 先例扩「指纹不符」值（chat_face_verified 的体）；
  * py/models.py（`sih models list/verify`）：全量对表。

chat 链模型件解析序（承三级解析先例＋接入件级＋清单缺省）：
  env（SIH_CHAT_*）＞ 接入件（.sih/keys.toml 接入段 files.<key>）＞ 本机暗格
  （eye-onnx.local.toml [chat-models]）＞ 参数件（core/law/chat-memory.toml
  [chat-models]；塔另有换装前 [c7] 共席位兜底）＞ 清单缺省。
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

REPO = repo_root(Path(__file__))               # 仓根（唯一 bootstrap 给，不数层级）
PATHS = _paths(REPO)
#: 法源件落点（缺省）。
DEFAULT_LAW = PATHS.join("core_law", "model-assets.toml")
#: 接入件与本机暗格（chat 链三级解析的中两级；机器本地件，缺件＝空册不猜）。
KEYS_PATH = PATHS.path("state_config_secrets")
DARK_PATH = PATHS.path("eye_local_darkroom")
#: 参数件缺省级（core_law 键下的 chat-memory.toml [chat-models]——runner 原链末位，缺省空）。
PARAMS_PATH = PATHS.join("core_law", "chat-memory.toml")

#: chat 链消费面接线表（env 名／接入段——接线住代码，判据值住法源件）。
#: legacy_c7＝塔席换装批 2026-10-28 前的 [c7] 共席位兜底（暗格级，chat 先例保留）。
CHAT_FACE_WIRING = {
    "tower": {"section": "chat-tower",
              "env": {"tower_onnx": "SIH_CHAT_TOWER_ONNX",
                      "tower_tok": "SIH_CHAT_TOWER_VOCAB"},
              "legacy_c7": ("onnx", "vocab")},     # [c7] 段键名（onnx/vocab→tower_onnx/tower_tok）
    "fill": {"section": "chat-fill",
             "env": {"fill_wiring": "SIH_CHAT_FILL_WIRING"}},
    "judge": {"section": "chat-judge",
              "env": {"cross_onnx": "SIH_CHAT_C7X_ONNX", "cross_tok": "SIH_CHAT_C7X_TOK",
                      "gate_onnx": "SIH_CHAT_GATE_ONNX", "gate_tok": "SIH_CHAT_GATE_TOK"}},
}


class ModelAssetError(Exception):
    """法源件不合口径（缺段／越闭集／自洽红）：装载面拒载 fail-closed。"""


# ══════════════════════════════════════════════════════════════════════
# 法源件装载（fail-closed）——与 runtime 面同文纪律
# ══════════════════════════════════════════════════════════════════════

_LAW_CACHE: dict[tuple, dict] = {}
_SHA_CACHE: dict[tuple, str] = {}


def _table(doc: dict, section: str) -> dict:
    value = doc.get(section)
    if not isinstance(value, dict):
        raise ModelAssetError(f"法源件缺 [{section}] 段（拒载 fail-closed）")
    return value


def _strlist(table: dict, key: str, where: str) -> list[str]:
    value = table.get(key)
    if not isinstance(value, list) or not value or \
            not all(isinstance(x, str) and x.strip() for x in value):
        raise ModelAssetError(f"法源件 [{where}].{key} 缺或不是非空字符串数组（闭集须现读）")
    if len(set(value)) != len(value):
        raise ModelAssetError(f"法源件 [{where}].{key} 有重复条目（闭集不许重复）")
    return list(value)


def load_law(path=None) -> dict:
    """装载并验口径（mtime 缓存——同版不重读；坏件即拒不猜）。"""
    law_path = Path(path) if path is not None else DEFAULT_LAW
    try:
        stat = law_path.stat()
        key = (str(law_path), stat.st_mtime_ns, stat.st_size)
    except OSError as exc:
        raise ModelAssetError(f"法源件不在盘：{law_path}（拒载 fail-closed）") from exc
    cached = _LAW_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        doc = tomllib.loads(law_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ModelAssetError(f"法源件读不了：{law_path}：{exc}") from exc

    model = _table(doc, "model")
    root_env = str(model.get("root_env") or "").strip()
    if not root_env:
        raise ModelAssetError("法源件 [model].root_env 缺（models 根 env 名须现读）")
    git_max = model.get("git_max_bytes")
    if isinstance(git_max, bool) or not isinstance(git_max, int) or git_max <= 0:
        raise ModelAssetError("法源件 [model].git_max_bytes 缺或不是正整数")
    git_suffixes = _strlist(model, "git_suffixes", "model")

    guard = _table(doc, "guard")
    absent_value = str(guard.get("absent_value") or "").strip()
    if not absent_value:
        raise ModelAssetError("法源件 [guard].absent_value 缺（守卫缺席值须现读）")

    verify = _table(doc, "verify")
    statuses = _strlist(verify, "statuses", "verify")
    outcome_keys = ("ok", "missing", "mismatch")
    outcomes = {k: str(verify.get(k) or "").strip() for k in outcome_keys}
    if not all(outcomes.values()):
        raise ModelAssetError(f"法源件 [verify] 缺三结局点名键 {list(outcome_keys)}")
    if set(outcomes.values()) - set(statuses) or len(set(outcomes.values())) != 3:
        raise ModelAssetError("法源件 [verify] 三结局键值不在 statuses 闭集内（或互相重复）")

    kind = _table(doc, "kind")
    kinds = _strlist(kind, "names", "kind")

    faces_raw = _table(doc, "faces")
    faces: dict[str, list[str]] = {}
    for name, roles in faces_raw.items():
        if not isinstance(roles, list) or not roles or \
                not all(isinstance(r, str) and r.strip() for r in roles):
            raise ModelAssetError(f"法源件 [faces].{name} 缺或不是非空角色数组")
        faces[str(name)] = [str(r) for r in roles]

    raw_assets = doc.get("asset")
    if not isinstance(raw_assets, list) or not raw_assets:
        raise ModelAssetError("法源件缺 [[asset]] 段（清单非空须现读）")
    assets: list[dict] = []
    seen_roles: set[str] = set()
    for raw in raw_assets:
        if not isinstance(raw, dict):
            raise ModelAssetError("法源件 [[asset]] 条目不是表")
        role = str(raw.get("role") or "").strip()
        rel = str(raw.get("path") or "").strip()
        asset_kind = str(raw.get("kind") or "").strip()
        in_git = raw.get("in_git")
        if not role or role in seen_roles:
            raise ModelAssetError(f"法源件 [[asset]] role 缺或重复：{role!r}")
        seen_roles.add(role)
        if asset_kind not in kinds:
            raise ModelAssetError(f"法源件 [[asset]] {role} 的 kind 越闭集：{asset_kind!r}")
        if not rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
            raise ModelAssetError(f"法源件 [[asset]] {role} 的 path 须仓内相对：{rel!r}")
        if not isinstance(in_git, bool):
            raise ModelAssetError(f"法源件 [[asset]] {role} 的 in_git 须为布尔")
        entry: dict = {"role": role, "path": rel, "kind": asset_kind, "in_git": in_git}
        if asset_kind == "file":
            size = raw.get("bytes")
            sha = str(raw.get("sha256") or "").strip()
            if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
                raise ModelAssetError(f"法源件 [[asset]] {role} 的 bytes 缺或不是正整数")
            if not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise ModelAssetError(f"法源件 [[asset]] {role} 的 sha256 须 64 位小写 hex")
            entry["bytes"], entry["sha256"] = size, sha
            if size > git_max and in_git:
                raise ModelAssetError(f"法源件 [[asset]] {role} bytes 越界却 in_git=true（大小界自洽红）")
            if in_git and not any(rel.endswith(sfx) for sfx in git_suffixes):
                raise ModelAssetError(f"法源件 [[asset]] {role} in_git=true 但后缀不在白名单闭集（自洽红）")
        elif in_git:
            raise ModelAssetError(f"法源件 [[asset]] {role} 目录件 in_git 必须 false")
        assets.append(entry)

    for face, roles in faces.items():
        unknown = [r for r in roles if r not in seen_roles]
        if unknown:
            raise ModelAssetError(f"法源件 [faces].{face} 引用清单外角色：{unknown}")

    law = {"root_env": root_env, "git_max_bytes": git_max,
           "git_suffixes": git_suffixes, "absent_value": absent_value,
           "statuses": statuses, "outcomes": outcomes, "kinds": kinds,
           "faces": faces, "assets": assets, "path": law_path}
    _LAW_CACHE[key] = law
    return law


# ══════════════════════════════════════════════════════════════════════
# 路径解析（守卫）＋指纹校验——与 runtime 面同文纪律
# ══════════════════════════════════════════════════════════════════════

def models_root(law: dict, env: dict | None = None) -> Path:
    """models 根：env（法源 [model].root_env 指名）＞仓根。"""
    value = str((env or {}).get(law["root_env"], "") or "").strip()
    return Path(value).resolve() if value else REPO


def _under_root(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def resolve_asset(law: dict, role: str, *, raw: str = "", root: Path | None = None) \
        -> tuple[Path | None, str | None]:
    """解析一件（raw 值＞清单缺省）＋守卫：仓外绝对路径＝点名拒载；相对＝锚根下。"""
    root = models_root(law) if root is None else root
    by_role = {a["role"]: a for a in law["assets"]}
    asset = by_role.get(role)
    if asset is None:
        return None, f"清单外角色：{role}（法源件 {law['path'].name} 不在册）"
    value = str(raw or "").strip()
    if not value:
        value = asset["path"]
    candidate = Path(value)
    if candidate.is_absolute() and not _under_root(candidate, root):
        return None, (f"仓外绝对路径拒载：{value}（角色 {role}）——"
                      "模型件定位只许仓内相对或 SIH_MODELS_ROOT 根下")
    return (root / value) if not candidate.is_absolute() else candidate, None


def _sha256(path: Path) -> str:
    stat = path.stat()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    cached = _SHA_CACHE.get(key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    _SHA_CACHE[key] = value
    return value


def verify_asset(law: dict, role: str, path: Path | None = None) -> dict:
    """逐件对表（动作闭集现读法源）：{role, path, kind, present, bytes, status, detail}。"""
    by_role = {a["role"]: a for a in law["assets"]}
    asset = by_role.get(role)
    if asset is None:
        raise ModelAssetError(f"清单外角色：{role}")
    outcomes = law["outcomes"]
    if path is None:
        path = resolve_asset(law, role)[0]
    row = {"role": role, "path": str(path), "kind": asset["kind"],
           "present": False, "bytes": None, "status": outcomes["missing"], "detail": ""}
    if not path.exists():
        row["detail"] = "缺件：不在盘"
        return row
    row["present"] = True
    if asset["kind"] == "dir":
        # 目录件：在场还要面内成员齐——缺成员＝缺件（点名缺哪个角色）
        prefix = asset["path"].rstrip("/") + "/"
        absent_members = [a["role"] for a in law["assets"]
                          if a["kind"] == "file" and a["path"].startswith(prefix)
                          and not (path / a["path"][len(prefix):]).exists()]
        if absent_members:
            row["detail"] = "缺件：目录成员不在盘（" + "、".join(absent_members) + "）"
            return row
        row["status"] = outcomes["ok"]
        return row
    size = path.stat().st_size
    row["bytes"] = size
    if size != asset["bytes"]:
        row["status"] = outcomes["mismatch"]
        row["detail"] = f"字节数不符：盘上 {size} ≠ 清单 {asset['bytes']}"
        return row
    sha = _sha256(path)
    row["sha256"] = sha
    if sha != asset["sha256"]:
        row["status"] = outcomes["mismatch"]
        row["detail"] = f"sha256 不符：盘上 {sha[:16]}… ≠ 清单 {asset['sha256'][:16]}…"
        return row
    row["status"] = outcomes["ok"]
    return row


def verify_all(law: dict, root: Path | None = None) -> list[dict]:
    """全量对表（`sih models list/verify` 的体）。"""
    root = models_root(law) if root is None else root
    rows = []
    for asset in law["assets"]:
        resolved, refusal = resolve_asset(law, asset["role"], root=root)
        if refusal or resolved is None:
            rows.append({"role": asset["role"], "path": asset["path"],
                         "kind": asset["kind"], "present": False, "bytes": None,
                         "status": law["outcomes"]["missing"], "detail": refusal or ""})
            continue
        rows.append(verify_asset(law, asset["role"], resolved))
    return rows


def verify_face(law: dict, face: str, *, root: Path | None = None,
                resolved: dict | None = None) -> list[str]:
    """消费面对表（桥装载即验的体）：红行点名（空表＝全绿）。"""
    root = models_root(law) if root is None else root
    face_roles = law["faces"].get(face)
    if face_roles is None:
        raise ModelAssetError(f"法源件 [faces] 无 {face!r} 面（闭集现读）")
    resolved = resolved or {}
    problems: list[str] = []
    for role in face_roles:
        raw = str(resolved.get(role, "") or "")
        path, refusal = resolve_asset(law, role, raw=raw, root=root)
        if refusal or path is None:
            problems.append(f"{role}：{refusal or '解析不出'}")
            continue
        row = verify_asset(law, role, path)
        if row["status"] != law["outcomes"]["ok"]:
            detail = f"（{row['detail']}）" if row["detail"] else ""
            problems.append(f"{role}：{row['status']}{detail}")
    return problems


def refuse_named(problems: list[str]) -> None:
    """拒载点名走 stderr（不污 stdout 协议行）。"""
    for line in problems:
        print(f"[model-assets] 拒载点名：{line}", file=sys.stderr, flush=True)


# ══════════════════════════════════════════════════════════════════════
# chat 链消费面（三 runner 守卫＋chat_entry 三桥装载即验共用的体）
# ══════════════════════════════════════════════════════════════════════

def _read_toml(path: Path) -> dict:
    """容错读（缺件/坏件＝空册——缺席路径不猜，机器本地件不红进程）。"""
    if not path.is_file():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, ValueError):
        return {}


def chat_raw_values(which: str, env: dict | None = None) -> dict[str, str]:
    """chat 链 raw 串解析（env＞接入件＞暗格 [chat-models]＞参数件＞塔 [c7] 兜底）。

    清单缺省不在本链（resolve_asset 的 raw 空时自取清单缺省）。
    """
    env = dict(os.environ if env is None else env)
    wiring = CHAT_FACE_WIRING[which]
    keys_doc = _read_toml(KEYS_PATH)
    files = keys_doc.get(wiring["section"], {}).get("files", {}) \
        if isinstance(keys_doc.get(wiring["section"]), dict) else {}
    dark_chat = _read_toml(DARK_PATH).get("chat-models", {})
    if not isinstance(dark_chat, dict):
        dark_chat = {}
    params_chat = _read_toml(PARAMS_PATH).get("chat-models", {})
    if not isinstance(params_chat, dict):
        params_chat = {}
    legacy = wiring.get("legacy_c7")
    dark_c7 = _read_toml(DARK_PATH).get("c7", {}) if legacy else {}
    if not isinstance(dark_c7, dict):
        dark_c7 = {}
    out: dict[str, str] = {}
    for role, env_name in wiring["env"].items():
        value = str(env.get(env_name, "") or "").strip()
        if not value:
            value = str(files.get(role, "") or "").strip()
        if not value:
            value = str(dark_chat.get(role, "") or "").strip()
        if not value:
            value = str(params_chat.get(role, "") or "").strip()
        if not value and legacy:
            key = legacy[0] if role == "tower_onnx" else legacy[1]
            value = str(dark_c7.get(key, "") or "").strip()
        out[role] = value
    return out


def chat_face_verified(which: str, *, env: dict | None = None, law_path=None) \
        -> tuple[dict | None, dict[str, Path], list[str]]:
    """chat 链消费面装载即验：解析（raw＞清单缺省）＋守卫＋指纹面校验。

    返回 (law|None, 逐角色锚定路径, 红行清单)。清单不在盘＝(None, {}, [点名串])——
    调用方按缺席处理（不崩链，如实退席）；红行非空＝拒载点名走 stderr 后缺席。
    """
    try:
        law = load_law(law_path)
    except ModelAssetError as exc:
        return None, {}, [f"指纹清单不可用：{exc}"]
    root = models_root(law, env)
    raw = chat_raw_values(which, env)
    resolved: dict[str, Path] = {}
    problems: list[str] = []
    for role, value in raw.items():
        path, refusal = resolve_asset(law, role, raw=value, root=root)
        if refusal or path is None:
            problems.append(refusal or f"{role}：解析不出")
        else:
            resolved[role] = path
    for line in verify_face(law, which, root=root,
                            resolved={r: str(p) for r, p in resolved.items()}):
        problems.append(line)
    return law, resolved, problems
