"""题库建设批（bench-bank）——考卷：题库装载即验、判卷金标自验、跑批器四件套。

本件是**考题先写后码**的落点（铁律七）：先落考题（跑出红），再写实现转绿。

六组考题（照施工图）：

  ① 装载即验负例：缺出处拒／类别越闭集拒／judge 缺参拒／环境形越闭集拒／id 重复拒；
     正例：真题库装载全绿，且每题必带出处三元组（出处名＋许可＋快照指纹）。
  ② 判卷双向：金标→必过、错补丁→必 fail、无补丁→必 fail（离线小靶场，常驻）。
     真题（20 道 SWE）双向由 `sih bench selfcheck` 跑（需备好靶场，见下）。
  ③ prepare：local-venv 真 clone 装（真网络真安装；用 SIH_BENCH_PREPARE=1 开，
     默认跳过以免 CI 每次都拉 20 个仓）。
  ④ run dry-run：模型缺席→如实回退不硬凑（零模型调用、零 token）。
  ⑤ scorecard 重放同分（append-only 账，重放算分与原分一致）。
  ⑥ 金标隔离：跑批器喂给引擎的材料里 grep 不到金标 diff 内容（防泄漏考题——
     工单编译面单独验：accept_cmds 不含金标内容）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

      （或 python3 -m unittest discover -s tests -p "test_bench_bank.py" -v）
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from bench import bank as bankmod
from bench import judge as judgemod
from bench import runner as runnermod
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
BANK_PATH = _wake.path('runtime_bench') / 'bank.toml'
EXPECTED_SWE_LITE = 20
EXPECTED_TERMINAL_BENCH = 3
EXPECTED_SELF = 2
MINIMAL_BANK = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\nmax_tokens = 1500000\nmax_rounds = 60\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution"]\nskip_terminals = ["pending", "awaiting_input"]\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'
GOOD_QUESTION = '[question]\nid = "probe/one"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "recreate"\nenabled = true\n\n[question.judge]\ngate = "command"\naccept_cmds = ["true"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "https://github.com/example/probe.git"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "pip install -e ."\n\n[task]\ntext = "探针题面"\n\n[material]\ngold = "gold/probe/one"\n'

def _write_bank(tmp: Path, question_body: str, extra: str='') -> Path:
    """写一份临时题库（题面件与册子一起），返回 bank.toml 路径。"""
    book_dir = tmp / 'questions'
    book_dir.mkdir(parents=True, exist_ok=True)
    (book_dir / 'probe.toml').write_text(question_body, encoding='utf-8')
    path = tmp / 'bank.toml'
    path.write_text(MINIMAL_BANK + extra + '\n[[question]]\nid = "probe/one"\nbook = "questions/probe.toml"\n', encoding='utf-8')
    return path

class BankLoadNegatives(unittest.TestCase):
    """① 装载即验：缺出处／越闭集／缺参／id 重复——一律拒载。"""

    def _reject(self, question_body: str, needle: str) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = _write_bank(Path(td), question_body)
            with self.assertRaises(bankmod.BankError) as ctx:
                bankmod.load_bank(path)
            self.assertIn(needle, str(ctx.exception))

    def test_missing_source_rejected(self):
        body = GOOD_QUESTION.replace('source = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\n', '')
        self._reject(body, '出处')

    def test_missing_license_rejected(self):
        body = GOOD_QUESTION.replace('license = "MIT", ', '')
        self._reject(body, '许可')

    def test_missing_fingerprint_rejected(self):
        body = GOOD_QUESTION.replace(', fingerprint = "sha256:deadbeef"', '')
        self._reject(body, '指纹')

    def test_category_outside_closed_set_rejected(self):
        body = GOOD_QUESTION.replace('category = "recreate"', 'category = "bugfixish"')
        self._reject(body, '类别')

    def test_judge_missing_param_rejected(self):
        body = GOOD_QUESTION.replace('accept_cmds = ["true"]\n', '')
        self._reject(body, 'judge')

    def test_nodes_pass_without_fail_to_pass_rejected(self):
        body = GOOD_QUESTION.replace('gate = "command"', 'gate = "nodes_pass"')
        self._reject(body, 'judge')

    def test_env_form_outside_closed_set_rejected(self):
        body = GOOD_QUESTION.replace('form = "local-venv"', 'form = "local-nap"')
        self._reject(body, '环境形')

    def test_env_missing_param_rejected(self):
        body = GOOD_QUESTION.replace('base_commit = "0000000000000000000000000000000000000000"\n', '')
        self._reject(body, '环境形')

    def test_duplicate_id_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            book_dir = tmp / 'questions'
            book_dir.mkdir(parents=True, exist_ok=True)
            (book_dir / 'a.toml').write_text(GOOD_QUESTION, encoding='utf-8')
            (book_dir / 'b.toml').write_text(GOOD_QUESTION, encoding='utf-8')
            path = tmp / 'bank.toml'
            path.write_text(MINIMAL_BANK + '\n[[question]]\nid = "probe/one"\nbook = "questions/a.toml"\n\n[[question]]\nid = "probe/one"\nbook = "questions/b.toml"\n', encoding='utf-8')
            with self.assertRaises(bankmod.BankError) as ctx:
                bankmod.load_bank(path)
            self.assertIn('重复', str(ctx.exception))

    def test_unknown_judge_gate_rejected(self):
        body = GOOD_QUESTION.replace('gate = "command"', 'gate = "vibes_pass"')
        self._reject(body, 'judge')

class BankRealBank(unittest.TestCase):
    """① 正例：真题库装载全绿；三考场齐；每题必带出处三元组。"""

    @classmethod
    def setUpClass(cls):
        cls.bank = bankmod.load_bank(BANK_PATH)

    def test_real_bank_loads(self):
        self.assertGreaterEqual(len(self.bank.questions), 1)
        self.assertEqual(self.bank.schema['categories'], ['bugfix_nodes', 'bugfix', 'gui_web', 'recreate'])
        self.assertEqual(self.bank.schema['env_forms'], ['local-venv', 'remote-docker'])

    def test_three_venues_present(self):
        origins = [q.source['origin'] for q in self.bank.questions]
        swe = [o for o in origins if o.startswith('swe-bench-lite:')]
        tb = [o for o in origins if o.startswith('terminal-bench:')]
        slf = [o for o in origins if o.startswith('self:')]
        self.assertEqual(len(swe), EXPECTED_SWE_LITE, origins)
        self.assertEqual(len(tb), EXPECTED_TERMINAL_BENCH, origins)
        self.assertEqual(len(slf), EXPECTED_SELF, origins)

    def test_every_question_has_provenance(self):
        for q in self.bank.questions:
            self.assertTrue(q.source['origin'].strip(), q.id)
            self.assertTrue(q.source['license'].strip(), q.id)
            self.assertTrue(q.source['fingerprint'].strip(), q.id)

    def test_every_question_has_task_text_and_judge(self):
        for q in self.bank.questions:
            self.assertTrue(q.task_text.strip(), q.id)
            self.assertIn(q.judge['gate'], ('nodes_pass', 'command'), q.id)

def _mini_repo(root: Path) -> Path:
    """造一个离线小靶场：一个带 bug 的函数 + 一个单测节点。"""
    root.mkdir(parents=True, exist_ok=True)
    (root / 'calc.py').write_text('def add(a, b):\n    return a - b   # BUG：这里应该是加法\n', encoding='utf-8')
    (root / 'test_calc.py').write_text("import unittest\n\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\nif __name__ == '__main__':\n    unittest.main()\n", encoding='utf-8')
    return root
GOLD_PATCH = 'diff --git a/calc.py b/calc.py\n--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b   # BUG：这里应该是加法\n+    return a + b\n'
WRONG_PATCH = 'diff --git a/calc.py b/calc.py\n--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b   # BUG：这里应该是加法\n+    return a + b + 1\n'

class JudgeBidirectional(unittest.TestCase):
    """② 金标→过；错补丁→fail；无补丁→fail（离线小靶场，常驻）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.work = _mini_repo(self.tmp / 'work')
        self.question = {'id': 'probe/mini', 'category': 'bugfix_nodes', 'judge': {'gate': 'nodes_pass', 'fail_to_pass': ['test_calc.py::TestAdd::test_add']}}

    def _judge(self) -> dict:
        return judgemod.judge(self.question, self.work, python=sys.executable)

    def test_no_patch_fails(self):
        out = self._judge()
        self.assertEqual(out['verdict'], 'fail', out)

    def test_gold_patch_passes(self):
        applied = judgemod.apply_patch(self.work, GOLD_PATCH)
        self.assertTrue(applied['applied'], applied)
        out = self._judge()
        self.assertEqual(out['verdict'], 'pass', out)

    def test_wrong_patch_fails(self):
        applied = judgemod.apply_patch(self.work, WRONG_PATCH)
        self.assertTrue(applied['applied'], applied)
        out = self._judge()
        self.assertEqual(out['verdict'], 'fail', out)

    def test_judge_is_zero_llm(self):
        """判卷器零 LLM：判卷面不得出现任何模型端口／出网调用。"""
        src = (_wake.path('runtime_bench') / 'judge.py').read_text(encoding='utf-8').lower()
        for word in ('model_call', 'chat/completions', 'openai', 'anthropic', 'api_key', 'make_provider', 'urllib.request', 'requests.post'):
            self.assertNotIn(word, src, f'判卷器源码出现模型／出网面词：{word}')

