"""pathreg —— 仓根发现与逻辑路径键解析的纯基础库（P3 试做）。

职责（照 P3-dehardcode-design.md §1.1）：只做「根＋逻辑键」——
读 ``core/paths.toml``、按 ``SIH_<KEY>`` 覆盖、路径规范化与包含检查、
缺件／冲突失败关闭。**不判政策、不写账、不调模型、不建软链。**

根解析语义复用 ``toolkit/devices/root/src/root_resolver.py`` 的 marker 组合与
fail-closed 口径（current/target 两套 marker；显式 > 环境 > cwd/module marker；
向上迭代 ``.parents`` 不取固定下标）。

失败关闭（一律抛 :class:`PathregError`，不回退猜）：
    * 键未在 ``core/paths.toml`` 登记；
    * 键 ``status=blocked``；
    * ``on_missing=fail`` 的键目标不存在；
    * 环境覆盖含 ``..``／NUL／反斜杠，或相对仓外而 ``allow_external=false``。
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

__all__ = [
    "PathregError",
    "RootResolution",
    "Registry",
    "registry",
    "resolve_root",
    "MARKER_SETS",
]

MARKER_SETS: dict[str, tuple[str, ...]] = {
    "current": ("core/law/cli-registry.toml", "py/sih.py", "lean-toolchain"),
    "target": ("core/law/cli-registry.toml", "toolkit/registry.toml", "lean-toolchain"),
}
REGISTRY_REL = PurePosixPath("core") / "paths.toml"


class PathregError(Exception):
    """失败关闭解析错误（键缺失／缺件／冲突／越界）。"""

    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


@dataclass(frozen=True)
class RootResolution:
    """根解析结果（不直接从库吐出裸字符串，见 root-design.md §3 末条）。"""

    repo_root: Path
    source: str
    layout: str
    marker_evidence: tuple[str, ...]

    @property
    def path(self) -> Path:
        return self.repo_root

    def __fspath__(self) -> str:
        return str(self.repo_root)


def _complete_layouts(root: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for layout, required in MARKER_SETS.items():
        if all((root / rel).is_file() for rel in required):
            found[layout] = list(required)
    return found


def _scan_up(start: Path) -> list[tuple[Path, dict[str, list[str]]]]:
    """从 ``start`` 起向上迭代 ``.parents``（不取固定下标）收集完整 marker 根。"""
    hits: list[tuple[Path, dict[str, list[str]]]] = []
    for cand in (start, *start.parents):
        layouts = _complete_layouts(cand)
        if layouts:
            hits.append((cand.resolve(), layouts))
    return hits


def _select(root: Path, layouts: dict[str, list[str]], declared: str | None,
            source: str) -> RootResolution:
    if declared is not None and declared not in layouts:
        raise PathregError(
            "layout_conflict",
            f"声明的布局 {declared!r} 在 {root} 不完整",
            layouts=sorted(layouts),
        )
    if declared is None:
        if len(layouts) != 1:
            raise PathregError(
                "layout_conflict",
                f"{root} 两套 marker 都完整；须声明 SIH_LAYOUT 或 layout",
                layouts=sorted(layouts),
            )
        chosen = next(iter(layouts))
    else:
        chosen = declared
    evidence = sorted({f"{layout}:{rel}" for layout, req in layouts.items() for rel in req})
    return RootResolution(root, source, chosen, tuple(evidence))


def _validate_root(path: Path, source: str, declared: str | None) -> RootResolution:
    try:
        root = path.resolve()
    except OSError as exc:  # pragma: no cover - 防御
        raise PathregError("root_not_found", f"无法解析 {path}: {exc}") from exc
    if not root.is_dir():
        raise PathregError("root_not_found", f"不是目录：{root}")
    layouts = _complete_layouts(root)
    if not layouts:
        raise PathregError("root_not_found", f"{root} 无完整 current/target marker 组合")
    return _select(root, layouts, declared, source)


def _env_root(raw: str, cwd: Path) -> Path:
    value = str(raw).strip()
    if not value:
        raise PathregError("root_not_found", "空白 SIH_REPO_ROOT 视为未设置")
    if "\x00" in value or "\\" in value:
        raise PathregError("invalid_input", "SIH_REPO_ROOT 含 NUL 或反斜杠")
    if ".." in PurePosixPath(value).parts:
        raise PathregError("invalid_input", "SIH_REPO_ROOT 含 '..'")
    path = Path(value)
    return path if path.is_absolute() else cwd / path


def resolve_root(explicit: str | None = None, env: dict | None = None,
                 cwd: str | Path | None = None, module_path: str | Path | None = None,
                 layout: str | None = None) -> RootResolution:
    """四级根解析：explicit > SIH_REPO_ROOT > cwd marker > module marker > 红。"""
    environ = dict(os.environ if env is None else env)
    cwd_path = Path(cwd if cwd is not None else Path.cwd()).resolve()
    module = Path(module_path if module_path is not None else __file__).resolve()

    declared = layout if layout is not None else environ.get("SIH_LAYOUT")
    declared = str(declared).strip() if declared is not None else ""
    declared = declared or None
    if declared is not None and declared not in MARKER_SETS:
        raise PathregError("invalid_input", f"未知布局 {declared!r}")

    if explicit is not None and str(explicit).strip():
        path = Path(str(explicit))
        if not path.is_absolute():
            path = cwd_path / path
        return _validate_root(path, "explicit", declared)

    raw_env = environ.get("SIH_REPO_ROOT")
    if raw_env is not None and str(raw_env).strip():
        return _validate_root(_env_root(raw_env, cwd_path), "env", declared)

    cwd_hits = _scan_up(cwd_path)
    module_hits = _scan_up(module.parent)
    cwd_roots = {root for root, _ in cwd_hits}
    module_roots = {root for root, _ in module_hits}
    if not cwd_hits and not module_hits:
        raise PathregError("root_not_found", "cwd/module 向上均无完整 marker")
    if cwd_hits and module_hits and cwd_roots != module_roots:
        raise PathregError("root_ambiguous",
                           "cwd 与模块位置找到不同根；只有显式根可裁定")
    hits = cwd_hits if cwd_hits else module_hits
    roots = {root for root, _ in hits}
    if len(roots) > 1:
        raise PathregError("root_ambiguous", "向上扫描到多个完整根")
    root, layouts = hits[0]
    return _select(root, layouts, declared, "cwd" if cwd_hits else "module")


class Registry:
    """``core/paths.toml`` 的只读解析句柄（按逻辑键取路径）。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.registry_path = self.root / REGISTRY_REL
        if not self.registry_path.is_file():
            raise PathregError(
                "registry_missing",
                f"逻辑路径源不存在：{self.registry_path}",
            )
        try:
            doc = tomllib.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise PathregError("registry_read", f"逻辑路径源读取失败：{exc}") from exc
        rows = doc.get("paths")
        if not isinstance(rows, list) or not rows:
            raise PathregError("registry_read", "逻辑路径源无 [[paths]] 行")
        self._rows = {str(row["id"]): row for row in rows if isinstance(row, dict) and "id" in row}

    # ---- 内部 ----
    def _row(self, key: str) -> dict:
        try:
            return self._rows[key]
        except KeyError as exc:
            raise PathregError("unknown_key", f"未登记逻辑键 {key!r}（core/paths.toml 无此 id）") from exc

    @staticmethod
    def _env_name(row: dict) -> str:
        return str(row.get("env") or "").strip() or ("SIH_" + str(row["id"]).upper())

    def _base_dir(self, row: dict) -> Path:
        # 进程内锚一律落回本 Registry 的仓根：repo/cwd/config 三基同根。
        return self.root

    @staticmethod
    def _validate_parts(parts: tuple) -> None:
        for part in parts:
            text = str(part)
            if not text or text in (".", "..") or "/" in text or "\\" in text or "\x00" in text:
                raise PathregError("invalid_input", f"非法路径片段 {text!r}")

    def _resolve(self, row: dict) -> Path:
        if row.get("status") == "blocked":
            raise PathregError(
                "blocked_key",
                f"逻辑键 {row.get('id')} 状态 blocked：{row.get('notes', '')}",
            )
        raw_env = os.environ.get(self._env_name(row))
        if raw_env is not None and str(raw_env).strip():
            value = str(raw_env).strip()
            if "\x00" in value or "\\" in value:
                raise PathregError("invalid_input", f"{self._env_name(row)} 含 NUL 或反斜杠")
            if ".." in PurePosixPath(value).parts:
                raise PathregError("invalid_input", f"{self._env_name(row)} 含 '..'")
            path = Path(value)
            if not path.is_absolute():
                path = self._base_dir(row) / path
            path = path.resolve()
            if not row.get("allow_external"):
                try:
                    path.relative_to(self.root)
                except ValueError as exc:
                    raise PathregError(
                        "outside_root",
                        f"{self._env_name(row)} 越出仓根：{path}",
                    ) from exc
            return path
        rel = str(row.get("current") or "")
        base = self._base_dir(row)
        return base.resolve() if rel in ("", ".") else (base / rel).resolve()

    # ---- 公开 API ----
    def get(self, key: str) -> Path:
        """取逻辑键的当前绝对路径；``on_missing=fail`` 的键缺件即红。"""
        row = self._row(key)
        path = self._resolve(row)
        if row.get("on_missing") == "fail" and not path.exists():
            raise PathregError(
                "missing_path",
                f"逻辑键 {key} 缺件：{path}（声明位 {row.get('evidence', '')}）",
            )
        return path

    def require(self, key: str) -> Path:
        """同 :meth:`get`（缺即红，错误消息带键与声明位）。"""
        return self.get(key)

    def optional(self, key: str) -> Path | None:
        """取逻辑键路径；缺件返回 ``None``（用于 ``on_missing=empty`` 的缓存类）。"""
        path = self._resolve(self._row(key))
        return path if path.exists() else None

    def join(self, key: str, *parts: str) -> Path:
        """目录键 + 相对名组合成绝对路径（文件级不单建键，见设计 §2.3）。"""
        self._validate_parts(parts)
        return self.get(key).joinpath(*parts)

    def rel(self, key: str, *parts: str) -> str:
        """目录键 + 相对名组合成**仓根相对 POSIX 串**（供 git 等需要相对名的面）。"""
        self._validate_parts(parts)
        current = PurePosixPath(str(self._row(key).get("current") or "."))
        joined = current.joinpath(*parts) if parts else current
        return joined.as_posix()


def registry(root: str | Path) -> Registry:
    """便捷构造：``registry(root)`` 等价 ``Registry(root)``。"""
    return Registry(root)
