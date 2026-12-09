"""B1：意图管线消费侧契约（形状 / 失败枚举 / 树校验 / 压缩 / 子进程适配）。

全部离线，纯标准库：上游用 `python -c` 假命令扮演，不碰真云端、不 import 对方代码。
覆盖 20 例：
  contract  正常树／缺 id／环／多根／悬空边／叶子带子／节点超限／正文超限／
            未知 mode／未知输入键／输出多余键／域不合／缺 pipeline_sha／成功带 reason
  adapter   未配置／超时／非零退出／坏 JSON／正常往返
  compress  3000 token → ≤600 且保留根与一级／小树原样／一级撑爆兜底／坏树拒
"""
from __future__ import annotations

import json
import os
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock


from sihruntime.intentpipe import adapter, compress, contract  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def small_tree():
    return {
        "nodes": [
            {"id": "root", "title": "修登录超时", "leaf": False},
            {"id": "a", "title": "定位原因", "leaf": False},
            {"id": "a1", "title": "看日志", "leaf": True},
            {"id": "a2", "title": "复现", "leaf": True},
            {"id": "b", "title": "改代码", "leaf": False},
            {"id": "b1", "title": "加超时", "leaf": True},
        ],
        "edges": [
            {"from": "root", "to": "a"},
            {"from": "root", "to": "b"},
            {"from": "a", "to": "a1"},
            {"from": "a", "to": "a2"},
            {"from": "b", "to": "b1"},
        ],
    }


def good_output(tree=None, mode="decompose", sha="0123456789abcdef"):
    return {
        "ok": True, "mode": mode, "tree": tree or small_tree(),
        "readings": {}, "rejected": [], "errors": [], "pipeline_sha": sha,
    }


def big_tree(leaves_per_branch=100, title_len=24):
    title = ("叶子标题" * 10)[:title_len]
    nodes = [
        {"id": "root", "title": "做一件很大的事", "leaf": False},
    ]
    edges = []
    for bi in range(3):
        bid = f"b{bi}"
        nodes.append({"id": bid, "title": f"分支{bi}", "leaf": False})
        edges.append({"from": "root", "to": bid})
        for li in range(leaves_per_branch):
            lid = f"{bid}-l{li}"
            nodes.append({"id": lid, "title": title, "leaf": True})
            edges.append({"from": bid, "to": lid})
    return {"nodes": nodes, "edges": edges}


def cmd_of(script: str) -> str:
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"


FAKE_OK = """
import json, sys
req = json.load(sys.stdin)
tree = {"nodes": [{"id": "r", "title": "根", "leaf": False},
                  {"id": "a", "title": "甲", "leaf": True}],
        "edges": [{"from": "r", "to": "a"}]}
print(json.dumps({"ok": True, "mode": req["mode"], "tree": tree,
                  "readings": {"upstream": "fake"}, "rejected": [],
                  "errors": [], "pipeline_sha": "0123456789abcdef"},
                 ensure_ascii=False))
"""


