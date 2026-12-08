"""语义闸 bench 首装批（semantic-gate）——考题先写后码（铁律七）：先落考题、跑红，再写实现。

六组考题（照施工图 experiments/exp-semantic-gate-SPEC.md）：

  ① 结构缺件→hold 且点名缺哪项、run 前置拒跑（造缺件题夹具）；
  ② 完备题→pass_through、闸账行含 LLM 暂退标记＋两项读数在场（桥用 fixture 假读数注入）；
  ③ 桥缺席→读数行如实记缺席原因、结构面照判、闸仍 pass_through、不冒充；
  ④ 零远端：闸全程注入假远端 transport 计数器→零调用断言（＋闸体源码零远端路径静态绊线）；
  ⑤ 全量 20 题过闸→闸账恰 20 行、重跑一题读数逐字节同（真模型确定性归验收实跑）；
  ⑥ 政策件缺段／越闭集→闸拒载 fail-closed。

另钉三件：真法源件装载面（core/law/semantic-gate.toml 现读）；金标内容绝不进闸上下文
（金标件夹具埋金丝雀→闸行与读数里 grep 不到）；干跑档不经闸（输出被 bench-law §四
钉死逐字节不变——前置闸只挂真模型档）。

批⑤·语义闸形制感知（⑨）：结构清单按考卷自身形制取必查项——验收判据 nodes_pass 查
fail_to_pass／command 查 accept_cmds；基底 local-venv 查 base_commit／remote-docker 查
image＋host；形制不在已知名单＝不猜（hold）。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p 'test_semantic_gate.py'
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import socket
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

from bench import bank as bankmod            # noqa: E402
from bench import cli as climod              # noqa: E402
from bench import runner as runnermod        # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 判据住数据件：真法源件在仓内的落点（装载面另有考题钉着）。
LAW_PATH = PATHS.get("core_law") / "semantic-gate.toml"

#: 全套桥相关环境变量（缺席组测试要摘干净——机器 env 不得漏进闸）。
BRIDGE_ENVS = ("SIH_TOWER_PYTHON", "SIH_CHAT_FILL_PYTHON",
               "SIH_CHAT_TOWER_ONNX", "SIH_CHAT_TOWER_VOCAB",
               "SIH_CHAT_FILL_WIRING")

#: 闸体＋桥体源码的零远端绊线（动态计数器之外的静态面：源码里不许出现远端 transport 路径）。
GATE_SOURCES = (PATHS.get("runtime_bench") / "semantic_gate.py",
                PATHS.get("runtime_bench") / "local_bridges.py")
REMOTE_TOKENS = ("urllib", "requests", "httpx", "aiohttp", "socket",
                 "http://", "https://")


# ══════════════════════════════════════════════════════════════════════
# 夹具：探针题库（题目册按需生成）＋假桥（fixture 假读数注入）＋政策件模板
# ══════════════════════════════════════════════════════════════════════

MINI_SCHEMA = """\
[bank]
id = "gate-probe-bank"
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


def _question_toml(qid: str, *, gate: str = "nodes_pass",
                   form: str = "local-venv", gold_dir: str = "",
                   text: str = "Fix the add function in calc.py: it subtracts instead of adding.",
                   nodes: list[str] | None = None) -> str:
    """生成一件探针题目册（缺件 knobs：gate=form=gold_dir）。"""
    nodes = nodes if nodes is not None else [
        "tests/test_calc.py::TestAdd::test_add",
        "tests/test_calc.py::TestAdd::test_add_negative",
    ]
    judge = (f'gate = "{gate}"\nfail_to_pass = {json.dumps(nodes)}\n'
             if gate == "nodes_pass"
             else f'gate = "{gate}"\naccept_cmds = ["{{python}} -m pytest tests/test_calc.py -q"]\n')
    env = ('form = "local-venv"\nrepo_url = "file:///probe"\n'
           'base_commit = "0123456789abcdef"\ninstall_cmd = "true"\n'
           if form == "local-venv"
           else 'form = "remote-docker"\nhost = "siinfer"\nimage = "probe:latest"\n')
    material = f'\n[material]\ngold_dir = "{gold_dir}"\n' if gold_dir else ""
    return (f'[question]\nid = "{qid}"\n'
            'source = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }\n'
            'category = "bugfix_nodes"\nenabled = true\n\n'
            f'[question.judge]\n{judge}\n'
            f'[question.env]\n{env}\n'
            f'[task]\ntext = """\n{text}\n"""\n' + material)


def _write_bank(root: Path, questions: list[tuple[str, str, str, str, str]]) -> Path:
    """写探针题库：questions＝(qid, gate, form, gold_dir, text) 一题一册。"""
    books = []
    for qid, gate, form, gold_dir, text in questions:
        rel = f"questions/{qid.replace('/', '__')}.toml"
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_question_toml(qid, gate=gate, form=form, gold_dir=gold_dir,
                                    text=text), encoding="utf-8")
        books.append((qid, rel))
    body = MINI_SCHEMA + "\n" + "\n".join(
        f'[[question]]\nid = "{qid}"\nbook = "{rel}"\n' for qid, rel in books)
    path = root / "bank.toml"
    path.write_text(body, encoding="utf-8")
    return path


