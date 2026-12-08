"""M2：折叠层（四段律 P1/P2/P3/P4）全离线自测。

判据对照：预研件 `treefold_fold.py` 的四段律语义（只移植语义，不 import 仓外件）。
本件只测判据面，不测网络、不起子进程：

  P1 同承接面并   同父同 face 的兄弟并为一张／不同 face 不并
  P2 近面并       槽位重合恰好 0.8 并／0.63 不并／阈值是参数（0.85 不并）
  P3 空卡删       无要点无子节点 → 删；父节点记 dropped_children
  P4 层折叠       9 张 > 上限 8 → 折成一卡（留标题＋前 3 要点）／8 张零触发
  折叠账          五键齐全、只追加、可复算（重跑逐字节相同）
  不变量四件      根唯一／无环／叶子仍叶子／无孤立节点（各带负例对照）
  管线接线        decompose 后折叠、树仍过契约、compress ≤600 token
  零外挂          无绝对路径、无仓外 import、无 subprocess
"""
from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.intentpipe import cards, compress, contract, fill, fold  # noqa: E402
from sihruntime.intentpipe import pipeline  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

PACKAGE = PATHS.get("runtime_sihruntime") / "intentpipe"


# ── 夹具：契约树（nodes/edges/root），leaf 按出边自动定 ─────────────────────
def make_tree(rows, edges):
    kids = {src for src, _ in edges}
    nodes = []
    for row in rows:
        node = {"id": row["id"], "title": row["title"],
                "leaf": row["id"] not in kids}
        if row.get("face"):
            node["face"] = row["face"]
        if row.get("faces"):
            node["faces"] = list(row["faces"])
        if "points" in row:
            node["points"] = list(row["points"])
        nodes.append(node)
    return {"nodes": nodes,
            "edges": [{"from": src, "to": dst} for src, dst in edges],
            "root": rows[0]["id"]}


def two_similar(face_a="f1", face_b="f2"):
    """槽位重合恰好 0.8 的一对标题（9 个 CJK 二元组，共享 8 个）。"""
    return make_tree([
        {"id": "root", "title": "根", "face": ""},
        {"id": "a", "title": "定位登录超时的根因一", "face": face_a},
        {"id": "b", "title": "定位登录超时的根因二", "face": face_b},
    ], [("root", "a"), ("root", "b")])


def near_miss():
    """差一点：共享 7 个二元组，Jaccard＝7/11≈0.636 < 0.8。"""
    return make_tree([
        {"id": "root", "title": "根"},
        {"id": "a", "title": "定位登录超时的根因一", "face": "f1"},
        {"id": "b", "title": "定位登录超时的根源一", "face": "f2"},
    ], [("root", "a"), ("root", "b")])


def wide(children):
    """根下挂一批叶子（face f1..fn，标题互不相似）。"""
    rows = [{"id": "root", "title": "根"}]
    edges = []
    for i, title in enumerate(children, start=1):
        rows.append({"id": f"n{i}", "title": title, "face": f"f{i}"})
        edges.append(("root", f"n{i}"))
    return make_tree(rows, edges)


# ── P1 同承接面并 ─────────────────────────────────────────────────────────
class P1SameFace(unittest.TestCase):
    def test_same_face_siblings_merge(self):
        tree = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲", "face": "f1"},
            {"id": "b", "title": "乙", "face": "f1"},
            {"id": "c", "title": "丙", "face": "f2"},
        ], [("root", "a"), ("root", "b"), ("root", "c")])
        out = fold.fold(tree)
        self.assertTrue(out["ok"], out)
        ids = [node["id"] for node in out["tree"]["nodes"]]
        self.assertEqual(sorted(ids), ["a", "c", "root"])
        self.assertEqual([nid for nid in ids if nid != "root"], ["a", "c"])
        merged = next(n for n in out["tree"]["nodes"] if n["id"] == "a")
        self.assertEqual(merged["title"], "甲；乙")       # 按 id 序「；」拼接
        event = out["ledger"][0]
        self.assertEqual(event["phase"], "P1")
        self.assertEqual(event["merged_from"], ["b"])
        self.assertEqual(event["merged_to"], "a")
        self.assertEqual(out["readings"]["phases"]["P1"], 1)

    def test_different_face_not_merged(self):
        tree = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲", "face": "f1"},
            {"id": "b", "title": "乙", "face": "f2"},
        ], [("root", "a"), ("root", "b")])
        out = fold.fold(tree)
        self.assertEqual(out["ledger"], [])
        self.assertEqual(len(out["tree"]["nodes"]), 3)

    def test_children_lift_to_survivor(self):
        tree = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲", "face": "f1"},
            {"id": "b", "title": "乙", "face": "f1"},
            {"id": "b1", "title": "乙一", "face": "g1"},
        ], [("root", "a"), ("root", "b"), ("b", "b1")])
        out = fold.fold(tree)
        root_kids = [edge["to"] for edge in out["tree"]["edges"]
                     if edge["from"] == "root"]
        self.assertEqual(root_kids, ["b"])               # 有子节点者存活（叶子不长枝）
        survivors = {n["id"]: n for n in out["tree"]["nodes"]}
        self.assertFalse(survivors["b"]["leaf"])          # 上提后仍是枝
        self.assertEqual(survivors["b"]["title"], "甲；乙")
        self.assertTrue(survivors["b1"]["leaf"])          # 原叶子仍叶子


