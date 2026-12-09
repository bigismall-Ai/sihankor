"""绊线（R143.6／B019）：总台造的沙箱里要找得到总台；runtime 非测试件不再数父目录。

两段：
  一（R143.2）变异布景补根设备与标记组——布景里根设备三件在场；沙箱内
     ``boot.repo_root()`` 解析到**沙箱根**（不是真仓根：变异门须判沙箱内文件，
     若解析到真仓＝变异杀不死＝假绿）。验收读数＝test_mutation_policy 的
     MutationComparisonSampled 在现布局转绿（本批实测：base 两红→改后该例绿）。
  二（R143.1）runtime 作用域**非测试**程序件不再数父目录找仓根、不再手写
     ``…"py"…`` 喂搜索路径——机械扫（白名单逐件带理由，见文件尾 WHITELIST）。

跑法（经总台跑测器；R143.3 起测试件不再支持裸跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>
  （files 含 "runtime/tests/test_runtime_bootstrap_forms.py"）
靶向单模块：cd runtime && env PYTHONPATH=../py:.. python3 -m unittest tests.test_runtime_bootstrap_forms -v
"""
from __future__ import annotations
import desk_wake as _wake
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import boot
RUNTIME_TREE = _wake.path('engine_runtime')
TESTS_DIR = _wake.path('tests')
KIT = TESTS_DIR / '_mutation_kit.py' if (TESTS_DIR / '_mutation_kit.py').is_file() else RUNTIME_TREE / 'tests' / '_mutation_kit.py'

def _load_kit():
    tests_home = str(KIT.parent)
    if tests_home not in sys.path:
        sys.path.insert(0, tests_home)
    import _mutation_kit
    return _mutation_kit

class SandboxCarriesRootDevice(unittest.TestCase):
    """R143.2①：布景里根设备与标记组在场（plain 布景逐件点）。"""

    def test_plain_stage_has_root_device_and_markers(self):
        kit = _load_kit()
        with tempfile.TemporaryDirectory(prefix='sih-sbx-pin-') as td:
            tmp = kit._stage('plain', Path(td))
            markers = boot.markers()
            have = {name: all(((tmp / rel).exists() for rel in rels)) for name, rels in markers.items()}
            self.assertTrue(any(have.values()), f'布景缺根标记组（两组都不全）：{have}；root device={(tmp / boot.ROOT_DEVICE_ENTRY_REL).exists()}')
            self.assertTrue((tmp / boot.ROOT_DEVICE_ENTRY_REL).is_file(), '布景缺 root 设备入口（boot 上行找不到总台）')

class SandboxRootIsSandboxRoot(unittest.TestCase):
    """R143.2①：沙箱内 boot.repo_root() ＝ 沙箱根（不是真仓根）。"""

    def test_boot_resolves_to_staged_root(self):
        kit = _load_kit()
        with tempfile.TemporaryDirectory(prefix='sih-sbx-pin2-') as td:
            tmp = kit._stage('plain', Path(td))
            probe = "import sys\nsys.path.insert(0, 'py')\nimport boot\nprint(boot.repo_root())\n"
            env = dict(os.environ)
            env.pop('SIH_REPO_ROOT', None)
            proc = subprocess.run([sys.executable, '-c', probe], cwd=str(tmp), capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(proc.returncode, 0, f'沙箱内 boot 起不来：rc={proc.returncode} stderr={proc.stderr[-200:]}')
            self.assertEqual(proc.stdout.strip(), str(tmp), '沙箱内根解析不等于沙箱根（指向真仓＝变异门假绿；解析落空＝总台没进沙箱）')
import re
_PATTERNS = ((re.compile('parents\\[\\s*[2-9]\\s*\\]'), '数父目录（parents[N≥2]）'), (re.compile('(\\.parent\\s*){2,}'), '连写 .parent'), (re.compile('\\b(REPO|ROOT)\\s*=\\s*[A-Za-z_][A-Za-z0-9_]*\\.parent\\b\\s*(#.*)?$'), '两步找仓根（VAR = VAR.parent）'), (re.compile('/\\s*[\\"\']py[\\"\']'), '手写 "py" 位置段'), (re.compile('/\\s*[\\"\']agents[\\"\']'), '手写 "agents" 位置段'))
_PREAMBLE_LINES = ('if (_cand / "py" / "boot.py").is_file():', 'if str(_cand / "py") not in _sys.path:', '_sys.path.insert(0, str(_cand / "py"))')
_WHITELIST = {'bin/sih': {'连写 .parent': '树锚（runtime 树内一级，非找仓根）：bin/sih 的树面插入，非本批 C1/C2 找根对象'}, 'sihruntime/engine.py': {'连写 .parent': '树锚（＝runtime 树根，非找仓根）：本件非 C1（树内相对），转写候统一批'}, 'sihruntime/exec_audit.py': {'连写 .parent': '树锚（＝runtime 树根）：reports/frozen 数据位在树内，非找仓根（agents 位已改 runtime_config 键）'}, 'bench/swebench/official_grade.py': {'两步找仓根（VAR = VAR.parent）': '树内一级（bench 目录→runtime 树，非找仓根）'}, 'proofs/chain-verify-family-faithful.py': {'两步找仓根（VAR = VAR.parent）': 'proofs 搬迁表逐件行受阻（验证器祖先/子行重叠红）——R143.4 先补行再转，转写顺延下一批', '手写 "py" 位置段': '同上：proofs 簇整簇顺延（ironbird/py 面），行落即转'}}

class NoParentCountingInRuntimeSources(unittest.TestCase):
    """runtime 非测试程序件：不数父目录找仓根、不手写 "py" 段（白名单逐件带理由）。"""

    def test_scan(self):
        violations: list[str] = []
        wl_hits: dict[str, set] = {f: set() for f in _WHITELIST}
        for path in sorted(RUNTIME_TREE.rglob('*.py')):
            rel = path.relative_to(RUNTIME_TREE).as_posix()
            if rel.startswith('tests/') or rel.startswith('.playground/') or rel.startswith('.sessions/') or (rel == '__init__.py'):
                continue
            allowed = _WHITELIST.get(rel, {})
            preamble_used: set[str] = set()
            text = path.read_text(encoding='utf-8', errors='replace')
            for lineno, raw in enumerate(text.splitlines(), 1):
                stripped = raw.strip()
                if stripped in _PREAMBLE_LINES:
                    if stripped in preamble_used:
                        violations.append(f'{rel}:{lineno} 登记前言行重复（每件各至多一段）')
                    preamble_used.add(stripped)
                    continue
                for pattern, label in _PATTERNS:
                    if pattern.search(raw):
                        if label in allowed:
                            wl_hits[rel].add(label)
                            break
                        violations.append(f'{rel}:{lineno} {label}：{stripped[:100]}')
            unused = [lbl for lbl in allowed if lbl not in wl_hits[rel]]
            if unused:
                violations.append(f'{rel} 白名单空转（例外已消失，请从册删）：{unused}')
        self.assertEqual(violations, [], 'runtime 非测试件仍有数父目录找仓根／手写 "py" 段（改登记形/树锚形，确属例外进白名单并带理由）：\n' + '\n'.join(violations[:40]))
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_runtime_bootstrap_forms.py', 'env': {}, 'ledger': 'sandbox'}
