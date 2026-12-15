"""R42-W22（ChatEngine 修单 D3＋D4）：答问后交互态与按当前根现生的自述面。

病灶（2026-12-15 用户转交下游 ChatEngine 修单）：
  D3——ui_state 只认 anchor.derived 与 plan.built 两条主线，query.answered／
      query.answered.llm 之后仍报 idle：宿主按状态行取答问卡时以为无事发生。
  D4——答问员自述面读的是 face_root（缺省＝默认仓根）的 AGENTS.md；普通用户 root
      没有 AGENTS.md ⇒ 只剩五步流，看不到用户目录里有什么（问「入口文件是哪个」
      答不出 main.py），且 Engine／run_cli 的当前 root 没接到答问员。

本件钉死三件事（全离线，fixture transport，不真调模型、不读密钥）：
  ① 纯问句（query.answered.llm／query.answered）之后 ui_state 不是 idle，而是答问态
     且该态有中文标签；
  ② 自述面按传入 root 现生：root 顶层文件 main.py 进 prompt，点开头的隐藏项
     （.sih／.git／.chat-work）一个都不进；目录带尾 /、排序确定、超量截长标注；
  ③ fixture transport 答出 main.py 后事件链照旧：零任务、零锚点、零计划。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，
files[] 含本件仓根相对位；cwd＝仓根）
"""
from __future__ import annotations
import desk_wake as _wake
import json
import tempfile
import unittest
from pathlib import Path
import chat_entry as ce
import chat_worker as cw

REPO = _wake.project_dir(Path(__file__))
QUESTION = '入口文件是哪个'


def _mk_root(td: str) -> Path:
    """夹具 root：普通用户目录（顶层 main.py ＋ src/ 目录 ＋ 三个点开头隐藏项）。"""
    root = Path(td, 'root')
    root.mkdir()
    (root / 'main.py').write_text('print("hi")\n', encoding='utf-8')
    (root / 'notes.md').write_text('# demo\n', encoding='utf-8')
    (root / 'src').mkdir()
    for hidden in ('.sih', '.git', '.chat-work'):
        (root / hidden).mkdir()
        (root / hidden / 'secret.txt').write_text('SENTINEL-NOT-FOR-PROMPT\n', encoding='utf-8')
    return root


class _Harness:
    """一次问答的装配面：判官与答问员都走 fixture transport，prompt 原样留底。"""

    def __init__(self, td: str, root: Path, answer_of_face):
        self.prompts: list[str] = []
        budget = cw.SessionBudget()
        self.budget = budget

        def _fx_route(url, headers, payload, timeout):
            return {'choices': [{'message': {'content': '{"intent_kind": "question"}'}}],
                    'usage': {'total_tokens': 30}}

        def _fx_ans(url, headers, payload, timeout):
            face = payload['messages'][1]['content']
            self.prompts.append(face)
            return {'choices': [{'message': {'content': json.dumps({'answer': answer_of_face(face)}, ensure_ascii=False)}}],
                    'usage': {'total_tokens': 20}}

        seat = ce.DecomposerSeat(
            ce.LlmDecomposer(transport=_fx_route, recordings_dir=Path(td) / 'rec', budget=budget),
            ce.ScriptedDecomposer(), lambda t: None)
        self.answerer = ce.LlmAnswerer(transport=_fx_ans, recordings_dir=Path(td) / 'rec', budget=budget)
        self.sess = ce.Session(Path(td) / 'w22.ndjson')
        self.sess.append('session.opened', {'sid': 'w22', 'source': 'llm'})
        self.eng = ce.Engine(self.sess, seat, lambda _m: None,
                             worker=cw.make_worker_seat('scripted', lambda _t: None),
                             root=root, answerer=self.answerer)


