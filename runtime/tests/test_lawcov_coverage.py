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


def _cand(commit: str, before_sha=None, after_sha=None, ph="ph:1", kind="human_signed",
          detail_digest=None):
    return {"ph": ph, "commit": commit, "kind": kind,
            "before_sha": before_sha, "after_sha": after_sha,
            "detail_digest": detail_digest}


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


class NonPolicyDetailDigestTests(unittest.TestCase):
    """R130.3(5)：非政策项（facts／axioms／symbols／sorts／terms）按 detail 摘要覆盖。

    修前实况：只有政策项带 before/after 摘要可比 ⇒ 页账事件（不走 live 规则）对
    非政策项恒不覆盖——切后第一笔改公式／符号／种类／词册／公理的提交签了也红。
    修法：本提交自己的变更项经 `signoff._hash_bearing_change`（与包面 R130.1 同一
    函数）得 `detail_digest`，与包内同键变更项的 `detail_digest` 比。
    """

    def test_page_packet_matching_detail_digest_covers_non_policy(self) -> None:
        """页账事件＋detail 摘要相同 ⇒ 非政策项覆盖成立。"""
        ch = {"fact_id": "terms:term-1", "kinds": ["terms_changed"],
              "detail_digest": "dg:aaaa"}
        covered, stale = lawcov._covers(ch, [_cand("", detail_digest="dg:aaaa")],
                                        {"c-parent", "c-earlier"})
        self.assertTrue(covered)
        self.assertFalse(stale)

    def test_page_packet_different_detail_digest_is_stale(self) -> None:
        """页账旧包＋detail 摘要不同 ⇒ 不覆盖且标旧包（同键不同内容盖不住）。"""
        ch = {"fact_id": "terms:term-1", "kinds": ["terms_changed"],
              "detail_digest": "dg:aaaa"}
        covered, stale = lawcov._covers(ch, [_cand("", detail_digest="dg:bbbb")],
                                        {"c-parent", "c-earlier"})
        self.assertFalse(covered)
        self.assertTrue(stale)

    def test_non_policy_item_without_candidates_is_uncovered(self) -> None:
        """非政策项无候选 ⇒ 不覆盖（也不标旧包）。"""
        ch = {"fact_id": "terms:term-1", "kinds": ["terms_changed"],
              "detail_digest": "dg:aaaa"}
        covered, stale = lawcov._covers(ch, [], {"c-parent"})
        self.assertFalse(covered)
        self.assertFalse(stale)

    def test_gated_changes_carry_detail_digest_same_function_as_packet_face(self) -> None:
        """_gated_changes 的 detail 摘要与包面（R130.1 `_hash_bearing_change`）同源同值。"""
        import signoff
        before = {"facts": {}, "axioms": {"A1": "旧句"}, "symbols": {}, "sorts": {},
                  "term_table": {}, "policies": {}, "terms": set()}
        after = {"facts": {}, "axioms": {"A1": "新句"}, "symbols": {}, "sorts": {},
                 "term_table": {}, "policies": {}, "terms": set()}
        items = lawcov._gated_changes(before, after)
        ax = [x for x in items if x["fact_id"] == "A1"]
        self.assertEqual(len(ax), 1)
        want = signoff._hash_bearing_change(
            {"fact_id": "A1", "kinds": ["axiom"],
             "detail": {"axiom": ["旧句", "新句"]}}).get("detail_digest")
        self.assertEqual(ax[0].get("detail_digest"), want)
        self.assertTrue(str(ax[0].get("detail_digest")).startswith("dg:"))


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


