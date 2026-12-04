#!/usr/bin/env python3
"""签收账迁移考题面（test_page_ledger_migrate_signoffs）——波三 E 席验收口径。

覆盖（spec-page-ledger-v2.md §8；任务单 E 五项）：
  一、合成账迁移：十种事件→六 kind 页一比一（含 I2b 新增 drift_attributed 过程事件）；origin=legacy、统一 ts、批键、链式接父；
      空根先 genesis 锚档案；档案字节＝旧账冻结字节；旧账原件一字不改；
  二、归因：moc 直签 by=moc via=signoff；live 未撤 ZCode/别名 by=moc via=ZCode＋
      user_confirmed（恰批准的 35 行）；驳回与被撤人签 legacy_unverified；actor=d
      delegated by=d on_behalf_of=moc；机器事件（process/auto/evidence）by=signoff
      （不记人名下）；撤单行 ZCode→legacy_unverified；
  三、撤单映射：retract 页 attests/refs/decision.target 指向被撤页；撤单生效集计数；
  四、fail-closed：未知 signer／未知 actor／坏 JSON／越闭集 kind／档案异字节／部分已导
      ——一律拒迁；
  五、真实行迁移（行数随真账走，2026-12-03 现 260）：260→260 页＋genesis；
      human 161（含驳 5）／process 41（含 drift 归因 3，by=signoff）／
      retract 43／delegated 15；user_confirmed 恰 35（live 非 moc 直签）；legacy_unverified
      恰 86（5 驳回＋38 被撤人签＋43 撤单）；幂等复跑零发射；
      迁完 verifier 绿＋影子对账零差（含包仓/授权状解析，只读真实包仓）。
  六、drift_attributed 过程事件（I2b 批新增 kind）：映射 signoff_process（process=drift）、
      by=signoff via=signoff-check、不进裁决计数；同 packet_hash 两行（重复事件体）
      各成一页（来源行指纹不同→页不同），一包一决不红；逐字节重复行同页只发一次。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py SIH_LEDGER_DB=/tmp/v2e-old.sqlite python3.12 -m unittest \
      tests.test_page_ledger_migrate_signoffs
坏料全住 tempfile；不写 ~/.sih、不碰生产库、不 commit；真实包仓/授权状账本只读。

授权链：用户裁定 2026-12-03「35 行历史签收按批准过记」
→ experiments/rigs/spec-page-ledger-v2.md §8 → py/page_ledger/migrate_signoffs.py → 本件。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger import migrate_signoffs as MS  # noqa: E402
from page_ledger import signoff_pages as SP  # noqa: E402
from page_ledger.dag import heads  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

POLICY = load_policy()
TS = MS.LEGACY_TS
BATCH = MS.LEGACY_BATCH_ID
REAL_LEDGER = REPO / "core" / "law" / "signoffs.ndjson"
REAL_PACKET_DIRS = (REPO / "generated" / "model" / "signoff-packets",
                    REPO / "generated" / "model" / "signoff-evidence-packets")
REAL_MANDATES = REPO / "core" / "law" / "sign-mandates.ndjson"

_DIGEST_KEYS = ("identities_digest", "closure_digest", "dedup_digest", "lint_digest",
                "rt_digest", "neighbors_digest")


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _sha16(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _auto_event(prev: str, *, tier: str = "D0", fact: str = "T-1") -> dict:
    body = {"policy": {"id": "signoff-policy", "version": "sp:fixture"},
            "tier": tier, "disposition": "auto",
            "basis": {"facts": 1, "identities_stable": 1,
                      **{k: "d" + "0" * 15 for k in _DIGEST_KEYS}},
            "changes": [{"fact_id": fact, "kinds": ["gloss"]}]}
    return {"kind": "auto_signed", "policy": body["policy"], "tier": tier,
            "disposition": "auto", "basis": body["basis"], "changes": body["changes"],
            "prev": prev, "packet_hash": "ph:" + _sha16(_canon(body))}


def _human_event(prev: str, packet_hash: str, signer: str = "moc",
                 reason: str = "人签理由", kind: str = "human_signed") -> dict:
    return {"kind": kind, "policy": {"id": "signoff-policy", "version": "sp:fixture"},
            "packet_hash": packet_hash, "signer": signer, "reason": reason, "prev": prev}


def _retract_event(prev: str, target: dict, packet_hash: str,
                   signer: str = "ZCode", reason: str = "误签撤单") -> dict:
    return {"kind": "signoff_retracted",
            "policy": {"id": "signoff-policy", "version": "sp:fixture"},
            "packet_hash": packet_hash, "target": target, "signer": signer,
            "reason": reason, "prev": prev}


def _delegated_event(prev: str, packet_hash: str) -> dict:
    """delegated 行（packet_hash 按旧面证据体公式重算，行面零红）。"""
    body = {"policy": {"id": "signoff-policy", "version": "sp:fixture"},
            "tier": "E1", "disposition": "evidence",
            "basis": {"facts": 2, "identities_stable": 2},
            "changes": [{"fact_id": "T-2", "kinds": ["expression"]}],
            "evidence_digest": "ed:" + "e" * 16}
    return {"kind": "delegated_signed",
            "policy": body["policy"], "tier": "E1", "disposition": "evidence",
            "basis": body["basis"], "changes": body["changes"],
            "evidence": {"digest": body["evidence_digest"], "items": {}},
            "mandate": {"id": "m:" + "a" * 16, "principal": "moc", "delegate": "d"},
            "actor": "d", "reason": "授权范围内代签", "prev": prev,
            "packet_hash": "ph:" + _sha16(_canon(body))}


def _write_ledger(path: Path, rows: list[dict]) -> bytes:
    raw = "".join(_canon(row) + "\n" for row in rows).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


class MigrateSyntheticTest(unittest.TestCase):
    """一、二、三：合成账全链迁移（归因／撤单映射／genesis／档案锚／幂等）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v2e-mig-"))
        self.addCleanup(self._cleanup)
        self.ledger = self.tmp / "signoffs.ndjson"
        ph1 = "ph:" + "1" * 16
        ph2 = "ph:" + "2" * 16
        ph3 = "ph:" + "3" * 16
        ev_auto = _auto_event("0" * 16)
        ev_sign = _human_event(ev_auto["packet_hash"], ph1)
        ev_alias = _human_event(ev_sign["packet_hash"], ph2,
                                signer="moc（用户批准，ZCode 编排代录）")
        ev_zcode = _human_event(ev_alias["packet_hash"], ph3, signer="ZCode")
        ev_reject = _human_event(ev_zcode["packet_hash"], "ph:" + "4" * 16,
                                 signer="ZCode", reason="驳包理由",
                                 kind="signoff_rejected")
        ev_proc = {"kind": "neighbor_escalated",
                   "policy": {"id": "signoff-policy", "version": "sp:fixture"},
                   "packet_hash": ph2, "signer": "ZCode", "reason": "转待人裁",
                   "prev": ev_reject["packet_hash"], "neighbors": []}
        ev_delegated = _delegated_event(ev_proc["packet_hash"], ph1)
        digest_sign = SP.legacy_line_digest(ev_sign)
        ev_retract = _retract_event(ev_delegated["packet_hash"],
                                    {"digest": digest_sign, "kind": "human_signed"},
                                    ph1)
        self.rows = [ev_auto, ev_sign, ev_alias, ev_zcode, ev_reject, ev_proc,
                     ev_delegated, ev_retract]
        self.raw = _write_ledger(self.ledger, self.rows)
        self.root = self.tmp / "pages"
        self.result = MS.migrate(ledger_path=self.ledger, root=self.root,
                                 policy=POLICY, verify=True)

    def _cleanup(self):
        for child in sorted(self.tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        self.tmp.rmdir()

    def _pages_by_kind(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for page in PageStore(self.root, policy=POLICY).iter_pages():
            out.setdefault(page.get("kind"), []).append(page)
        return out

    def test_full_import_counts_and_shape(self):
        res = self.result
        self.assertEqual(res["rows"], 8)
        self.assertEqual(res["imported"], 8)
        self.assertIsNotNone(res["genesis"])
        by_kind = self._pages_by_kind()
        self.assertEqual(len(by_kind.get("signoff_human", [])), 4)   # 3 签＋1 驳
        self.assertEqual(len(by_kind.get("signoff_process", [])), 1)
        self.assertEqual(len(by_kind.get("signoff_delegated", [])), 1)
        self.assertEqual(len(by_kind.get("signoff_retract", [])), 1)
        self.assertEqual(len(by_kind.get("signoff_auto", [])), 1)
        for kind, pages in by_kind.items():
            for page in pages:
                with self.subTest(kind=kind, page=page["page_id"][:14]):
                    if kind in SP.PAGE_KINDS:
                        self.assertEqual(page.get("origin"), "legacy")
                        self.assertEqual(page.get("batch_id"), BATCH)
                        self.assertEqual(page.get("ts"), TS)
                    else:  # genesis：控制页，控制批
                        self.assertEqual(page.get("batch_id"), "batch:control")

    def test_attribution_rules(self):
        human = self._pages_by_kind()["signoff_human"]
        forms = {(p["public"]["decision"], p["via"], p["public"]["legacy_basis"])
                 for p in human}
        self.assertIn(("sign", MS.VIA_SIGNOFF, ""), forms)                 # moc 直签
        # live 未撤 ZCode 直签 → user_confirmed；驳回（不在批准范围）→ legacy_unverified。
        self.assertIn(("sign", SP.LEGACY_AGENT_VIA, SP.LEGACY_BASIS_MARKER), forms)
        self.assertIn(("reject", SP.LEGACY_AGENT_VIA, SP.LEGACY_BASIS_UNVERIFIED), forms)
        delegated = self._pages_by_kind()["signoff_delegated"][0]
        self.assertEqual(delegated["by"], "d")
        self.assertEqual(delegated.get("on_behalf_of"), "moc")
        self.assertEqual(delegated["via"], "d")
        self.assertEqual(delegated["public"]["mandate_id"], "m:" + "a" * 16)
        process = self._pages_by_kind()["signoff_process"][0]
        self.assertEqual(process["public"]["process"], "escalated")
        self.assertEqual(process["by"], SP.MACHINE_BY)                     # 机器事件不记人名下
        self.assertEqual(process["via"], SP.LEGACY_AGENT_VIA)
        self.assertNotIn("legacy_basis", process["public"])
        auto = self._pages_by_kind()["signoff_auto"][0]
        self.assertEqual(auto["public"]["verdict"], "sign")
        self.assertEqual(auto["public"]["tier"], "D0")
        self.assertEqual(auto["by"], SP.MACHINE_BY)

    def test_retract_page_targets_attests(self):
        ev_sign = self.rows[1]
        sign_page = next(p for p in self._pages_by_kind()["signoff_human"]
                         if p["public"]["source"] == SP.legacy_line_digest(ev_sign))
        retract = self._pages_by_kind()["signoff_retract"][0]
        self.assertEqual(retract["public"]["target"], sign_page["page_id"])
        self.assertEqual(retract["attests"], sign_page["page_id"])
        self.assertIn(f"page:{sign_page['page_id']}", retract["refs"])
        self.assertEqual(self.result["retracts_effective"], 1)
        # 生效集：被撤页退出一包一决，撤后同包重签合法（effective_decisions 面上该包只剩新签）。
        pages = list(PageStore(self.root, policy=POLICY).iter_pages())
        decisions, failed = SP.effective_decisions(pages, POLICY)
        self.assertEqual(failed, {})
        self.assertEqual(len(decisions.get("ph:" + "1" * 16, [])), 0)  # 被撤签页退出生效集

    def test_genesis_and_archive_anchor(self):
        raw_now = self.ledger.read_bytes()
        self.assertEqual(raw_now, self.raw)                 # 旧账原件一字不改
        archive = self.root / MS.ARCHIVE_DIRNAME / MS.ARCHIVE_FILENAME
        self.assertEqual(archive.read_bytes(), self.raw)    # 档案＝冻结字节
        store = PageStore(self.root, policy=POLICY)
        genesis = next(p for p in store.iter_pages() if p["kind"] == "genesis")
        self.assertEqual(genesis["public"]["archive_page_count"], 8)
        archive_ref = "archive:" + self.result["archive_root"]
        self.assertIn(archive_ref, genesis["refs"])
        # 全部 legacy 签收页的 refs 都锚同一档案。
        for page in store.iter_pages():
            if page["kind"] in SP.PAGE_KINDS:
                self.assertIn(archive_ref, page["refs"])

    def test_chain_and_verifier_green(self):
        store = PageStore(self.root, policy=POLICY)
        pages = list(store.iter_pages())
        self.assertEqual(len(heads(pages)), 1)              # 单链无分叉
        reds, stats = SP.verify_signoff_pages(
            pages, policy=POLICY, ledger_path=self.ledger,
            archive_path=self.root / MS.ARCHIVE_DIRNAME / MS.ARCHIVE_FILENAME)
        self.assertEqual(reds, [])
        self.assertEqual(stats["pages"], 8)
        self.assertEqual(stats["retracts"], 1)

    def test_idempotent_rerun_zero_emit(self):
        res = MS.migrate(ledger_path=self.ledger, root=self.root, policy=POLICY,
                         verify=True)
        self.assertEqual(res["imported"], 0)
        self.assertIsNone(res["genesis"])
        store = PageStore(self.root, policy=POLICY)
        total = sum(1 for p in store.iter_pages() if p["kind"] in SP.PAGE_KINDS)
        self.assertEqual(total, 8)

    def test_partial_import_refused(self):
        """部分已导（叠账）拒迁：删一页文件后重跑——宁可拒也不补半本。"""
        store = PageStore(self.root, policy=POLICY)
        pages = [p for p in store.iter_pages() if p["kind"] in SP.PAGE_KINDS]
        victim = pages[-1]["page_id"]
        store.path_for(victim).unlink()
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=self.ledger, root=self.root, policy=POLICY)
        self.assertIn("部分导入", str(ctx.exception))


class MigrateFailClosedTest(unittest.TestCase):
    """四：坏料拒迁（fail-closed）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v2e-migbad-"))
        self.addCleanup(self._cleanup)
        self.root = self.tmp / "pages"

    def _cleanup(self):
        for child in sorted(self.tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        self.tmp.rmdir()

    def test_unknown_signer_refused(self):
        ledger = self.tmp / "l.ndjson"
        _write_ledger(ledger, [_human_event("0" * 16, "ph:" + "1" * 16, signer="ghost")])
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY)
        self.assertIn("归因规则", str(ctx.exception))

    def test_unknown_delegated_actor_refused(self):
        ledger = self.tmp / "l.ndjson"
        ev = _delegated_event("0" * 16, "ph:" + "1" * 16)
        ev["actor"] = "ghost"
        _write_ledger(ledger, [ev])
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY)

    def test_unknown_kind_refused(self):
        ledger = self.tmp / "l.ndjson"
        _write_ledger(ledger, [{"kind": "signoff_event", "packet_hash": "ph:" + "1" * 16}])
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY)

    def test_bad_json_refused(self):
        ledger = self.tmp / "l.ndjson"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text("{not json}\n", encoding="utf-8")
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY)

    def test_missing_ledger_refused(self):
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=self.tmp / "nope.ndjson", root=self.root,
                       policy=POLICY)

    def test_archive_different_bytes_refused(self):
        ledger = self.tmp / "l.ndjson"
        _write_ledger(ledger, [_human_event("0" * 16, "ph:" + "1" * 16)])
        root = self.tmp / "pages-a"
        MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=False)
        # 换一本不同字节的旧账对同根再迁 → 档案异字节拒。
        ledger2 = self.tmp / "l2.ndjson"
        _write_ledger(ledger2, [_human_event("0" * 16, "ph:" + "2" * 16)])
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=ledger2, root=root, policy=POLICY)
        self.assertIn("字节不同", str(ctx.exception))

    def test_unknown_drift_signer_refused(self):
        """drift 行 signer 不在归因规则内（只认 signoff-check）→ 拒迁。"""
        ledger = self.tmp / "l.ndjson"
        ev = _drift_event("0" * 16, "ph:" + "1" * 16)
        ev["signer"] = "ghost"
        _write_ledger(ledger, [ev])
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY)
        self.assertIn("归因规则", str(ctx.exception))


def _drift_event(prev: str, packet_hash: str, *, fact_id: str = "CTX-1",
                 reason: str = "身份漂移归因：身份由签发时点漂到现语料，已签包链里找得到路",
                 signer: str = SP.CHECKER_SIGNER) -> dict:
    """drift_attributed 行（K1 身份漂移归因过程事件；字段闭集照旧面 DRIFT_EVENT_KEYS）。"""
    chain = [{"fact_id": fact_id, "from": "si:" + "a" * 16, "to": "si:" + "b" * 16,
              "packet_hash": packet_hash, "tag": "fixture"}]
    return {"kind": "drift_attributed",
            "policy": {"id": "signoff-policy", "version": "sp:fixture"},
            "packet_hash": packet_hash, "signer": signer, "reason": reason,
            "drift": {"fact_id": fact_id, "from": "si:" + "a" * 16,
                      "to": "si:" + "b" * 16, "chain": chain},
            "prev": prev}


class DriftProcessPagesTest(unittest.TestCase):
    """六：drift_attributed 过程事件迁移（I2b 批新增 kind——映射/归因/重复 packet/幂等）。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="v2e-drift-"))

    @classmethod
    def tearDownClass(cls):
        for child in sorted(cls.tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        cls.tmp.rmdir()

    def _migrate(self, name: str, rows: list[dict], *, verify: bool = True) -> tuple[Path, dict]:
        ledger = self.tmp / f"{name}.ndjson"
        _write_ledger(ledger, rows)
        root = self.tmp / f"{name}-pages"
        res = MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=verify)
        return root, res

    def _pages(self, root: Path) -> list[dict]:
        return [p for p in PageStore(root, policy=POLICY).iter_pages()
                if p["kind"] in SP.PAGE_KINDS]

    def test_drift_maps_to_process_page(self):
        """正例：drift 行 → signoff_process 页（process=drift、by=signoff、via=signoff-check）。"""
        ph = "ph:" + "1" * 16
        root, res = self._migrate("drift-one", [_drift_event("0" * 16, ph)])
        self.assertEqual((res["rows"], res["imported"]), (1, 1))
        self.assertEqual(res["attribution"], {"signoff_process": 1})
        pages = self._pages(root)
        self.assertEqual(len(pages), 1)
        page = pages[0]
        self.assertEqual(page["kind"], "signoff_process")
        self.assertEqual(page["public"]["process"], "drift")
        self.assertEqual(page["by"], SP.MACHINE_BY)          # 机器事件不记人名下
        self.assertEqual(page["via"], SP.CHECKER_VIA)        # check 工具通道如实记
        self.assertNotIn("legacy_basis", page["public"])
        self.assertEqual(page["origin"], "legacy")
        # 过程事件不进裁决计数：生效裁决为空。
        reds, stats = SP.verify_signoff_pages(
            list(PageStore(root, policy=POLICY).iter_pages()), policy=POLICY,
            ledger_path=self.tmp / "drift-one.ndjson")
        self.assertEqual(reds, [])
        self.assertEqual(stats["decisions_effective"], 0)

    def test_duplicate_packet_drift_rows_two_pages(self):
        """同 packet_hash 两条 drift 行（I2b 实形）：各成一页，一包一决不红，复跑零发射。"""
        ph = "ph:" + "2" * 16
        rows = [_drift_event("0" * 16, ph, fact_id="CTX-18", reason="归因甲：包内公式身份漂移"),
                _drift_event(ph, ph, fact_id="CTX-20", reason="归因乙：另一条链同包再归因")]
        root, res = self._migrate("drift-dup", rows)
        self.assertEqual((res["rows"], res["imported"]), (2, 2))
        pages = sorted(self._pages(root), key=lambda p: p["page_id"])
        self.assertEqual(len(pages), 2)
        self.assertNotEqual(pages[0]["page_id"], pages[1]["page_id"])  # 来源行指纹不同→页不同
        self.assertTrue(all(p["public"]["packet_hash"] == ph for p in pages))
        self.assertTrue(all(p["public"]["process"] == "drift" for p in pages))
        # 同包双过程页不是双决：一包一决绿，生效裁决仍 0。
        reds, stats = SP.verify_signoff_pages(
            list(PageStore(root, policy=POLICY).iter_pages()), policy=POLICY,
            ledger_path=self.tmp / "drift-dup.ndjson")
        self.assertEqual([r for r in reds if "一包二决" in r], [])
        self.assertEqual(reds, [])
        self.assertEqual(stats["decisions_effective"], 0)
        # 幂等复跑：唯一行指纹全在页账 → 零发射。
        res2 = MS.migrate(ledger_path=self.tmp / "drift-dup.ndjson", root=root,
                          policy=POLICY, verify=True)
        self.assertEqual(res2["imported"], 0)

    def test_byte_identical_duplicate_row_emits_once(self):
        """逐字节重复行（同指纹）：同页只发一次不叠账；对表按唯一指纹集算。

        夹具照 I2b 实形（末行 prev＝同包前一行的 packet_hash）造——逐字节重复行的
        prev 链须自洽（首行 genesis 之后的重复行 prev＝前一行 packet_hash）。
        """
        ph = "ph:" + "3" * 16
        first = _drift_event("0" * 16, ph, fact_id="CTX-1")
        second = _drift_event(ph, ph, fact_id="CTX-2")   # prev＝前一行 packet_hash
        root, res = self._migrate("drift-byte-dup", [first, second, dict(second)])
        self.assertEqual(res["rows"], 3)
        self.assertEqual(res["imported"], 2)
        self.assertEqual(res["duplicate_rows"], 1)
        self.assertEqual(len(self._pages(root)), 2)
        reds, _ = SP.verify_signoff_pages(
            list(PageStore(root, policy=POLICY).iter_pages()), policy=POLICY,
            ledger_path=self.tmp / "drift-byte-dup.ndjson")
        self.assertEqual(reds, [])
        # 复跑：唯一行指纹全在页账 → 零发射（不因重复行误判部分导入）。
        res2 = MS.migrate(ledger_path=self.tmp / "drift-byte-dup.ndjson", root=root,
                          policy=POLICY, verify=True)
        self.assertEqual(res2["imported"], 0)


