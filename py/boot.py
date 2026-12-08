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


def assemble_import_surface(root=None) -> list[str]:
    """按**登记面**装配导入面（R114.2）：各设备 src 目录逐台装进 ``sys.path``。

    清单＝设备登记面（``toolkit/registry.toml``；只写「有哪几台、各自的 src 键」）；
    **位置一律按键表取**（经 pathreg）——本件不存任何仓内位置串，也不存第二本位置书。
    装配后**模块名不变**（``import lease`` 照旧可用）。

    装配面**恒含引导件自己的家**（R134.1）：目标布局下设备各归各的 ``src/``，引导件
    留在原家（R119(d) 永不搬）——登记面里没有任何键指向它，缺了这一条目标布局下
    ``import boot`` 一律落空（设备经入口／跑测器起也一样）。现布局下设备面**就是**
    这个目录，去重后输出与改前逐字节相同。家取本件运行时位置（不是字面位置串，
    不写死目录名）。

    登记面不在盘 ⇒ 装配面只含引导件的家（同上，恒含）。登记面在盘但某台的键
    不在册 ⇒ **红**（不静默少装）。
    """
    device = _root_device()
    repo = Path(root).resolve() if root is not None else repo_root()
    registry = device.device_registry_path(repo)
    import tomllib  # noqa: PLC0415  延迟导入：登记面不在盘时连它都不必装
    doc = tomllib.loads(registry.read_text(encoding="utf-8")) if registry is not None else {}
    devices = doc.get("devices")
    if registry is not None and not isinstance(devices, dict):
        raise SystemExit(f"device_registry_malformed：登记面无 [devices] 段：{registry}")
    reg = paths(repo) if registry is not None else None
    added: list[str] = []
    ensured: list[str] = []
    for name, key in sorted((devices or {}).items()):
        key_id = str(key)
        try:
            target = reg.get(key_id)
        except Exception as exc:  # 键不在册 ⇒ 这台装不了 ⇒ 红（不静默少装）
            raise SystemExit(
                f"import_surface_key_missing：登记面里的 {name!r} 用键 {key_id!r} 不在键表"
                f"（{exc}）——不许猜位置") from exc
        src_dir = target.parent if target.is_file() else target
        rel = str(src_dir)
        if rel not in sys.path:
            sys.path.append(rel)
            added.append(rel)
        ensured.append(rel)
    # 测试侧共享夹具的家（R125.3）：装**父目录**（＝`tests` 包根）——
    # 搬走的测试件按模块名照常 import（tests._tb_cli 等），不许到处拷副本。
    homes = doc.get("homes")
    if isinstance(homes, dict):
        for name, key in sorted(homes.items()):
            key_id = str(key)
            # 键不在册 ⇒ 红（不猜位置）；**键在册但该位在现布局不在盘** ⇒ 跳过
            # （夹具家是目标布局的家；现布局的夹具照旧可达）。
            try:
                rel_home = reg.rel(key_id)
            except Exception as exc:
                raise SystemExit(
                    f"import_surface_key_missing：登记面 [homes] 里的 {name!r} 用键"
                    f" {key_id!r} 不在键表（{exc}）——不许猜位置") from exc
            home = repo / rel_home
            if not home.is_dir():
                continue
            # 装**夹具家**（键值）与其**父目录**（＝`tests` 包根）：
            # `import _control_env` 要夹具家本身；`from tests._tb_cli import …` 要包根。
            for cand in (home, home.parent):
                rel = str(cand)
                if rel not in sys.path:
                    sys.path.append(rel)
                    added.append(rel)
                ensured.append(rel)
    # 引导件的家（R134.1，恒含·装在面尾）：本件所在目录（运行时事实，不是字面位置
    # 串、不写死目录名）。两步取，不在 ``__file__`` 上连写 ``.parent``（拦截器口径）。
    # 放**面尾** ⇒ 目标布局下真入口实现（cli/src）先于老位薄壳被找到，不发生遮蔽；
    # 现布局下设备面就是这个目录 ⇒ 去重后输出与改前逐字节相同。
    here = Path(__file__).resolve()
    boot_home = str(here.parent)
    ensured.append(boot_home)
    if boot_home not in sys.path:
        sys.path.append(boot_home)
        added.append(boot_home)
    # 幂等：两次调用装完的面相同（本轮新增的目录只在第一次进 sys.path）。
    # 去重（同一目录多台设备共用时只留一次）＋**祖先已装则跳过**（子目录不重复装）
    # ——装配面是**目录集**，不是逐台清单；现布局下它仍只含设备面那一个目录。
    out: list[str] = []
    for item in ensured:
        path = Path(item)
        if any(path == Path(seen) or _is_under(path, Path(seen)) for seen in out):
            continue
        out.append(item)
    return out


def _is_under(child: Path, parent: Path) -> bool:
    """child 是否在 parent 之下（逐段比，不解析符号链接）。"""
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def import_surface_dirs(root=None) -> list[str]:
    """**导入面目录集**＝装配面装好的那些目录（按登记面取，不逐键拼）。

    入口（转发壳）与跑测器起子进程时，``PYTHONPATH`` ＝ 仓根 ＋ **本目录集** ＋
    各自的固定通道——现布局下本目录集＝``py/``（设备都在 py 面），目标布局下＝
    各设备 ``src/`` 目录（模块名不变，R114.2）。
    """
    return [str(p) for p in assemble_import_surface(root)]


def device_registry_path(root=None) -> Path | None:
    """设备登记面（``toolkit/registry.toml``）的绝对路径；不在盘即 ``None``。

    位置由 root 设备的 marker 组给出（唯一出处）；本件不存位置串。
    """
    device = _root_device()
    repo = Path(root).resolve() if root is not None else repo_root()
    return device.device_registry_path(repo)


def entry_file(key: str, root=None) -> Path:
    """按登记键取**入口件**的文件路径（位置一律按键表取，经 pathreg）。

    入口件的两处启动位（老位转发壳／顶层 ``sih``）都经本函数取同一把钥匙。
    """
    reg = paths(root)
    return reg.get(key)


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
