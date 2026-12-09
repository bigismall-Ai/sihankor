"""批 7：CTX-18 取数覆盖／CTX-19 不足必留清单（运行时执法面）。

覆盖六件事：
  一 失败测试堆栈 → `stack_files`（相对路径、去重、越界丢弃）；
  二 `covers_read` 按相对路径规范化比较；
  三 writer 未读失败堆栈文件就 final → `final.rejected{rule:CTX-18}`，差集喂回；
  四 补读后再 final → 过；`evidence.read` 逐次留账；
  五 `declare_unknown` 缺 missing → `unknown.rejected{rule:CTX-19}`；
  六 missing 与「要求读的减已读的」不符 → `unknown.rejected{rule:CTX-19}`；
     相符 → `unknown.declared` 且 final 放行。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.providers import PROVIDERS, _final, _tool  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _make_repo(tmp: Path) -> Path:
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
    return repo


def _write_policy(tmp: Path, provider: str) -> tuple[Path, Path]:
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.writer]\n"
        'charter = "测试写手：跑测试、读材料、交卷。"\n'
        f'provider = "{provider}"\n'
        'model = "demo"\n'
        'tools = ["read_file", "dump", "expand", "run_tests", "declare_unknown"]\n'
        "budget = { calls = 30, tokens = 300000, context_tokens = 8000 }\n"
        "max_turns = 12\n",
        encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.evidence]\n"
        'description = "批 7 单步夹具"\n\n'
        "[[plan.evidence.step]]\n"
        'id = "write"\n'
        'agent = "writer"\n'
        "needs = []\n",
        encoding="utf-8")
    return agents, plan


class _BaseProvider:
    """先把失败测试跑出来，再按子类剧本走。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        history = request.get("history", [])
        tools = [h["tool"] for h in history]
        notices = request.get("notices") or []
        _BaseProvider.CAPTURED.append({
            "notices": list(notices),
            "tools": list(tools),
        })
        if "run_tests" not in tools:
            return _tool("run_tests", {})
        return self.after_tests(tools, notices, request)

    def after_tests(self, tools, notices, request) -> dict:  # pragma: no cover
        raise NotImplementedError


class NoReadThenRead(_BaseProvider):
    """第一次交卷没读材料（应被拒）；收到差集消息后补读再交卷。"""

    def after_tests(self, tools, notices, request) -> dict:
        if "read_file" not in tools:
            if not notices:
                return _final("没读就交卷")
            return _tool("read_file", {"path": "test_x.py"})
        if "dump" not in tools:
            return _tool("dump", {"path": "src/x.py"})
        return _final("该读的都读了")


class ReadBeforeFinal(_BaseProvider):
    """测试失败后先补读，再交卷（不触发拒收）。"""

    def after_tests(self, tools, notices, request) -> dict:
        if "read_file" not in tools:
            return _tool("read_file", {"path": "test_x.py"})
        if "dump" not in tools:
            return _tool("dump", {"path": "src/x.py"})
        return _final("读完了再交卷")


class DeclareValid(_BaseProvider):
    """不回读，但如实声明差集（CTX-19 正例）。"""

    def after_tests(self, tools, notices, request) -> dict:
        if "declare_unknown" not in tools:
            return _tool("declare_unknown", {
                "reason": "材料太多，先声明",
                "missing": ["src/x.py", "test_x.py"],
            })
        return _final("没读全，已按账本声明")


class DeclareMissingField(_BaseProvider):
    """declare_unknown 缺 missing 字段（应被拒）。"""

    def after_tests(self, tools, notices, request) -> dict:
        if "declare_unknown" not in tools:
            return _tool("declare_unknown", {"reason": "没读全"})
        return _final("声明过了")


class DeclareMismatch(_BaseProvider):
    """missing 与真实差集不符（少列一项，应被拒）。"""

    def after_tests(self, tools, notices, request) -> dict:
        if "declare_unknown" not in tools:
            return _tool("declare_unknown", {
                "reason": "没读全",
                "missing": ["src/x.py"],
            })
        return _final("声明过了")


class NeverReads(_BaseProvider):
    """既不补读也不声明：重试用尽应按 CTX-18 判失败。"""

    def after_tests(self, tools, notices, request) -> dict:
        return _final("我就要交卷")


class DumpThenExpand(_BaseProvider):
    """dump 后按指针 ref 再 expand：读账应映射回源文件，而不是只记 ref。"""

    def after_tests(self, tools, notices, request) -> dict:
        if "dump" not in tools:
            return _tool("dump", {"path": "src/x.py"})
        if "expand" not in tools:
            dumped = next(h for h in request["history"] if h["tool"] == "dump")
            return _tool("expand", {
                "ref": f"artifact:{dumped['out_hash']}.json",
                "start": 1, "end": 2,
            })
        return _final("dump 过也 expand 过")


_PROVIDERS = {
    "test-b7-no-read": NoReadThenRead,
    "test-b7-read": ReadBeforeFinal,
    "test-b7-declare-valid": DeclareValid,
    "test-b7-declare-missing": DeclareMissingField,
    "test-b7-declare-mismatch": DeclareMismatch,
    "test-b7-never-reads": NeverReads,
    "test-b7-dump-expand": DumpThenExpand,
}
for _name, _cls in _PROVIDERS.items():
    PROVIDERS[_name] = _cls


