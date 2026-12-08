"""M1：本地意图管线（树模型＋卡协议＋填卡＋三闸＋挂枝）全离线自测。

脚本 provider 就是 `providers.OpenAICompatible` 的注入面简化版：
任何带 `complete(request) -> response` 的对象都能当「填卡端口」，本件用排队脚本
演员扮演——不接网、不花钱、每次跑一样。

覆盖（14 例）：
  端到端     根＋4 子 5 节点树、契约字段合规、readings 有 calls/tokens
  格式闸     坏 JSON 打回后重答通过／多键打回后重答通过
  覆盖闸     根卡 3 要点只答 2 → 打回
  矛盾闸     兄弟卡同槽异值 → 打回／子卡与祖先卡同槽异值 → 打回
  截断重试   第一次截断第二次成功 → 通过；两次截断 → ok=false
  挂枝       未声明面拒／跨面拒／同面重复拒／叶子不能长枝
  树模型     叶子长枝／多父／成环当场拒；from_dict 往返指纹不变
  两条断言   新模块无绝对路径、无仓外 import（仅 stdlib＋本仓）
"""
from __future__ import annotations

import ast
import json
import os
import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.intentpipe import (attach, cards, contract, fill, pipeline,  # noqa: E402
                                   tree as treemod, validate)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

PACKAGE = PATHS.get("runtime_sihruntime") / "intentpipe"
M1_MODULES = ("tree.py", "cards.py", "fill.py", "validate.py", "attach.py",
              "pipeline.py")


# ── 脚本 provider（零网络） ─────────────────────────────────────────────────
class ScriptedProvider:
    """按队列吐答案；每问一次记录一次请求。"""

    def __init__(self, answers, tokens=100, stop="stop"):
        self.answers = list(answers)
        self.tokens = tokens
        self.stop = stop
        self.requests: list[dict] = []

    def complete(self, request: dict) -> dict:
        self.requests.append(request)
        if not self.answers:
            raise AssertionError("脚本答案用尽（管线问得比预期多）")
        item = self.answers.pop(0)
        if isinstance(item, dict):
            return item
        return {"action": "final", "text": item, "usage": {"tokens": self.tokens},
                "stop_reason": self.stop}


def root_answer(children, *, title="修登录超时", covers=None, claims=None,
                extra=None):
    row = {
        "title": title,
        "covers": list(covers if covers is not None
                       else cards.ROOT_POINTS),
        "faces": [f"f{i + 1}" for i in range(len(children))],
        "children": [{"title": t, "face": f"f{i + 1}"}
                     for i, t in enumerate(children)],
        "leaf": False,
    }
    if claims is not None:
        row["claims"] = claims
    if extra:
        row.update(extra)
    return json.dumps(row, ensure_ascii=False)


def child_answer(title, *, claims=None):
    row = {"title": title, "covers": list(cards.CHILD_POINTS), "faces": [],
           "children": [], "leaf": True}
    if claims is not None:
        row["claims"] = claims
    return json.dumps(row, ensure_ascii=False)


def scripted(answers, **kw):
    return fill.from_provider(ScriptedProvider(answers, **kw))


class EndToEnd(unittest.TestCase):
    """一：一句话 → 一棵 5 节点树（根＋4 子），字段合规。"""

    def test_five_node_tree(self):
        provider = ScriptedProvider([
            root_answer(["定位超时分支", "复现问题", "加回退路径", "补回归测试"]),
            child_answer("定位超时分支"),
            child_answer("复现问题"),
            child_answer("加回退路径"),
            child_answer("补回归测试"),
        ])
        out = pipeline.decompose("修登录超时的回退路径",
                                 fill=fill.from_provider(provider))

        self.assertTrue(out["ok"], out)
        self.assertEqual(out["mode"], "decompose")
        self.assertEqual(set(out), set(contract.OUTPUT_FIELDS) - {"reason"})
        self.assertTrue(out["pipeline_sha"])
        tree = out["tree"]
        info = contract.check_tree(tree)          # 契约判据再来一遍
        self.assertEqual(len(tree["nodes"]), 5)
        self.assertEqual(len(tree["edges"]), 4)
        self.assertEqual(info["root"], "root")
        self.assertEqual(out["readings"]["nodes"], 5)
        self.assertEqual(out["readings"]["calls"], 5)
        self.assertEqual(out["readings"]["tokens"], 500)
        self.assertEqual(out["readings"]["truncated"], 0)
        self.assertEqual(out["rejected"], [])
        self.assertEqual(len(provider.requests), 5)


