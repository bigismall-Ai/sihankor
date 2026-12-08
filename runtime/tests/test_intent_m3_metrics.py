"""M3：结构指标＋银标快照＋读数装配（全离线）。

覆盖（14 例）：
  指标       手算小树逐数对照（节点/边/分支/叶/深度/粒度）／单节点边界／空树报错
  边 F1      同树＝1／全不同＝0／部分重叠手算 2/3／跨 id 命名空间按标题对齐＝1
  银标快照   6 个资产可读、sha 与 PROVENANCE 逐案一致、总字节 ≪1MB
  银标展开   groups/points → tree.py 模型（K-102 二级树 9 节点 8 边），过契约校验
  读数       字段与 contract 对齐（nodes/tree_sha16 同值）、过 normalize_output
  银标对表   assemble(silver=...) 回填 silver_id 与 edge_f1；缺边即 F1<1
  管线接线   decompose 返回 readings.metrics＋calls/tokens，树仍过契约
  零外挂     新模块无仓外 import、无绝对路径、无 subprocess
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.intentpipe import (cards, contract, fill, metrics, pipeline,  # noqa: E402
                                   readings as readings_mod, tree as treemod)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

PACKAGE = PATHS.get("runtime_sihruntime") / "intentpipe"
ASSETS = PACKAGE / "assets"
SILVER = ASSETS / "silver"
M3_MODULES = ("metrics.py", "readings.py", "pipeline.py")


# ── 夹具：按 nodes/edges 造契约树（叶子按出边定） ───────────────────────────
def make_tree(rows, edges, root="root"):
    kids = {src for src, _ in edges}
    nodes = [{"id": nid, "title": title, "leaf": nid not in kids}
             for nid, title in rows]
    return {"nodes": nodes,
            "edges": [{"from": src, "to": dst} for src, dst in edges],
            "root": root}


def sample_tree():
    """root→a,b,c；a→a1,a2。6 节点、5 边、3 分支、4 叶、深 2。"""
    return make_tree(
        [("root", "修登录超时"), ("a", "定位原因"), ("b", "改代码"), ("c", "补测"),
         ("a1", "看日志"), ("a2", "复现")],
        [("root", "a"), ("root", "b"), ("root", "c"), ("a", "a1"), ("a", "a2")])


# ── 脚本 provider（零网络，同 M1 测试口径） ─────────────────────────────────
class ScriptedProvider:
    def __init__(self, answers, tokens=100):
        self.answers = list(answers)
        self.tokens = tokens
        self.requests: list[dict] = []

    def complete(self, request: dict) -> dict:
        self.requests.append(request)
        if not self.answers:
            raise AssertionError("脚本答案用尽（管线问得比预期多）")
        return {"action": "final", "text": self.answers.pop(0),
                "usage": {"tokens": self.tokens}, "stop_reason": "stop"}


def root_answer(children):
    return json.dumps({
        "title": "修登录超时", "covers": list(cards.ROOT_POINTS),
        "faces": [f"f{i + 1}" for i in range(len(children))],
        "children": [{"title": t, "face": f"f{i + 1}"}
                     for i, t in enumerate(children)],
        "leaf": False,
    }, ensure_ascii=False)


def child_answer(title):
    return json.dumps({"title": title, "covers": list(cards.CHILD_POINTS),
                       "faces": [], "children": [], "leaf": True},
                      ensure_ascii=False)


class StructuralMetrics(unittest.TestCase):
    """一：手算数逐个对；单节点边界；空/未知树报错。"""

    def test_hand_computed_small_tree(self):
        tree = sample_tree()
        info = metrics.tree_metrics(tree)
        self.assertEqual(info["nodes"], 6)
        self.assertEqual(info["edges"], 5)
        self.assertEqual(info["branches"], 3)
        self.assertEqual(info["leaves"], 4)
        self.assertEqual(info["depth"], 2)
        self.assertAlmostEqual(info["fragmentation"], 6 / 3)   # 手算 2.0
        self.assertEqual(info["tree_sha16"], contract.tree_sha16(tree))
        self.assertEqual(metrics.node_count(tree), 6)
        self.assertEqual(metrics.branch_count(tree), 3)
        self.assertAlmostEqual(metrics.fragmentation(tree), 2.0)
        self.assertEqual(metrics.max_depth(tree), 2)
        self.assertEqual(metrics.leaf_count(tree), 4)

    def test_single_node_boundary(self):
        tree = make_tree([("root", "只有一件事")], [])
        self.assertEqual(metrics.node_count(tree), 1)
        self.assertEqual(metrics.branch_count(tree), 0)
        self.assertEqual(metrics.fragmentation(tree), 0.0)     # 无分支：未拆解
        self.assertEqual(metrics.max_depth(tree), 0)
        self.assertEqual(metrics.leaf_count(tree), 1)
        self.assertEqual(metrics.edge_f1(tree, tree)["F1"], 1.0)  # 两侧空边集

    def test_empty_tree_is_explicit_error(self):
        for bad, reason in ((None, "unknown_tree"), ("abc", "unknown_tree"),
                            (42, "unknown_tree"), ({}, "empty_tree"),
                            ({"nodes": [], "edges": []}, "empty_tree"),
                            (treemod.Tree(), "empty_tree")):
            with self.assertRaises(metrics.MetricsError, msg=repr(bad)) as caught:
                metrics.node_count(bad)
            self.assertEqual(caught.exception.reason, reason)
            self.assertIsInstance(caught.exception, ValueError)

    def test_bad_structure_is_explicit_error(self):
        bad = make_tree([("root", "根"), ("a", "甲")],
                        [("root", "a"), ("root", "ghost")])
        with self.assertRaises(metrics.MetricsError) as caught:
            metrics.fragmentation(bad)
        self.assertEqual(caught.exception.reason, "structure_invalid")


class EdgeF1(unittest.TestCase):
    """二：完全相同＝1／全不同＝0／部分重叠手算。"""

    def test_identical_is_one(self):
        tree = sample_tree()
        out = metrics.edge_f1(tree, tree)
        self.assertEqual((out["P"], out["R"], out["F1"]), (1.0, 1.0, 1.0))
        self.assertEqual(out["n_common"], 5)
        self.assertEqual(out["key"], "id")

    def test_disjoint_is_zero(self):
        cand = make_tree([("root", "根"), ("a", "甲"), ("b", "乙")],
                         [("root", "a"), ("root", "b")])
        gold = make_tree([("root", "根"), ("c", "丙"), ("d", "丁")],
                         [("root", "c"), ("root", "d")])
        out = metrics.edge_f1(cand, gold)
        self.assertEqual((out["P"], out["R"], out["F1"]), (0.0, 0.0, 0.0))
        self.assertEqual(out["n_common"], 0)

    def test_partial_overlap_hand_computed(self):
        # 候选边 {r-a, a-a1, r-b}；银标边 {r-a, a-a1, r-c} → 交集 2，P=R=2/3。
        cand = make_tree(
            [("r", "根"), ("a", "甲"), ("a1", "甲一"), ("b", "乙")],
            [("r", "a"), ("a", "a1"), ("r", "b")], root="r")
        gold = make_tree(
            [("r", "根"), ("a", "甲"), ("a1", "甲一"), ("c", "丙")],
            [("r", "a"), ("a", "a1"), ("r", "c")], root="r")
        out = metrics.edge_f1(cand, gold)
        self.assertAlmostEqual(out["P"], 2 / 3)
        self.assertAlmostEqual(out["R"], 2 / 3)
        self.assertAlmostEqual(out["F1"], 2 / 3)
        self.assertEqual(out["n_candidate"], 3)
        self.assertEqual(out["n_silver"], 3)
        self.assertEqual(out["n_common"], 2)

    def test_title_key_aligns_across_namespaces(self):
        # id 全不同、标题同形 → key="title" 得 1；id 口径得 0。
        cand = make_tree([("root", "根"), ("n1", "甲"), ("n1a", "甲一")],
                         [("root", "n1"), ("n1", "n1a")])
        gold = make_tree([("node-0", "根"), ("x", "甲"), ("y", "甲一")],
                         [("node-0", "x"), ("x", "y")], root="node-0")
        self.assertEqual(metrics.edge_f1(cand, gold, key="title")["F1"], 1.0)
        self.assertEqual(metrics.edge_f1(cand, gold)["F1"], 0.0)
        with self.assertRaises(metrics.MetricsError):
            metrics.edge_f1(cand, gold, key="bogus")


class SilverAssets(unittest.TestCase):
    """三：快照可读、sha 与 PROVENANCE 一致、内容逐字节。"""

    def _provenance(self) -> str:
        return (ASSETS / "ASSETS-PROVENANCE.md").read_text(encoding="utf-8")

    def test_assets_readable_and_sha_matches(self):
        files = sorted(SILVER.glob("*.json"))
        self.assertGreaterEqual(len(files), 5)
        total = sum(p.stat().st_size for p in files)
        self.assertLess(total, 1_000_000)
        text = self._provenance()
        for path in files:
            data = path.read_bytes()
            line = next((ln for ln in text.splitlines()
                         if f"silver/{path.name}" in ln), None)
            self.assertIsNotNone(line, f"PROVENANCE 缺 {path.name}")
            match = re.findall(r"\b([0-9a-f]{64})\b", line)
            self.assertEqual(len(match), 1, line)
            self.assertEqual(hashlib.sha256(data).hexdigest(), match[0],
                             f"{path.name} 字节变了")
            case = json.loads(data)
            self.assertIsInstance(case.get("id"), str)
            self.assertTrue(case.get("groups"))

    def test_source_file_sha_recorded(self):
        self.assertIn("597542d254097ab53902d9b8d89648eb715b4fdbbee893ff763f162a7f0d2b88",
                      self._provenance())

    def test_silver_tree_expansion(self):
        case = json.loads((SILVER / "K-102.json").read_text(encoding="utf-8"))
        tree = metrics.silver_tree(case)
        info = contract.check_tree(tree.to_dict())     # 过契约判据
        self.assertEqual(info["root"], "root")
        self.assertEqual(len(tree.nodes), 9)           # 根＋1 组＋1 要点＋3×(子组＋要点)
        self.assertEqual(len(tree.edges), 8)
        self.assertEqual(metrics.max_depth(tree), 3)   # 根→组→子组→要点
        self.assertIn("打卡提醒", [n.title for n in tree.nodes.values()])
        # 内容不许改：要点原文逐字在树里
        self.assertIn("每天一键打卡", [n.title for n in tree.nodes.values()])

    def test_silver_tree_flat_case(self):
        case = json.loads((SILVER / "K-368.json").read_text(encoding="utf-8"))
        tree = metrics.silver_tree(case)
        self.assertEqual(metrics.branch_count(tree), 3)
        self.assertEqual(len(tree.nodes), 7)           # 根＋3×(组＋1 要点)


class ReadingsAssembly(unittest.TestCase):
    """四：字段与 contract 对齐；银标对表回填 silver_id 与 edge_f1。"""

    def test_fields_align_with_contract(self):
        tree = sample_tree()
        out = readings_mod.assemble(tree, calls=5, tokens=500, elapsed_ms=7)
        self.assertEqual(out["nodes"], 6)
        self.assertEqual(out["tree_sha16"], contract.tree_sha16(tree))
        self.assertEqual((out["calls"], out["tokens"], out["elapsed_ms"]),
                         (5, 500, 7))
        self.assertEqual(set(out["metrics"]), set(readings_mod.metric_fields()))
        self.assertAlmostEqual(out["metrics"]["fragmentation"], 2.0)
        self.assertIsNone(out["silver_id"])
        self.assertIsNone(out["edge_f1"])

    def test_readings_pass_normalize_output(self):
        tree = sample_tree()
        built = readings_mod.assemble(tree, calls=3, tokens=300, elapsed_ms=1)
        raw = {"ok": True, "mode": "decompose", "tree": tree,
               "readings": built, "rejected": [], "errors": [],
               "pipeline_sha": "0123456789abcdef"}
        out = contract.normalize_output(raw, "decompose")
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["readings"]["nodes"], 6)
        self.assertEqual(out["readings"]["tree_sha16"], contract.tree_sha16(tree))
        self.assertEqual(out["readings"]["metrics"], built["metrics"])

    def test_silver_comparison(self):
        case = json.loads((SILVER / "K-207.json").read_text(encoding="utf-8"))
        gold = metrics.silver_tree(case)
        same = readings_mod.assemble(gold, calls=1, tokens=10, silver=case)
        self.assertEqual(same["silver_id"], "K-207")
        self.assertEqual(same["edge_f1"]["F1"], 1.0)

        # 删掉「季度汇总报表」的要点（组退化为叶）→ 召回率下降、F1<1。
        broken_case = json.loads(json.dumps(case))
        broken_case["groups"][1]["points"] = []
        broken = metrics.silver_tree(broken_case)
        worse = readings_mod.assemble(broken, silver=case)
        self.assertLess(worse["edge_f1"]["F1"], 1.0)
        self.assertLess(worse["edge_f1"]["R"], 1.0)
        self.assertEqual(worse["silver_id"], "K-207")

    def test_empty_tree_readings_fail_closed(self):
        with self.assertRaises(metrics.MetricsError):
            readings_mod.assemble({"nodes": [], "edges": [], "root": "root"})


class PipelineWiring(unittest.TestCase):
    """五：decompose 里带 metrics；calls/tokens 照旧。"""

    def test_decompose_readings_carry_metrics(self):
        provider = ScriptedProvider([
            root_answer(["定位原因", "改代码"]),
            child_answer("定位原因"),
            child_answer("改代码"),
        ])
        out = pipeline.decompose("修登录超时", fill=fill.from_provider(provider))
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["tree"]["nodes"]), 3)
        readings = out["readings"]
        self.assertEqual(readings["nodes"], 3)
        self.assertEqual(readings["calls"], 3)
        self.assertEqual(readings["tokens"], 300)
        self.assertEqual(readings["metrics"]["nodes"], 3)
        self.assertEqual(readings["metrics"]["branches"], 2)
        self.assertAlmostEqual(readings["metrics"]["fragmentation"], 1.5)
        self.assertEqual(readings["tree_sha16"], contract.tree_sha16(out["tree"]))
        self.assertIsNone(readings["silver_id"])
        self.assertIsInstance(readings["elapsed_ms"], int)


class ZeroExternalFaces(unittest.TestCase):
    """六：新模块无仓外 import、无绝对路径、无 subprocess。"""

    def test_no_absolute_paths_or_repo_dirs(self):
        bad = []
        for name in M3_MODULES:
            text = (PACKAGE / name).read_text(encoding="utf-8")
            for needle in ("/Users/", "experiments/", "subprocess"):
                if needle in text:
                    bad.append(f"{name}: {needle}")
        self.assertEqual(bad, [])

    def test_no_external_imports(self):
        stdlib = set(sys.stdlib_module_names)
        bad = []
        for name in M3_MODULES:
            source = (PACKAGE / name).read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:      # 相对 import＝本仓
                        continue
                    roots = [(node.module or "").split(".")[0]]
                else:
                    continue
                for root in roots:
                    if root not in stdlib and root != "sihruntime":
                        bad.append(f"{name}: {root}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
