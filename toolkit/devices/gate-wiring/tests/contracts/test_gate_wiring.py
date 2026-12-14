"""接门批考题面（gate-wiring）——五型：接门后断链数下降且逐项可点名／门真执行／反向摘锚／留红不消失／登记闭集纪律不破。

法源面：core/law/enforcement-registry.toml（登记册三态与机核钉）
判据面：core/law/gate-wiring.toml（钉面／执法面／留红码闭集）
执法面：py/gate_wiring.py（接门核验器）、py/runtime_tests.py（真机运行时门）
python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


五型（先红后绿，每型必须红得起来）：
  ① 断链数下降且逐项可点名：接门批后接门批桶断链数 ≤ 接门批前，且每条断链行带留红码可点名；
  ② 抽验门真实执行（正向）：机核钉的法 ID 真身在该门钉面件里，执法点落在该门执法面内；
  ③ 反向：摘锚→红（复原绿）——把某条机核钉摘掉／改坏，覆盖面查必红；
  ④ 档二留红项如实出现在红清单（不消失不硬绿）：留红行仍在 broken 面且带闭集留红码；
  ⑤ 登记闭集纪律不破（越值拒载照旧）：覆盖面册越值／闭集外留红码／越闭集键皆拒载。
"""
from __future__ import annotations
import desk_wake as _wake
import copy
import json
import re
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
import desk_gateway as _desk
import cli_registry as cr
import gate_wiring as gw
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
REGISTRY = _wake.path('core_law') / 'enforcement-registry.toml'
WIRING = _wake.path('core_law') / 'gate-wiring.toml'
BEFORE = {'broken_total': 74, 'redlist': 105, 'batch': 55}
#: 接门批桶内总数（接门数＋留红数）。**这个数会随登记册改**：2026-12-14 R40-INT5b
#: 由 82 改为 77——意图族五行（INT-08／13／14／19／20）broken→enforced（gate-selftest
#: 钉，不算机核接门），五条随之离开「接门数＋留红数」两列，桶内总数少五；不是放松。
BUCKET_TOTAL = 77
BATCH = '接门批'

def _registry() -> dict:
    return tomllib.loads(REGISTRY.read_text(encoding='utf-8'))

def _wiring() -> dict:
    return tomllib.loads(WIRING.read_text(encoding='utf-8'))

def _broken(doc: dict) -> list[dict]:
    return [e for e in doc.get('entry', []) if isinstance(e, dict) and e.get('status') == 'broken']

def _batch_items(doc: dict) -> list[dict]:
    return [e for e in _broken(doc) if e.get('deadline') == BATCH]

