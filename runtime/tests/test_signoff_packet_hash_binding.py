#!/usr/bin/env python3
"""签核包哈希绑定考题（R130.1）——包哈希必须绑「变更内容」，不只绑 (fact_id, kinds)。

卡点原文：`_hashed_body` 绑的 `changes` 只剩 fact_id＋kinds ⇒ **同一法源件的第二次变更**
造出来的包与第一次**同哈希**，「一包一决」把真实施工挡在门外；这不只卡本次切换，
迁移线改写大量法源件时会撞同一堵墙。

本件钉两件：
  一、同一法源件（同一路径）**不同内容** ⇒ 包哈希**不同**（政策类带 before/after 内容摘要）；
  二、其余四类（symbols／axioms／terms／sorts）也有同款撞哈希面 ⇒ 一并绑（detail 摘要）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import signoff  # noqa: E402

POLICY_REL = "core/law/ledger-policy.toml"


def _snap(policies: dict, **extra) -> dict:
    """最小快照（够 build_packet 用；不读盘上模型书，跑得快）。"""
    snap = {"facts": {}, "axioms": {}, "symbols": {}, "sorts": {},
            "term_table": {}, "policies": policies, "claims": [],
            "materials": {}, "rules": [], "identities": {}, "terms": {},
            "kinds": {}, "plates": {}, "seats": {}}
    snap.update(extra)
    return snap


class PacketHashBindingTests(unittest.TestCase):
    """R130.1：包哈希绑变更内容。"""

    def test_same_policy_file_different_content_gives_different_hash(self) -> None:
        """同一路径、不同内容 ⇒ 不同包哈希（一包一决不挡真实施工）。"""
        pol = signoff.load_policy()
        before = _snap({POLICY_REL: "sha-a"})
        after_a = _snap({POLICY_REL: "sha-b"})
        after_b = _snap({POLICY_REL: "sha-c"})
        hash_a = signoff.build_packet(before, after_a, policy=pol)["packet_hash"]
        hash_b = signoff.build_packet(before, after_b, policy=pol)["packet_hash"]
        self.assertNotEqual(hash_a, hash_b,
                            "同一法源件的不同内容造出同哈希——撞哈希面没修干净")

    def test_policy_change_item_carries_content_digests(self) -> None:
        """政策变更项带 before/after 内容摘要（工具算的 sha256，不手填）。"""
        pol = signoff.load_policy()
        before = _snap({POLICY_REL: "sha-a"})
        after = _snap({POLICY_REL: "sha-b"})
        packet = signoff.build_packet(before, after, policy=pol)
        entry = [ch for ch in packet["changes"]
                 if ch["fact_id"] == f"policy:{POLICY_REL}"]
        self.assertEqual(len(entry), 1, packet["changes"])
        self.assertEqual(entry[0].get("before_sha"), "sha-a")
        self.assertEqual(entry[0].get("after_sha"), "sha-b")

    def test_other_kinds_bind_detail_digest(self) -> None:
        """其余四类（symbols／axioms／terms／sorts）同款撞哈希面 ⇒ 一并绑 detail 摘要。"""
        pol = signoff.load_policy()
        before = _snap({}, symbols={"x": {"type": "Nat", "term": "t", "status": "ok"}})
        after = _snap({}, symbols={"x": {"type": "Int", "term": "t", "status": "ok"}})
        packet = signoff.build_packet(before, after, policy=pol)
        entry = [ch for ch in packet["changes"] if ch["fact_id"] == "symbols:x"]
        self.assertEqual(len(entry), 1, packet["changes"])
        self.assertTrue(str(entry[0].get("detail_digest") or "").startswith("dg:"),
                        "symbols 变更项应带 detail 摘要（撞哈希面一并修）")

    def test_axiom_change_binds_detail_digest(self) -> None:
        """公理类同款：内容不同 ⇒ 哈希不同。"""
        pol = signoff.load_policy()
        before = _snap({}, axioms={"A1": "statement {p} : True"})
        after = _snap({}, axioms={"A1": "statement {p} : False"})
        h1 = signoff.build_packet(before, after, policy=pol)["packet_hash"]
        after2 = _snap({}, axioms={"A1": "statement {q} : False"})
        h2 = signoff.build_packet(before, after2, policy=pol)["packet_hash"]
        self.assertNotEqual(h1, h2)


class EvidencePackDigestBindingTests(unittest.TestCase):
    """R130.3(6)：E1 证据包的变更项也带内容摘要（同一个 `_hash_bearing_change`）。

    实抓：E1（内容类）走机器证据签 `sign_evidence`，其事件 `changes` 修前只带
    fact_id＋kinds ⇒ 落页账后法源覆盖门按内容覆盖认不住——非政策项签了也红。
    """

    def test_evidence_pack_changes_carry_detail_digest(self) -> None:
        """证据包 changes 经 `_hash_bearing_change` ⇒ 带 detail 摘要（词册例）。"""
        pol = signoff.load_policy()
        before = _snap({}, term_table={"t1": {"id": "t1", "cn": "甲", "aliases": [],
                                              "definition": "旧", "status": "proposed",
                                              "anchor": "a"}},
                       terms={"甲"})
        after = _snap({}, term_table={"t1": {"id": "t1", "cn": "甲", "aliases": [],
                                             "definition": "新", "status": "proposed",
                                             "anchor": "a"}},
                      terms={"甲"})
        c = signoff.classify(before, after, pol)
        self.assertEqual(c["disposition"], "evidence", "词册变更应命中内容类档（E1）")
        pack = signoff.build_evidence_pack(before, after, c, pol)
        entry = [ch for ch in pack["changes"] if ch["fact_id"] == "terms:t1"]
        self.assertEqual(len(entry), 1, pack["changes"])
        self.assertTrue(str(entry[0].get("detail_digest") or "").startswith("dg:"),
                        "E1 证据包变更项应带 detail 摘要（页账按内容覆盖认得住）")


if __name__ == "__main__":
    unittest.main()