class FormatGate(unittest.TestCase):
    """二：坏 JSON／多键 → 格式闸打回，重答后通过。"""

    def test_bad_json_then_good(self):
        fill_fn = scripted([
            "{不是 JSON",
            root_answer(["定位原因"]),
            child_answer("定位原因"),
        ])
        out = pipeline.decompose("修登录超时", fill=fill_fn)
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["rejected"]), 1)
        self.assertEqual(out["rejected"][0]["gate"], "format")
        self.assertIn("不是合法 JSON", out["rejected"][0]["why"])
        self.assertEqual(out["readings"]["gates"]["format"], 1)

    def test_extra_key_then_good(self):
        fill_fn = scripted([
            root_answer(["定位原因"], extra={"vibe": "乐观"}),
            root_answer(["定位原因"]),
            child_answer("定位原因"),
        ])
        out = pipeline.decompose("修登录超时", fill=fill_fn)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["rejected"][0]["gate"], "format")
        self.assertIn("多键", out["rejected"][0]["why"])

    def test_three_bad_answers_fail_closed(self):
        bad = "{坏}"
        out = pipeline.decompose("修登录超时", fill=scripted([bad] * 3))
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "upstream_unavailable")
        self.assertIsNone(out["tree"])
        self.assertEqual(len(out["rejected"]), 3)
        self.assertEqual({row["gate"] for row in out["rejected"]}, {"format"})


class CoverageGate(unittest.TestCase):
    """三：父卡 3 要点只答 2 → 覆盖闸打回。"""

    def test_missing_point_then_good(self):
        fill_fn = scripted([
            root_answer(["定位原因"], covers=["goal", "scope"]),   # 缺 acceptance
            root_answer(["定位原因"]),
            child_answer("定位原因"),
        ])
        out = pipeline.decompose("修登录超时的回退路径", fill=fill_fn)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["rejected"][0]["gate"], "coverage")
        self.assertIn("acceptance", out["rejected"][0]["why"])

    def test_alien_point_rejected(self):
        card = cards.make_root_card("修登录超时")
        answer = cards.parse_answer(
            root_answer(["定位原因"], covers=["goal", "scope", "acceptance",
                                              "budget"]))
        problems = validate.check_coverage(card, answer)
        self.assertTrue(problems)
        self.assertIn("budget", problems[0])


class ContradictionGate(unittest.TestCase):
    """四：同一槽位两种互斥结论 → 矛盾闸打回（兄弟／祖先两面）。"""

    def test_sibling_slot_conflict_then_good(self):
        fill_fn = scripted([
            root_answer(["定位原因", "改代码"]),
            child_answer("定位原因", claims={"decision": "drop"}),
            child_answer("改代码", claims={"decision": "keep"}),
            child_answer("定位原因", claims={"decision": "keep"}),
            child_answer("改代码", claims={"decision": "keep"}),
        ])
        out = pipeline.decompose("修登录超时", fill=fill_fn)
        self.assertTrue(out["ok"], out)
        gates = [row["gate"] for row in out["rejected"]]
        self.assertIn("contradiction", gates)
        whys = " ".join(row["why"] for row in out["rejected"])
        self.assertIn("兄弟卡同槽异值", whys)

    def test_ancestor_slot_conflict_then_good(self):
        fill_fn = scripted([
            root_answer(["定位原因"], claims={"target": "ui"}),
            child_answer("定位原因", claims={"target": "api"}),
            child_answer("定位原因", claims={"target": "ui"}),
        ])
        out = pipeline.decompose("修登录超时", fill=fill_fn)
        self.assertTrue(out["ok"], out)
        whys = " ".join(row["why"] for row in out["rejected"])
        self.assertIn("与祖先卡同槽异值", whys)


