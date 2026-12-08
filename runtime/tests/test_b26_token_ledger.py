"""批㉖（2026-11-25 用户裁定）：token 账归一——考题八件（全 mock，零网络零真模型）。

用户裁定原话（逐字，见 out-b26.md）：

> 「我们引擎不设关于模型本身输出的 max tokens 的限制，那个是模型提供方的事情。……
>   一个步骤某个模型思考放飞了，甚至思考死循环了，引擎要有探活、打断、重试的机制。」

> 「这个是会计账，不是我们引擎要管的地方，这个是一个用户的主动配置项目，我们不能
>   做默认的配置，必须是默认是 0，就是不限制。而且这个裁定我很早很早已经说了无数遍
>   了，我们只有这么一个 max tokens 的配置选项，其他所有的 max tokens 不应该有，
>   也不能有。」

八件考题（对应工单 §考题 1～8）：

  ① 席卡无任何 `max_tokens` 键；引擎按席卡构造的端口，请求体不含 `max_tokens`。
  ② 任何席卡都不得声明 `max_tokens`（扫 providers.toml 全部 provider）。
  ③ token 账 0 → 装载接受、越线检查放行（花 10 亿也不中止）。
  ④ token 账正数 → 越线中止。
  ⑤ token 账负／小数／布尔／缺键 → 拒载。**【批㉜合入修正】**`max_rounds = 0`
     → 不再拒载（轮数上限已撤，2026-11-25 批㉚裁定：0＝该档不设）。
  ⑥ `intentpipe/fill` 不带 `max_tokens` 进请求，截断重试逻辑仍可被
     `finish_reason=length` 触发。
  ⑦ 语义闸 `_read_fill_shape` 不再向上限参数传值。
  ⑧ **守门考题**：全仓配置件扫描——「限模型输出量」类键只许一处；会计账类必须为 0。

跑法：cd runtime && PYTHONPATH=. python3 -m unittest discover -s tests -p "test_b26_token_ledger.py" -v
"""
from __future__ import annotations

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
sys.path.insert(0, str(RUNTIME))

from bench import bank as bankmod          # noqa: E402
from bench import runner as runnermod      # noqa: E402
from sihruntime import providers as provmod  # noqa: E402
from sihruntime.intentpipe import fill as fillmod  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 守门考题的扫描面（工单 §考题 8 点名的三处）。
SCAN_FILES = [
    RUNTIME / "bench" / "bank.toml",
    *sorted((RUNTIME / "agents").glob("*.toml")),
    *sorted((PATHS.path("core_law")).glob("*.toml")),
]

#: 「限模型输出量」类键名（命中即点名）。
GEN_CAP_KEYS = {"max_tokens", "fill_max_tokens", "max_output_tokens",
                "max_completion_tokens", "generation_tokens"}

#: 会计账类键名（花多少，不是「输出上限」，但**默认必须 0**）。
LEDGER_KEYS = {"budget_tokens", "single_case_tokens", "single_call_tokens",
               "monthly_tokens", "external_call_tokens", "external_session_tokens"}

#: 全仓唯一允许存在的「限模型输出量」配置项：(相对仓根的路径, 键名)。
ALLOWED_GEN_CAP = {("runtime/bench/bank.toml", "max_tokens")}

#: 不属于「模型能输出多少」的键（动了即越界；本考题钉住它们**不许被当成上限**）：
#:   * 上下文形状闸：context_tokens／unit_budget_tokens／budget_share／window_tokens
#:     ／pointer_preview_tokens——管「给模型看多少」（用户 2026-11-21 裁定）；
#:   * 轮数与调用次数：max_rounds／calls／budget_calls——不是钱；
#:   * 过程时限：timeout_s／timeout_seconds。
NOT_A_GEN_CAP = {"context_tokens", "unit_budget_tokens", "budget_share",
                 "window_tokens", "pointer_preview_tokens", "max_rounds",
                 "calls", "budget_calls", "timeout_s", "timeout_seconds"}

