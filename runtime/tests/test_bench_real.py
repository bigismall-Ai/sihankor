"""真模型档补齐批（bench-real）——四件：推进到底＋会话持久＋独立判卷＋成绩落账。

本件是**考题先写后码**的落点（铁律七）：先落考题（跑出红），再写实现转绿。

八组考题（照施工图）：

  ① 干跑档逐字节不变：不给 --provider 时，干跑档的输出**逐字节不变**
     （封口哈希是政策件派生的 16 位值，比对时掩码；其余一字不动）。
  ② 推进到底：真模型档 create 后循环 advance 到终态——复用既有 pending／awaiting_input
     语义（会话自己会停在「提交须人签」的 pending 上），不给 provider 仍是干跑档。
  ③ 会话持久化：会话目录落 SIH_BENCH_ROOT（缺省 generated/bench/sessions/）——
     绝不 tempfile 销毁；账本留着可回放。
  ④ 独立判卷：终态后从会话工作区抽补丁（git diff），在**靶场的干净副本**上贴补丁
     跑 fail_to_pass 节点——判卷面与会话工作区不是同一个目录（不信会话内部 verify）。
  ⑤ 成绩落账：append_score 接进 run（id／verdict／轮数／token 输入输出分列／
     墙钟／session_id／diff 指针），scorecard 重放同分。
  ⑥ 负例（空 diff）：模型没交东西 → judged fail 带原因。
  ⑦ 负例（护栏越线）：轮数或 token 越线 → 中止并如实落行 verdict=aborted。
  ⑧ 负例（判卷副本污染）：靶场工作树不干净 → 副本被污染 → 拒判。

零真模型调用：本批用**夹具 provider**（剧本演员 scripted-writer）验机关——
真跑归主编排。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


from bench import bank as bankmod          # noqa: E402
from bench import cli as climod            # noqa: E402
from bench import runner as runnermod      # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 夹具 provider（剧本演员）——零真模型调用，只验机关。
FIXTURE_PROVIDER = "scripted-writer"

#: 干跑档现行输出（逐字节基线；封口哈希按 16 位十六进制掩码后比对）。
#: 金样刷新（2026-12-04，bench 引擎整合批）：P0-4（law/p0-task-validity，0b1f024a，
#: 2026-12-01）把封口强制面落进 `_workorder_envelope`——新封口必须带覆盖表
#（accept_clauses）、逐条 covers、policy_fp 钉现行法版（fail-closed 执法面，非漂移）；
# 金样定版（1f22454d，2026-11-14）早于该裁定三周，未随批刷新——本批判「有意输出」
# 后按现封口更新字节，掩码与逐字节断言强度不变。
DRY_GOLDEN_LINES = [
    "run self/slugify（干跑档·零模型）：model_absent",
    "  任务类别：task.recreate｜判据：command",
    "  节点选择器：—",
    "  模型调用：0｜tokens：0",
    "  缺席/回退：模型缺席：未知模型端口：bench-absent-provider",
]
DRY_GOLDEN_JSON = (
    '{"tool": "bench", "status": "ok", "detail": {"id": "self/slugify", '
    '"status": "model_absent", "reason": "模型缺席：未知模型端口：bench-absent-provider", '
    '"model_calls": 0, "tokens": 0, "task_class": "task.recreate", "gate": "command", '
    '"selector": "", "session": "", "workorder": {"source_hyp": "bench:self/slugify", '
    '"kappa_at_seal": 1.0, "accept_cmds": [{"cmd": "{python} -m pytest '
    'tests/test_slugify.py -q", "provenance": "compiled", "covers": ["Q1"]}], '
    '"output_schema": "command", "accept_clauses": [{"id": "Q1", '
    '"text": "题 self/slugify 验收命令 1 判过"}], '
    '"policy_fp": "wp:20cab480abd50869", "sealed_hash": "<sealed>"}, '
    '"accept_cmds": ["{python} -m pytest '
    'tests/test_slugify.py -q"], "workorder_valid": true}, "forms_pending": []}'
)

#: 探针题库（自命题一道：判据 nodes_pass，环境形 local-venv）。
MINI_SCHEMA = """\
[bank]
id = "probe-bank"
ruling = "bench-law"

[schema]
categories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]
env_forms = ["local-venv", "remote-docker"]
gates = ["nodes_pass", "command"]
source_fields = ["origin", "license", "fingerprint"]
gate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }
env_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }
category_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }

[run]
# token 账缺省 0＝不限制（2026-11-25 裁定）——夹具与生产册同口径；护栏越线考题
# 显式给正数（见 RealRunNegatives.test_token_guardrail_exceeded_records_aborted_row）。
max_tokens = 0
max_rounds = 60
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution", "transport"]
# 前置闸**关**着（skip_terminals 空表＝闸关，如实不猜）：本件考的是四件管线
# 本身（推进到底／会话持久／独立判卷／成绩落账），夹具会话收在「等人签」上——
# 闸开着的话这单按新口径不计分不判卷（那正是收场老实账批的考题，见
# tests/test_scorecard_stop_kind.py）。
skip_terminals = []
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]

[terminals]
states = { pending = "pending", awaiting_input = "pending_input" }
"""

MINI_QUESTION = """\
[question]
id = "probe/mini"
source = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["test_calc.py::TestAdd::test_add"]

[question.env]
form = "local-venv"
repo_url = "file:///probe/mini"
base_commit = "0000000000000000000000000000000000000000"
install_cmd = "true"

[task]
text = "calc.add 应做加法，现在做的是减法；请修好它，让 test_calc.py 里的用例通过。"

[material]
gold_dir = "{gold_dir}"
"""

CALC_BUG = "def add(a, b):\n    return a - b   # BUG：这里应该是加法\n"
#: 剧本演员只认「return a - b」这一种写法；这一版认不出来 → 提不出补丁（空 diff）。
CALC_OTHER = "def add(a, b):\n    return a + (-b)   # BUG：写法怪，剧本演员认不出\n"
TEST_CALC = (
    "import unittest\n\n"
    "from calc import add\n\n\n"
    "class TestAdd(unittest.TestCase):\n"
    "    def test_add(self):\n"
    "        self.assertEqual(add(2, 3), 5)\n\n\n"
    "if __name__ == '__main__':\n    unittest.main()\n"
)


def _write_mini_bank(root: Path) -> Path:
    """写一份探针题库（册子＋题目册＋金标面——语义闸首装批起，真模型档前置过闸
    要求考卷材料齐备：金标面在场（只验在场，绝不进闸上下文）。），返回 bank.toml 路径。"""
    book_dir = root / "questions"
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = root / "gold" / "mini"
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8")
    (book_dir / "mini.toml").write_text(
        MINI_QUESTION.replace("{gold_dir}", str(gold_dir)), encoding="utf-8")
    path = root / "bank.toml"
    path.write_text(MINI_SCHEMA
                    + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n',
                    encoding="utf-8")
    return path


def _make_range(bench_root: Path, qid: str, calc: str = CALC_BUG) -> Path:
    """备一个迷你靶场（真 git 仓：会话要 clone 它）。"""
    repo = bench_root / "ranges" / runnermod.slug(qid) / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "calc.py").write_text(calc, encoding="utf-8")
    (repo / "test_calc.py").write_text(TEST_CALC, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                    "commit", "-qm", "probe"], cwd=str(repo), check=True)
    return repo


class BenchRealBase(unittest.TestCase):
    """共用地盘：临时 SIH_BENCH_ROOT ＋ 探针题库 ＋ 迷你靶场。"""

    calc = CALC_BUG

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-real-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / "bench"
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.bench_root)

        def _restore():
            if old is None:
                os.environ.pop("SIH_BENCH_ROOT", None)
            else:
                os.environ["SIH_BENCH_ROOT"] = old

        self.addCleanup(_restore)
        self.bank_path = _write_mini_bank(self.tmp)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = "probe/mini"
        self.repo = _make_range(self.bench_root, self.qid, self.calc)

    def _rows(self) -> list[dict]:
        path = self.bench_root / "scorecard.ndjson"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]


class DryRunUnchanged(unittest.TestCase):
    """① 干跑档逐字节不变（不给 provider 的行为不许漂）。"""

    def test_dry_run_output_byte_identical(self):
        buf = []
        code = climod.main(["run", "self/slugify"], out=buf.append)
        self.assertEqual(code, 0)
        self.assertEqual(len(buf), len(DRY_GOLDEN_LINES) + 1, buf)
        for got, want in zip(buf[:len(DRY_GOLDEN_LINES)], DRY_GOLDEN_LINES):
            self.assertEqual(got, want)
        masked = re.sub(r'"sealed_hash": "[0-9a-f]{16}"',
                        '"sealed_hash": "<sealed>"', buf[-1])
        self.assertEqual(masked, DRY_GOLDEN_JSON)

    def test_dry_run_still_zero_model_calls(self):
        out = runnermod.run_dry(self._bank(), "self/slugify", provider="")
        self.assertEqual(out["status"], "model_absent", out)
        self.assertEqual(out["model_calls"], 0, out)
        self.assertEqual(out["tokens"], 0, out)

    @staticmethod
    def _bank():
        return bankmod.load_bank(RUNTIME / "bench" / "bank.toml")


class RealRunMechanism(BenchRealBase):
    """②③④⑤ 真模型档四件：推进到底＋会话持久＋独立判卷＋成绩落账。"""

    def test_advances_to_terminal_state(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertEqual(out["status"], "completed", out)
        # 代签批（2026-11-17）：验收已过的 commit packet 由 runner 机械代批——
        # 会话走完到 completed（旧语义卡 pending 等人签，无人考场必挂死）。
        self.assertEqual(out["terminal"], "completed", out)
        self.assertTrue(out["session"], out)
        self.assertGreater(out["rounds"], 0, out)
        self.assertGreater(out["tokens"], 0, out)

    def test_session_persists_under_bench_root(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        sdir = Path(out["session_dir"])
        self.assertTrue(sdir.is_dir(), out)
        self.assertTrue(str(sdir).startswith(str(self.bench_root)), out)
        self.assertIn("sessions", sdir.parts, out)
        ledger = sdir / "ledger.ndjson"
        self.assertTrue(ledger.is_file(), out)
        self.assertTrue(ledger.read_text(encoding="utf-8").strip(), out)

    def test_patch_extracted_to_patches_dir(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        diff_path = Path(out["diff"])
        self.assertTrue(diff_path.is_file(), out)
        self.assertEqual(diff_path.parent.name, "patches", out)
        text = diff_path.read_text(encoding="utf-8")
        self.assertIn("return a + b", text)

    def test_judging_is_independent_from_session(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        judged = out["judged"]
        self.assertTrue(judged, out)
        judged_dir = Path(judged["work_dir"])
        session_work = Path(out["session_dir"]) / "work"
        self.assertNotEqual(judged_dir, session_work, out)
        self.assertNotIn(str(session_work), str(judged_dir), out)
        self.assertEqual(out["verdict"], "pass", out)

    def test_score_row_lands_with_all_fields(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(row["question"], self.qid, row)
        self.assertEqual(row["verdict"], "pass", row)
        self.assertEqual(row["round"], out["rounds"], row)
        self.assertEqual(row["tokens_in"], out["tokens_in"], row)
        self.assertEqual(row["tokens_out"], out["tokens_out"], row)
        self.assertEqual(row["tokens"], out["tokens"], row)
        self.assertEqual(row["session_id"], out["session"], row)
        self.assertEqual(row["diff"], out["diff"], row)
        self.assertGreater(row["wall_seconds"], 0, row)

    def test_scorecard_replay_same_score(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        replay = runnermod.replay_score(None)
        self.assertEqual(replay["total"], 1, replay)
        self.assertEqual(replay["passed"], 1, replay)
        self.assertEqual(replay["score"], 1.0, replay)
        self.assertEqual(out["scorecard"]["score"], replay["score"], out)

    def test_absent_provider_falls_back_honestly(self):
        out = runnermod.run_real(self.bank, self.qid, provider="no-such-provider")
        self.assertEqual(out["status"], "model_absent", out)
        self.assertTrue(out["reason"], out)
        self.assertEqual(self._rows(), [], "模型没跑起来就不该落成绩行")


class RealRunNegatives(BenchRealBase):
    """⑦⑧ 负例：护栏越线／判卷副本污染（空 diff 那一型在 EmptyDiffCase）。"""

    def test_guardrail_exceeded_records_aborted_row(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER,
                                 max_rounds=1)
        self.assertEqual(out["status"], "aborted", out)
        self.assertEqual(out["verdict"], "aborted", out)
        self.assertIn("护栏", out["reason"], out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["verdict"], "aborted", rows)

    def test_token_guardrail_exceeded_records_aborted_row(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER,
                                 max_tokens=1)
        self.assertEqual(out["status"], "aborted", out)
        self.assertIn("token", out["reason"], out)
        self.assertEqual(self._rows()[0]["verdict"], "aborted")

    def test_contaminated_judging_copy_is_refused(self):
        (self.repo / "stray.txt").write_text("污染靶场\n", encoding="utf-8")
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertEqual(out["status"], "rejected", out)
        self.assertIn("污染", out["reason"], out)
        self.assertNotEqual(out["verdict"], "pass", out)
        rows = self._rows()
        self.assertEqual(rows[0]["verdict"], "rejected", rows)


class EmptyDiffCase(BenchRealBase):
    """⑥ 的专属夹具：剧本演员认不出这写法 → 提不出补丁 → 空 diff。"""

    calc = CALC_OTHER

    def test_empty_diff_yields_judged_fail_with_reason(self):
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertEqual(out["verdict"], "fail", out)
        self.assertIn("空补丁", out["reason"], out)


class RealRunCli(BenchRealBase):
    """CLI 面：真模型档的旗与输出；干跑档的命令面不变。"""

    def test_cli_run_real_reports_verdict(self):
        buf = []
        code = climod.main(["--bank", str(self.bank_path), "run", self.qid,
                             "--provider", FIXTURE_PROVIDER], out=buf.append)
        text = "\n".join(buf)
        self.assertEqual(code, 0, text)
        self.assertIn("真模型档", text)
        self.assertIn("判卷：pass", text)
        self.assertIn("会话：", text)

    def test_cli_run_real_accepts_guard_flags(self):
        buf = []
        code = climod.main(["--bank", str(self.bank_path), "run", self.qid,
                             "--provider", FIXTURE_PROVIDER,
                             "--max-rounds", "1", "--max-tokens", "1500000"],
                           out=buf.append)
        text = "\n".join(buf)
        self.assertEqual(code, 1, text)
        self.assertIn("aborted", text)

    def test_cli_parses_guard_flags(self):
        from bench import cli as climod2
        parser = climod2.build_parser()
        args = parser.parse_args(["run", "probe/mini", "--provider", "p",
                                  "--max-tokens", "10", "--max-rounds", "3"])
        self.assertEqual(args.max_tokens, 10)
        self.assertEqual(args.max_rounds, 3)


class BankRunSection(unittest.TestCase):
    """护栏与成绩账字段闭集住册子（判据住数据件，不写死在码里）。"""

    def test_real_bank_has_run_section(self):
        bank = bankmod.load_bank(RUNTIME / "bench" / "bank.toml")
        self.assertTrue(getattr(bank, "run", None), "册子缺 [run] 段")
        # 2026-11-25 用户裁定：token 账是**会计账**、用户的主动配置项，**默认 0＝不限制**
        # （引擎不替用户定钱数；此前默认 1500000，撤）。
        self.assertEqual(bank.run["max_tokens"], 0)
        # 批㉚（2026-11-25 用户裁定）：轮数上限撤除——0＝该档不设。
        self.assertEqual(bank.run["max_rounds"], 0)

    def test_token_ledger_zero_means_unlimited(self):
        """token 账的三种取值：0＝不限制（装载接受、越线检查跳过）；正数＝越线中止；
        坏值（负／小数／布尔／缺键）＝拒载；轮数 0＝不设（批㉚裁定，同样接受）。"""
        import tomllib
        load = bankmod._load_run
        # 以真册的 [run] 段为底（其余必带键原样带着），只动 token 账这一个键——
        # 这样失败只可能来自被测的那段逻辑，不会是别的必带键缺。
        real = tomllib.loads((RUNTIME / "bench" / "bank.toml").read_text(encoding="utf-8"))["run"]
        base = dict(real)
        self.assertEqual(load(dict(base))["max_tokens"], 0, "0 必须被接受＝不限制")
        self.assertEqual(load({**base, "max_tokens": 500000})["max_tokens"], 500000)
        for bad in (-1, 1.5, True, "0"):
            with self.subTest(bad=bad):
                with self.assertRaises(bankmod.BankError):
                    load({**base, "max_tokens": bad})
        no_key = dict(base)
        del no_key["max_tokens"]
        with self.assertRaises(bankmod.BankError):
            load(no_key)                                # 缺键
        # 【批㉜合入修正】轮数上限已撤（批㉚，2026-11-25 用户裁定）：0＝该档不设，
        # 装载面接受 0——原断言「0 不接受」锁的是合并前的旧事实。
        self.assertEqual(load({**base, "max_rounds": 0})["max_rounds"], 0)
        with self.assertRaises(bankmod.BankError):
            load({**base, "max_rounds": -1})            # 负数照旧拒载

    def test_bank_without_run_section_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = _write_mini_bank(Path(td))
            text = path.read_text(encoding="utf-8")
            head, _, rest = text.partition("[run]")
            _, _, tail = rest.partition("[[question]]")
            path.write_text(head + "[[question]]" + tail, encoding="utf-8")
            with self.assertRaises(bankmod.BankError) as ctx:
                bankmod.load_bank(path)
            self.assertIn("run", str(ctx.exception))

    def test_scorecard_fields_match_bank(self):
        bank = bankmod.load_bank(RUNTIME / "bench" / "bank.toml")
        self.assertEqual(list(runnermod.scorecard_fields(bank)),
                         list(runnermod.SCORECARD_FIELDS))


if __name__ == "__main__":
    unittest.main()
