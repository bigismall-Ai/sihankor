"""ChatEngine 零锚点澄清问句（D5 修，R42-W23 回归考题）。

病灶（下游 ChatEngine 修单 D5，用户 2026-12-15 转交）：模糊愿望（如「帮我优化一下」）
拆出 0 条锚点时，`_handoff`／`plan_build` 只甩内部黑话「（锚点全删了——i 加一条，
或直接输新意图重拆）」就停住——用户界面像没反应，拿不到一句看得懂的反问。

修后口径（只走既有出口，不新增事件型／不改三档语义／不编造锚点）：
  ① 零锚点 → 经既有用户出口给一句人话澄清问句（含问号、无旧内部串）：流里一行
     hypothesis.progress（Web/TUI 流投影同面可见）＋err 提示面（TUI 就地提示）；
  ② plan_build 零锚点路径同样返回这句澄清问句（Web 面 toast/返回串可见）；
  ③ 态仍停 anchor-edit，无 plan.built、无崩；
  ④ 正常拆出锚点的路径不受影响（plan.built 照旧、无澄清行）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，
files[] 含本件仓根相对位；cwd＝仓根）；或照设备卡验收命令经
toolkit/devices/runtime-tests/src/_wake_child.py discover -s toolkit/devices/chat-entry/tests/unit
"""
from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
import chat_entry as ce
import chat_worker as cw

CLOCK = lambda: 1790000000.0
VAGUE = '帮我优化一下'
OLD_INTERNAL = ('锚点全删了', 'i 加一条')


class _EmptySeat:
    """空演员：任何意图都拆出 0 条锚点（复现模糊愿望拆不出）。"""
    name = '空演员'

    def decompose(self, intent):
        return []


class _TwoSeat:
    """正常拆解：两条互不相同的可执行锚点（回归面：正常路径不受影响）。"""
    name = '两件演员'

    def decompose(self, intent):
        return [{'text': '给 demo.py 的 greet 加中文问候', 'target': 'demo.py', 'tau': 'code'},
                {'text': '给 greet 补一条单元测试', 'target': 'demo.py', 'tau': 'test'}]


def _engine(td: str, seat, errs: list, *, mode: str = 'guided'):
    sess = ce.Session(Path(td) / 's.ndjson', clock=CLOCK)
    sess.append('session.opened', {'sid': 'd5', 'source': 'scripted', 'mode': mode})
    eng = ce.ChatEngine(sess, seat, errs.append,
                        worker=cw.make_worker_seat('scripted', lambda _t: None),
                        root=Path(td), mode=mode)
    return sess, eng


def _notes(events: list) -> list:
    return [e['payload']['note'] for e in events if e['type'] == 'hypothesis.progress']


class ZeroAnchorClarify(unittest.TestCase):
    """D5：零锚点不再闷住——给用户一句看得懂的澄清问句。"""

    def test_auto_vague_wish_gets_clarifying_question(self):
        """① auto 档模糊愿望 0 锚点：err 提示面收到澄清问句，态仍 anchor-edit，无崩。"""
        errs: list = []
        with tempfile.TemporaryDirectory() as td:
            seat = ce.DecomposerSeat(_EmptySeat(), ce.ScriptedDecomposer(), lambda t: None)
            sess, eng = _engine(td, seat, errs, mode='auto')
            eng.submit_text(VAGUE)
            wb = ce.anchor_workbench(sess.events)
            self.assertEqual(wb['anchors'], [], '空演员却拆出了锚点（夹具不成立）')
            self.assertEqual(ce.ui_state(sess.events), 'anchor-edit',
                             '零锚点后没停在锚点编辑面')
            self.assertTrue(errs, '零锚点时 err 提示面什么都没收到（用户看不见反问）')
            last = errs[-1]
            self.assertIn('？', last, '澄清句不是问句（用户看不出要补什么）')
            for old in OLD_INTERNAL:
                self.assertNotIn(old, last, '还在甩旧内部黑话')
            self.assertIn(ce.ZERO_ANCHOR_ASK, _notes(sess.events),
                          '澄清问句没进流（Web 面流投影看不到）')
            self.assertIn(ce.ZERO_ANCHOR_ASK,
                          ce.render_stream(sess.events, width=80, plain=True, tty=False),
                          '澄清问句没渲进用户可见的流')
            self.assertFalse([e for e in sess.events if e['type'] == 'plan.built'],
                             '零锚点不该落 plan.built（不许编造锚点硬跑）')

    def test_plan_build_zero_anchor_returns_clarifying_question(self):
        """② plan_build 0 锚点路径：返回（Web 面可见串）就是澄清问句，不是旧内部串。"""
        errs: list = []
        with tempfile.TemporaryDirectory() as td:
            seat = ce.DecomposerSeat(_EmptySeat(), ce.ScriptedDecomposer(), lambda t: None)
            sess, eng = _engine(td, seat, errs)
            eng.submit_text(VAGUE)
            self.assertEqual(ce.ui_state(sess.events), 'anchor-edit')
            msg = eng.plan_build()
            self.assertEqual(msg, ce.ZERO_ANCHOR_ASK,
                             'plan_build 零锚点没给澄清问句：%r' % (msg,))
            self.assertIn('？', msg)
            for old in OLD_INTERNAL:
                self.assertNotIn(old, msg, 'plan_build 还在甩旧内部黑话')
            self.assertEqual(errs[-1], msg, 'err 提示面与返回串不一致')
            self.assertIn(msg, _notes(sess.events), '澄清问句没进流')
            self.assertEqual(ce.ui_state(sess.events), 'anchor-edit', '零锚点后态漂了')
            self.assertFalse([e for e in sess.events if e['type'] == 'plan.built'],
                             '零锚点不该落 plan.built')

    def test_normal_anchors_still_plan_as_before(self):
        """③ 正常拆出锚点：plan_build 照旧交规划，无澄清行（回归）。"""
        errs: list = []
        with tempfile.TemporaryDirectory() as td:
            seat = ce.DecomposerSeat(_TwoSeat(), ce.ScriptedDecomposer(), lambda t: None)
            sess, eng = _engine(td, seat, errs)
            eng.submit_text('给 demo.py 的 greet 加中文问候并补测试')
            wb = ce.anchor_workbench(sess.events)
            self.assertTrue(wb['anchors'], '正常夹具却没拆出锚点')
            self.assertEqual(ce.ui_state(sess.events), 'anchor-edit')
            msg = eng.plan_build()
            self.assertEqual(msg, '', '正常路径 plan_build 不该报错：%r' % (msg,))
            self.assertEqual(ce.ui_state(sess.events), 'plan-review', '正常路径没进计划待确认')
            plans = [e['payload'] for e in sess.events if e['type'] == 'plan.built']
            self.assertTrue(plans, '正常路径没落 plan.built')
            self.assertTrue(plans[-1]['tasks'], '正常路径计划没有任务')
            self.assertNotIn(ce.ZERO_ANCHOR_ASK, _notes(sess.events),
                             '正常路径不该出现零锚点澄清行')
            self.assertFalse(errs, '正常路径不该报错：%r' % (errs,))


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
