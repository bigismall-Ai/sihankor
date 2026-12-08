"""批㉚考题（2026-11-25 用户裁定：撤 token 钱包与轮数上限，换探活防故障）。

用户裁定原话（三段逐字，工单 WORKORDER-b30.md §裁定）：

  「轮数上限也是要取消的，防止无限跑，或者模型内部幻觉死循环，是引擎的防故障机制，
   而不是你说的设置一个拍脑袋的机制来兜底。如果我有一个超长程任务，比如监控一个
   系统一个月的波动，轮次必定超 60 几十倍，你这里设置了兜底，那么长程任务都做不了。」

  「我自己用，我来付账单，但是我的本意是要知道每次的消耗，而不是每次都要给我限制
   用量。」

  （前一轮）「预算不可越的数值可以改成 0，就是不设预算」「我们只有这么一个 max
   tokens 的配置选项，其他所有的 max tokens 不应该有，也不能有」

本件考两件事（甲撤钱包／乙撤轮数上限）＋ 十二道考题（照工单 §丙逐条）：

  甲（撤七处岗位 token 钱包）：六张工牌的 budget.tokens 与 [scene.chat.session] 的
      tokens 全归 0（＝不设）；**calls／context_tokens／external_* 三档一律不动**。
      执法面（网关 AGT-06）本就按 0＝不设短路——本件证「归零后跑到超也不中止，
      消耗照记」。
  乙（撤轮数上限）：册子 [run].max_rounds 60→0；装载面 0 放行／负数·非整数·缺键
      照旧拒载；跑批面 limit_rounds＝0 时跳过两道轮数检查（token 档照旧执法）。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests
-p "test_bench_batch30_budget_rounds.py" -v`
（零真模型调用——全用夹具 provider／剧本演员。）
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.artifacts import Artifacts            # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.budget_policy import (agent_budget,  # noqa: E402
                                      bench_writer_budget, chat_session_budget,
                                      load_budget_policy)
from sihruntime.engine import DEFAULT_CAPABILITIES     # noqa: E402
from sihruntime.gateway import Gateway, Reject          # noqa: E402
from sihruntime.ledger import Ledger                    # noqa: E402
from sihruntime.policy import load_capability_set       # noqa: E402

from bench import bank as bankmod                       # noqa: E402
from bench import runner as runnermod                   # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 生产面件（法源根）。
REAL_BOOK = PATHS.get("core_law") / "budget-policy.toml"
REAL_CAPS = DEFAULT_CAPABILITIES
REAL_BANK = RUNTIME / "bench" / "bank.toml"

#: 工单 §丙 考题 2／3／4：不动档的基线值（照改动前逐条抄下）。
#: 【批㉞修正（2026-11-25 用户裁定「内层过程限制全撤」）】calls 档已一并归 0＝不设
#: ——本表改钉裁定后的事实（0），不是放松断言（原值留档见 PENDING-inner-limits.md）。
KEEP_CALLS = {
    "writer": 0, "writer_self": 0, "applier": 0,
    "verifier": 0, "builder": 0, "preflight": 0,
}
KEEP_CONTEXT_TOKENS = {
    "writer": 12000, "writer_self": 12000, "applier": 2000,
    "verifier": 8000, "builder": 12000, "preflight": 2000,
}
#: 工单 §丙 考题 4：builder 的 external_* 档——工单写「已是 0，不动」，
#: 但改动前的生产册现值是 150000／270000（主仓同值，非本 rig 漂移）。
#: 本件按**工单的「不许变」**立基线（照改动前现值钉死），差异见 out-b30.md。
#: 【批㉜合入修正】合并后 external_* 两档的现值＝0（批㉖归零，2026-11-25 裁定
#: 「必须是默认是 0，就是不限制」）——本基线改钉合并后的事实（0），不是放松断言。
KEEP_EXTERNAL = {"external_call_tokens": 0, "external_session_tokens": 0}

#: 工单 §丙 考题 1：七处归零的岗位钱包（六张工牌＋chat 会话）。
SIX_AGENTS = ("writer", "writer_self", "applier", "verifier", "builder", "preflight")

#: 裁定原话（本批的语义锚——册面须原样记着；取册面未折行的一截逐字比对）。
RULING_QUOTE = "轮数上限也是要取消的，防止无限跑"
RULING_DATE = "2026-11-25"


# ---------------------------------------------------------------------------
# 共用夹具
# ---------------------------------------------------------------------------
class _Payer:
    """实付型模型替身：每轮账面实付恒 paid token（实付制——判死只吃实付）。"""

    def __init__(self, paid: int):
        self.paid = int(paid)

    def complete(self, request: dict) -> dict:
        return {"action": "final", "text": "好", "unc": 0.0,
                "usage": {"tokens": self.paid}}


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
max_rounds = {max_rounds}
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution", "transport"]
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
TEST_CALC = (
    "import unittest\n\n"
    "from calc import add\n\n\n"
    "class TestAdd(unittest.TestCase):\n"
    "    def test_add(self):\n"
    "        self.assertEqual(add(2, 3), 5)\n\n\n"
    "if __name__ == '__main__':\n    unittest.main()\n"
)


def _write_mini_bank(root: Path, *, max_rounds: int = 0) -> Path:
    """探针题库（册子＋题目册＋金标面）——[run].max_rounds 现给（0＝不设）。"""
    book_dir = root / "questions"
    book_dir.mkdir(parents=True, exist_ok=True)
    gold_dir = root / "gold" / "mini"
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / "calc.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8")
    (book_dir / "mini.toml").write_text(
        MINI_QUESTION.replace("{gold_dir}", str(gold_dir)), encoding="utf-8")
    path = root / "bank.toml"
    path.write_text(
        MINI_SCHEMA.replace("{max_rounds}", str(max_rounds))
        + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n',
        encoding="utf-8")
    return path


def _make_range(bench_root: Path, qid: str) -> Path:
    """迷你靶场（真 git 仓：会话要 clone 它）。"""
    repo = bench_root / "ranges" / runnermod.slug(qid) / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "calc.py").write_text(CALC_BUG, encoding="utf-8")
    (repo / "test_calc.py").write_text(TEST_CALC, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                    "commit", "-qm", "probe"], cwd=str(repo), check=True)
    return repo


def _load_py_face(name: str, filename: str):
    """按路径装载 py 面模块（测试面跨面装载；代码面不跨面 import）。"""
    py_dir = str(PATHS.get("toolkit_devices"))
    if py_dir not in sys.path:
        sys.path.insert(0, py_dir)
    spec = importlib.util.spec_from_file_location(
        f"py_face_{name}", REPO / "py" / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"py_face_{name}"] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# 甲（册面）：七处 tokens 归零，不动档原值照旧
# ---------------------------------------------------------------------------
class BookZeroed(unittest.TestCase):
    """册面：六张工牌＋chat 会话的 tokens 档归 0；其余档一字未动。"""

    def test_six_agent_tokens_are_zero(self):
        """考题 1（册面）：六张工牌的 budget.tokens 全为 0（＝不设）。"""
        for name in SIX_AGENTS:
            self.assertEqual(agent_budget(name)["tokens"], 0,
                             f"{name} 的 tokens 档没归零")
        policy = load_budget_policy()
        self.assertEqual(sorted(policy["agent"]), sorted(SIX_AGENTS))

    def test_chat_session_tokens_zeroed(self):
        """考题 1（册面）：[scene.chat.session] 的 tokens 归 0（工单甲段）。"""
        scene = chat_session_budget()
        self.assertEqual(scene["tokens"], 0)
        self.assertEqual(scene["calls"], 0, "calls 档批㉞后归 0＝不设")

    def test_calls_zeroed(self):
        """考题 2（批㉞修正）：calls 各值归 0＝不设（内层过程限制全撤）。"""
        for name, want in KEEP_CALLS.items():
            self.assertEqual(agent_budget(name)["calls"], want,
                             f"{name} 的 calls 档没归零")

    def test_context_tokens_unchanged(self):
        """考题 3：context_tokens 各值不变（单轮上下文上限不在本裁定范围）。"""
        for name, want in KEEP_CONTEXT_TOKENS.items():
            self.assertEqual(agent_budget(name)["context_tokens"], want,
                             f"{name} 的 context_tokens 档被本单动了")

    def test_builder_external_budget_unchanged(self):
        """考题 4：builder 的 external_* 档照改动前现值不动（本单不许变）。"""
        budget = agent_budget("builder")
        for key, want in KEEP_EXTERNAL.items():
            self.assertEqual(budget[key], want,
                             f"builder 的 {key} 档被本单动了")

    def test_bench_writer_scene_unchanged(self):
        """考题 10：[scene.bench.writer] 仍 { calls = 0, tokens = 0 }（回归）。"""
        self.assertEqual(bench_writer_budget(), {"calls": 0, "tokens": 0})

    def test_ruling_quote_recorded_in_book(self):
        """裁定原话与日期在册面留痕（语义不许走样）。"""
        text = REAL_BOOK.read_text(encoding="utf-8")
        self.assertIn(RULING_QUOTE, text, "册面缺本批裁定原话")
        self.assertIn(RULING_DATE, text, "册面缺本批裁定日期")

    def test_each_zeroed_entry_carries_ruling_note(self):
        """七处归零各留一行裁定注释（注释格式照工单 §甲原文）。"""
        text = REAL_BOOK.read_text(encoding="utf-8")
        notes = [ln for ln in text.splitlines()
                 if ln.strip().startswith("# tokens 2026-11-25 用户裁定归零")]
        self.assertEqual(len(notes), 7, notes)
        for note in notes:
            self.assertIn("0＝不设", note)
            self.assertIn("消耗照记不设限", note)
            self.assertIn("原值", note)
            self.assertIn("未校准值", note)


# ---------------------------------------------------------------------------
# 甲（执法面）：归零后跑到超也不中止，消耗照记
# ---------------------------------------------------------------------------
class ZeroWalletEnforcement(unittest.TestCase):
    """执法面：归零后跑到超（超过原值）也不中止；消耗照记。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b30-wallet-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _gateway(self, tokens: int) -> Gateway:
        work = self.tmp / f"work{tokens}"
        work.mkdir(parents=True, exist_ok=True)
        agents = {"writer": {"tools": ["search"],
                             "budget": {"calls": 30, "tokens": tokens}}}
        return Gateway(Ledger(self.tmp / f"ledger{tokens}.ndjson"),
                       Artifacts(self.tmp / f"art{tokens}"), agents, work)

    def test_zero_token_budget_never_rejects(self):
        """考题 1（执法面）：tokens=0 时 35 轮实付 35 万（超原值 30 万）全程不拒。

        同剧本同演员作负例对照：原值 300000 下第 32 次调用照旧 AGT-06 判死——
        本件证明的是「归零后跑到超也不中止」，不是把闸拆了。
        """
        gw = self._gateway(0)
        for turn in range(35):
            gw.model_call("writer", turn, _Payer(10000), {"agent": "writer"},
                          ctx={"tokens": 10000})
        self.assertFalse([ev for ev in gw.ledger.events if ev["type"] == "denied"],
                         gw.ledger.events)
        self.assertEqual(gw._spent_tokens("writer"), 350000)
        requested = [ev for ev in gw.ledger.events if ev["type"] == "model.requested"]
        self.assertEqual(len(requested), 35)

    def test_positive_token_budget_still_kills(self):
        """负例（闸可杀）：原值 300000 下超线照旧 AGT-06 判死。"""
        gw = self._gateway(300000)
        with self.assertRaises(Reject) as ctx:
            for turn in range(35):
                gw.model_call("writer", turn, _Payer(10000), {"agent": "writer"},
                              ctx={"tokens": 10000})
        self.assertEqual(ctx.exception.rule, "AGT-06")

    def test_real_capability_sheet_resolves_zero_tokens(self):
        """真能力面件（读册装配）：六张工牌的 tokens 档解析出来就是 0。"""
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        for name in SIX_AGENTS:
            self.assertEqual(int(caps[name]["budget"]["tokens"]), 0,
                             f"{name} 经指针读册后 tokens 不是 0")
            self.assertEqual(int(caps[name]["budget"]["calls"]), KEEP_CALLS[name])

    def test_chat_session_budget_zero_does_not_stop_but_records_spend(self):
        """考题 12（消费面）：tokens 档归零 → 到数即停不触发，**消耗照记**。

        走 py 面真实的 SessionBudget（读法源册缺省构造），不造替身。
        """
        cw = _load_py_face("chat_worker", "chat_worker.py")
        bud = cw.SessionBudget()
        self.assertEqual(bud.budget_tokens, 0, "chat 会话 tokens 档没归零")
        self.assertEqual(bud.budget_calls, 0, "chat 会话 calls 档批㉞后没归零")
        for _ in range(3):
            bud.spend(1000)
        self.assertFalse(bud.over_line(), "tokens 档归零后仍被「到数即停」掐住")
        self.assertEqual(bud.calls, 3)
        self.assertEqual(bud.tokens, 3000, "消耗没照记")

    def test_chat_session_positive_budget_still_stops(self):
        """负例（闸可杀）：正档 8000 到数即停照旧触发。"""
        cw = _load_py_face("chat_worker", "chat_worker.py")
        bud = cw.SessionBudget(budget_calls=4, budget_tokens=8000)
        bud.spend(8000)
        self.assertTrue(bud.over_line())

    def test_chat_grant_does_not_reinstall_a_removed_cap(self):
        """放行（grant）不许把撤掉的闸装回来：0 档加额后仍是「不设」。"""
        cw = _load_py_face("chat_worker", "chat_worker.py")
        bud = cw.SessionBudget(budget_calls=4, budget_tokens=0)
        bud.grant(calls=1, tokens=2000)
        self.assertEqual(bud.budget_tokens, 0, "0 档被 grant 装回上限")
        bud.spend(999999)
        self.assertFalse(bud.over_line())


