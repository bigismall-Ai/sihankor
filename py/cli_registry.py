"""CLI 注册表加载器（cli_registry）——机械读 core/law/cli-registry.toml，格式校验失败关闭。

判据住注册表件与 RUL cli-registry（数据），本件只求值：不判「该不该收编」（裁定的事），
只判「写得合不合写法」（机械格式门）。py/sih.py、py/gates.py、py/guide.py 三方共用
同一读法（tide_poc 被多件 import 的同例），防三处各读各的漂成两本账。

本件不是 CLI（无 __main__），不上册——册上登记的是命令，不是模块。
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "core" / "law" / "cli-registry.toml"

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")  # 照裁定 slug 同款规矩：连字符小写
REQUIRED = ("name", "path", "usage", "in_gates")
OPTIONAL = ("note", "scope")
SCOPES = ("repo", "runtime")


def load(path: Path = REGISTRY) -> tuple[list[dict], list[str]]:
    """读注册表 →（行列表, 问题清单）。问题清单非空即调用方红，失败关闭不猜。

    行 dict 键：name／path／usage／in_gates／note／scope（scope 缺省 "repo"）。
    """
    problems: list[str] = []
    rows: list[dict] = []
    if not path.is_file():
        return rows, [f"注册表缺件：{path}"]
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        return rows, [f"注册表 TOML 解析失败：{exc}"]
    if not str(doc.get("registry", {}).get("ruling", "")).strip():
        problems.append("[registry].ruling 缺——授权链指针必须有（指到 core/law/rulings/ 同名裁定）")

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
