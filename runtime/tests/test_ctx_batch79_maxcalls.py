"""批 79：一轮多调用的上限开关 `SIH_MAX_TOOLCALLS`。

批 78 把「一轮最多 5 个工具调用」写成了常量。批 79 只加一个环境变量口子，
给对照实验用：`SIH_MAX_TOOLCALLS=1` 即退回「一轮一个」，不设照旧 5。

覆盖：
  · `max_calls_per_turn()` 的解析：不设→5、1→1、7→7、坏值/0/负→5；
  · 引擎真跑：`=1` 时同轮 3 条只执行第 1 条、后两条进 dropped 且 notice 写「前 1 个」；
  · 不设时同轮 3 条全执行（回归，默认值没被改掉）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path


from sihruntime import engine as enginemod  # noqa: E402
from sihruntime.engine import max_calls_per_turn  # noqa: E402
from test_ctx_batch78_batchcalls import (  # noqa: E402
    _batch, _call, _final, _EngineCase,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


class _EnvCase(unittest.TestCase):
    """带 `SIH_MAX_TOOLCALLS` 的隔离：每条用例前后都把环境还原。"""

    def setUp(self):
        self._saved = os.environ.get("SIH_MAX_TOOLCALLS")
        os.environ.pop("SIH_MAX_TOOLCALLS", None)

    def tearDown(self):
        if self._saved is None:
            os.environ.pop("SIH_MAX_TOOLCALLS", None)
        else:
            os.environ["SIH_MAX_TOOLCALLS"] = self._saved


class SwitchParsing(_EnvCase):
    def test_default_is_five(self):
        self.assertEqual(max_calls_per_turn(), 5)
        self.assertEqual(enginemod.MAX_CALLS_PER_TURN, 5)

    def test_explicit_values(self):
        os.environ["SIH_MAX_TOOLCALLS"] = "1"
        self.assertEqual(max_calls_per_turn(), 1)
        os.environ["SIH_MAX_TOOLCALLS"] = "7"
        self.assertEqual(max_calls_per_turn(), 7)
        os.environ["SIH_MAX_TOOLCALLS"] = " 3 "
        self.assertEqual(max_calls_per_turn(), 3)

    def test_bad_values_fall_back_to_default(self):
        for raw in ("", "  ", "abc", "0", "-2", "1.5"):
            os.environ["SIH_MAX_TOOLCALLS"] = raw
            self.assertEqual(max_calls_per_turn(), 5, raw)


class OneCallPerTurn(_EngineCase):
    def test_three_calls_only_first_runs_when_switched_to_one(self):
        os.environ["SIH_MAX_TOOLCALLS"] = "1"
        try:
            calls = [_call("read_file", {"path": f"{chr(ord('a') + i)}.txt"})
                     for i in range(3)]
            eng = self._engine([_batch(calls), _final()])
            sid = eng.create("三条一起读（限 1）", plan_id="batch_loop",
                             source=self.repo, ctx=False)
            s = eng.session(sid)
            self.assertEqual([h["args"]["path"]
                              for h in eng.state(sid)["history"]["batcher"]],
                             ["a.txt"])
            batched = self._events(s, "tools.batched")[0]
            self.assertEqual(batched["requested"], 3)
            self.assertEqual(batched["executed"], 1)
            self.assertEqual(batched["skipped"], 2)
            self.assertEqual(batched["dropped"], ["read_file", "read_file"])
            self.assertIn("只执行了前 1 个", batched["notice"])
            self.assertEqual(len(self._tool_names(s)), 1)
        finally:
            os.environ.pop("SIH_MAX_TOOLCALLS", None)

    def test_default_keeps_three_calls_running(self):
        calls = [_call("read_file", {"path": f"{chr(ord('a') + i)}.txt"})
                 for i in range(3)]
        eng = self._engine([_batch(calls), _final()])
        sid = eng.create("三条一起读（默认）", plan_id="batch_loop",
                         source=self.repo, ctx=False)
        batched = self._events(eng.session(sid), "tools.batched")[0]
        self.assertEqual(batched["executed"], 3)
        self.assertEqual(batched["skipped"], 0)
        self.assertNotIn("notice", batched)


if __name__ == "__main__":
    unittest.main()
