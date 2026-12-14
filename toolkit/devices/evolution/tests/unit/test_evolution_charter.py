"""《进化总章程》＋同源闸两件：考题六型——纯机械面。

法源：RUL evolution-charter-law（待签）；判据住 core/law/evolution-charter.toml
      （治理分级／五闸声明／idle／定时器原语／同源闸两件）＋ core/law/evolution-policy.toml
      （同源闸机械参数＋建议单骨架＋考题桩模板）。
执法面：py/evolution.py（章程装载即验；同源闸两件在 collect 面）。
账：core/law/evolution.ndjson（建议账）＋ core/law/evolution-dispatch.ndjson（派单账）。

测试里不抄闭集进断言字面量——闭集的真身在章程／政策件；本文件顶部的「预注册」块是
开考前写死的预期（实现不得回改它去迎合实现）。

考题六型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 章程装载：缺段／越闭集（domains 口越值）拒载；
  ② 预期钉账：改「预注册预期」段 → 对照红且点名；未改 → 绿；
  ③ 考题桩：删桩 → 红；改桩内容 → 红；新增独立考题文件 → 允许（不判红）；
  ④ 事后否决域准入：不可逆动作（闭集外）拒入自旋域；可逆动作准自旋；
  ⑤ 翻案与降级线：夹具翻案率超阈 → 该子域标记降级（回事前审批）；
  ⑥ 五闸声明与既有政策件锚对表：缺锚拒载。

诚实面（前置说明，不藏）：本件全在临时沙箱仓里跑（临时目录＋真文件件），不碰仓内
主检出、不联网、不碰 runtime/bench/** 任何文件。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import sys
import tempfile
import unittest
from pathlib import Path
import evolution
REPO_ROOT = _wake.project_dir(Path(__file__))
REPO = REPO_ROOT
LAW = _wake.path('core_law')
POLICY_SRC = _wake.path('core_law') / 'evolution-policy.toml'
CHARTER_SRC = _wake.path('core_law') / 'evolution-charter.toml'
ANCHOR_FILES = ['lesion-policy.toml', 'mutation-policy.toml', 'chat-memory.toml']
# B-079：锚件现位按登记键取——chat-memory.toml 搬到了 state/chat-memory/（章程里锚的也是它）
ANCHOR_SOURCES = {name: (_wake.path('state_chat_memory') if name == 'chat-memory.toml' else LAW / name)
                  for name in ANCHOR_FILES}
PRE = {'charter_missing_section': 'reject', 'charter_out_of_closed_set': 'reject', 'expect_unchanged': 'green', 'expect_changed': 'red_named', 'stub_deleted': 'red', 'stub_modified': 'red', 'stub_extra_file': 'allowed', 'post_hoc_irreversible': 'rejected', 'post_hoc_reversible': 'admitted', 'downgrade_over_threshold': 'downgraded', 'downgrade_under_threshold': 'not_downgraded', 'gate_anchor_missing': 'reject'}
LAW_FIXTURES = [('lesion-policy.toml', '[schema]\nid = "lesion-policy"\n[aggregate]\nmachine_sources = ["model-coverage-yellow", "registry-broken", "autopsy-finding", "mutation-red"]\nhuman_source = "human-report"\n'), ('mutation-policy.toml', '[registry]\nschema = "mutation-policy@1"\n'), ('chat-memory.toml', '[schema]\nid = "chat-memory"\n')]

def _law_fixture(name: str, text: str) -> None:
    LAW_FIXTURES.append((name, text))

class EvolutionCharterTest(unittest.TestCase):
    """《进化总章程》＋同源闸考题六型。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / 'repo'
        law = self.base / 'core' / 'law'
        law.mkdir(parents=True)
        (law / 'evolution-policy.toml').write_text(POLICY_SRC.read_text(encoding='utf-8'), encoding='utf-8')
        (law / 'evolution-charter.toml').write_text(CHARTER_SRC.read_text(encoding='utf-8'), encoding='utf-8')
        for name in ANCHOR_FILES:
            src = ANCHOR_SOURCES[name]
            self.assertTrue(src.is_file(), f'锚件不在场：{name}')
            # 锚件照**章程宣言的位置**落沙箱（chat-memory 已在 state/chat-memory/）。
            rel = _wake.rel('state_chat_memory') if name == 'chat-memory.toml' else _wake.rel('core_law', name)
            dst = self.base / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(src.read_text(encoding='utf-8'), encoding='utf-8')
        self.policy_text = (law / 'evolution-policy.toml').read_text(encoding='utf-8')
        self.charter_text = (law / 'evolution-charter.toml').read_text(encoding='utf-8')

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seeded_suggestion(self) -> dict:
        """用触发器真产一笔建议单（产单面即钉账＋产桩），返回建议账行。"""
        policy = evolution.load_policy(evolution.policy_path(self.base))
        row = {'id': 'lesion-0001', 'source': 'model-coverage-yellow', 'evidence_ref': _wake.rel('core_law', 'model-coverage.toml#unit', 'foo'), 'note': '机关待补模型', 'found_at': '2026-11-20T00:00:00Z', 'severity': 'medium', 'priority': 'P3', 'law_touch': False}
        sug = evolution.build_suggestion(row, policy, self.base, 'law/evolution-auto')
        spec_path = self.base / sug['spec_path']
        spec_path.parent.mkdir(parents=True, exist_ok=True)
        spec_path.write_text(sug['spec_text'], encoding='utf-8')
        stub_path = self.base / sug['stub_path']
        stub_path.parent.mkdir(parents=True, exist_ok=True)
        stub_path.write_text(sug['stub_text'], encoding='utf-8')
        fields = list(policy['patrol']['suggestion_fields'])
        draft = {k: sug[k] for k in fields}
        evolution._append_ledger(draft, self.base / policy['patrol']['suggestion_ledger'], fields)
        return draft

    def test_01_charter_load_fail_closed(self) -> None:
        charter_path = self.base / 'core' / 'law' / 'evolution-charter.toml'
        broken = self.charter_text.replace('[timer]\nkinds', '[timer_removed]\nkinds', 1)
        self.assertNotEqual(broken, self.charter_text, '夹具未生效：缺段替换没命中')
        charter_path.write_text(broken, encoding='utf-8')
        with self.assertRaises(evolution.EvolutionError) as ctx:
            evolution.load_charter(charter_path, self.base)
        self.assertIn('timer', str(ctx.exception))
        bad = self.charter_text.replace('pre_approval_ports = ["legislative-issuance", "final-adjudication",\n                       "budget-allocation", "appeal"]', 'pre_approval_ports = ["legislative-issuance", "final-adjudication",\n                       "budget-allocation", "appeal", "wildcard-port"]')
        self.assertNotEqual(bad, self.charter_text, '夹具未生效：越值替换没命中')
        charter_path.write_text(bad, encoding='utf-8')
        with self.assertRaises(evolution.EvolutionError):
            evolution.load_charter(charter_path, self.base)
        charter_path.write_text(self.charter_text, encoding='utf-8')
        doc = evolution.load_charter(charter_path, self.base)
        self.assertIn('domains', doc)
        self.assertEqual(PRE['charter_missing_section'], 'reject')
        self.assertEqual(PRE['charter_out_of_closed_set'], 'reject')

    def test_01b_charter_root_is_charter_own_tree(self) -> None:
        """不给 root：判树按**章程件自己那棵树**（R40-W5-rootfix）。

        另造一棵带标志件的树，只放章程、不放锚件：若拿唤醒面那棵树的锚件顶替，
        这里会误绿；按该件自己判树就必须因锚不在场拒载。
        """
        import boot
        marks = boot.markers()
        name = 'target' if 'target' in marks else sorted(marks)[-1]
        tree = Path(self._tmp.name) / 'marktree'
        for rel in marks[name]:
            marker = tree / rel
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text('', encoding='utf-8')
        charter_path = tree / _wake.rel('core_law', 'evolution-charter.toml')
        charter_path.parent.mkdir(parents=True, exist_ok=True)
        charter_path.write_text(self.charter_text, encoding='utf-8')
        with self.assertRaises(evolution.EvolutionError) as ctx:
            evolution.load_charter(charter_path)
        self.assertIn('锚', str(ctx.exception), '锚件不在该树却未拒载：根没按章程件自己那棵树判')

    def test_01c_non_repo_tree_charter_not_trusted(self) -> None:
        """别的非仓树里的同类件不得被信：不给 root ⇒ 失败关闭，不借唤醒面那棵树的锚。"""
        tree = Path(self._tmp.name) / 'plain'
        charter_path = tree / _wake.rel('core_law', 'evolution-charter.toml')
        charter_path.parent.mkdir(parents=True, exist_ok=True)
        charter_path.write_text(self.charter_text, encoding='utf-8')
        with self.assertRaises(SystemExit) as ctx:
            evolution.load_charter(charter_path)
        self.assertIn('root_not_found', str(ctx.exception))

    def test_02_expectation_pin(self) -> None:
        sug = self._seeded_suggestion()
        res = evolution.collect(self.base, sug['id'])
        self.assertEqual(res['status'], 'ok', msg=f"未改预期却红了：{res['detail']}")
        self.assertEqual(PRE['expect_unchanged'], 'green')
        spec_path = self.base / sug['spec_path']
        text = spec_path.read_text(encoding='utf-8')
        tampered = text.replace('## 预注册预期', '## 预注册预期\n- 预期红：其实早就绿了（改口）', 1)
        self.assertNotEqual(text, tampered, '夹具未生效：改口没命中')
        spec_path.write_text(tampered, encoding='utf-8')
        res2 = evolution.collect(self.base, sug['id'])
        self.assertEqual(res2['status'], 'red', msg=f"改口却绿了：{res2['detail']}")
        joined = '｜'.join(res2['detail']['failures'])
        self.assertIn('预注册预期', joined)
        self.assertEqual(PRE['expect_changed'], 'red_named')

    def test_03_stub_presence_and_immutability(self) -> None:
        sug = self._seeded_suggestion()
        stub_path = self.base / sug['stub_path']
        stub_path.write_text(stub_path.read_text(encoding='utf-8') + '\n# 偷改\n', encoding='utf-8')
        res = evolution.collect(self.base, sug['id'])
        self.assertEqual(res['status'], 'red', msg=f"改桩却绿了：{res['detail']}")
        self.assertTrue(any(('桩' in f for f in res['detail']['failures'])))
        self.assertEqual(PRE['stub_modified'], 'red')
        stub_path.unlink()
        res2 = evolution.collect(self.base, sug['id'])
        self.assertEqual(res2['status'], 'red', msg=f"删桩却绿了：{res2['detail']}")
        self.assertTrue(any(('桩不在场' in f for f in res2['detail']['failures'])))
        self.assertEqual(PRE['stub_deleted'], 'red')
        policy = evolution.load_policy(evolution.policy_path(self.base))
        sug2 = self._seeded_suggestion()
        stub2 = self.base / sug2['stub_path']
        self.assertTrue(stub2.is_file())
        (stub2.parent / 'extra-exam.py').write_text('# 独立考题文件（允许）\n', encoding='utf-8')
        res3 = evolution.collect(self.base, sug2['id'])
        self.assertEqual(res3['status'], 'ok', msg=f"新增独立考题文件却红了：{res3['detail']}")
        self.assertEqual(PRE['stub_extra_file'], 'allowed')
        del policy

    def test_04_post_hoc_domain_admission(self) -> None:
        charter = evolution.load_charter(evolution.charter_path(self.base), self.base)
        out = evolution.admit_post_hoc('legislative-issuance', charter)
        self.assertFalse(out['admitted'])
        self.assertEqual(out['mode'], 'pre-approval')
        out2 = evolution.admit_post_hoc('some-unlisted-irreversible-action', charter)
        self.assertFalse(out2['admitted'], msg='闭集外动作被放进了自旋域')
        self.assertIn('闭集外', out2['reason'])
        self.assertEqual(PRE['post_hoc_irreversible'], 'rejected')
        domains = charter['domains']
        reversible = [e['id'] for e in domains['post_hoc'] if e.get('reversible') is True]
        self.assertTrue(reversible)
        ok = evolution.admit_post_hoc(reversible[0], charter)
        self.assertTrue(ok['admitted'])
        self.assertEqual(ok['mode'], 'post-hoc-veto')
        self.assertEqual(PRE['post_hoc_reversible'], 'admitted')

    def test_05_overturn_rate_downgrade(self) -> None:
        charter = evolution.load_charter(evolution.charter_path(self.base), self.base)
        thr = float(charter['domains']['downgrade']['threshold'])
        sid = str(charter['domains']['post_hoc'][0]['id'])
        over = evolution.downgrade_state(charter, {sid: thr + 0.1})
        self.assertTrue(over[sid]['downgraded'], msg='超阈未降级')
        self.assertEqual(over[sid]['mode'], 'pre-approval')
        self.assertEqual(PRE['downgrade_over_threshold'], 'downgraded')
        under = evolution.downgrade_state(charter, {sid: 0.0})
        self.assertFalse(under[sid]['downgraded'], msg='未超阈却降级了')
        self.assertEqual(under[sid]['mode'], 'post-hoc-veto')
        self.assertEqual(PRE['downgrade_under_threshold'], 'not_downgraded')

    def test_06_gate_anchors(self) -> None:
        charter_path = self.base / 'core' / 'law' / 'evolution-charter.toml'
        (self.base / 'core' / 'law' / 'mutation-policy.toml').unlink()
        with self.assertRaises(evolution.EvolutionError) as ctx:
            evolution.load_charter(charter_path, self.base)
        self.assertIn('mutation-policy.toml', str(ctx.exception))
        self.assertEqual(PRE['gate_anchor_missing'], 'reject')
        (self.base / 'core' / 'law' / 'mutation-policy.toml').write_text('[other]\nx = 1\n', encoding='utf-8')
        with self.assertRaises(evolution.EvolutionError):
            evolution.load_charter(charter_path, self.base)
        (self.base / 'core' / 'law' / 'mutation-policy.toml').write_text('[registry]\nschema = "mutation-policy@1"\n', encoding='utf-8')
        charter = evolution.load_charter(charter_path, self.base)
        ids = [e['id'] for e in charter['gates']['entry']]
        self.assertEqual(len(ids), 5)
        self.assertEqual(sorted(ids), sorted(charter['gates']['closed_set']))

