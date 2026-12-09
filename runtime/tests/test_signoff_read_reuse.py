"""核签检查的调用内只读复用考题（不跨调用缓存，不跨事件复用眼睛会话）。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


import eyes  # noqa: E402
import probe  # noqa: E402
import signoff  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))


class SignoffReadReuseExam(unittest.TestCase):
    def setUp(self) -> None:
        self.pol = signoff.load_policy()
        self.epol = eyes.load_policy()
        self.eye_rows = [
            {"id": eid}
            for eid in [self.epol["policy"]["ranker"], *self.epol["policy"]["nominators"]]
        ]

    def _packet(self, ph: str, fid: str = "F1") -> dict:
        return {
            "packet_hash": ph,
            "policy": {"id": self.pol["policy"]["id"], "version": self.pol["_version"]},
            "tier": "D1",
            "changes": [{"fact_id": fid, "kinds": ["expression"]}],
            "neighbors": {
                "sim": probe.SIM_NAMEPLATE,
                "eye_policy": self.epol["_version"],
                "eyes": list(self.eye_rows),
                "by_fact": [],
            },
        }

    def _event(self, ph: str, prev: str) -> dict:
        return {
            "kind": "human_signed",
            "policy": {"id": self.pol["policy"]["id"], "version": self.pol["_version"]},
            "packet_hash": ph,
            "signer": "复用考题",
            "reason": "检查调用内只读复用",
            "prev": prev,
            "neighbors": [],
        }

    def test_check_reuses_reads_within_call_and_rereads_next_call(self) -> None:
        """一次 check 只读一份快照/符号表/词册/眼政策；第二次 check 看到文件变化。"""
        ph1, ph2 = "ph:" + "1" * 16, "ph:" + "2" * 16
        events = [self._event(ph1, signoff.GENESIS), self._event(ph2, ph1)]
        packets = {ph1: ("P1", self._packet(ph1, "F1")),
                   ph2: ("P2", self._packet(ph2, "F2"))}
        audit_calls: list[dict] = []

        def fake_audit(_ev, _doc, _pol, **kwargs):
            audit_calls.append(kwargs)
            return []

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            marker = td / "snapshot.txt"
            sig = td / "signature.toml"
            terms = td / "terms.toml"
            marker.write_text("one", encoding="utf-8")
            sig.write_text('[[symbol]]\nname = "sym_one"\n', encoding="utf-8")
            terms.write_text('[[term]]\nid = "t1"\ncn = "词一"\naliases = []\n',
                             encoding="utf-8")

            def snapshot():
                return {"marker": marker.read_text(encoding="utf-8"),
                        "facts": {}, "claims": []}

            with (
                mock.patch.object(signoff, "load_events", return_value=(events, [])),
                mock.patch.object(signoff, "_scan_mandate_packets", return_value={}),
                mock.patch.object(signoff, "_scan_packets", return_value=packets),
                mock.patch.object(signoff, "check_evidence_packet_file", return_value=[]),
                mock.patch.object(signoff, "check_packets", return_value=([], 2)),
                mock.patch.object(signoff, "load_mandates", return_value=([], [])),
                mock.patch.object(signoff, "_resolve_retractions",
                                  return_value=(set(), {}, {})),
                mock.patch.object(signoff, "check_assets", return_value=([], [])),
                mock.patch.object(signoff, "audit_neighbors", side_effect=fake_audit),
                mock.patch.object(signoff, "repo_snapshot", side_effect=snapshot) as snap_mock,
                mock.patch.object(probe, "SIG_PATH", sig),
                mock.patch.object(probe, "TERMS_PATH", terms),
                mock.patch.object(probe, "load_symbol_names",
                                  wraps=probe.load_symbol_names) as sym_mock,
                mock.patch.object(probe, "load_terms", wraps=probe.load_terms) as terms_mock,
                mock.patch.object(eyes, "load_policy", return_value=self.epol) as eye_mock,
            ):
                problems1, _ = signoff.check(
                    ledger_path=td / "ledger", policy=self.pol,
                    packet_dir=td / "packets", is_committed=lambda _rel: False,
                    evidence_packet_dir=td / "evidence", assets_path=td / "assets",
                    mandate_ledger=td / "mandates", record_attribution=False)
                self.assertEqual([], problems1)
                self.assertEqual(1, snap_mock.call_count)
                self.assertEqual(1, sym_mock.call_count)
                self.assertEqual(1, terms_mock.call_count)
                self.assertEqual(1, eye_mock.call_count)
                self.assertEqual(2, len(audit_calls))
                self.assertTrue(all(c["snap"]["marker"] == "one" for c in audit_calls))
                self.assertTrue(all(c["symbol_names"] == {"sym_one"} for c in audit_calls))
                self.assertTrue(all(c["term_data"][1] == {"词一"} for c in audit_calls))
                self.assertTrue(all(c["eye_policy"] is self.epol for c in audit_calls))

                marker.write_text("two", encoding="utf-8")
                sig.write_text('[[symbol]]\nname = "sym_two"\n', encoding="utf-8")
                terms.write_text('[[term]]\nid = "t1"\ncn = "词二"\naliases = []\n',
                                 encoding="utf-8")
                audit_calls.clear()
                problems2, _ = signoff.check(
                    ledger_path=td / "ledger", policy=self.pol,
                    packet_dir=td / "packets", is_committed=lambda _rel: False,
                    evidence_packet_dir=td / "evidence", assets_path=td / "assets",
                    mandate_ledger=td / "mandates", record_attribution=False)
                self.assertEqual([], problems2)
                self.assertEqual(2, snap_mock.call_count)
                self.assertEqual(2, sym_mock.call_count)
                self.assertEqual(2, terms_mock.call_count)
                self.assertEqual(2, eye_mock.call_count)
                self.assertEqual(2, len(audit_calls))
                self.assertTrue(all(c["snap"]["marker"] == "two" for c in audit_calls))
                self.assertTrue(all(c["symbol_names"] == {"sym_two"} for c in audit_calls))
                self.assertTrue(all(c["term_data"][1] == {"词二"} for c in audit_calls))

    def test_human_audit_eye_policy_failure_stops_before_other_reads(self) -> None:
        """眼政策失败先记同一红并跳过，不得继续读快照、符号表或词册。"""
        ph = "ph:" + "4" * 16
        events = [self._event(ph, signoff.GENESIS)]
        packets = {ph: ("P4", self._packet(ph, "F1"))}
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            with (
                mock.patch.object(signoff, "load_events", return_value=(events, [])),
                mock.patch.object(signoff, "_scan_mandate_packets", return_value={}),
                mock.patch.object(signoff, "_scan_packets", return_value=packets),
                mock.patch.object(signoff, "check_evidence_packet_file", return_value=[]),
                mock.patch.object(signoff, "check_packets", return_value=([], 1)),
                mock.patch.object(signoff, "load_mandates", return_value=([], [])),
                mock.patch.object(signoff, "_resolve_retractions",
                                  return_value=(set(), {}, {})),
                mock.patch.object(signoff, "check_assets", return_value=([], [])),
                mock.patch.object(signoff, "audit_neighbors") as audit_mock,
                mock.patch.object(signoff, "repo_snapshot") as snap_mock,
                mock.patch.object(probe, "load_symbol_names") as sym_mock,
                mock.patch.object(probe, "load_terms") as terms_mock,
                mock.patch.object(eyes, "load_policy",
                                  side_effect=eyes.EyeError("fixture eye policy failure")) as eye_mock,
            ):
                problems, stats = signoff.check(
                    ledger_path=td / "ledger", policy=self.pol,
                    packet_dir=td / "packets", is_committed=lambda _rel: False,
                    evidence_packet_dir=td / "evidence", assets_path=td / "assets",
                    mandate_ledger=td / "mandates", record_attribution=False)
                self.assertEqual(
                    [f"红线六·#0 事件 {ph[:14]} 眼睛政策不可载：fixture eye policy failure"],
                    problems)
                self.assertEqual(1, stats["neighbor_audited"])
                eye_mock.assert_called_once_with()
                snap_mock.assert_not_called()
                sym_mock.assert_not_called()
                terms_mock.assert_not_called()
                audit_mock.assert_not_called()

    def test_audit_neighbors_precomputed_and_legacy_call_paths(self) -> None:
        """新调用方复用预读面；旧调用方不传可选参数仍按原口径工作。"""
        ph = "ph:" + "3" * 16
        ev = self._event(ph, signoff.GENESIS)
        ev["neighbors"] = [{"fid": "F2", "action": "distinct", "why": "sym"}]
        doc = self._packet(ph, "F1")
        doc["neighbors"]["by_fact"] = [
            {"fact_id": "F1", "entries": [], "hot": [], "nominations": []}
        ]
        snap = {"facts": {"F1": {"expression": "a = a", "label": "", "gloss": ""}},
                "claims": []}
        recomputed = {"F1": {"entries": [], "hot": [{"fid": "F2", "sim": 0.9}],
                             "nominations": []}}
        sym_names = {"sym"}
        term_data = ({"sym": "sym"}, {"sym"})

        with (
            mock.patch.object(signoff, "_recompute_neighbors",
                              return_value=recomputed) as recompute_mock,
            mock.patch.object(signoff, "_dup_now", return_value={}),
            mock.patch.object(signoff, "_deterministic_eyes", return_value=object()) as det_mock,
            mock.patch.object(signoff, "repo_snapshot", return_value=snap) as snap_mock,
            mock.patch.object(probe, "load_symbol_names", return_value=sym_names) as sym_mock,
            mock.patch.object(probe, "load_terms", return_value=term_data) as terms_mock,
            mock.patch.object(eyes, "load_policy", return_value=self.epol) as eye_mock,
        ):
            problems = signoff.audit_neighbors(
                ev, doc, self.pol, face={}, snap=snap,
                symbol_names=sym_names, term_data=term_data, eye_policy=self.epol)
            self.assertEqual([], problems)
            snap_mock.assert_not_called()
            sym_mock.assert_not_called()
            terms_mock.assert_not_called()
            eye_mock.assert_not_called()
            self.assertEqual(2, recompute_mock.call_count)
            for call in recompute_mock.call_args_list:
                self.assertIs(sym_names, call.kwargs["symbol_names"])
                self.assertIs(term_data, call.kwargs["term_data"])
            self.assertEqual(2, det_mock.call_count)
            for call in det_mock.call_args_list:
                self.assertIs(self.epol, call.kwargs["policy"])

            recompute_mock.reset_mock()
            det_mock.reset_mock()
            problems = signoff.audit_neighbors(ev, doc, self.pol)
            self.assertEqual([], problems)
            self.assertEqual(1, snap_mock.call_count)
            self.assertEqual(1, sym_mock.call_count)
            self.assertEqual(1, terms_mock.call_count)
            self.assertEqual(1, eye_mock.call_count)
            self.assertEqual(2, recompute_mock.call_count)
            self.assertEqual(2, det_mock.call_count)

    def test_deterministic_eyes_always_creates_independent_sessions(self) -> None:
        """政策数据可复用，但 session 的缺席/拒用状态绝不跨事件或双跑泄漏。"""
        first = signoff._deterministic_eyes(eyes, policy=self.epol)
        second = signoff._deterministic_eyes(eyes, policy=self.epol)
        ranker = self.epol["policy"]["ranker"]
        self.assertIsNot(first, second)
        self.assertIsNot(first.state, second.state)
        first.state[ranker]["status"] = "absent"
        self.assertEqual("present", second.state[ranker]["status"])


if __name__ == "__main__":
    unittest.main()