class SelfcheckOnPreparedRanges(unittest.TestCase):
    """② 真题面双向：已备好靶场的 SWE 题——金标过、错补丁 fail（需真装环境）。"""

    def test_prepared_swe_questions_are_bidirectional(self):
        bank = bankmod.load_bank(BANK_PATH)
        targets = [q for q in bank.questions if q.source['origin'].startswith('swe-bench-lite:')]
        checked = 0
        skipped: list[str] = []
        for q in targets:
            range_dir = runnermod.range_dir(q.id)
            if not (range_dir / 'repo' / '.git').is_dir():
                skipped.append(q.id)
                continue
            out = runnermod.selfcheck_one(bank, q.id)
            self.assertEqual(out['verdict'], 'pass', f'{q.id}: {out}')
            self.assertTrue(out['gold_pass'], f'{q.id}: {out}')
            self.assertTrue(out['nopatch_fail'], f'{q.id}: {out}')
            self.assertTrue(out['wrongpatch_fail'], f'{q.id}: {out}')
            checked += 1
        if checked == 0:
            self.skipTest('未备好靶场（先跑 `sih bench prepare`）：跳过 ' + ','.join(skipped[:5]))

class PrepareLocalVenv(unittest.TestCase):
    """③ local-venv：一道真 clone 真装（默认跳过；SIH_BENCH_PREPARE=1 开）。"""

    def test_prepare_clones_and_installs_lightest_question(self):
        if os.environ.get('SIH_BENCH_PREPARE') != '1':
            self.skipTest('真 clone 装需网络；用 SIH_BENCH_PREPARE=1 开')
        bank = bankmod.load_bank(BANK_PATH)
        q = runnermod.lightest_local_question(bank)
        self.assertIsNotNone(q, '题库里应有 local-venv 题')
        out = runnermod.prepare(bank, q.id)
        self.assertEqual(out['status'], 'ok', out)
        self.assertTrue((out['range'] / 'repo' / '.git').is_dir(), out)
        self.assertTrue((out['range'] / 'venv' / 'bin' / 'python').exists(), out)

