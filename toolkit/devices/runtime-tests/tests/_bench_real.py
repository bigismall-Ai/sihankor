"""共享夹具 `_bench_real`——bench 真模型档考题的**共用地盘**（多家当夹具用）。

为什么有这一份：真模型档的地盘（临时 ``SIH_BENCH_ROOT`` ＋ 探针题库 ＋ 迷你靶场）
被六件测试当夹具用（engine/runtime/bench 的五件 ＋ engine/runtime 的一件）——搬后
跨家 import 落空。规矩（R204／R209）：**测试件不许 import 别的家的测试件**；被多家
共用的那部分抽进**唯一登记的夹具家**（``toolkit/devices/runtime-tests/tests/``），
各家从这儿取。

本件只放**被共用的那部分**（常量＋两个备盘帮手＋共用地盘基类）；真模型档的**用例**
仍在 ``tests/acceptance/runtime-bench/test_bench_real.py``（用例不许搬家）。

取法：``import _bench_real as BR``（裸名——夹具家本身在搜索路径上，见登记面
``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from bench import bank as bankmod
from bench import runner as runnermod
FIXTURE_PROVIDER = 'scripted-writer'
MINI_SCHEMA = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\n# token 账缺省 0＝不限制（2026-11-25 裁定）——夹具与生产册同口径；护栏越线考题\n# 显式给正数（见 RealRunNegatives.test_token_guardrail_exceeded_records_aborted_row）。\nmax_tokens = 0\nmax_rounds = 60\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution", "transport"]\n# 前置闸**关**着（skip_terminals 空表＝闸关，如实不猜）：本件考的是四件管线\n# 本身（推进到底／会话持久／独立判卷／成绩落账），夹具会话收在「等人签」上——\n# 闸开着的话这单按新口径不计分不判卷（那正是收场老实账批的考题，见\n# tests/test_scorecard_stop_kind.py）。\nskip_terminals = []\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'
MINI_QUESTION = '[question]\nid = "probe/mini"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "bugfix_nodes"\nenabled = true\n\n[question.judge]\ngate = "nodes_pass"\nfail_to_pass = ["test_calc.py::TestAdd::test_add"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file:///probe/mini"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "true"\n\n[task]\ntext = "calc.add 应做加法，现在做的是减法；请修好它，让 test_calc.py 里的用例通过。"\n\n[material]\ngold_dir = "{gold_dir}"\n'
CALC_BUG = 'def add(a, b):\n    return a - b   # BUG：这里应该是加法\n'
CALC_OTHER = 'def add(a, b):\n    return a + (-b)   # BUG：写法怪，剧本演员认不出\n'
TEST_CALC = "import unittest\n\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\nif __name__ == '__main__':\n    unittest.main()\n"

def _write_mini_bank(root: Path) -> Path:
    """写一份探针题库（册子＋题目册＋金标面——语义闸首装批起，真模型档前置过闸
    要求考卷材料齐备：金标面在场（只验在场，绝不进闸上下文）。），返回 bank.toml 路径。"""
    book_dir = root / 'questions'
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = root / 'gold' / 'mini'
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / 'calc.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    (book_dir / 'mini.toml').write_text(MINI_QUESTION.replace('{gold_dir}', str(gold_dir)), encoding='utf-8')
    path = root / 'bank.toml'
    path.write_text(MINI_SCHEMA + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n', encoding='utf-8')
    return path

def _make_range(bench_root: Path, qid: str, calc: str=CALC_BUG) -> Path:
    """备一个迷你靶场（真 git 仓：会话要 clone 它）。"""
    repo = bench_root / 'ranges' / runnermod.slug(qid) / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    (repo / 'calc.py').write_text(calc, encoding='utf-8')
    (repo / 'test_calc.py').write_text(TEST_CALC, encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=str(repo), check=True)
    subprocess.run(['git', 'add', '-A'], cwd=str(repo), check=True)
    subprocess.run(['git', '-c', 'user.name=bench', '-c', 'user.email=bench@localhost', 'commit', '-qm', 'probe'], cwd=str(repo), check=True)
    return repo

class BenchRealBase(unittest.TestCase):
    """共用地盘：临时 SIH_BENCH_ROOT ＋ 探针题库 ＋ 迷你靶场。"""
    calc = CALC_BUG

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='bench-real-'))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / 'bench'
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get('SIH_BENCH_ROOT')
        os.environ['SIH_BENCH_ROOT'] = str(self.bench_root)

        def _restore():
            if old is None:
                os.environ.pop('SIH_BENCH_ROOT', None)
            else:
                os.environ['SIH_BENCH_ROOT'] = old
        self.addCleanup(_restore)
        self.bank_path = _write_mini_bank(self.tmp)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = 'probe/mini'
        self.repo = _make_range(self.bench_root, self.qid, self.calc)

    def _rows(self) -> list[dict]:
        path = self.bench_root / 'scorecard.ndjson'
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
