"""批61 件2：F 求值器（failure_set）——考题。

工单件2 口径（终版）：`failure_set(json_report) -> frozenset(target_id where
outcome ∈ {fail, error})`；**skip 不进 F；error 进 F；JSON 破损 fail-closed**。
统一三元组 (target_id, outcome, duration)；outcome 闭集与进 F 的闭集现读
core/law/judge-adapters.toml（判据住数据件，本件只摆考题）。

考题面：
  ① 正例：JSON 报告混合 pass/fail/error/skip → F 恰含 fail+error 两类，skip 落榜；
  ② 空集：全 pass（或全 skip）→ F=∅（空集合法——green 的 F）；
  ③ 全错：全 fail → F=全部；
  ④ 歧义 id：同 id 两种 outcome → fail-closed（整份拒）；
  ⑤ JSON 破损：坏 JSON／非对象／缺 tests 面 → fail-closed（不冒充空集）；
  ⑥ 越闭集：outcome 不在注册表闭集 → fail-closed；
  ⑦ 注册表缺适配器：未注册 kind／未装 kind → fail-closed（件1 联动考题）；
  ⑧ 控制台文本面：FAILED/ERROR 行抽取＋异常尾巴剥＋skip 行不进 F；
  ⑨ duration 面统一（call.duration 优先）。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
import failure_set as fs  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

ADAPTERS = PATHS.get("core_law") / "judge-adapters.toml"


def _report(*tests: dict) -> str:
    return json.dumps({"created": 0, "exitcode": 1, "summary": {},
                       "tests": list(tests)})


def _t(nodeid: str, outcome: str, duration: float = 0.1,
       call_duration: float | None = None) -> dict:
    row = {"nodeid": nodeid, "outcome": outcome, "duration": duration}
    if call_duration is not None:
        row["call"] = {"duration": call_duration, "outcome": outcome}
    return row


class RegistryLoading(unittest.TestCase):
    """注册表装载面（判据住数据件的机械对表）。"""

    def test_01_registry_closed_sets(self):
        """① kind/outcome 闭集现读注册表；本批四行注册（python 已装、三家占位）。"""
        reg = fs.load_registry(ADAPTERS)
        self.assertEqual(reg["outcome_values"], ("pass", "fail", "error", "skip"))
        self.assertEqual(reg["failing_outcomes"], ("fail", "error"))
        self.assertEqual(set(reg["adapters"]),
                         {"pytest-json", "surefire-xml", "test-json", "libtest"})
        self.assertTrue(reg["adapters"]["pytest-json"].get("installed"))
        for kind in ("surefire-xml", "test-json", "libtest"):
            self.assertFalse(bool(reg["adapters"][kind].get("installed")))

    def test_02_registry_missing_file_rejected(self):
        """② 注册表缺件＝fail-closed（不冒充空闭集）。"""
        with self.assertRaises(fs.FailureSetError):
            fs.load_registry(Path("/nonexistent/judge-adapters.toml"))

    def test_03_registry_missing_section_rejected(self):
        """③ 注册表缺 [registry] 段／缺 outcome_values＝fail-closed。"""
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as fh:
            fh.write('[registry]\nschema = "x@1"\n')
            bad = Path(fh.name)
        try:
            with self.assertRaises(fs.FailureSetError):
                fs.load_registry(bad)
        finally:
            bad.unlink(missing_ok=True)


class FailureSetJson(unittest.TestCase):
    """canonical 面：pytest-json-report → F。"""

    def test_10_positive_mixed(self):
        """① 正例：fail+error 进 F，pass/skip 落榜（skip 不进 F、error 进 F）。"""
        rep = _report(_t("a.py::test_ok", "passed"),
                      _t("a.py::test_red", "failed"),
                      _t("a.py::test_err", "error"),
                      _t("a.py::test_skip", "skipped"))
        self.assertEqual(fs.failure_set(rep, ADAPTERS),
                         frozenset({"a.py::test_red", "a.py::test_err"}))

    def test_11_empty_green(self):
        """② 空集：全 pass／全 skip → F=∅（green 的 F；合法不报错）。"""
        rep = _report(_t("a.py::t1", "passed"), _t("a.py::t2", "skipped"))
        self.assertEqual(fs.failure_set(rep, ADAPTERS), frozenset())

    def test_12_all_fail(self):
        """③ 全错：全 fail → F=全部身份。"""
        rep = _report(_t("a.py::t1", "failed"), _t("b.py::t2", "failed"))
        self.assertEqual(fs.failure_set(rep, ADAPTERS),
                         frozenset({"a.py::t1", "b.py::t2"}))

    def test_13_ambiguous_id_rejected(self):
        """④ 歧义 id：同 id 两种 outcome → fail-closed（报不出唯一判定）。"""
        rep = json.dumps({"tests": [_t("a.py::t1", "failed"),
                                    _t("a.py::t1", "passed")]})
        with self.assertRaises(fs.FailureSetError):
            fs.failure_set(rep, ADAPTERS)

    def test_13b_duplicate_same_outcome_tolerated(self):
        """④b 同 id 同 outcome 重复＝去重容忍（参数化重跑同身份同果）。"""
        rep = json.dumps({"tests": [_t("a.py::t1", "failed"),
                                    _t("a.py::t1", "failed")]})
        self.assertEqual(fs.failure_set(rep, ADAPTERS), frozenset({"a.py::t1"}))

    def test_14_broken_json_fail_closed(self):
        """⑤ JSON 破损：坏 JSON／非对象／缺 tests 面 → 一律 fail-closed（不冒充空集）。"""
        for bad in ("{not json", "", "[]", "null",
                    json.dumps({"summary": {"passed": 1}})):
            with self.assertRaises(fs.FailureSetError, msg=bad[:40]):
                fs.failure_set(bad, ADAPTERS)

    def test_15_outcome_out_of_closed_set(self):
        """⑥ outcome 越闭集 → fail-closed（注册表没有的值不收）。"""
        rep = json.dumps({"tests": [{"nodeid": "a.py::t1", "outcome": "cancelled"}]})
        with self.assertRaises(fs.FailureSetError):
            fs.failure_set(rep, ADAPTERS)

    def test_16_missing_nodeid_rejected(self):
        """条目缺 nodeid＝fail-closed（不出半份 F）。"""
        rep = json.dumps({"tests": [{"outcome": "failed"}]})
        with self.assertRaises(fs.FailureSetError):
            fs.failure_set(rep, ADAPTERS)

    def test_17_xfail_xpass_mapping(self):
        """xfailed→skip（不进 F）／xpassed→pass（不进 F）——预期族映射。"""
        rep = _report(_t("a.py::t1", "xfailed"), _t("a.py::t2", "xpassed"))
        self.assertEqual(fs.failure_set(rep, ADAPTERS), frozenset())

    def test_18_duration_unified(self):
        """⑨ duration 统一：call.duration 优先，缺省 0.0；duration 非数＝fail-closed。"""
        rows = fs.parse_json_report(
            _report(_t("a.py::t1", "failed", duration=9.9, call_duration=1.5),
                    _t("a.py::t2", "passed")), ADAPTERS)
        by_id = {r["id"]: r for r in rows}
        self.assertEqual(by_id["a.py::t1"]["duration"], 1.5)
        self.assertEqual(by_id["a.py::t2"]["duration"], 0.1)
        bad = json.dumps({"tests": [{"nodeid": "x", "outcome": "fail",
                                     "duration": "fast"}]})
        with self.assertRaises(fs.FailureSetError):
            fs.failure_set_from_triples(fs.parse_json_report(bad, ADAPTERS), ADAPTERS)


class FailureSetConsole(unittest.TestCase):
    """文本面：pytest 控制台输出 → F（插件不在场环境与历史账回放）。"""

    def test_20_console_positive(self):
        """⑧ 正例：FAILED/ERROR 行进 F；PASSED 不进；SKIPPED 行（带定位非 id）不抽；尾巴剥。"""
        text = (
            "FAILED test/core/linter_test.py::test_x[SELECT] - TypeError: bad\n"
            "ERROR test/cli/commands_test.py::test_y - ImportError: no\n"
            "PASSED test/rules_test.py::test_z\n"
            "SKIPPED [1] test/skip_test.py:12: reason\n"
            "================= 2 failed, 1 passed, 1 skipped in 0.38s =================\n")
        self.assertEqual(
            fs.failure_set_console(text, ADAPTERS),
            frozenset({"test/core/linter_test.py::test_x[SELECT]",
                       "test/cli/commands_test.py::test_y"}))

    def test_21_console_param_dash_not_cut(self):
        """括号深度 > 0 的「 - 」不许误剥（参数化 id 里有 ` - `）。"""
        text = "FAILED test/a.py::test_p[x - y] - AssertionError\n"
        self.assertEqual(
            fs.failure_set_console(text, ADAPTERS),
            frozenset({"test/a.py::test_p[x - y]"}))

    def test_22_console_counts_crosscheck(self):
        """counts 行交叉校验读数（读数不判据——抽样面如实对照）。"""
        text = "================= 2 failed, 1 passed, 1 skipped in 0.38s =================\n"
        self.assertEqual(fs.counts_console(text), {"failed": 2, "passed": 1})
        self.assertEqual(fs.counts_console("no counts here"),
                         {"failed": None, "passed": None})


class AdapterRegistryGate(unittest.TestCase):
    """件1 联动：注册表缺适配器红（未注册 kind／未装 kind 一律 fail-closed）。"""

    def test_30_unregistered_kind_rejected(self):
        """未注册 kind → fail-closed（闭集外）。"""
        with self.assertRaises(fs.FailureSetError):
            fs.require_adapter("junit-xml", ADAPTERS)

    def test_31_uninstalled_kind_rejected(self):
        """注册占位（installed=false）被引用 → fail-closed（反例床纪律）。"""
        for kind in ("surefire-xml", "test-json", "libtest"):
            with self.assertRaises(fs.FailureSetError, msg=kind):
                fs.require_adapter(kind, ADAPTERS)

    def test_32_installed_kind_passes(self):
        """已装 kind（pytest-json）→ 放行。"""
        row = fs.require_adapter("pytest-json", ADAPTERS)
        self.assertEqual(row["language"], "python")


if __name__ == "__main__":
    unittest.main()