class FakeTower:
    """假判同塔：确定性打分（0.5 起步、逐对 +0.01）。"""

    def __init__(self, base: float = 0.5, step: float = 0.01):
        self.base, self.step = base, step
        self.asked: list[list[tuple[str, str]]] = []

    def scores(self, pairs):
        self.asked.append([tuple(p) for p in pairs])
        return [round(min(1.0, self.base + self.step * i), 6)
                for i in range(len(pairs))]


class FakeFill:
    """假填卡器：回固定 children JSON（真实流水线形），记下收到的 prompt。"""

    CONTENT = ('{"children": ["在 calc.py 修 add 并补测试用例", '
               '"add docs for calc"], "leaf": false}')

    def __init__(self, content: str | None = None):
        self.content = content if content is not None else self.CONTENT
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> dict:
        # 2026-11-25 裁定：语义闸**不再向上限参数传值**（引擎不替模型定输出额度）——
        # 本桥只收一个参数：多传一个上限即 TypeError（闸的负例自带）。
        self.prompts.append(prompt)
        return {"ok": True, "content": self.content, "n_gen_tokens": 42,
                "truncated": False, "clamped": False}


class FakeBridges:
    """闸消费的桥对（.tower 打分／.fill 生成——与 runtime/bench/local_bridges 同形）。"""

    def __init__(self, tower=None, fill=None):
        self.tower = tower if tower is not None else FakeTower()
        self.fill = fill if fill is not None else FakeFill()


class GateBase(unittest.TestCase):
    """共用地盘：临时 SIH_BENCH_ROOT＋探针题库（一完备题＋三种缺件题）＋金标面。"""

    def setUp(self):
        from bench import semantic_gate as semgate      # 惰性 import：先红后码的首红即此
        self.semgate = semgate
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / "bench"
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.bench_root)
        self.addCleanup(lambda: os.environ.__setitem__("SIH_BENCH_ROOT", old)
                        if old is not None else os.environ.pop("SIH_BENCH_ROOT", None))
        # 金标面（只验在场——内容埋金丝雀证「金标不进闸上下文」）
        self.canary = "GOLD-CANARY-zz9x"
        self.gold_dir = self.tmp / "gold" / "complete" / "solution"
        self.gold_dir.mkdir(parents=True)
        (self.gold_dir / "calc.py").write_text(
            f"def add(a, b):\n    return a + b  # {self.canary}\n", encoding="utf-8")
        self.bank_path = _write_bank(self.tmp, [
            ("probe/complete", "nodes_pass", "local-venv", str(self.gold_dir),
             "Fix the add function in calc.py: it subtracts instead of adding.\n\n"
             "The tests cover positive and negative numbers."),
            ("probe/cmd-venv", "command", "local-venv", str(self.gold_dir),
             "Recreate the slugify function."),
            ("probe/cmd-remote", "command", "remote-docker", str(self.gold_dir),
             "Fix the planner on the remote range."),
            ("probe/remote", "command", "remote-docker", "",
             "Fix the planner on the remote range."),
            ("probe/no-gold", "nodes_pass", "local-venv", "",
             "Fix the add function in calc.py: it subtracts instead of adding."),
        ])
        self.bank = bankmod.load_bank(self.bank_path)

    def _gate_rows(self) -> list[dict]:
        path = self.bench_root / "gate.ndjson"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def _law(self) -> dict:
        return self.semgate.load_policy(self.semgate.LAW_PATH)


# ══════════════════════════════════════════════════════════════════════
# ⓪ 真法源件装载面（判据住数据件：真件现读＋待签裁定件在场）
# ══════════════════════════════════════════════════════════════════════

class RealLawFace(unittest.TestCase):

    def test_real_law_loads_with_expected_closed_sets(self):
        from bench import semantic_gate as semgate
        policy = semgate.load_policy()
        self.assertEqual(policy["structure"]["items"],
                         ["problem_statement", "fail_to_pass", "base_commit",
                          "gold_present"])
        self.assertEqual(policy["semantic"]["mode"], "observe")
        self.assertEqual(policy["semantic"]["readings"],
                         ["tower_link", "fill_shape"])
        self.assertEqual(policy["action"]["names"], ["pass_through", "hold"])
        self.assertEqual(policy["ledger"]["fields"],
                         ["id", "ts", "structure", "semantic", "action",
                          "llm_standdown"])

    def test_real_law_has_uncalibrated_marker_and_runner_paths(self):
        text = LAW_PATH.read_text(encoding="utf-8")
        self.assertIn("未校准", text, "阈值段必须带「未校准 v1」标注（卡线前不放生效键）")
        from bench import semantic_gate as semgate
        policy = semgate.load_policy()
        for key in ("tower_runner", "judge_runner", "fill_runner"):
            self.assertTrue((REPO / policy["bridge"][key]).is_file(),
                            f"[bridge].{key} 指的 runner 脚本不在盘")

    def test_ruling_draft_exists_for_law_pointer(self):
        law = LAW_PATH.read_text(encoding="utf-8")
        self.assertIn('ruling = "semantic-gate-law"', law)
        self.assertTrue((PATHS.get("core_law") / "rulings" / "semantic-gate-law.md").is_file(),
                        "法源 ruling 指针须对得上待签裁定件")


# ══════════════════════════════════════════════════════════════════════
# ① 结构缺件→hold 且点名缺哪项、run 前置拒跑
# ══════════════════════════════════════════════════════════════════════

