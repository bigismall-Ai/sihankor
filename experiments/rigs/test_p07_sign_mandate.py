#!/usr/bin/env python3
"""P0.7 代签授权考题（experiments 考卷面）：人签一次范围，机器在范围内代签。

考的是机制，不是散文：
  1. 授权状必须人签（grant 落 human_signed＋mp: 包），principal≠delegate；
  2. 范围内＋内容类七件齐＝代签成功、状态绿、事件回溯授权状；
  3. 授权状本身不得代签（四类禁区）；
  4. 代签者不得再授权（套娃拒绝）。
"""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "py"))
import signoff  # noqa: E402


class MandateExam(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pol = signoff.load_policy()
        cls.before = signoff.repo_snapshot()
        cls.after = copy.deepcopy(cls.before)
        sym = sorted(cls.after["symbols"])[0]
        row = dict(cls.after["symbols"][sym])
        row["type"] = "" if str(row.get("type", "")).strip() else "count"
        cls.after["symbols"][sym] = row
        cls.cls = signoff.classify(cls.before, cls.after, cls.pol)

    def _env(self, td: Path):
        sign_led = td / "signoffs.ndjson"
        mand_led = td / "sign-mandates.ndjson"
        pack_store = td / "packets"
        ev_store = td / "evidence"
        pack_store.mkdir()
        ev_store.mkdir()
        return sign_led, mand_led, pack_store, ev_store

    def _evidence(self, ev_store: Path) -> dict:
        def w_ok(_b, _a, _aff):
            return {"ok": True, "rows": [], "missing": []}

        def d_ok(_a, _aff):
            return {"ok": True, "edges": [], "red": []}

        def l_ok():
            return {"ok": True, "degrade": 7, "typed_books": [],
                    "fallback_books": [], "legacy_books": []}

        packet = signoff.build_evidence_pack(
            self.before, self.after, self.cls, self.pol,
            witness_runner=w_ok, derive_runner=d_ok, lean_runner=l_ok, rebases=[])
        packet["packet_hash"] = signoff._evidence_hash(
            packet["policy"], packet["tier"], packet["disposition"],
            packet["basis"], packet["changes"], packet["evidence"]["digest"])
        signoff.write_evidence_packet(packet, "E1-EXAM", self.pol, store=ev_store)
        return packet

    def test_grant_requires_human_and_rejects_self(self):
        with tempfile.TemporaryDirectory() as td:
            sign_led, mand_led, pack_store, _ev = self._env(Path(td))
            bad = signoff.grant_mandate(
                "同一人", "同一人", ["E1"], ["symbols_changed"],
                "2026-01-01", "2027-12-31", 5, "自己给自己",
                policy=self.pol, ledger_path=mand_led,
                signoff_ledger=sign_led, packet_store=pack_store)
            self.assertEqual(bad["decision"], "REFUSED")
            ok = signoff.grant_mandate(
                "考试授权人", "考试代签者", ["E1"], ["symbols_changed"],
                "2026-01-01", "2027-12-31", 5, "考试：E1",
                policy=self.pol, ledger_path=mand_led,
                signoff_ledger=sign_led, packet_store=pack_store)
            self.assertEqual(ok["decision"], "GRANTED")
            self.assertEqual(ok["human_event"]["kind"], "human_signed")
            self.assertTrue(ok["human_event"]["packet_hash"].startswith("mp:"))
            self.assertEqual(set(ok["mandate"]), signoff.MANDATE_KEYS)

    def test_in_scope_evidence_green_and_traceable(self):
        with tempfile.TemporaryDirectory() as td:
            sign_led, mand_led, pack_store, ev_store = self._env(Path(td))
            ev = self._evidence(ev_store)
            g = signoff.grant_mandate(
                "考试授权人", "考试代签者", ["E1"], ["symbols_changed"],
                "2026-01-01", "2027-12-31", 5, "考试：E1",
                policy=self.pol, ledger_path=mand_led,
                signoff_ledger=sign_led, packet_store=pack_store)
            r = signoff.delegated_sign(
                ev["packet_hash"], g["mandate"]["mandate_id"], "考试代签者", "考试代签",
                policy=self.pol, ledger_path=sign_led, mandate_ledger=mand_led,
                packet_dir=pack_store, evidence_packet_dir=ev_store, today="2026-06-01")
            self.assertEqual(r["decision"], "SIGNED")
            self.assertEqual(r["status"], "evidenced")
            self.assertEqual(r["event"]["kind"], signoff.DELEGATED_KIND)
            self.assertEqual(r["event"]["mandate"]["packet_hash"],
                             g["packet"]["packet_hash"])
            self.assertEqual(r["event"]["evidence"]["missing"], [])

    def test_mandate_itself_never_delegated(self):
        with tempfile.TemporaryDirectory() as td:
            sign_led, mand_led, pack_store, ev_store = self._env(Path(td))
            g = signoff.grant_mandate(
                "考试授权人", "考试代签者", ["E1"], ["symbols_changed"],
                "2026-01-01", "2027-12-31", 5, "考试：E1",
                policy=self.pol, ledger_path=mand_led,
                signoff_ledger=sign_led, packet_store=pack_store)
            r = signoff.delegated_sign(
                g["packet"]["packet_hash"], g["mandate"]["mandate_id"],
                "考试代签者", "代签授权状", policy=self.pol, ledger_path=sign_led,
                mandate_ledger=mand_led, packet_dir=pack_store,
                evidence_packet_dir=ev_store, today="2026-06-01")
            self.assertEqual(r["decision"], "REFUSED")
            self.assertIn("授权状本身", r["reason"])

    def test_no_nested_mandate(self):
        with tempfile.TemporaryDirectory() as td:
            sign_led, mand_led, pack_store, _ev = self._env(Path(td))
            signoff.grant_mandate(
                "考试授权人", "考试代签者", ["E1"], ["symbols_changed"],
                "2026-01-01", "2027-12-31", 5, "考试：E1",
                policy=self.pol, ledger_path=mand_led,
                signoff_ledger=sign_led, packet_store=pack_store)
            nested = signoff.grant_mandate(
                "考试代签者", "考试第三方", ["E1"], ["symbols_changed"],
                "2026-01-01", "2027-12-31", 5, "套娃",
                policy=self.pol, ledger_path=mand_led,
                signoff_ledger=sign_led, packet_store=pack_store)
            self.assertEqual(nested["decision"], "REFUSED")
            self.assertIn("套娃", nested["reason"])


if __name__ == "__main__":
    unittest.main()
