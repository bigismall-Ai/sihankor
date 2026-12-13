"""变异自证政策考题（law/mutation-policy，抄三样接入批 2026-11-15）——五问先红后绿。

一 盘点表生成＋「缺」清单：补缺前（变异目录空）非空；补齐后复扫为零（考题①）；
二 政策件装载即验：缺 [format]／[[face]] 段即拒载（考题②）；
三 变异对照实跑（抽三）：基线绿→应用变异→detects 的闸真红（考题③，抽 ruling/terms/symbols 三条便宜门；
    全量九条的实跑记录见 experiments/exp-borrow-three/INVENTORY.md §四）；
四 形态执法：缺头键／detects 越面集／锚不唯一——解析必红（A4）；
五 旧变异面零迁移：witness／guard 两旧面在真仓原样自检仍绿、政策以 builtin 收录不迁移（考题⑤）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

一切盘上读写只进 tempfile（照 test_enforcement_registry 先例：跑考题不改盘上法册）。
"""
from __future__ import annotations

import desk_wake as _wake
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import _mutation_kit as kit
SAMPLES = ('ruling', 'terms', 'symbols')

class InventoryAndMissing(unittest.TestCase):
    """一 盘点表＋缺清单：补缺前非空，补齐后为零。"""

    def test_inventory_rows_cover_every_enforced_entry(self):
        import tomllib
        doc = tomllib.loads(kit.REGISTRY.read_text(encoding='utf-8'))
        enforced = [e['fact_id'] for e in doc['entry'] if e.get('status') == 'enforced']
        rows = kit.inventory_rows()
        self.assertEqual(sorted((r['fact_id'] for r in rows)), sorted(enforced), '盘点表必须恰罩 enforced 条目（一行不少一行不多）')
        for r in rows:
            self.assertTrue(r['faces'], f"{r['fact_id']} 无执法面（enforced 必有钉）")
            for face, kind in r['kinds'].items():
                self.assertIn(kind, ('builtin', 'mutations'), f"{r['fact_id']} 面「{face}」证据形越闭集：{kind!r}")

    def test_missing_nonempty_before_fill_zero_after(self):
        with tempfile.TemporaryDirectory() as td:
            empty = Path(td) / 'mutations'
            empty.mkdir()
            before = kit.missing_faces(empty)
        self.assertTrue(before, '补缺前缺清单必须非空（政策断言有牙）')
        self.assertEqual(kit.missing_faces(), [], '补齐后复扫必须为零（考题①绿面）')

    def test_policy_problems_empty_on_real_state(self):
        self.assertEqual(kit.policy_problems(), [], '真仓政策全判读必须零红（面集对表＋证据在场＋锚唯一）')

class PolicyLoadFailClosed(unittest.TestCase):
    """二 装载即验：缺段拒载。"""

    def _tampered(self, drop: str) -> None:
        text = kit.POLICY.read_text(encoding='utf-8')
        import re
        pat = f'(?ms)^\\[{re.escape(drop)}\\]$.*?(?=^\\[|\\Z)' if drop != 'face' else '(?ms)^\\[\\[face\\]\\]$.*?(?=^\\[|\\Z)'
        bad = re.sub(pat, '', text, count=0 if drop == 'face' else 1)
        self.assertNotEqual(bad, text, f'夹具没剪掉段 {drop}')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'mutation-policy.toml'
            p.write_text(bad, encoding='utf-8')
            with self.assertRaises(kit.PolicyLoadError, msg=f'缺 [{drop}] 必须拒载（fail-closed）'):
                kit.load_policy(p)

    def test_missing_format_section_refused(self):
        self._tampered('format')

    def test_missing_face_section_refused(self):
        self._tampered('face')

    def test_missing_registry_section_refused(self):
        self._tampered('registry')

    def test_real_policy_loads(self):
        self.assertEqual(kit.load_policy()['registry']['schema'], 'mutation-policy@1')

class MutationComparisonSampled(unittest.TestCase):
    """三 变异对照实跑（抽三）：detects 的闸真红——基线先绿。"""

    def test_sampled_mutations_kill_their_gates(self):
        by_name = kit.mutations_by_name()
        for name in SAMPLES:
            self.assertIn(name, by_name, f'抽样变异 {name} 不在场')
            result = kit.run_mutation(by_name[name])
            self.assertEqual(result['baseline_rc'], 0, f'{name}：基线必须绿（否则红是环境不是变异）：{result}')
            self.assertNotEqual(result['mutated_rc'], 0, f'{name}：变异后必须红（闸杀不死＝假门）：{result}')