class PageFaceReadTests(unittest.TestCase):
    """R130.3(3)：页账读面的页模型校验用**账本政策件**（[page] 段），不是签收政策件。

    工作副本演练实抓：真页账里有撤单页 ⇒ 撤单解析走页模型（validate_page），
    传签收政策件（signoff-policy.toml，无 [page] 段）即 fail-closed 红
    「政策件缺 [page] 段」——覆盖门误报失败关闭。修后：与 _check_from_pages 同法，
    页账读面传账本政策件。
    """

    def _sandbox_pages(self, root: Path) -> dict:
        """沙箱页根：genesis＋两张人签页＋一张证据页（ops 带原文）＋撤人签页的撤单页。"""
        from page_ledger import signoff_pages as SP
        from page_ledger import migrate_signoffs as MS
        from page_ledger import writer
        from page_ledger.policy import load_policy as page_policy_load
        pol = page_policy_load()
        meta = {"id": "signoff-policy", "version": "sp:8e175c9ec8457473"}
        ts = "2026-12-09T00:00:00Z"

        def row(kind, packet_hash, **kw):
            base = {"kind": kind, "policy": dict(meta), "packet_hash": packet_hash,
                    "signer": "moc", "reason": "页账读面考题", "prev": "ph:0000000000000000"}
            base.update(kw)
            return base

        def emit(r, **kw):
            ops = kw.pop("ops", None)
            draft = SP.event_to_page_draft(row=r, source=SP.legacy_line_digest(r),
                                           by="moc", via=SP.VIA_SIGNOFF, ts=ts,
                                           batch_id="batch:lawcov-read-test", **kw)
            return MS.emit_signoff_page(root=root, draft=draft, policy=pol,
                                        origin="live", ops=ops)

        ar = "ar:" + "0" * 64
        writer.emit(root=root, kind="genesis", entity_key=ar,
                    semantic_key={"archive_root": ar},
                    decision={"archive_root": ar, "archive_page_count": 0},
                    payload={"archive_root": ar, "archive_page_count": 0,
                             "ledger_version": "page-v1", "created_at": ts},
                    parents=[], refs=[f"archive:{ar}"], by="moc",
                    via="lawcov-read-test", batch_id="batch:control", ts=ts, policy=pol)
        ph_a, ph_b = "ph:" + "a" * 16, "ph:" + "b" * 16
        row_a = row("human_signed", ph_a)
        page_a = emit(row_a)
        emit(row("human_signed", ph_b))
        target_digest = SP.legacy_line_digest(row_a)
        emit(row("signoff_retracted", ph_a, target={"digest": target_digest,
                                                    "kind": "human_signed"}),
             target_page_id=page_a["page_id"])
        # 证据页（R130.3(7)）：changes 只进 ops 原文位（不进页 public）——
        # 带一个 detail 摘要，供「读面恢复 changes」断言。
        ev_changes = [{"fact_id": "terms:t-sim", "kinds": ["terms_changed"],
                       "detail_digest": "dg:" + "d" * 16}]
        ev_row = row("evidence_signed", "ph:" + "c" * 16,
                     tier="E1", disposition="evidence",
                     basis={"facts": 0, "identities_stable": 0,
                            "evidence_digest": "ed:" + "0" * 16},
                     changes=ev_changes, signer="signoff", reason="机器证据签（考题）")
        emit(ev_row, ops=SP.event_to_ops(ev_row))
        return {"ph_kept": ph_b, "ph_retracted": ph_a,
                "ph_evidence": ev_row["packet_hash"], "ev_changes": ev_changes}

    def test_page_face_with_retract_pages_reads_effective_events(self) -> None:
        """页账含撤单页 ⇒ 读面照常出读数（撤掉的包不算覆盖，不再报「缺 [page] 段」）。"""
        import os
        import tempfile
        import shutil
        import signoff
        root = Path(tempfile.mkdtemp(prefix="lawcov-pageface-")).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        made = self._sandbox_pages(root)
        saved = os.environ.get("SIH_LEDGER_HOME")
        pin = session_pin(read_mode="page_ledger", write_mode="page_ledger_only",
                          ticket="lawcov-page-read")
        try:
            os.environ["SIH_LEDGER_HOME"] = str(root)
            with pin:
                events, bad = signoff.signed_events_for_coverage()
            self.assertEqual(bad, [], f"页账读面不应有红：{bad}")
            by_hash = {e["packet_hash"]: e for e in events}
            self.assertIn(made["ph_kept"], by_hash, "未撤的人签页应进覆盖事件")
            self.assertNotIn(made["ph_retracted"], by_hash, "被撤页不算覆盖")
            # R130.3(7)：证据事件的 changes 从原文位（ops）恢复——覆盖门按内容认得住
            ev = by_hash.get(made["ph_evidence"])
            self.assertIsNotNone(ev, "证据事件应进覆盖事件")
            self.assertEqual(ev.get("changes"), made["ev_changes"],
                             "证据事件 changes 应从原文位恢复（带 detail 摘要）")
        finally:
            if saved is None:
                os.environ.pop("SIH_LEDGER_HOME", None)
            else:
                os.environ["SIH_LEDGER_HOME"] = saved


if __name__ == "__main__":
    unittest.main()