#: 探针题库（自命题一道：判据 nodes_pass，环境形 local-venv）——照 bench-real 家族同款。
MINI_SCHEMA = """\
[bank]
id = "b26-probe-bank"
ruling = "bench-law"

[schema]
categories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]
env_forms = ["local-venv", "remote-docker"]
gates = ["nodes_pass", "command"]
source_fields = ["origin", "license", "fingerprint"]
gate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }
env_params = { local_venv = ["repo_url", "base_commit", "install_cmd"], remote_docker = ["host", "image"] }
category_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }

[run]
max_tokens = 0
max_rounds = 60
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution", "transport"]
skip_terminals = []
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]
writer_budget_pointer = "budget-policy:scene.bench.writer"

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


def _write_mini_bank(root: Path, *, max_tokens: int = 0) -> Path:
    """写一份探针题库（册子＋题目册＋金标面），返回 bank.toml 路径。"""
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
        MINI_SCHEMA.replace("max_tokens = 0", f"max_tokens = {max_tokens}")
        + '\n[[question]]\nid = "probe/mini"\nbook = "questions/mini.toml"\n',
        encoding="utf-8")
    return path


def _make_range(bench_root: Path, qid: str) -> Path:
    """备一个迷你靶场（真 git 仓：会话要 clone 它）。"""
    repo = bench_root / "ranges" / runnermod.slug(qid) / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "calc.py").write_text(CALC_BUG, encoding="utf-8")
    (repo / "test_calc.py").write_text(TEST_CALC, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
    subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                    "commit", "-qm", "probe"], cwd=str(repo), check=True)
    return repo


class _HugeUsageWriter:
    """剧本写手替身：**每次回包都报 10 亿 token**（花钱如流水），先调工具后交卷。

    用它证明「token 账 0＝不限制」不是纸面话：同一个端口、同样的 10 亿用量，
    账为 0 时跑到底，账为正数时当场中止。
    """

    name = "b26-huge-usage@1"

    def __init__(self):
        self.calls = 0

    def complete(self, request: dict) -> dict:
        self.calls += 1
        if self.calls <= 2:
            return provmod._tool("read_file", {"path": "calc.py"}, "读文件",
                                 tokens=1_000_000_000)
        return provmod._final("交卷", tokens=1_000_000_000)


class BenchB26Base(unittest.TestCase):
    """共用地盘：临时 SIH_BENCH_ROOT ＋ 探针题库 ＋ 迷你靶场。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="b26-token-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / "bench"
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.bench_root)
        self.addCleanup(lambda: (os.environ.pop("SIH_BENCH_ROOT", None)
                                 if old is None else os.environ.__setitem__(
                                     "SIH_BENCH_ROOT", old)))
        self.bank_path = _write_mini_bank(self.tmp)
        self.bank = bankmod.load_bank(self.bank_path)
        self.qid = "probe/mini"
        _make_range(self.bench_root, self.qid)

    def _rows(self) -> list[dict]:
        path = self.bench_root / "scorecard.ndjson"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]


# ════════════════════════════════════════════════════════════════════════
# ①② 席卡：不得声明 max_tokens；引擎按席卡构造的端口请求体不带此键
# ════════════════════════════════════════════════════════════════════════
class SeatCardHasNoGenCap(unittest.TestCase):
    """①② 席卡侧：任何 provider 都不得声明 `max_tokens`。"""

    @classmethod
    def setUpClass(cls):
        cls.doc = tomllib.loads(
            (RUNTIME / "agents" / "providers.toml").read_text(encoding="utf-8"))
        cls.cards = cls.doc.get("provider") or {}

    def test_no_seat_card_declares_max_tokens(self):
        offenders = [name for name, row in self.cards.items()
                     if isinstance(row, dict) and "max_tokens" in row]
        self.assertEqual(
            offenders, [],
            f"这些席卡声明了 max_tokens（违 2026-11-25 裁定：引擎不替模型定输出额度）：{offenders}")

    def test_engine_built_port_request_has_no_max_tokens(self):
        """① 引擎按席卡构造的端口，请求体不含 `max_tokens`。"""
        for name, row in self.cards.items():
            with self.subTest(provider=name):
                # 引擎读席卡的那一行（runtime/sihruntime/engine.py::_provider）。
                card_max = int(row.get("max_tokens") or 0) or None
                self.assertIsNone(card_max, row)
                port = provmod.OpenAICompatible(
                    base_url=str(row.get("base_url") or "http://127.0.0.1:0/v1"),
                    api_key="", model=str(row.get("model") or "m"),
                    timeout=int(row.get("timeout_s") or 120),
                    max_tokens=card_max)
                self.assertIsNone(port.max_tokens)
                built = port.render({"task": "t", "history": [], "charter": "c",
                                     "tools": [], "agent": "builder", "turn": 0})
                self.assertNotIn("max_tokens", built["payload"])
                self.assertNotIn("max_tokens", json.loads(built["body"]))

    def test_generic_channel_still_accepts_explicit_user_config(self):
        """C 项：通用通道本身保留——用户主动在请求里给了正数，它照旧进请求体。"""
        built = provmod.render_request(
            {"task": "t", "history": [], "charter": "c", "tools": [],
             "agent": "builder", "turn": 0, "max_tokens": 4096}, model="m")
        self.assertEqual(built["payload"]["max_tokens"], 4096)


