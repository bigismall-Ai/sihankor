"""内容类（档 E1）机器证据签命令面的永久考题（R36-U，ZCode 裁 R440）。

钉住四件：
  ① 缺件即拒，且台账零落行（写前拒，不写半行）；
  ② 七件全过即落 evidence_signed（只经 sign_evidence，不另写落账逻辑）；
  ③ 同输入两次结果确定（事件体逐字节同形，无时间戳无随机）；
  ④ 处置非 evidence（方向类 policy_changed ⇒ D1／packet）即拒，点名档位与处置。

不跑真 lean／真见证：算器按 sign_evidence 的注入面给夹具（与 signoff check 的 E1 夹具同法），
真件现算面在真案读数里另核。不碰生产台账：每例都落在临时账本上。
"""
from __future__ import annotations
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
import desk_wake as _wake
ROOT = _wake.project_dir()
sys.path.insert(0, str(ROOT / 'py'))
import signoff as so

#: 考题账本一律走旧台账面（与 signoff check 的夹具同一显式会话；生产值不改、只覆盖本进程）。
_SESSION_ENV = 'SIH_LEDGER_MODE_SESSION'
_SESSION = json.dumps({'read_mode': 'legacy', 'write_mode': 'legacy_only', 'ticket': 'r36u-evidence-fixture',
                       'by': 'test', 'at': '2026-12-11T00:00:00Z'}, ensure_ascii=False, sort_keys=True)


def _w_ok(_before, _after, _affected):
    return {'ok': True, 'rows': [], 'missing': []}


def _d_ok(_after, _affected):
    return {'ok': True, 'edges': [], 'red': []}


def _l_ok():
    return {'ok': True, 'degrade': 0, 'typed_books': [], 'fallback_books': [], 'legacy_books': []}


def _e_ok(_after, _affected, _added):
    return {'ok': True, 'rows': [], 'count': 0, 'missing_added': []}


def _lines(path: Path) -> list[str]:
    if not path.exists():
        return []
    return [ln for ln in path.read_text(encoding='utf-8').splitlines() if ln.strip()]


class EvidenceCommandTests(unittest.TestCase):
    """证据签判定面（_evidence_sign_flow）——命令面与考题共用这一个口。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._saved_session = os.environ.get(_SESSION_ENV)
        os.environ[_SESSION_ENV] = _SESSION
        cls.pol = so.load_policy()
        cls.before = so.repo_snapshot()
        # 内容类正例：只改一个符号的 type（政策判 E1／evidence，不触发身份波）。
        sym = sorted(cls.before['symbols'])[0]
        cls.sym = sym
        cls.after = copy.deepcopy(cls.before)
        row = dict(cls.after['symbols'][sym])
        row['type'] = '' if str(row.get('type', '')).strip() else 'count'
        cls.after['symbols'][sym] = row

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._saved_session is None:
            os.environ.pop(_SESSION_ENV, None)
        else:
            os.environ[_SESSION_ENV] = cls._saved_session

    def _flow(self, before, after, ledger, **over):
        kw = {'rebases': [], 'witness_runner': _w_ok, 'derive_runner': _d_ok,
              'lean_runner': _l_ok, 'expected_false_runner': _e_ok}
        kw.update(over)
        return so._evidence_sign_flow(before, after, self.pol, ledger, **kw)

    def test_tier_is_evidence(self) -> None:
        """夹具正例确在内容类（档 E1、处置 evidence）——否则下面三条考题失义。"""
        cls = so.classify(self.before, self.after, self.pol)
        self.assertEqual('E1', cls['tier'])
        self.assertEqual('evidence', cls['disposition'])

    def test_missing_item_refuses_and_writes_nothing(self) -> None:
        """① 缺一件（见证双向缺 fixture）⇒ 拒签、点名缺件、台账零落行。"""
        with tempfile.TemporaryDirectory() as td:
            led = Path(td) / 'ledger.ndjson'
            r = self._flow(self.before, self.after, led,
                           witness_runner=lambda _b, _a, _aff: {'ok': False, 'rows': [], 'missing': ['FIXTURE']})
            self.assertEqual('REFUSED', r['decision'])
            self.assertIn('witness_bidirectional', r['missing'])
            self.assertEqual([], _lines(led), '缺件即拒 ⇒ 台账不许有任何行')

    def test_all_seven_signed_and_deterministic(self) -> None:
        """② 七件全过 ⇒ 落 evidence_signed 一行；③ 同输入两次事件体逐字节同形。"""
        with tempfile.TemporaryDirectory() as td:
            led1, led2 = Path(td) / 'a.ndjson', Path(td) / 'b.ndjson'
            r1 = self._flow(self.before, self.after, led1)
            r2 = self._flow(self.before, self.after, led2)
            self.assertEqual('SIGNED', r1['decision'], r1.get('reason', ''))
            self.assertEqual([], r1['evidence']['missing'])
            lines1, lines2 = _lines(led1), _lines(led2)
            self.assertEqual(1, len(lines1))
            self.assertEqual('evidence_signed', __import__('json').loads(lines1[0])['kind'])
            self.assertEqual(lines1, lines2, '同输入两次 ⇒ 事件体逐字节同形')
            # 证据包体要带 packet_hash 且过四查（法源覆盖门按 packet_hash 取包内 changes）。
            packet = dict(r1['packet'])
            packet['packet_hash'] = r1['event']['packet_hash']
            store = Path(td) / 'evidence-store'
            path = so.write_evidence_packet(packet, 'E1-FIXTURE', self.pol, store=store)
            problems = so.check_evidence_packet_file(json.loads(path.read_text(encoding='utf-8')), 'E1-FIXTURE', self.pol)
            self.assertEqual([], problems, '证据包须过四查（含 packet_hash 与重算）')

    def test_non_evidence_disposition_refuses(self) -> None:
        """④ 处置非 evidence（改公理 ⇒ D1／packet）即拒，点名档位与处置，零落行。"""
        after = copy.deepcopy(self.before)
        ax = sorted(after['axioms'])[0]
        after['axioms'][ax] = str(after['axioms'][ax]) + ' '
        cls = so.classify(self.before, after, self.pol)
        self.assertEqual('D1', cls['tier'])
        self.assertEqual('packet', cls['disposition'])
        with tempfile.TemporaryDirectory() as td:
            led = Path(td) / 'ledger.ndjson'
            r = self._flow(self.before, after, led)
            self.assertEqual('REFUSED', r['decision'])
            self.assertEqual('D1', r['tier'])
            self.assertEqual('packet', r['disposition'])
            self.assertIn('packet', r['reason'])
            self.assertEqual([], _lines(led))


if __name__ == '__main__':
    unittest.main()

__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