# ── P2 近面并 ─────────────────────────────────────────────────────────────
class P2NearFace(unittest.TestCase):
    def test_at_threshold_merges(self):
        out = fold.fold(two_similar())
        self.assertEqual(out["readings"]["phases"]["P2"], 1)
        self.assertEqual(len(out["tree"]["nodes"]), 2)
        event = out["ledger"][0]
        self.assertEqual(event["phase"], "P2")
        self.assertIn("0.800", event["why"])
        self.assertIn("承接面不同", event["why"])

    def test_just_below_threshold_not_merged(self):
        out = fold.fold(near_miss())
        self.assertEqual(out["ledger"], [])
        self.assertEqual(len(out["tree"]["nodes"]), 3)

    def test_threshold_is_a_parameter(self):
        out = fold.fold(two_similar(), {"p2_threshold": 0.85})
        self.assertEqual(out["readings"]["phases"]["P2"], 0)
        self.assertEqual(len(out["tree"]["nodes"]), 3)
        # 放宽到 0.6 则连「差一点」那对也并
        loose = fold.fold(near_miss(), {"p2_threshold": 0.6})
        self.assertEqual(loose["readings"]["phases"]["P2"], 1)

    def test_p2_can_be_switched_off(self):
        out = fold.fold(two_similar(), {"P2": False})
        self.assertEqual(out["ledger"], [])
        self.assertEqual(len(out["tree"]["nodes"]), 3)

    def test_merge_unions_declared_faces(self):
        tree = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "定位登录超时的根因一", "face": "f1",
             "faces": ["g1"]},
            {"id": "b", "title": "定位登录超时的根因二", "face": "f2",
             "faces": ["g2"]},
            {"id": "a1", "title": "看日志", "face": "g1"},
            {"id": "b1", "title": "查配置", "face": "g2"},
        ], [("root", "a"), ("root", "b"), ("a", "a1"), ("b", "b1")])
        out = fold.fold(tree)
        merged = next(n for n in out["tree"]["nodes"] if n["id"] == "a")
        self.assertEqual(merged["faces"], ["g1", "g2"])   # 承接面声明取并集
        self.assertEqual(sorted(merged["faces"]), ["g1", "g2"])


# ── P3 空卡删 ─────────────────────────────────────────────────────────────
class P3EmptyCard(unittest.TestCase):
    def test_empty_card_dropped_and_parent_records(self):
        tree = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲", "face": "f1"},
            {"id": "empty", "title": "……", "face": "f2", "points": []},
        ], [("root", "a"), ("root", "empty")])
        out = fold.fold(tree)
        ids = [n["id"] for n in out["tree"]["nodes"]]
        self.assertEqual(sorted(ids), ["a", "root"])
        parent = next(n for n in out["tree"]["nodes"] if n["id"] == "root")
        self.assertEqual(parent["dropped_children"], ["empty"])
        event = out["ledger"][0]
        self.assertEqual(event["phase"], "P3")
        self.assertEqual(event["merged_from"], ["empty"])
        self.assertEqual(event["merged_to"], "root")
        self.assertIn("dropped_children", event["why"])

    def test_node_with_points_is_kept(self):
        tree = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲", "face": "f1"},
        ], [("root", "a")])
        out = fold.fold(tree)
        self.assertEqual(out["ledger"], [])
        self.assertEqual(len(out["tree"]["nodes"]), 2)


