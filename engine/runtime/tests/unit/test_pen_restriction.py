"""选笔执法批（写饥饿家族批④，2026-11-18）——提案反复 0 命中即机械摘笔。

实证出处：sphinx-8474 摘笔实验（bench-probe8474 会话 s31d4bd882c）——writer
工牌摘掉 propose_patch 后一发过、笔迹健康；带 propose_patch 时三场轨迹逐字节
复刻（两局脑补提案空补丁）。病根是机械事实：提案的 old 片段两次都没逐字命中
文件（设备原话「old 片段出现 0 次」），而这条拒因在**送达面上**被投影白名单
洗掉了（模型从没见过自己为什么被拒，见 test_projection_delivery.py）。

行为规格（照单逐条）：
  ① 触发判据（账本现算，零任务知识）：本会话内同一 actor 的 `tool.rejected` 事件
     里，`tool == "propose_patch"` 且 `detail` 含「0 次」的计数 ≥2 → 触发摘笔；
  ② 执法动作（会话级、不可逆）：该 actor 后续所有轮次——装配进上下文的工具定义
     节不再含 propose_patch（引擎传缩小后的工牌副本，册子本体不动）；网关侧按
     「不在工牌」既有路径拒其调用（两册同源——引擎与网关按同一份账本事实算）；
  ③ 送达走 notices 通道（唯一的真送达通道）：触发当轮投一次提醒，投递标记
     `pen_restricted: true` 挂 `model.requested` 载荷（**不新增账本事件型**——
     账本事件三型闭集）；恰投一次；
  ④ 计数判据只认 propose_patch 的 0 命中拒收；其余工具的拒收、多命中拒收、
     edit_file 的拒收都不计。

考题：
  - 两次 0 命中拒收 → 第三轮起工具定义节不含 propose_patch、网关拒其调用、
    notices 含执法句、model.requested 载荷带 `pen_restricted` 标记；
  - 只拒一次不触发；多命中拒收（「出现 2 次」）不触发；其他工具拒收不触发；
  - 触发后标记恰一次（不重复投）；
  - 摘笔后 edit_file／write_file 仍可用（表达能力不损失）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.engine import PEN_RESTRICT_NOTICE, Engine  # noqa: E402
from sihruntime.exec_audit import EXEC2_EVENT_TYPES  # noqa: E402
from sihruntime.gateway import (PEN_RESTRICT_MARK,  # noqa: E402
                                PEN_RESTRICT_TOOL, restricted_tools)
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 设备原话（0 命中拒收）：照抄 devices._target_text，不自造文案。
ZERO_HIT_DETAIL = ("old 片段出现 0 次，必须恰好一次（模糊回退也未命中唯一窗口）；"
                   "引用与文件对不上时，大段修改请改用 write_file 整文件落笔（选笔规则），"
                   "或先重读目标文件段再引用")
#: 多命中拒收（同款设备原话的另一形）：「出现 2 次」——不是 0 命中，不计入。
MULTI_HIT_DETAIL = ("old 片段出现 2 次，必须恰好一次（模糊回退也未命中唯一窗口）；"
                    "请加长 old 片段使其在文件中唯一")
#: 夹具仓里不存在的片段 → 提案 0 命中。
BAD_OLD = "NOPE-NOT-IN-FILE"

#: 执法句（逐字照规格，不自由发挥）。
EXPECTED_NOTICE = ("【选笔执法】你的提案已两次无法逐字命中文件，propose_patch 已收走；"
                   "请改用 edit_file（短片段）或 write_file（整文件）落笔。")


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=Path(cwd), capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    """夹具仓：一个待修的 out.txt（'base\\n'——好补丁的 old 恰好唯一命中）。"""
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


# ---------------------------------------------------------------------------
# 一、账本判据（纯函数层）：只认 propose_patch 的 0 命中拒收
# ---------------------------------------------------------------------------
class PenCountRule(unittest.TestCase):
    """判据是账本事实：同一 actor 的 propose_patch 0 命中拒收 ≥2 → 摘笔。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.eng = Engine(self.tmp / "run", demo_src=self.repo)
        sdir = self.eng.sessions_dir / "pen-1"
        sdir.mkdir(parents=True, exist_ok=True)
        self.sess = self.eng.session(sdir.name)
        self.sess.work.mkdir(parents=True, exist_ok=True)
        self.sess.ledger.append("session.opened", {
            "task": "选笔执法夹具", "plan": "pen", "arm": "D",
            "ctx_schema": "none", "base_commit": "0" * 40,
            "branch": "sih/pen",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _reject(self, tool: str = PEN_RESTRICT_TOOL, detail: str = ZERO_HIT_DETAIL,
                actor: str = "writer", step: str = "investigate") -> None:
        """摆一条 tool.rejected（形状照网关 AGT-03 落账）。"""
        self.sess.ledger.append("tool.rejected", {
            "actor": actor, "tool": tool, "args_hash": "0" * 16,
            "out_hash": "", "rule": "AGT-03", "detail": detail, "step": step,
        })

    def _restricted(self, actor: str = "writer") -> set:
        return restricted_tools(self.sess.ledger.events, actor)

    def test_two_zero_hit_rejections_restrict(self):
        """两次 0 命中拒收 → 摘笔（收走 propose_patch 一支）。"""
        self._reject()
        self.assertEqual(self._restricted(), set())
        self._reject()
        self.assertEqual(self._restricted(), {PEN_RESTRICT_TOOL})

    def test_one_rejection_does_not_restrict(self):
        """只拒一次不触发（负例：一次失手不摘笔）。"""
        self._reject()
        self.assertEqual(self._restricted(), set())
        self.assertIsNone(self.eng._pen_restricted_notice(self.sess,
                                                          self.eng.agents["writer"]))

    def test_multi_hit_rejections_do_not_count(self):
        """多命中拒收（「出现 2 次」）不触发——它不是 0 命中。"""
        self._reject(detail=MULTI_HIT_DETAIL)
        self._reject(detail=MULTI_HIT_DETAIL)
        self.assertEqual(self._restricted(), set())

    def test_other_tools_rejections_do_not_count(self):
        """其他工具的拒收不触发（含 edit_file 的 0 命中拒收）。"""
        self._reject(tool="edit_file")
        self._reject(tool="edit_file")
        self.assertEqual(self._restricted(), set())
        self._reject(tool="write_file")
        self._reject(tool="run_tests")
        self.assertEqual(self._restricted(), set())

    def test_other_actor_not_counted(self):
        """计数按 actor 分开（别人的拒收不摘我的笔）。"""
        self._reject(actor="builder")
        self._reject(actor="builder")
        self.assertEqual(self._restricted("builder"), {PEN_RESTRICT_TOOL})
        self.assertEqual(self._restricted("writer"), set())

    def test_restriction_is_irreversible(self):
        """摘笔是会话级、不可逆的：后续再没有拒收也不还笔。"""
        self._reject()
        self._reject()
        self.assertEqual(self._restricted(), {PEN_RESTRICT_TOOL})
        self.sess.ledger.append("tool.returned", {
            "actor": "writer", "tool": "propose_patch", "args_hash": "1" * 16,
            "out_hash": "", "unc": 0.0, "step": "investigate",
            "summary": {"path": "out.txt"},
        })
        self.assertEqual(self._restricted(), {PEN_RESTRICT_TOOL})

    def test_notice_text_is_verbatim(self):
        """执法句逐字照规格（不自由发挥）。"""
        self._reject()
        self._reject()
        notice = self.eng._pen_restricted_notice(self.sess, self.eng.agents["writer"])
        self.assertEqual(notice, EXPECTED_NOTICE)
        self.assertEqual(notice, PEN_RESTRICT_NOTICE)

    def test_notice_delivered_exactly_once(self):
        """恰投一次：账上出现带标记的 model.requested 后不再投。"""
        self._reject()
        self._reject()
        self.assertIsNotNone(self.eng._pen_restricted_notice(self.sess,
                                                             self.eng.agents["writer"]))
        self.sess.ledger.append("model.requested", {
            "actor": "writer", "turn": 2, "ctx_hash": "0" * 16,
            "input_tokens": 1, "token_source": "estimate",
            "estimate_tokens": 1, PEN_RESTRICT_MARK: True,
        })
        self.assertIsNone(self.eng._pen_restricted_notice(self.sess,
                                                          self.eng.agents["writer"]))

    def test_no_new_event_type(self):
        """账本事件三型闭集不许扩——本批不新增事件型（标记挂在既有事件上）。"""
        self._reject()
        self._reject()
        self.eng._pen_restricted_notice(self.sess, self.eng.agents["writer"])
        types = {ev["type"] for ev in self.sess.ledger.events}
        self.assertTrue(types <= EXEC2_EVENT_TYPES, sorted(types - EXEC2_EVENT_TYPES))


# ---------------------------------------------------------------------------
# 二、端到端：两次 0 命中 → 第三轮起摘笔（工具定义节／网关／notices／投递标记）
# ---------------------------------------------------------------------------
def _tool(tool: str, args: dict) -> dict:
    return {"action": "tool", "tool": tool, "args": args, "unc": 0.0}


def _batch(calls: list[dict]) -> dict:
    """一轮多调用（形状照批 78：calls 里每条带 name/args）。"""
    first = calls[0]
    return {"action": "tool", "tool": first["name"], "args": first["args"],
            "say": "", "calls": calls, "usage": {"tokens": 12}, "unc": 0.2}


def _final(text: str) -> dict:
    return {"action": "final", "text": text, "unc": 0.0}


class _PenWriter:
    """剧本写手：两步各提一次零命中补丁（两次都被拒），其后按剧本走。

    调查步：第一轮提坏补丁（被拒，计数 1）→ 第二轮 final 收工。
    施工步：第一轮再提坏补丁（被拒，计数 2）→ 第二轮**仍提** propose_patch
    （模型脑补，摘笔后应被网关拒）＋改用 edit_file 落笔 → 第三轮 final。
    """

    name = "pen-scripted@1"
    seen: list[dict] = []

    def complete(self, request: dict) -> dict:
        step = str(request.get("step") or "")
        turn = int(request.get("turn") or 0)
        _PenWriter.seen.append(request)
        if step == "investigate":
            if turn == 0:
                return _tool("propose_patch",
                             {"path": "out.txt", "old": BAD_OLD, "new": "X"})
            return _final("调查完了")
        if turn == 0:
            return _tool("propose_patch",
                         {"path": "out.txt", "old": BAD_OLD, "new": "X"})
        if turn == 1:
            return _batch([
                {"id": "call_pen", "name": "propose_patch",
                 "arguments": json.dumps({"path": "out.txt", "old": BAD_OLD,
                                          "new": "X"}, ensure_ascii=False),
                 "args": {"path": "out.txt", "old": BAD_OLD, "new": "X"},
                 "skipped": False},
                {"id": "call_edit", "name": "edit_file",
                 "arguments": json.dumps({"path": "out.txt", "old": "base",
                                          "new": "GOOD"}, ensure_ascii=False),
                 "args": {"path": "out.txt", "old": "base", "new": "GOOD"},
                 "skipped": False},
            ])
        return _final("改完了")


AGENTS = """\
[agent.writer]
charter = "选笔执法夹具：写手。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "search", "propose_patch", "write_file", "edit_file"]
budget = {{ calls = 30, tokens = 200000, context_tokens = 4000 }}
max_turns = 6
"""

PLAN = """\
[plan.pen]
description = "选笔执法夹具：同一写手两步，各零命中一次 → 摘笔"
profile = "long_horizon_bugfix"

[[plan.pen.step]]
id = "investigate"
agent = "writer"
needs = []

[[plan.pen.step]]
id = "build"
agent = "writer"
needs = ["investigate"]
"""


class PenEndToEnd(unittest.TestCase):
    """端到端：两次 0 命中拒收 → 第三轮起摘笔并送达执法句。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR", "SIH_MODEL"):
            os.environ.pop(key, None)
        PROVIDERS.setdefault(_PenWriter.name, _PenWriter)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(AGENTS.format(provider=_PenWriter.name),
                               encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN, encoding="utf-8")
        _PenWriter.seen = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _engine(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, demo_src=self.repo)

    def test_pen_restricted_after_two_zero_hit_rejections(self):
        eng = self._engine()
        sid = eng.create("选笔执法夹具单：零命中两次 → 摘笔", plan_id="pen",
                         source=self.repo, ctx=False)
        sess = eng.session(sid)
        events = sess.ledger.events
        types = [e["type"] for e in events]

        # 两次 0 命中拒收都真发生了（设备原话）。
        rejected = [e["payload"] for e in events
                    if e["type"] == "tool.rejected"
                    and e["payload"].get("tool") == "propose_patch"]
        zero_hit = [p for p in rejected if "0 次" in str(p.get("detail") or "")]
        self.assertEqual(len(zero_hit), 2, types)

        # 从「第二次拒收之后的那一轮」起：模型可见的工具清单里没有 propose_patch
        # （工牌副本缩小，册子本体不动）；edit_file／write_file 照旧在。
        # 注：同一步内不可达「第三轮」——引擎的 AGT-07 版数到顶机械收口会在本步
        # 第 2 次提案尝试（哪怕被拒）后收掉该步；故这里用「同一写手两步各零命中
        # 一次」的可达形状，摘笔从第二次拒收之后的那一轮起生效。
        seen = _PenWriter.seen
        restricted_reqs = [r for r in seen
                           if EXPECTED_NOTICE in list(r.get("notices") or [])]
        self.assertEqual(len(restricted_reqs), 1,
                         "执法句只应投一次")
        first_restricted = restricted_reqs[0]
        self.assertNotIn("propose_patch", list(first_restricted.get("tools") or []))
        self.assertIn("edit_file", list(first_restricted.get("tools") or []))
        self.assertIn("write_file", list(first_restricted.get("tools") or []))
        # 摘笔不可逆：此后每一轮都不含 propose_patch。
        start = seen.index(first_restricted)
        for later in seen[start:]:
            self.assertNotIn("propose_patch", list(later.get("tools") or []),
                             later.get("step"))

        # 执法句走 notices 通道（唯一的真送达通道）。
        notices = list(first_restricted.get("notices") or [])
        self.assertIn(EXPECTED_NOTICE, notices, notices)

        # 投递标记挂 model.requested 载荷（照 stall_nudge 先例，不新增事件型）。
        marked = [e["payload"] for e in events
                  if e["type"] == "model.requested"
                  and e["payload"].get(PEN_RESTRICT_MARK)]
        self.assertEqual(len(marked), 1, types)
        self.assertEqual(marked[0]["actor"], "writer")

        # 网关按「不在工牌」既有路径拒其调用（AGT-02）。
        denies = [e["payload"] for e in events
                  if e["type"] == "effect.decided"
                  and e["payload"].get("decision") == "deny"
                  and e["payload"].get("tool") == "propose_patch"]
        self.assertTrue(denies, types)
        self.assertEqual(denies[-1]["rule"], "AGT-02")

        # 表达力不损失：摘笔后 edit_file 照旧落笔（文件真被改了）。
        self.assertEqual((sess.work / "out.txt").read_text(encoding="utf-8"),
                         "GOOD\n")
        returned = [e["payload"] for e in events
                    if e["type"] == "tool.returned"
                    and e["payload"].get("tool") == "edit_file"]
        self.assertTrue(returned, types)

        # 不新增账本事件型（EXEC2 闭集）。
        self.assertTrue(set(types) <= EXEC2_EVENT_TYPES,
                        sorted(set(types) - EXEC2_EVENT_TYPES))

    def test_notice_delivered_once_across_session(self):
        """执法句恰投一次（标记落账后不重复投）。"""
        eng = self._engine()
        sid = eng.create("选笔执法夹具单：执法句只投一次", plan_id="pen",
                         source=self.repo, ctx=False)
        sess = eng.session(sid)
        events = sess.ledger.events
        marked = [e for e in events
                  if e["type"] == "model.requested"
                  and e["payload"].get(PEN_RESTRICT_MARK)]
        self.assertEqual(len(marked), 1)
        # 之后每一轮请求都不再带这句提醒。
        after = [e for e in events
                 if e["type"] == "model.requested"
                 and e["payload"].get("actor") == "writer"]
        self.assertGreater(len(after), 1)

    def test_assembly_tool_def_section_drops_restricted_tool(self):
        """装配面：被摘的笔不进工具定义节（context.py 的
        `agent.get("tools", [])` 处——引擎传缩小后的工牌副本）。

        注：本拷贝缺法源侧装配器（`core/` 不在），ctx 会话跑不起来；这一题直接
        打装配面的接缝（`context.build_sections`），不依赖上游仓面。
        """
        from sihruntime import context as ctxmod

        eng = self._engine()
        agent = eng.agents["writer"]
        self.assertIn("propose_patch", list(agent.get("tools") or []))
        view = eng._agent_view(agent, {PEN_RESTRICT_TOOL})
        ids = [sec["id"] for sec in ctxmod.build_sections(view, "任务", [])]
        self.assertNotIn("tool-def:propose_patch", ids)
        self.assertIn("tool-def:edit_file", ids)
        self.assertIn("tool-def:write_file", ids)
        # 册子本体不动（摘笔是运行时行为，不是改能力面数据件）。
        self.assertIn("propose_patch", list(eng.agents["writer"].get("tools") or []))


if __name__ == "__main__":
    unittest.main()
