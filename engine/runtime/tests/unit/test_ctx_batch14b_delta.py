"""批 14B（止血加强）：重复读判重改「重叠增量」——同一文件同 sha，只回新增行段。

覆盖六件事：
  一 读 240-310 后读 240-320 → 只回 311-320（头一行 `【增量】`），账上
     `evidence.read.delivered=[[311,320]]`、`incremental:true`；
  二 再读 230-310（其余全被覆盖）→ 只回 230-239；
  三 读完全被覆盖的 250-300 → 批 14 的短提示 `【已读过】`，无正文，`delivered:[]`；
  四 文件内容改过（sha 变）→ 历史交付作废，第二次照常全量；
  五 新增只占请求的一小部分走增量，**只重叠 1 行**（新增 >60%）→ 走全文；
  六 夹具仓上整条链路真跑一遍：第二次读的入历史结果就是增量正文。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.devices import read_file as device_read_file  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

LINES = 420
SOURCE = "".join(f"row {i}: value = {i}\n" for i in range(1, LINES + 1))


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "x.py").write_text(SOURCE, encoding="utf-8")
    return repo


def _write_policy(tmp: Path, provider: str = "scripted-writer") -> tuple[Path, Path]:
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.writer]\n"
        'charter = "测试写手：读材料、交卷。"\n'
        f'provider = "{provider}"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 12, tokens = 200000, context_tokens = 32000 }\n"
        "max_turns = 8\n", encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.p]\n"
        'description = "批 14B 增量夹具"\n'
        "[[plan.p.step]]\n"
        'id = "investigate"\n'
        'agent = "writer"\n'
        "needs = []\n", encoding="utf-8")
    return agents, plan


AGENT = {"id": "writer", "tools": ["read_file", "dump"],
         "budget": {"calls": 100}}
STEP = {"id": "investigate"}


def _read(eng: Engine, sess, args: dict, turn: int) -> dict:
    """按引擎的派发顺序走一趟：判重 → （没命中才）设备全量 → 落账。"""
    got = eng._dedup_read(sess, AGENT, STEP, turn, "read_file", args)
    if got is None:
        got = device_read_file(sess.work, args["path"],
                               args.get("start"), args.get("end"))
    return eng._after_tool(sess, AGENT, STEP, turn, "read_file", args, got)


def _reads(sess) -> list[dict]:
    return [e["payload"] for e in sess.ledger.events
            if e["type"] == "evidence.read"]


class _Session:
    def __init__(self, tmp: Path):
        self.tmp = tmp
        repo = _make_repo(tmp)
        agents, plan = _write_policy(tmp)
        self.eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                          demo_src=repo)
        sid = self.eng.create("修 src/x.py", plan_id="p", arm="C", ctx=False)
        self.sess = self.eng.session(sid)
        self.path = self.sess.work / "src" / "x.py"


class DeltaRead(unittest.TestCase):
    def test_overlap_returns_only_new_lines(self):
        """读 240-310 后再读 240-320 → 只回 311-320，且有 `【增量】` 头。"""
        with tempfile.TemporaryDirectory() as tmp:
            w = _Session(Path(tmp))
            first = _read(w.eng, w.sess, {"path": "src/x.py",
                                          "start": 240, "end": 310}, 1)
            self.assertIn("row 240: value = 240", first["text"])
            second = _read(w.eng, w.sess, {"path": "src/x.py",
                                           "start": 240, "end": 320}, 2)
            text = second["text"]
            self.assertTrue(text.startswith("【增量】src/x.py 本次新增 311-320"),
                            text[:80])
            self.assertIn("row 311: value = 311", text)
            self.assertIn("row 320: value = 320", text)
            # 已读过的 240-310 一行都不再给。
            self.assertNotIn("row 240: value = 240", text)
            self.assertNotIn("row 310: value = 310", text)
            self.assertTrue(second.get("incremental"))

            rows = _reads(w.sess)
            self.assertEqual(rows[0]["delivered"], [[240, 310]], rows[0])
            self.assertFalse(rows[0].get("incremental"))
            self.assertEqual(rows[1]["delivered"], [[311, 320]], rows[1])
            self.assertTrue(rows[1]["incremental"])

    def test_partial_overlap_returns_head_gap(self):
        """再读 230-310 → 只回 230-239（其余全被覆盖）。"""
        with tempfile.TemporaryDirectory() as tmp:
            w = _Session(Path(tmp))
            _read(w.eng, w.sess, {"path": "src/x.py", "start": 240, "end": 310}, 1)
            _read(w.eng, w.sess, {"path": "src/x.py", "start": 240, "end": 320}, 2)
            third = _read(w.eng, w.sess, {"path": "src/x.py",
                                          "start": 230, "end": 310}, 3)
            text = third["text"]
            self.assertTrue(text.startswith("【增量】src/x.py 本次新增 230-239"),
                            text[:80])
            self.assertIn("row 230: value = 230", text)
            self.assertIn("row 239: value = 239", text)
            self.assertNotIn("row 240: value = 240", text)
            self.assertEqual(_reads(w.sess)[2]["delivered"], [[230, 239]])

    def test_fully_covered_returns_short_notice(self):
        """读已被完全覆盖的 250-300 → 短提示，无正文。"""
        with tempfile.TemporaryDirectory() as tmp:
            w = _Session(Path(tmp))
            _read(w.eng, w.sess, {"path": "src/x.py", "start": 240, "end": 310}, 1)
            notice = _read(w.eng, w.sess, {"path": "src/x.py",
                                           "start": 250, "end": 300}, 2)
            text = notice["text"]
            self.assertIn("【已读过】src/x.py 250-300", text)
            self.assertIn("文件未改", text)
            self.assertNotIn("【增量】", text)
            self.assertNotIn("row 250: value = 250", text)
            self.assertNotIn("row 300: value = 300", text)
            self.assertTrue(notice.get("repeated"))
            self.assertEqual(_reads(w.sess)[1]["delivered"], [])
            self.assertFalse(_reads(w.sess)[1].get("incremental"))

    def test_changed_file_gives_full_text_again(self):
        """文件内容改过（sha 变）→ 历史交付作废，第二次全量返回。"""
        with tempfile.TemporaryDirectory() as tmp:
            w = _Session(Path(tmp))
            _read(w.eng, w.sess, {"path": "src/x.py", "start": 240, "end": 310}, 1)
            w.path.write_text(SOURCE.replace("row 300", "row 300 改过了"),
                              encoding="utf-8")
            second = _read(w.eng, w.sess, {"path": "src/x.py",
                                           "start": 240, "end": 310}, 2)
            text = second["text"]
            self.assertNotIn("【增量】", text)
            self.assertNotIn("【已读过】", text)
            self.assertIn("row 240: value = 240", text)
            self.assertIn("row 300 改过了: value = 300", text)
            self.assertFalse(second.get("incremental"))
            # 文件变了：新账的 delivered 是整段（全量），旧账作废。
            self.assertEqual(_reads(w.sess)[1]["delivered"], [[240, 310]])

    def test_one_line_overlap_falls_back_to_full_text(self):
        """只重叠 1 行（新增 >60%）→ 走全文，不拼零碎增量。"""
        with tempfile.TemporaryDirectory() as tmp:
            w = _Session(Path(tmp))
            _read(w.eng, w.sess, {"path": "src/x.py", "start": 1, "end": 40}, 1)
            second = _read(w.eng, w.sess, {"path": "src/x.py",
                                           "start": 40, "end": 100}, 2)
            text = second["text"]
            self.assertNotIn("【增量】", text)
            self.assertIn("row 40: value = 40", text)
            self.assertIn("row 100: value = 100", text)
            self.assertFalse(second.get("incremental"))
            self.assertEqual(_reads(w.sess)[1]["delivered"], [[40, 100]])


class _DeltaReader:
    """真跑一遍引擎：读 10-20，再读 10-25（重叠），然后交卷。"""

    SEEN: list[list[str]] = []

    def complete(self, request: dict) -> dict:
        reads = [h for h in (request.get("history") or [])
                 if h.get("tool") == "read_file"]
        _DeltaReader.SEEN.append([str((h.get("result") or {}).get("text", ""))
                                  for h in reads])
        if not reads:
            return _tool("read_file", {"path": "src/x.py", "start": 10, "end": 20})
        if len(reads) == 1:
            return _tool("read_file", {"path": "src/x.py", "start": 10, "end": 25})
        return _final("增量读完，交卷")


PROVIDERS["test-b14b-delta"] = _DeltaReader


class DeltaThroughEngine(unittest.TestCase):
    def test_increment_reaches_model_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            agents, plan = _write_policy(tmp, "test-b14b-delta")
            _DeltaReader.SEEN.clear()
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            sid = eng.create("修 src/x.py", plan_id="p", arm="C", ctx=False)
            sess = eng.session(sid)
            self.assertEqual(eng.state(sid)["done"], "completed")
            rows = _reads(sess)
            self.assertEqual(len(rows), 2, rows)
            self.assertEqual(rows[0]["delivered"], [[10, 20]])
            self.assertEqual(rows[1]["delivered"], [[21, 25]])
            self.assertTrue(rows[1]["incremental"])
            # 第二次读真进了模型历史的 tool 结果：只有新增行，带增量头。
            second = _DeltaReader.SEEN[-1][1]
            self.assertTrue(second.startswith("【增量】src/x.py 本次新增 21-25"),
                            second[:80])
            self.assertIn("row 21: value = 21", second)
            self.assertIn("row 25: value = 25", second)
            self.assertNotIn("row 10: value = 10", second)
            self.assertNotIn("row 20: value = 20", second)


if __name__ == "__main__":
    unittest.main()