class StructureHold(GateBase):

    def test_missing_items_are_named_from_law(self):
        policy = self._law()
        row = self.semgate.evaluate(self.bank.question("probe/no-gold"), policy=policy,
                                    bridges=FakeBridges())
        self.assertEqual(row["action"], "hold", row)
        self.assertEqual(row["structure"]["missing"], ["gold_present"], row)
        self.assertIn("缺", row["structure"]["items"]["gold_present"])
        self.assertFalse(row["llm_standdown"], row)

    def test_command_question_no_longer_holds_on_fail_to_pass(self):
        """command 形卷面齐（accept_cmds＋base_commit）→ 结构全 ok（批⑤·形制感知）。

        批⑤前此卷被闸按「缺 fail_to_pass」扣下——那判据只认 nodes_pass 形，
        属 fail-closed 误杀（command 形本无验收节点）。
        """
        row = self.semgate.evaluate(self.bank.question("probe/cmd-venv"), policy=self._law(),
                                    bridges=FakeBridges())
        self.assertEqual(row["structure"]["verdict"], "complete", row)
        self.assertEqual(row["structure"]["missing"], [], row)
        self.assertEqual(row["action"], "pass_through", row)

    def test_remote_question_holds_only_on_gold(self):
        """remote-docker 形卷面齐（image＋host＋accept_cmds）→ 只缺金标就只点名金标。"""
        row = self.semgate.evaluate(self.bank.question("probe/remote"), policy=self._law(),
                                    bridges=FakeBridges())
        self.assertEqual(row["action"], "hold", row)
        # 名字按考卷形制现读：remote-docker 形不缺 base_commit／fail_to_pass
        self.assertEqual(row["structure"]["missing"], ["gold_present"], row)
        self.assertEqual(row["structure"]["items"]["image"], "ok", row)
        self.assertEqual(row["structure"]["items"]["host"], "ok", row)

    def test_empty_statement_missing_via_question_object(self):
        q = self.bank.question("probe/complete")
        q.task_text = "   "
        row = self.semgate.evaluate(q, policy=self._law(), bridges=FakeBridges())
        self.assertEqual(row["structure"]["missing"], ["problem_statement"], row)

    def test_hold_row_records_reading_absence_not_fake_numbers(self):
        row = self.semgate.gate_one(self.bank, "probe/no-gold", policy=self._law(),
                                    bridges=FakeBridges())
        self.assertEqual(row["action"], "hold", row)
        for name in ("tower_link", "fill_shape"):
            face = row["semantic"][name]
            self.assertEqual(face.get("status"), "absent", (name, face))
            self.assertIn("hold", face.get("reason", ""), face)

    def test_run_real_refuses_on_hold(self):
        out = runnermod.run_real(self.bank, "probe/no-gold",
                                 provider="scripted-writer",
                                 gate_bridges=FakeBridges())
        self.assertEqual(out["status"], "gate_hold", out)
        self.assertIn("语义闸", out["reason"], out)
        self.assertIn("gold_present", out["reason"], out)
        score = (self.bench_root / "scorecard.ndjson")
        self.assertFalse(score.is_file(), "闸拒跑的单不落成绩行")
        rows = self._gate_rows()
        self.assertEqual(len(rows), 1, "拒跑也要把闸行如实落账")
        self.assertEqual(rows[0]["action"], "hold", rows)

    def test_dry_run_is_not_gated(self):
        """干跑档不经闸（bench-law §四：干跑输出逐字节不变——前置闸只挂真模型档）。"""
        buf = []
        code = climod.main(["--bank", str(self.bank_path), "run", "probe/cmd-venv"],
                           out=buf.append)
        self.assertEqual(code, 0, buf)
        self.assertIn("干跑档", buf[0])
        self.assertEqual(self._gate_rows(), [], "干跑档不落闸行")


# ══════════════════════════════════════════════════════════════════════
# ⑨ 批⑤·语义闸形制感知：结构清单按考卷自身形制取必查项
# ══════════════════════════════════════════════════════════════════════