# ---------------------------------------------------------------------------
# 乙（轮数上限撤除）：装载面 0 放行／坏值拒载；跑批面 0 跳过检查
# ---------------------------------------------------------------------------
class RoundsGuard(unittest.TestCase):
    """轮数护栏：0＝不设（跳过检查）；负数·非整数·缺键照旧拒载；正数照旧执法。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b30-rounds-"))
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
        self.bank_path = _write_mini_bank(self.tmp, max_rounds=0)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = "probe/mini"
        _make_range(self.bench_root, self.qid)

    def _rows(self) -> list[dict]:
        path = self.bench_root / "scorecard.ndjson"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def _bad_bank(self, run_section: str) -> Path:
        """造一个坏 [run] 段的册子（装载即拒）。"""
        root = self.tmp / ("bad" + str(abs(hash(run_section))))
        book_dir = root / "questions"
        book_dir.mkdir(parents=True, exist_ok=True)
        gold_dir = root / "gold" / "mini"
        gold_dir.mkdir(parents=True, exist_ok=True)
        (gold_dir / "calc.py").write_text("def add(a, b):\n    return a + b\n",
                                          encoding="utf-8")
        (book_dir / "mini.toml").write_text(
            MINI_QUESTION.replace("{gold_dir}", str(gold_dir)), encoding="utf-8")
        path = root / "bank.toml"
        head, _, tail = MINI_SCHEMA.partition("[terminals]")
        path.write_text(head + run_section + "\n" + tail
                        + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n',
                        encoding="utf-8")
        return path

    def _rejects(self, run_section: str) -> bool:
        path = self._bad_bank(run_section)
        with self.assertRaises(bankmod.BankError):
            bankmod.load_bank(path)
        return True

    # ---- 装载面 ----
    def test_zero_max_rounds_loads(self):
        """考题 5（装载面）：[run].max_rounds = 0 装载通过。"""
        self.assertEqual(self.bank.run["max_rounds"], 0)
        self.assertEqual(runnermod.run_guards(self.bank)["max_rounds"], 0)

    def test_real_bank_has_zero_max_rounds(self):
        """生产册现值＝0（原值 60 是引擎拍的数字，本裁定撤掉）。"""
        real = bankmod.load_bank(REAL_BANK)
        self.assertEqual(real.run["max_rounds"], 0)
        # 【批㉜合入修正】外层 token 账现值＝0（批㉖归零，2026-11-25 用户裁定：
        # 「必须是默认是 0，就是不限制」）——本断言改钉合并后的事实（0）。
        self.assertEqual(real.run["max_tokens"], 0)

    def test_negative_max_rounds_rejected(self):
        """考题 6：负数照旧拒载。"""
        self.assertTrue(self._rejects(
            '[run]\nmax_tokens = 1500000\nmax_rounds = -1\n'
            'scorecard_fields = ["question", "verdict"]\n'))

    def test_non_integer_max_rounds_rejected(self):
        """考题 6：非整数照旧拒载。"""
        self.assertTrue(self._rejects(
            '[run]\nmax_tokens = 1500000\nmax_rounds = "60"\n'
            'scorecard_fields = ["question", "verdict"]\n'))

    def test_missing_max_rounds_rejected(self):
        """考题 6：缺键照旧拒载。"""
        self.assertTrue(self._rejects(
            '[run]\nmax_tokens = 1500000\n'
            'scorecard_fields = ["question", "verdict"]\n'))

    def test_negative_max_tokens_rejected(self):
        """考题 7（回归）：max_tokens 负数照旧拒载（本单不碰 token 档）。"""
        self.assertTrue(self._rejects(
            '[run]\nmax_tokens = -1\nmax_rounds = 0\n'
            'scorecard_fields = ["question", "verdict"]\n'))

    def test_non_integer_max_tokens_rejected(self):
        """考题 7（回归）：max_tokens 非整数照旧拒载。"""
        self.assertTrue(self._rejects(
            '[run]\nmax_tokens = "1500000"\nmax_rounds = 0\n'
            'scorecard_fields = ["question", "verdict"]\n'))

    def test_missing_max_tokens_rejected(self):
        """考题 7（回归）：max_tokens 缺键照旧拒载。"""
        self.assertTrue(self._rejects(
            '[run]\nmax_rounds = 0\n'
            'scorecard_fields = ["question", "verdict"]\n'))

    # ---- 跑批面 ----
    def test_zero_rounds_skips_round_check(self):
        """考题 5（跑批面）：limit_rounds＝0 → 轮数检查跳过（跑到超也不中止）。

        配对照：同一剧本、同一题，max_rounds=1 时第 2 轮即被轮数护栏掐死
        （考题 9 回归）；max_rounds=0 时同剧本跑到完、不中止。
        """
        out = runnermod.run_real(self.bank, self.qid, provider="scripted-writer",
                                 max_rounds=0)
        self.assertNotEqual(out["status"], "aborted", out)
        self.assertNotIn("护栏越线", str(out.get("reason") or ""), out)
        self.assertGreater(out["rounds"], 1, out)

    def test_positive_rounds_still_aborts(self):
        """考题 9（回归）：max_rounds 正数 → 到轮中止照旧。"""
        out = runnermod.run_real(self.bank, self.qid, provider="scripted-writer",
                                 max_rounds=1)
        self.assertEqual(out["status"], "aborted", out)
        self.assertIn("护栏越线", out["reason"], out)
        self.assertIn("轮数", out["reason"], out)
        self.assertEqual(out["abort_kind"], "guardrail", out)

    def test_positive_tokens_still_aborts(self):
        """考题 8（回归）：token 账正数 → 越线中止照旧（轮数档撤了也不动 token 档）。"""
        out = runnermod.run_real(self.bank, self.qid, provider="scripted-writer",
                                 max_tokens=1)
        self.assertEqual(out["status"], "aborted", out)
        self.assertIn("token", out["reason"], out)
        self.assertEqual(out["abort_kind"], "guardrail", out)

    def test_consumption_still_recorded_after_zeroing(self):
        """考题 12：归零后消耗记录照常写账（tokens_in／tokens_out 在成绩行里）。"""
        out = runnermod.run_real(self.bank, self.qid, provider="scripted-writer",
                                 max_rounds=0)
        self.assertGreater(out["tokens_in"], 0, out)
        self.assertGreater(out["tokens_out"], 0, out)
        self.assertEqual(out["tokens"], out["tokens_in"] + out["tokens_out"], out)
        rows = self._rows()
        self.assertTrue(rows, rows)
        row = rows[-1]
        self.assertGreater(row["tokens_in"], 0, row)
        self.assertGreater(row["tokens_out"], 0, row)
        self.assertEqual(row["tokens"], row["tokens_in"] + row["tokens_out"], row)

    def test_session_ledger_has_no_budget_denial(self):
        """甲（执法面）：归零后 bench 会话账上无 AGT-06（内层钱包不拒了）。"""
        out = runnermod.run_real(self.bank, self.qid, provider="scripted-writer",
                                 max_rounds=0)
        ledger = Path(out["session_dir"]) / "ledger.ndjson"
        text = ledger.read_text(encoding="utf-8")
        self.assertNotIn("AGT-06", text, "内层钱包仍把 bench 会话判死了")
        self.assertGreater(out["tokens"], 0, out)


if __name__ == "__main__":
    unittest.main()
