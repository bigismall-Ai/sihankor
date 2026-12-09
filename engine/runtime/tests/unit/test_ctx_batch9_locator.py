"""批 9：定位卡从「只有测试帧」扩散到被测源码（一跳、静态、零模型）。

覆盖五件事：
  一 夹具仓 `pkg/mod.py:f`（测试 import 并调用后断言失败）→ preflight 的
     locator 必须含 `pkg/mod.py:f`，reason="导入邻居"；
  二 无 import 的失败测试 → locator 为空（测试名永远不进卡）；
  三 可扩散符号 >3 → 截断到 LOCATOR_MAX_ENTRIES 条；
  四 排序与安全：直接被调用 > 只被导入；条目只有 path／symbol／lineno／span／
     reason，没有测试名、断言文本、期望值；标准库／第三方不进卡；
  五 引擎链路：堆栈只有测试帧时，写手的 request 里仍有 locator 卡并指向源码。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import sys
import tempfile
import unittest
from pathlib import Path
import _control_env
from sihruntime import context as ctxmod
from sihruntime.devices import LOCATOR_MAX_ENTRIES, import_neighbor_entries, locator_entries, preflight
from sihruntime.engine import Engine
from sihruntime.providers import PROVIDERS, _final, _tool
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
ENTRY_KEYS = {'path', 'symbol', 'lineno', 'span', 'reason'}

def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')

def _make_repo(tmp: Path, *, mod: str, test: str, name: str='test_x.py') -> Path:
    repo = tmp / 'repo'
    (repo / 'pkg').mkdir(parents=True, exist_ok=True)
    _write(repo / 'pkg' / '__init__.py', '')
    _write(repo / 'pkg' / 'mod.py', mod)
    _write(repo / 'test' / name, test)
    return repo
MOD_ONE = 'def f():\n    return 1\n'
TEST_ONE = 'from pkg.mod import f\n\n\ndef test_x():\n    assert f() == 2\n'

class DiffusionFixture(unittest.TestCase):

    def test_locator_contains_source_symbol(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test=TEST_ONE)
            result = preflight(repo)
            self.assertFalse(result['passed'])
            self.assertTrue(result['frames'])
            self.assertTrue(all((f['selectable'] is False for f in result['frames'])), result['frames'])
            entries = result['locator']
            self.assertTrue(entries, '堆栈只有测试帧时定位卡不许为空')
            hit = [e for e in entries if e['path'] == 'pkg/mod.py' and e['symbol'] == 'f']
            self.assertEqual(len(hit), 1, entries)
            self.assertEqual(hit[0]['reason'], '导入邻居')
            self.assertLessEqual(hit[0]['span'][1] - hit[0]['span'][0] + 1, 60)
            self.assertEqual(set(hit[0]), ENTRY_KEYS)
            blob = json.dumps(entries, ensure_ascii=False)
            for banned in ('test_x', 'assert', '== 2', 'pytest'):
                self.assertNotIn(banned, blob)

    def test_no_import_means_empty_locator(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test='def test_y():\n    assert 1 == 2\n', name='test_y.py')
            result = preflight(repo)
            self.assertFalse(result['passed'])
            self.assertEqual(result['locator'], [], '没有 import 就没有扩散源，卡必须为空')

    def test_stdlib_and_third_party_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test='import json\nimport unittest\nfrom unittest import TestCase\nfrom pkg.mod import f\n\n\nclass T(TestCase):\n    def test_x(self):\n        self.assertEqual(f(), 2)\n')
            result = preflight(repo)
            paths = [e['path'] for e in result['locator']]
            self.assertIn('pkg/mod.py', paths)
            self.assertTrue(all((not p.startswith('unittest') for p in paths)))
            self.assertEqual(len(result['locator']), 1, result['locator'])

    def test_more_than_three_is_truncated(self):
        defs = ''.join((f'def f{i}():\n    return {i}\n\n\n' for i in range(1, 6)))
        names = ', '.join((f'f{i}' for i in range(1, 6)))
        calls = '\n'.join((f'    assert f{i}() == 0' for i in range(1, 6)))
        test = f'from pkg.mod import {names}\n\n\ndef test_many():\n{calls}\n'
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=defs, test=test, name='test_many.py')
            result = preflight(repo)
            entries = result['locator']
            self.assertEqual(len(entries), LOCATOR_MAX_ENTRIES, entries)
            self.assertEqual([e['symbol'] for e in entries], ['f1', 'f2', 'f3'])

    def test_called_symbols_rank_before_imported_only(self):
        mod = 'def g():\n    return 0\n\n\ndef f():\n    return 1\n'
        test = 'from pkg.mod import g, f\n\n\ndef test_x():\n    assert f() == 2\n'
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=mod, test=test)
            result = preflight(repo)
            symbols = [e['symbol'] for e in result['locator']]
            self.assertEqual(symbols[:2], ['f', 'g'], result['locator'])

    def test_plain_import_and_attribute_call(self):
        mod = 'def h():\n    return 0\n\n\ndef f():\n    return 1\n'
        test = 'import pkg.mod as m\n\n\ndef test_x():\n    assert m.f() == 2\n'
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=mod, test=test)
            result = preflight(repo)
            self.assertEqual([e['symbol'] for e in result['locator']], ['f'])

    def test_relative_import(self):
        mod = 'def f():\n    return 1\n'
        repo = Path(tempfile.mkdtemp()) / 'repo'
        (repo / 'pkg').mkdir(parents=True)
        _write(repo / 'pkg' / '__init__.py', '')
        _write(repo / 'pkg' / 'mod.py', mod)
        _write(repo / 'pkg' / 'test' / '__init__.py', '')
        _write(repo / 'pkg' / 'test' / 'test_rel.py', 'from ..mod import f\n\n\ndef test_x():\n    assert f() == 2\n')
        result = preflight(repo)
        self.assertIn(('pkg/mod.py', 'f'), [(e['path'], e['symbol']) for e in result['locator']])

    def test_no_test_frames_means_no_diffusion(self):
        frames = [{'path': 'src/x.py', 'lineno': 2, 'symbol': 'value', 'origin': 'unittest', 'start': 1, 'end': 2, 'selectable': True, 'rank': 0}]
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test=TEST_ONE)
            self.assertEqual(import_neighbor_entries(repo, frames), [])
            entries = locator_entries(frames, root=repo)
            self.assertEqual(entries[0]['path'], 'src/x.py')
            self.assertEqual(entries[0]['reason'], '堆栈命中')

class _CardProvider:
    """第一轮按定位卡读源码，第二轮交卷。"""
    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _CardProvider.CAPTURED.append({'notices': list(request.get('notices') or []), 'locator': request.get('locator')})
        if not any((h.get('tool') == 'read_file' for h in request.get('history') or [])):
            text = (request.get('locator') or {}).get('text', '')
            path = text.split(':', 1)[0] if ':' in text else 'pkg/mod.py'
            return _tool('read_file', {'path': path, 'start': 1, 'end': 5})
        return _final('按卡读完，交卷')
PROVIDERS['test-b9-locator'] = _CardProvider

def _write_policy(tmp: Path) -> tuple[Path, Path]:
    agents = tmp / 'agents.toml'
    agents.write_text('[agent.preflight]\ncharter = "零模型预检工"\nprovider = "scripted-writer"\nmodel = "demo"\ntools = ["preflight"]\nbudget = { calls = 2, tokens = 100, context_tokens = 1000 }\nmax_turns = 1\n\n[agent.writer]\ncharter = "写手：开工会给你一张定位卡（locator），按卡先读。"\nprovider = "test-b9-locator"\nmodel = "demo"\ntools = ["read_file"]\nbudget = { calls = 5, tokens = 10000, context_tokens = 8000 }\nmax_turns = 2\n', encoding='utf-8')
    plan = tmp / 'plan.toml'
    plan.write_text('[plan.p]\ndescription = "批 9 定位卡扩散链路"\n\n[[plan.p.step]]\nid = "preflight"\nagent = "preflight"\ntool = "preflight"\nneeds = []\n\n[[plan.p.step]]\nid = "investigate"\nagent = "writer"\nneeds = ["preflight"]\n', encoding='utf-8')
    return (agents, plan)

class EngineDiffusedCard(unittest.TestCase):

    def test_writer_gets_card_and_reads_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp, mod=MOD_ONE, test=TEST_ONE)
            agents, plan = _write_policy(tmp)
            _CardProvider.CAPTURED.clear()
            eng = Engine(tmp / 'run', agents_path=agents, plans_path=plan, demo_src=repo)
            sid = eng.create('修 pkg/mod.py', plan_id='p', arm='C', ctx=True)
            st = eng.state(sid)
            sess = eng.session(sid)
            self.assertEqual(st['done'], 'completed')
            self.assertEqual([e['payload'] for e in sess.ledger.events if e['type'] == 'task.failed'], [])
            required = [e['payload'] for e in sess.ledger.events if e['type'] == 'evidence.required'][0]
            self.assertEqual(required['audience'], 'builder')
            self.assertTrue(required['locator'])
            self.assertIn(('pkg/mod.py', 'f'), [(e['path'], e['symbol']) for e in required['locator']])
            cards = [r['locator'] for r in _CardProvider.CAPTURED if r['locator']]
            self.assertTrue(cards)
            self.assertIn('pkg/mod.py:f', cards[0]['text'])
            self.assertNotIn('test_x', cards[0]['text'])
            blob = sess.artifacts.get([e['payload'] for e in sess.ledger.events if e['type'] == 'context.assembled'][0]['ctx_ref'])
            locator_cards = [s for s in blob['sections'] if s['kind'] == 'locator']
            self.assertEqual(len(locator_cards), 1, blob['sections'])
            self.assertEqual(locator_cards[0]['mode'], 'inline')
            self.assertEqual(locator_cards[0]['derivation'], f"ev:{required['source_run']}")
            ctx_ev = [e['payload'] for e in sess.ledger.events if e['type'] == 'context.assembled'][0]
            plan_obj = sess.artifacts.get(ctx_ev['plan_ref'])
            loc_secs = [s for s in plan_obj['section'] if s['kind'] == 'locator']
            self.assertEqual(len(loc_secs), 1, plan_obj['section'])
            self.assertIn('pkg/mod.py:f', loc_secs[0]['content'])
            reads = [e['payload'] for e in sess.ledger.events if e['type'] == 'evidence.read']
            self.assertTrue(reads)
            self.assertEqual(reads[0]['path'], 'pkg/mod.py')
            self.assertTrue(all((r.get('span') for r in reads)))
            self.assertEqual(st['read_span']['invalid'], 0)
            self.assertTrue(eng.replay(sid)['ok'], eng.replay(sid)['problems'])

class CardSafety(unittest.TestCase):

    def test_entries_have_no_answer_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test=TEST_ONE)
            result = preflight(repo)
            for entry in result['locator']:
                self.assertEqual(set(entry), ENTRY_KEYS)
                self.assertEqual(entry['reason'], '导入邻居')
                self.assertGreaterEqual(entry['span'][0], 1)
                self.assertLessEqual(entry['span'][1] - entry['span'][0] + 1, 60)
            text = ctxmod.locator_text(result['locator'])
            self.assertIn('pkg/mod.py:f', text)
            for banned in ('test_x', 'assert', '2', 'pytest'):
                if banned == '2':
                    continue
                self.assertNotIn(banned, text)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_ctx_batch9_locator.py', 'env': {}, 'ledger': 'sandbox'}
