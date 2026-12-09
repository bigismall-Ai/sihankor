"""LlmDecomposer 传输层缺席翻译（fix/llm-absent-wrap；真跑 2026-11-11 暴露的裸崩）。

真跑实测（live-e2e/cli-crash-demo.out/.err）：--decomposer llm 撞上端点报错
（curl --fail-with-body rc=22＝HTTP 401 一类）时，LlmDecomposer._ask 里
self.transport(...) 抛出的 chat_proposer.ProposerAbsent 没被翻成 DecomposerAbsent
——DecomposerSeat.route/decompose 只接 DecomposerAbsent，整条会话循环裸崩
exit 1＋裸 traceback。教义＝缺席＝优雅回退剧本演员顶位＋一行如实记
（intent.routed 的 reason＋hypothesis.progress 缺席行）＋exit 0。

两层负例（修复前 SeatWrap 以 ProposerAbsent 裸抛红、CliExitZero 以 exit 1＋
Traceback 红——红得起来才算负例）：
- SeatWrap（席面，照 run_loop 的 llm 档接线 router=None）：transport 抛
  ProposerAbsent("端点报错") 的 LlmDecomposer 接真 DecomposerSeat 喂一条意图
  ——不崩、剧本演员顶位（anchor.derived 有锚点入列）、intent.routed
  via=heuristic 且 reason=端点报错（原因如实进事件不吞）、hypothesis.progress
  有「拆解席缺席（原因：端点报错）——回退剧本演员顶位」行、席面 absent_reason 照记。
- CliExitZero（CLI 面，真进程真 curl）：子进程跑 py/chat_entry.py --decomposer llm，
  端点指不可达本地口（SIH_BASE_URL=http://127.0.0.1:9 → curl 拒连 →
  ProposerAbsent「端点不可达」）——整跑 exit 0、stderr 无 Traceback、会话账
  intent.routed.reason＝端点不可达＋缺席行如实（不吞原因）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import chat_entry as ce
import chat_proposer
import desk_gateway as _desk
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
ABSENT_INTENT = '给工具库加一个 slugify 函数并附三个单元测试用例'

class SeatWrap(unittest.TestCase):
    """席面负例：传输层缺席必须被包成 DecomposerAbsent，走既有优雅回退路。"""

    def setUp(self):
        import shutil
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.intents = self.tmp / 'intent-events.ndjson'
        os.environ['SIH_INTENT_EVENTS'] = str(self.intents)
        self.addCleanup(os.environ.pop, 'SIH_INTENT_EVENTS', None)
        self.ledger = self.tmp / 'chat-session.ndjson'
        self.errs: list[str] = []

    def test_transport_absent_wrapped_graceful(self):

        def _fx_absent(url, headers, payload, timeout):
            raise chat_proposer.ProposerAbsent('端点报错')
        llm = ce.LlmDecomposer(transport=_fx_absent, recordings_dir=self.tmp / 'rec')
        sess = ce.Session(self.ledger, clock=lambda: 1790000000.0)
        sess.append('session.opened', {'sid': 'absent', 'source': 'llm'})
        seat = ce.DecomposerSeat(llm, ce.ScriptedDecomposer(), lambda t: sess.append('hypothesis.progress', {'note': t}))
        eng = ce.ChatEngine(sess, seat, self.errs.append, root=self.tmp)
        eng.feed(ABSENT_INTENT)
        types = [e['type'] for e in sess.events]
        self.assertIn('intent.routed', types)
        routed = next((e['payload'] for e in sess.events if e['type'] == 'intent.routed'))
        self.assertEqual(routed['kind'], 'task')
        self.assertEqual(routed['via'], 'heuristic')
        self.assertEqual(routed.get('reason'), '端点报错')
        self.assertIn('anchor.derived', types)
        derived = next((e['payload'] for e in sess.events if e['type'] == 'anchor.derived'))
        self.assertTrue(derived['anchors'], '回退剧本演员顶位须产锚点入列')
        prog = [e['payload']['note'] for e in sess.events if e['type'] == 'hypothesis.progress']
        self.assertTrue(any(('拆解席缺席' in n and '原因：端点报错' in n and ('剧本演员' in n) for n in prog)), prog)
        self.assertEqual(seat.absent_reason, '端点报错')
        self.assertEqual(seat.absent_hops, ['端点报错'])

class CliExitZero(unittest.TestCase):
    """CLI 面负例：真进程真 curl，端点不可达时整跑必须 exit 0（修复前 exit 1 裸崩）。"""

    def test_cli_llm_decomposer_endpoint_absent_exit_zero(self):
        tmp = Path(tempfile.mkdtemp())
        import shutil
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        seats_root = tmp / 'seats-root'
        (seats_root / '.sih').mkdir(parents=True)
        (seats_root / '.sih' / 'seats.toml').write_text('[seats]\nchat-decomposer = "fx-go-access"\n', encoding='utf-8')
        (seats_root / '.sih' / 'keys.toml').write_text('[fx-go-access]\nvendor        = "FxVendor"\nprotocol      = "openai-compatible"\nbase_url      = ""\napi_key       = ""\ndefault_model = "fixture-absent"\nlegacy_env    = { base_url = "SIH_BASE_URL", model = "SIH_MODEL", api_key = "SIH_API_KEY" }\n\n[fx-go-access.model."fixture-absent"]\nnote = "夹具"\n', encoding='utf-8')
        ledger = tmp / 'chat-session.ndjson'
        # 器件子进程一律经总台起（唤醒上下文由总台在子进程里现建——本件不自己拼环境）
        res = _desk.spawn({'file': str(_wake.path('file_py_chat_entry_py')),
                           'argv': ['--ledger', str(ledger), '--decomposer', 'llm',
                                    '--worker', 'scripted', '--plain'],
                           'env': {'SIH_BASE_URL': 'http://127.0.0.1:9',
                                   'SIH_MODEL': 'fixture-absent',
                                   'SIH_SEATS_ROOT': str(seats_root),
                                   'SIH_INTENT_EVENTS': str(tmp / 'intent-events.ndjson'),
                                   'SIH_TOWER_PYTHON': str(tmp / 'no-such-python'),
                                   'NO_PROXY': '*', 'PYTHONIOENCODING': 'utf-8',
                                   'SIH_EYE_OFFLINE': None, 'http_proxy': None,
                                   'https_proxy': None, 'all_proxy': None,
                                   'HTTP_PROXY': None, 'HTTPS_PROXY': None, 'ALL_PROXY': None},
                           'cwd': str(tmp), 'stdin': ABSENT_INTENT + '\n', 'timeout': 180})
        stdout = (res.get('streams') or {}).get('stdout', '') or ''
        stderr = (res.get('streams') or {}).get('stderr', '') or ''
        self.assertEqual(res.get('device_exit_code'), 0, f'缺席须优雅收场 exit 0（stderr 尾：\n{stderr[-2000:]}）')
        self.assertNotIn('Traceback', stderr)
        rows = [json.loads(ln) for ln in ledger.read_text(encoding='utf-8').splitlines() if ln.strip()]
        routed = [r['payload'] for r in rows if r['type'] == 'intent.routed']
        self.assertEqual(routed[-1].get('reason'), '端点不可达')
        notes = [r['payload']['note'] for r in rows if r['type'] == 'hypothesis.progress']
        self.assertTrue(any(('拆解席缺席' in n and '原因：端点不可达' in n and ('剧本演员' in n) for n in notes)), notes)
        self.assertIn('anchor.derived', [r['type'] for r in rows])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
