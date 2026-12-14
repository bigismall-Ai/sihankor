"""入库通道开口考题面（test_intake_openings）——开口两面的自测。

两型（P4-B12·K-P2·intake）：
  一、book（读面）：归属书表（前缀 → 书册文件）——调用方据此知道新条目该入哪本册。
  二、check（读面）：判一条草稿能不能入册（干跑，**不落盘**）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


替身草稿一律落临时目录（不碰仓内任何件）；check 面只读，不许落件。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
import desk_gateway as _desk
REPO = _wake.project_dir(Path(__file__))
TOOL = 'intake'
DRAFT_OK = 'fact_id = "EVI-99"\nsemantic_label = "开口自证条目"\nexpression = "ev(z, claim) = pass"\ngloss = "开口自证：证据判一条断言为过。"\naxiom_context = ["AX-PAIRING", "AX-HASH"]\nderived_from = []\nclaim = "开口自证：证据判一条断言为过。"\nterms = []\n[[case]]\nid = "EVI-99-1"\nexpected = true\nnote = "开口自证夹具"\n[case.assign]\nz = "z1"\nclaim = "c1"\n'
DRAFT_BAD = 'fact_id = "ZZZ-01"\nexpression = "ev(z, claim) = pass"\n'

def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        return json.loads(text)
    raise AssertionError(f'命令无回执行：stdout={stdout!r}')

def _run(*argv: str) -> dict:
    """经总台跑 intake；回执＝末行 JSON＋exit＋stdout＋stderr。"""
    env = dict(os.environ) if None is None else dict(None)
    res = _desk.call({'tool': TOOL, 'face': 'cli',
                      'payload': {'project_dir': str(_wake.project_dir()),
                                  'return_streams': True},
                      'cli': {'argv': [str(a) for a in argv], 'env': env}})
    out = (res.get('streams') or {}).get('stdout', '') or ''
    err = (res.get('streams') or {}).get('stderr', '') or ''
    return {'exit': res.get('device_exit_code'), 'json': _last_json(out),
            'stdout': out, 'stderr': err, 'envelope': res}

class OpeningsBase(unittest.TestCase):
    """共用夹具：临时替身草稿（不碰仓内任何件）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='intake-openings-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ok_draft = self.tmp / 'draft-ok.toml'
        self.ok_draft.write_text(DRAFT_OK, encoding='utf-8')
        self.bad_draft = self.tmp / 'draft-bad.toml'
        self.bad_draft.write_text(DRAFT_BAD, encoding='utf-8')

    def check(self, draft: Path) -> dict:
        return _run('check', '--draft', str(draft))

class BookFaceTest(OpeningsBase):
    """型一：book 读面。"""

    def test_10_book_maps_prefix_to_book_file(self):
        res = _run('book')
        self.assertEqual(res['exit'], 0, res['stdout'])
        detail = res['json']['detail']
        self.assertEqual(res['json']['status'], 'ok')
        self.assertEqual(detail['count'], len(detail['books']))
        self.assertEqual(detail['books']['PGL'], 'ledger.toml')
        self.assertEqual(detail['books']['ONT'], 'layer-boundary.toml')
        self.assertIn('ledger.toml', detail['book_files'])

    def test_11_book_rejects_extra_argument(self):
        """负例：book 是零参命令——多给参数即用法错（退 2），不许当没看见。"""
        res = _run('book', '多余')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_12_book_creates_no_file(self):
        """只读面：不许在盘上落件。"""
        before = sorted((p.name for p in self.tmp.iterdir()))
        _run('book')
        after = sorted((p.name for p in self.tmp.iterdir()))
        self.assertEqual(before, after, '只读面竟在盘上落了件')

class CheckFaceTest(OpeningsBase):
    """型二：check 读面（判一条草稿能不能入册）。"""

    def test_20_check_passes_valid_draft(self):
        res = self.check(self.ok_draft)
        self.assertEqual(res['exit'], 0, res['stdout'])
        self.assertEqual(res['json']['status'], 'ok')
        detail = res['json']['detail']
        self.assertEqual(detail['problems'], [])
        self.assertTrue(detail['info']['identity'], '过闸草稿该给身份')

    def test_21_check_rejects_draft_with_problems(self):
        """负例（真能杀）：草稿有红单即拦（退 1，status=reject），不许放行。"""
        res = self.check(self.bad_draft)
        self.assertNotEqual(res['exit'], 0, '有红单的草稿竟绿了')
        self.assertEqual(res['exit'], 1)
        self.assertEqual(res['json']['status'], 'reject')
        self.assertTrue(res['json']['detail']['problems'], '有红单却没带 problems')

    def test_22_check_rejects_missing_draft_file(self):
        """负例：草稿缺件即用法错（退 2）——不许当空草稿过闸。"""
        res = _run('check', '--draft', str(self.tmp / 'no-such-draft.toml'))
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_23_check_rejects_broken_toml(self):
        """负例：坏 TOML 即用法错（退 2）——不许当空草稿过闸。"""
        broken = self.tmp / 'broken.toml'
        broken.write_text('fact_id = "EVI-99\n', encoding='utf-8')
        res = _run('check', '--draft', str(broken))
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_24_check_requires_draft_argument(self):
        """负例：缺 --draft 即用法错（退 2）——不许读 stdin 或猜路径。"""
        res = _run('check')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_25_check_rejects_unknown_flag(self):
        """负例：不认的参数即用法错（退 2）——不许静默忽略。"""
        res = _run('check', '--draft', str(self.ok_draft), '--write')
        self.assertEqual(res['exit'], 2, res['stdout'])
        self.assertEqual(res['json']['status'], 'usage')

    def test_26_check_never_writes(self):
        """只读面：check 不许落件（与位置参数形的写面 `--write` 相对）。"""
        before = sorted((p.name for p in self.tmp.iterdir()))
        self.check(self.ok_draft)
        after = sorted((p.name for p in self.tmp.iterdir()))
        self.assertEqual(before, after, '只读面竟在盘上落了件')
class HelpUsageTest(unittest.TestCase):
    """--help／-h（唯一一个参数）：只回用法文本，不起入库动作、不写任何文件。"""

    def test_help_prints_usage_and_skips_work(self):
        import contextlib
        import io
        from unittest import mock
        import intake

        def _boom(*_a, **_k):
            raise AssertionError('问用法时起了业务动作')

        for flag in ('--help', '-h'):
            buf = io.StringIO()
            with mock.patch.object(intake, 'replay_all', _boom), \
                    mock.patch.object(intake, 'check_draft', _boom), \
                    mock.patch.object(intake, 'write_draft', _boom), \
                    mock.patch.object(intake, 'cmd_book', _boom), \
                    mock.patch.object(intake, 'cmd_check', _boom), \
                    contextlib.redirect_stdout(buf):
                rc = intake.main([flag])
            self.assertEqual(rc, 2, flag)
            self.assertIn('--replay-all', buf.getvalue(), flag)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