class GateWiringExam(unittest.TestCase):

    def test_broken_count_dropped_and_each_item_nameable(self):
        doc = _registry()
        broken = _broken(doc)
        self.assertLess(len(broken), BEFORE['broken_total'], f"断链总数未下降：{len(broken)} ≮ {BEFORE['broken_total']}")
        batch = _batch_items(doc)
        self.assertLess(len(batch), BEFORE['batch'], f"接门批桶断链数未下降：{len(batch)} ≮ {BEFORE['batch']}")
        for row in broken:
            self.assertTrue(row.get('fact_id'), '断链行缺 fact_id（不可点名）')
            self.assertIn('留红码=', str(row.get('note') or ''), f"{row.get('fact_id')} 断链行缺留红码（不可点名）")
        wired = [e for e in doc.get('entry', []) if e.get('status') == 'enforced' and any((gw.machine_nail_path(t.get('ref', '')) for t in e.get('tests') or [] if isinstance(t, dict)))]
        self.assertEqual(len(wired) + len(batch), BUCKET_TOTAL, '接门批桶内三分归属不守恒（接门数＋留红数 ≠ 桶内总数）')

    def test_machine_nails_are_real(self):
        wiring = _wiring()
        doc = _registry()
        cli_rows, problems = cr.load()
        self.assertFalse(problems, f'CLI 注册表装载即验红：{problems}')
        gates = gw.gate_names()
        self.assertEqual(gw.coverage_problems(wiring, doc, gates, cli_rows), [], '覆盖面查有红（机核钉不是真的）')
        wired = [e for e in doc.get('entry', []) if e.get('status') == 'enforced' and any((gw.machine_nail_path(t.get('ref', '')) for t in e.get('tests') or [] if isinstance(t, dict)))]
        self.assertGreaterEqual(len(wired), 5, '机核钉不足五条（抽验面太小）')
        for row in wired[:5] + wired[-5:]:
            fid = row['fact_id']
            nail = next((t for t in row['tests'] if gw.machine_nail_path(t.get('ref', ''))))
            path = gw.machine_nail_path(nail['ref'])
            text = (REPO / path).read_text(encoding='utf-8', errors='ignore')
            self.assertRegex(text, f'(?<![A-Za-z0-9-]){fid}(?![0-9])', f'{fid} 的法 ID 不在钉面件 {path} 里（门跑时没在跑该条）')

    def test_reverse_unanchor_turns_red(self):
        wiring = _wiring()
        doc = _registry()
        cli_rows, _ = cr.load()
        gates = gw.gate_names()
        self.assertEqual(gw.coverage_problems(wiring, doc, gates, cli_rows), [])
        bad = copy.deepcopy(doc)
        target = next((e for e in bad['entry'] if e.get('status') == 'enforced' and any((gw.machine_nail_path(t.get('ref', '')) for t in e.get('tests') or [] if isinstance(t, dict)))))
        target['tests'][0]['ref'] = 'core/law/agents-template.toml::摘锚坏样'
        self.assertTrue(gw.coverage_problems(wiring, bad, gates, cli_rows), '反向摘锚未变红（接线没真起作用）')
        self.assertEqual(gw.coverage_problems(wiring, doc, gates, cli_rows), [], '复原后仍红（复原失败）')

    def test_red_items_stay_in_redlist_with_code(self):
        doc = _registry()
        red_codes = set((_wiring().get('red') or {}).get('codes') or [])
        self.assertTrue(red_codes, '留红码闭集缺位')
        for row in _broken(doc):
            note = str(row.get('note') or '')
            self.assertIn('留红码=', note, f"{row.get('fact_id')} 留红行未带留红码")
            for code in note.split('留红码=')[1:]:
                code = code.split('——')[0].split('；')[0].strip()
                self.assertIn(code, red_codes, f"{row.get('fact_id')} 留红码越闭集：{code}")
            self.assertEqual(row.get('status'), 'broken')
        dist: dict[str, list[str]] = {}
        for row in _broken(doc):
            code = str(row.get('note') or '').split('留红码=')[1].split('——')[0].strip()
            dist.setdefault(code, []).append(row['fact_id'])
        self.assertTrue(dist, '留红分布为空（不可能——断链必留红）')

    def test_closed_set_still_rejects(self):
        raw = WIRING.read_text(encoding='utf-8')
        tampered = raw.replace('name = "真机运行时"', 'name = "真机运行时"\nbogus_key = "越值"', 1)
        tmp = Path('/tmp/_gw_tampered_wiring.toml')
        tmp.write_text(tampered, encoding='utf-8')
        _, problems = gw.load_law(tmp)
        self.assertTrue(problems, '覆盖面册越闭集键未被拒载（闭集纪律破了）')
        doc = _registry()
        bad_reg = copy.deepcopy(doc)
        row = next((e for e in bad_reg['entry'] if e.get('status') == 'broken'))
        row['note'] = str(row.get('note') or '') + ' 留红码=not-a-code'
        cli_rows, _ = cr.load()
        problems = gw.coverage_problems(_wiring(), bad_reg, gw.gate_names(), cli_rows)
        self.assertTrue(any(('留红码越闭集' in p for p in problems)), '留红码越闭集未被抓住（闭集纪律破了）')

class GateRunnerExam(unittest.TestCase):
    """门跑实证：接门两门真跑（真机运行时门跑钉面考题；接门门跑覆盖面核验）。"""

    def test_runtime_gate_runs(self):
        """门真跑经总台起（R177 唤醒面：设备不许自己找仓根，直接起子进程＝not_woken）。"""
        res = _desk.spawn({'tool': 'runtime-tests', 'argv': ['--stats'], 'timeout': 120})
        out = (res.get('streams') or {}).get('stdout') or ''
        self.assertEqual(res.get('device_exit_code'), 0, f'真机运行时门读数面红：{out[-400:]}')
        payload = json.loads([ln for ln in out.splitlines() if ln.startswith('{')][-1])
        self.assertGreaterEqual(payload['detail']['count'], 20, '钉面件数太少（覆盖面不够）')

    def test_wiring_gate_runs(self):
        """接门门真跑经总台起（同 test_runtime_gate_runs 的唤醒面口径）。"""
        res = _desk.spawn({'tool': 'gate-wiring', 'argv': [], 'timeout': 120})
        out = (res.get('streams') or {}).get('stdout') or ''
        self.assertEqual(res.get('device_exit_code'), 0, f'接门门红：{out[-400:]}')
        payload = json.loads([ln for ln in out.splitlines() if ln.startswith('{')][-1])
        self.assertGreaterEqual(payload['detail']['machine_nails'], 30, '机核钉太少')
        # 留红码行数＝broken 面各行皆有闭集留红码的现数。**这个数会随登记册改**：
        # 2026-12-14 R40-INT5b 由 30 改为 26——意图族五行 broken→enforced 后整行离
        # broken 面（「每条 broken 行必带留红码」另由 test_broken_count_dropped 逐行钉）。
        self.assertGreaterEqual(payload['detail']['red_coded'], 26, '留红码行太少')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
