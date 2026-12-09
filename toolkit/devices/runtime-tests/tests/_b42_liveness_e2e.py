"""共享夹具 `_b42_liveness_e2e.py`——bench 迷你靶场的备盘帮手（两件当夹具用）（2家当夹具用）。

为什么有这一份：备一个迷你靶场（真 git 仓）＋写一份探针题库，被 engine/runtime 的两件当夹具用——搬后跨家 import 落空。规矩（R204／R209）：**测试件不许
import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import subprocess
from pathlib import Path
from bench import runner as runnermod

MINI_SCHEMA = '[bank]\nid = "probe-bank"\nruling = "bench-law"\n\n[schema]\ncategories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]\nenv_forms = ["local-venv", "remote-docker"]\ngates = ["nodes_pass", "command"]\nsource_fields = ["origin", "license", "fingerprint"]\ngate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }\nenv_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }\ncategory_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }\n\n[run]\nmax_tokens = 0\nmax_rounds = 0\nscorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]\nabort_kinds = ["crash", "guardrail", "copy_pollution", "transport", "truncated", "empty", "external_cancel"]\nskip_terminals = []\nverdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]\n\n[terminals]\nstates = { pending = "pending", awaiting_input = "pending_input" }\n'

MINI_QUESTION = '[question]\nid = "probe/mini"\nsource = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\ncategory = "bugfix_nodes"\nenabled = true\n\n[question.judge]\ngate = "nodes_pass"\nfail_to_pass = ["test_calc.py::TestAdd::test_add"]\n\n[question.env]\nform = "local-venv"\nrepo_url = "file:///probe/mini"\nbase_commit = "0000000000000000000000000000000000000000"\ninstall_cmd = "true"\n\n[task]\ntext = "calc.add 应做加法，现在做的是减法；请修好它，让 test_calc.py 里的用例通过。"\n\n[material]\ngold_dir = "{gold_dir}"\n'

CALC_BUG = 'def add(a, b):\n    return a - b   # BUG：这里应该是加法\n'

TEST_CALC = "import unittest\n\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n\nif __name__ == '__main__':\n    unittest.main()\n"

def _write_mini_bank(root: Path) -> Path:
    book_dir = root / 'questions'
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = root / 'gold' / 'mini'
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / 'calc.py').write_text('def add(a, b):\n    return a + b\n', encoding='utf-8')
    (book_dir / 'mini.toml').write_text(MINI_QUESTION.replace('{gold_dir}', str(gold_dir)), encoding='utf-8')
    path = root / 'bank.toml'
    path.write_text(MINI_SCHEMA + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n', encoding='utf-8')
    return path

def _make_range(bench_root: Path, qid: str) -> Path:
    repo = bench_root / 'ranges' / runnermod.slug(qid) / 'repo'
    repo.mkdir(parents=True, exist_ok=True)
    (repo / 'calc.py').write_text(CALC_BUG, encoding='utf-8')
    (repo / 'test_calc.py').write_text(TEST_CALC, encoding='utf-8')
    subprocess.run(['git', 'init', '-q'], cwd=str(repo), check=True)
    subprocess.run(['git', 'add', '-A'], cwd=str(repo), check=True)
    subprocess.run(['git', '-c', 'user.name=bench', '-c', 'user.email=bench@localhost', 'commit', '-qm', 'probe'], cwd=str(repo), check=True)
    return repo