# ════════════════════════════════════════════════════════════════════════
# ③④⑤ token 账：0＝不限制／正数＝越线中止／坏值＝拒载
# ════════════════════════════════════════════════════════════════════════
class TokenLedger(unittest.TestCase):
    """③ 装载面：0 接受、正数接受、坏值拒载；轮数 0 也接受（批㉚裁定后）。"""

    def _run_section(self) -> dict:
        doc = tomllib.loads(
            (RUNTIME / "bench" / "bank.toml").read_text(encoding="utf-8"))
        return doc["run"]

    def test_production_ledger_defaults_to_zero(self):
        run = self._run_section()
        self.assertEqual(run["max_tokens"], 0,
                         "跑批 token 账缺省必须是 0＝不限制（2026-11-25 裁定）")
        # 【批㉜合入修正】轮数上限已撤（批㉚，2026-11-25 用户裁定）：现值＝0＝不设
        # （原断言 60 锁的是合并前的旧事实）。
        self.assertEqual(run["max_rounds"], 0, "轮数上限已撤：0＝该档不设")

    def test_loader_accepts_zero_and_positive(self):
        base = self._run_section()
        self.assertEqual(bankmod._load_run(dict(base))["max_tokens"], 0)
        self.assertEqual(
            bankmod._load_run({**base, "max_tokens": 500000})["max_tokens"], 500000)

    def test_loader_rejects_bad_values(self):
        base = self._run_section()
        for bad in (-1, 1.5, True, "0"):
            with self.subTest(bad=bad):
                with self.assertRaises(bankmod.BankError):
                    bankmod._load_run({**base, "max_tokens": bad})
        missing = dict(base)
        del missing["max_tokens"]
        with self.assertRaises(bankmod.BankError):
            bankmod._load_run(missing)              # 缺键
        # 【批㉜合入修正】轮数 0＝该档不设（批㉚裁定）——装载面接受，不再拒载。
        self.assertEqual(bankmod._load_run({**base, "max_rounds": 0})["max_rounds"], 0)
        with self.assertRaises(bankmod.BankError):
            bankmod._load_run({**base, "max_rounds": -1})  # 负数照旧拒载


class GuardrailBehaviour(BenchB26Base):
    """③④ 越线检查：0＝整道跳过（花 10 亿也不中止）；正数＝越线中止。"""

    def setUp(self):
        super().setUp()
        provmod.PROVIDERS.setdefault("b26-huge-usage", _HugeUsageWriter)
        self.addCleanup(provmod.PROVIDERS.pop, "b26-huge-usage", None)

    def test_zero_ledger_lets_a_billion_token_run_finish(self):
        """③ 账为 0：10 亿 token 也不中止（跑到底，不假装中止）。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b26-huge-usage",
                                 max_tokens=0)
        self.assertNotEqual(out.get("abort_kind"), "guardrail", out)
        self.assertNotIn("token 合计", str(out.get("reason") or ""), out)
        self.assertGreaterEqual(int(out.get("tokens") or 0), 1_000_000_000, out)

    def test_positive_ledger_aborts_on_overrun(self):
        """④ 账为正数：越线即中止（如实落行 aborted）。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b26-huge-usage",
                                 max_tokens=1)
        self.assertEqual(out.get("status"), "aborted", out)
        self.assertEqual(out.get("abort_kind"), "guardrail", out)
        self.assertIn("token", str(out.get("reason") or ""), out)

    def test_rounds_guard_still_guards_when_ledger_is_zero(self):
        """「不许无限跑」的兜底不受 token 账归零影响：轮数照旧执法。"""
        out = runnermod.run_real(self.bank, self.qid, provider="b26-huge-usage",
                                 max_tokens=0, max_rounds=1)
        self.assertEqual(out.get("status"), "aborted", out)
        self.assertEqual(out.get("abort_kind"), "guardrail", out)
        self.assertIn("轮数", str(out.get("reason") or ""), out)