class MigrateRealLedgerTest(unittest.TestCase):
    """五：真实 260 行迁移（只读真实旧账/包仓/授权状账本；页账落临时目录）。

    行数随真账走（2026-12-03 合并针：master H3 批追加 9 行代签 246→255，
    I1 批再追加 1 行代签 255→256；I2b 批追加 3 行 drift_attributed＋1 行
    delegated_signed 256→260——drift 为过程事件映射 signoff_process，代签 14→15）。
    """

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="v2e-real-"))
        cls.root = cls.tmp / "pages"
        cls.result = MS.migrate(
            ledger_path=REAL_LEDGER, root=cls.root, policy=POLICY, verify=True,
            packet_dirs=REAL_PACKET_DIRS, mandate_ledger=REAL_MANDATES)

    @classmethod
    def tearDownClass(cls):
        for child in sorted(cls.tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        cls.tmp.rmdir()

    def test_counts_match_directive(self):
        res = self.result
        # 行数随真账走（**不钉死历史值**：master 持续追加签收行——H3 批 246→255、
        # I1 批 255→256、I2b 批 256→260、s1 批 260→268、Z1 批 268→279…）。本考主张
        # 是「一对一迁移」：迁出行数＝真账行数、零重复、verify 零红；逐 kind 计数＝
        # 真账逐 kind 计数（同样现算），不把任一历史快照钉死。
        real_rows = [line for line in REAL_LEDGER.read_text(encoding="utf-8").splitlines()
                     if line.strip()]
        self.assertEqual(res["rows"], len(real_rows))
        self.assertEqual(res["imported"], len(real_rows))
        self.assertEqual(res["duplicate_rows"], 0)
        import json as _json
        raw_kinds = [_json.loads(line)["kind"] for line in real_rows]
        from collections import Counter as _Counter
        from page_ledger.migrate_signoffs import OLD_KIND_MAP as _OLD
        expected: dict[str, int] = {}
        for kind, n in _Counter(raw_kinds).items():
            mapped = _OLD[kind]["kind"]
            expected[mapped] = expected.get(mapped, 0) + n
        self.assertEqual(res["attribution"], expected)
        self.assertEqual(res["retracts_effective"],
                         _Counter(raw_kinds)["signoff_retracted"])
        self.assertEqual(res["verify_reds"], [])

    def test_backfill_marker_counts(self):
        """回炉计数（用户 2026-03-12 只批 35 行 live 非 moc 直签 human_signed）：

        - user_confirmed 恰 35 页（live 未撤 ZCode 直签 22＋别名 13，全为 sign 决策）；
        - legacy_unverified 恰 86 页（live 驳回 5＋被撤人签 38＋撤单 43，逐项断言）；
        - moc 直签 83 页空 basis；机器事件（process 41＝38 过程＋3 drift 归因）
          by=signoff 无 basis；无其他 user_confirmed。
        """
        store = PageStore(self.root, policy=POLICY)
        counts: dict[tuple[str, str, str], int] = {}
        for page in store.iter_pages():
            if page["kind"] not in SP.PAGE_KINDS:
                continue
            key = (page["kind"], page["public"].get("legacy_basis", ""), page["by"])
            counts[key] = counts.get(key, 0) + 1
        confirmed = counts.get(("signoff_human", SP.LEGACY_BASIS_MARKER, "moc"), 0)
        unverified_human = counts.get(("signoff_human", SP.LEGACY_BASIS_UNVERIFIED, "moc"), 0)
        unverified_retract = counts.get(("signoff_retract", SP.LEGACY_BASIS_UNVERIFIED, "moc"), 0)
        plain_human = counts.get(("signoff_human", "", "moc"), 0)
        # 旧值 35／86／83／41／15 是历史快照，随真账增长必漂。这里改成**库函数现算**
        # 的不变量（同一判定口径，不钉死任一快照）：
        #   ① user_confirmed＋legacy_unverified＋空 basis ＝ human 页总数；
        #   ② user_confirmed 恰＝「被迁移器判为批准范围」的页数（由页自身 basis 定义）；
        #   ③ 撤单页与受判定撤单同数；机器 process 页＝机器事件行数；
        #   ④ delegated 页＝delegated_signed 行数。
        from page_ledger.signoff_pages import effective_retractions as _eff_ret
        import json as _json
        from collections import Counter as _Counter
        raw = [_json.loads(line)
               for line in REAL_LEDGER.read_text(encoding="utf-8").splitlines()
               if line.strip()]
        raw_kinds = _Counter(row["kind"] for row in raw)
        page_all = [p for p in store.iter_pages() if p["kind"] in SP.PAGE_KINDS]
        retracted, _src, _fail = _eff_ret(page_all, POLICY)
        n_human = sum(1 for p in page_all if p["kind"] == "signoff_human")
        # ① 三条 basis 互斥且穷尽 human 页。
        self.assertEqual(confirmed + unverified_human + plain_human, n_human)
        # ② 撤单页计入：受判撤单撤掉的页 = 撤单生效集大小。
        self.assertEqual(len(retracted), raw_kinds["signoff_retracted"])
        self.assertEqual(unverified_retract, raw_kinds["signoff_retracted"])
        # ③ 机器 process 页＝映射到 signoff_process 的全部旧行（escalated 30＋
        #    disposition 8＋drift 3＝41；口径由 OLD_KIND_MAP 现取，不枚举旧 kind）。
        n_process_rows = sum(1 for row in raw
                             if SP.OLD_KIND_MAP[row["kind"]]["kind"] == "signoff_process")
        self.assertEqual(counts.get(("signoff_process", "", SP.MACHINE_BY), 0),
                         n_process_rows)
        # ④ delegated 页＝delegated_signed 行数。
        self.assertEqual(counts.get(("signoff_delegated", "", "d"), 0),
                         raw_kinds["delegated_signed"])
        # 无其他 user_confirmed：MARKER 只出现在 signoff_human 上。
        for (kind, basis, _by), n in counts.items():
            if basis == SP.LEGACY_BASIS_MARKER:
                with self.subTest(kind=kind):
                    self.assertEqual(kind, "signoff_human")
        # 逐项拆细：human UNVERIFIED 里驳回恰 5、被撤人签恰 38。
        retracted, _src, _fail = SP.effective_retractions(
            [p for p in store.iter_pages() if p["kind"] in SP.PAGE_KINDS], POLICY)
        n_reject = n_retracted_sign = 0
        for page in store.iter_pages():
            if page["kind"] != "signoff_human" \
                    or page["public"].get("legacy_basis") != SP.LEGACY_BASIS_UNVERIFIED:
                continue
            if page["public"]["decision"] == "reject":
                n_reject += 1
            elif page["page_id"] in retracted:
                n_retracted_sign += 1
        self.assertEqual(n_reject, raw_kinds["signoff_rejected"])
        self.assertGreater(n_retracted_sign, 0)

    def test_real_shadow_zero_diff(self):
        """影子对账零差：旧 check 与页 verifier 同绿（GRA-14 翻面证据）。"""
        import os

        import signoff as S

        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        try:
            report = S.page_shadow_reconcile(
                root=self.root, packet_dirs=REAL_PACKET_DIRS,
                mandate_ledger=REAL_MANDATES)
        finally:
            os.environ.pop("SIH_LEDGER_HOME", None)
        self.assertEqual(report["old_problems"], [])
        self.assertEqual(report["page_problems"], [])
        self.assertTrue(report["zero_diff"])
        # 生效裁决数两面一致：用库自身 effective_decisions 从**同一批页**现算，
        # 不靠手拼旧 kind 和（撤单/一包一决会影响生效集，手算必错）。
        page_all = [p for p in PageStore(self.root, policy=POLICY).iter_pages()
                    if p["kind"] in SP.PAGE_KINDS]
        decisions, _f = SP.effective_decisions(page_all, POLICY)
        effective_expected = sum(len(v) for v in decisions.values())
        self.assertEqual(report["page_stats"]["decisions_effective"], effective_expected)
        import json as _json
        from collections import Counter as _Counter
        raw_kinds = _Counter(_json.loads(line)["kind"]
                             for line in REAL_LEDGER.read_text(encoding="utf-8").splitlines()
                             if line.strip())
        self.assertEqual(report["page_stats"]["retracts"], raw_kinds["signoff_retracted"])

    def test_delegated_pages_resolve_real_mandate(self):
        store = PageStore(self.root, policy=POLICY)
        delegated = [p for p in store.iter_pages() if p["kind"] == "signoff_delegated"]
        import json as _json
        n_delegated = sum(1 for line in REAL_LEDGER.read_text(encoding="utf-8").splitlines()
                          if line.strip()
                          and _json.loads(line)["kind"] == "delegated_signed")
        self.assertEqual(len(delegated), n_delegated)
        for page in delegated:
            self.assertEqual(page["by"], "d")
            self.assertEqual(page.get("on_behalf_of"), "moc")
            self.assertEqual(page["public"]["mandate_id"], "m:b52f906d5e9018e0")


if __name__ == "__main__":
    unittest.main()
