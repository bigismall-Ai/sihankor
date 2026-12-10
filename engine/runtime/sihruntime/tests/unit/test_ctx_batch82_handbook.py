"""批 82：说明书是机器现算的投影，不是手写文档。

钉九件事：
  一 同一输入连生成两次，输出逐字节相同；
  二 `--check` 遇到缺文件报错（非零）；
  三 `--check` 内容一致返回 0；
  四 改 1 字节后返回 1，并打印前 20 行 diff；
  五 新增一张能力面（临时 fixture）必须出现在生成结果里（不是硬编码）；
  六 工具表行数 == len(PLATES)；
  七 法条表包含 CTX-22 与 BLOB-01..05；
  八 已签／未签计数与 signoffs.ndjson（经包仓解析）一致；
  九 输出不含时间戳与 `/Users/` 绝对路径，固定小节顺序不变。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import re
import shutil
import os
import tempfile
import unittest
from pathlib import Path
from sihruntime import handbook
from sihruntime.devices import PLATES
import desk_gateway as _desk
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
BIN = _wake.path('file_runtime_bin_sih')
CAPABILITIES = '\n[capability.writer]\ncharter = "写手"\nprovider = "p"\nmodel = "m"\ntools = ["read_file"]\nbudget = { calls = 1, tokens = 2, context_tokens = 3 }\nmax_turns = 1\n\n[capability.newthing]\ncharter = "新能力面"\nprovider = "p"\nmodel = "m"\ntools = ["read_file", "search"]\nbudget = { calls = 9, tokens = 90, context_tokens = 9 }\nmax_turns = 2\n'
PLAN = '\n[plan.p]\ndescription = "fixture 计划"\n\n[[plan.p.step]]\nid = "s"\ncapability = "implementer"\nneeds = []\n'
TASKS = '\n[task.t]\ndescription = "fixture 任务"\nplan = "p"\nprofile = "long_horizon_bugfix"\ngate = "tests_pass"\n'
RENDER = '\n[[slot]]\nkind = "task"\nto = "user"\norder = 10\n'
BUDGETPOL = '\n[[agent]]\nname = "writer"\nbudget = { calls = 1, tokens = 2, context_tokens = 3 }\n'
CONTEXT = '\n[model]\nname = "context"\n\n[[formula]]\nfact_id = "CTX-01"\nsemantic_label = "上下文分节装配"\n'
BLOB = '\n[model]\nname = "blobstore"\n\n[[formula]]\nfact_id = "BLOB-01"\nsemantic_label = "往返恒等"\n'
SIGNPOL = '\n[packet]\nstore = "%s"\n' % _wake.rel('file_generated_model_signoff_packets')
BENCH_BANK = '\n[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes"]\nenv_forms = ["local-venv"]\ngates = ["nodes_pass"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes" }\n\n[run]\nmax_tokens = 1500000\nmax_rounds = 60\nscorecard_fields = ["question", "round", "tokens", "verdict", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution"]\nskip_terminals = ["pending", "awaiting_input"]\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n\n[[question]]\nid = "probe/one"\nbook = "questions/probe.toml"\n'
BENCH_QUESTION = '\n[question]\nid = "probe/one"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "bugfix_nodes"\nenabled = true\n\n[question.judge]\ngate = "nodes_pass"\nfail_to_pass = ["test_probe.py::test_probe"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file:///probe/one"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "true"\n\n[task]\ntext = "探针题面"\n'

def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    rest = text[start:]
    nxt = rest.find('\n## ', 1)
    return rest if nxt < 0 else rest[:nxt]

def _table_rows(section: str) -> list[str]:
    rows = [line for line in section.splitlines() if line.startswith('|')]
    return rows[2:]

def _cli(*argv: str) -> dict:
    """经总台起 runtime 命令面（唤醒上下文由总台在子进程里现建——本件不自己拼环境）。"""
    res = _desk.spawn({'tool': 'runtime', 'argv': [str(a) for a in argv]})
    out = (res.get('streams') or {}).get('stdout', '') or ''
    err = (res.get('streams') or {}).get('stderr', '') or ''
    return {'exit': res.get('device_exit_code'), 'stdout': out, 'stderr': err}

def _write_minimal(root: Path) -> None:
    import _face
    _face.stage_host_face(root)
    files = {_wake.rel('runtime_config', 'capabilities.toml'): CAPABILITIES, _wake.rel('runtime_config', 'plan.toml'): PLAN, _wake.rel('runtime_config', 'tasks.toml'): TASKS, _wake.rel('runtime_config', 'render_policy.toml'): RENDER, _wake.rel('core_mathematical_model', 'context.toml'): CONTEXT, _wake.rel('core_mathematical_model', 'blobstore.toml'): BLOB, _wake.rel('signoffs'): '', _wake.rel('core_law', 'signoff-policy.toml'): SIGNPOL, _wake.rel('core_law', 'assets.toml'): '', _wake.rel('core_law', 'budget-policy.toml'): BUDGETPOL, _wake.rel('bank_assets', 'bank.toml'): BENCH_BANK}
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    # 题库那一件按题库目录位写（目录位在盘；册名是本夹具自取的）
    qdir = root / _wake.rel('bench_data', 'questions')
    qdir.mkdir(parents=True, exist_ok=True)
    (qdir / 'probe.toml').write_text(BENCH_QUESTION, encoding='utf-8')
    for rel in (_wake.rel('runtime_sihruntime', 'devices.py'), _wake.rel('runtime_sihruntime', 'gates.py')):
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, dst)

class HandbookBatch82Test(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = handbook.render(REPO)
        cls.model = handbook.build_model(REPO)

    def test_generate_twice_byte_identical(self):
        self.assertEqual(handbook.render(REPO), handbook.render(REPO))

    def test_check_missing_file_errors(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'HANDBOOK.md'
            result = handbook.check_document(REPO, out)
            self.assertFalse(result.ok)
            self.assertTrue(result.missing)
            proc = _cli('handbook', '--check', '--out', str(out))
            self.assertNotEqual(proc['exit'], 0)
            self.assertIn('缺文件', proc['stderr'])

    def test_check_matches_returns_zero(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'HANDBOOK.md'
            out.write_text(self.text, encoding='utf-8')
            self.assertTrue(handbook.check_document(REPO, out).ok)

    def test_check_one_byte_change_returns_one_with_diff(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'HANDBOOK.md'
            bad = self.text.replace('## 1. 概览', '## 1. 概览X', 1)
            out.write_text(bad, encoding='utf-8')
            result = handbook.check_document(REPO, out)
            self.assertFalse(result.ok)
            self.assertFalse(result.missing)
            lines = result.diff.splitlines()
            self.assertTrue(lines)
            self.assertLessEqual(len(lines), 20)
            self.assertIn('--- disk', lines[0])
            proc = _cli('handbook', '--check', '--out', str(out))
            self.assertEqual(proc['exit'], 1)
            self.assertIn('--- disk', proc['stdout'])

    def test_new_capability_appears_from_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_minimal(root)
            text = handbook.render(root)
            self.assertIn('| newthing | 2 | 9/90/9 |', text)
            self.assertIn('- 能力面数：2', text)

    def test_tool_table_row_count_equals_plates(self):
        rows = _table_rows(_section(self.text, handbook.SECTIONS[2]))
        self.assertEqual(len(rows), len(PLATES))
        for name in PLATES:
            self.assertIn(f'| {name} |', self.text)

    def test_law_table_contains_ctx22_and_blob01_05(self):
        section = _section(self.text, handbook.SECTIONS[3])
        for fid in ('CTX-22', 'BLOB-01', 'BLOB-02', 'BLOB-03', 'BLOB-04', 'BLOB-05'):
            self.assertIn(f'| {fid} |', section)
        self.assertIn('| CTX-22 | 装配即送达 | 已签 |', section)

    def test_signed_counts_match_signoffs(self):
        packets = {}
        for path in sorted(_wake.path('file_generated_model_signoff_packets').glob('*.json')):
            doc = json.loads(path.read_text(encoding='utf-8'))
            packets[doc['packet_hash']] = doc
        signed = set()
        for line in _wake.path('signoffs').read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get('kind') not in ('human_signed', 'auto_signed'):
                continue
            for change in packets[ev['packet_hash']].get('changes') or []:
                signed.add(change['fact_id'])
        expected = sum((1 for row in self.model['laws'] if row['id'] in signed))
        self.assertEqual(self.model['signed'], expected)
        self.assertEqual(self.model['signed'] + self.model['unsigned'], len(self.model['laws']))
        overview = _section(self.text, handbook.SECTIONS[0])
        self.assertIn(f'- 已签：{expected}', overview)

    def test_no_timestamp_or_absolute_path(self):
        self.assertNotIn('/Users/', self.text)
        self.assertNotRegex(self.text, '\\b20\\d{2}-\\d{2}-\\d{2}\\b')
        self.assertNotRegex(self.text, '\\b\\d{2}:\\d{2}:\\d{2}\\b')

    def test_fixed_sections_in_order(self):
        positions = [self.text.index(heading) for heading in handbook.SECTIONS]
        self.assertEqual(positions, sorted(positions))
        self.assertTrue(self.text.startswith(handbook.HEADER + '\n'))
        self.assertRegex(self.text.splitlines()[1], '^<!-- inputs_sha: [0-9a-f]{16} -->$')

    def test_cli_check_green(self):
        proc = _cli('handbook', '--check')
        self.assertEqual(proc['exit'], 0, proc['stderr'] + proc['stdout'])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