# ════════════════════════════════════════════════════════════════════════
# ⑥ 拆解管线填卡面：不带 max_tokens 进请求；截断重试仍可触发
# ════════════════════════════════════════════════════════════════════════
class FillNoGenCap(unittest.TestCase):
    """⑥ `intentpipe/fill` 请求体不含 `max_tokens`；截断重试仍认 length。"""

    def test_build_request_has_no_max_tokens(self):
        request = fillmod.build_request("题面")
        self.assertNotIn("max_tokens", request)
        self.assertEqual(fillmod.RETRY_ON_TRUNCATION, 1)

    def test_fill_card_request_carries_no_max_tokens(self):
        seen: list[dict] = []

        def transport(request: dict) -> dict:
            seen.append(request)
            return {"action": "final", "text": '{"ok": true}',
                    "usage": {"tokens": 10}}

        out = fillmod.fill_card("题面", transport=transport)
        self.assertEqual(len(seen), 1)
        self.assertNotIn("max_tokens", seen[0])
        self.assertFalse(out["truncated"])

    def test_truncation_retry_still_fires_on_length(self):
        """截断重试逻辑保留——由端口回报的 `finish_reason=length` 触发（不再靠设上限）。"""
        seen: list[dict] = []

        def transport(request: dict) -> dict:
            seen.append(request)
            if len(seen) == 1:
                return {"choices": [{"message": {"content": '{"title": "半截'},
                                                "finish_reason": "length"}],
                        "usage": {"completion_tokens": 8192}}
            return {"action": "final", "text": '{"ok": true}', "usage": {"tokens": 20}}

        out = fillmod.fill_card("题面", transport=transport)
        self.assertEqual(out["attempts"], 2, out)
        self.assertFalse(out["truncated"], out)
        for request in seen:
            self.assertNotIn("max_tokens", request)


# ════════════════════════════════════════════════════════════════════════
# ⑦ 语义闸读数面：不再向上限参数传值
# ════════════════════════════════════════════════════════════════════════
class SemanticGateNoGenCap(unittest.TestCase):
    """⑦ 语义闸 `_read_fill_shape` 不再向上限参数传值。"""

    def test_law_file_has_no_fill_max_tokens(self):
        doc = tomllib.loads(
            (PATHS.get("core_law") / "semantic-gate.toml").read_text(encoding="utf-8"))
        self.assertNotIn("fill_max_tokens", doc.get("semantic") or {})

    def test_read_fill_shape_passes_no_limit(self):
        from bench import semantic_gate as semgate

        calls: list[str] = []

        class _Bridge:
            def generate(self, prompt):        # ← 只收一个参数：多传上限即 TypeError
                calls.append(prompt)
                return {"content": '{"children": []}', "n_gen_tokens": 3,
                        "truncated": False}

        class _Bridges:
            fill = _Bridge()
            tower = None

        policy = {"semantic": {"fill_input_chars": 2048, "fill_max_tokens": 320,
                               "tau_kinds": ["code"]}}
        question = type("Q", (), {"task_text": "题面", "judge": {}})()
        semgate._read_fill_shape(question, policy, _Bridges())
        self.assertEqual(len(calls), 1, calls)
        self.assertIn("题面", calls[0])


