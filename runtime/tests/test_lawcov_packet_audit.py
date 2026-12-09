#!/usr/bin/env python3
"""包仓体检考题（R145-A）——页账形态下包仓防线与旧路同等；lawcov 只认四查过的包。

钉住四件：
  一、lawcov 的包清单索引只收**四查通过**的包：好包 ⇒ changes 照取；
      篡改包（换掉 changes 重算哈希——四查必红其一）⇒ **失败关闭明报红**（LawcovError），
      不悄悄用、也不悄悄跳过（修前：不四查就取 changes ⇒ 篡改包顶替已签事件清单＝
      伪造按内容覆盖）；
  二、证据包仓同款：好证据包照取；证据包被改（证据摘要与重算不符）⇒ 红；
  三、页账形态 `signoff check` 包仓体检与旧路同等：干净包仓 ⇒ 无「四查红」；
      篡改包在仓 ⇒ 红（点名包）；人签页 packet_hash 指到真实包（包在仓 ⇒ 不指空）；
  四、红线四页账等价：packet 档包无签/驳页且「已提交」⇒ 红（is_committed 注入面判）。

负例的篡改手法用下划线函数复刻攻击（换清单＋重算哈希），被测公开面零下划线依赖。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lawcov  # noqa: E402
import signoff  # noqa: E402
from _ledger_mode import session_pin  # noqa: E402

POLICY_REL = "core/law/ledger-policy.toml"


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _snap(policies: dict) -> dict:
    return {"facts": {}, "axioms": {}, "symbols": {}, "sorts": {},
            "term_table": {}, "policies": policies, "claims": [],
            "materials": {}, "rules": [], "identities": {}, "terms": {},
            "kinds": {}, "plates": {}, "seats": {}}


def _valid_packet(pol, before_sha: str, after_sha: str) -> dict:
    """合成一份过四查的政策包（synthetic corpus，四查是纯包内自洽面）。"""
    before, after = _snap({POLICY_REL: before_sha}), _snap({POLICY_REL: after_sha})
    return signoff.build_packet(before, after, policy=pol)


def _tamper(packet: dict) -> dict:
    """攻击复刻（伪造覆盖向量）：换掉 changes、**不重算哈希**——包仓键仍是旧
    packet_hash ⇒ 恰好顶替已签事件的清单（四查在此形状必红其一）。"""
    evil = dict(packet)
    evil["changes"] = [{"fact_id": c["fact_id"], "kinds": c["kinds"],
                        "before_sha": "sha-x", "after_sha": "sha-y"}
                       for c in packet["changes"]]
    return evil


def _tamper_rehash(packet: dict) -> dict:
    """攻击复刻（换清单并重算两个哈希）：内部自洽、包仓键变新 ⇒ 由红线四抓
    （新 packet_hash 无签/驳决定且已提交）。"""
    evil = dict(packet)
    evil["changes"] = [{"fact_id": c["fact_id"], "kinds": c["kinds"],
                        "before_sha": "sha-x", "after_sha": "sha-y"}
                       for c in packet["changes"]]
    evil["change_detail"] = [{"fact_id": c["fact_id"], "kinds": c["kinds"],
                              "detail": {"policy_changed": {"path": POLICY_REL,
                                                            "before": "sha-x",
                                                            "after": "sha-y"}}}
                             for c in evil["changes"]]
    body = signoff._hashed_body(packet["policy"], packet["tier"],
                                packet["disposition"], packet["basis"],
                                evil["changes"])
    evil["packet_hash"] = signoff._packet_hash(body)
    evil["content_hash"] = signoff._content_hash(evil)
    return evil


def _evidence_doc(pol) -> tuple[dict, str]:
    """合成一份过 check_evidence_packet_file 的证据包文档（七件全 ok、摘要重算相符）。"""
    items = {k: {"ok": True} for k in signoff.EVIDENCE_ITEMS}
    digest = "ed:" + _sha16(_canon(items))
    policy_meta = {"id": pol["policy"]["id"], "version": pol["_version"]}
    tier = sorted(signoff.evidence_tiers(pol))[0]
    basis = {"facts": 0, "identities_stable": 0, "evidence_digest": digest}
    changes: list = []
    doc = {"policy": policy_meta, "tier": tier, "tier_name": tier,
           "disposition": "evidence", "basis": basis, "changes": changes,
           "evidence": {"items": items, "missing": [], "digest": digest},
           "packet_hash": signoff._evidence_hash(policy_meta, tier, "evidence",
                                                 basis, changes, digest)}
    return doc, doc["packet_hash"]


class PacketIndexFourCheckTests(unittest.TestCase):
    """一、二：lawcov 包清单索引只认四查过的包。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="lawcov-pktaudit-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pol = signoff.load_policy()

    def test_good_packet_changes_are_used(self) -> None:
        store = self.tmp / "store"
        packet = _valid_packet(self.pol, "sha-a", "sha-b")
        signoff.write_packet_file(packet, "good", self.pol, store=store)
        index = lawcov._packet_change_index(stores=[store])
        self.assertIn(packet["packet_hash"], index)

    def test_tampered_packet_fails_closed(self) -> None:
        """篡改包（换清单重算哈希）⇒ 失败关闭明报红（修前被悄悄当已签事件清单用）。"""
        store = self.tmp / "store"
        packet = _tamper(_valid_packet(self.pol, "sha-a", "sha-b"))
        signoff.write_packet_file(packet, "evil", self.pol, store=store)
        with self.assertRaises(lawcov.LawcovError) as ctx:
            lawcov._packet_change_index(stores=[store])
        self.assertIn("四查红", str(ctx.exception))

    def test_tampered_evidence_packet_fails_closed(self) -> None:
        """证据包被改（证据摘要与重算不符）⇒ 失败关闭明报红。"""
        store = self.tmp / "ev"
        doc, _ph = _evidence_doc(self.pol)
        evil = dict(doc)
        evil["evidence"] = dict(doc["evidence"])
        evil["evidence"]["digest"] = "ed:" + "f" * 16
        signoff.write_evidence_packet(evil, "evil-ev", self.pol, store=store)
        with self.assertRaises(lawcov.LawcovError) as ctx:
            lawcov._packet_change_index(stores=[store])
        self.assertIn("四查红", str(ctx.exception))


