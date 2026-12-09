"""批 9：定位卡从「只有测试帧」扩散到被测源码（一跳、静态、零模型）。

覆盖五件事：
  一 夹具仓 `pkg/mod.py:f`（测试 import 并调用后断言失败）→ preflight 的
     locator 必须含 `pkg/mod.py:f`，reason="导入邻居"；
  二 无 import 的失败测试 → locator 为空（测试名永远不进卡）；
  三 可扩散符号 >3 → 截断到 LOCATOR_MAX_ENTRIES 条；
  四 排序与安全：直接被调用 > 只被导入；条目只有 path／symbol／lineno／span／
     reason，没有测试名、断言文本、期望值；标准库／第三方不进卡；
  五 引擎链路：堆栈只有测试帧时，写手的 request 里仍有 locator 卡并指向源码。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.devices import (  # noqa: E402
    LOCATOR_MAX_ENTRIES, import_neighbor_entries, locator_entries, preflight,
)
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

ENTRY_KEYS = {"path", "symbol", "lineno", "span", "reason"}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_repo(tmp: Path, *, mod: str, test: str, name: str = "test_x.py") -> Path:
    repo = tmp / "repo"
    (repo / "pkg").mkdir(parents=True, exist_ok=True)
    _write(repo / "pkg" / "__init__.py", "")
    _write(repo / "pkg" / "mod.py", mod)
    _write(repo / "test" / name, test)
    return repo


# 夹具一：被测源码只有两行，测试 import 后调用再断言失败（堆栈顶端是测试）。
MOD_ONE = "def f():\n    return 1\n"
TEST_ONE = ("from pkg.mod import f\n\n\n"
            "def test_x():\n"
            "    assert f() == 2\n")


class DiffusionFixture(unittest.TestCase):
    def test_locator_contains_source_symbol(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test=TEST_ONE)
            result = preflight(repo)
            self.assertFalse(result["passed"])
            # 堆栈只有测试帧：这正是批 8 卡为空的那种真仓失败。
            self.assertTrue(result["frames"])
            self.assertTrue(all(f["selectable"] is False for f in result["frames"]),
                            result["frames"])

            entries = result["locator"]
            self.assertTrue(entries, "堆栈只有测试帧时定位卡不许为空")
            hit = [e for e in entries
                   if e["path"] == "pkg/mod.py" and e["symbol"] == "f"]
            self.assertEqual(len(hit), 1, entries)
            self.assertEqual(hit[0]["reason"], "导入邻居")
            self.assertLessEqual(hit[0]["span"][1] - hit[0]["span"][0] + 1, 60)
            self.assertEqual(set(hit[0]), ENTRY_KEYS)

            blob = json.dumps(entries, ensure_ascii=False)
            for banned in ("test_x", "assert", "== 2", "pytest"):
                self.assertNotIn(banned, blob)

    def test_no_import_means_empty_locator(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(
                Path(tmp), mod=MOD_ONE,
                test="def test_y():\n    assert 1 == 2\n", name="test_y.py")
            result = preflight(repo)
            self.assertFalse(result["passed"])
            self.assertEqual(result["locator"], [],
                             "没有 import 就没有扩散源，卡必须为空")

    def test_stdlib_and_third_party_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(
                Path(tmp), mod=MOD_ONE,
                test=("import json\nimport unittest\nfrom unittest import TestCase\n"
                      "from pkg.mod import f\n\n\n"
                      "class T(TestCase):\n"
                      "    def test_x(self):\n"
                      "        self.assertEqual(f(), 2)\n"))
            result = preflight(repo)
            paths = [e["path"] for e in result["locator"]]
            self.assertIn("pkg/mod.py", paths)
            self.assertTrue(all(not p.startswith("unittest") for p in paths))
            self.assertEqual(len(result["locator"]), 1, result["locator"])

    def test_more_than_three_is_truncated(self):
        defs = "".join(f"def f{i}():\n    return {i}\n\n\n" for i in range(1, 6))
        names = ", ".join(f"f{i}" for i in range(1, 6))
        # 每个调用都要求一个错值：测试真失败，五条都被调用，才轮得到截断。
        calls = "\n".join(f"    assert f{i}() == 0" for i in range(1, 6))
        test = (f"from pkg.mod import {names}\n\n\n"
                f"def test_many():\n{calls}\n")
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=defs, test=test, name="test_many.py")
            result = preflight(repo)
            entries = result["locator"]
            self.assertEqual(len(entries), LOCATOR_MAX_ENTRIES, entries)
            self.assertEqual([e["symbol"] for e in entries], ["f1", "f2", "f3"])

    def test_called_symbols_rank_before_imported_only(self):
        # g 定义在前、f 定义在后；测试只调用 f，故 f 必须排第一。
        mod = ("def g():\n    return 0\n\n\ndef f():\n    return 1\n")
        test = ("from pkg.mod import g, f\n\n\n"
                "def test_x():\n"
                "    assert f() == 2\n")
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=mod, test=test)
            result = preflight(repo)
            symbols = [e["symbol"] for e in result["locator"]]
            self.assertEqual(symbols[:2], ["f", "g"], result["locator"])

    def test_plain_import_and_attribute_call(self):
        mod = ("def h():\n    return 0\n\n\ndef f():\n    return 1\n")
        test = ("import pkg.mod as m\n\n\n"
                "def test_x():\n"
                "    assert m.f() == 2\n")
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=mod, test=test)
            result = preflight(repo)
            self.assertEqual([e["symbol"] for e in result["locator"]], ["f"])

    def test_relative_import(self):
        mod = "def f():\n    return 1\n"
        repo = Path(tempfile.mkdtemp()) / "repo"
        (repo / "pkg").mkdir(parents=True)
        _write(repo / "pkg" / "__init__.py", "")
        _write(repo / "pkg" / "mod.py", mod)
        _write(repo / "pkg" / "test" / "__init__.py", "")
        _write(repo / "pkg" / "test" / "test_rel.py",
               "from ..mod import f\n\n\ndef test_x():\n    assert f() == 2\n")
        result = preflight(repo)
        self.assertIn(("pkg/mod.py", "f"),
                      [(e["path"], e["symbol"]) for e in result["locator"]])

    def test_no_test_frames_means_no_diffusion(self):
        frames = [{"path": "src/x.py", "lineno": 2, "symbol": "value",
                   "origin": "unittest", "start": 1, "end": 2,
                   "selectable": True, "rank": 0}]
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test=TEST_ONE)
            self.assertEqual(import_neighbor_entries(repo, frames), [])
            # root 传入时堆栈帧照旧保留（源帧本来就比扩散更直接）。
            entries = locator_entries(frames, root=repo)
            self.assertEqual(entries[0]["path"], "src/x.py")
            self.assertEqual(entries[0]["reason"], "堆栈命中")


class _CardProvider:
    """第一轮按定位卡读源码，第二轮交卷。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _CardProvider.CAPTURED.append({
            "notices": list(request.get("notices") or []),
            "locator": request.get("locator"),
        })
        if not any(h.get("tool") == "read_file"
                   for h in (request.get("history") or [])):
            text = (request.get("locator") or {}).get("text", "")
            path = text.split(":", 1)[0] if ":" in text else "pkg/mod.py"
            return _tool("read_file", {"path": path, "start": 1, "end": 5})
        return _final("按卡读完，交卷")


