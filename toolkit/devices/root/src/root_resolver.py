#!/usr/bin/env python3
"""Root resolver —— 根判别的唯一实现（P3 通道定型，R77.1-1）。

根解析顺序：显式 CLI 值 > ``SIH_REPO_ROOT`` > cwd marker > module marker > 失败关闭。
cwd 与模块位置找到不同根即红；从不回退到猜父目录、家目录或 git 上级仓；从不修复
或创建任何东西。

本设备同时是共享库 ``pathreg`` 落位的唯一告知方（``PATHREG_SRC_REL``，本件唯一
布局字面锚）；引导件（只按 root 设备入口装载本件）不另存锚。
marker 组合（``MARKER_SETS``）是本设备 canonical 事实源，共享库不再复制一份。

保留环境变量只报告「设／空」，不重解释、不打开。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path, PurePosixPath

TOOL = "root"
VERSION = "pilot-root@draft-2026-12-08"

# 共享库 pathreg 的落位——root 设备里唯一的布局字面锚（R77.1-1）。
# 引导件（py/boot.py）与一切消费者都不许另存这份落位；它们只经本设备的
# pathreg_source()/resolve_paths() 取得导入位。
PATHREG_SRC_REL = "toolkit/shared/pathreg/src"

MARKER_SETS = {
    # 现布局三件标记：**已搬走的两件按搬家表的现位取**（搬家表 path-map.csv
    # 行 375：`py/sih.py` → `toolkit/devices/cli/src/sih.py`；行 276：
    # `lean-toolchain` → `core/formal/lean-toolchain`）。搬家把这两件搬走了，
    # 标记集却还指着老位 ⇒ 仓根判不出「现布局」（只判得出「目标布局」）——
    # 搬家带进来的坏，按现位恢复（不改组合的件数与语义）。
    "current": ("core/law/cli-registry.toml", "toolkit/devices/cli/src/sih.py",
                "core/formal/lean-toolchain"),
    # 目标布局：**两项都在原位**的结构件——法源侧命令登记册 ＋ 设备登记面。
    # `lean-toolchain` 已由搬家表迁去 `core/formal/`（领域数据、不是结构标记）；
    # 把它留作根标记要么钉住已搬位置、要么新加位置字面——两者都不许，故不列为标记。
    "target": ("core/law/cli-registry.toml", "toolkit/registry.toml"),
}
PRESERVED_ENV = (
    "SIH_MODELS_ROOT",
    "SIH_BENCH_ROOT",
    "SIH_LEDGER_HOME",
    "SIH_LEDGER_DB",
)


class ResolveError(Exception):
    """Fail-closed resolution error. ``code`` is a design fail code."""

    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False, sort_keys=True))
    return code


#: 设备登记面（目标布局的根标记件）的仓内相对位——登记在 marker 组里，本件是唯一出处。
DEVICE_REGISTRY_REL = "toolkit/registry.toml"


def device_registry_path(root: Path) -> Path | None:
    """设备登记面（``toolkit/registry.toml``）的绝对路径；不在盘即 ``None``。

    本件是登记面位置的唯一出处（引导件按它读「有哪几台」；位置本身仍按键表取）。
    """
    probe = Path(root) / DEVICE_REGISTRY_REL
    return probe if probe.is_file() else None


def complete_layouts(root: Path) -> dict[str, list[str]]:
    """Return {layout: tuple-of-required-markers} for layouts fully present."""
    found: dict[str, list[str]] = {}
    for layout, required in MARKER_SETS.items():
        if all((root / rel).is_file() for rel in required):
            found[layout] = list(required)
    return found


def scan_up(start: Path) -> list[tuple[Path, dict[str, list[str]]]]:
    """Walk upward without a fixed parents[N]; collect every complete root."""
    hits: list[tuple[Path, dict[str, list[str]]]] = []
    for cand in (start, *start.parents):
        layouts = complete_layouts(cand)
        if layouts:
            hits.append((cand.resolve(), layouts))
    return hits


def _select(root: Path, layouts: dict[str, list[str]], requested_root, source: str,
            declared: str | None) -> dict:
    if declared is not None and declared not in layouts:
        raise ResolveError(
            "layout_conflict",
            f"declared layout {declared!r} is not complete at {root}",
            requested_root=requested_root, source=source,
            layouts=sorted(layouts),
        )
    if declared is None:
        if len(layouts) == 1:
            chosen = next(iter(layouts))
        elif "current" in layouts:
            # 两组闭集齐时不红（R114.1／R119(e)）：设备登记面（toolkit/registry.toml）
            # 落地后，现布局与目标布局的标记件会同时在盘——这不是冲突，是「两把钥匙
            # 都在」；布局的判定归**键表的现位/目标位**（pathreg 逐键取），不在本件。
            # 显式声明（SIH_LAYOUT／--layout）仍然优先。
            chosen = "current"
        else:
            raise ResolveError(
                "layout_conflict",
                f"both layouts complete at {root}; declare SIH_LAYOUT or --layout",
                requested_root=requested_root, source=source,
                layouts=sorted(layouts),
            )
    else:
        chosen = declared
    evidence = sorted({f"{layout}:{rel}" for layout, req in layouts.items() for rel in req})
    return {
        "repo_root": str(root),
        "requested_root": requested_root,
        "source": source,
        "layout": chosen,
        "marker_evidence": evidence,
        "pathreg_version": VERSION,
    }


def _validate_root(path: Path, requested_root, source: str, declared: str | None) -> dict:
    try:
        root = path.resolve()
    except OSError as exc:
        raise ResolveError("root_not_found", f"cannot resolve {path}: {exc}",
                           requested_root=requested_root, source=source)
    if not root.is_dir():
        raise ResolveError("root_not_found", f"not a directory: {root}",
                           requested_root=requested_root, source=source)
    layouts = complete_layouts(root)
    if not layouts:
        raise ResolveError(
            "root_not_found",
            "no complete current/target marker combination",
            requested_root=requested_root, source=source,
        )
    return _select(root, layouts, requested_root, source, declared)


def _env_root(raw: str, cwd: Path, env: dict) -> Path:
    value = str(raw).strip()
    if not value:
        raise ResolveError("root_not_found", "blank SIH_REPO_ROOT is treated as unset")
    if "\x00" in value:
        raise ResolveError("invalid_input", "NUL byte in SIH_REPO_ROOT")
    if "\\" in value:
        raise ResolveError("invalid_input", "backslash in SIH_REPO_ROOT")
    posix = PurePosixPath(value)
    if ".." in posix.parts:
        raise ResolveError("invalid_input", "'..' is forbidden in SIH_REPO_ROOT")
    path = Path(value)
    if not path.is_absolute():
        path = cwd / path
    return path


def resolve(explicit: str | None = None, env: dict | None = None, cwd: str | Path | None = None,
            module_path: str | Path | None = None, layout: str | None = None) -> dict:
    env = dict(os.environ if env is None else env)
    cwd_path = Path(cwd if cwd is not None else Path.cwd()).resolve()
    module = Path(module_path if module_path is not None else __file__).resolve()

    declared = layout if layout is not None else env.get("SIH_LAYOUT")
    declared = str(declared).strip() if declared is not None else ""
    declared = declared or None
    if declared is not None and declared not in MARKER_SETS:
        raise ResolveError("invalid_input", f"unknown layout {declared!r}",
                           requested_root=None, source="explicit")

    if explicit is not None and str(explicit).strip():
        path = Path(str(explicit))
        if not path.is_absolute():
            path = cwd_path / path
        return _validate_root(path, str(explicit), "explicit", declared)

    raw_env = env.get("SIH_REPO_ROOT")
    if raw_env is not None and str(raw_env).strip():
        path = _env_root(raw_env, cwd_path, env)
        return _validate_root(path, str(raw_env), "env", declared)

    cwd_hits = scan_up(cwd_path)
    module_hits = scan_up(module.parent)
    cwd_roots = {root for root, _ in cwd_hits}
    module_roots = {root for root, _ in module_hits}
    if not cwd_hits and not module_hits:
        raise ResolveError("root_not_found", "no marker found from cwd or module location",
                           requested_root=None, source="cwd")
    if cwd_hits and module_hits and cwd_roots != module_roots:
        raise ResolveError(
            "root_ambiguous",
            "cwd and module marker found different roots; only --repo-root may decide",
            requested_root=None, source="cwd",
        )
    hits = cwd_hits if cwd_hits else module_hits
    roots = {root for root, _ in hits}
    if len(roots) > 1:
        raise ResolveError("root_ambiguous", "multiple complete roots on the upward scan",
                           requested_root=None, source="cwd")
    root, layouts = hits[0]
    source = "cwd" if cwd_hits else "module"
    return _select(root, layouts, None, source, declared)


def pathreg_source(root: str | Path) -> Path:
    """共享 ``pathreg`` 包源码根（``.../shared/pathreg/src``）——本设备唯一告知位。"""
    return Path(root) / PATHREG_SRC_REL


def import_pathreg(root: str | Path):
    """把 ``root`` 树的 ``pathreg`` 放进导入面（幂等）并按名返回模块。"""
    entry = str(pathreg_source(root))
    if entry not in sys.path:
        sys.path.insert(0, entry)
    import pathreg  # noqa: PLC0415  延迟导入：先解根，才知共享库落位
    return pathreg


def resolve_paths(root: str | Path | None = None, explicit: str | None = None,
                  env: dict | None = None, cwd: str | Path | None = None,
                  layout: str | None = None):
    """一行转发到共享 ``pathreg``：解根后返回逻辑键句柄（唯一路径源）。

    设备若需「根 + 逻辑键」，经本函数取得 :class:`pathreg.Registry`；不自行找根、
    不把键表读成第二本账（P3-dehardcode-design.md §1.1/§1.2）。

    两种入口：``root`` 已给（调用方已知根，例如引导件 ``paths(root)``）即按显式根
    校验；未给则照四级顺序解根（显式 > env > cwd > module > 红）。
    """
    if root is not None:
        explicit = str(root)
    resolution = resolve(explicit=explicit, env=env, cwd=cwd, layout=layout)
    repo_root = Path(resolution["repo_root"])
    return import_pathreg(repo_root).Registry(repo_root)


def _parse_args(argv: list[str]) -> tuple[str, dict]:
    if not argv or argv[0] in ("-h", "--help"):
        return "help", {}
    command = argv[0]
    if command not in ("resolve", "doctor"):
        raise ResolveError("invalid_input", f"unknown command {command!r}")
    opts: dict = {"--repo-root": None, "--layout": None, "--out": None, "--json": False}
    i = 1
    while i < len(argv):
        token = argv[i]
        if token == "--json":
            opts["--json"] = True
            i += 1
            continue
        if token in ("-h", "--help"):
            return "help", {}
        if "=" in token and token.split("=", 1)[0] in opts:
            key, value = token.split("=", 1)
            opts[key] = value
            i += 1
            continue
        if token in opts:
            if i + 1 >= len(argv):
                raise ResolveError("invalid_input", f"missing value for {token}")
            opts[token] = argv[i + 1]
            i += 2
            continue
        raise ResolveError("invalid_input", f"unknown argument {token!r}")
    return command, opts


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        command, opts = _parse_args(argv)
    except ResolveError as exc:
        return emit("reject", {"code": exc.code, "message": exc.message, **exc.extra}, 2)
    if command == "help":
        print(__doc__)
        return emit("ok", {"usage": "root_resolver.py resolve|doctor [--repo-root DIR] "
                                  "[--layout current|target] [--out FILE] [--json]"}, 0)
    try:
        detail = resolve(explicit=opts["--repo-root"], layout=opts["--layout"])
    except ResolveError as exc:
        return emit("reject", {"code": exc.code, "message": exc.message, **exc.extra}, 1)
    if command == "doctor":
        env = os.environ
        detail = dict(detail)
        detail["environment"] = {
            key: {
                "set": bool(str(env.get(key, "")).strip()),
                "blank": key in env and not str(env.get(key, "")).strip(),
                "reinterpreted": False,
            }
            for key in PRESERVED_ENV
        }
        detail["doctor_read_only"] = True
    if opts["--out"]:
        out = Path(opts["--out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"schema": VERSION, "context": detail},
                                   ensure_ascii=False, sort_keys=True) + "\n",
                       encoding="utf-8")
        detail = dict(detail)
        detail["context_written"] = str(out)
    return emit("ok", detail, 0)


if __name__ == "__main__":
    sys.exit(main())
