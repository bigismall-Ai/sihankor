"""批 10：定位卡从「模块入口」扩到具体函数（二跳、静态、零模型）。

覆盖四件事：
  一 真实靶场（/tmp/swe-tabulate，存在才跑）：任务含 asciidoc 时，卡第一条必须
    指向 `tabulate/__init__.py:_asciidoc_row`，行段与 [257,304] 相交；
  二 夹具仓：`entry()` 里调用 `inner()`，测试只调用 `entry` 并失败 → 二跳可达
     的 `inner` 必须进卡；
  三 空任务不劣于批 9：仍能出一跳条目（测试 import 的源码符号）；
  四 安全面：条目只有五键，reason 落在闭集，且不含测试名／断言文本／期望值。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime.devices import locator_entries, preflight  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

ENTRY_KEYS = {"path", "symbol", "lineno", "span", "reason"}
REASONS = {"堆栈命中", "导入邻居", "调用图2跳", "任务词命中"}
TARGET = Path("/tmp/swe-tabulate")
TASK = "asciidoc format emits trailing whitespace"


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


class TwoHopFixture(unittest.TestCase):
    MOD = ("def entry():\n"
           "    return inner()\n\n\n"
           "def inner():\n"
           "    return 1\n")
    TEST = ("from pkg.mod import entry\n\n\n"
            "def test_x():\n"
            "    assert entry() == 2\n")

    def test_inner_reachable_at_second_hop(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=self.MOD, test=self.TEST)
            result = preflight(repo)
            self.assertFalse(result["passed"])
            pairs = [(e["path"], e["symbol"]) for e in result["locator"]]
            self.assertIn(("pkg/mod.py", "entry"), pairs)
            self.assertIn(("pkg/mod.py", "inner"), pairs, result["locator"])

    def test_depth_cap_keeps_third_hop_out(self):
        mod = ("def a():\n"
               "    return b()\n\n\n"
               "def b():\n"
               "    return c()\n\n\n"
               "def c():\n"
               "    return d()\n\n\n"
               "def d():\n"
               "    return 1\n")
        test = ("from pkg.mod import a\n\n\n"
                "def test_x():\n"
                "    assert a() == 2\n")
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=mod, test=test)
            result = preflight(repo)
            symbols = [e["symbol"] for e in result["locator"]]
            self.assertIn("b", symbols)
            self.assertIn("c", symbols, result["locator"])
            self.assertNotIn("d", symbols, "深度≤2，第三跳不许进卡")

    def test_task_words_boost_second_hop(self):
        # 两个二跳候选，任务词只命中 inner，故 inner 必须排在 other 前。
        mod = ("def entry():\n"
               "    return other() + inner()\n\n\n"
               "def other():\n"
               "    return 0\n\n\n"
               "def inner():\n"
               "    return 1\n")
        test = ("from pkg.mod import entry\n\n\n"
                "def test_x():\n"
                "    assert entry() == 2\n")
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=mod, test=test)
            result = preflight(repo, task="inner")
            symbols = [e["symbol"] for e in result["locator"]]
            self.assertLess(symbols.index("inner"), symbols.index("other"),
                            result["locator"])
            hit = [e for e in result["locator"] if e["symbol"] == "inner"][0]
            self.assertEqual(hit["reason"], "任务词命中")

    def test_empty_task_still_has_one_hop_entry(self):
        mod = "def f():\n    return 1\n"
        test = ("from pkg.mod import f\n\n\n"
                "def test_x():\n"
                "    assert f() == 2\n")
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=mod, test=test)
            result = preflight(repo)
            f_hits = [e for e in result["locator"]
                      if (e["path"], e["symbol"]) == ("pkg/mod.py", "f")]
            self.assertEqual(len(f_hits), 1, result["locator"])
            self.assertEqual(f_hits[0]["reason"], "导入邻居")

    def test_entries_are_plain_and_do_not_leak_tests(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp), mod=self.MOD, test=self.TEST)
            result = preflight(repo, task="inner")
            blob = json.dumps(result["locator"], ensure_ascii=False)
            for entry in result["locator"]:
                self.assertEqual(set(entry), ENTRY_KEYS)
                self.assertIn(entry["reason"], REASONS)
                self.assertGreaterEqual(entry["span"][0], 1)
                self.assertLessEqual(entry["span"][1] - entry["span"][0] + 1, 60)
            for banned in ("test_x", "assert", "== 2", "pytest"):
                self.assertNotIn(banned, blob)


def _target_ready() -> bool:
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(TARGET), "rev-parse", "HEAD"],
                           capture_output=True, text=True, timeout=10)
        # 必须是 SWE-bench 题面那个 base（本地构造的提交，上游仓里没有）——
        # 否则堆栈与行号都对不上，测了也是假绿。
        return r.returncode == 0 and r.stdout.strip().startswith("4fa9127")
    except (OSError, subprocess.SubprocessError):
        return False


@unittest.skipUnless(_target_ready(),
                     "真实靶场 /tmp/swe-tabulate 不可用（外部依赖，缺则跳过）")
class RealTarget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = preflight(TARGET, selector="test/test_output.py", task=TASK)
        cls.locator = cls.result["locator"]

    def test_first_entry_is_asciidoc_row(self):
        self.assertFalse(self.result["passed"])
        self.assertTrue(self.locator, "真实靶场定位卡不许为空")
        first = self.locator[0]
        self.assertEqual(first["path"], "tabulate/__init__.py")
        self.assertEqual(first["symbol"], "_asciidoc_row")
        # 目标函数在 257–304 行；卡片行段必须与它相交。
        self.assertLessEqual(first["span"][0], 304, first)
        self.assertGreaterEqual(first["span"][1], 257, first)
        self.assertEqual(first["reason"], "任务词命中")

    def test_top_three_are_all_safe(self):
        self.assertEqual(len(self.locator), 3, self.locator)
        blob = json.dumps(self.locator, ensure_ascii=False)
        for entry in self.locator:
            self.assertEqual(set(entry), ENTRY_KEYS)
            self.assertIn(entry["reason"], REASONS)
        for banned in ("test_asciidoc", "|====", "expected", "assert_equal",
                       "spam", "pytest"):
            self.assertNotIn(banned, blob)

    def test_empty_task_not_worse_than_batch9(self):
        entries = locator_entries(self.result["frames"], root=TARGET)
        pairs = [(e["path"], e["symbol"]) for e in entries]
        self.assertIn(("tabulate/__init__.py", "tabulate"), pairs, entries)
        self.assertTrue(all(e["reason"] in REASONS for e in entries))


if __name__ == "__main__":
    unittest.main()