class FormAwareStructure(GateBase):
    """形制感知的结构清单（批⑤）——判据全 mechanical，零任务知识。

    验收判据项：nodes_pass 查 fail_to_pass／command 查 accept_cmds（后者不查
    fail_to_pass——command 形本无验收节点）；基底项：local-venv 查 base_commit／
    remote-docker 查 image＋host（后者不查 base_commit——远端靶场无起点提交）；
    形制不在已知名单＝不猜（hold）——fail-closed 出口不松。

    缺件题在题对象层补（题库册装载即验拦得住缺参卷——缺件卷根本进不了册子）。
    """

    def _face(self, qid: str, **patch) -> dict:
        """取一题过闸（patch＝就地改卷面字段——题对象层补件，不污染册子）。"""
        q = self.bank.question(qid)
        if patch:
            q = dataclasses.replace(q, **patch)
        return self.semgate.evaluate(q, policy=self._law(), bridges=FakeBridges())

    def test_command_local_venv_passes(self):
        """command＋local-venv 齐 accept_cmds＋base_commit → 结构全 ok（放行）。"""
        row = self._face("probe/cmd-venv")
        self.assertEqual(row["structure"]["verdict"], "complete", row)
        self.assertEqual(row["structure"]["missing"], [], row)
        self.assertEqual(row["action"], "pass_through", row)
        self.assertEqual(row["structure"]["items"]["accept_cmds"], "ok", row)
        self.assertEqual(row["structure"]["items"]["base_commit"], "ok", row)

    def test_command_remote_docker_passes(self):
        """command＋remote-docker 齐 image＋host → 结构全 ok（放行）。"""
        row = self._face("probe/cmd-remote")
        self.assertEqual(row["structure"]["verdict"], "complete", row)
        self.assertEqual(row["structure"]["missing"], [], row)
        self.assertEqual(row["action"], "pass_through", row)
        self.assertEqual(row["structure"]["items"]["image"], "ok", row)
        self.assertEqual(row["structure"]["items"]["host"], "ok", row)

    def test_command_without_accept_cmds_holds(self):
        """command 卷缺 accept_cmds → 仍 hold（点名 accept_cmds——fail-closed 不松）。"""
        row = self._face("probe/cmd-venv", judge={"gate": "command"})
        self.assertEqual(row["action"], "hold", row)
        self.assertEqual(row["structure"]["missing"], ["accept_cmds"], row)

    def test_remote_docker_without_image_holds(self):
        """remote-docker 卷缺 image → 仍 hold（点名 image）。"""
        env = dict(self.bank.question("probe/cmd-remote").env)
        env.pop("image")
        row = self._face("probe/cmd-remote", env=env)
        self.assertEqual(row["action"], "hold", row)
        self.assertEqual(row["structure"]["missing"], ["image"], row)

    def test_remote_docker_without_host_holds(self):
        """remote-docker 卷缺 host → 仍 hold（点名 host）。"""
        env = dict(self.bank.question("probe/cmd-remote").env)
        env.pop("host")
        row = self._face("probe/cmd-remote", env=env)
        self.assertEqual(row["action"], "hold", row)
        self.assertEqual(row["structure"]["missing"], ["host"], row)

    def test_nodes_pass_without_fail_to_pass_holds(self):
        """nodes_pass 卷缺 fail_to_pass → 仍 hold（现状回归）。"""
        row = self._face("probe/complete",
                         judge={"gate": "nodes_pass", "fail_to_pass": []})
        self.assertEqual(row["action"], "hold", row)
        self.assertEqual(row["structure"]["missing"], ["fail_to_pass"], row)

    def test_unknown_form_holds(self):
        """未知环境形 → 仍 hold（不猜——点名 env.form）。"""
        env = dict(self.bank.question("probe/complete").env)
        env["form"] = "unknown-form"
        row = self._face("probe/complete", env=env)
        self.assertEqual(row["action"], "hold", row)
        self.assertEqual(row["structure"]["missing"], ["env.form"], row)

    def test_command_form_does_not_check_fail_to_pass(self):
        """command 形 fail_to_pass 不查（该形无验收节点——批⑤的「不查」钉住）。"""
        row = self._face("probe/cmd-venv",
                         judge={"gate": "command", "accept_cmds": ["pytest -q"],
                                "fail_to_pass": []})
        self.assertEqual(row["structure"]["verdict"], "complete", row)
        self.assertEqual(row["action"], "pass_through", row)
        self.assertNotIn("fail_to_pass", row["structure"]["items"], row)

    def test_remote_docker_form_does_not_check_base_commit(self):
        """remote-docker 形 base_commit 不查（该形无起点提交——批⑤的「不查」钉住）。"""
        row = self._face("probe/cmd-remote")
        self.assertNotIn("base_commit", row["structure"]["items"], row)
        self.assertEqual(row["structure"]["verdict"], "complete", row)

    def test_command_form_tower_reading_is_absent_not_crash(self):
        """command 形卷无验收节点→tower_link 无对可打（如实缺席，不冒充读数）。"""
        row = self._face("probe/cmd-venv")
        tower = row["semantic"]["tower_link"]
        self.assertEqual(tower["status"], "absent", tower)
        self.assertIn("无验收节点", tower.get("reason", ""), tower)
        self.assertNotIn("scores", tower, tower)
        self.assertEqual(row["semantic"]["fill_shape"]["status"], "ok", row)

    def test_old_v1_form_wording_is_gone(self):
        """旧文案作废：v1「只面向 nodes_pass 形／local-venv 形」的说法不许留在码里。"""
        src = (PATHS.get("runtime_bench") / "semantic_gate.py").read_text(encoding="utf-8")
        self.assertNotIn("本闸 v1 面向 nodes_pass 形", src)
        self.assertNotIn("本闸 v1 面向 local-venv 形", src)


# ══════════════════════════════════════════════════════════════════════
# ② 完备题→pass_through＋LLM 暂退标记＋两项读数在场（假读数注入）
# ══════════════════════════════════════════════════════════════════════

CALC_BUG = "def add(a, b):\n    return a - b   # BUG：这里应该是加法\n"
TEST_CALC = (
    "import unittest\n\nfrom calc import add\n\n\n"
    "class TestAdd(unittest.TestCase):\n"
    "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n"
    "    def test_add_negative(self):\n        self.assertEqual(add(-2, 3), 1)\n\n\n"
    "if __name__ == '__main__':\n    unittest.main()\n"
)


