"""模型资产装载校验（model_assets）——指纹清单的 runtime 面执法模块。

判据住数据件（core/law/model-assets.toml）：结构／大小界／动作闭集全现读，
代码零闭集字面量（越闭集／缺段／自洽红＝ModelAssetError——fail-closed 拒载）。

三件套面（照施工图 experiments/exp-model-assets-SPEC.md）：
  * 守卫：模型件路径值须仓内相对或 SIH_MODELS_ROOT 根下——仓外绝对路径＝拒载点名；
  * 装载即验：桥创建时对清单验 sha256（一桥一验，进程内缓存不重复算）；
  * 对表：verify_all 逐件出判定（动作闭集现读法源），sih models verify 一眼对表。

py 面同文持有件 py/model_assets.py（runtime 不 import py——两根纪律；改判据＝改
法源件，两面同读一份数据件故不会漂成两本账）。
"""
from __future__ import annotations

import hashlib
import re
import sys
import tomllib
from pathlib import Path

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
REPO = boot.repo_root(Path(__file__))
#: 法源件落点（缺省；消费桥可经配置指认）。
DEFAULT_LAW = _PATHS.join("core_law", "model-assets.toml")


class ModelAssetError(Exception):
    """法源件不合口径（缺段／越闭集／自洽红）：装载面拒载 fail-closed。"""


# ══════════════════════════════════════════════════════════════════════
# 法源件装载（fail-closed：缺段／越闭集／自洽红即拒）
# ══════════════════════════════════════════════════════════════════════

_LAW_CACHE: dict[tuple, dict] = {}              # (path, mtime_ns, size) → law
_SHA_CACHE: dict[tuple, str] = {}               # (path, size, mtime_ns) → sha256（一桥一验不重算）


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
            # 大小界自洽（铁律三：界住本件，装载面机械执法）：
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
# 路径解析（守卫：仓外绝对路径＝拒载点名）＋指纹校验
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
    """解析一件（env/接入件给的 raw 值＞清单缺省）＋守卫。

    raw 为绝对路径且不在 models 根下 → (None, 点名串)——仓外绝对路径拒载；
    raw 为相对 → 锚在根下；raw 空 → 清单缺省路径。返回 (锚定路径, None)。
    """
    root = models_root(law) if root is None else root
    by_role = {a["role"]: a for a in law["assets"]}
    asset = by_role.get(role)
    if asset is None:
        return None, f"清单外角色：{role}（法源件 {law['path'].name} 不在册）"
    value = str(raw or "").strip()
    if not value:
        value = asset["path"]                        # 清单缺省（仓内相对）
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
           "present": False, "bytes": None, "status": outcomes["missing"],
           "detail": ""}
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
        row["status"], row["detail"] = outcomes["ok"], ""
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
    """全量对表（sih models list／verify 的体）：逐件一行，红点名缺件与指纹不符件。"""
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
    """消费面对表（桥装载即验的体）：逐角色验全，红行点名（空表＝全绿）。"""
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
    """拒载点名走 stderr（不污 stdout 末行 JSON）。"""
    for line in problems:
        print(f"[model-assets] 拒载点名：{line}", file=sys.stderr, flush=True)