class TruncationRetry(unittest.TestCase):
    """五：截断重试一次；两次仍截断如实报 truncated。"""

    def test_first_truncated_second_ok(self):
        provider = ScriptedProvider([
            {"action": "final", "text": '{"title": "半截', "usage": {"tokens": 8192},
             "stop_reason": "max_tokens"},
            {"action": "final", "text": "完整答案", "usage": {"tokens": 12},
             "stop_reason": "stop"},
        ])
        card = cards.make_root_card("修登录超时")
        out = fill.fill_card(card, provider=provider)
        self.assertFalse(out["truncated"])
        self.assertEqual(out["attempts"], 2)
        self.assertEqual(out["text"], "完整答案")
        self.assertEqual(out["tokens"], 8204)
        self.assertEqual(len(provider.requests), 2)
        # 2026-11-25 裁定：填卡组件**不带输出上限**——请求体不含 max_tokens
        # （引擎不替模型定输出额度；全仓唯一的 max tokens 配置项是跑批 token 账）。
        for request in provider.requests:
            self.assertNotIn("max_tokens", request)
        self.assertIn("精简", provider.requests[1]["task"])

    def test_two_truncations_pipeline_fails(self):
        truncated = {"action": "final", "text": '{"title": "半截',
                     "usage": {"tokens": 8192}, "stop_reason": "max_tokens"}
        out = pipeline.decompose(
            "修登录超时", fill=scripted([truncated] * 6))
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "upstream_unavailable")
        self.assertEqual(out["readings"]["calls"], 6)      # 3 轮 × 每轮重试 1 次
        self.assertEqual(out["readings"]["truncated"], 3)


class AttachRules(unittest.TestCase):
    """六：挂枝规则表（未声明面／跨面／同面重复／叶子长枝）。"""

    def _tree(self):
        t = treemod.Tree()
        t.add_node("root", "根", False, faces=("f1", "f2"))
        return t

    def test_face_must_be_declared(self):
        t = self._tree()
        out = attach.attach_children(t, "root", [
            {"id": "n1", "title": "甲", "face": "f9"}])
        self.assertFalse(out["ok"])
        self.assertEqual(out["rejected"][0]["rule"], attach.RULE_FACE)
        self.assertEqual(t.children_of("root"), [])

    def test_cross_face_rejected(self):
        t = self._tree()
        t.add_node("n1", "别的面的卡", False, faces=("f9",))
        t.add_edge("root", "n1")
        out = attach.attach_children(t, "root", [
            {"id": "n2", "title": "乙", "face": "f9"}])
        self.assertFalse(out["ok"])
        self.assertEqual(out["rejected"][0]["rule"], attach.RULE_CROSS)
        self.assertIn("n1", out["rejected"][0]["why"])

    def test_same_face_twice_rejected(self):
        t = self._tree()
        first = attach.attach_children(t, "root", [
            {"id": "n1", "title": "甲", "face": "f1"}])
        self.assertTrue(first["ok"], first)
        second = attach.attach_children(t, "root", [
            {"id": "n2", "title": "乙", "face": "f1"}])
        self.assertFalse(second["ok"])
        self.assertEqual(second["rejected"][0]["rule"], attach.RULE_UNIQUE)

    def test_leaf_cannot_branch(self):
        t = treemod.Tree()
        t.add_node("root", "根", True, faces=("f1",))
        out = attach.attach_children(t, "root", [
            {"id": "n1", "title": "甲", "face": "f1"}])
        self.assertFalse(out["ok"])
        self.assertFalse(out["invariant_ok"])

    def test_ok_attach_keeps_invariants(self):
        t = self._tree()
        out = attach.attach_children(t, "root", [
            {"id": "n1", "title": "甲", "face": "f1"},
            {"id": "n2", "title": "乙", "face": "f2"}])
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["accepted"], ["n1", "n2"])
        self.assertTrue(out["invariant_ok"])
        self.assertEqual(t.tree_sha(), out["tree_sha"])
        tree = t.to_dict()
        self.assertEqual(len(contract.check_tree(tree)["order"]), 3)


