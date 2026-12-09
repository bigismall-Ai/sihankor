"""CLI 注册表加载器（cli_registry）——机械读命令登记表（cli-registry.toml），格式校验失败关闭。

判据住注册表件与 RUL cli-registry（数据），本件只求值：不判「该不该收编」（裁定的事），
只判「写得合不合写法」（机械格式门）。sih、gates、guide 三个命令共用
同一读法（tide_poc 被多件 import 的同例），防三处各读各的漂成两本账。

按名取命令句柄走 :func:`locate`：注册表路径经逻辑键取（``core_law`` ＋本设备裸文件名），
布局段与仓根一律不手拼（R77.1-1／R77.1-3）。

本件不是 CLI（无 __main__），不上册——册上登记的是命令，不是模块。
"""
from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

REGISTRY_NAME = "cli-registry.toml"  # 裸文件名住本设备（R77.1-3）；目录段经键取


NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")  # 照裁定 slug 同款规矩：连字符小写
REQUIRED = ("name", "path", "usage", "in_gates")
OPTIONAL = ("note", "scope")
SCOPES = ("repo", "runtime")


def registry_path(root=None) -> Path:
    """注册表路径：经 ``paths.join("core_law", REGISTRY_NAME)`` 取（不手拼布局段）。"""
    import boot  # noqa: PLC0415  同目录引导件，延迟导入免环（boot 只在 tool() 里回头用本件）
    return boot.paths(root).join("core_law", REGISTRY_NAME)


def load(path: Path | None = None) -> tuple[list[dict], list[str]]:
    """读注册表 →（行列表, 问题清单）。问题清单非空即调用方红，失败关闭不猜。

    行 dict 键：name／path／usage／in_gates／note／scope（scope 缺省 "repo"）。
    ``path`` 缺省经 :func:`registry_path` 取（既有调用方``cr.load()``不受影响）。
    """
    path = registry_path() if path is None else Path(path)
    problems: list[str] = []
    rows: list[dict] = []
    if not path.is_file():
        return rows, [f"注册表缺件：{path}"]
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        return rows, [f"注册表 TOML 解析失败：{exc}"]
    if not str(doc.get("registry", {}).get("ruling", "")).strip():
        problems.append("[registry].ruling 缺——授权链指针必须有（指到法条裁定册同名裁定）")

    seen_names: set[str] = set()
    for i, raw in enumerate(doc.get("cli", []), start=1):
        tag = f"第 {i} 行 [[cli]]"
        keys = set(raw)
        missing = [k for k in REQUIRED if k not in raw]
        extra = sorted(keys - set(REQUIRED) - set(OPTIONAL))
        if missing:
            problems.append(f"{tag} 缺键 {missing}")
            continue
        if extra:
            problems.append(f"{tag} 多余键 {extra}（键闭集：{list(REQUIRED) + list(OPTIONAL)}）")

        name = str(raw["name"])
        if not NAME_RE.match(name):
            problems.append(f"{tag} name={name!r} 不合写法（连字符小写，照裁定 slug 同款）")
        if name in seen_names:
            problems.append(f"{tag} name={name!r} 重复")
        seen_names.add(name)

        rel = str(raw["path"])
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts or "\\" in rel or rel.startswith("/"):
            problems.append(f"{tag} path={rel!r} 必须是相对仓根的正斜杠路径、不越出仓")

        if not str(raw["usage"]).strip():
            problems.append(f"{tag} usage 为空（须从工具头注释首行机械抄）")
        if not isinstance(raw["in_gates"], bool):
            problems.append(f"{tag} in_gates 必须是真布尔（true/false），不收字符串")

        scope = raw.get("scope", "repo")
        if scope not in SCOPES:
            problems.append(f"{tag} scope={scope!r} 越闭集 {list(SCOPES)}（缺省 repo）")
        if scope == "runtime" and raw["in_gates"]:
            problems.append(f"{tag} scope=runtime 未收编，in_gates 必须 false")

        rows.append({"name": name, "path": rel, "usage": str(raw["usage"]),
                     "in_gates": raw["in_gates"], "note": str(raw.get("note", "")),
                     "scope": scope})
    if not rows:
        problems.append("注册表零行——仓内 CLI 必须全部在册（RUL cli-registry）")
    return rows, problems


def find(rows: list[dict], name: str) -> dict | None:
    """按名取行；无此名返回 None（调用方自定报法）。"""
    for row in rows:
        if row["name"] == name:
            return row
    return None


def resolve_declared(rel: str, root=None) -> Path:
    """把**登记串**（注册表 ``path`` 栏等）解析成目标路径（只解析不查件）。

    与 :func:`locate` 同一读法（``paths.resolve_declared``）：登记串对不上任何
    逻辑键即红（``declared_unregistered``／``declared_ambiguous``），不许静默
    回退到「按仓根相对串直接拼」那种旧办法（R90.2②；R94.5⑤／路丙①）。
    供**三方共用同一读法**（sih／gates／guide）——防漂成两本账。
    """
    import boot  # noqa: PLC0415  同目录引导件，延迟导入免环
    paths = boot.paths(root)
    import pathreg  # noqa: PLC0415  共享库（boot.paths 已把它放进导入面）
    try:
        return paths.resolve_declared(rel)
    except pathreg.PathregError as exc:  # 失败关闭：登记串对不上键即红
        raise SystemExit(
            f"cli_registry.resolve_declared：登记串 {rel!r} 对不上逻辑键：{exc.message}"
            f"（{exc.code}）"
        ) from exc


def locate(name: str, root=None) -> dict:
    """按名字给命令句柄 ``{name, rel, path, interpreter}``；未登记／册不合写法即红。

    注册表路径与仓根经引导件（``boot.paths`` → root 设备 → 共享 pathreg）取，
    布局段零手拼；解释器暂为当前进程解释器（``sys.executable``）。

    ``path`` 栏按**登记串**解析（``resolve_declared``）——不许写运行期兜底：
    注册表串对不上任何逻辑键即红（``declared_unregistered``／``declared_ambiguous``），
    不许静默回退到「按仓根相对串直接拼」那种旧办法（R90.2②；R94.5⑤／路丙①）。
    """
    import boot  # noqa: PLC0415  同目录引导件，延迟导入免环
    paths = boot.paths(root)
    registry = paths.join("core_law", REGISTRY_NAME)
    rows, problems = load(registry)
    if problems:
        raise SystemExit(f"cli_registry.locate：注册表不合写法：{'；'.join(problems)}")
    row = find(rows, name)
    if row is None:
        where = paths.rel("core_law", REGISTRY_NAME)
        raise SystemExit(f"cli_registry.locate：未登记命令 {name!r}（{where} 无此行）")
    rel = str(row["path"])
    target = resolve_declared(rel, root=root)
    if not target.is_file():
        raise SystemExit(f"cli_registry.locate：命令件缺件 {rel}（解析位 {target}）")
    return {"name": name, "rel": rel, "path": target,
            "interpreter": sys.executable}


def docstring_first_line(py_path: Path) -> str | None:
    """机械抽一件 Python 文件头注释的首行（usage 的抄写源）。无 docstring 返回 None。"""
    try:
        text = py_path.read_text(encoding="utf-8")
    except OSError:
        return None
    parts = text.split('"""')
    if len(parts) < 3:
        return None
    for line in parts[1].strip().splitlines():
        if line.strip():
            return line.strip()
    return None
