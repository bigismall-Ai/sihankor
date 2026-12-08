#!/usr/bin/env python3
"""Pilot root resolver (ARCH-PREP P2-04).

Subset of the P3-03 design (root-design.md / drafts/root-compat.toml) for the
pilot packaging rehearsal. It resolves the repository root and the current
layout from: explicit CLI value > SIH_REPO_ROOT > cwd marker > module marker >
fail-closed. It never falls back to a guessed parent, the home directory or a
Git superproject, and it never repairs or creates anything.

Deliberate pilot limits (recorded in the P2-04 report):
    * toolkit/shared/pathreg is not created here (outside the P2-04 write
      scope); this resolver is pilot-local until the editor authorises the
      shared parser.
    * Only the root-resolution subset is implemented. Path-key resolution,
      alias emission and production consumers stay with P3-03/P5.
    * The four preserved environment variables are reported (set/blank only),
      never reinterpreted and never opened.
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
    "current": ("core/law/cli-registry.toml", "py/sih.py", "lean-toolchain"),
    "target": ("core/law/cli-registry.toml", "toolkit/registry.toml", "lean-toolchain"),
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
        if len(layouts) != 1:
            raise ResolveError(
                "layout_conflict",
                f"both layouts complete at {root}; declare SIH_LAYOUT or --layout",
                requested_root=requested_root, source=source,
                layouts=sorted(layouts),
            )
        chosen = next(iter(layouts))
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