class RunDryRun(unittest.TestCase):
    """④ dry-run 档：管线接到「模型缺席如实回退」即算通；零模型调用。"""

    def test_dry_run_reports_model_absent_honestly(self):
        bank = bankmod.load_bank(BANK_PATH)
        q = next((x for x in bank.questions if x.category == 'recreate' and x.env['form'] == 'local-venv'))
        out = runnermod.run_dry(bank, q.id, provider='')
        self.assertEqual(out['status'], 'model_absent', out)
        self.assertEqual(out['model_calls'], 0, out)
        self.assertEqual(out['tokens'], 0, out)
        self.assertTrue(out['reason'], '缺席原因要如实记，不得吞')

    def test_dry_run_compiles_workorder_for_recreate(self):
        bank = bankmod.load_bank(BANK_PATH)
        q = next((x for x in bank.questions if x.category == 'recreate' and x.env['form'] == 'local-venv'))
        out = runnermod.run_dry(bank, q.id, provider='')
        self.assertIn('workorder', out)
        self.assertTrue(out['workorder']['accept_cmds'], out)
        self.assertEqual(out['task_class'], 'task.recreate', out)

class ScorecardReplay(unittest.TestCase):
    """⑤ 成绩账：只追加；重放算分与原分一致。"""

    def test_replay_recomputes_same_score(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            runnermod.append_score(root, {'question': 'probe/one', 'round': 1, 'tokens': 0, 'verdict': 'pass', 'source': 'self:probe'})
            runnermod.append_score(root, {'question': 'probe/two', 'round': 1, 'tokens': 0, 'verdict': 'fail', 'source': 'self:probe'})
            first = runnermod.replay_score(root)
            second = runnermod.replay_score(root)
            self.assertEqual(first, second)
            self.assertEqual(first['total'], 2)
            self.assertEqual(first['passed'], 1)
            self.assertIsNone(first['score'])
            self.assertEqual(first['score_status'], 'insufficient_judge_coverage')
            cov = first['judge_coverage']
            self.assertFalse(cov['valid'], cov)
            self.assertEqual(cov['total'], 2, cov)
            self.assertEqual(cov['judged'], 0, cov)
            names = runnermod.scorecard_fields(bankmod.load_bank())
            for row in ({'question': 'probe/one', 'round': 1, 'tokens': 0, 'verdict': 'pass', 'source': 'self:probe'}, {'question': 'probe/two', 'round': 1, 'tokens': 0, 'verdict': 'fail', 'source': 'self:probe'}):
                payload = {k: row.get(k) for k in names}
                payload['attempt'] = 1
                runnermod.append_coverage(root, runnermod.score_ref_of(payload), question=str(payload.get('question') or ''), session_id=str(payload.get('session_id') or ''), verdict=str(payload.get('verdict') or ''), coverage_class='judged', failure_class='judged')
            scored = runnermod.replay_score(root)
            self.assertTrue(scored['judge_coverage']['valid'], scored['judge_coverage'])
            self.assertEqual(scored['score'], 0.5, scored)
            self.assertEqual(scored['score_status'], 'scored', scored)

    def test_append_only_no_rewrite(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            runnermod.append_score(root, {'question': 'probe/one', 'round': 1, 'tokens': 0, 'verdict': 'pass', 'source': 'self:probe'})
            path = runnermod.scorecard_path(root)
            before = path.read_bytes()
            runnermod.append_score(root, {'question': 'probe/one', 'round': 2, 'tokens': 0, 'verdict': 'pass', 'source': 'self:probe'})
            after = path.read_bytes()
            self.assertTrue(after.startswith(before), '成绩账只追加，不改写旧行')

class GoldIsolation(unittest.TestCase):
    """⑥ 防泄漏：喂给引擎的材料里 grep 不到金标 diff 内容。"""

    @classmethod
    def setUpClass(cls):
        cls.bank = bankmod.load_bank(BANK_PATH)

    def test_engine_material_has_no_gold_diff(self):
        for q in self.bank.questions:
            material = runnermod.engine_material(q)
            blob = json.dumps(material, ensure_ascii=False)
            for gold in runnermod.gold_files(q):
                if not gold.is_file():
                    continue
                if gold == runnermod.test_material_file(q):
                    continue
                text = gold.read_text(encoding='utf-8', errors='replace')
                for line in text.splitlines():
                    line = line.strip()
                    if not line or line.startswith(('---', '+++', 'diff --git', '@@', 'index ')):
                        continue
                    if gold.suffix == '.patch':
                        if not line.startswith('+'):
                            continue
                        payload = line[1:].strip()
                    else:
                        payload = line
                    if len(payload) < 8:
                        continue
                    self.assertNotIn(payload, blob, f'{q.id}: 金标内容泄进引擎材料')

    def test_workorder_accept_cmds_have_no_gold(self):
        for q in self.bank.questions:
            if q.category != 'recreate':
                continue
            material = runnermod.engine_material(q)
            cmds = ' '.join(material.get('accept_cmds') or [])
            for gold in runnermod.gold_files(q):
                if not gold.is_file():
                    continue
                for line in gold.read_text(encoding='utf-8', errors='replace').splitlines():
                    if line.startswith('+') and len(line) > 8:
                        self.assertNotIn(line[1:].strip(), cmds, f'{q.id}: accept_cmds 含金标')

    def test_runner_source_declares_gold_isolation(self):
        src = (_wake.path('runtime_bench') / 'runner.py').read_text(encoding='utf-8')
        self.assertIn('金标', src, '跑批器源码须写死「金标绝不喂引擎」的约束')

class BenchCliSurface(unittest.TestCase):
    """⑦ CLI：list／prepare／selfcheck／run／scorecard 五个子命令在位。"""

    def test_cli_has_five_subcommands(self):
        from bench import cli as climod
        parser = climod.build_parser()
        actions = [a for a in parser._actions if getattr(a, 'choices', None)]
        names = set()
        for action in actions:
            names.update(action.choices or {})
        for want in ('list', 'prepare', 'selfcheck', 'run', 'scorecard'):
            self.assertIn(want, names)

    def test_cli_list_runs_offline(self):
        from bench import cli as climod
        buf = []
        code = climod.main(['list'], out=buf.append)
        self.assertEqual(code, 0)
        text = '\n'.join(buf)
        self.assertIn('题数', text)

    def test_cli_is_registered_in_registry(self):
        """册盘对表：bench 行在注册表里（in_gates=false 一行＋裁定口径）。"""
        reg = (_wake.path('core_law') / 'cli-registry.toml').read_text(encoding='utf-8')
        self.assertIn('name = "bench"', reg)
        self.assertIn('runtime/bench/', reg)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/bench/tests/unit/test_bench_bank.py', 'env': {}, 'ledger': 'sandbox'}