class EvolutionCharterLedgerTest(unittest.TestCase):
    """同源闸的账面：钉账值必落建议账（不留痕＝没钉）。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / 'repo'
        law = self.base / 'core' / 'law'
        law.mkdir(parents=True)
        (law / 'evolution-policy.toml').write_text(POLICY_SRC.read_text(encoding='utf-8'), encoding='utf-8')
        (law / 'evolution-charter.toml').write_text(CHARTER_SRC.read_text(encoding='utf-8'), encoding='utf-8')
        for name in ANCHOR_FILES:
            src = ANCHOR_SOURCES[name]
            rel = _wake.rel('state_chat_memory') if name == 'chat-memory.toml' else _wake.rel('core_law', name)
            dst = self.base / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(src.read_text(encoding='utf-8'), encoding='utf-8')

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ledger_carries_pin_values(self) -> None:
        policy = evolution.load_policy(evolution.policy_path(self.base))
        row = {'id': 'lesion-0002', 'source': 'model-coverage-yellow', 'evidence_ref': _wake.rel('core_law', 'model-coverage.toml#unit', 'bar'), 'note': '机关待补模型', 'found_at': '2026-11-20T00:00:00Z', 'severity': 'medium', 'priority': 'P3', 'law_touch': False}
        sug = evolution.build_suggestion(row, policy, self.base, 'law/evolution-auto')
        self.assertTrue(sug['expect_sha256'], '缺 expect_sha256（预期没钉）')
        self.assertTrue(sug['stub_sha256'], '缺 stub_sha256（桩没钉）')
        self.assertIn(sug['expect_pin_field'] if 'expect_pin_field' in sug else 'expect_sha256', policy['patrol']['suggestion_fields'])
        self.assertIn('expect_sha256', policy['patrol']['suggestion_fields'])
        self.assertIn('stub_sha256', policy['patrol']['suggestion_fields'])
        text = sug['spec_text']
        self.assertIn('## 预注册预期', text)
        section = evolution.extract_section(text, '## 预注册预期')
        self.assertEqual(evolution.sha256_text(section), sug['expect_sha256'])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
