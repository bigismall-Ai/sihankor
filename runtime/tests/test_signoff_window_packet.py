#!/usr/bin/env python3
"""窗口包考题（R130.3(8)）——build_window_packet 公开面＋四查逐项对齐条。

钉住四件：
  一、窗口只有一笔 ⇒ 与 build_packet **逐字节相同**（同一条装配路径
      `_assemble_signoff_packet`——「先造后换」从此没有存在空间）；
  二、多笔窗口 ⇒ 变更项带**每一笔**自己的内容摘要（政策项两对 before/after），
      包过四查（包内各节按拼接清单现算，自洽）；
  三、负例：造包后整体换掉 changes 并重算两个哈希（「先造后换」的攻击形）⇒
      四查**必红**（逐项对齐条抓出「疑似换过变更清单」）；
  四、每个变更项带 detail 摘要（覆盖门按内容认得住窗口里的每一笔）。

用例里用下划线函数**只出现在负例的攻击模拟**（复刻「先造后换」的手法），
被测的公开面本身零下划线依赖。
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import signoff  # noqa: E402

POLICY_REL = "core/law/ledger-policy.toml"


def _snap(policies: dict, **extra) -> dict:
    snap = {"facts": {}, "axioms": {}, "symbols": {}, "sorts": {},
            "term_table": {}, "policies": policies, "claims": [],
            "materials": {}, "rules": [], "identities": {}, "terms": {},
            "kinds": {}, "plates": {}, "seats": {}}
    snap.update(extra)
    return snap


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


class WindowPacketTests(unittest.TestCase):
    """一、二、四：公开面行为。"""

    def setUp(self) -> None:
        self.pol = signoff.load_policy()

    def test_single_commit_window_matches_build_packet_byte_identical(self) -> None:
        """窗口只有一笔 ⇒ 与 build_packet 逐字节相同（同一条装配路径）。"""
        before, after = _snap({POLICY_REL: "sha-a"}), _snap({POLICY_REL: "sha-b"})
        _signals, changes = signoff.compute_signals(before, after)
        via_build = signoff.build_packet(before, after, policy=self.pol)
        via_window = signoff.build_window_packet(before, after, changes, self.pol)
        self.assertEqual(_canon(via_build), _canon(via_window),
                         "单笔窗口必须与 build_packet 逐字节相同")

    def test_single_commit_mixed_policy_and_terms_matches_build_packet(self) -> None:
        """单笔同时改政策件＋词册 ⇒ 仍与 build_packet 逐字节相同（不排序：保文档序）。

        compute_signals 产出序＝facts→axioms→symbols→sorts→terms→policy（政策项在
        最后）；按 fact_id 字符串排序会把 policy: 排到 sorts:/symbols:/terms: 前面
        （大写在前）⇒ 这一类单笔的逐字节等价被破坏（R130.3(8) 复审补钉）。
        """
        before = _snap({POLICY_REL: "sha-a"})
        after2 = _snap({POLICY_REL: "sha-b"},
                       term_table={"t1": {"id": "t1", "cn": "甲", "aliases": [],
                                          "definition": "新", "status": "proposed",
                                          "anchor": "a"}},
                       terms={"甲"})
        _signals, changes = signoff.compute_signals(before, after2)
        kinds_seen = {k for ch in changes for k in ch["kinds"]}
        self.assertIn("terms_changed", kinds_seen, "夹具应同时含词册变更")
        self.assertIn("policy_changed", kinds_seen, "夹具应同时含政策变更")
        via_build = signoff.build_packet(before, after2, policy=self.pol)
        via_window = signoff.build_window_packet(before, after2, changes, self.pol)
        self.assertEqual(_canon(via_build), _canon(via_window),
                         "单笔混合窗口必须与 build_packet 逐字节相同（文档序）")
        # 顺序钉死：changes 顺序与 compute_signals 原序逐项相同（政策项在最后）。
        self.assertEqual([c["fact_id"] for c in via_window["changes"]],
                         [c["fact_id"] for c in changes])

    def test_multi_commit_window_carries_each_pair_and_passes_checks(self) -> None:
        """两笔链式变更 ⇒ 变更项带两对摘要；包自洽（四查无红）。"""
        before, mid, after = (_snap({POLICY_REL: "sha-a"}),
                              _snap({POLICY_REL: "sha-b"}),
                              _snap({POLICY_REL: "sha-c"}))
        per_commit = [signoff.compute_signals(before, mid)[1],
                      signoff.compute_signals(mid, after)[1]]
        flat = [ch for commit_changes in per_commit for ch in commit_changes]
        packet = signoff.build_window_packet(before, after, flat, self.pol)
        policy_entries = [ch for ch in packet["changes"]
                          if ch["fact_id"] == f"policy:{POLICY_REL}"]
        self.assertEqual(len(policy_entries), 2, packet["changes"])
        self.assertEqual({(e.get("before_sha"), e.get("after_sha"))
                          for e in policy_entries}, {("sha-a", "sha-b"), ("sha-b", "sha-c")})
        for e in packet["changes"]:
            self.assertTrue(str(e.get("detail_digest") or "").startswith("dg:"),
                            "每个变更项应带 detail 摘要（覆盖门按内容认得住每一笔）")
        self.assertEqual(signoff.check_packet_file(packet, "window-packet", self.pol),
                         [], "窗口包应过四查（各节按拼接清单现算，自洽）")

    def test_window_packet_policy_entries_cover_each_commit(self) -> None:
        """窗口包的 changes 能按内容盖住窗口里的每一笔（与覆盖门同形状可比）。"""
        before, mid, after = (_snap({POLICY_REL: "sha-a"}),
                              _snap({POLICY_REL: "sha-b"}),
                              _snap({POLICY_REL: "sha-c"}))
        per_commit = [signoff.compute_signals(before, mid)[1],
                      signoff.compute_signals(mid, after)[1]]
        flat = [ch for commit_changes in per_commit for ch in commit_changes]
        packet = signoff.build_window_packet(before, after, flat, self.pol)
        digest_by_pair = {}
        for ch in packet["changes"]:
            digest_by_pair[(ch.get("before_sha"), ch.get("after_sha"))] = ch
        for items in per_commit:
            for ch in items:
                hashed = signoff._hash_bearing_change(ch)
                twin = digest_by_pair.get((hashed.get("before_sha"),
                                           hashed.get("after_sha")))
                self.assertIsNotNone(twin, f"缺该笔的摘要对：{hashed}")
                self.assertEqual(twin, hashed,
                                 "包内该项与该笔经同一函数算出的哈希面应逐字相同")


class AlignmentNegativeTests(unittest.TestCase):
    """三：「先造后换」必红（负例；用下划线函数复刻攻击手法，非被测公开面）。"""

    def setUp(self) -> None:
        self.pol = signoff.load_policy()

    def _window_packet(self) -> dict:
        before, mid, after = (_snap({POLICY_REL: "sha-a"}),
                              _snap({POLICY_REL: "sha-b"}),
                              _snap({POLICY_REL: "sha-c"}))
        per_commit = [signoff.compute_signals(before, mid)[1],
                      signoff.compute_signals(mid, after)[1]]
        flat = [ch for commit_changes in per_commit for ch in commit_changes]
        return signoff.build_window_packet(before, after, flat, self.pol)

    def _rehash(self, packet: dict) -> None:
        body = signoff._hashed_body(packet["policy"], packet["tier"],
                                    packet["disposition"], packet["basis"],
                                    packet["changes"])
        packet["packet_hash"] = signoff._packet_hash(body)
        packet["content_hash"] = signoff._content_hash(packet)

    def test_swapped_changes_fail_four_checks(self) -> None:
        """造包后整体换掉 changes（倒序）并重算哈希 ⇒ 四查必红（逐项对齐条）。"""
        packet = self._window_packet()
        self.assertEqual(signoff.check_packet_file(packet, "win", self.pol), [])
        packet["changes"] = list(reversed(packet["changes"]))
        self._rehash(packet)
        problems = signoff.check_packet_file(packet, "win", self.pol)
        self.assertTrue(problems, "「先造后换」必须四查红")
        self.assertTrue(any("换过变更清单" in p for p in problems), problems)

    def test_digest_forgery_fails_four_checks(self) -> None:
        """只改一个变更项的 detail 摘要并重算哈希 ⇒ 四查必红。"""
        packet = self._window_packet()
        packet["changes"][0]["detail_digest"] = "dg:" + "f" * 16
        self._rehash(packet)
        problems = signoff.check_packet_file(packet, "win", self.pol)
        self.assertTrue(problems, "摘要伪造必须四查红")
        self.assertTrue(any("换过变更清单" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
