#!/usr/bin/env python3
"""法源覆盖门考题（R130.2）——读面同源＋按内容覆盖。

钉住三件：
  一、**按内容**的覆盖：签收事件的变更项内容摘要与本提交自己的 before/after 对得上
      ⇒ 覆盖成立（旧包冒充不了新改动，防重放不降级）；对不上 ⇒ 不覆盖（标旧包）；
  二、原口径照旧：签收事件在本提交**之后**进树 ⇒ 覆盖成立；都在之前 ⇒ 旧包；
  三、撤单照旧不算覆盖（撤掉的签收页不进生效集——由签收件的读面保证）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lawcov  # noqa: E402
from _ledger_mode import session_pin  # noqa: E402  形态钉住（R128.1／R130.3）


def _cand(commit: str, before_sha=None, after_sha=None, ph="ph:1", kind="human_signed"):
    return {"ph": ph, "commit": commit, "kind": kind,
            "before_sha": before_sha, "after_sha": after_sha}


class CoversRuleTests(unittest.TestCase):
    """一、二：覆盖判据（纯判据函数，不读形态——两支终态下行为相同）。"""

    def test_live_signature_covers(self) -> None:
        """签收事件在本提交之后进树 ⇒ 覆盖成立（live）。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"]}
        covered, stale = lawcov._covers(ch, [_cand("c-later")], {"c-parent"})
        self.assertTrue(covered)
        self.assertFalse(stale)

    def test_stale_signature_without_content_does_not_cover(self) -> None:
        """都在之前进树、且没有内容摘要可比 ⇒ 不覆盖（标旧包）。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"]}
        covered, stale = lawcov._covers(ch, [_cand("c-earlier")],
                                        {"c-parent", "c-earlier"})
        self.assertFalse(covered)
        self.assertTrue(stale)

    def test_matching_content_digests_cover(self) -> None:
        """按内容：摘要与本提交自己的 before/after 对得上 ⇒ 覆盖成立。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"],
              "before_sha": "sha-a", "after_sha": "sha-b"}
        cands = [_cand("c-earlier", before_sha="sha-a", after_sha="sha-b")]
        covered, stale = lawcov._covers(ch, cands, {"c-parent"})
        self.assertTrue(covered, "内容对得上 ⇒ 覆盖成立（旧包冒充不了新改动）")
        self.assertFalse(stale)

    def test_different_content_digests_do_not_cover(self) -> None:
        """按内容：摘要对不上 ⇒ 不覆盖（旧包冒充不了新改动）。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"],
              "before_sha": "sha-a", "after_sha": "sha-b"}
        cands = [_cand("c-earlier", before_sha="sha-x", after_sha="sha-y")]
        covered, stale = lawcov._covers(ch, cands, {"c-parent", "c-earlier"})
        self.assertFalse(covered, "内容对不上 ⇒ 旧包盖不住新改动")
        self.assertTrue(stale)

    def test_no_candidate_is_uncovered(self) -> None:
        """没有候选 ⇒ 不覆盖（也不标旧包）。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"]}
        covered, stale = lawcov._covers(ch, [], {"c-parent"})
        self.assertFalse(covered)
        self.assertFalse(stale)


class PageLedgerCoversRuleTests(unittest.TestCase):
    """R130.3(1)：页账事件（commit 空串）不走 live 规则、只走按内容覆盖。

    修前实况（ZCode 探针，克隆 bfb211fa 直调 _covers）：旧页账包（签在改动之前、
    before/after 摘要都不同）⇒ 实得 (True, False)「覆盖」——错：空串永远不在祖先
    集合里，live 规则误判任何同键页账事件为 live。修后：空串候选跳过 live 规则。
    """

    def test_old_page_packet_with_different_digests_is_stale(self) -> None:
        """旧页账包＋摘要不同 ⇒ 不覆盖且标旧包（修前误判覆盖）。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"],
              "before_sha": "sha-a", "after_sha": "sha-b"}
        cands = [_cand("", before_sha="sha-x", after_sha="sha-y")]
        covered, stale = lawcov._covers(ch, cands, {"c-parent", "c-earlier"})
        self.assertFalse(covered, "空串不在祖先集合里，live 规则不得把它当 live")
        self.assertTrue(stale)

    def test_old_page_packet_with_matching_digests_covers(self) -> None:
        """旧页账包＋摘要相同 ⇒ 覆盖（按内容那一条照常成立）。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"],
              "before_sha": "sha-a", "after_sha": "sha-b"}
        cands = [_cand("", before_sha="sha-a", after_sha="sha-b")]
        covered, stale = lawcov._covers(ch, cands, {"c-parent", "c-earlier"})
        self.assertTrue(covered)
        self.assertFalse(stale)

    def test_page_packet_without_digests_never_covers_digest_change(self) -> None:
        """页账包没带摘要 ⇒ 对带摘要的变更不覆盖（fail-closed，只认内容）。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"],
              "before_sha": "sha-a", "after_sha": "sha-b"}
        covered, stale = lawcov._covers(ch, [_cand("")], {"c-parent"})
        self.assertFalse(covered)
        self.assertTrue(stale)

    def test_tree_event_live_rule_unchanged_alongside_page_packet(self) -> None:
        """树内事件原口径不变：非空 commit 在祖先集合之外 ⇒ 仍按 live 覆盖。"""
        ch = {"fact_id": "policy:core/law/x.toml", "kinds": ["policy_changed"],
              "before_sha": "sha-a", "after_sha": "sha-b"}
        cands = [_cand("c-later", before_sha="sha-x", after_sha="sha-y"),
                 _cand("", before_sha="sha-x", after_sha="sha-y")]
        covered, stale = lawcov._covers(ch, cands, {"c-parent"})
        self.assertTrue(covered)
        self.assertFalse(stale)


class ReadFaceTests(unittest.TestCase):
    """三：已签事件走签收件的同一个读面（撤单照旧不算覆盖）。

    形态写明（R128.1 同类）：本类第一个例子测**旧路读面**——用 session_pin 钉
    legacy／legacy_only（值支一并时法源缺省翻页账，不钉就会假红「无页根可读」）；
    第二个例子测**页账读面**——钉 page_ledger／page_ledger_only 且不给页根。
    """

    def test_signed_events_read_face_legacy(self) -> None:
        """旧路形态（本例钉 legacy）：读仓内旧签收台账（已签事件存在且未被撤）。"""
        pin = session_pin(read_mode="legacy", write_mode="legacy_only",
                          ticket="lawcov-legacy-read")
        with pin:
            import signoff
            events, bad = signoff.signed_events_for_coverage()
            self.assertEqual(bad, [])
            self.assertTrue(events, "仓内旧签收台账应有已签事件")
            kinds = {e["kind"] for e in events}
            self.assertIn("human_signed", kinds, "旧台账里应有人签事件")

    def test_page_face_without_page_root_is_red(self) -> None:
        """页账形态（本例钉页账）却拿不到页根 ⇒ 明报红（不退旧面）。"""
        import os
        pin = session_pin(read_mode="page_ledger", write_mode="page_ledger_only",
                          ticket="lawcov-page-read")
        saved = os.environ.pop("SIH_LEDGER_HOME", None)
        try:
            with pin:
                import signoff
                events, bad = signoff.signed_events_for_coverage()
                self.assertTrue(bad, "页账形态无页根 ⇒ 应明报红")
                self.assertEqual(events, [])
        finally:
            if saved is None:
                os.environ.pop("SIH_LEDGER_HOME", None)
            else:
                os.environ["SIH_LEDGER_HOME"] = saved


if __name__ == "__main__":
    unittest.main()