class PassThrough(GateBase):

    def _make_range(self, qid: str) -> Path:
        repo = self.bench_root / "ranges" / runnermod.slug(qid) / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "calc.py").write_text(CALC_BUG, encoding="utf-8")
        (repo / "tests" / "test_calc.py").parent.mkdir(parents=True, exist_ok=True)
        (repo / "tests" / "test_calc.py").write_text(TEST_CALC, encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=str(repo), check=True)
        subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True)
        subprocess.run(["git", "-c", "user.name=bench",
                        "-c", "user.email=bench@localhost",
                        "commit", "-qm", "probe"], cwd=str(repo), check=True)
        return repo

    def test_complete_passes_with_both_readings(self):
        policy = self._law()
        row = self.semgate.evaluate(self.bank.question("probe/complete"), policy=policy,
                                    bridges=FakeBridges())
        self.assertEqual(row["action"], "pass_through", row)
        self.assertTrue(row["llm_standdown"], "直通盖章必须带 LLM 暂退标记")
        self.assertEqual(row["structure"]["verdict"], "complete", row)
        tower = row["semantic"]["tower_link"]
        self.assertEqual(tower["status"], "ok", tower)
        self.assertEqual(tower["pairs"], 2, tower)          # 题面首段↔每个验收节点逐对
        self.assertEqual(tower["scores"], [0.5, 0.51], tower)
        self.assertEqual(tower["max"], 0.51, tower)
        self.assertEqual(tower["mean"], 0.505, tower)
        fill = row["semantic"]["fill_shape"]
        self.assertEqual(fill["status"], "ok", fill)
        self.assertEqual(fill["children"], 2, fill)
        self.assertEqual(fill["tau"], {"code": 0, "config": 0, "doc": 1, "test": 1}, fill)

    def test_gate_ledger_row_has_standdown_marker(self):
        self.semgate.gate_one(self.bank, "probe/complete", policy=self._law(),
                              bridges=FakeBridges())
        rows = self._gate_rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["action"], "pass_through", rows)
        self.assertIs(rows[0]["llm_standdown"], True, rows)
        self.assertEqual(rows[0]["id"], "probe/complete", rows)

    def test_gold_canary_never_enters_gate_context(self):
        row = self.semgate.gate_one(self.bank, "probe/complete", policy=self._law(),
                                    bridges=FakeBridges())
        self.assertNotIn(self.canary, json.dumps(row, ensure_ascii=False),
                         "金标内容绝不进闸上下文（只验在场）")

    def test_fill_prompt_is_real_breakdown_card(self):
        tower, fill = FakeTower(), FakeFill()
        self.semgate.evaluate(self.bank.question("probe/complete"), policy=self._law(),
                              bridges=FakeBridges(tower, fill))
        prompt = fill.prompts[0]
        self.assertTrue(prompt.startswith("[breakdown卡]"), prompt[:60])
        self.assertIn("根容器教学", prompt, "填卡 prompt 须真实流水线形（E2E 事故账 #4）")
        # 2026-11-25 裁定：法源册不再有 fill_max_tokens，闸也不向上限参数传值。
        self.assertNotIn("fill_max_tokens", self._law()["semantic"])
        head = tower.asked[0][0][0]
        self.assertIn("Fix the add function", head)
        self.assertLessEqual(len(head), self._law()["semantic"]["tower_head_chars"])

    def test_run_real_pass_lands_gate_row_and_score_row(self):
        self._make_range("probe/complete")
        out = runnermod.run_real(self.bank, "probe/complete", ctx=False,
                                 provider="scripted-writer",
                                 gate_bridges=FakeBridges())
        self.assertEqual(out["status"], "completed", out)
        gate_rows = self._gate_rows()
        score_rows = [json.loads(line) for line in
                      (self.bench_root / "scorecard.ndjson").read_text(
                          encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(gate_rows), 1, "过闸照旧跑批、闸行另落闸账")
        self.assertEqual(gate_rows[0]["action"], "pass_through", gate_rows)
        self.assertEqual(len(score_rows), 1, score_rows)


# ══════════════════════════════════════════════════════════════════════
# ③ 桥缺席→读数行如实记缺席原因、结构面照判、闸仍 pass_through、不冒充
# ══════════════════════════════════════════════════════════════════════

class BridgeAbsentFace(GateBase):

    def _absent_policy(self) -> dict:
        """缺席政策件：解释器缺省路径指向不存在的盘位（机器无关的缺席造法）。"""
        policy = dict(self._law())
        bridge = dict(policy["bridge"])
        bridge["tower_python_default"] = "/nonexistent/tower-python"
        bridge["fill_python_default"] = "/nonexistent/fill-python"
        policy["bridge"] = bridge
        return policy

    def test_absent_bridges_record_reasons_and_still_pass(self):
        for name in BRIDGE_ENVS:
            os.environ.pop(name, None)
            self.addCleanup(os.environ.pop, name, None)
        row = self.semgate.gate_one(self.bank, "probe/complete",
                                    policy=self._absent_policy())
        self.assertEqual(row["structure"]["verdict"], "complete", row)
        self.assertEqual(row["action"], "pass_through",
                         "桥缺席不阻塞结构面判定（v1 语义读数不卡线）")
        tower = row["semantic"]["tower_link"]
        fill = row["semantic"]["fill_shape"]
        self.assertEqual(tower.get("status"), "absent", tower)
        self.assertIn("判同塔不在场", tower.get("reason", ""), tower)
        self.assertEqual(fill.get("status"), "absent", fill)
        self.assertIn("端点未配置", fill.get("reason", ""), fill)
        # 不冒充：缺席读数里没有分数/子任务数这类伪读数键
        self.assertNotIn("scores", tower, tower)
        self.assertNotIn("children", fill, fill)

    def test_absent_reasons_use_chat_closed_set(self):
        from bench import local_bridges as bridges_mod
        # 模型资产入仓批（2026-11-14）扩值：缺席闭集照 chat 先例加「指纹不符」
        # （装载校验拒载——仓外绝对路径/缺件/指纹不符共用；施工图 exp-model-assets-SPEC）。
        self.assertEqual(bridges_mod.TOWER_ABSENT, ("判同塔不在场", "指纹不符"))
        self.assertEqual(set(bridges_mod.FILL_ABSENT),
                         {"端点未配置", "端点报错", "端点不可达", "响应不合形", "指纹不符"})

    def test_model_paths_resolve_env_over_keys_over_absent(self):
        from bench import local_bridges as bridges_mod
        cfg = self._law()["bridge"]
        keys_doc = {"chat-tower": {"files": {
            "tower_onnx": "/from/keys/onnx.onnx", "tower_tok": "/from/keys/vocab.txt"}}}
        got = bridges_mod.resolve_tower_files(cfg, {}, keys_doc)
        self.assertEqual(got, {"onnx": "/from/keys/onnx.onnx",
                               "vocab": "/from/keys/vocab.txt"})
        got = bridges_mod.resolve_tower_files(
            cfg, {"SIH_CHAT_TOWER_ONNX": "/from/env/onnx.onnx"}, keys_doc)
        self.assertEqual(got["onnx"], "/from/env/onnx.onnx", "env ＞接入件")
        self.assertEqual(got["vocab"], "/from/keys/vocab.txt", "没给 env 的键退接入件")
        self.assertEqual(bridges_mod.resolve_tower_files(cfg, {}, {}),
                         {"onnx": "", "vocab": ""}, "两级皆无＝缺席")
        wiring = bridges_mod.resolve_fill_wiring(
            cfg, {}, {"chat-fill": {"files": {"fill_wiring": "/from/keys/wiring"}}})
        self.assertEqual(wiring, "/from/keys/wiring")


# ══════════════════════════════════════════════════════════════════════
# ④ 零远端：假远端 transport 计数器→零调用断言＋闸体源码静态绊线
# ══════════════════════════════════════════════════════════════════════

class ZeroRemote(unittest.TestCase):

    def test_no_remote_transport_tokens_in_gate_sources(self):
        for path in GATE_SOURCES:
            src = path.read_text(encoding="utf-8")
            for token in REMOTE_TOKENS:
                self.assertNotIn(token, src, f"{path.name} 里有远端 transport 路径 {token!r}")

    def test_gate_makes_zero_socket_calls(self):
        from bench import semantic_gate as semgate
        calls = []

        class CountingSocket:
            def __init__(self, *a, **k):
                calls.append((a, k))

        tmp = Path(tempfile.mkdtemp(prefix="bench-gate-zero-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        gold = tmp / "gold"
        gold.mkdir()
        bank_path = _write_bank(tmp, [("probe/one", "nodes_pass", "local-venv",
                                       str(gold), "Fix the add bug in calc.py.")])
        bank = bankmod.load_bank(bank_path)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(tmp / "bench")   # 闸行不落真生成物目录
        self.addCleanup(lambda: os.environ.__setitem__("SIH_BENCH_ROOT", old)
                        if old is not None else os.environ.pop("SIH_BENCH_ROOT", None))
        with mock.patch.object(socket, "socket", CountingSocket):
            row = semgate.gate_one(bank, "probe/one", bridges=FakeBridges())
        self.assertEqual(row["action"], "pass_through", row)
        self.assertEqual(calls, [], "闸全程零远端调用（零 socket 实例化）")


# ══════════════════════════════════════════════════════════════════════
# ⑤ 全量 20 题过闸→闸账恰 20 行、重跑一题读数逐字节同
# ══════════════════════════════════════════════════════════════════════

class FullTwenty(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-gate-20-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / "bench"
        self.bench_root.mkdir(parents=True)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.bench_root)
        self.addCleanup(lambda: os.environ.__setitem__("SIH_BENCH_ROOT", old)
                        if old is not None else os.environ.pop("SIH_BENCH_ROOT", None))
        gold = self.tmp / "gold"
        gold.mkdir()
        questions = [(f"swe-lite/q{i:02d}", "nodes_pass", "local-venv", str(gold),
                      f"Fix bug #{i} in module m{i}: the function returns wrong values.\n\n"
                      f"The regression tests in tests/test_m{i}.py cover the cases.")
                     for i in range(1, 21)]
        self.bank_path = _write_bank(self.tmp, questions)
        self.bank = bankmod.load_bank(self.bank_path)

    def _rows(self) -> list[dict]:
        path = self.bench_root / "gate.ndjson"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()]

    def test_twenty_questions_gate_all_rows(self):
        from bench import semantic_gate as semgate
        summary = semgate.gate_all(self.bank, bridges=FakeBridges())
        self.assertEqual(summary["total"], 20, summary)
        rows = self._rows()
        self.assertEqual(len(rows), 20, "闸账恰 20 行")
        self.assertTrue(all(r["action"] == "pass_through" for r in rows), rows)
        self.assertTrue(all(r["llm_standdown"] is True for r in rows), rows)
        self.assertEqual(summary["by_action"]["pass_through"], 20, summary)

    def test_rerun_one_question_readings_byte_identical(self):
        from bench import semantic_gate as semgate
        semgate.gate_all(self.bank, bridges=FakeBridges())
        first = self._rows()[0]
        row = semgate.gate_one(self.bank, first["id"], bridges=FakeBridges())
        rows = self._rows()
        self.assertEqual(len(rows), 21, "append-only：重跑追加不覆盖")
        again = rows[-1]
        self.assertEqual(json.dumps(again["semantic"], sort_keys=True),
                         json.dumps(first["semantic"], sort_keys=True),
                         "重跑一题读数逐字节同（本地模型确定性口径；ts 是行里唯一的新鲜面，不进比对）")
        self.assertEqual(again["structure"], first["structure"])
        self.assertEqual(again["action"], first["action"])


# ══════════════════════════════════════════════════════════════════════
# ⑥ 政策件缺段／越闭集→闸拒载 fail-closed
# ══════════════════════════════════════════════════════════════════════

class PolicyFailClosed(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-gate-law-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.base = LAW_PATH.read_text(encoding="utf-8")

    def _broken(self, old: str, new: str) -> Path:
        assert old in self.base, f"真法源件里没有锚点 {old!r}"
        path = self.tmp / "semantic-gate.toml"
        path.write_text(self.base.replace(old, new), encoding="utf-8")
        return path

    def _refuse(self, path: Path) -> str:
        from bench import semantic_gate as semgate
        with self.assertRaises(semgate.GatePolicyError) as ctx:
            semgate.load_policy(path)
        return str(ctx.exception)

    def test_missing_law_file_refuses(self):
        from bench import semantic_gate as semgate
        with self.assertRaises(semgate.GatePolicyError):
            semgate.load_policy(self.tmp / "absent.toml")

    def test_missing_structure_section_refuses(self):
        path = self._broken("[structure]", "[structure-x]")
        self.assertIn("structure", self._refuse(path))

    def test_unknown_structure_item_refuses(self):
        path = self._broken('"base_commit", "gold_present"]',
                            '"base_commit", "bogus_item"]')
        self.assertIn("越闭集", self._refuse(path))

    def test_unknown_reading_refuses(self):
        path = self._broken('readings = ["tower_link", "fill_shape"]',
                            'readings = ["tower_link", "bogus_reading"]')
        self.assertIn("越闭集", self._refuse(path))

    def test_actions_missing_hold_refuses(self):
        path = self._broken('names = ["pass_through", "hold"]',
                            'names = ["pass_through"]')
        self.assertIn("hold", self._refuse(path))

    def test_unknown_mode_refuses(self):
        path = self._broken('mode = "observe"', 'mode = "enforce"')
        self.assertIn("mode", self._refuse(path))

    def test_missing_thresholds_placeholder_refuses(self):
        path = self._broken("[semantic.thresholds]", "[semantic.thresholds-x]")
        self.assertIn("thresholds", self._refuse(path))


# ══════════════════════════════════════════════════════════════════════
# ⑦ CLI 面：sih bench gate——人面读数＋末行 JSON（tool=bench）
# ══════════════════════════════════════════════════════════════════════

class GateCli(GateBase):

    def test_cli_gate_pass_with_json_tail(self):
        from bench import semantic_gate as semgate
        with mock.patch.object(semgate, "default_bridges", return_value=FakeBridges()):
            buf = []
            code = climod.main(["--bank", str(self.bank_path), "gate",
                                "probe/complete"], out=buf.append)
        text = "\n".join(buf)
        self.assertEqual(code, 0, text)
        self.assertIn("pass_through", text)
        self.assertIn("tower_link", text)
        self.assertIn("fill_shape", text)
        tail = json.loads(buf[-1])
        self.assertEqual(tail["tool"], "bench", tail)
        self.assertEqual(tail["detail"]["action"], "pass_through", tail)

    def test_cli_gate_hold_names_missing_and_exits_one(self):
        from bench import semantic_gate as semgate
        with mock.patch.object(semgate, "default_bridges", return_value=FakeBridges()):
            buf = []
            code = climod.main(["--bank", str(self.bank_path), "gate",
                                "probe/no-gold"], out=buf.append)
        text = "\n".join(buf)
        self.assertEqual(code, 1, text)
        self.assertIn("hold", text)
        self.assertIn("gold_present", text, "点名缺哪项")
        tail = json.loads(buf[-1])
        self.assertEqual(tail["tool"], "bench", tail)
        self.assertEqual(tail["detail"]["action"], "hold", tail)

    def test_cli_gate_registered_in_parser(self):
        parser = climod.build_parser()
        names = set()
        for action in parser._actions:
            if getattr(action, "choices", None):
                names.update(action.choices or {})
        self.assertIn("gate", names)

    def test_cli_registry_mentions_gate(self):
        reg = (PATHS.get("core_law") / "cli-registry.toml").read_text(encoding="utf-8")
        self.assertIn('name = "bench"', reg)
        self.assertIn("gate", reg, "注册表 bench 行须提 gate 子命令（裁定口径）")


# ══════════════════════════════════════════════════════════════════════
# ⑧ 校准开关接闸（立线批前的捎带件）：旧名拒载／翻旗未接线拒载／没翻旗照旧
# ══════════════════════════════════════════════════════════════════════

class CalibrationSwitchWiring(unittest.TestCase):
    """⑧ [semantic.thresholds] 校准开关：旧名根除、翻旗未接线拒载、没翻旗照旧。

    纪律：段内出现旧名 calibrated＝拒载（防新旧并存）；新名 bench_calibrated 翻旗
    而本闸仍不消费阈值（mode 在只出读数的一档）＝拒载——翻旗未接线不许静默；
    没翻旗（false／键缺）＝现行行为逐字节不变。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-gate-calib-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.base = LAW_PATH.read_text(encoding="utf-8")

    def _split(self, text: str) -> tuple[str, str, str]:
        """切出「[chat.thresholds] 段之前／段头／之后」三段。

        按**段头行**切（不许按正文里提到段名的注释切——法源件的注释里也写着
        段名，按字面切会把 [semantic.thresholds] 的键切到后半段去）。
        改校准键名只许动 bench 腿那一处——[chat.thresholds] 的同名键同名异义，
        不在本批范围（不许连坐）。
        """
        match = re.search(r"^\[chat\.thresholds\].*$", text, flags=re.M)
        if not match:
            return text, "", ""
        cut = match.end()
        if cut < len(text) and text[cut] == "\n":
            cut += 1
        return text[:match.start()], text[match.start():cut], text[cut:]

    def _write(self, head: str, sep: str, tail: str) -> Path:
        path = self.tmp / "semantic-gate.toml"
        path.write_text(head + sep + tail, encoding="utf-8")
        return path

    def _refuse(self, path: Path) -> str:
        from bench import semantic_gate as semgate
        with self.assertRaises(semgate.GatePolicyError) as ctx:
            semgate.load_policy(path)
        return str(ctx.exception)

    def test_old_key_name_in_semantic_thresholds_refuses(self):
        """旧名 calibrated 出现在 [semantic.thresholds] 段＝拒载（防新旧并存）。"""
        head, sep, tail = self._split(self.base)
        head = re.sub(r"^(bench_)?calibrated\s*=.*$", "calibrated = false", head,
                      count=1, flags=re.M)
        msg = self._refuse(self._write(head, sep, tail))
        self.assertIn("calibrated", msg)

    def test_flag_true_without_wired_threshold_refuses(self):
        """翻旗而本闸不消费阈值＝拒载（翻旗未接线不许静默）。"""
        head, sep, tail = self._split(self.base)
        head = re.sub(r"^(bench_)?calibrated\s*=.*$", "bench_calibrated = true", head,
                      count=1, flags=re.M)
        msg = self._refuse(self._write(head, sep, tail))
        self.assertIn("翻旗", msg)
        self.assertIn("observe", msg)

    def test_missing_flag_loads_exactly_like_false(self):
        """没翻旗（键缺）＝现行行为逐字节不变（与 false 那份逐字同）。"""
        from bench import semantic_gate as semgate
        head, sep, tail = self._split(self.base)
        head = re.sub(r"^(bench_)?calibrated\s*=.*\n", "", head, count=1, flags=re.M)
        without = semgate.load_policy(self._write(head, sep, tail))
        false_flag = semgate.load_policy(LAW_PATH)
        self.assertEqual(without, false_flag)

    def test_false_flag_keeps_pass_through_closure(self):
        """没翻旗（false）＝闸照旧直通：出路闭集与读数模式一字不动。"""
        from bench import semantic_gate as semgate
        policy = semgate.load_policy(LAW_PATH)
        self.assertEqual(policy["action"]["names"], list(semgate.KNOWN_ACTIONS))
        self.assertEqual(policy["semantic"]["mode"], semgate.KNOWN_MODES[0])


if __name__ == "__main__":
    unittest.main()



class GoldEmbeddedTextPresent(GateBase):
    """批⑪（2026-11-19）：swebench-verified 形考卷金标＝[material].gold_patch
    内嵌全文（转换器逐字进卷）——在场判据按形制感知：非空全文即 ok；
    空白全文仍 hold（不猜）。真卷实证：astropy-12907 曾被路径判据误杀。"""

    def _face_gold(self, gold_patch):
        q = self.bank.question("probe/cmd-remote")
        q = dataclasses.replace(q, judge={"gate": "nodes_pass", "fail_to_pass": ["t::a"]},
                                material={"gold_patch": gold_patch})
        return self.semgate.evaluate(q, policy=self._law(), bridges=FakeBridges())

    def test_embedded_gold_ok(self):
        """非空金标全文 → gold_present=ok（形制感知——真基准卷形）。"""
        row = self._face_gold("diff --git a/x b/x\n+ok\n")
        self.assertEqual(row["structure"]["items"]["gold_present"], "ok", row)

    def test_blank_gold_still_holds(self):
        """空白金标 → 仍 hold（不猜——非空才算在场）。"""
        row = self._face_gold("   ")
        self.assertEqual(row["action"], "hold", row)
        self.assertIn("gold_present", row["structure"]["missing"], row)
