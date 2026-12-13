"""最小唤醒面（测试自足用）：有真总台唤醒上下文就原样用真的，没有就装最小桩。

卡上 acceptance_cmd 起的是裸进程（没有总台唤醒上下文，PYTHONPATH 只给设备 src），
而设备件在导入期就要取位（desk_wake／boot）。测试要在这种裸进程里跑得起来，
就得自带一个只提供取位函数的最小唤醒面：它不替被测逻辑做任何判断，被测函数
一律走设备真实现；桩里的位置落临时目录，测试凡读位置常量都显式改成 tempfile 夹具。
"""
from __future__ import annotations

import sys
import tempfile
import types
from pathlib import Path

_ROOT = Path(tempfile.mkdtemp(prefix='wake-face-'))


PEERS = ('lean_sketch',)


def _segment(name) -> str:
    return str(name).replace('/', '-')


def _fake_desk_wake() -> types.ModuleType:
    module = types.ModuleType('desk_wake')
    module.project_dir = lambda start=None: _ROOT
    module.project_dir_str = lambda start=None: str(_ROOT)
    module.path = lambda key: _ROOT / _segment(key)
    module.path_unchecked = lambda key: _ROOT / _segment(key)
    module.path_join = lambda *parts: _ROOT.joinpath(*[_segment(p) for p in parts])
    module.rel = lambda *parts: '/'.join(str(p) for p in parts)
    module.resolve_declared = lambda path: _ROOT / _segment(path)
    module.optional = lambda key: _ROOT / _segment(key)
    module.is_awake = lambda: True
    module.wake = lambda **kwargs: {}
    module.provider = lambda: None
    return module


def _fake_boot() -> types.ModuleType:
    module = types.ModuleType('boot')
    module.__file__ = str(_ROOT / 'boot-face.py')

    def _tool(name, root=None):
        raise RuntimeError(f'唤醒桩没有命令登记面：{name}')

    module.tool = _tool
    module.repo_root = lambda start=None: _ROOT
    module.paths = lambda root=None, registry_path=None: None
    module.import_surface_dirs = lambda root=None: []
    module.device_registry_path = lambda root=None: None
    return module


def _fake_peer(name: str) -> types.ModuleType:
    """同伴依赖的最小桩：只为让导入过关；本测试不覆盖调用它的路径。"""
    module = types.ModuleType(name)

    def _missing(*args, **kwargs):
        raise RuntimeError(f'唤醒桩没有 {name} 的依赖面（本测试不覆盖该调用）')

    for attr in ('check', 'selftest', 'load_signature', 'Parser', 'tokenize',
                 'ExprError', 'tool', 'assemble', 'run'):
        setattr(module, attr, _missing)
    return module


def ensure() -> None:
    """真唤醒面已在位就直接用；否则本进程内装最小桩（幂等）。"""
    try:
        import desk_wake

        desk_wake.is_awake()
        import boot  # noqa: F401  真面在位，确认可导入
        return
    except Exception:
        pass
    if 'desk_wake' not in sys.modules:
        sys.modules['desk_wake'] = _fake_desk_wake()
    if 'boot' not in sys.modules:
        sys.modules['boot'] = _fake_boot()
    for name in PEERS:
        if name in sys.modules:
            continue
        try:
            __import__(name)
        except Exception:
            sys.modules[name] = _fake_peer(name)