# ── P4 层折叠兜底 ─────────────────────────────────────────────────────────
class P4LayerFold(unittest.TestCase):
    NINE = ["任务甲", "任务乙", "任务丙", "任务丁", "任务戊",
            "任务己", "任务庚", "任务辛", "任务壬"]

    def test_over_limit_folds_layer(self):
        out = fold.fold(wide(self.NINE))           # 9 > 默认上限 8
        self.assertEqual(out["readings"]["phases"]["P4"], 1)
        self.assertEqual(len(out["tree"]["nodes"]), 2)
        event = out["ledger"][0]
        self.assertEqual(event["phase"], "P4")
        self.assertEqual(len(event["merged_from"]), 9)
        self.assertEqual(event["merged_to"], "g-n1")
        self.assertIn("上限 8", event["why"])

    def test_not_over_limit_zero_trigger(self):
        out = fold.fold(wide(self.NINE[:8]))       # 8 ＝ 上限，不触发
        self.assertEqual(out["readings"]["phases"]["P4"], 0)
        self.assertEqual(out["ledger"], [])
        self.assertEqual(len(out["tree"]["nodes"]), 9)

    def test_keeps_title_and_first_three_points(self):
        rows = [{"id": "root", "title": "根"}]
        edges = []
        for i, title in enumerate(self.NINE, start=1):
            rows.append({"id": f"n{i}", "title": title, "face": f"f{i}",
                         "points": [f"要点{i}甲", f"要点{i}乙", f"要点{i}丙",
                                    f"要点{i}丁"]})
            edges.append(("root", f"n{i}"))
        out = fold.fold(make_tree(rows, edges))
        merged = next(n for n in out["tree"]["nodes"] if n["id"].startswith("g-"))
        self.assertEqual(merged["title"], "任务甲")
        self.assertEqual(merged["points"],
                         ["要点1甲", "要点1乙", "要点1丙"])
        self.assertEqual(out["ledger"][0]["kept"], merged["points"])

    def test_folds_deepest_layer_first(self):
        # 根下 3 张（不超限），最深一层 9 张 > 上限 → 折最深那层
        rows = [{"id": "root", "title": "根"},
                {"id": "a", "title": "甲", "face": "f1", "points": ["甲要点"]}]
        edges = [("root", "a")]
        for i in range(1, 10):
            rows.append({"id": f"n{i}", "title": f"子任务{i}", "face": f"g{i}"})
            edges.append(("a", f"n{i}"))
        out = fold.fold(make_tree(rows, edges))
        event = out["ledger"][0]
        self.assertEqual(len(event["merged_from"]), 9)
        self.assertTrue(event["merged_to"].startswith("g-"))
        kids_of_root = [e["to"] for e in out["tree"]["edges"]
                        if e["from"] == "root"]
        self.assertEqual(kids_of_root, ["a"])           # 根下那层没动


# ── 折叠账 ────────────────────────────────────────────────────────────────
class FoldLedger(unittest.TestCase):
    def _busy_tree(self):
        return make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲", "face": "f1"},
            {"id": "b", "title": "乙", "face": "f1"},
            {"id": "c", "title": "定位登录超时的根因一", "face": "f2"},
            {"id": "d", "title": "定位登录超时的根因二", "face": "f3"},
            {"id": "e", "title": "……", "face": "f4", "points": []},
        ], [("root", "a"), ("root", "b"), ("root", "c"),
            ("root", "d"), ("root", "e")])

    def test_fields_complete_and_ordered(self):
        out = fold.fold(self._busy_tree())
        self.assertGreaterEqual(len(out["ledger"]), 3)
        for event in out["ledger"]:
            self.assertEqual(set(event),
                             {"phase", "merged_from", "merged_to", "kept", "why"})
            self.assertIn(event["phase"], fold.PHASES)
            self.assertIsInstance(event["merged_from"], list)
            self.assertTrue(event["merged_from"])
            self.assertIsInstance(event["merged_to"], str)
            self.assertTrue(event["merged_to"])
            self.assertIsInstance(event["kept"], list)
            self.assertIsInstance(event["why"], str)
            self.assertTrue(event["why"])
        phases = [event["phase"] for event in out["ledger"]]
        self.assertEqual(phases, sorted(phases, key=fold.PHASES.index))

    def test_recompute_is_byte_identical(self):
        tree = self._busy_tree()
        first = fold.fold(tree)
        again = fold.recompute(tree)
        self.assertEqual(first["ledger"], again)
        self.assertEqual(first["ledger_sha16"],
                         fold.fold(tree)["ledger_sha16"])
        self.assertEqual(len(again), first["readings"]["events"])

    def test_idempotent_second_run_is_silent(self):
        tree = self._busy_tree()
        first = fold.fold(tree)
        second = fold.fold(first["tree"])
        self.assertEqual(second["ledger"], [])
        self.assertFalse(second["readings"]["changed"])
        self.assertEqual(second["tree_sha16"], first["tree_sha16"])
        self.assertEqual(second["tree"], first["tree"])