PROVIDERS["test-b9-locator"] = _CardProvider


def _write_policy(tmp: Path) -> tuple[Path, Path]:
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.preflight]\n"
        'charter = "零模型预检工"\n'
        'provider = "scripted-writer"\n'
        'model = "demo"\n'
        'tools = ["preflight"]\n'
        "budget = { calls = 2, tokens = 100, context_tokens = 1000 }\n"
        "max_turns = 1\n\n"
        "[agent.writer]\n"
        'charter = "写手：开工会给你一张定位卡（locator），按卡先读。"\n'
        'provider = "test-b9-locator"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 5, tokens = 10000, context_tokens = 8000 }\n"
        "max_turns = 2\n",
        encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.p]\n"
        'description = "批 9 定位卡扩散链路"\n\n'
        "[[plan.p.step]]\n"
        'id = "preflight"\n'
        'agent = "preflight"\n'
        'tool = "preflight"\n'
        "needs = []\n\n"
        "[[plan.p.step]]\n"
        'id = "investigate"\n'
        'agent = "writer"\n'
        'needs = ["preflight"]\n',
        encoding="utf-8")
    return agents, plan


class EngineDiffusedCard(unittest.TestCase):
    def test_writer_gets_card_and_reads_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp, mod=MOD_ONE, test=TEST_ONE)
            agents, plan = _write_policy(tmp)
            _CardProvider.CAPTURED.clear()
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            sid = eng.create("修 pkg/mod.py", plan_id="p", arm="C", ctx=True)
            st = eng.state(sid)
            sess = eng.session(sid)
            self.assertEqual(st["done"], "completed")
            self.assertEqual(
                [e["payload"] for e in sess.ledger.events
                 if e["type"] == "task.failed"], [])

            required = [e["payload"] for e in sess.ledger.events
                        if e["type"] == "evidence.required"][0]
            self.assertEqual(required["audience"], "builder")
            self.assertTrue(required["locator"])
            self.assertIn(("pkg/mod.py", "f"),
                          [(e["path"], e["symbol"])
                           for e in required["locator"]])

            # 卡真的发给了写手，且指向源码不是测试文件。
            cards = [r["locator"] for r in _CardProvider.CAPTURED
                     if r["locator"]]
            self.assertTrue(cards)
            self.assertIn("pkg/mod.py:f", cards[0]["text"])
            self.assertNotIn("test_x", cards[0]["text"])

            blob = sess.artifacts.get([e["payload"] for e in sess.ledger.events
                                       if e["type"] == "context.assembled"][0]["ctx_ref"])
            locator_cards = [s for s in blob["sections"]
                             if s["kind"] == "locator"]
            self.assertEqual(len(locator_cards), 1, blob["sections"])
            self.assertEqual(locator_cards[0]["mode"], "inline")
            self.assertEqual(locator_cards[0]["derivation"],
                             f"ev:{required['source_run']}")
            # 账上不抄卡面；条目原文在装配单里（plan_ref），可复核。
            ctx_ev = [e["payload"] for e in sess.ledger.events
                      if e["type"] == "context.assembled"][0]
            plan_obj = sess.artifacts.get(ctx_ev["plan_ref"])
            loc_secs = [s for s in plan_obj["section"]
                        if s["kind"] == "locator"]
            self.assertEqual(len(loc_secs), 1, plan_obj["section"])
            self.assertIn("pkg/mod.py:f", loc_secs[0]["content"])

            # 写手按卡读的是源码文件：evidence.read 有 span、不记 invalid。
            reads = [e["payload"] for e in sess.ledger.events
                     if e["type"] == "evidence.read"]
            self.assertTrue(reads)
            self.assertEqual(reads[0]["path"], "pkg/mod.py")
            self.assertTrue(all(r.get("span") for r in reads))
            self.assertEqual(st["read_span"]["invalid"], 0)

            self.assertTrue(eng.replay(sid)["ok"], eng.replay(sid)["problems"])


class CardSafety(unittest.TestCase):
    def test_entries_have_no_answer_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=MOD_ONE, test=TEST_ONE)
            result = preflight(repo)
            for entry in result["locator"]:
                self.assertEqual(set(entry), ENTRY_KEYS)
                self.assertEqual(entry["reason"], "导入邻居")
                self.assertGreaterEqual(entry["span"][0], 1)
                self.assertLessEqual(entry["span"][1] - entry["span"][0] + 1,
                                     60)
            text = ctxmod.locator_text(result["locator"])
            self.assertIn("pkg/mod.py:f", text)
            for banned in ("test_x", "assert", "2", "pytest"):
                if banned == "2":
                    continue  # 行段数字是坐标不是期望值
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
