"""非致命工具拒收即时送达考题（bench 复核批，2026-12-04）。

病根（四题复核 trace 审计实锤，marshmallow 局2 s4057e49ec1）：propose_patch
被 AGT-03 拒后，拒文只随 `tool.rejected` 落账＋在 history 里搭车——ctx 装配时
该工具小节被份额挤掉（审计环⑤缺节）就整轮蒸发；步内没有下一轮（被拒提案也
计入 AGT-07 版数、当场机械收口）就整步蒸发。同一局 search 拒因迟到 3 轮。

修法（照 apply 打回 P1.5 同款）：引擎在非致命工具拒收后镜像一条
`final.rejected{rule: AGT-03, actor, step, tool, notice}`，下一轮由
`_missing_notices` 经 notices 通道投递（chat／ctx 两臂都进的真送达通道），
已投不重投。两条纪律（`apply_step` 计数错位教训）：
  - `step` 带**模型正在跑的本步** id——不混 apply 步／产提案步 id；
  - `task_done` 不镜像（MOD-06 设备自落 final.rejected，重复投递顶掉差集清单）。

配套：CTX-18 重试计数改认**取数覆盖族**（EVIDENCE_GATE_RULES）——工具拒收
镜像行不烧本闸重试额度（返工必修 2「认 rule 不认键位」同款口径）。

考题：
  ① propose_patch 拒收 → 下一轮 request["notices"] 可见拒文，写手据此自愈
    （none 面＋ctx@2 面各考一次）；
  ② 不同步骤 id 形态（产提案步 id ≠ investigate）：镜像带本步 id、送达照常；
  ③ task_done 拒收不镜像（MOD-06 独占）；propose_patch 拒收镜像恰一条、
    字段齐（rule／actor／step／tool／notice 含拒文原文）；
  ④ 镜像行不烧 CTX-18 重试额度：预置两条镜像后，取数覆盖仍要满
    EVIDENCE_RETRIES 次才判死。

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

from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine, EVIDENCE_RETRIES, Session, fold  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 坏补丁的 old 片段——在夹具仓的 out.txt 里出现 0 次 → 设备报「old 片段出现
#: 0 次…」→ 网关 AGT-03 拒（拒文原文进 tool.rejected.detail／out_hash 工件）。
BAD_OLD = "NOPE-NOT-IN-FILE"
#: 拒文的机械可判前缀（照 test_propose_patch_rejected_final 先例，只认前缀）。
REJECT_PREFIX = "old 片段出现 0 次"
#: 送达通知的标记前缀（引擎镜像 notice 的措辞头）。
NOTICE_MARK = "【工具拒收·propose_patch】"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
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
    (repo / "out.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


class _HealOnNoticeWriter:
    """被拒即卡写手：看到拒文（notices 里有拒文原文）才改提好补丁。

    送达不通 ⇒ 永远提坏补丁（两版到顶机械收口、零成功提案、apply 步「没有
    可落盘的补丁」判死）；送达通了 ⇒ 下一轮自愈（提好补丁 → 落盘 → 完成）。
    送达与否由此直接决定终局——考题红绿即行为红绿。
    """

    name = "heal-on-notice@1"
    saw_reject: list[bool] = []

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        notices = [str(n) for n in (request.get("notices") or [])]
        made = sum(1 for h in history if h.get("tool") == "propose_patch")
        saw = any(REJECT_PREFIX in n for n in notices)
        _HealOnNoticeWriter.saw_reject.append(saw)
        if made == 0 or not saw:
            return _tool("propose_patch",
                         {"path": "out.txt", "old": BAD_OLD, "new": "WORSE"})
        return _tool("propose_patch",
                     {"path": "out.txt", "old": "base", "new": "GOOD"})


AGENTS = """\
[agent.writer]
charter = "拒收送达夹具：写手提补丁。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "search", "git_diff", "propose_patch"]
budget = {{ calls = 20, tokens = 200000, context_tokens = 4000 }}
max_turns = 10

[agent.applier]
charter = "拒收送达夹具：落盘员。"
provider = "{provider}"
model = "demo"
tools = ["apply_patch", "git_tree", "git_commit", "git_rollback"]
budget = {{ calls = 8, tokens = 1000, context_tokens = 2000 }}
max_turns = 1
"""

PLAN = """\
[plan.prop]
description = "拒收送达夹具：写手提补丁 → 落盘员打进分支"
profile = "long_horizon_bugfix"