class ContractTest(unittest.TestCase):
    def test_valid_tree_passes(self):
        out = contract.normalize_output(good_output(), "decompose")
        self.assertTrue(out["ok"])
        self.assertEqual(out["mode"], "decompose")
        self.assertEqual(out["readings"]["nodes"], 6)
        self.assertEqual(len(out["readings"]["tree_sha16"]), 16)

    def test_missing_id_is_structure_invalid(self):
        tree = small_tree()
        del tree["nodes"][2]["id"]
        out = contract.normalize_output(good_output(tree), "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "structure_invalid")
        self.assertIn("id", out["errors"][0]["detail"])

    def test_cycle_is_structure_invalid(self):
        tree = {
            "nodes": [
                {"id": "r", "title": "根", "leaf": False},
                {"id": "a", "title": "甲", "leaf": False},
                {"id": "b", "title": "乙", "leaf": True},
            ],
            "edges": [{"from": "r", "to": "a"}, {"from": "a", "to": "b"},
                      {"from": "b", "to": "a"}],
        }
        out = contract.normalize_output(good_output(tree), "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "structure_invalid")

    def test_multiple_roots_is_structure_invalid(self):
        tree = {
            "nodes": [
                {"id": "r1", "title": "根一", "leaf": False},
                {"id": "x", "title": "子一", "leaf": True},
                {"id": "r2", "title": "根二", "leaf": False},
                {"id": "y", "title": "子二", "leaf": True},
            ],
            "edges": [{"from": "r1", "to": "x"}, {"from": "r2", "to": "y"}],
        }
        out = contract.normalize_output(good_output(tree), "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "structure_invalid")
        self.assertIn("根须唯一", out["errors"][0]["detail"])

    def test_dangling_edge_is_structure_invalid(self):
        tree = small_tree()
        tree["edges"].append({"from": "a1", "to": "ghost"})
        out = contract.normalize_output(good_output(tree), "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "structure_invalid")

    def test_leaf_with_child_is_structure_invalid(self):
        tree = small_tree()
        tree["nodes"][2]["leaf"] = False  # a1 原本是叶子
        out = contract.normalize_output(good_output(tree), "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "structure_invalid")

    def test_tree_over_node_budget(self):
        out = contract.normalize_output(
            good_output(), "decompose", {"max_nodes": 3})
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "over_budget")

    def test_text_over_budget(self):
        with self.assertRaises(contract.ContractError) as ctx:
            contract.check_input(
                "decompose", {"text": "x" * 50, "options": {"max_text_chars": 10}})
        self.assertEqual(ctx.exception.reason, "over_budget")

    def test_unknown_mode_is_bad_input(self):
        with self.assertRaises(contract.ContractError) as ctx:
            contract.check_input("explode", {"text": "hi"})
        self.assertEqual(ctx.exception.reason, "bad_input")

    def test_unknown_input_key_is_bad_input(self):
        with self.assertRaises(contract.ContractError) as ctx:
            contract.check_input("decompose", {"text": "hi", "extra": 1})
        self.assertEqual(ctx.exception.reason, "bad_input")

    def test_extra_output_key_is_bad_input(self):
        raw = good_output()
        raw["surprise"] = 1
        out = contract.normalize_output(raw, "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "bad_input")
        self.assertIn("surprise", out["errors"][0]["detail"])

    def test_domain_violation(self):
        with self.assertRaises(contract.ContractError) as ctx:
            contract.check_input(
                "decompose", {"text": "hi", "options": {"domain": "crypto"}})
        self.assertEqual(ctx.exception.reason, "domain_violation")

    def test_missing_pipeline_sha_is_upstream_unavailable(self):
        out = contract.normalize_output(
            good_output(sha="   "), "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "upstream_unavailable")

    def test_success_must_not_carry_reason(self):
        raw = good_output()
        raw["reason"] = "bad_input"
        out = contract.normalize_output(raw, "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "bad_input")

    def test_output_mode_mismatch_is_bad_input(self):
        out = contract.normalize_output(good_output(mode="validate"), "decompose")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "bad_input")


class AdapterTest(unittest.TestCase):
    PAYLOAD = {"text": "修一下登录超时"}

    def test_unconfigured_is_upstream_unavailable(self):
        with mock.patch.dict(os.environ, {"SIH_INTENTPIPE_CMD": ""}):
            out = adapter.run("decompose", self.PAYLOAD)
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "upstream_unavailable")
        self.assertIn("SIH_INTENTPIPE_CMD", out["errors"][0]["detail"])

    def test_timeout_is_upstream_unavailable(self):
        cmd = cmd_of("import time\ntime.sleep(5)\n")
        out = adapter.run("decompose", self.PAYLOAD, cmd, timeout=0.3)
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "upstream_unavailable")
        self.assertIn("超时", out["errors"][0]["detail"])

    def test_nonzero_exit_is_upstream_unavailable(self):
        cmd = cmd_of("import sys\nsys.stderr.write('boom')\nsys.exit(3)\n")
        out = adapter.run("decompose", self.PAYLOAD, cmd)
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "upstream_unavailable")
        self.assertIn("3", out["errors"][0]["detail"])
        self.assertEqual(out["readings"]["exit_code"], 3)

    def test_bad_json_is_upstream_unavailable(self):
        cmd = cmd_of("print('not json at all')\n")
        out = adapter.run("decompose", self.PAYLOAD, cmd)
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "upstream_unavailable")

    def test_success_roundtrip_records_readings(self):
        out = adapter.run("decompose", self.PAYLOAD, cmd_of(FAKE_OK))
        self.assertTrue(out["ok"])
        self.assertEqual(out["pipeline_sha"], "0123456789abcdef")
        self.assertEqual(out["readings"]["upstream"], "fake")
        self.assertIsInstance(out["readings"]["elapsed_ms"], int)
        self.assertEqual(out["readings"]["exit_code"], 0)
        self.assertEqual(len(out["readings"]["cmd_sha16"]), 16)
        self.assertEqual(out["tree"]["nodes"][0]["id"], "r")


class CompressTest(unittest.TestCase):
    def _tokens(self, text):
        from sihruntime.context import section_tokens
        return section_tokens(text)

    def test_big_tree_compressed_to_600_keeping_root_and_level1(self):
        tree = big_tree()
        raw_tokens = self._tokens(compress.render(tree))
        self.assertGreater(raw_tokens, 3000)
        res = compress.compress_tree(tree)
        self.assertTrue(res["ok"])
        self.assertLessEqual(res["tokens"], 600)
        self.assertEqual(res["tokens"], self._tokens(res["text"]))
        self.assertTrue(res["text"].startswith("（已压缩，原 "))
        self.assertIn(f"原 {len(tree['nodes'])} 节点", res["text"])
        self.assertIn(tree["nodes"][0]["title"], res["text"])
        for bi in range(3):
            self.assertIn(f"分支{bi}", res["text"])
        self.assertTrue(res["dropped"])
        self.assertLess(res["nodes"], len(tree["nodes"]))

    def test_small_tree_unchanged_no_header(self):
        res = compress.compress_tree(small_tree())
        self.assertTrue(res["ok"])
        self.assertFalse(res["compressed"])
        self.assertEqual(res["dropped"], [])
        self.assertLessEqual(res["tokens"], 600)
        self.assertTrue(res["text"].startswith(compress.HEADER_PREFIX))
        self.assertEqual(len([ln for ln in res["text"].splitlines()
                              if ln.startswith(("- ", "  - "))]), 5)
        self.assertIn(compress.LEAF_MARK, res["text"])
        self.assertIn(compress.BRANCH_MARK, res["text"])

    def test_one_level_blast_still_lands_under_budget(self):
        nodes = [{"id": "root", "title": "根", "leaf": False}]
        edges = []
        for i in range(40):
            nid = f"n{i}"
            nodes.append({"id": nid, "title": "很长的一级标题" * 10, "leaf": True})
            edges.append({"from": "root", "to": nid})
        res = compress.compress_tree({"nodes": nodes, "edges": edges})
        self.assertTrue(res["ok"])
        self.assertLessEqual(res["tokens"], 600)
        self.assertEqual(res["tokens"], self._tokens(res["text"]))

    def test_invalid_tree_rejected(self):
        tree = small_tree()
        tree["nodes"][0]["leaf"] = True
        res = compress.compress_tree(tree)
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "structure_invalid")


if __name__ == "__main__":
    unittest.main()
