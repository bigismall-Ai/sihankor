"""boot.py —— 唯一 bootstrap：找仓根、取逻辑路径句柄、按名找命令、按名牌跑设备。

通道口径（R77.1-1，P3-dehardcode-design.md §1.3）：
    * :func:`repo_root` —— 一律转发 root 设备现成的 ``resolve()``（显式 > env > cwd／module marker > 失败关闭；cwd 与 module 找到不同根即红）。本件**不存** marker 组合，也不猜父目录；
    * :func:`paths` —— 返回 :class:`pathreg.Registry` 句柄（逻辑键取路径的唯一通道）；
    * :func:`tool` —— 转发 ``cli_registry.locate(name)``，按名字给命令句柄；
    * :func:`call` —— 按名取句柄后起子进程跑该设备，回 ``{exit, stdout, stderr, last_json}``（desk 转发至此，只此一份实现）。

本件唯一的字面锚是 root 设备入口路径（见 :data:`ROOT_DEVICE_ENTRY_REL` 自带 evidence）；
共享库 pathreg 的落位只由 root 设备知道。本件**不登记**任何领域的文件名常量——
裸文件名住它所属设备的模块里。本件不是 CLI（无 ``__main__``），不上册。
"""
from __future__ import annotations

import importlib.util
import json, os, subprocess
import sys
from pathlib import Path

# 字面锚①（本件唯一）：root 设备入口，仓根相对位。
# evidence: R77.1-1「引导件定型后只许有一个字面锚——root 设备入口」；
#           root 设备（本位 card.toml／SPEC.md 在案）。
ROOT_DEVICE_ENTRY_REL = "toolkit/devices/root/src/root_resolver.py"

_ROOT_DEVICE_PREFIX = "_sih_root_device"
_ROOT_DEVICES: dict[str, object] = {}


def _root_device():
    """按字面锚向上找 root 设备入口，按文件位置装载该模块（同树只装一次）。

    不走 ``import root_resolver``：sys.path 里可能先有另一棵树的同名模块，按名取会
    认错树；本件只认自己向上找到的那一件。
    """
    here = Path(__file__).resolve()
    entry = None
    for cand in (here.parent, *here.parents):
        probe = cand / ROOT_DEVICE_ENTRY_REL
        if probe.is_file():
            entry = probe
            break
    if entry is None:
        raise SystemExit(
            f"root_device_not_found：从 {here.parent} 向上无 {ROOT_DEVICE_ENTRY_REL}")
    key = str(entry)
    module = _ROOT_DEVICES.get(key)
    if module is None:
        name = f"{_ROOT_DEVICE_PREFIX}:{len(_ROOT_DEVICES)}"
        spec = importlib.util.spec_from_file_location(name, entry)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        _ROOT_DEVICES[key] = module
    return module


def repo_root(start=None) -> Path:
    """仓根：一律转发 root 设备的 ``resolve()``（本件不存 marker、不自数层级）。

    ``start`` 缺省＝cwd／本模块位置两条按标志上行（root 设备判 cwd 与模块不同根即红）；
    给了 ``start`` 即以它为唯一起点（同一位置同时作 cwd 与模块锚）。
    """
    device = _root_device()
    if start is None:
        cwd, module_path = Path.cwd(), Path(__file__)
    else:
        origin = Path(start)
        cwd = origin.parent if origin.is_file() else origin
        module_path = cwd
    try:
        resolution = device.resolve(cwd=cwd, module_path=module_path)
    except device.ResolveError as exc:
        raise SystemExit(f"{exc.code}：{exc.message}")
    return Path(resolution["repo_root"])


def markers() -> dict:
    """root 设备自己的 canonical 标志件组合（``{layout: (rel, …)}``）。

    门面（desk）造沙箱时用这一套；本件不另存第二份组合（单一事实源＝root 设备）。
    """
    return {name: tuple(rels) for name, rels in _root_device().MARKER_SETS.items()}


def paths(root=None, registry_path=None):
    """逻辑路径句柄：``paths().get("core_law")``／``.join``／``.rel``。

    导入位由 root 设备告知（:func:`root_resolver.pathreg_source`），本件只插这一次。
    ``registry_path`` 只给「沙箱根复用真注册表」用（缺省＝root 下的注册表）。
    """
    device = _root_device()
    repo = Path(root).resolve() if root is not None else repo_root()
    entry = str(device.pathreg_source(repo))
    if entry not in sys.path:
        sys.path.insert(0, entry)
    import pathreg  # noqa: PLC0415  延迟导入：先有根，才知共享库落位
    if registry_path is not None:
        return pathreg.Registry(repo, registry_path=registry_path)
    return pathreg.Registry(repo)


def tool(name: str, root=None) -> dict:
    """按名字取命令句柄 ``{name, rel, path, interpreter}``；转发 ``cli_registry.locate``。"""
    import cli_registry  # noqa: PLC0415  py 家族同目录设备，延迟导入免环
    return cli_registry.locate(name, root=root)


def call(name: str, argv, env: dict | None = None) -> dict:
    """按名牌跑设备：句柄决定解释器与入口，cwd＝仓根；回四格读数。

    返回 ``{"exit": int, "stdout": str, "stderr": str, "last_json": dict|None}``；
    ``last_json``＝stdout 末行可解析 JSON（解析不了则 None，调用方按契约判断）。
    ``env`` 只并入**子进程**环境（沙箱根经环境变量给时用），句柄仍在当前进程按名取
    （否则沙箱根下没有命令件可定位）。
    """
    handle = tool(name)
    run_env = None
    if env is not None:
        run_env = dict(os.environ)
        run_env.update({str(k): str(v) for k, v in env.items()})
    proc = subprocess.run(
        [handle["interpreter"], str(handle["path"]), *[str(a) for a in argv]],
        cwd=str(repo_root()), env=run_env, capture_output=True, text=True)
    last_json = None
    for line in reversed(proc.stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        try:
            last_json = json.loads(text)
        except json.JSONDecodeError:
            continue
        break
    return {"exit": proc.returncode, "stdout": proc.stdout,
            "stderr": proc.stderr, "last_json": last_json}
