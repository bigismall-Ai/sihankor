"""轮次预算冗余收口批（2026-11-14，用户裁定：预算先给冗余、但必须有收口收敛、
不许无限跑）。

病根＝live4 白卷验尸：预算给够以后没人收口——调查一路磨到底、零交付收场。
修法四件（判据住数据件，代码只求值）：

一 冗余：写手调查步的轮数上限 10→30（**该数字已于 2026-11-25 批㉞撤除**：
   用户裁定「内层过程限制全撤」——轮数上限归 0＝不设；防故障归引擎侧探活）。
   落点＝能力面工牌
   `runtime/agents/capabilities.toml` 的 `[capability.writer].max_turns`
   （兼容别名 `agents.toml` 同批同值；Go 臂 agents.go.toml 是另一张牌、另一轮数，
   不在本批改动面）。
二 收敛提醒：步内预算已用 ≥2/3 且本步尚无提案产物 → 恰投一次
   「预算已过三分之二，开始收敛：给出你的最佳修复方案」。
三 停滞检测：连续 3 轮无新证据（新文件读取或新搜索模式，按账本现算）→ 恰投
   一次「调查似在打转：总结已知发现，给出方案或说明障碍」。
四 硬底不动：AGT-07 与既有护栏零改动。

三档数字（30／2/3／3 轮）全住能力面工牌，并标「未校准 v1：live4 白卷验尸＋
用户冗余裁定」。两道提醒各自独立：谁先满足谁投，都满足各投一次不互斥。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.engine import DEFAULT_CAPABILITIES, Engine  # noqa: E402
from sihruntime.policy import (PolicyError, load_agents,  # noqa: E402
                               load_capability_set, parse_ratio)
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 生产面能力面件（权威）与兼容别名（两处同批同值）。
REAL_CAPS = DEFAULT_CAPABILITIES
REAL_ALIAS = RUNTIME / "agents" / "agents.toml"
REAL_PLAN = RUNTIME / "agents" / "plan.toml"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=Path(cwd), capture_output=True,
                          text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


# ---------------------------------------------------------------------------
# 一（配置面）：三档数字住能力面工牌，加载即验
# ---------------------------------------------------------------------------
class BudgetPlate(unittest.TestCase):
    """判据住数据件：30／2/3／3 轮全在能力面工牌上，且都标未校准 v1。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_turn_cap_is_zero(self):
        """调查步轮数上限归 0＝不设（现值从能力面工牌读，不从别处）。

        【批㉞（2026-11-25 用户裁定：内层过程限制全撤）】原 30 撤除——本断言改钉
        裁定后的事实（0＝不设轮数上限），不是放松断言（原值留档见
        experiments/rigs/PENDING-inner-limits.md）。
        """
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        self.assertEqual(caps["writer"]["max_turns"], 0)

    def test_thresholds_live_in_plate(self):
        """收敛比例与停滞轮数也住工牌（代码零私设数字）。"""
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        self.assertEqual(caps["writer"]["investigation_converge_ratio"], "2/3")
        self.assertEqual(caps["writer"]["investigation_stall_rounds"], 3)

    def test_builder_plate_declares_stall(self):
        """施工步 widening：builder 工牌声明停滞轮数（声明即盯，2026-11-17）。"""
        caps, _notice = load_capability_set(REAL_CAPS.parent)
        self.assertEqual(caps["builder"]["investigation_stall_rounds"], 3)
        alias = load_agents(REAL_ALIAS)
        self.assertEqual(alias["builder"]["investigation_stall_rounds"], 3)

    def test_alias_plate_same_batch_same_value(self):
        """兼容别名 agents.toml 与权威件同批同值（不漂）。"""
        caps = load_agents(REAL_ALIAS)
        self.assertEqual(caps["writer"]["max_turns"], 0)
        self.assertEqual(caps["writer"]["investigation_converge_ratio"], "2/3")
        self.assertEqual(caps["writer"]["investigation_stall_rounds"], 3)

    def test_uncalibrated_note_present(self):
        """三档数字标未校准 v1（live4 白卷验尸＋用户冗余裁定）。"""
        for path in (REAL_CAPS, REAL_ALIAS):
            text = path.read_text(encoding="utf-8")
            self.assertIn("未校准 v1", text, f"{path.name} 缺未校准注记")
            self.assertIn("live4", text, f"{path.name} 缺 live4 验尸出处")
            self.assertIn("冗余", text, f"{path.name} 缺用户冗余裁定出处")

    def test_engine_reads_zero_from_plate(self):
        """引擎现读工牌：writer.max_turns 读出来就是 0＝不设（不是代码里的默认）。

        【批㉞】原 30 撤除——改钉裁定后的事实。
        """
        engine = Engine(Path(self.tmp) / "run")
        self.assertEqual(engine.agents["writer"]["max_turns"], 0)
        self.assertEqual(engine.agents["writer"]["investigation_converge_ratio"], "2/3")
        self.assertEqual(engine.agents["writer"]["investigation_stall_rounds"], 3)

    # ---- 加载即验（失败关闭）----
    def _load(self, extra: str):
        path = self.tmp / "agents.toml"
        path.write_text(
            '[agent.writer]\ncharter = "夹具。"\nprovider = "scripted-writer"\n'
            'model = "demo"\ntools = ["read_file"]\n'
            'budget = { calls = 10, tokens = 1000, context_tokens = 1000 }\n'
            'max_turns = 10\n' + extra, encoding="utf-8")
        return load_agents(path)

    def test_ratio_shape_rejected(self):
        """比例必须是正整数/正整数的分数串——坏形即拒载。"""
        for bad in ('"2"', '"0/3"', '"2/0"', '"x/y"', '2'):
            with self.assertRaises(PolicyError, msg=f"坏比例未被拒：{bad}"):
                self._load(f'investigation_converge_ratio = {bad}\n')

    def test_stall_rounds_rejected(self):
        """停滞轮数必须是正整数——坏形即拒载。"""
        for bad in ("0", "-1", '"3"', "true"):
            with self.assertRaises(PolicyError, msg=f"坏轮数未被拒：{bad}"):
                self._load(f'investigation_stall_rounds = {bad}\n')

    def test_absent_means_off(self):
        """缺键＝不投（失败关闭，不猜默认值）。"""
        caps = self._load("")
        self.assertNotIn("investigation_converge_ratio", caps["writer"])
        self.assertNotIn("investigation_stall_rounds", caps["writer"])

    def test_parse_ratio(self):
        self.assertEqual(parse_ratio("2/3"), (2, 3))
        self.assertIsNone(parse_ratio("2/0"))
        self.assertIsNone(parse_ratio("2"))


