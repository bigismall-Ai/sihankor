"""归属表的 dispatch 列与 AST 现算逐行一致（常设对表测试；第十一批更正十二第 4 条）。

为什么有这道：叠链会把某一路的归属改动冲掉（本批就发生过一次：两行 dispatch 被叠回
旧值），而归属表是「测试走总台」的账——账与现算不一致＝分类口径漂了，当场红。

判法：逐行取表里的测试件与 owner，按 R84.3 的三类口径用 AST 现算（只 import owner
这一个设备＝selftest；除 owner 外还 import 别的设备＝cross；不 import 任何设备＝
integration；共享／底座四件 boot／pathreg／desk／root_resolver 不算「别的设备」），
与表里的 dispatch 列比；**任一行不一致即红**。

「设备」的认法（本件修的正是这一处）：设备**只从登记面取**——登记面是「设备名 →
入口件的键」的那张键表，位置一律按键表现位取，取该入口件所在的**导入面目录**：
文件型键取父目录，包型键取包的父目录，目录型键取该目录本身。该目录里能按名 import
的（``*.py`` 干名、带 ``__init__.py`` 的子包名）就是**这台设备的模块名**。

设备**根目录**另算一处：导入面目录名为 ``src`` 时，设备根取它上一级，否则就是它自己。
归属按**根**认（最长前缀）——某台设备自己 ``tests`` 家里的件，也算这台设备的；
但能按名 import 的模块名只从导入面目录（``src``）里收，不从 ``tests`` 里收。

旧写法拿设备**目录名**当模块名（目录用连字符、模块用下划线，二者不通用），且 owner
只认新位前缀（老位写法一律解析成「无 owner」），两处都错，于是 dispatch 整列判歪。

owner 列 → 设备：``resolve_declared`` 认老位（键表里的老名段）与新位，取到实位后按
「落在哪台设备的根目录下」认设备；实位不在盘时，退一步拿所有者末段当**模块名**查同一
张 设备→模块 表。都不认 ⇒ 无设备 owner（真在盘又不属任何设备，如共享库／试验件）。

没有登记、没有导入面的设备目录（只有 ``tests``、没有 ``src`` 的那些）：设备身份由
**模块归属**决定，不由目录名决定——它们下面的件 import 的模块属于哪台登记设备，就算
哪台；目录本身不产生设备。

三个入口一律失败关闭：登记面不在盘、登记面无设备、同一模块名归两台设备 ⇒ 当场红。

跑法：经 runtime-tests 设备的 runner（逐件一进程、导入环境按键给）。
"""
from __future__ import annotations
import desk_wake as _wake
import ast
import csv
import tomllib
import unittest
from pathlib import Path
REPO = _wake.project_dir(Path(__file__))
SHARED = {'boot', 'pathreg', 'desk', 'root_resolver'}
BASE_OWNER = {'boot', 'pathreg', 'desk', 'root_resolver'}
#: 不是模块名的目录名（测试件的家／字节码缓存）：录进设备模块会让「谁 import 了测试家」判成跨设备。
NOT_A_MODULE = {'tests', '__pycache__'}
#: 设备的导入面目录若叫这个名字，设备根取它上一级（其余设备根＝导入面目录自己）。
SOURCE_DIR_NAME = 'src'
OWNER_TABLE_KEY = 'runtime_tests_config'
OWNER_TABLE_NAME = 'ownership.csv'

def _registry_devices() -> tuple[dict[str, Path], dict[str, Path]]:
    """登记面 → （设备名 → 导入面目录，设备名 → 设备根目录）。

    登记面位置由引导件给（不写路径字面）；登记面不在盘、没有设备 ⇒ 红（不静默当作
    「没有设备」而判出一堆 integration）。
    """
    import boot  # 引导件唯一出处（设备登记面位置由 root 设备的 marker 组给出）
    path = boot.device_registry_path(REPO)
    if path is None or not Path(path).is_file():
        raise AssertionError(f'设备登记面不在盘：{path}')
    devices = tomllib.loads(Path(path).read_text(encoding='utf-8')).get('devices')
    if not isinstance(devices, dict) or not devices:
        raise AssertionError(f'登记面无设备段：{path}')
    sources: dict[str, Path] = {}
    roots: dict[str, Path] = {}
    for name, key in devices.items():
        target = _wake.path(str(key))
        if target.is_file() or (target / '__init__.py').is_file():
            source = target.parent
        else:
            source = target
        source = source.resolve()
        sources[str(name)] = source
        roots[str(name)] = (source.parent if source.name == SOURCE_DIR_NAME else source).resolve()
    return sources, roots

