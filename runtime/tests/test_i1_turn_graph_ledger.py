"""I1 轮次／图／账本口径钉面——批 I1 考题（绑定 law/turn-as-count 的裁定口径）。

对象：三条口径一旦被改回去，本件必红：
  一 轮次：第二参／轮次位一律 `count`；`time` 只给真正的时刻；
    `last_progress` 的**返回值**仍是 `time`（口径明文：不要改成 count）。
  二 图：`edge : id -> id`（一条边连两个节点）；ONT-02 条文按新签名改调用侧。
  三 账本：`L0/L1 : set content`；`hash(L0)` 已改 `hash(serialize(L0))`，
    且新立 `serialize : set content -> content`、词册有词条、身份波已逐条申报。

跑法：仓根 `env PYTHONPATH=runtime python3 -m unittest runtime.tests.test_i1_turn_graph_ledger`
（close 闸按 `runtime/tests/test_*.py` 形状实跑）。
"""
from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(REPO / "py"))
import sys
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
LAW = PATHS.get("core_law")
MODEL = PATHS.get("core_mathematical_model")

# 口径①：轮次／轮次位＝count（改前是 time 或 id）
TURN_COUNT = {
    "ctx": "id -> count -> set content",
    "sections": "id -> count -> set content",
    "ctx_version": "id -> count -> content",
    "spent": "id -> count -> count",
    "turn_at": "id -> count",
    "turn_no": "id -> count -> count",
    "ctx_recorded": "id -> count",
    "changed": "content -> count",
    "selected": "content -> count",
    "dropped": "content -> count",
    "payload": "id -> count -> content",
    "payload_hash": "id -> count -> content",
    "recorded": "id -> count -> content",
    "cold_face": "id -> count -> set content",
    "query": "set claim -> count",
    "handoff": "id -> id -> count",
    "call_in_turn": "count -> id",
    "result_in_turn": "count -> id",
    "calls_in_turn": "id -> count -> count",
    "responded_tokens": "id -> count -> count",
    "stable_prefix": "id -> count -> set content",
    "last_progress": "id -> count -> time",   # 返回值仍 time
    "advanced": "content -> count",
    "silent": "count",
    "nudged_window": "count",
    "stalled": "id -> count -> time",
    "stall_threshold": "id -> time",
    "intent.P_post": "count -> id -> state -> real",
    "intent.P_pred": "count -> id -> state -> real",
    "intent.P_s": "count -> state -> real",
    "intent.P_upd": "count -> id -> state -> real",
    "intent.Z": "count -> real",
    "intent.log_odds": "count -> state -> state -> real",
}

TIME_STAYS = ["now", "due", "watch_fire", "new_fact", "lesion", "measure",
              "V", "age", "decay", "sealed_at", "deadline"]


def load(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def signature() -> dict:
    doc = load(PATHS.get("core_law") / "signature.toml")
    return {row["name"]: row for row in doc["symbol"]}


def formula(book: str, fact_id: str) -> str:
    doc = load(MODEL / f"{book}.toml")
    for rec in doc["formula"]:
        if rec["fact_id"] == fact_id:
            return rec["expression"]
    raise AssertionError(f"{book} 里找不到 {fact_id}")


class TurnAsCountTest(unittest.TestCase):
    """① 轮次 t＝第几轮＝count。"""

    def setUp(self) -> None:
        self.sig = signature()

    def test_turn_positions_are_count(self) -> None:
        wrong = {name: (self.sig[name]["type"], want)
                 for name, want in TURN_COUNT.items()
                 if self.sig[name]["type"] != want}
        self.assertEqual(wrong, {}, f"轮次位偏离 count 口径：{wrong}")

    def test_real_moments_stay_time(self) -> None:
        drifted = [name for name in TIME_STAYS
                   if "time" not in self.sig[name]["type"].split(" -> ")]
        self.assertEqual(drifted, [], f"真时刻被改出 time：{drifted}")

    def test_last_progress_return_stays_time(self) -> None:
        self.assertTrue(self.sig["last_progress"]["type"].endswith("-> time"),
                        "last_progress 的返回值必须仍是 time（口径明文）")


class GraphNodeEdgeTest(unittest.TestCase):
    """② 图：edge : id -> id，条文调用侧随之改。"""

    def test_edge_is_node_relation(self) -> None:
        self.assertEqual(signature()["edge"]["type"], "id -> id",
                         "edge 必须是一条边连两个节点（id -> id）")

    def test_ont02_call_side_quantifies_nodes(self) -> None:
        expr = formula("layer-boundary", "ONT-02")
        self.assertIn("edge(x, y)", expr, "ONT-02 须按新签名以节点为端点")
        self.assertNotIn("edge(D, D)", expr, "ONT-02 不许再拿整集当单节点")

    def test_gra06_uses_node_edge(self) -> None:
        expr = formula("tide-transaction", "GRA-06")
        self.assertIn("edge(x, y)", expr, "GRA-06 的边必须是两个节点")


class LedgerSetSerializeTest(unittest.TestCase):
    """③ 账本：L0/L1 是集合，hash 吃 serialize 后的规范字节串。"""

    def test_ledgers_are_sets(self) -> None:
        sig = signature()
        self.assertEqual(sig["L0"]["type"], "set content")
        self.assertEqual(sig["L1"]["type"], "set content")

    def test_serialize_is_registered(self) -> None:
        sig = signature()
        self.assertIn("serialize", sig, "serialize 必须立符号")
        self.assertEqual(sig["serialize"]["type"], "set content -> content")

    def test_thm03_hashes_serialized_ledgers(self) -> None:
        expr = formula("tide-transaction", "THM-03")
        self.assertIn("hash(serialize(L_after(x)))", expr)
        self.assertIn("hash(serialize(L_before(x)))", expr)
        self.assertNotIn("hash(L0)", expr, "hash(L0) 必须改 hash(serialize(L_before(x)))")

    def test_serialize_has_term(self) -> None:
        terms = load(PATHS.get("core_law") / "terms.toml")["term"]
        self.assertTrue(any(t["id"] == "serialize" for t in terms),
                        "词册须补 serialize 词条")


class IdentityWaveDeclaredTest(unittest.TestCase):
    """条文改＝内容类：逐条申报旧→新，且新身份与申报逐字对上。"""

    def test_rebases_declare_content_changes(self) -> None:
        entries = {}
        for path in (PATHS.get("core_law") / "rebases").glob("*.toml"):
            for r in load(path).get("rebase", []):
                entries.setdefault(r["fact_id"], []).append((r["old"], r["new"]))
        ids = {}
        for line in (PATHS.get("generated") / "model" / "identities.tsv").read_text(
                encoding="utf-8").splitlines()[1:]:
            if line.strip():
                fid, _tier, ident = line.split("\t")
                ids[fid] = ident
        for fid in ("ONT-02", "THM-03", "RT-05"):
            self.assertIn(fid, entries, f"{fid} 身份变了却没申报")
            self.assertIn(ids[fid], [new for _old, new in entries[fid]],
                          f"{fid} 申报里没有 identities.tsv 的现身份")


if __name__ == "__main__":
    unittest.main()