# ---------------------------------------------------------------------------
# 二／三（判据面）：两道提醒的触发条件
# ---------------------------------------------------------------------------
class _BudgetFixture(unittest.TestCase):
    """账本夹具：只摆事件、不跑模型（照 live3 催交提醒夹具同款做法）。"""

    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        os.environ.pop("SIH_PLAN", None)
        os.environ.pop("SIH_TEST_SELECTOR", None)
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.eng = Engine(self.tmp / "run", demo_src=self.repo)
        sdir = self.eng.sessions_dir / "live4-1"
        sdir.mkdir(parents=True, exist_ok=True)
        self.sess = self.eng.session(sdir.name)
        self.sess.work.mkdir(parents=True, exist_ok=True)
        self.sess.ledger.append("session.opened", {
            "task": "live4 夹具", "plan": "fix_bug", "arm": "D",
            "ctx_schema": "none", "base_commit": "0" * 40,
            "branch": "sih/live4",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 摆账 ----
    def _writer(self) -> dict:
        return self.eng.agents["writer"]

    def _step(self, sid: str = "investigate") -> dict:
        return {"id": sid, "agent": "writer", "capability": "writer", "needs": []}

    def _search(self, turn: int, pattern: str, step: str = "investigate") -> None:
        """一次 search 调用（入参在物件库，账上只留引用——与网关同形）。"""
        ref = self.sess.artifacts.put({"pattern": pattern, "glob": "*.py"})
        self.sess.ledger.append("tool.invoked", {
            "actor": "writer", "tool": "search", "args_ref": ref,
            "args_hash": "0" * 16, "turn": turn, "step": step,
        })

    def _read(self, turn: int, path: str, step: str = "investigate") -> None:
        """一次文件读取（读账 evidence.read——与运行时同形）。"""
        self.sess.ledger.append("evidence.read", {
            "actor": "writer", "step": step, "turn": turn,
            "tool": "read_file", "path": path,
        })

    def _propose(self, turn: int) -> None:
        """提过补丁（账上 tool.invoked 里的 propose_patch）。"""
        ref = self.sess.artifacts.put({"path": "base.txt"})
        self.sess.ledger.append("tool.invoked", {
            "actor": "writer", "tool": "propose_patch", "args_ref": ref,
            "args_hash": "1" * 16, "turn": turn, "step": "investigate",
        })

    def _written(self, turn: int, path: str, step: str = "investigate") -> None:
        """一次写盘调用（edit_file——与运行时同形：args_ref 在物件库）。"""
        ref = self.sess.artifacts.put({"path": path})
        self.sess.ledger.append("tool.invoked", {
            "actor": "writer", "tool": "edit_file", "args_ref": ref,
            "args_hash": "2" * 16, "turn": turn, "step": step,
        })

    def _delivered(self, mark: str, turn: int = 1) -> None:
        """提醒已随某轮请求发出（model.requested 带投递标记）。"""
        self.sess.ledger.append("model.requested", {
            "actor": "writer", "turn": turn, "ctx_hash": "0" * 16,
            "input_tokens": 1, "token_source": "estimate",
            "estimate_tokens": 1, mark: True,
        })

    # ---- 求值 ----
    def _converge(self, turn: int, budget: int = 30, agent: dict | None = None,
                  step: dict | None = None):
        return self.eng._converge_notice(self.sess, agent or self._writer(),
                                         step or self._step(), turn, budget)

    def _stall(self, turn: int, agent: dict | None = None,
               step: dict | None = None):
        return self.eng._stall_notice(self.sess, agent or self._writer(),
                                      step or self._step(), turn)


class ConvergeNotice(_BudgetFixture):
    """收敛提醒：步内预算已用 ≥2/3 且尚无提案 → 恰投一次。"""

    def test_fires_at_two_thirds(self):
        """30 轮预算：第 20 轮起（20/30 = 2/3）投——19 轮不投。"""
        self.assertIsNone(self._converge(18))
        text = self._converge(19)
        self.assertIsNotNone(text)
        self.assertIn("预算已过三分之二", text)
        self.assertIn("开始收敛", text)
        self.assertIn("给出你的最佳修复方案", text)

    def test_uses_effective_budget(self):
        """阈值按**本步实际预算**算（max_turns_override=150 → 第 100 轮起）。"""
        self.assertIsNone(self._converge(98, budget=150))
        self.assertIsNotNone(self._converge(99, budget=150))

    def test_no_proposal_no_fire(self):
        """预算内提了方案 → 不投（负例型一：两提醒都不投）。"""
        self._propose(2)
        self.assertIsNone(self._converge(19))
        self.assertIsNone(self._converge(29))

    def test_delivered_exactly_once(self):
        """恰投一次：账上出现带标记的 model.requested 后不再投。"""
        self.assertIsNotNone(self._converge(19))
        self._delivered("converge_nudge", turn=19)
        self.assertIsNone(self._converge(20))
        self.assertIsNone(self._converge(29))

    def test_not_investigate_step(self):
        """不是调查步 → 不投（别的步不催它交方案）。"""
        self.assertIsNone(self._converge(19, step=self._step("verify")))

    def test_without_ratio_no_fire(self):
        """工牌没声明收敛比例 → 不投（失败关闭，不猜默认）。"""
        agent = dict(self._writer())
        agent.pop("investigation_converge_ratio", None)
        self.assertIsNone(self._converge(19, agent=agent))


class StallNotice(_BudgetFixture):
    """停滞提醒：连续 3 轮无新证据 → 恰投一次。"""

    def test_fires_after_three_rounds_without_new_evidence(self):
        """同一个搜索连着重复 → 第 2/3/4 轮都没新证据 → 第 5 轮起投。"""
        for turn in (0, 1, 2, 3):
            self._search(turn, "add")
        self.assertIsNone(self._stall(1))
        self.assertIsNone(self._stall(2))
        self.assertIsNone(self._stall(3))
        text = self._stall(4)
        self.assertIsNotNone(text)
        self.assertIn("调查似在打转", text)
        self.assertIn("总结已知发现", text)
        self.assertIn("给出方案或说明障碍", text)

    def test_new_file_read_counts_as_evidence(self):
        """每轮都读了新文件 → 不是打转 → 不投。"""
        for turn in (0, 1, 2, 3):
            self._read(turn, f"f{turn}.py")
        self.assertIsNone(self._stall(4))

    def test_new_search_pattern_counts_as_evidence(self):
        """每轮换新搜索模式 → 不是打转 → 不投。"""
        for turn in (0, 1, 2, 3):
            self._search(turn, f"pat{turn}")
        self.assertIsNone(self._stall(4))

    def test_repeat_read_same_file_is_not_new(self):
        """重复读同一个文件不算新证据（读账现算）。"""
        for turn in (0, 1, 2, 3):
            self._read(turn, "same.py")
        self.assertIsNotNone(self._stall(4))

    def test_no_proposal_no_fire(self):
        """预算内提了方案 → 不投（负例型一：两提醒都不投）。"""
        self._propose(1)
        for turn in (0, 1, 2, 3):
            self._search(turn, "add")
        self.assertIsNone(self._stall(4))

    def test_delivered_exactly_once(self):
        """恰投一次：账上出现带标记的 model.requested 后不再投。"""
        for turn in (0, 1, 2, 3):
            self._search(turn, "add")
        self.assertIsNotNone(self._stall(4))
        self._delivered("stall_nudge", turn=4)
        self.assertIsNone(self._stall(5))
        self.assertIsNone(self._stall(9))

    def test_build_step_with_declaration_fires(self):
        """施工步（工牌声明了停滞轮数）照样盯——施工步 widening 2026-11-17。

        mr4 十连读／mr9 十三连读同一文件的冻笔都发生在施工步，原触发域
        （焊死调查步）够不着，两局各烧穿 60 万 token 零产出。
        """
        for turn in (0, 1, 2, 3):
            self._search(turn, "add", step="build")
        text = self._stall(4, step=self._step("build"))
        self.assertIsNotNone(text)
        self.assertIn("施工似在打转", text)
        self.assertIn("先落一笔", text)

    def test_build_step_without_declaration_no_fire(self):
        """施工步但工牌没声明 → 不投（声明即盯，不声明不盯——失败关闭）。"""
        for turn in (0, 1, 2, 3):
            self._search(turn, "add", step="build")
        agent = dict(self._writer())
        agent.pop("investigation_stall_rounds", None)
        self.assertIsNone(self._stall(4, agent=agent, step=self._step("build")))

    def test_without_rounds_no_fire(self):
        """工牌没声明停滞轮数 → 不投（失败关闭，不猜默认）。"""
        for turn in (0, 1, 2, 3):
            self._search(turn, "add")
        agent = dict(self._writer())
        agent.pop("investigation_stall_rounds", None)
        self.assertIsNone(self._stall(4, agent=agent))


class StallSuggestion(_BudgetFixture):
    """具体下一步（P1，2026-11-18）——建议落笔目标＝账本现算的「读而未写最热
    文件」：纯函数零任务知识（防过拟合的结构保证），考题用罐头账本钉行为。"""

    def test_pure_top_unwritten(self):
        """纯函数：读面＋写面 → 读而未写的最热文件。"""
        from sihruntime.engine import suggest_write_target
        self.assertEqual(suggest_write_target({"a": 2, "b": 5}, {"a"}), ("b", 5))

    def test_pure_all_written_none(self):
        """全写过 → None（无建议也是确定性的）。"""
        from sihruntime.engine import suggest_write_target
        self.assertIsNone(suggest_write_target({"a": 3}, {"a"}))

    def test_pure_tie_deterministic(self):
        """次数相同取字典序最小者（同输入同输出，重放可验）。"""
        from sihruntime.engine import suggest_write_target
        self.assertEqual(suggest_write_target({"b": 2, "a": 2}, set()), ("a", 2))

    def test_build_stall_carries_suggestion(self):
        """施工步停滞提醒带具体落笔目标（mr9 的解药：读了十三遍没写一个字的
        文件，被账本现算点名）。同一文件读四遍——只有第 0 轮算新证据，第 1-3
        轮全无新证据 → 第 4 轮起停滞成立，建议器点名该文件。"""
        for turn in range(4):
            self._read(turn, "target.py", step="build")
        text = self._stall(4, step=self._step("build"))
        self.assertIsNotNone(text)
        self.assertIn("【建议落笔目标】target.py", text)
        self.assertIn("已读它 4 次", text)

    def test_written_files_not_suggested(self):
        """读过的都写过 → 建议消失（提醒照投，但不点名文件）。"""
        for turn in range(4):
            self._read(turn, "target.py", step="build")
            self._written(turn, "target.py", step="build")
        text = self._stall(4, step=self._step("build"))
        self.assertIsNotNone(text)
        self.assertNotIn("【建议落笔目标】", text)


class TestStarveNotice(_BudgetFixture):
    """写饥饿触发域（2026-11-18 第六场实证：全 20 会话停滞零发声——冻结工人
    的形态是「不停读新文件＋零落笔」，停滞检测永远够不着）。"""

    def _starve(self, turn: int, agent=None, step=None):
        return self.eng._write_starve_notice(self.sess, agent or self._writer(),
                                             step or self._step(), turn)

    def test_fires_on_read_only_build_with_suggestion(self):
        """施工步每轮读新文件、零写盘 → 写饥饿提醒点名读而未写最热文件。"""
        for turn in range(3):
            self._read(turn, f"f{turn}.py", step="build")
        text = self._starve(3, step=self._step("build"))
        self.assertIsNotNone(text)
        self.assertIn("【写饥饿】", text)
        self.assertIn("建议落笔目标：f0.py", text)

    def test_not_fires_when_writes_flow(self):
        """窗口内有写盘 → 不是写饥饿（不投）。"""
        for turn in range(3):
            self._read(turn, f"f{turn}.py", step="build")
            self._written(turn, f"f{turn}.py", step="build")
        self.assertIsNone(self._starve(3, step=self._step("build")))

    def test_skips_investigate_step(self):
        """调查步不再一刀切豁免，但窗口放宽三倍——窗口未满仍不投。

        实证出处：sphinx-8474 会话 sd8139614e4——调查步 17 轮纯读纯搜零落笔
        零提案，写饥饿提醒因「①非调查步」一刀切豁免全程未发声。修法（写饥饿
        家族批③）：调查步改按三倍窗口触发（窗口＝停滞轮数 × 3），窗口未满
        不投；投递标记另立一枚，与非调查步那枚互不占额。
        """
        for turn in range(3):
            self._read(turn, f"f{turn}.py")
        self.assertIsNone(self._starve(3))
        self.assertIsNone(self._starve(8))

    def test_window_gap_no_fire(self):
        """窗口内有轮子没在读 → 不算写饥饿（判据④）。"""
        self._read(0, "f0.py", step="build")
        self._read(1, "f1.py", step="build")
        # 第 2 轮什么都没干 → 窗口破
        self.assertIsNone(self._starve(3, step=self._step("build")))

    def test_once_per_session(self):
        """恰投一次：标记落账后不再投。"""
        for turn in range(3):
            self._read(turn, f"f{turn}.py", step="build")
        self.assertIsNotNone(self._starve(3, step=self._step("build")))
        self._delivered("write_starve_nudge", turn=3)
        self.assertIsNone(self._starve(4, step=self._step("build")))


class StarveInvestigateWindow(_BudgetFixture):
    """写饥饿调查步收窄批（写饥饿家族批③，2026-11-18）——调查步不再一刀切豁免。

    实证出处：sphinx-8474 会话 sd8139614e4——调查步 17 轮纯读纯搜零落笔零提案，
    写饥饿提醒因「①非调查步」一刀切豁免全程未发声（一刀切豁免＝提醒永远够不
    着它）。修法：调查步改按**三倍窗口**触发（窗口＝停滞轮数 × 3——调查步本
    职是读，给三倍耐心）；其余判据一项不减（每轮新证据／零写盘／无提案／
    建议器有目标）；投递标记另立一枚（`write_starve_nudge:investigate`），与
    非调查步那枚（`write_starve_nudge`）互不占额、各恰一次。
    """

    def _starve(self, turn: int, agent=None, step=None):
        return self.eng._write_starve_notice(self.sess, agent or self._writer(),
                                             step or self._step(), turn)

    def test_investigate_mark_is_suffixed(self):
        """调查步的投递标记带 `:investigate` 后缀（非调查步那枚一字不动）。"""
        self.assertEqual(self.eng._starve_mark(self._step("investigate")),
                         "write_starve_nudge:investigate")
        self.assertEqual(self.eng._starve_mark(self._step("build")),
                         "write_starve_nudge")

    def test_not_investigate_step(self):
        """调查步按新语义（写饥饿家族批③）：三倍窗口到点就投，不再豁免。

        实证出处：sphinx-8474 会话 sd8139614e4——17 轮调查步冻笔（纯读纯搜零
        落笔零提案），提醒因「①非调查步」一刀切豁免全程零发声；修法＝宽窗口
        （停滞轮数 3 × 3 ＝ 9）到点照投。
        """
        for turn in range(9):
            self._read(turn, f"f{turn}.py")
        text = self._starve(9)
        self.assertIsNotNone(text, "调查步到点须投写饥饿提醒")
        self.assertIn("【写饥饿】", text)
        self.assertIn("连续 9 轮", text)      # 轮数如实报宽窗口值

    def test_investigate_window_not_full_no_fire(self):
        """②调查步窗口未满不投（读满三轮＝老窗口，仍不够三倍窗口）。"""
        for turn in range(3):
            self._read(turn, f"f{turn}.py")
        self.assertIsNone(self._starve(3))
        self.assertIsNone(self._starve(8))

    def test_investigate_no_fire_when_proposal_made(self):
        """③调查步有提案不投（判据照旧：提了方案＝已出活，不再催）。"""
        for turn in range(9):
            self._read(turn, f"f{turn}.py")
        self._propose(8)
        self.assertIsNone(self._starve(9))

    def test_investigate_and_build_marks_do_not_consume_each_other(self):
        """④两标记互不占额：先后各投一次，谁也不吃掉对方那一次。"""
        for turn in range(10):
            self._read(turn, f"f{turn}.py", step="investigate")
        for turn in (0, 1, 2, 7, 8, 9):
            self._read(turn, f"g{turn}.py", step="build")
        # 施工步先投（窗口＝停滞轮数 3），投完占掉自己那枚
        self.assertIsNotNone(self._starve(3, step=self._step("build")))
        self._delivered("write_starve_nudge", turn=3)
        # 调查步到点照样投（另一枚标记，不被施工步占额）
        self.assertIsNotNone(self._starve(9, step=self._step("investigate")))
        self._delivered("write_starve_nudge:investigate", turn=9)
        # 两步各投过一次 → 各自不再投
        self.assertIsNone(self._starve(10, step=self._step("investigate")))
        self.assertIsNone(self._starve(10, step=self._step("build")))


class StarveInvestigateBatch3(_BudgetFixture):
    """写饥饿调查步收窄批③（工单版，2026-11-18）——调查步不再一刀切豁免。

    实证出处：sphinx-8474 会话 sd8139614e4——调查步 17 轮纯读纯搜零落笔零提案，
    写饥饿提醒因「①非调查步」一刀切豁免全程未发声（一刀切豁免＝提醒永远够不
    着它）。修法：调查步改按**三倍窗口**触发（窗口＝停滞轮数 × 3——调查步本
    职是读，给三倍耐心）；其余判据一项不减（每轮新证据／零写盘／无提案／
    建议器有目标）；投递标记另立一枚（`write_starve_nudge:investigate`），与
    非调查步那枚（`write_starve_nudge`）互不占额、各恰一次。
    """

    def _starve(self, turn: int, agent=None, step=None):
        return self.eng._write_starve_notice(self.sess, agent or self._writer(),
                                             step or self._step(), turn)

    @staticmethod
    def _notices(calls: list[dict], needle: str) -> list[int]:
        return [call["turn"] for call in calls
                if any(needle in n for n in call["notices"])]

    def test_investigate_window_fires_at_triple(self):
        """①调查步窗口到点就投（停滞轮数 3 × 3 ＝ 9），轮数如实报宽窗口值。"""
        for turn in range(9):
            self._read(turn, f"f{turn}.py")
        self.assertIsNone(self._starve(8))          # 窗口未满 → 不投
        text = self._starve(9)                      # 窗口到点 → 投
        self.assertIsNotNone(text, "调查步到点须投写饥饿提醒")
        self.assertIn("【写饥饿】", text)
        self.assertIn("连续 9 轮", text)
        self.assertIn("建议落笔目标：f0.py", text)

    def test_investigate_window_not_full_no_fire(self):
        """②调查步窗口未满不投（三倍耐心：第 8 轮仍不投）。"""
        for turn in range(8):
            self._read(turn, f"f{turn}.py")
        self.assertIsNone(self._starve(8))
        self.assertIsNone(self._starve(3))

    def test_investigate_proposal_blocks_notice(self):
        """③调查步窗口到点、但本步已提过补丁 → 不投（判据一项不减）。"""
        for turn in range(9):
            self._read(turn, f"f{turn}.py")
        self._propose(8)                # 账上 tool.invoked 里的 propose_patch
        self.assertIsNone(self._starve(9))

    def test_two_marks_do_not_consume_each_other(self):
        """④两枚投递标记互不占额：调查步与施工步先后各投一次，各恰一次。"""
        # 施工步先投（窗口＝停滞轮数 3）→ 占掉普通标记
        for turn in range(3):
            self._read(turn, f"b{turn}.py", step="build")
        self.assertIsNotNone(self._starve(3, step=self._step("build")))
        self._delivered("write_starve_nudge", turn=3)
        # 调查步照投（另一枚标记——没被施工步那枚占额）
        for turn in range(3, 12):
            self._read(turn, f"i{turn}.py")
        self.assertIsNotNone(self._starve(12))
        self._delivered("write_starve_nudge:investigate", turn=12)
        # 两枚都投过后：施工步不投（普通标记已投）
        for turn in (10, 11, 12):
            self._read(turn, f"b{turn}.py", step="build")
        self.assertIsNone(self._starve(13, step=self._step("build")))
        # 调查步也不投（调查标记已投）
        for turn in range(13, 22):
            self._read(turn, f"i{turn}.py")
        self.assertIsNone(self._starve(22))

    def test_non_investigate_path_unchanged(self):
        """非调查步路径逐字节不变：窗口仍是停滞轮数 3、标记仍是 write_starve_nudge。"""
        for turn in range(3):
            self._read(turn, f"b{turn}.py", step="build")
        self.assertIsNone(self._starve(2, step=self._step("build")))
        text = self._starve(3, step=self._step("build"))
        self.assertIsNotNone(text)
        self.assertIn("连续 3 轮", text)          # 宽窗口只给调查步
        self.assertNotIn("连续 9 轮", text)
        self.assertEqual(self.eng._starve_mark(self._step("build")),
                         "write_starve_nudge")

    # ---- 真跑面：投递标记真落到 model.requested 载荷上 ----
    def test_investigate_mark_lands_on_request_payload(self):
        """真引擎真工牌：调查步的写饥饿提醒随请求投出，投递标记带 `:investigate`
        后缀，且不吃非调查步那枚（两枚互不占额）。

        形状＝sphinx-8474 会话 sd8139614e4 的调查步冻笔：每轮都有新证据（第 0 轮
        读一个文件造出「读而未写」的建议目标，之后每轮换个搜索模式）、全程零落
        笔零提案——宽窗口（停滞轮数 3 × 3 ＝ 9）到点即投。
        """
        (self.tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
        PROVIDERS.setdefault(_ReadThenSearch.name, _ReadThenSearch)
        engine = Engine(self.tmp / "run", agents_path=REAL_CAPS,
                        plans_path=self.tmp / "plan.toml", demo_src=self.repo,
                        provider_override=_ReadThenSearch.name)
        _ReadThenSearch.calls = []
        sid = engine.create("调查一下", plan_id="live4", source=self.repo,
                            ctx=False)
        ledger = engine.session(sid).ledger
        marked = [ev for ev in ledger.events
                  if ev["type"] == "model.requested"
                  and ev["payload"].get("write_starve_nudge:investigate")]
        self.assertEqual(len(marked), 1, "调查步的投递标记应恰一次")
        self.assertEqual(marked[0]["payload"].get("turn"), 9)
        # 非调查步那枚没被占额（调查步这一枚不吃它的）
        plain = [ev for ev in ledger.events
                 if ev["type"] == "model.requested"
                 and ev["payload"].get("write_starve_nudge")]
        self.assertEqual(plain, [])
        # 提醒真的进了请求（notices 通道），不是只落账
        self.assertTrue(self._notices(_ReadThenSearch.calls, "【写饥饿】"))
        self.assertTrue(self._notices(_ReadThenSearch.calls, "连续 9 轮"))


class ReminderIndependence(_BudgetFixture):
    """两道提醒各自独立：谁先满足谁投，都满足各投一次，不互斥。"""

    def test_only_converge_fires(self):
        """只满足收敛条件 → 只投收敛提醒。"""
        for turn in range(20):
            self._read(turn, f"f{turn}.py")      # 每轮都有新证据 → 不停滞
        self.assertIsNotNone(self._converge(19))
        self.assertIsNone(self._stall(19))

    def test_only_stall_fires(self):
        """只满足停滞条件 → 只投停滞提醒（预算还没到 2/3）。"""
        for turn in (0, 1, 2, 3):
            self._search(turn, "add")
        self.assertIsNotNone(self._stall(4))
        self.assertIsNone(self._converge(4))

    def test_both_fire_each_once(self):
        """都满足 → 各投一次，互不排斥、互不顶替。"""
        for turn in (0, 1, 2, 3):
            self._search(turn, "add")
        self.assertIsNotNone(self._stall(4))
        self.assertIsNotNone(self._converge(19))
        self._delivered("stall_nudge", turn=4)
        self._delivered("converge_nudge", turn=19)
        self.assertIsNone(self._stall(20))
        self.assertIsNone(self._converge(20))


# ---------------------------------------------------------------------------
# 四（真跑面）：真引擎＋真工牌，30 轮上限生效、两道提醒各投一次
# ---------------------------------------------------------------------------
class _LoopSearch:
    """每轮重复同一个搜索、从不提补丁——用来观察两道收口提醒。"""

    name = "live4-loop-search"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
        })
        return {"action": "tool", "tool": "search",
                "args": {"pattern": "add", "glob": "*.py"}, "unc": 0.0}


#: 【批㉞（2026-11-25 用户裁定：内层过程限制全撤）】端到端段改用**正数上限的
#: 夹具工牌**（max_turns=30）——原用例靠「生产工牌 30 轮上限」收口会话；上限撤除
#: 后生产工牌＝0＝不限轮，剧本演员永不 final 会真无限跑（裁定明知的空窗）。机制
#: 本身（用户显式写正数时上限照旧生效＋AGT-07 轮尽收口）由夹具件继续盯着；
#: 生产工牌 0＝不限轮另有专例（见 `test_production_card_zero_does_not_cap`）。
LIVE4_CAPS = """\
[capability.writer]
charter = "夹具写手。"
provider = "live4-loop-search"
model = "demo"
tools = ["read_file", "search"]
budget = { calls = 0, tokens = 0, context_tokens = 12000 }
investigation_converge_ratio = "2/3"
investigation_stall_rounds = 3
max_turns = 30
"""


class _LoopSearch40(_LoopSearch):
    """【批㉞】跑满 40 轮再交卷（远超被撤的 30 轮上限）——用于验「不限轮」。"""

    name = "live4-loop-search-40"

    def complete(self, request: dict) -> dict:
        turn = int(request.get("turn", -1))
        type(self).calls.append({
            "turn": turn,
            "notices": list(request.get("notices") or []),
        })
        if turn >= 40:
            return {"action": "final", "text": "好", "unc": 0.0}
        return {"action": "tool", "tool": "search",
                "args": {"pattern": "add", "glob": "*.py"}, "unc": 0.0}


class _ReadThenSearch:
    """第 0 轮读一个文件（造出「读而未写」的建议目标），之后每轮换个搜索模式
    （每轮都有新证据）——调查步冻笔的账本形状（sphinx-8474 会话 sd8139614e4：
    17 轮纯读纯搜零落笔零提案）。"""

    name = "live4-read-then-search"
    calls: list[dict] = []

    def complete(self, request: dict) -> dict:
        turn = int(request.get("turn", -1))
        type(self).calls.append({
            "turn": turn,
            "notices": list(request.get("notices") or []),
        })
        if turn == 0:
            return {"action": "tool", "tool": "read_file",
                    "args": {"path": "base.txt"}, "unc": 0.0}
        if turn >= 12:
            # 【批㉞】生产工牌 max_turns 归 0＝不限轮——演员须自己交卷，
            # 否则会话真无限跑（提醒投递在第 9 轮，早于交卷，不受影响）。
            return {"action": "final", "text": "好", "unc": 0.0}
        return {"action": "tool", "tool": "search",
                "args": {"pattern": f"pat{turn}", "glob": "*.py"}, "unc": 0.0}


PLAN = """\
[plan.live4]
description = "live4 夹具：单步调查"
profile = "long_horizon_bugfix"

[[plan.live4.step]]
id = "investigate"
capability = "implementer"
needs = []
"""


class EndToEndBudget(unittest.TestCase):
    """真引擎跑一遍：轮数上限 30 生效；两道提醒各随请求投出一次。"""

    def setUp(self):
        os.environ.pop("SIH_TASK", None)
        os.environ.pop("SIH_PLAN", None)
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        (self.tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
        PROVIDERS.setdefault(_LoopSearch.name, _LoopSearch)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self):
        # 【批㉞】用正数上限的夹具工牌（机制面）；生产工牌 0＝不限轮另立专例。
        (self.tmp / "caps.toml").write_text(LIVE4_CAPS, encoding="utf-8")
        engine = Engine(self.tmp / "run", agents_path=self.tmp / "caps.toml",
                        plans_path=self.tmp / "plan.toml", demo_src=self.repo,
                        provider_override=_LoopSearch.name)
        _LoopSearch.calls = []
        sid = engine.create("调查一下", plan_id="live4", source=self.repo,
                            ctx=False)
        return engine, sid

    @staticmethod
    def _notices(calls: list[dict], needle: str) -> list[int]:
        return [call["turn"] for call in calls
                if any(needle in n for n in call["notices"])]

    def test_turn_cap_30_takes_effect(self):
        """上限机制面：工牌写正数 30 时写手正好跑 30 轮（10 轮的老账不多不少）。

        【批㉞】生产工牌现为 0＝不限轮；本例盯的是「用户显式写正数时上限照旧生效」
        这条机制面（生产工牌 0 的面另立 `test_production_card_zero_does_not_cap`）。
        """
        engine, sid = self._run()
        ledger = engine.session(sid).ledger
        requests = [ev for ev in ledger.events
                    if ev["type"] == "model.requested"
                    and ev["payload"].get("actor") == "writer"]
        self.assertEqual(len(requests), 30)
        # 硬底不动：轮数用尽仍按 AGT-07 收口（既有护栏零改动）。
        failed = [ev for ev in ledger.events if ev["type"] == "task.failed"]
        self.assertTrue(any(ev["payload"].get("rule") == "AGT-07" for ev in failed))

    def test_production_card_zero_does_not_cap(self):
        """【批㉞】生产工牌（max_turns=0＝不设）不再在第 30 轮掐停。

        演员第 40 轮自己交卷 → 模型请求 41 次（原 30 轮上限已撤），**零 AGT-07**
        （轮尽兜底段在不限轮下不可达）。
        """
        PROVIDERS.setdefault(_LoopSearch40.name, _LoopSearch40)
        engine = Engine(self.tmp / "run-prod", agents_path=REAL_CAPS,
                        plans_path=self.tmp / "plan.toml", demo_src=self.repo,
                        provider_override=_LoopSearch40.name)
        sid = engine.create("调查一下", plan_id="live4", source=self.repo,
                            ctx=False)
        ledger = engine.session(sid).ledger
        requests = [ev for ev in ledger.events
                    if ev["type"] == "model.requested"
                    and ev["payload"].get("actor") == "writer"]
        self.assertEqual(len(requests), 41, "生产工牌不该在第 30 轮掐停")
        failed = [ev for ev in ledger.events if ev["type"] == "task.failed"]
        self.assertEqual([ev for ev in failed
                          if ev["payload"].get("rule") == "AGT-07"], [],
                         "不限轮下不该有轮尽判死")

    def test_converge_notice_delivered_once(self):
        """收敛提醒：随第 20 轮请求投出，恰一次（账上带投递标记）。"""
        engine, sid = self._run()
        turns = self._notices(_LoopSearch.calls, "预算已过三分之二")
        self.assertEqual(turns, [19])
        ledger = engine.session(sid).ledger
        marked = [ev for ev in ledger.events
                  if ev["type"] == "model.requested"
                  and ev["payload"].get("converge_nudge")]
        self.assertEqual(len(marked), 1)
        self.assertEqual(marked[0]["payload"].get("turn"), 19)

    def test_stall_notice_delivered_once(self):
        """停滞提醒：连续 3 轮无新证据后投出，恰一次。"""
        engine, sid = self._run()
        turns = self._notices(_LoopSearch.calls, "调查似在打转")
        self.assertEqual(turns, [4])
        ledger = engine.session(sid).ledger
        marked = [ev for ev in ledger.events
                  if ev["type"] == "model.requested"
                  and ev["payload"].get("stall_nudge")]
        self.assertEqual(len(marked), 1)
        self.assertEqual(marked[0]["payload"].get("turn"), 4)

    def test_notices_reach_the_model(self):
        """提醒真的进了请求（notices 通道），不是只落账。"""
        engine, sid = self._run()
        self.assertTrue(self._notices(_LoopSearch.calls, "预算已过三分之二"))
        self.assertTrue(self._notices(_LoopSearch.calls, "调查似在打转"))


if __name__ == "__main__":
    unittest.main()
