"""批 8B：preflight（零模型）＋定位卡（CTX-20）＋读数留段（CTX-21）。

覆盖七件事：
  一 失败测试仓上 preflight 真跑一次、抽 stack，且工作树字节不变（缓存已清）；
  二 定位条目 ≤3、带 path／symbol／lineno／span，且不含测试名与期望值；
  三 read_file／dump／expand 成功返回带 span（行段＋整份文件 sha）；
  四 定位卡超 120 token 自动转指针卡，装配不整单死；
  五 缺 derivation 的 locator 被装配器拒（批 8A 的执法面）；
  六 preflight 不调模型；evidence.required 早于 investigate；写手 notices 不含堆栈路径；
     locator 进了装配单（derivation=ev:<source_run>）且 plan.task.ctx 有 q 绑定；
  七 缺 span 的读数记 invalid，比例单列、不崩。
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.devices import (  # noqa: E402
    _git_porcelain, _tree_digest, expand, locator_entries, preflight, read_file,
)
from sihruntime.engine import Engine, Session, fold  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

ALLOWED_REASONS = {"堆栈命中", "同文件符号", "导入邻居"}


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _make_repo(tmp: Path, git: bool = False) -> Path:
    """失败堆栈真的指向 src/x.py（x 里抛异常，不是只有断言失败行）。"""
    repo = tmp / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "x.py").write_text(
        "def value():\n    raise ValueError('boom')\n", encoding="utf-8")
    (repo / "test_x.py").write_text(
        "import unittest\n\nfrom src.x import value\n\n\n"
        "class TestX(unittest.TestCase):\n"
        "    def test_value(self):\n"
        "        self.assertEqual(value(), 2)\n\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n",
        encoding="utf-8")
    if git:
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "config", "user.name", "fixture")
        _git(repo, "config", "user.email", "fixture@localhost")
        (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n.pytest_cache/\n",
                                         encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "fixture")
    return repo


class PreflightDevice(unittest.TestCase):
    def test_stack_and_tree_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), git=True)
            before = _tree_digest(repo)
            result = preflight(repo)
            self.assertFalse(result["passed"])
            self.assertTrue(result["clean"])
            self.assertEqual(result["tree_sha"], _tree_digest(repo))
            self.assertEqual(result["tree_sha"], before,
                             "预检不许改工作树字节")
            self.assertEqual(_git_porcelain(repo), "",
                             "git status 不许被预检弄脏")

            stack = result["stack"]
            self.assertTrue(stack, result)
            paths = [row["path"] for row in stack]
            self.assertIn("src/x.py", paths)
            row = next(r for r in stack if r["path"] == "src/x.py")
            self.assertEqual(row["symbol"], "value")
            self.assertEqual(row["lineno"], 2)
            self.assertFalse((repo / ".pytest_cache").exists())
            self.assertFalse(list(repo.rglob("__pycache__")))

    def test_locator_entries_shape_and_no_test_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp))
            result = preflight(repo)
            entries = locator_entries(result["frames"])
            self.assertTrue(entries, result["frames"])
            self.assertLessEqual(len(entries), 3)
            for entry in entries:
                self.assertEqual(set(entry),
                                 {"path", "symbol", "lineno", "span", "reason"})
                self.assertTrue(entry["path"] and entry["symbol"])
                self.assertGreaterEqual(entry["lineno"], 1)
                self.assertGreaterEqual(entry["span"][0], 1)
                self.assertLessEqual(entry["span"][1] - entry["span"][0] + 1, 60)
                self.assertIn(entry["reason"], ALLOWED_REASONS)
                self.assertEqual(entry["reason"], "堆栈命中")
            blob = json.dumps(entries, ensure_ascii=False)
            # 卡是方向不是答案：测试名／期望值不许出现。
            self.assertNotIn("test_x", blob)
            self.assertNotIn("TestX", blob)
            self.assertNotIn("assertEqual", blob)
            self.assertNotIn("test_value", blob)


class ReadSpan(unittest.TestCase):
    def test_read_file_and_expand_return_span(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            work = tmp / "work"
            work.mkdir()
            text = "def value():\n    raise ValueError('boom')\n"
            (work / "x.py").write_text(text, encoding="utf-8")

            got = read_file(work, "x.py", 1, 2)
            span = got["span"]
            self.assertEqual((span["start"], span["end"], span["total_lines"]),
                             (1, 2, 2))
            self.assertEqual(span["file_sha"], got["sha"])
            self.assertEqual(got["span_basis"], "ranged")

            whole = read_file(work, "x.py")
            self.assertEqual(whole["span"]["start"], 1)
            self.assertEqual(whole["span"]["end"], 2)
            self.assertEqual(whole["span_basis"], "whole-file")

            art = Artifacts(tmp / "artifacts")
            digest = art.put({"text": text})
            out = expand(work, f"artifact:{digest}.json", 1, 2, store=art)
            self.assertEqual(out["span"]["start"], 1)
            self.assertEqual(out["span"]["end"], 2)
            self.assertEqual(out["span"]["total_lines"], 2)
            self.assertEqual(out["span"]["file_sha"], out["sha"])
            self.assertEqual(out["span_basis"], "artifact-doc")


class LocatorSection(unittest.TestCase):
    def _entries(self, wide: bool = False) -> list[dict]:
        if not wide:
            return [{"path": "src/x.py", "symbol": "value", "lineno": 2,
                     "span": [1, 2], "reason": "堆栈命中"}]
        return [{"path": "src/" + "a" * 90 + f"{i}.py", "symbol": "f" * 90,
                 "lineno": 10, "span": [9, 10], "reason": "堆栈命中"}
                for i in range(3)]

    def test_over_unit_turns_pointer_not_whole_death(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            art = Artifacts(tmp / "artifacts")
            entries = self._entries(wide=True)
            sec = ctxmod.locator_section(entries, "0123456789abcdef", art)
            self.assertGreater(sec["tokens"], ctxmod.LOCATOR_UNIT_TOKENS)
            self.assertEqual(sec["mode"], "pointer")
            self.assertTrue(sec["ref"].startswith("artifact:"))
            self.assertEqual(sec["derivation"], "ev:0123456789abcdef")

            agent = {"id": "writer", "charter": "写手", "tools": [],
                     "budget": {"calls": 1, "tokens": 1000,
                                "context_tokens": 8000}}
            built = ctxmod.assemble_for_turn(
                agent=agent, task="t", history=[], session="s", turn=0,
                step="investigate", artifacts_dir=tmp / "artifacts",
                budget=8000, store=art,
                locators={"entries": entries, "source_run": "0123456789abcdef"},
                ctx_binding={"instance": "s", "session": "s", "turn": 0,
                             "actor": "writer", "step": "investigate",
                             "arm": "C", "event_sha256": "0" * 64,
                             "source_run": "0123456789abcdef"})
            cards = [c for c in built["blob"]["sections"]
                     if c["kind"] == "locator"]
            self.assertEqual(len(cards), 1, built["blob"]["sections"])
            self.assertEqual(cards[0]["mode"], "pointer")
            self.assertEqual(cards[0]["derivation"], "ev:0123456789abcdef")
            self.assertEqual(built["request"]["locator"]["derivation"],
                             "ev:0123456789abcdef")

    def test_missing_derivation_rejected(self):
        mod = ctxmod._assembler()
        reg = ctxmod.registry()
        with tempfile.TemporaryDirectory() as tmp:
            art = Path(tmp) / "artifacts"
            art.mkdir()
            plan = {"task": {"budget": 8000, "agent": "writer", "round": 0},
                    "section": [
                        {"id": "charter:writer", "kind": "charter", "tokens": 4,
                         "source": "agents.toml", "content": "写手"},
                        {"id": "locator:0123456789abcdef", "kind": "locator",
                         "tokens": 20, "source": "evidence.required",
                         "content": "src/x.py:value:2 [1-2] 堆栈命中"},
                    ]}
            mod.declare_slots(plan, reg)
            with self.assertRaises(mod.AssembleError) as ctx:
                mod.assemble(plan, reg, art, allow_foreign=True)
            self.assertIn("derivation", str(ctx.exception))
            self.assertIn("CTX-20", str(ctx.exception))


class _LocatorProvider:
    """零模型预检后：第一轮按定位卡读，第二轮交卷。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _LocatorProvider.CAPTURED.append({
            "notices": list(request.get("notices") or []),
            "locator": request.get("locator"),
        })
        if not any(h.get("tool") == "read_file"
                   for h in (request.get("history") or [])):
            text = (request.get("locator") or {}).get("text", "")
            path = text.split(":", 1)[0] if ":" in text else "src/x.py"
            return _tool("read_file", {"path": path, "start": 1, "end": 5})
        return _final("按卡读完，交卷")


