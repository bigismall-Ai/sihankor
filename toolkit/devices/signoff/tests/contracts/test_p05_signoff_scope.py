"""P0.5 签核分工改版（RUL signoff-scope-v2）的永久考题。

来历：用户 2026-12-02 驳回「出错整类退回人签」，改为「出错即入考题」——
本条把内容类证据签的判据面钉成可复跑的回归考题，同类错误结构上不能再进。

不碰 runtime 代码：只从仓根以子进程/只读方式跑 py/signoff.py 与政策件。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
import desk_gateway as _desk
ROOT = _wake.project_dir()

class SignoffEvidenceScopeExam(unittest.TestCase):

    def test_signoff_check_green(self) -> None:
        """核签门全绿（旧面 GRA-14，显式钉 legacy 会话——R98.7 生产值笔后缺省
        check 走页账体检，旧面经显式 legacy 会话考）：98 例老夹具不减、新增证据
        签夹具在内（现数 ≥116）。"""
        env = {'SIH_LEDGER_MODE_SESSION': json.dumps({'read_mode': 'legacy', 'write_mode': 'legacy_only', 'ticket': 'p05-legacy', 'by': 'test', 'at': '2026-12-08T00:00:00Z'}, ensure_ascii=False, sort_keys=True)}
        # 器件子进程一律经总台起（唤醒上下文与导入面都由总台备好——本件不拼环境、不塞 sys.path）
        res = _desk.spawn({'file': str(_wake.path("file_py_signoff_py")),
                           'argv': ['check'], 'env': env})
        stdout = (res.get('streams') or {}).get('stdout', '') or ''
        stderr = (res.get('streams') or {}).get('stderr', '') or ''
        self.assertEqual(0, res.get('device_exit_code'), stdout[-2000:] + stderr[-1000:])
        last = [ln for ln in stdout.splitlines() if ln.strip().startswith('{')][-1]
        detail = json.loads(last)
        self.assertEqual('ok', detail['status'])
        fx = detail['detail']['fixtures']
        self.assertEqual(fx['pass'], fx['total'])
        self.assertGreaterEqual(fx['total'], 116)

    def test_policy_declares_evidence_scope(self) -> None:
        """政策件与代码双面绑：evidence 处置、E1/E2 证据档、七件证据包。"""
        import signoff as so
        pol = so.load_policy()
        self.assertIn('evidence', pol['policy']['dispositions'])
        self.assertIn('evidence_signed', pol['policy']['event_kinds'])
        tiers = {t['id']: t for t in pol['tier']}
        self.assertEqual('evidence', tiers['E1']['disposition'])
        self.assertEqual('evidence', tiers['E2']['disposition'])
        self.assertEqual('packet', tiers['D1']['disposition'])
        self.assertEqual(7, len(pol['evidence']['items']))
        self.assertIn('tide_closure', pol['evidence']['items'])

    def test_deletion_is_content_not_packet(self) -> None:
        """删条目判 E2（evidence）；新增条文判 E1（evidence）；动公理判 D1（packet）。"""
        sys.path.insert(0, str(ROOT / 'py'))
        import copy
        import signoff as so
        pol = so.load_policy()
        before = so.repo_snapshot()
        before['facts']['EXAM-LEAF'] = {'expression': 'x_exam = x_exam', 'axiom_context': [], 'derived_from': [], 'identity': 'si:' + '8' * 16, 'tier': 'alpha_normalized', 'label': '考题叶条目', 'gloss': '只用于考题，无消费者。'}
        after = copy.deepcopy(before)
        del after['facts']['EXAM-LEAF']
        cls = so.classify(before, after, pol)
        self.assertEqual('E2', cls['tier'])
        self.assertEqual('evidence', cls['disposition'])
        after_add = copy.deepcopy(before)
        after_add['facts']['EXAM-NEW'] = {'expression': 'x_new = x_new', 'axiom_context': [], 'derived_from': [], 'identity': 'si:' + '7' * 16, 'tier': 'alpha_normalized', 'label': '考题新增条文', 'gloss': '只用于考题。'}
        cls_add = so.classify(before, after_add, pol)
        self.assertEqual('E1', cls_add['tier'])
        self.assertEqual('evidence', cls_add['disposition'])
        aid = sorted(before['axioms'])[0]
        after_ax = copy.deepcopy(before)
        after_ax['axioms'][aid] = str(after_ax['axioms'][aid]) + ' '
        cls_ax = so.classify(before, after_ax, pol)
        self.assertEqual('D1', cls_ax['tier'])
        self.assertEqual('packet', cls_ax['disposition'])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
