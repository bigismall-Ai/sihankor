"""最小唤醒面（测试自足用）：先试真唤醒面，真面不在位才装最小桩。

卡上 acceptance_cmd 起的是裸进程（没有总台唤醒上下文，PYTHONPATH 只给设备 src）。
本件按「先找真面、找不到才退桩」办：
  ① 在 sys.path 里按**文件名**找唤醒面（含 desk_wake.py／boot.py 的那一层），
     找到就用真 boot 建路径面并唤醒——相对路径与法源取位一律走真 registry；
  ② 找不着才装最小桩（只给取位函数），桩里的位置落临时目录，不替被测逻辑做判断。

PEERS：设备在导入期会碰到的**同伴件**（别家的库／总台件）。真面在位且同伴可导入时
一律用真的；同伴缺席才装最小桩，只为让导入过关——本测试不覆盖调用同伴的那些路径。
"""
from __future__ import annotations

import os
import sys
import tempfile
import types
from pathlib import Path

_ROOT = Path(tempfile.mkdtemp(prefix='wake-face-'))

PEERS = ('context_assembler', 'desk_gateway',)


def _face_dir() -> Path | None:
    """按文件名找唤醒面所在目录（不写死位置串：只看目录里有没有那两件）。"""
    for entry in list(sys.path):
        base = Path(entry) if entry else Path.cwd()
        try:
            if (base / 'desk_wake.py').is_file() and (base / 'boot.py').is_file():
                return base
            for child in base.iterdir():
                if child.is_dir() and (child / 'desk_wake.py').is_file() \
                        and (child / 'boot.py').is_file():
                    return child
        except OSError:
            continue
    return None


def _try_real() -> bool:
    try:
        import desk_wake

        if desk_wake.is_awake():
            return True
    except Exception:
        pass
    face = _face_dir()
    if face is None:
        return False
    try:
        sys.path.insert(0, str(face))
        import boot
        import desk_wake

        root = Path(os.environ.get('SIH_DESK_PROJECT_DIR') or Path.cwd()).resolve()
        desk_wake.wake(project_dir=root, paths=boot.paths(root))
        return desk_wake.is_awake()
    except Exception:
        return False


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
    """真唤醒面先用；真面缺席才装最小桩；同伴件缺席才装同伴桩（幂等）。"""
    if not _try_real():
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