class AnswerStateTest(unittest.TestCase):
    """D3：答问后交互态不再报 idle。"""

    def test_state_after_answered_llm_is_not_idle(self):
        with tempfile.TemporaryDirectory() as td:
            h = _Harness(td, _mk_root(td), lambda face: '入口文件是 main.py。')
            h.eng.feed(QUESTION)
            kinds = [e['type'] for e in h.sess.events]
            self.assertIn('query.answered.llm', kinds, '问句没走答问路径（前置面破了）')
            state = ce.ui_state(h.sess.events)
            self.assertNotEqual(state, 'idle', 'D3：答问后交互态仍报 idle（宿主取不到答问卡）')
            self.assertEqual(state, 'answered', 'D3：答问后应返回答问态 answered')
            self.assertIn('answered', ce._STATE_CN, 'D3：新态缺人话标签')
            self.assertTrue(ce._STATE_CN['answered'].strip(), 'D3：人话标签为空')

    def test_state_after_absent_answer_is_answered(self):
        """答问员缺席走 query.answered（kind=absent）也算答过——同是答问态，不是 idle。"""
        with tempfile.TemporaryDirectory() as td:
            sess = ce.Session(Path(td) / 'ab.ndjson')
            sess.append('session.opened', {'sid': 'ab', 'source': 'scripted'})
            sess.append('query.answered', {'question': '链况', 'kind': 'chain', 'answer': '（链况）'})
            self.assertEqual(ce.ui_state(sess.events), 'answered')

    def test_later_anchor_still_wins(self):
        """答问态不抢优先序：其后又有 anchor.derived 时照旧回锚点编辑面。"""
        with tempfile.TemporaryDirectory() as td:
            sess = ce.Session(Path(td) / 'mix.ndjson')
            sess.append('session.opened', {'sid': 'mx', 'source': 'scripted'})
            sess.append('query.answered', {'question': '链况', 'kind': 'chain', 'answer': '（链况）'})
            sess.append('anchor.derived', {'round': 1, 'anchors': [{'id': 'a1', 'text': '改 main.py', 'target': '', 'tau': 'code'}]})
            self.assertEqual(ce.ui_state(sess.events), 'anchor-edit')


class SelfFaceRootTest(unittest.TestCase):
    """D4：自述面按当前 root 现生（顶层清单，隐藏项不进）。"""

    def test_listing_has_top_files_and_skips_hidden(self):
        with tempfile.TemporaryDirectory() as td:
            root = _mk_root(td)
            face = ce.self_face(root)
            self.assertIn('main.py', face, 'D4：顶层文件 main.py 没进自述面')
            self.assertIn('src/', face, 'D4：目录没带尾 /')
            self.assertIn('notes.md', face)
            for hidden in ('.sih', '.git', '.chat-work'):
                self.assertNotIn(hidden, face, f'D4：隐藏项 {hidden} 漏进自述面')
            self.assertNotIn('SENTINEL-NOT-FOR-PROMPT', face, 'D4：读到隐藏目录里的内容了')
            self.assertNotIn(str(root), face, 'D4：自述面带了根的绝对路径（外发提示词不该带）')

    def test_listing_truncates_and_sorts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'big'
            root.mkdir()
            for i in range(ce.SELF_FACE_MAX_ENTRIES + 5):
                (root / f'f{i:03d}.txt').write_text('x', encoding='utf-8')
            face = ce.self_face(root)
            self.assertIn(f'f{ce.SELF_FACE_MAX_ENTRIES - 1:03d}.txt', face)
            self.assertNotIn(f'f{ce.SELF_FACE_MAX_ENTRIES + 4:03d}.txt', face, 'D4：超量没截长')
            self.assertIn('截断', face, 'D4：截长没标出来')
            self.assertLess(face.index('f000.txt'), face.index('f001.txt'), 'D4：清单没按确定序排')

    def test_engine_root_reaches_answerer_prompt(self):
        """Engine 的 root 接到答问员：prompt 里见到 main.py，答案也照它答。"""
        with tempfile.TemporaryDirectory() as td:
            root = _mk_root(td)
            h = _Harness(td, root, lambda face: '入口文件是 main.py。' if 'main.py' in face else '看不到入口文件。')
            h.eng.feed(QUESTION)
            self.assertEqual(len(h.prompts), 1, '答问员调用次数不对')
            prompt = h.prompts[0]
            self.assertIn('main.py', prompt, 'D4：prompt 里没有当前 root 的 main.py')
            self.assertIn('src/', prompt)
            for hidden in ('.sih', '.git', '.chat-work'):
                self.assertNotIn(hidden, prompt, f'D4：隐藏项 {hidden} 进了外发 prompt')
            answers = [e['payload']['answer'] for e in h.sess.events if e['type'] == 'query.answered.llm']
            self.assertEqual(len(answers), 1)
            self.assertIn('main.py', answers[0], 'D4：答问没答出入口文件')
            self.assertEqual(h.answerer.face_root, root, 'D4：Engine root 没接到答问员 face_root')

    def test_answer_keeps_zero_task_zero_anchor(self):
        """验收：答出 main.py 后事件链照旧——零任务、零锚点、零计划。"""
        with tempfile.TemporaryDirectory() as td:
            h = _Harness(td, _mk_root(td), lambda face: '入口文件是 main.py。')
            h.eng.feed(QUESTION)
            kinds = [e['type'] for e in h.sess.events]
            for bad in ('anchor.derived', 'task.staged', 'plan.built', 'query.answered'):
                self.assertNotIn(bad, kinds, f'答问路径多出了 {bad}（问句不该进流水线）')
            self.assertEqual(ce.anchor_workbench(h.sess.events)['anchors'], [])
            self.assertIsNone(ce.last_plan(h.sess.events))


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
