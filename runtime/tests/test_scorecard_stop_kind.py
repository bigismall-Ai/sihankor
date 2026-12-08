"""收场老实账批（scorecard-stop-kind）——考题先写后码（铁律七）：先落考题、跑出红，再写实现转绿。

五组考题（照施工图 experiments/exp-honest-ledger-SPEC.md）：

  ① 四源四 kind：scripted 夹具各造一例（create 抛／判卷污染／护栏越线／advance 抛）
     → verdict＋abort_kind 逐对断言（坏收场的死因分家记账：崩／护栏／副本污染各归各）；
  ② 死因与终态值越闭集＝拒载（BankError——账不认野值，存量行不打回）；
  ③ 前置闸：终态 ∈ skip_terminals 的会话——零写盘 patches/、成绩行 verdict＝终态名、
     diff＝空、死因 null、reason 说清为什么不判卷；
  ④ 前置闸住册：册子里的 skip_terminals 值行为随变（改册子＝改行为）；跑批器源码
     零终态字面量（终态名住册子，码里不写死——防日后行号漂移把闸挤到写盘之后）；
  ⑤ 存量行零回填：旧形行（没有 abort_kind 键）→ 死因桶单列 null，不混进别的桶。

零真模型调用：夹具 provider（剧本演员 scripted-writer）＋引擎方法打桩。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p 'test_scorecard_stop_kind.py'
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))

from bench import bank as bankmod        # noqa: E402
from bench import runner as runnermod    # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 夹具 provider（剧本演员）——零真模型调用，只验机关。
FIXTURE_PROVIDER = "scripted-writer"

#: 探针题库（判据 nodes_pass，类别 bugfix_nodes；跑批器真跑档的面）。
#: [run] 段三闭集＋成绩账字段闭集＋终态映射段全现读（判据住数据件，码里零字面量）。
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
max_tokens = 1500000
max_rounds = 60
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution"]
skip_terminals = ["pending", "awaiting_input"]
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

#: 剧本演员只认「return a - b」这一种写法；把它改成 a + b 就是它那份补丁。
CALC_BUG = "def add(a, b):\n    return a - b   # BUG：这里应该是加法\n"
#: 同一处写法、但考卷要的是别的结果——剧本演员的补丁**解不对题**（补丁非空、
#: 验收不过）：会话因此收在「failed」而不是「等人」，判卷面照样跑得到。
CALC_WRONG = "def add(a, b):\n    return a - b   # BUG：这里应该是加法\n"
#: 验收通过那一支：考卷要 5，剧本演员的补丁正好给 5 → 会话一路走到「等人签」
#: （终态＝等审批——前置闸要拦的就是这种单）。
TEST_CALC_PASS = (
    "import unittest\n\n"
    "from calc import add\n\n\n"
    "class TestAdd(unittest.TestCase):\n"
    "    def test_add(self):\n"
    "        self.assertEqual(add(2, 3), 5)\n\n\n"
    "if __name__ == '__main__':\n    unittest.main()\n"
)
#: 验收不过那一支：考卷要 6，剧本演员的补丁只给到 5 → 会话收在「failed」，
#: 不会停在等人签上——判卷面因此跑得到（副本污染那组要的就是这一支）。
TEST_CALC_FAIL = (
    "import unittest\n\n"
    "from calc import add\n\n\n"
    "class TestAdd(unittest.TestCase):\n"
    "    def test_add(self):\n"
    "        self.assertEqual(add(2, 3), 6)\n\n\n"
    "if __name__ == '__main__':\n    unittest.main()\n"
)


def _write_mini_bank(root: Path, *, skip_terminals: list[str] | None = None) -> Path:
    """写一份探针题库（册子＋题目册＋金标面），返回 bank.toml 路径。

    `skip_terminals`：覆盖册子里的前置闸终态闭集（值行为随变那组考题用）。
    """
    book_dir = root / "questions"
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = root / "gold" / "mini"
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8")
    (book_dir / "mini.toml").write_text(
        MINI_QUESTION.replace("{gold_dir}", str(gold_dir)), encoding="utf-8")
    body = MINI_SCHEMA
    if skip_terminals is not None:
        body = body.replace('skip_terminals = ["pending", "awaiting_input"]',
                            "skip_terminals = " + json.dumps(list(skip_terminals)))
    path = root / "bank.toml"
    path.write_text(body
                    + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n',
                    encoding="utf-8")
    return path


def _make_range(bench_root: Path, qid: str, calc: str, test: str) -> Path:
    """备一个迷你靶场（真 git 仓：会话要 clone 它）。"""
    repo = bench_root / "ranges" / runnermod.slug(qid) / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "calc.py").write_text(calc, encoding="utf-8")
    (repo / "test_calc.py").write_text(test, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                    "commit", "-qm", "probe"], cwd=str(repo), check=True)
    return repo


class StopKindBase(unittest.TestCase):
    """共用地盘：临时 SIH_BENCH_ROOT ＋ 探针题库 ＋ 迷你靶场。"""

    calc = CALC_BUG
    test_calc = TEST_CALC_PASS

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="stop-kind-"))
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
        self.repo = _make_range(self.bench_root, self.qid, self.calc, self.test_calc)

    def _rows(self) -> list[dict]:
        path = self.bench_root / "scorecard.ndjson"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def _patches(self) -> list[Path]:
        patches = runnermod.patches_root()
        if not patches.is_dir():
            return []
        return sorted(patches.glob("*.diff"))

    def _bucket_for(self, replay: dict, value: str) -> dict | None:
        """找装着某个闭集值的桶（终态桶／死因桶——桶名现读，两种装法都认）。"""
        for spec in bankmod.count_axes(self.bank):
            if value not in spec["values"]:
                continue
            for key in ("counts", "causes"):
                bucket = replay.get(key)
                if isinstance(bucket, dict) and value in bucket:
                    return bucket
            bucket = replay.get(str(spec["axis"]))
            if isinstance(bucket, dict):
                return bucket
        return None


class FourSourcesFourKinds(StopKindBase):
    """① 四源四 kind：崩／护栏／副本污染各归各（死因分家记账）。"""

    def test_create_exception_lands_crash_kind(self):
        """create 阶段崩了＝死因 crash；崩了就落一行，不许悄悄消失。"""
        with mock.patch.object(runnermod.Engine, "create",
                               side_effect=RuntimeError("引擎崩了")):
            out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertEqual(out["verdict"], "rejected", out)
        self.assertEqual(out["abort_kind"], "crash", out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["verdict"], "rejected", rows)
        self.assertEqual(rows[0]["abort_kind"], "crash", rows)

    def test_advance_exception_lands_crash_kind(self):
        """advance 阶段崩了＝死因 crash（中止，不假装跑完了）。

        夹具：create 内部也会走一步（引擎 create 末尾自带一次 advance）——所以
        打桩只让**第二次**调用崩（第一次是 create 自己那一步，放行），崩的正是
        跑批器推进循环里那一步。
        """
        real_advance = runnermod.Engine.advance
        seen = {"n": 0}

        def flaky(self, sid, *args, **kwargs):
            seen["n"] += 1
            if seen["n"] >= 2:
                raise RuntimeError("推进崩了")
            return real_advance(self, sid, *args, **kwargs)

        with mock.patch.object(runnermod.Engine, "advance", flaky):
            out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertEqual(out["verdict"], "aborted", out)
        self.assertEqual(out["abort_kind"], "crash", out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["verdict"], "aborted", rows)
        self.assertEqual(rows[0]["abort_kind"], "crash", rows)

    def test_guardrail_exceeded_lands_guardrail_kind(self):
        """护栏越线＝死因 guardrail（与崩分开记）。"""
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER,
                                 max_rounds=1)
        self.assertEqual(out["verdict"], "aborted", out)
        self.assertEqual(out["abort_kind"], "guardrail", out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["verdict"], "aborted", rows)
        self.assertEqual(rows[0]["abort_kind"], "guardrail", rows)


class CopyPollutionKind(StopKindBase):
    """① 的第四源：判卷副本污染＝死因 copy_pollution。

    夹具：剧本演员交出的补丁解不对题（验收不过）→ 会话收在 failed（不是等人）
    → 判卷面照跑；靶场再弄脏 → 副本污染，判不了。
    """

    calc = CALC_WRONG
    test_calc = TEST_CALC_FAIL

    def test_contaminated_judging_copy_lands_copy_pollution_kind(self):
        (self.repo / "stray.txt").write_text("污染靶场\n", encoding="utf-8")
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertEqual(out["verdict"], "rejected", out)
        self.assertEqual(out["abort_kind"], "copy_pollution", out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["verdict"], "rejected", rows)
        self.assertEqual(rows[0]["abort_kind"], "copy_pollution", rows)


class ClosedSetRejection(StopKindBase):
    """② 行级值越闭集＝拒载（账不认野值）；存量行不打回。"""

    def _write_ledger(self, row: dict) -> None:
        path = self.bench_root / "scorecard.ndjson"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")

    def test_row_cause_outside_closed_set_rejected(self):
        self._write_ledger({"question": "probe/mini", "verdict": "fail",
                            "abort_kind": "野死因"})
        with self.assertRaises(bankmod.BankError) as ctx:
            runnermod.replay_score(None)
        self.assertIn("abort_kind", str(ctx.exception))

    def test_row_verdict_outside_closed_set_rejected(self):
        self._write_ledger({"question": "probe/mini", "verdict": "野终态",
                            "abort_kind": None})
        with self.assertRaises(bankmod.BankError) as ctx:
            runnermod.replay_score(None)
        self.assertIn("verdict", str(ctx.exception))

    def test_book_closed_sets_must_be_non_empty(self):
        """册子里的终态闭集／死因闭集空表＝拒载（闭集不许空）。"""
        text = self.bank_path.read_text(encoding="utf-8")
        broken = text.replace('abort_kinds = ["crash", "guardrail", "copy_pollution"]',
                              "abort_kinds = []")
        self.bank_path.write_text(broken, encoding="utf-8")
        with self.assertRaises(bankmod.BankError):
            bankmod.load_bank(self.bank_path)


class SkipGate(StopKindBase):
    """③ 前置闸语义（代签批 2026-11-17 随新法更新）：等人停的单原样不判不吐；
    但验收已过（gate.evaluated pass）＋commit packet 在等的单——机械代签走完
    （捞分先例自动化），判卷/补丁/成绩行照出。探针单（probe/mini 修复过节点）
    属后者：验收过 → 代签 → completed；纯等人单（无 gate-pass）仍走 skip 面。"""

    calc = CALC_BUG

    def test_verified_waiting_session_gets_granted_and_judged(self):
        """新法主路径：验收过＋commit packet 在等 → 代签走完 → 判卷 pass＋补丁落盘。"""
        out = runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertEqual(out["terminal"], "completed", out)
        self.assertEqual(out["verdict"], "pass", out)
        self.assertEqual(out["judged"]["verdict"], "pass", out)
        self.assertNotEqual(out["diff"], "", "代签后补丁照吐")
        self.assertNotEqual(self._patches(), [], "补丁落 patches/")
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["verdict"], "pass", rows)

    def test_granted_session_still_counted_in_denominator(self):
        """代签单真烧了 token——照常计入分母（pass 桶）。"""
        runnermod.run_real(self.bank, self.qid, provider=FIXTURE_PROVIDER)
        replay = runnermod.replay_score(None)
        self.assertEqual(replay["total"], 1, replay)
        self.assertEqual(replay["passed"], 1, replay)
        self.assertEqual(replay["score"], 1.0, replay)
        bucket = self._bucket_for(replay, "pass")
        self.assertIsNotNone(bucket, replay)
        self.assertEqual(bucket.get("pass"), 1, bucket)


class SkipGateFollowsBook(StopKindBase):
    """④ 前置闸住册：终态闭集现读册子；跑批器源码零终态字面量。"""

    calc = CALC_BUG

    def test_skip_set_change_changes_behaviour(self):
        """册子把闸关了（skip_terminals 空表）→ 照旧判卷（旧行为回来）。"""
        path = _write_mini_bank(self.tmp / "open-gate", skip_terminals=[])
        bank = bankmod.load_bank(path)
        out = runnermod.run_real(bank, self.qid, provider=FIXTURE_PROVIDER)
        self.assertNotEqual(out["verdict"], "pending", out)
        self.assertEqual(out["verdict"], "pass", out)

    def test_runner_source_has_no_terminal_literals(self):
        """终态名住册子：跑批器代码里不许出现终态字符串字面量。"""
        src = (PATHS.get("runtime_bench") / "runner.py").read_text(encoding="utf-8")
        literals = {node.value for node in ast.walk(ast.parse(src))
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        for literal in ("pending", "awaiting_input"):
            self.assertNotIn(literal, literals,
                             f"跑批器源码里写了终态字面量 {literal!r}——终态名住册子")

    def test_skip_gate_sits_before_patch_writing(self):
        """前置闸钉子：闸口到不了抽补丁那一段（防日后行号漂移把闸挤到写盘之后）。"""
        src = (PATHS.get("runtime_bench") / "runner.py").read_text(encoding="utf-8")
        gate = src.find("skip_terminals(bank)")
        self.assertGreaterEqual(gate, 0, "跑批器里找不到前置闸")
        # 批⑩⑭后抽补丁按形制分叉（_extract_session_patch，基底 head 口径）——
        # 守门锚随段名更新，守的次序不变：前置闸必须落在抽补丁之前。
        patch = src.find("diff_info = _extract_session_patch(")
        self.assertGreaterEqual(patch, 0, "跑批器里找不到抽补丁那一段")
        self.assertLess(gate, patch, "前置闸必须落在抽补丁之前")


class LegacyRowNullCause(StopKindBase):
    """⑤ 存量行零回填：旧形行（没有 abort_kind 键）→ 死因桶单列 null。"""

    def test_legacy_row_counts_as_null_cause(self):
        path = self.bench_root / "scorecard.ndjson"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "question": "probe/mini", "round": 1, "tokens": 10, "tokens_in": 5,
            "tokens_out": 5, "verdict": "fail", "source": "self:probe",
            "wall_seconds": 1.0, "session_id": "s", "diff": "", "reason": "旧行",
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        replay = runnermod.replay_score(None)
        causes = self._bucket_for(replay, "crash")
        self.assertIsNotNone(causes, "重放口径里没有死因桶（现行必红：无此桶）")
        self.assertEqual(causes.get("null"), 1, causes)
        self.assertEqual(sum(v for k, v in causes.items() if k != "null"), 0, causes)

    def test_legacy_row_is_not_rejected(self):
        """存量行不打回（既有口径：行里没有的键记 null，不猜）。"""
        path = self.bench_root / "scorecard.ndjson"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "question": "probe/mini", "verdict": "pass", "source": "self:probe",
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        replay = runnermod.replay_score(None)
        self.assertEqual(replay["total"], 1, replay)


if __name__ == "__main__":
    unittest.main()
