"""批87补六 考题——最终渲染不丢关键原文（smoke12 1252 根因批）。

工单（补六，**修最终渲染丢原文，不是再加提醒**）：

  smoke12 实测（1252 工件，会话 `s3bd0a8094a` turn209）：`model.rendered`
  的 `body_ref=94e98a59dd1538b0`，`history_total=64`／`history_kept=20`／
  `dropped_history=44`。但取回那一份**真正发出去的 HTTP body** 后看到：
    * `tools` = read_file／search／propose_patch／write_file／edit_file／
      run_probe／write_probe——**没有 expand**；
    * messages 里每条 `read_file` 结果都是
      「【已读过】src/marshmallow/utils.py 20-139（第 4 轮读过，文件未改…）
      内容不再重复；需要重看请换一段，或直接用 propose_patch 动手。」
      ——**一行源码正文都没有**；
    * 而 `search` 结果是**命中行**（`matches` 带 line/text），装配面那一侧
      的 `utils.py` 是**整文件 394 行**。

  病根（机械定位）：**取回通道不存在**。
    ① 批 14 的重复读去重把正文换成【已读过】占位（这是**有意**的省字节口径）；
    ② 长结果走指针卡（只带 preview）——**两者的设计都假定模型有 expand 可取回**；
    ③ 但 bench 跑批用的写作工牌 `[capability.writer]`
       （`runtime/agents/capabilities.toml`）**工具面里没有 expand**
       ⇒ 模型看得见「有原文但没送到眼前」，却**没有任何通道取回**
       ⇒ 反复说「看不到实际代码」（smoke12 1252 局的真实症状）。

  治法（**不加预算、不加阈值、不写题号／模型名规则、不改任何判定面**）：
  给写作工牌补上**既有的取回通道** `expand`（设备与 artifact/expand 纪律
  早就在位——批 5 起就有），并在章程里说清「占位／指针不是没有原文，
  用 expand 取回」。别名册 `agents.toml` 同批同值。

  考卷（**真端到端**）：长会话多轮重复读／搜索后，
    * 最终 `model.rendered` 的 body（**真 HTTP messages**）里含 MAGIC 原文
      **或** 模型能用 expand 取回且 **expand 实际在工具面**；
    * 不许只测装配 `payload_ref`（那不是模型真正看见的东西）。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime"), str(REPO / "runtime" / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.canon import sha16  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402

CAPS = REPO / "runtime" / "agents" / "capabilities.toml"
ALIAS = REPO / "runtime" / "agents" / "agents.toml"
MAGIC = "MAGIC_UTILS_BODY"


class WriterToolFaceExams(unittest.TestCase):
    """① 工牌面：写作工牌带取回通道（两本能力面册同值）。"""

    def test_60_writer_face_has_expand(self):
        """**写作工牌带 `expand`**（取回通道在位）。"""
        for path in (CAPS, ALIAS):
            text = path.read_text(encoding="utf-8")
            self.assertIn('"expand"', text,
                          f"{path.name} 的 writer 工牌没有 expand（取回通道缺失）")

    def test_61_books_agree(self):
        """**两本能力面册同值**（capabilities 为准、agents 为兼容别名）。"""
        import tomllib
        caps = tomllib.loads(CAPS.read_text(encoding="utf-8"))
        alias = tomllib.loads(ALIAS.read_text(encoding="utf-8"))
        c_writer = caps["capability"]["writer"]["tools"]
        a_writer = alias["agent"]["writer"]["tools"]
        self.assertIn("expand", c_writer)
        self.assertEqual(sorted(c_writer), sorted(a_writer),
                         "两本能力面册的 writer 工具面不一致")

    def test_62_no_new_threshold(self):
        """**本补六不加新阈值／不加预算**：只加工具面一支笔。"""
        import tomllib
        caps = tomllib.loads(CAPS.read_text(encoding="utf-8"))
        writer = caps["capability"]["writer"]
        budget = writer.get("budget_pointer")
        self.assertEqual(budget, "budget-policy:agent.writer",
                         "写作工牌的预算指针被动了（补六不许加预算）")
        self.assertEqual(writer.get("max_turns"), 0,
                         "写作工牌的轮数上限被动了（补六不许加阈值）")


class FinalRenderExams(unittest.TestCase):
    """② 真端到端：最终渲染体里原文没丢（且取回通道在工具面）。"""

    def _run(self, tools, turns=6, task="照指令干活"):
        """真引擎跑一轮剧本（重复读＋搜索穿插），返回渲染体与会话。"""
        from sihruntime import providers as providersmod
        from sihruntime.providers import PROVIDERS, _final, _tool

        seen: list[dict] = []

        class _Scripted:
            """剧本演员＋**真渲染器**（照批 2a 面：body 真渲染、行为仍确定性）。

            不套渲染器就没有 `last_body` ⇒ 引擎不落 `model.rendered` ⇒
            考不到「最终真正发出去的那份 body」——那正是本补六要保的面。
            """

            def __init__(self):
                self.last_body = ""
                self.last_body_hash = ""
                self.renderer_version = ""

            def complete(self, request: dict) -> dict:
                built = providersmod.render_request(request, "m")
                self.last_body = built["body"]
                self.last_body_hash = built["body_hash"]
                self.renderer_version = built["renderer_version"]
                seen.append(request)
                turn = int(request.get("turn") or 0)
                if turn >= turns - 1:
                    action = _final("收工")
                elif turn % 2 == 0:
                    action = _tool("read_file",
                                   {"path": "src/marshmallow/utils.py"})
                else:
                    action = _tool("search", {"glob": "src/marshmallow/*.py",
                                              "pattern": "from_iso_datetime"})
                action["dropped_history"] = built["dropped_history"]
                action["history_total"] = built["history_total"]
                action["history_kept"] = built["history_kept"]
                action["reshaped"] = built["reshaped"]
                action["renderer_version"] = built["renderer_version"]
                return action

        PROVIDERS["b87f-scripted"] = _Scripted
        td = Path(tempfile.mkdtemp(prefix="b87f-e2e-"))
        agents = td / "agents.toml"
        agents.write_text(
            "[agent.writer]\n"
            'charter = "写手：照指令干活。"\n'
            'provider = "b87f-scripted"\n'
            'model = "demo"\n'
            f"tools = {json.dumps(list(tools))}\n"
            "budget = { calls = 60, tokens = 0, context_tokens = 32000 }\n"
            f"max_turns = {turns + 4}\n", encoding="utf-8")
        plan = td / "plan.toml"
        plan.write_text(
            "[plan.p]\n"
            'description = "批87补六 生产渲染路径考题"\n\n'
            "[[plan.p.step]]\n"
            'id = "investigate"\n'
            'agent = "writer"\n'
            "needs = []\n", encoding="utf-8")
        wl = td / "legacy-whitelist.toml"
        wl.write_text('[[legacy]]\n'
                      f'task_sha16 = "{sha16(task)}"\n'
                      'why = "批87补六 夹具：旧式 str 任务"\n'
                      'signed_by = "test-b87f"\n', encoding="utf-8")
        repo = td / "repo"
        (repo / "src" / "marshmallow").mkdir(parents=True, exist_ok=True)
        (repo / "src" / "marshmallow" / "utils.py").write_text(
            f"def from_iso_datetime(value):\n    {MAGIC}\n    return value\n",
            encoding="utf-8")
        eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        with mock.patch.dict(os.environ,
                             {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create(task, plan_id="p", ctx=True)
        eng.advance(sid, max_steps=1)
        return seen, eng.session(sid)

    @staticmethod
    def _bodies(session) -> list[dict]:
        """账上全部渲染体（真 `model.rendered` → body 原文）。"""
        out: list[dict] = []
        for ev in session.ledger.events:
            if ev.get("type") != "model.rendered":
                continue
            payload = dict(ev.get("payload") or {})
            ref = str(payload.get("body_ref") or "")
            text = ""
            if ref:
                try:
                    obj = session.artifacts.get(ref)
                    text = obj if isinstance(obj, str) else json.dumps(
                        obj, ensure_ascii=False)
                except Exception:  # noqa: BLE001——取不到＝空（断言自会红）
                    text = ""
            payload["_body_text"] = text
            out.append(payload)
        return out

    def test_63_final_render_keeps_source_or_offers_expand(self):
        """**最终渲染体里原文没丢**（含 MAGIC 正文，或 expand 在工具面可取回）。"""
        tools = ["read_file", "search", "expand"]
        seen, session = self._run(tools)
        bodies = self._bodies(session)
        self.assertTrue(bodies, "会话账上没有 model.rendered（渲染面缺席）")
        last = bodies[-1]
        body_text = last["_body_text"]
        self.assertTrue(body_text, "最后一份渲染体取不回（body_ref 指空）")
        body = json.loads(body_text)
        messages = body.get("messages") or []
        names = [(t.get("function") or {}).get("name")
                 for t in (body.get("tools") or [])]
        self.assertIn("expand", names,
                      "最终渲染体的工具面里没有 expand（取回通道缺席）")
        # 取回通道在场时，模型**能**取回原文——真跑一次 expand 取回验证。
        content = "\n".join(str(m.get("content") or "") for m in messages)
        if MAGIC not in content:
            got = self._expand_roundtrip(session, last, tools)
            self.assertTrue(got, "expand 取不回原文（正文仍丢在模型眼前之外）")

    def _expand_roundtrip(self, session, rendered, agent_tools) -> bool:
        """用 body 里那支 expand **真取回一次原文**（走真网关：注入会话物件库）。

        口径照既有纪律：指针卡／占位都带 `artifact:` ref ⇒ expand 按 ref 取回；
        派生提示（【已读物】那两行）批87 已让它**如实报 gap** 并回 `origin_ref`
        ——本用例断言的是「模型有通道取得回原文」，故按 ref 取原文那一件。
        """
        body = json.loads(rendered["_body_text"])
        messages = body.get("messages") or []
        refs: list[str] = []
        for msg in messages:
            content = str(msg.get("content") or "")
            start = 0
            while True:
                idx = content.find("artifact:", start)
                if idx < 0:
                    break
                tail = content[idx:].split('"')[0].split(",")[0].split(" ")[0]
                tail = tail.rstrip("。；，,)")
                if tail.endswith(".json"):
                    refs.append(tail)
                start = idx + 1
        if not refs:
            return False
        from sihruntime.gateway import Gateway
        gw = Gateway(session.ledger, session.artifacts,
                     {"writer": {"id": "writer", "tools": list(agent_tools),
                                 "budget": {"calls": 10, "tokens": 0,
                                            "context_tokens": 4000}}},
                     session.dir / "work", require_approval=False)
        for ref in reversed(refs):
            try:
                got = gw.invoke("writer", "expand", {"ref": ref})
            except Exception:  # noqa: BLE001——取不回就换下一支 ref
                continue
            if MAGIC in json.dumps(got, ensure_ascii=False):
                return True
        return False

    def test_64_expand_in_writer_capability_face(self):
        """**生产工牌真的带 expand**（不是只在夹具里）。"""
        import tomllib
        caps = tomllib.loads(CAPS.read_text(encoding="utf-8"))
        tools = caps["capability"]["writer"]["tools"]
        self.assertIn("expand", tools,
                      "生产写作工牌没有 expand（生产路径仍在丢原文）")

    def test_65_no_new_threshold(self):
        """**判据面零改动**：本补六不碰任何判定面文件。"""
        import subprocess
        out = subprocess.run(
            ["git", "-C", str(REPO), "diff", "--name-only", "HEAD"],
            capture_output=True, text=True, check=False).stdout.split()
        judged = [f for f in out if f.startswith("runtime/sihruntime/convergence.py")
                  or f.startswith("runtime/sihruntime/liveness.py")
                  or f.startswith("runtime/sihruntime/gates.py")]
        self.assertEqual(judged, [], f"判据面被动了（补六不许改判定面）：{judged}")


if __name__ == "__main__":
    unittest.main()