class EvidenceFixture(unittest.TestCase):
    def _run(self, tmp: Path, provider: str):
        repo = _make_repo(tmp)
        agents, plan = _write_policy(tmp, provider)
        _BaseProvider.CAPTURED.clear()
        eng = Engine(tmp / "run", agents_path=agents, plans_path=plan, demo_src=repo)
        sid = eng.create("修 src/x.py", plan_id="evidence", arm="C", ctx=False)
        return eng, eng.session(sid), sid

    @staticmethod
    def _of(sess, kind: str):
        return [e["payload"] for e in sess.ledger.events if e["type"] == kind]

    def test_stack_files_relative(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            from sihruntime.devices import run_tests
            result = run_tests(repo)
            self.assertFalse(result["passed"])
            self.assertIn("src/x.py", result["stack_files"])
            self.assertIn("test_x.py", result["stack_files"])
            self.assertEqual(result["stack_files"],
                             list(dict.fromkeys(result["stack_files"])),
                             "堆栈文件须去重保序")

    def test_covers_read_normalizes(self):
        self.assertTrue(ctxmod.covers_read(
            ["./src/x.py", "test_x.py"], ["src/x.py", "test_x.py", "other.py"]))
        self.assertFalse(ctxmod.covers_read(
            ["src/x.py", "test_x.py"], ["src/x.py"]))
        self.assertEqual(
            ctxmod.missing_required(["src/x.py", "test_x.py"], ["src/x.py"]),
            ["test_x.py"])

    def test_no_read_final_rejected_then_retry_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess, sid = self._run(Path(tmp), "test-b7-no-read")
            rejected = self._of(sess, "final.rejected")
            self.assertEqual(len(rejected), 1, rejected)
            self.assertEqual(rejected[0]["rule"], "CTX-18")
            self.assertIn("src/x.py", rejected[0]["missing"])
            self.assertIn("test_x.py", rejected[0]["missing"])

            reads = [p["path"] for p in self._of(sess, "evidence.read")]
            self.assertIn("src/x.py", reads)
            self.assertIn("test_x.py", reads)
            self.assertTrue(any(p["tool"] == "dump" for p in self._of(sess, "evidence.read")))

            st = eng.state(sid)
            self.assertEqual(st["done"], "completed")
            self.assertEqual(self._of(sess, "task.failed"), [])
            # 被拒的差集确实作为下一条用户消息喂回（notices 进了 request）。
            fed = [n for row in _BaseProvider.CAPTURED for n in row["notices"]]
            self.assertTrue(any("src/x.py" in n and "test_x.py" in n for n in fed),
                            fed)
            self.assertTrue(eng.replay(sid)["ok"], eng.replay(sid)["problems"])

    def test_read_before_final_passes_without_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess, sid = self._run(Path(tmp), "test-b7-read")
            self.assertEqual(self._of(sess, "final.rejected"), [])
            self.assertEqual(self._of(sess, "unknown.rejected"), [])
            self.assertIn("src/x.py",
                          [p["path"] for p in self._of(sess, "evidence.read")])
            self.assertEqual(eng.state(sid)["done"], "completed")

    def test_declare_valid_allows_final(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess, sid = self._run(Path(tmp), "test-b7-declare-valid")
            declared = self._of(sess, "unknown.declared")
            self.assertEqual(len(declared), 1, declared)
            self.assertEqual(sorted(declared[0]["missing"]),
                             ["src/x.py", "test_x.py"])
            self.assertEqual(self._of(sess, "final.rejected"), [])
            self.assertEqual(eng.state(sid)["done"], "completed")

    def test_declare_missing_field_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess, sid = self._run(Path(tmp), "test-b7-declare-missing")
            rejected = self._of(sess, "unknown.rejected")
            self.assertTrue(rejected, "缺 missing 必须落 unknown.rejected")
            self.assertEqual(rejected[0]["rule"], "CTX-19")
            self.assertEqual(self._of(sess, "unknown.declared"), [])
            self.assertTrue(self._of(sess, "final.rejected"))

    def test_declare_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess, sid = self._run(Path(tmp), "test-b7-declare-mismatch")
            rejected = self._of(sess, "unknown.rejected")
            self.assertTrue(rejected)
            self.assertEqual(rejected[0]["rule"], "CTX-19")
            self.assertIn("test_x.py", rejected[0]["missing_expected"])
            self.assertEqual(self._of(sess, "unknown.declared"), [])

    def test_retry_exhausted_fails_with_ctx18(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess, sid = self._run(Path(tmp), "test-b7-never-reads")
            self.assertEqual(eng.state(sid)["done"], "failed")
            rejected = self._of(sess, "final.rejected")
            self.assertGreaterEqual(len(rejected), 3)
            self.assertTrue(all(p["rule"] == "CTX-18" for p in rejected))
            failed = self._of(sess, "task.failed")
            self.assertTrue(failed)
            self.assertEqual(failed[-1]["rule"], "CTX-18")

    def test_expand_maps_back_to_source_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess, sid = self._run(Path(tmp), "test-b7-dump-expand")
            rows = [p for p in self._of(sess, "evidence.read")
                    if p["tool"] == "expand"]
            self.assertEqual(len(rows), 1, rows)
            self.assertEqual(rows[0]["path"], "src/x.py")
            self.assertTrue(rows[0]["mapped"])
            self.assertTrue(rows[0]["ref"].startswith("artifact:"))


if __name__ == "__main__":
    unittest.main()
