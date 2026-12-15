"""最小唤醒面（测试自足用）：先试真唤醒面，真面不在位才装最小桩。

卡上 acceptance_cmd 起的是裸进程（没有总台唤醒上下文，PYTHONPATH 只给设备 src）。
本件按「先找真面、找不到才退桩」办（照 guard/header-claims 等同族的成法）：
  ① 在 sys.path 与项目目录的子目录里按**文件名**找唤醒面（含 desk_wake.py／boot.py
     的那一层），找到就用真 boot 建路径面并唤醒，并把导入面目录集补齐——相对路径、
     法源取位、runtime／装配器导入一律走真 registry／真登记面；
  ② 找不着才装最小桩（只给取位函数），桩里的位置落临时目录，不替被测逻辑做判断。
"""
from __future__ import annotations

import os
import sys
import tempfile
import types
from pathlib import Path

_ROOT = Path(tempfile.mkdtemp(prefix='wake-face-'))


def _project_root() -> Path:
    """项目目录：唤醒者给的环境优先，缺省按当前目录（卡上验收命令 cwd＝仓根）。"""
    return Path(os.environ.get('SIH_DESK_PROJECT_DIR') or Path.cwd()).resolve()


def _face_dir(root: Path) -> Path | None:
    """按文件名找唤醒面所在目录（不写死位置串：只看目录里有没有那两件）。"""
    candidates = [Path(entry) if entry else Path.cwd() for entry in sys.path]
    candidates.append(root)
    for base in candidates:
        try:
            if (base / 'desk_wake.py').is_file() and (base / 'boot.py').is_file():
                return base
            if not base.is_dir():
                continue
            for child in base.iterdir():
                if child.is_dir() and (child / 'desk_wake.py').is_file() \
                        and (child / 'boot.py').is_file():
                    return child
        except OSError:
            continue
    return None


def _add_surface(dirs) -> None:
    for entry in dirs:
        if entry not in sys.path:
            sys.path.append(entry)


def _try_real() -> bool:
    root = _project_root()
    try:
        import desk_wake

        if desk_wake.is_awake():
            import boot

            _add_surface(boot.import_surface_dirs(root))
            return True
    except Exception:
        pass
    face = _face_dir(root)
    if face is None:
        return False
    try:
        if str(face) not in sys.path:
            sys.path.insert(0, str(face))
        import boot
        import desk_wake

        desk_wake.wake(project_dir=root, paths=boot.paths(root))
        _add_surface(boot.import_surface_dirs(root))
        if str(root) not in sys.path:
            sys.path.append(str(root))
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


def ensure() -> None:
    """真唤醒面先用；真面缺席才装最小桩（幂等）。"""
    if _try_real():
        return
    if 'desk_wake' not in sys.modules:
        sys.modules['desk_wake'] = _fake_desk_wake()
    if 'boot' not in sys.modules:
        sys.modules['boot'] = _fake_boot()