# ── 不变量四件（各带负例对照）──────────────────────────────────────────────
class FoldInvariants(unittest.TestCase):
    def setUp(self):
        self.before = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲", "face": "f1"},
            {"id": "b", "title": "乙", "face": "f1"},
            {"id": "c", "title": "丙", "face": "f2"},
        ], [("root", "a"), ("root", "b"), ("root", "c")])
        self.after = fold.fold(self.before)["tree"]

    def test_root_unique(self):
        report = fold.check_invariants(self.before, self.after)
        self.assertTrue(report["root_unique"], report)
        two_roots = make_tree([
            {"id": "root", "title": "根"},
            {"id": "x", "title": "孤根"},
        ], [])
        bad = fold.check_invariants(self.before, two_roots)
        self.assertFalse(bad["root_unique"])
        self.assertFalse(bad["ok"])

    def test_acyclic(self):
        report = fold.check_invariants(self.before, self.after)
        self.assertTrue(report["acyclic"], report)
        cyclic = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲"},
            {"id": "b", "title": "乙"},
        ], [("root", "a"), ("a", "b"), ("b", "a")])
        self.assertFalse(fold.check_invariants(self.before, cyclic)["acyclic"])

    def test_leaves_kept(self):
        report = fold.check_invariants(self.before, self.after)
        self.assertTrue(report["leaves_kept"], report)
        grown = make_tree([
            {"id": "root", "title": "根"},
            {"id": "a", "title": "甲"},
            {"id": "a1", "title": "甲一"},
        ], [("root", "a"), ("a", "a1")])
        self.assertFalse(fold.check_invariants(self.before, grown)["leaves_kept"])

    def test_no_dangling_edges(self):
        report = fold.check_invariants(self.before, self.after)
        self.assertTrue(report["no_dangling"], report)
        dangling = make_tree([{"id": "root", "title": "根"},
                              {"id": "a", "title": "甲"}], [("root", "a")])
        dangling["edges"].append({"from": "root", "to": "ghost"})
        bad = fold.check_invariants(self.before, dangling)
        self.assertFalse(bad["no_dangling"])
        self.assertFalse(bad["ok"])

    def test_fold_result_carries_invariant_report(self):
        out = fold.fold(self.before)
        self.assertTrue(out["invariants"]["ok"], out["invariants"])
        self.assertEqual(set(out["invariants"]),
                         {"ok", "root_unique", "acyclic", "leaves_kept",
                          "no_dangling", "why"})

    def test_folded_tree_still_passes_contract(self):
        contract.check_tree(self.after)          # 不抛即合规
        self.assertEqual(set(self.after), {"nodes", "edges", "root"})


# ── 策略与输入闸 ──────────────────────────────────────────────────────────
class FoldPolicy(unittest.TestCase):
    def test_defaults(self):
        pol = fold.resolve_policy(None)
        self.assertEqual(pol, fold.DEFAULT_POLICY)
        self.assertTrue(pol["P1"] and pol["P2"] and pol["P3"] and pol["P4"])
        self.assertEqual(pol["p2_threshold"], 0.8)
        self.assertEqual(pol["max_children"], 8)

    def test_unknown_key_rejected(self):
        with self.assertRaises(fold.FoldError) as caught:
            fold.resolve_policy({"P9": True})
        self.assertEqual(caught.exception.reason, "bad_input")

    def test_bad_values_rejected(self):
        for policy in ({"p2_threshold": 0}, {"p2_threshold": 1.5},
                       {"max_children": 1}, {"max_children": True},
                       {"P1": "yes"}):
            with self.assertRaises(fold.FoldError):
                fold.resolve_policy(policy)

    def test_bad_tree_rejected(self):
        with self.assertRaises(fold.FoldError) as caught:
            fold.fold({"nodes": [], "edges": [], "root": "root"})
        self.assertEqual(caught.exception.reason, "structure_invalid")


