"""coverage 自测：材料册读面（断言→公式）与铭牌孤儿门（三取一考卷）。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/coverage/tests

夹具落 tempfile；凡设备读模块级位置常量的，测试显式改成临时件，不读仓内册。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

import coverage  # noqa: E402

CLAIMS_OK = '''[[claim]]
id = "C1"
derived_to = ["F1", "F2"]

[[claim]]
id = "C2"
derived_to = ["F2"]
'''

CLAIMS_DUP = '''[[claim]]
id = "C1"
derived_to = ["F1"]

[[claim]]
id = "C1"
derived_to = ["F2"]
'''


class ClaimsLoadTest(unittest.TestCase):
    """材料册：断言→公式的映射真读出来；重复 id 就红。"""

    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.old = coverage.CLAIMS

    def tearDown(self):
        coverage.CLAIMS = self.old

    def _load(self, text):
        path = Path(self.td) / 'claims.toml'
        path.write_text(text, encoding='utf-8')
        coverage.CLAIMS = path
        return coverage.load_claims()

    def test_mapping_built_from_real_file(self):
        by_fact, errors = self._load(CLAIMS_OK)
        self.assertEqual(errors, [])
        self.assertEqual(by_fact, {'F1': ['C1'], 'F2': ['C1', 'C2']})

    def test_duplicate_claim_id_is_red(self):
        by_fact, errors = self._load(CLAIMS_DUP)
        self.assertTrue(any('断言 id 重复：C1' in e for e in errors), errors)
        self.assertEqual(by_fact, {'F1': ['C1'], 'F2': ['C1']})


class DeviceOrphanGateTest(unittest.TestCase):
    """铭牌考卷三取一：组件引用／有效值守面／sealed 真布尔；否则孤儿即红。"""

    def test_unreferenced_plate_is_orphan(self):
        problems, sealed = coverage.device_orphan_findings([{'id': 'ghost'}], set())
        self.assertEqual(sealed, [])
        self.assertTrue(any('设备孤儿' in p and 'ghost' in p for p in problems), problems)

    def test_referenced_plate_passes(self):
        problems, _sealed = coverage.device_orphan_findings([{'id': 'wired'}], {'wired'})
        self.assertEqual(problems, [])

    def test_sealed_true_passes_and_counts(self):
        problems, sealed = coverage.device_orphan_findings([{'id': 'museum', 'sealed': True}], set())
        self.assertEqual(problems, [])
        self.assertEqual(sealed, ['museum'])

    def test_sealed_string_is_not_true(self):
        problems, sealed = coverage.device_orphan_findings([{'id': 'sloppy', 'sealed': 'true'}], set())
        self.assertEqual(sealed, [])
        self.assertTrue(any('sealed 只认真布尔' in p for p in problems), problems)
        self.assertTrue(any('设备孤儿' in p for p in problems), problems)

    def test_known_watch_passes(self):
        problems, _sealed = coverage.device_orphan_findings(
            [{'id': 'watched', 'watch': 'gate:某门'}], set(), {'gate:某门'})
        self.assertEqual(problems, [])

    def test_unknown_watch_is_red(self):
        problems, _sealed = coverage.device_orphan_findings(
            [{'id': 'liar', 'watch': 'gate:没有这门'}], set(), {'gate:某门'})
        self.assertTrue(any('值守面不实' in p for p in problems), problems)
        self.assertTrue(any('设备孤儿' in p for p in problems), problems)


class EmitContractTest(unittest.TestCase):
    """末行单行 JSON 契约：状态与退出码原样带出。"""

    def test_emit_prints_one_json_line(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = coverage.emit('reject', {'problems': ['x']}, 1)
        self.assertEqual(code, 1)
        payload = json.loads(buffer.getvalue().strip().splitlines()[-1])
        self.assertEqual(payload['tool'], 'coverage')
        self.assertEqual(payload['status'], 'reject')
        self.assertEqual(payload['detail'], {'problems': ['x']})


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}