[[plan.prop.step]]
id = "{step_id}"
agent = "writer"
needs = []

[[plan.prop.step]]
id = "apply"
agent = "applier"
tool = "apply_patch"
needs = ["{step_id}"]
uses_proposal = true
"""


class DeliveryBase(unittest.TestCase):
    """夹具面：临时仓＋自带工牌（writer＝scripted 演员）＋两步计划。"""

    ctx = False
    step_id = "investigate"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_MODEL"):
            os.environ.pop(key, None)
        PROVIDERS.setdefault(_HealOnNoticeWriter.name, _HealOnNoticeWriter)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(
            AGENTS.format(provider=_HealOnNoticeWriter.name), encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(
            PLAN.format(step_id=self.step_id), encoding="utf-8")
        _HealOnNoticeWriter.saw_reject = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self) -> tuple[Engine, str]:
        eng = Engine(self.tmp / "run", agents_path=self.agents,
                     plans_path=self.plan, demo_src=self.repo)
        sid = eng.create("拒收送达夹具单：被拒后看拒文再改", plan_id="prop",
                         source=self.repo, ctx=self.ctx)
        eng.advance(sid, max_steps=40)
        return eng, sid


class NoticeDeliveredNextTurn(DeliveryBase):
    """① propose_patch 拒收 → 下一轮可见拒文（none 面）：写手据此自愈。"""

    def test_rejection_text_reaches_next_turn_and_heals(self):
        eng, sid = self._run()
        sess = eng.session(sid)
        events = sess.ledger.events
        types = [e["type"] for e in events]

        # 送达判据（行为面）：写手在某一轮的 notices 里见到了拒文原文。
        self.assertTrue(any(_HealOnNoticeWriter.saw_reject),
                        "写手从未在 notices 里见到拒文——送达不通")
        # 送达判据（账面）：镜像 final.rejected 恰一条，rule／step／notice 齐。
        mirrors = [e["payload"] for e in events
                   if e["type"] == "final.rejected"
                   and e["payload"].get("tool") == "propose_patch"]
        self.assertEqual(len(mirrors), 1, types)
        self.assertEqual(mirrors[0]["rule"], "AGT-03")
        self.assertEqual(mirrors[0]["step"], self.step_id)
        self.assertEqual(mirrors[0]["actor"], "writer")
        self.assertIn(REJECT_PREFIX, str(mirrors[0]["notice"]))
        self.assertIn(REJECT_PREFIX, str(mirrors[0]["detail"]))

        # 自愈：好补丁落盘、终局 completed（不是「没有可落盘的补丁」判死）。
        self.assertEqual((sess.work / "out.txt").read_text(encoding="utf-8"),
                         "GOOD\n")
        self.assertEqual(eng.state(sid)["done"], "completed", types)


class NoticeDeliveredNextTurnCtx(NoticeDeliveredNextTurn):
    """①（ctx@2 面）：同景走装配面——notices 是两臂共用的真送达通道。"""

    ctx = True


class StepIdFollowsRunningStep(DeliveryBase):
    """② 不同步骤 id 形态：产提案步 id ≠ investigate 时，镜像带本步 id、
    送达照常（`_missing_notices` 按 (actor, 本步 id) 对表——步骤 id 混用即
    送达永不命中）。"""

    step_id = "dig"

    def test_mirror_carries_running_step_id(self):
        eng, sid = self._run()
        sess = eng.session(sid)
        events = sess.ledger.events
        mirrors = [e["payload"] for e in events
                   if e["type"] == "final.rejected"
                   and e["payload"].get("tool") == "propose_patch"]
        self.assertEqual(len(mirrors), 1, [e["type"] for e in events])
        self.assertEqual(mirrors[0]["step"], "dig")
        # 行为面照常自愈：拒文送达与本步 id 对上了。
        self.assertTrue(any(_HealOnNoticeWriter.saw_reject))
        self.assertEqual((sess.work / "out.txt").read_text(encoding="utf-8"),
                         "GOOD\n")
        self.assertEqual(eng.state(sid)["done"], "completed")


class MirrorSurface(unittest.TestCase):
    """③ 镜像面白盒：task_done 不镜像（MOD-06 独占）；字段闭包如实。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        sdir = self.tmp / "s1"
        sdir.mkdir()
        self.sess = Session(sdir, Artifacts(sdir / "artifacts"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _rejects(self) -> list[dict]:
        return [e["payload"] for e in self.sess.ledger.events
                if e["type"] == "final.rejected"]

    def test_task_done_not_mirrored(self):
        Engine._mirror_tool_rejection(
            self.sess, {"id": "builder"},
            {"id": "build"}, 3, "task_done",
            {"rejected": True, "error": "交付清单与实际改动不符", "tool": "task_done"})
        self.assertEqual(self._rejects(), [],
                         "task_done 拒收不得镜像（MOD-06 自落的差集清单不许被顶掉）")

    def test_propose_patch_mirror_fields(self):
        Engine._mirror_tool_rejection(
            self.sess, {"id": "writer"},
            {"id": "investigate"}, 16, "propose_patch",
            {"rejected": True, "error": REJECT_PREFIX + "，必须恰好一次",
             "tool": "propose_patch"})
        rows = self._rejects()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["rule"], "AGT-03")
        self.assertEqual(row["actor"], "writer")
        self.assertEqual(row["step"], "investigate")
        self.assertEqual(row["turn"], 16)
        self.assertEqual(row["tool"], "propose_patch")
        self.assertIn(REJECT_PREFIX, row["detail"])
        self.assertIn(NOTICE_MARK, row["notice"])
        # 不带 apply_step 键 ⇒ 不进 apply 打回计数（那边按 apply_step 过滤）。
        self.assertNotIn("apply_step", row)


class MirrorNotBurningEvidenceRetries(unittest.TestCase):
    """④ 镜像行不烧 CTX-18 重试额度：预置两条镜像后，取数覆盖仍要满
    EVIDENCE_RETRIES 次 final 拒收才判死（计数认 rule，不认键位）。"""

    def test_ctx18_needs_full_retries_despite_mirrors(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            sdir = tmp / "s1"
            sdir.mkdir()
            sess = Session(sdir, Artifacts(sdir / "artifacts"))
            sess.ledger.append("session.opened", {"task": "t", "plan": "p"})
            # 预置两条工具拒收镜像（与引擎镜像同形：rule=AGT-03＋同键位）。
            for _ in range(2):
                sess.ledger.append("final.rejected", {
                    "rule": "AGT-03", "actor": "writer", "step": "write",
                    "turn": 0, "tool": "propose_patch",
                    "detail": "x", "notice": "【工具拒收·propose_patch】x"})
            sess.ledger.append("evidence.required", {
                "actor": "writer", "step": "write", "turn": 0,
                "tool": "run_tests", "files": ["src/x.py"]})
            eng = Engine.__new__(Engine)
            eng.plans = {}
            step = {"id": "write"}
            agent = {"id": "writer"}
            # 修前病态：计数不认 rule ⇒ 两条镜像即 prior=2，第一次 CTX-18
            # 拒收就地判死（账上只有 1 条 CTX-18 行）。修后：满 EVIDENCE_RETRIES
            # 次才死——第 EVIDENCE_RETRIES 次调用落行并抛「重试用尽」。
            for i in range(EVIDENCE_RETRIES - 1):
                eng._reject_final(sess, step, agent, i + 1, {"text": "我就要交卷"})
            with self.assertRaises(Exception) as ctx:
                eng._reject_final(sess, step, agent, 9, {"text": "又交一次"})
            self.assertIn("取数覆盖重试用尽", str(ctx.exception))
            rows = [e["payload"] for e in sess.ledger.events
                    if e["type"] == "final.rejected"
                    and e["payload"].get("rule") == "CTX-18"]
            self.assertEqual(len(rows), EVIDENCE_RETRIES, rows)
            # 镜像行原样在账（没有被计数逻辑动过）。
            mirrors = [e["payload"] for e in sess.ledger.events
                       if e["type"] == "final.rejected"
                       and e["payload"].get("rule") == "AGT-03"]
            self.assertEqual(len(mirrors), 2)


if __name__ == "__main__":
    unittest.main()
