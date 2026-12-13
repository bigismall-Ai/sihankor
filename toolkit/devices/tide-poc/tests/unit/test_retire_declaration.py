"""退役申报考题（R40-L2，RUL npl03-07-retirement-landing 第二节）——删条目须显式申报。

对象：tide_poc 的退役申报面（load_retires／retire_findings／reconcile_identities）。
申报位住 core/law/rebases/*.toml 的 [[retire]]（fact_id／reason／ruling）。
红蓝两臂（全部内存夹具，零外部依赖）：
  ① 未申报的删除 → 红（「无未申报删除」这一道不放过）；
  ② 已申报且真删 → 过（三态 freed，账图对账不点它——账本无它的登记事件是正常的）；
  ③ 已申报却没删 → 红（退役申报无残留）；
  ④ 闸可杀：同一份基线，摘掉申报即被账图对账点名（放行来自申报，不是自证）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import tempfile
import unittest
from pathlib import Path
import tide_poc

RETIRED = {'reason': '甲第六节乙案整条退役', 'ruling': 'device-identity-by-mount'}

class RetireDeclarationTest(unittest.TestCase):

    def test_undeclared_removal_red(self):
        """① 未申报的删除：消失条目落在 undeclared，门必须红。"""
        fates = tide_poc.retire_findings(['NPL-99'], {'NPL-01'}, {})
        self.assertEqual(fates['undeclared'], ['NPL-99'])
        self.assertEqual(fates['stale'], [])
        self.assertEqual(fates['freed'], [])

    def test_declared_and_deleted_pass(self):
        """② 已申报且真删：三态全清，账图对账对退役条目不点名。"""
        fates = tide_poc.retire_findings(['NPL-99'], {'NPL-01'}, {'NPL-99': dict(RETIRED)})
        self.assertEqual(fates, {'undeclared': [], 'stale': [], 'freed': ['NPL-99']})
        baseline = {'NPL-99': ('alpha_normalized', 'si:' + 'a' * 16),
                    'NPL-01': ('alpha_normalized', 'si:' + 'b' * 16)}
        events = [{'type': 'formula_registered',
                   'payload': {'fact_id': 'NPL-01', 'identity': 'si:' + 'b' * 16}}]
        problems = tide_poc.reconcile_identities(baseline, events, {}, retired=set(fates['freed']))
        self.assertEqual(problems, [])

    def test_declared_but_not_deleted_red(self):
        """③ 已申报却没删：仍现条目落在 stale，门必须红。"""
        fates = tide_poc.retire_findings([], {'NPL-99'}, {'NPL-99': dict(RETIRED)})
        self.assertEqual(fates['stale'], ['NPL-99'])
        self.assertEqual(fates['undeclared'], [])
        self.assertEqual(fates['freed'], [])

    def test_reconcile_reds_without_declaration(self):
        """④ 闸可杀：同一条目，申报缺席即由账图对账点名（放行只来自申报）。"""
        baseline = {'NPL-99': ('alpha_normalized', 'si:' + 'a' * 16)}
        problems = tide_poc.reconcile_identities(baseline, [], {})
        self.assertEqual(len(problems), 1)
        self.assertIn('NPL-99', problems[0])

    def test_load_retires_reads_retire_rows_only(self):
        """申报位读法：只认 [[retire]] 三字段，[[rebase]] 不混进来。"""
        text = ('[[rebase]]\nfact_id = "X-1"\nold = "si:1"\nnew = "si:2"\n'
                'reason = "换血"\nruling = "canon-type"\n\n'
                '[[retire]]\nfact_id = "NPL-99"\nreason = "甲第六节乙案整条退役"\n'
                'ruling = "device-identity-by-mount"\n')
        old = tide_poc.REBASE_DIR
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'device-identity-retire.toml').write_text(text, encoding='utf-8')
            tide_poc.REBASE_DIR = Path(d)
            try:
                self.assertEqual(tide_poc.load_retires(), {'NPL-99': dict(RETIRED)})
            finally:
                tide_poc.REBASE_DIR = old

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