# ════════════════════════════════════════════════════════════════════════
# ⑧ 守门考题：全仓扫描——限模型输出量类键只许一处；会计账类必须为 0
# ════════════════════════════════════════════════════════════════════════
class RepoGuardScanner(unittest.TestCase):
    """⑧ 守门考题（工单 §考题 8）：扫全部配置件（含 `core/law/` 的**子表**）。

    * 「限模型输出量」类键（max_tokens／fill_max_tokens／max_output_tokens／
      max_completion_tokens／generation_tokens）：全仓只许 `(runtime/bench/bank.toml,
      max_tokens)` 一处。
    * 会计账类键（budget_tokens／single_*_tokens／monthly_tokens／external_*_tokens）：
      必须为 0——引擎不替用户定钱数。
    * 扫描器必须**能点到子表**（`intent-pipeline-law.toml` 的三个值在 `[[clause]]`
      里；主编排的初版扫描器漏过它们）。
    """

    @classmethod
    def setUpClass(cls):
        cls.gen_cap: list[str] = []
        cls.nonzero_budgets: list[str] = []
        cls.scanned: list[str] = []
        for path in SCAN_FILES:
            if not path.is_file():
                continue
            rel = str(path.relative_to(REPO))
            cls.scanned.append(rel)
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
            cls._walk(doc, [], rel)

    @classmethod
    def _walk(cls, node, path: list[str], rel: str) -> None:
        """递归走进**每一层子表**（初版扫描器漏子表就是漏在这一步）。"""
        if isinstance(node, dict):
            for key, value in node.items():
                cls._walk(value, path + [str(key)], rel)
            return
        if isinstance(node, list):
            for index, value in enumerate(node):
                cls._walk(value, path + [f"[{index}]"], rel)
            return
        if not isinstance(node, (int, float)) or isinstance(node, bool):
            return
        key = path[-1] if path else ""
        here = (rel, key)
        if key in GEN_CAP_KEYS and here not in ALLOWED_GEN_CAP:
            cls.gen_cap.append(f"{rel}:{'.'.join(path)} = {node}")
        elif key in LEDGER_KEYS and node != 0:
            cls.nonzero_budgets.append(f"{rel}:{'.'.join(path)} = {node}")

    def test_scan_surface_covers_the_named_files(self):
        self.assertIn("runtime/bench/bank.toml", self.scanned)
        self.assertIn("runtime/agents/providers.toml", self.scanned)
        self.assertIn("core/law/semantic-gate.toml", self.scanned)
        self.assertIn("core/law/intent-pipeline-law.toml", self.scanned)
        self.assertIn("core/law/eye-policy.toml", self.scanned)

    def test_only_one_generation_cap_config_exists(self):
        self.assertEqual(
            self.gen_cap, [],
            "限模型输出量的 token 项只许 runtime/bench/bank.toml [run].max_tokens 一个；"
            f"多出来的：{self.gen_cap}")

    def test_ledger_token_budgets_default_to_zero(self):
        self.assertEqual(
            self.nonzero_budgets, [],
            "会计账类 token 预算默认必须 0（不限制），引擎不替用户定；"
            f"非零的：{self.nonzero_budgets}")

    def test_scanner_reaches_subtables(self):
        """扫描器得能点到子表——否则它就是个假闸（拿本件自己的值当反例验一次）。"""
        doc = tomllib.loads(
            (PATHS.get("core_law") / "intent-pipeline-law.toml").read_text(encoding="utf-8"))
        clause = [row for row in doc.get("clause") or []
                  if str(row.get("id")) == "budget"][0]
        self.assertIn("single_case_tokens", clause)
        self.assertEqual(clause["single_case_tokens"], 0)
        self.assertEqual(clause["monthly_tokens"], 0)
        self.assertEqual(clause["single_call_tokens"], 0)

    def test_context_and_rounds_keys_are_not_treated_as_gen_cap(self):
        """C 项：上下文形状闸／轮数／时限不许被当成「限模型输出量」项。"""
        self.assertTrue(NOT_A_GEN_CAP.isdisjoint(GEN_CAP_KEYS))


# ════════════════════════════════════════════════════════════════════════
# 补：外部调用档 0＝不设（引擎不替用户定钱数——册子不撒谎）
# ════════════════════════════════════════════════════════════════════════
class ExternalTierZeroMeansUnlimited(unittest.TestCase):
    """会计账类 0＝不设，必须在执法面真兑现（册子写 0、码里也当 0 读）。"""

    def test_gateway_honours_zero_tier(self):
        from sihruntime.gateway import external_bounds

        bounds = external_bounds({"budget": {"external_call_tokens": 0,
                                             "external_session_tokens": 0}})
        self.assertEqual(bounds["single_call"], 0)
        self.assertEqual(bounds["session"], 0)

    def test_gateway_still_enforces_positive_tier(self):
        from sihruntime.gateway import external_bounds

        bounds = external_bounds({"budget": {"external_call_tokens": 1000,
                                             "external_session_tokens": 5000}})
        self.assertEqual(bounds["single_call"], 1000)
        self.assertEqual(bounds["session"], 5000)

    def test_production_builder_declares_zero_external_tiers(self):
        doc = tomllib.loads(
            (PATHS.get("core_law") / "budget-policy.toml").read_text(encoding="utf-8"))
        builder = [row for row in doc.get("agent") or []
                   if str(row.get("name")) == "builder"][0]
        self.assertEqual(builder["budget"]["external_call_tokens"], 0)
        self.assertEqual(builder["budget"]["external_session_tokens"], 0)


if __name__ == "__main__":
    unittest.main()