def _device_modules(sources: dict[str, Path]) -> dict[str, str]:
    """模块名 → 设备名：设备导入面目录里**能按名 import**的那些名。

    一个模块名归两台设备 ⇒ 口径本身有歧义，当场红（不许挑一台算）。
    """
    out: dict[str, str] = {}
    for device, source in sorted(sources.items()):
        for child in sorted(source.iterdir()):
            if child.name in NOT_A_MODULE or child.name.startswith('.'):
                continue
            if child.is_file() and child.suffix == '.py' and child.stem != '__init__':
                name = child.stem
            elif child.is_dir() and (child / '__init__.py').is_file():
                name = child.name
            else:
                continue
            if name in SHARED:
                continue
            if out.get(name, device) != device:
                raise AssertionError(f'模块 {name!r} 同时归 {out[name]!r} 与 {device!r} 两台设备')
            out[name] = device
    return out

def _device_of(path: Path, roots: dict[str, Path]) -> str | None:
    """实位落在哪台设备的**根**目录下（取最长前缀）；不在任何设备下 ⇒ None。"""
    target = Path(path).resolve()
    best: str | None = None
    best_len = -1
    for device, root in roots.items():
        if target == root or root in target.parents:
            if len(root.parts) > best_len:
                best, best_len = device, len(root.parts)
    return best

def _import_roots(path: Path) -> set[str]:
    """件里 AST 的顶层 import 根名（相对 import 不计；解析失败即抛红）。"""
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.name.split('.', 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split('.', 1)[0])
    return out

def _declared_path(text: str) -> Path | None:
    """owner 串 → 实位（老位由键表的老名段认）；认不出任何键 ⇒ None。"""
    try:
        return _wake.resolve_declared(text)
    except Exception:  # 老位未登记／并列 ⇒ 当作「拿不到位」，交给模块名兜底
        return None

def _owner_devices(owner: str, roots: dict[str, Path],
                   modules: dict[str, str]) -> set[str]:
    """owner 列 → owner 设备名集合（空集＝该件无设备 owner）。"""
    text = owner.strip()
    if not text:
        return set()
    if text.startswith('cross-context:'):
        return {n.strip() for n in text.split(':', 1)[1].split('+')}
    path = _declared_path(text)
    if path is not None:
        device = _device_of(path, roots)
        if device is not None:
            return {device}
        if path.exists():
            return set()  # 真在盘但不属于任何设备（共享库／试验件等）
    # 老位兜底：只认末段的模块名（不许按目录名猜设备）
    bare = Path(text).stem if text.endswith('.py') else Path(text).name
    device = modules.get(bare)
    return {device} if device else set()

def _owner_shared_modules(owner: str, roots: dict[str, Path]) -> set[str]:
    """owner 列 → owner 侧共享库模块名（共享库自测件的 owner 模块）。"""
    text = owner.strip()
    if not text:
        return set()
    path = _declared_path(text)
    if path is None:
        return set()
    device = _device_of(path, roots)
    return {device} if device in SHARED else set()

def _classify(owner: str, roots_of_file: set[str], roots: dict[str, Path],
              modules: dict[str, str]) -> str:
    """按 R84.3 现算 dispatch（三类口径，与生成器同语义；设备身份一律按登记面）。"""
    imported = {modules[name] for name in roots_of_file if name in modules} - SHARED
    own = _owner_devices(owner, roots, modules)
    own_shared = _owner_shared_modules(owner, roots)
    if not imported:
        if own_shared and roots_of_file & own_shared:
            return 'selftest'
        if roots_of_file & BASE_OWNER:
            return 'selftest'
        return 'integration'
    if imported - own:
        return 'cross'
    if len(own) != 1:
        return 'cross'
    return 'selftest'

class OwnershipDispatchConsistencyTest(unittest.TestCase):
    """归属表 dispatch 列 vs AST 现算：逐行一致。"""

    def test_table_dispatch_matches_ast(self):
        table = _wake.path_join(OWNER_TABLE_KEY, OWNER_TABLE_NAME)
        self.assertTrue(table.is_file(), f'归属表不在盘：{table}')
        sources, roots = _registry_devices()
        modules = _device_modules(sources)
        rows = list(csv.DictReader(table.read_text(encoding='utf-8').splitlines()))
        self.assertGreater(len(rows), 0, '归属表读不出行')
        mismatches: list[str] = []
        checked = 0
        for row in rows:
            rel = (row.get('path') or '').strip()
            owner = (row.get('owner') or '').strip()
            declared = (row.get('dispatch') or '').strip()
            if not rel or not declared:
                continue
            target = _wake.resolve_declared(rel)
            if not target.is_file():
                continue
            checked += 1
            expected = _classify(owner, _import_roots(target), roots, modules)
            if expected != declared:
                mismatches.append(f'{rel}：表写 {declared}／现算 {expected}（owner={owner}）')
        self.assertGreater(checked, 0, '一行都没核（表与件路径对不上？）')
        self.assertEqual(mismatches, [], '归属表 dispatch 与 AST 现算不一致：\n  ' + '\n  '.join(mismatches))
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
