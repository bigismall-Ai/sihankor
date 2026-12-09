"""bench 引擎修复批（四题小批三道 fail 的 P0 三件）考题。

出处（调查席 trace/replay 定性，用户批准修复）：
  P0.1 重开局整包死亡——park 继承单含 `session-legacy` 段（法册 context-kinds@9
       第 20 种），render_policy.toml 未声明去向 → 渲染器失败关闭整单拒发：
       四题批 8 个重开局零消息零 token，且把已声明的 verify-result 一起陪葬
       （主会话装配单无此段，四主会话零影响）。
  P0.2 死因误标——网关把非传输异常（渲染政策缺项＝确定性）也套在 AGT-05 里并
       按异常型别兜底给了 network；跑批层据此按传输死重开两次全同死，成绩行冠
       「传输重试1/2:」前缀。真实传输 11 次退避全部自愈，无一题死于断连。
  P0.3 假成绩行——4 题落 13 行成绩（9 行是死会话复读旧补丁），分母被污染。
       要求：确定性引擎失败／零模型输出且未判决的重开局不再单独落成绩行，
       最终一批每题一条有效成绩行。

考题三条主线（先红后绿）：
  一 P0.1：装配单上的 session-legacy 段必须真进模型可见层（build_messages 渲染
     不拒）；政策件声明了去向；装配端到端（assemble→render）全通。
  二 P0.2：非传输的模型调用失败（RenderError 形态）→ 终局 reason_code=real、
     reason 摘掉网关的「模型调用失败」头、不带传输契约括号头 → 跑批层
     `_transport_death` 判 False（不再吃传输重开预算）。
  三 P0.3：确定性引擎死局（整链，真引擎＋假端口）只落一条成绩行——首发局照旧
     如实落账（该单真烧过判卷面），不再有传输重开连环局。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


import test_bench_real as BR                     # 夹具族同源复用（mini bank＋迷你靶场）
from sihruntime import context as ctxmod         # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.artifacts import Artifacts       # noqa: E402
from sihruntime.canon import sha16               # noqa: E402
from sihruntime.engine import Engine             # noqa: E402
from sihruntime.ledger import Ledger             # noqa: E402
from sihruntime.providers import (               # noqa: E402
    PROVIDERS, RenderError, build_messages)
from sihruntime.renderpolicy import load as load_render_policy  # noqa: E402
from bench import runner as runnermod            # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

TASK = "按上轮遗产继续修 normalize（P0 夹具）"

LEGACY = {"from_sid": "sP0OLD",
          "f_traj": [{"face": "fail", "n": 1, "digest": "d0",
                      "f": ["test/a.py::t1"]}],
          "window": 1, "best_ref": "artifact:bestp0.json",
          "best_n": 1, "conclusions": "上轮定位到 normalize 分支"}


# ---------------------------------------------------------------------------
# P0.1 考题
# ---------------------------------------------------------------------------
class SessionLegacyRenders(unittest.TestCase):
    """装配单上的 session-legacy 段必须真进模型可见层。"""

    def test_policy_declares_destination(self):
        """政策件声明了 session-legacy 的去向（消息槽，带 order）。"""
        policy = load_render_policy()
        self.assertIn("session-legacy", policy)
        self.assertIn(policy["session-legacy"]["to"],
                      ("system", "user", "user_prefix", "history"))

    def test_block_renders_into_messages(self):
        """渲染块含 session-legacy → build_messages 不拒，正文逐字在消息里。

        修前这里抛 RenderError（kind 未声明 → 失败关闭整单拒发）——四题批
        8 个重开局零消息零token 的直接死因。
        """
        text = "【上轮遗产（park 自会话 sP0OLD）】F 轨迹（上轮失败面观测）"
        req = {"agent": "writer", "charter": "你是写手。", "task": TASK,
               "history": [], "blocks": [{"kind": "session-legacy",
                                          "text": text, "order": 0}]}
        messages, _dropped, _reshaped = build_messages(req)
        blob = "\n".join(str(m.get("content") or "") for m in messages)
        self.assertIn(text, blob)

    def test_assemble_then_render_end_to_end(self):
        """装配端到端：assemble_for_turn 装出 session-legacy 段 → 渲染全通。

        复刻四题批死局形状（21 节装配单含此段），修前在 render 一步整单拒发。
        """
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            art = Artifacts(tmp / "artifacts")
            built = ctxmod.assemble_for_turn(
                agent={"id": "writer", "charter": "你是写手。", "tools": []},
                task=TASK, history=[], session="sp0", turn=1,
                step="investigate", artifacts_dir=tmp / "artifacts",
                budget=32000, store=art, session_legacy=LEGACY)
            kinds = [sec.get("kind") for sec in built["blob"].get("sections", [])]
            self.assertIn("session-legacy", kinds)
            messages, _dropped, _reshaped = build_messages(built["request"])
            blob = "\n".join(str(m.get("content") or "") for m in messages)
            self.assertIn("上轮遗产", blob)
            self.assertIn("sP0OLD", blob)


# ---------------------------------------------------------------------------
# P0.2 考题
# ---------------------------------------------------------------------------
def _session_with_engine_death(root: Path) -> Path:
    """造一个会话账：终局 task.failed＝P0.2 修后的确定性引擎死签名。

    用真账本写（哈希链现算）——判读面读的就是这个形状。签名（engine.advance
    修后口径）：rule=AGT-05（旁证原值保留）、reason_code=real、reason 已摘掉
    网关的「模型调用失败」头、无传输契约括号头。
    """
    session = root / "sessions" / "fake-engine-death"
    session.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(session / "ledger.ndjson")
    ledger.append("task.failed", {
        "rule": "AGT-05",
        "reason": ("确定性引擎失败（非传输）：kind='session-legacy' 未在 "
                   "render_policy.toml 声明去向（失败关闭：装配单上的小节"
                   "不许静默丢）"),
        "reason_code": "real",
    })
    return session


class _RenderFailProvider:
    """假端口：一调用就抛 RenderError（非传输的模型调用失败）。

    复刻四题批死局：渲染政策缺项在 provider.complete 的 render 一步抛出
    （先于传输层），网关按「模型调用失败」套 AGT-05。零真模型调用。
    """

    name = "render-fail-provider@1"

    def complete(self, request):
        raise RenderError("kind='session-legacy' 未在 render_policy.toml 声明去向"
                          "（失败关闭：装配单上的小节不许静默丢）")


class EngineDeathClassification(unittest.TestCase):
    """P0.2：非传输的模型调用失败 → 确定性死因（非 network、无传输头）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self._prior = os.environ.get("SIH_RENDER_POLICY")
        # 夹具政策件：只声明 charter／task 两个 kind（保持渲染路径可用），
        # 本考题的死因来自 provider 直接抛 RenderError——不依赖政策件缺项。
        policy = self.tmp / "render_policy.toml"
        policy.write_text(
            '[[slot]]\nkind = "charter"\nto = "system"\norder = 10\n\n'
            '[[slot]]\nkind = "task"\nto = "user"\norder = 10\n',
            encoding="utf-8")
        os.environ["SIH_RENDER_POLICY"] = str(policy)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self._prior is None:
            os.environ.pop("SIH_RENDER_POLICY", None)
        else:
            os.environ["SIH_RENDER_POLICY"] = self._prior

    def _agents_and_plan(self) -> tuple[Path, Path]:
        agents = self.tmp / "agents.toml"
        agents.write_text(
            "[agent.writer]\n"
            'charter = "P0.2 夹具：写手。"\n'
            'provider = "render-fail-provider@1"\n'
            'model = "demo"\n'
            'tools = ["read_file"]\n'
            "budget = { calls = 3, tokens = 100000, context_tokens = 20000 }\n"
            "max_turns = 2\n", encoding="utf-8")
        plan = self.tmp / "plan.toml"
        plan.write_text(
            'ctx_default = false\n\n[plan.p]\n'
            'description = "P0.2 死因分类夹具"\n\n'
            '[[plan.p.step]]\nid = "investigate"\nagent = "writer"\nneeds = []\n',
            encoding="utf-8")
        # 旧 str 任务白名单（AGT-17 豁免面——照 test_b61_park 先例）。
        wl = self.tmp / "legacy-whitelist.toml"
        wl.write_text('[[legacy]]\n'
                      f'task_sha16 = "{sha16(TASK)}"\n'
                      'why = "P0.2 死因分类夹具：旧式 str 任务"\n'
                      'signed_by = "test-p0"\n', encoding="utf-8")
        return agents, plan

    def test_engine_death_is_real_not_network(self):
        """终局 task.failed：reason_code=real、reason 摘掉「模型调用失败」头。"""
        PROVIDERS.setdefault(_RenderFailProvider.name, _RenderFailProvider)
        agents, plan = self._agents_and_plan()
        wl = self.tmp / "legacy-whitelist.toml"
        repo = self.tmp / "repo"
        repo.mkdir(exist_ok=True)
        (repo / "mod.py").write_text("def t():\n    return 1\n", encoding="utf-8")
        eng = Engine(self.tmp / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        with mock.patch.dict(os.environ,
                             {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create(TASK, plan_id="p", ctx=False)
        st = eng.advance(sid, max_steps=5)
        self.assertEqual(st.get("done"), "failed", st)
        rows = [e["payload"] for e in eng.session(sid).ledger.events
                if e["type"] == "task.failed"]
        self.assertEqual(len(rows), 1, rows)
        row = rows[-1]
        self.assertEqual(row.get("rule"), "AGT-05")          # 旁证原值保留
        self.assertEqual(row.get("reason_code"), "real")     # 修前＝network（误标）
        self.assertNotIn("模型调用失败", str(row.get("reason")))  # 传输判据不再误中
        self.assertIn("session-legacy", str(row.get("reason")))  # 死因原文保留

    def test_runner_does_not_classify_engine_death_as_transport(self):
        """跑批层：该签名不算传输死局（不吃传输重开预算、成绩行无前缀）。"""
        out = {"session_dir": str(_session_with_engine_death(self.tmp)),
               "reason": "确定性引擎失败（非传输）：kind='session-legacy' 未在 "
                         "render_policy.toml 声明去向"}
        self.assertFalse(runnermod._transport_death(out))


# ---------------------------------------------------------------------------
# P0.3 考题
# ---------------------------------------------------------------------------
class _RenderFailEndToEnd(BR.BenchRealBase):
    """P0.3 整链：确定性引擎死局只落一条成绩行（真引擎＋假端口）。

    剧本：首发局第一次模型调用即确定性死（渲染政策缺项形态）→ 无 diff →
    如实停。修前：死因被误标传输 → 重开两次 → 3 行成绩（死会话复读）；
    修后：不算传输死 → 不重开 → 恰 1 行成绩（每题一条有效成绩行）。
    """

    def test_engine_death_leaves_single_score_row(self):
        PROVIDERS.setdefault(_RenderFailProvider.name, _RenderFailProvider)
        with mock.patch.dict(PROVIDERS, {}):
            out = runnermod.run_real_iterative(self.bank, self.qid,
                                               provider=_RenderFailProvider.name,
                                               judge_retry_max=0)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)                 # 修前＝3 行
        self.assertNotIn("传输重试", str(rows[0].get("reason")), rows[0])
        self.assertEqual(rows[0].get("verdict"), "fail", rows[0])
        self.assertIn("确定性引擎失败", str(out.get("reason")), out)


class _ScriptedDeathProvider:
    """按调用序演剧本：第 1 枪结构化传输死（[http]），第 2 枪起确定性渲染死。

    事故形（复核席探针①）：渲染死发生在 provider.complete **之内**——网关先落
    model.requested 再调 complete（gateway.model_call）⇒ 任何 AGT-05 死都有
    requested≥1；「零模型输出」只能数 **model.responded**（本剧 responded=0）。
    """

    name = "scripted-death-provider@1"
    calls = 0

    def complete(self, request):
        type(self).calls += 1
        if type(self).calls == 1:
            from sihruntime.providers import TransportError
            raise TransportError("http", "HTTP 529: overloaded")
        raise RenderError("kind='session-legacy' 未在 render_policy.toml 声明去向"
                          "（失败关闭：装配单上的小节不许静默丢）")


class EngineDeathRestartSuppression(BR.BenchRealBase):
    """返工必修 1：P0.3 抑制面判据（零条 model.responded，非 requested）。

    事故形整链：首发局传输死（[http]，吃一次传输重开）→ 重开局（_restart=True）
    撞确定性渲染死。修前判据数的是 model.requested（重开局 requested=1 永真
    ⇒ 抑制分支不可达）→ 重开局照旧判卷、照旧落行、死因前缀还会二次叠加。
    """

    def test_restart_engine_death_suppresses_row_and_park(self):
        PROVIDERS.setdefault(_ScriptedDeathProvider.name, _ScriptedDeathProvider)
        _ScriptedDeathProvider.calls = 0
        with mock.patch.dict(PROVIDERS, {}):
            out = runnermod.run_real_iterative(self.bank, self.qid,
                                               provider=_ScriptedDeathProvider.name,
                                               judge_retry_max=0)
        # 首发局照旧落行（防误伤）——那行是传输死行。
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)                 # 修前＝2 行（重开局也落）
        self.assertEqual(rows[0].get("abort_kind"), "transport", rows[0])
        # 重开局回执：不判卷、不落成绩行，死因原文恰一次（不二次叠加前缀）。
        reason = str(out.get("reason"))
        self.assertIn("确定性引擎失败", reason, out)
        self.assertIn("不落成绩行", reason, out)
        self.assertEqual(reason.count("kind='session-legacy'"), 1, reason)
        # 重开局不 park（待续队列里只有首发局那一行）。
        queue = self.bench_root / "sessions" / "park-queue.ndjson"
        sids: set = set()
        if queue.is_file():
            sids = {json.loads(l).get("sid")
                    for l in queue.read_text(encoding="utf-8").splitlines()
                    if l.strip()}
        self.assertNotIn(out.get("session"), sids, sids)


if __name__ == "__main__":
    unittest.main()