# ── 管线接线（decompose → fold）───────────────────────────────────────────
class ScriptedProvider:
    def __init__(self, answers):
        self.answers = list(answers)

    def complete(self, request):
        return {"action": "final", "text": self.answers.pop(0),
                "usage": {"tokens": 10}, "stop_reason": "stop"}


def root_answer(children, *, title="修登录超时"):
    import json
    return json.dumps({
        "title": title,
        "covers": list(cards.ROOT_POINTS),
        "faces": [f"f{i + 1}" for i in range(len(children))],
        "children": [{"title": t, "face": f"f{i + 1}"}
                     for i, t in enumerate(children)],
        "leaf": False,
    }, ensure_ascii=False)


def child_answer(title):
    import json
    return json.dumps({"title": title, "covers": list(cards.CHILD_POINTS),
                       "faces": [], "children": [], "leaf": True},
                      ensure_ascii=False)


class PipelineWiring(unittest.TestCase):
    SIMILAR = ["定位登录超时的根因一", "定位登录超时的根因二"]

    def test_decompose_folds_near_face_siblings(self):
        provider = ScriptedProvider([root_answer(self.SIMILAR)]
                                    + [child_answer(t) for t in self.SIMILAR])
        out = pipeline.decompose("修登录超时", fill=fill.from_provider(provider))
        self.assertTrue(out["ok"], out)
        contract.check_tree(out["tree"])                 # 折叠后仍过契约
        self.assertEqual(len(out["tree"]["nodes"]), 2)   # 根＋并后一张
        self.assertEqual(out["readings"]["fold"]["phases"]["P2"], 1)
        self.assertTrue(out["readings"]["fold"]["changed"])
        self.assertTrue(out["readings"]["fold"]["invariants"])
        self.assertEqual(out["readings"]["nodes"], 2)

    def test_policy_off_leaves_tree_untouched(self):
        children = ["定位原因", "复现问题", "加回退路径"]
        provider = ScriptedProvider([root_answer(children)]
                                    + [child_answer(t) for t in children])
        off = {"P1": False, "P2": False, "P3": False, "P4": False}
        out = pipeline.decompose("修登录超时", fill=fill.from_provider(provider),
                                 policy=off)
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["tree"]["nodes"]), 4)
        self.assertEqual(out["readings"]["fold"]["events"], 0)
        self.assertFalse(out["readings"]["fold"]["changed"])

    def test_folded_tree_compresses_within_budget(self):
        names = [f"任务{chr(0x7532 + i)}甲去办这件事" for i in range(12)]
        provider = ScriptedProvider([root_answer(names)]
                                    + [child_answer(t) for t in names])
        out = pipeline.decompose("修登录超时", fill=fill.from_provider(provider))
        self.assertTrue(out["ok"], out)
        comp = compress.compress_tree(out["tree"])
        self.assertTrue(comp["ok"], comp)
        self.assertLessEqual(comp["tokens"], compress.BUDGET_TOKENS)


# ── 零外挂三条硬断言 ──────────────────────────────────────────────────────
class ZeroExternalFaces(unittest.TestCase):
    SOURCE = (PACKAGE / "fold.py").read_text(encoding="utf-8")

    def test_no_absolute_paths(self):
        for needle in ("/Users/", "experiments/", "file://"):
            self.assertNotIn(needle, self.SOURCE)

    def test_no_external_imports(self):
        stdlib = set(sys.stdlib_module_names)
        bad = []
        for node in ast.walk(ast.parse(self.SOURCE)):
            if isinstance(node, ast.Import):
                roots = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue
                roots = [(node.module or "").split(".")[0]]
            else:
                continue
            for root in roots:
                if root not in stdlib and root != "sihruntime":
                    bad.append(root)
        self.assertEqual(bad, [], f"fold.py 引了仓外模块: {bad}")

    def test_no_subprocess(self):
        self.assertNotIn("subprocess", self.SOURCE)


if __name__ == "__main__":
    unittest.main()