PROVIDERS["test-b8b-locator"] = _LocatorProvider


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
        'provider = "test-b8b-locator"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 5, tokens = 10000, context_tokens = 8000 }\n"
        "max_turns = 2\n",
        encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.p]\n"
        'description = "批 8B 预检链路"\n\n'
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


class EnginePreflight(unittest.TestCase):
    def test_zero_model_evidence_before_investigate_and_locator_in_ctx(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            agents, plan = _write_policy(tmp)
            _LocatorProvider.CAPTURED.clear()
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            sid = eng.create("修 src/x.py", plan_id="p", arm="C", ctx=True)
            st = eng.state(sid)
            sess = eng.session(sid)
            self.assertEqual(st["done"], "completed")
            self.assertEqual(self._of(sess, "task.failed"), [])

            # preflight 是零模型步：账上没有任何 preflight 的 model.requested。
            actors = [e["payload"]["actor"] for e in sess.ledger.events
                      if e["type"] == "model.requested"]
            self.assertNotIn("preflight", actors)
            self.assertEqual(set(actors), {"writer"})

            kinds = [e["type"] for e in sess.ledger.events]
            req_i = kinds.index("evidence.required")
            inv_i = next(i for i, e in enumerate(sess.ledger.events)
                         if e["type"] == "step.started"
                         and e["payload"].get("step") == "investigate")
            self.assertLess(req_i, inv_i, "证据必须先于 investigate")

            required = self._of(sess, "evidence.required")[0]
            self.assertEqual(required["audience"], "builder")
            self.assertTrue(required["stack"])
            self.assertTrue(required["locator"])
            self.assertTrue(required["source_run"])

            # 写手的 notices 不许带堆栈路径（audience=builder 已挡在差集外）。
            for row in _LocatorProvider.CAPTURED:
                for note in row["notices"]:
                    self.assertNotIn("src/x.py", note)
                    self.assertNotIn("test_x.py", note)

            # 卡进了装配单：derivation 绑本会话预检事件，request 里也有。
            built_loc = [r["locator"] for r in _LocatorProvider.CAPTURED if r["locator"]]
            self.assertTrue(built_loc, _LocatorProvider.CAPTURED)
            self.assertEqual(built_loc[0]["derivation"],
                             f"ev:{required['source_run']}")
            self.assertIn("src/x.py", built_loc[0]["text"])

            ctx_ev = self._of(sess, "context.assembled")[0]
            blob = sess.artifacts.get(ctx_ev["ctx_ref"])
            locator_cards = [s for s in blob["sections"]
                             if s["kind"] == "locator"]
            self.assertEqual(len(locator_cards), 1, blob["sections"])
            self.assertEqual(locator_cards[0]["derivation"],
                             f"ev:{required['source_run']}")
            plan_obj = sess.artifacts.get(ctx_ev["plan_ref"])
            ctx_binding = plan_obj["task"]["ctx"]
            for key in ("instance", "session", "turn", "actor", "step", "arm",
                        "event_sha256", "source_run"):
                self.assertIn(key, ctx_binding)
            self.assertEqual(ctx_binding["source_run"], required["source_run"])

            # 读数留段：成功读带 span；没有 invalid。
            reads = self._of(sess, "evidence.read")
            self.assertTrue(reads, "按卡读须留 evidence.read")
            self.assertTrue(all(p.get("span") for p in reads), reads)
            self.assertFalse(any(p.get("invalid") for p in reads), reads)
            self.assertEqual(st["read_span"]["invalid"], 0)

            self.assertTrue(eng.replay(sid)["ok"], eng.replay(sid)["problems"])

    @staticmethod
    def _of(sess, kind: str):
        return [e["payload"] for e in sess.ledger.events if e["type"] == kind]


class ReadSpanStats(unittest.TestCase):
    def test_missing_span_is_invalid_and_rate_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            s = Session(tmp / "s", Artifacts(tmp / "artifacts"))
            ledger = s.ledger
            ledger.append("session.opened", {"task": "t", "plan": "p"})
            ledger.append("evidence.read", {
                "actor": "writer", "path": "a.py", "tool": "read_file",
                "span": {"start": 1, "end": 2, "total_lines": 2,
                         "file_sha": "0123456789abcdef"}})
            ledger.append("evidence.read", {
                "actor": "writer", "path": "b.py", "tool": "read_file",
                "invalid": True})
            st = fold(s)
            self.assertEqual(st["read_span"]["total"], 2)
            self.assertEqual(st["read_span"]["invalid"], 1)
            self.assertAlmostEqual(st["read_span"]["invalid_rate"], 0.5)


if __name__ == "__main__":
    unittest.main()
