"""批63：判卷器**前缀匹配回退**（方向参数 `match = exact | prefix`）——考题。

**工单**：批63——判卷器截断 id 前缀匹配（13 道 sqlfluff 毒题复活；判卷前置改动）。

**病灶（反例床，2026-11-27/28 实锤）**：卷面生成时把 pytest 参数化 nodeid
**截断**（`test/dialects/postgres_test.py::test_space_is_not_reserved[SELECT`
——断在换行／50 字符处）；判卷器 `match_node` 是**逐字匹配** → 必 not_found
→ 必判败（13 题恰好零通过）。

**治法**：判卷器节点匹配加**前缀匹配回退**（逐字不中时把卷面 id 当作真实测试
节点的**前缀**），但**只对显式声明 `match = "prefix"` 的卷面启用**——缺省
`exact`＝**逐字节不变**。

**口径（照探针实证一，硬结论）**：
  * 「唯一命中」＝**唯一函数组**（`module::function`）；
  * 0 命中 → `not_found`（现状不变）；
  * 命中跨 ≥2 个**不同函数** → `not_found` ＋「**歧义**」标记（**不新增闭集
    值**，不许猜）；
  * 命中全在**同一函数**（参数化实例组）→ **组判定**：**全过才过**，
    fail-closed（任一实例非过＝该节点 failed）。

**考题（照工单全款）**：
  ① 唯一前缀命中 → pass 判定通（用 sqlfluff **真截断 id** ＋ 真实仓库节点
     结构 mock）；
  ② 多命中歧义 → not_found ＋「歧义」标记；
  ③ 无命中 → not_found（现状不变）；
  ④ exact 缺省路径**零行为变化**（同输入前后对照**字节同**）；
  ⑤ 真卷面金标复验（读 `.b63-work/gold-evidence/` 的**真 pytest 输出**；
     证据不在场则**跳过**——不造数）；
  ⑥ 回归家族＋历批考题不回红（由批次回归跑令覆盖，不在本件内自证）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

import sys

from bench import judge as judgemod          # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
RIG = boot.repo_root(Path(__file__))
PATHS = boot.paths(RIG)
ROOT = PATHS.get("engine_runtime")

#: **改前快照**（批63 动手前原样拷的一份）——考题④的前后对照基准。
PRE_COPY = ROOT / ".b63-pre" / "judge-pre.py"

#: 真卷面截断 id（sqlfluff-933 的 F2P 节点——**逐字取自真卷面**）。
TRUNC_933 = ("test/dialects/postgres_test.py::"
             "test_space_is_not_reserved[SELECT")
#: 真截断 id 对应的**真实实例**（探针实证一：前缀命中 2 个实例，同一函数）。
REAL_933 = [
    "test/dialects/postgres_test.py::test_space_is_not_reserved"
    "[SELECT foo AS space FROM t1]",
    "test/dialects/postgres_test.py::test_space_is_not_reserved"
    "[SELECT space.something FROM t1 AS space]",
]

#: sqlfluff-637 的真截断 id（探针实证一：前缀命中 1 个实例）。
TRUNC_637 = ("test/core/dialects/snowflake_test.py::test_snowflake_queries"
             "[SemiStructuredAccessorSegment-SELECT")
REAL_637 = ["test/core/dialects/snowflake_test.py::test_snowflake_queries"
            "[SemiStructuredAccessorSegment-SELECT ID :: VARCHAR as id, "
            "OBJ : userId :: VARCHAR as user_id from x]"]

GOLD_DIR = RIG / ".b63-work" / "gold-evidence"


def _load_pre_copy():
    """改前快照模块（独立加载——judge.py 只依赖标准库，可单跑）。"""
    if not PRE_COPY.is_file():
        return None
    spec = importlib.util.spec_from_file_location("b63_judge_pre", PRE_COPY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _summary_output(nodes: list[str], statuses: list[str]) -> str:
    lines = []
    for node, status in zip(nodes, statuses):
        tail = " - AssertionError: boom" if status == "FAILED" else ""
        lines.append(f"{status} {node}{tail}")
    lines.append("=========================== short test summary info "
                 "===========================")
    return "\n".join(lines) + "\n"


class TestJudgePrefixMatch(unittest.TestCase):
    """考题①②③：前缀匹配路的三个分支。"""

    def test_01_unique_prefix_hit_passes(self):
        """① 唯一前缀命中（真 933 截断 id ＋ 真实例结构）→ 组判定 → passed。"""
        out = _summary_output(REAL_933, ["PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row(TRUNC_933, results, out,
                                           match="prefix")
        self.assertEqual(row["status"], "passed")
        self.assertEqual(row["returncode"], 0)
        self.assertIn("唯一函数组", row["match_note"])
        # 组判定：两个实例**都在**这一行里（组＝参数化实例组）。
        self.assertEqual(len(row["summary"]), 2)

    def test_01_unique_prefix_hit_end_to_end_verdict_pass(self):
        """① 完整判卷流程（官方输出 → 逐节点 → verdict）→ pass ＋ not_found=0。"""
        out = _summary_output(REAL_933, ["PASSED", "PASSED"])
        res = judgemod.judge_official_output(out, [TRUNC_933], [],
                                             match="prefix", returncode=0)
        self.assertEqual(res["verdict"], "pass")
        self.assertEqual(res["not_found"], 0)
        self.assertEqual(res["passed"], 1)
        self.assertEqual(res["failed"], 0)

    def test_01_group_judgement_fail_closed(self):
        """① 组判定 **fail-closed**：同组里一个实例非过 → 该节点 failed。"""
        out = _summary_output(REAL_933, ["PASSED", "FAILED"])
        res = judgemod.judge_official_output(out, [TRUNC_933], [],
                                             match="prefix", returncode=1)
        self.assertEqual(res["verdict"], "fail")
        self.assertEqual(res["failed"], 1)
        self.assertEqual(res["not_found"], 0)

    def test_02_ambiguous_prefix_is_not_found_with_marker(self):
        """② 命中跨 ≥2 个**不同函数** → not_found ＋「歧义」标记。"""
        real_a = "py/test_x.py::test_alpha[SELECT 1]"
        real_b = "py/test_x.py::test_alpha_param[SELECT 2]"
        out = _summary_output([real_a, real_b], ["PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row("py/test_x.py::test_alpha", results,
                                           out, match="prefix")
        self.assertEqual(row["status"], "not_found")
        self.assertEqual(row["returncode"], 1)
        self.assertIn("歧义", " ".join(row["summary"]))
        self.assertIn("歧义", row["match_note"])
        # 歧义**不新增闭集值**：状态仍是 not_found（failure_class 闭集不变）。
        self.assertIn(row["status"], ("not_found", "passed", "failed", "error"))

    def test_03_no_hit_is_not_found_unchanged(self):
        """③ 前缀零命中 → 照旧 not_found（现状不变：无歧义标记）。"""
        out = _summary_output(REAL_933, ["PASSED", "PASSED"])
        results = judgemod.parse_test_results(out)
        row = judgemod._official_node_row(
            "a/b/test_x.py::test_nothing[SELECT", results, out, match="prefix")
        self.assertEqual(row["status"], "not_found")
        self.assertNotIn("歧义", " ".join(row["summary"]))

    def test_03_no_hit_verdict_is_fail(self):
        """③ 前缀零命中 → 判 fail（not_found 计入验收节点没过）。"""
        out = _summary_output(REAL_933, ["PASSED", "PASSED"])
        res = judgemod.judge_official_output(
            out, ["a/b/test_x.py::test_nothing[SELECT"], [], match="prefix")
        self.assertEqual(res["verdict"], "fail")
        self.assertEqual(res["not_found"], 1)

    def test_637_single_instance_hit(self):
        """sqlfluff-637 真截断 id → 命中 1 个实例 → 组判定 → passed。"""
        out = _summary_output(REAL_637, ["PASSED"])
        res = judgemod.judge_official_output(out, [TRUNC_637], [],
                                             match="prefix")
        self.assertEqual(res["verdict"], "pass")
        self.assertEqual(res["not_found"], 0)


class TestExactPathUnchanged(unittest.TestCase):
    """考题④：exact 缺省路径**零行为变化**（前后对照**字节同**）。"""

    BATTERY_CASES = [
        ("a/b/test_x.py::test_a", "PASSED a/b/test_x.py::test_a\n"),
        ("a/b/test_x.py::test_a",
         "FAILED a/b/test_x.py::test_a - AssertionError: boom\n"),
        ("a/b/test_x.py::test_a", "ERROR a/b/test_x.py::test_a\n"),
        ("pkg/tests/test_x.py::test_a", "PASSED pkg/tests/test_x.py::test_a\n"),
        ("pkg/tests/test_y.py::test_a", "PASSED pkg/tests/test_x.py::test_a\n"),
        (TRUNC_933, "PASSED " + REAL_933[0] + "\nPASSED " + REAL_933[1] + "\n"),
        ("pkg.mod.TestA.test_one", "test_one (pkg.mod.TestA.test_one) ... ok\n"),
        ("test_point3D", "test_point3D ok\n"),
        ("a/b/test_x.py::test_bar[x - y]",
         "FAILED a/b/test_x.py::test_bar[x - y] - AssertionError: nope\n"),
    ]

    @staticmethod
    def _probe(mod) -> list:
        rows = []
        for node, output in TestExactPathUnchanged.BATTERY_CASES:
            results = mod.parse_test_results(output)
            hit = mod.match_node(node, results)
            row = mod._official_node_row(node, results, output)
            rows.append({
                "node": node,
                "parsed": results,
                "hit": hit,
                "row": row,
                "block": mod._failure_block(output, node),
                "tail": mod._output_tail(output),
            })
        return rows

    def test_04_exact_default_path_byte_identical_to_pre_copy(self):
        """④ 同输入前后对照：改后 exact 缺省路径读数**逐字节同**改前快照。"""
        pre = _load_pre_copy()
        if pre is None:
            self.skipTest("改前快照不在场（runtime/.b63-pre/judge-pre.py）")
        before = json.dumps(self._probe(pre), default=str, sort_keys=False,
                            indent=1)
        after = json.dumps(self._probe(judgemod), default=str, sort_keys=False,
                           indent=1)
        self.assertEqual(before, after)

    def test_04_exact_default_does_not_prefix_match(self):
        """④ exact 缺省路径**不启用**前缀回退（毒题截断 id 仍 not_found）。"""
        out = "PASSED " + REAL_933[0] + "\nPASSED " + REAL_933[1] + "\n"
        results = judgemod.parse_test_results(out)
        self.assertIsNone(judgemod.match_node(TRUNC_933, results))
        row = judgemod._official_node_row(TRUNC_933, results, out)
        self.assertEqual(row["status"], "not_found")
        self.assertNotIn("match_note", row)

    def test_04_match_mode_closed_set(self):
        """④ 方向参数取值闭集＝{exact, prefix}（缺省 exact）。"""
        self.assertEqual(judgemod.MATCH_MODE_EXACT, "exact")
        self.assertEqual(judgemod.MATCH_MODE_PREFIX, "prefix")
        self.assertEqual(judgemod.MATCH_MODES, ("exact", "prefix"))
        self.assertEqual(judgemod.MATCH_MODE_KEY, "match")


class TestGoldRevalidation(unittest.TestCase):
    """考题⑤：真卷面金标复验（真 pytest 输出 → 改后 judge 真代码路）。"""

    def _run(self, iid: str, arm: str, node: str):
        path = GOLD_DIR / f"pytest-{iid}-{arm}.txt"
        if not path.is_file():
            self.skipTest(f"金标证据不在场：{path.name}")
        out = path.read_text(encoding="utf-8", errors="replace")
        return judgemod.judge_official_output(out, [node], [], match="prefix")

    def test_05_933_gold_arm_passes(self):
        """⑤ sqlfluff-933 有金标臂 → pass ＋ not_found=0。"""
        res = self._run("sqlfluff__sqlfluff-933", "gold", TRUNC_933)
        self.assertEqual(res["verdict"], "pass", res.get("reason"))
        self.assertEqual(res["not_found"], 0, res.get("reason"))

    def test_05_933_nogold_arm_fails(self):
        """⑤ sqlfluff-933 无金标臂 → fail（真败，不是 not_found 蒙混）。"""
        res = self._run("sqlfluff__sqlfluff-933", "nogold", TRUNC_933)
        self.assertEqual(res["verdict"], "fail")
        self.assertEqual(res["not_found"], 0)

    def test_05_637_gold_arm_passes(self):
        """⑤ sqlfluff-637 有金标臂 → pass ＋ not_found=0。"""
        res = self._run("sqlfluff__sqlfluff-637", "gold", TRUNC_637)
        self.assertEqual(res["verdict"], "pass", res.get("reason"))
        self.assertEqual(res["not_found"], 0, res.get("reason"))

    def test_05_637_nogold_arm_fails(self):
        """⑤ sqlfluff-637 无金标臂 → fail。"""
        res = self._run("sqlfluff__sqlfluff-637", "nogold", TRUNC_637)
        self.assertEqual(res["verdict"], "fail")
        self.assertEqual(res["not_found"], 0)


if __name__ == "__main__":
    unittest.main()