class FormatEnforcement(unittest.TestCase):
    """四 形态执法：坏料解析必红（A4）。"""

    def test_missing_detects_is_red(self):
        bad = 'mutation a bug with no detects line\ntarget core/law/terms.toml\n- cn = "计划"\n+ cn = "组件"\n'
        muts, problems = kit.parse_mutations(bad, 'bad.mutations')
        self.assertEqual(muts, [], '缺 detects 的变异不得入库')
        self.assertTrue(any(('detects' in p for p in problems)))

    def test_detects_outside_face_set_is_red(self):
        bad = 'mutation x\ndetects 不存在的门\ntarget core/law/terms.toml\n- cn = "计划"\n+ cn = "组件"\n'
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / 'bad.mutations').write_text(bad, encoding='utf-8')
            problems = kit.policy_problems(mutations_dir=d)
        self.assertTrue(any(('detects 越面集' in p for p in problems)))

    def test_non_unique_anchor_is_red(self):
        bad = 'mutation x\ndetects 词册\ntarget core/law/terms.toml\n- status = "proposed"\n- \n+ status = "stable"\n+ \n'
        text = _wake.path_join('core_law', 'terms.toml').read_text(encoding='utf-8')
        self.assertGreater(kit.count_block(text, ['status = "proposed"']), 1, '夹具自检：该块本就多次出现')
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / 'bad.mutations').write_text(bad.replace('- status = "proposed"\n- \n', '- status = "proposed"\n').replace('+ status = "stable"\n+ \n', '+ status = "stable"\n'), encoding='utf-8')
            problems = kit.policy_problems(mutations_dir=d)
        self.assertTrue(any(('出现' in p and '次' in p for p in problems)), f'锚不唯一必须红，实得：{problems}')

    def test_good_mutation_parses(self):
        muts, problems = kit.load_mutations()
        self.assertEqual(problems, [])
        faces = kit.load_policy()['face']
        declared = sum((1 for row in faces if row.get('kind') == 'mutations'))
        self.assertGreaterEqual(len(muts), declared, f'在册变异 {len(muts)} 条少于政策面册声明的 mutations 面 {declared} 个——地板随法源现算，不写死')

class OldSurfacesZeroMigration(unittest.TestCase):
    """五 旧变异面零迁移：builtin 收录、行为不变（真仓原样自检仍绿）。"""

    def test_witness_selftest_still_green(self):
        self.assertEqual(kit.old_surface_selftest(_wake.path("file_py_witness_py"), ['--selftest']), 0, 'witness 取反自检（旧变异面）必须原样绿——零迁移')

    def test_guard_selftest_still_green(self):
        self.assertEqual(kit.old_surface_selftest(_wake.path("file_py_guard_py"), ['--selftest']), 0, 'guard 删规则变异对照（旧变异面）必须原样绿——零迁移')

    def test_old_surfaces_registered_as_builtin_not_files(self):
        policy = kit.load_policy()
        faces = {r['name']: r for r in policy['face']}
        for name in ('见证', '词典守卫', '自检'):
            self.assertEqual(faces[name]['kind'], 'builtin', f'旧变异面 {name} 应以 builtin 收录（不强制迁移）')
class StagingHookPath(unittest.TestCase):
    """六 布景的钩子位随源仓登记（2026-12-13 R40-o3 批）：不写死旧位 py/hooks。"""

    def _cfg(self, where) -> str:
        proc = subprocess.run(['git', '-C', str(where), 'config', 'core.hooksPath'],
                              capture_output=True, text=True)
        return proc.stdout.strip()

    def test_git_clone_staging_uses_registered_hook_path(self):
        src = self._cfg(kit.ROOT)
        self.assertTrue(src, '源仓须登记 core.hooksPath（变异布景按它取钩子位）')
        self.assertTrue((kit.ROOT / src).is_dir(), f'源仓登记的钩子目录不在树：{src}')
        with tempfile.TemporaryDirectory(prefix='sih-mut-stage-') as td:
            tmp = kit._stage('git-clone', Path(td))
            self.assertEqual(self._cfg(tmp), src, '布景后的临时仓 core.hooksPath 须等于源仓登记值')
            self.assertTrue((tmp / src).is_dir(), '布景后的临时仓里该钩子目录须在树')

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