class TreeModel(unittest.TestCase):
    """七：树不变量加法拒坏形状；往返指纹不变。"""

    def test_leaf_branch_and_cycle_and_multiparent(self):
        t = treemod.Tree()
        t.add_node("root", "根", False, faces=("f1", "f2"))
        t.add_node("a", "甲", True)
        t.add_edge("root", "a")
        with self.assertRaises(treemod.TreeError):
            t.add_edge("a", "root")            # 叶子不能长枝
        t.add_node("b", "乙", False, faces=("f3",))
        with self.assertRaises(treemod.TreeError):
            t.add_edge("root", "b")
            t.add_edge("a", "b")               # 已有一条入边
        with self.assertRaises(treemod.TreeError):
            t.add_edge("b", "root")            # 成环

    def test_two_roots_rejected_at_validate(self):
        t = treemod.Tree()
        t.add_node("root", "根", False)
        t.add_node("a", "甲", True)
        t.add_node("b", "乙", True)
        t.add_edge("root", "a")
        with self.assertRaises(treemod.TreeError):
            t.validate()                       # b 是孤岛／第二根

    def test_from_dict_roundtrip_sha(self):
        t = treemod.Tree()
        t.add_node("root", "修登录超时", False, faces=("f1", "f2"),
                   card_id="root")
        t.add_node("n1", "定位原因", True, face="f1")
        t.add_node("n2", "改代码", True, face="f2")
        t.add_edge("root", "n1")
        t.add_edge("root", "n2")
        again = treemod.Tree.from_dict(t.to_dict())
        self.assertEqual(again.tree_sha(), t.tree_sha())
        self.assertEqual(again.to_dict(), t.to_dict())

    def test_from_dict_rejects_root_hint_mismatch(self):
        t = treemod.Tree()
        t.add_node("root", "根", False)
        t.add_node("a", "甲", True)
        t.add_edge("root", "a")
        bad = t.to_dict()
        bad["root"] = "bogus"
        with self.assertRaises(treemod.TreeError):
            treemod.Tree.from_dict(bad)


class DeviceWiring(unittest.TestCase):
    """九：设备面默认走本地管线（不再依赖外部子进程）；没端口即失败关闭。"""

    def test_device_uses_local_pipeline(self):
        from unittest import mock
        from sihruntime.devices import intent_decompose
        fill_fn = scripted([root_answer(["定位原因"]), child_answer("定位原因")])
        with mock.patch.dict(os.environ, {"SIH_INTENTPIPE_CMD": ""}, clear=False), \
                mock.patch("sihruntime.intentpipe.fill.from_env",
                           lambda **kw: fill_fn):
            out = intent_decompose(Path("."), "修登录超时")
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(out["tree"]["nodes"]), 2)
        self.assertEqual(out["pipeline_sha"], pipeline.PIPELINE_SHA)
        self.assertEqual(set(out), {"ok", "tree", "readings", "pipeline_sha"})

    def test_device_without_port_fails_closed(self):
        from unittest import mock
        from sihruntime.devices import DeviceError, intent_decompose
        with mock.patch.dict(os.environ, {"SIH_INTENTPIPE_CMD": "",
                                          "SIH_BASE_URL": ""}, clear=False), \
                mock.patch("sihruntime.intentpipe.fill.from_env",
                           lambda **kw: None):
            with self.assertRaises(DeviceError) as caught:
                intent_decompose(Path("."), "修登录超时")
        self.assertIn("upstream_unavailable", str(caught.exception))


class ZeroExternalFaces(unittest.TestCase):
    """八：两条硬断言——无绝对路径、无仓外 import。"""

    def test_no_absolute_paths(self):
        bad = []
        for name in M1_MODULES:
            text = (PACKAGE / name).read_text(encoding="utf-8")
            for needle in ("/Users/", "experiments/"):
                if needle in text:
                    bad.append(f"{name}: {needle}")
        self.assertEqual(bad, [], f"新模块出现机器路径或仓外目录: {bad}")

    def test_no_external_imports(self):
        stdlib = set(sys.stdlib_module_names)
        bad = []
        for name in M1_MODULES:
            source = (PACKAGE / name).read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    if node.level:          # 相对 import＝本仓
                        continue
                    roots = [(node.module or "").split(".")[0]]
                else:
                    continue
                for root in roots:
                    if root not in stdlib and root != "sihruntime":
                        bad.append(f"{name}: {root}")
        self.assertEqual(bad, [], f"新模块引了仓外模块: {bad}")

    def test_no_subprocess_in_local_pipeline(self):
        for name in ("pipeline.py", "fill.py", "attach.py", "validate.py",
                     "tree.py", "cards.py"):
            source = (PACKAGE / name).read_text(encoding="utf-8")
            self.assertNotIn("subprocess", source, name)


if __name__ == "__main__":
    unittest.main()