class PageFacePacketAuditTests(unittest.TestCase):
    """三、四：页账形态 signoff check 的包仓体检与旧路同等。"""

    ENV_KEYS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
                "SIH_PAGE_LEDGER_READ", "SIH_SIGNOFF_PAGE_LEDGER",
                "SIH_SIGNOFF_PAGE_READ", "SIH_LEDGER_MODE_SESSION")

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="lawcov-pageaudit-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = {k: os.environ.get(k) for k in self.ENV_KEYS}
        self.addCleanup(self._restore_env)
        for key in self.ENV_KEYS:
            os.environ.pop(key, None)
        self.pol = signoff.load_policy()
        self.page_root = self.tmp / "page"
        self.store = self.tmp / "store"
        self._seed_pages_and_packet()

    def tearDown(self) -> None:
        self._restore_env()

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _seed_pages_and_packet(self) -> None:
        """沙箱页根：genesis＋一张人签页（packet_hash 指到沙箱包仓里的真包）。"""
        from page_ledger import migrate_signoffs as MS
        from page_ledger import signoff_pages as SP
        from page_ledger import writer
        from page_ledger.policy import load_policy as page_policy_load
        led_pol = page_policy_load()
        packet = _valid_packet(self.pol, "sha-a", "sha-b")
        signoff.write_packet_file(packet, "good", self.pol, store=self.store)
        ph = packet["packet_hash"]
        ts = "2026-12-09T00:00:00Z"
        ar = "ar:" + "0" * 64
        writer.emit(root=self.page_root, kind="genesis", entity_key=ar,
                    semantic_key={"archive_root": ar},
                    decision={"archive_root": ar, "archive_page_count": 0},
                    payload={"archive_root": ar, "archive_page_count": 0,
                             "ledger_version": "page-v1", "created_at": ts},
                    parents=[], refs=[f"archive:{ar}"], by="moc",
                    via="packet-audit-test", batch_id="batch:control",
                    ts=ts, policy=led_pol)
        row = {"kind": "human_signed", "policy": {"id": self.pol["policy"]["id"],
                                                  "version": self.pol["_version"]},
               "packet_hash": ph, "signer": "moc", "reason": "包仓体检考题",
               "prev": "ph:0000000000000000"}
        draft = SP.event_to_page_draft(row=row, source=SP.legacy_line_digest(row),
                                       by="moc", via=SP.VIA_SIGNOFF, ts=ts,
                                       batch_id="batch:packet-audit-test")
        MS.emit_signoff_page(root=self.page_root, draft=draft, policy=led_pol,
                             origin="live")
        self.packet = packet
        self.ph = ph

    def _run_check(self, is_committed=None) -> list[str]:
        os.environ["SIH_LEDGER_HOME"] = str(self.page_root)
        pin = session_pin(read_mode="page_ledger", write_mode="page_ledger_only",
                          ticket="lawcov-packet-audit")
        with pin:
            reds, _detail = signoff.check(ledger_path=signoff.DEFAULT_LEDGER,
                                          packet_dir=self.store,
                                          is_committed=is_committed)
        return reds

    def test_clean_store_has_no_packet_reds(self) -> None:
        """干净包仓 ⇒ 无「四查红」、无「指空」（人签页指到真实包）。"""
        reds = self._run_check(is_committed=lambda _rel: False)
        self.assertEqual([r for r in reds if "四查红" in r], [], reds)
        self.assertEqual([r for r in reds if "不在包仓" in r], [], reds)

    def test_tampered_store_is_red(self) -> None:
        """篡改包在仓（不重算哈希——伪造覆盖向量）⇒ signoff check 红（点名包）。"""
        packet = _tamper(self.packet)
        signoff.write_packet_file(packet, "evil", self.pol, store=self.store)
        reds = self._run_check(is_committed=lambda _rel: False)
        self.assertTrue([r for r in reds if "包 evil" in r],
                        f"篡改包应被四查点名：{reds}")
        self.assertTrue([r for r in reds if "换过变更清单" in r or "与重算不符" in r],
                        f"篡改形状应被逐项对齐／哈希重算抓出：{reds}")

    def test_rehashed_tamper_is_red_by_redline_four(self) -> None:
        """换清单并重算哈希（内部自洽、包仓键变新）⇒ 四查绿但红线四红
        （新 packet_hash 无签/驳页且已提交）。"""
        packet = _tamper_rehash(self.packet)
        signoff.write_packet_file(packet, "evil2", self.pol, store=self.store)
        reds = self._run_check(is_committed=lambda _rel: True)
        self.assertTrue([r for r in reds if "无签/驳页" in r],
                        f"重算哈希的篡改包应被红线四点名：{reds}")

    def test_page_referencing_missing_packet_is_red(self) -> None:
        """包文件被挪走（人签页 packet_hash 指空）⇒ 红（packet_dirs 不许空列表）。"""
        for f in self.store.glob("*.json"):
            f.unlink()
        reds = self._run_check(is_committed=lambda _rel: False)
        self.assertTrue([r for r in reds if "不在包仓" in r],
                        f"人签页指空应红：{reds}")

    def test_unsigned_committed_packet_is_red(self) -> None:
        """红线四页账等价：packet 档包无签/驳页且「已提交」⇒ 红。"""
        extra = _valid_packet(self.pol, "sha-c", "sha-d")
        signoff.write_packet_file(extra, "unheard", self.pol, store=self.store)
        reds = self._run_check(is_committed=lambda _rel: True)
        self.assertTrue([r for r in reds if "无签/驳页" in r],
                        f"未决且已提交的包应红：{reds}")


if __name__ == "__main__":
    unittest.main()
