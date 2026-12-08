#!/usr/bin/env python3
"""签收账迁移考题面（test_page_ledger_migrate_signoffs）——波三 E 席验收口径。

覆盖（spec-page-ledger-v2.md §8；任务单 E 五项）：
  一、合成账迁移：十种事件→六 kind 页一比一（含 I2b 新增 drift_attributed 过程事件）；origin=legacy、统一 ts、批键、链式接父；
      空根先 genesis 锚档案；档案字节＝旧账冻结字节；旧账原件一字不改；
  二、归因：moc 直签 by=moc via=signoff；机器代录 ZCode/别名 by=moc via=ZCode——live
      未撤且**行指纹在批准名单内**才 user_confirmed，名单外一律 legacy_unverified
      （点名名单制，判据住 core/law/signoff-approval-scope.toml）；驳回与被撤人签
      legacy_unverified；actor=d
      delegated by=d on_behalf_of=moc；机器事件（process/auto/evidence）by=signoff
      （不记人名下）；撤单行 ZCode→legacy_unverified；
  三、撤单映射：retract 页 attests/refs/decision.target 指向被撤页；撤单生效集计数；
  四、fail-closed：未知 signer／未知 actor／坏 JSON／越闭集 kind／档案异字节／部分已导
      ——一律拒迁；
  五、真实行迁移（计数一律由账本现算＋不变量断言，不写死行数快照）：行数→页数＋genesis；
     人类不变量：user_confirmed 恰＝批准名单条数（35，且只在 signoff_human 上）、
     名单外机器代录人签全部 unverified、被撤/驳回人签 unverified、撤单行 unverified、
     moc 直签空 basis；幂等复跑零发射；迁完 verifier 绿＋影子对账零差（含包仓/授权状
     解析，只读真实包仓）。合并兼容钉子：临时追加一行新 ZCode 人签 → 该行 unverified、
     confirmed 仍 35（未来新行不许自动获得用户批准）；名单件缺件/坏形 → fail-closed。
  六、drift_attributed 过程事件（I2b 批新增 kind）：映射 signoff_process（process=drift）、
      by=signoff via=signoff-check、不进裁决计数；同 packet_hash 两行（重复事件体）
      各成一页（来源行指纹不同→页不同），一包一决不红；逐字节重复行同页只发一次。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py SIH_LEDGER_DB=/tmp/v2e-old.sqlite python3.12 -m unittest \
      tests.test_page_ledger_migrate_signoffs
坏料全住 tempfile；不写 ~/.sih、不碰生产库、不 commit；真实包仓/授权状账本只读。

授权链：用户裁定 2026-12-03「35 行历史签收按批准过记」→ 2026-12-04 回炉（批准范围
由行形状改点名名单制：core/law/signoff-approval-scope.toml，生成器
experiments/rigs/gen-signoff-approval-scope.py）→ experiments/rigs/spec-page-ledger-v2.md §8
→ py/page_ledger/migrate_signoffs.py → 本件。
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
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = load_policy()
TS = MS.LEGACY_TS
BATCH = MS.LEGACY_BATCH_ID
REAL_LEDGER = PATHS.get("signoffs")
REAL_PACKET_DIRS = (PATHS.get("file_generated_model_signoff_packets"),
                    REPO / "generated" / "model" / "signoff-evidence-packets")
REAL_MANDATES = PATHS.get("sign_mandates")
REAL_SCOPE = PATHS.get("core_law") / "signoff-approval-scope.toml"
SCOPE_APPROVED_AT = "2026-12-03"
SCOPE_BASIS = SP.LEGACY_BASIS_MARKER
MANDATE_ID = "m:b52f906d5e9018e0"
MANDATE_FROM = "2026-12-02"
MANDATE_TO = "2027-03-02"
LEGACY_TS_DATE = MS.LEGACY_TS[:10]          # 迁移裁定日（授权状窗口判定的评价日）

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


def _write_scope(path: Path, digests: list[str], *, through_line: int = 1,
                 count: int | None = None, extra: str = "") -> Path:
    """写一份批准范围名单（夹具用；形制与 core/law/signoff-approval-scope.toml 同）。"""
    rows_toml = "\n".join(f'  "{d}",' for d in digests)
    body = (
        f'# 夹具批准范围名单（{len(digests)} 行）\n'
        f'schema = "{MS.SCOPE_SCHEMA}"\n'
        f'approved_at = "{SCOPE_APPROVED_AT}"\n'
        f"approved_through_line = {through_line}\n"
        f'approved_basis = "{SCOPE_BASIS}"\n'
        f"approved_count = {len(digests) if count is None else count}\n"
        f"{extra}"
        "rows = [\n"
        f"{rows_toml}\n"
        "]\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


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
        # 批准范围名单：合成账里 live 未撤的机器代录人签（ev_alias、ev_zcode）点名。
        self.scope = _write_scope(
            self.tmp / "signoff-approval-scope.toml",
            [SP.legacy_line_digest(ev_alias), SP.legacy_line_digest(ev_zcode)],
            through_line=len(self.rows))
        self.root = self.tmp / "pages"
        self.result = MS.migrate(ledger_path=self.ledger, root=self.root,
                                 policy=POLICY, verify=True,
                                 approval_scope_path=self.scope)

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
                    elif kind == "batch_manifest":   # W5 收口：整本迁移批的清单页
                        self.assertEqual(page.get("batch_id"), BATCH)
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
                         verify=True, approval_scope_path=self.scope)
        self.assertEqual(res["imported"], 0)
        self.assertIsNone(res["genesis"])
        store = PageStore(self.root, policy=POLICY)
        total = sum(1 for p in store.iter_pages() if p["kind"] in SP.PAGE_KINDS)
        self.assertEqual(total, 8)

    def test_partial_import_refused(self):
        """部分已导（叠账）拒迁：删一页文件后重跑——宁可拒也不补半本。

        store 现在会在交付任何页前先验整图父存在；因此删页可能先报“父页不存在”，
        也可能走到迁移器的“部分导入”分支。两者都必须是失败关闭，不得补写半本。
        """
        store = PageStore(self.root, policy=POLICY)
        pages = [p for p in store.iter_pages() if p["kind"] in SP.PAGE_KINDS]
        victim = pages[-1]["page_id"]
        store.path_for(victim).unlink()
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=self.ledger, root=self.root, policy=POLICY,
                       approval_scope_path=self.scope)
        message = str(ctx.exception)
        self.assertTrue("部分导入" in message or "父页不存在" in message, message)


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

    def _scope(self, rows: list[dict] | None = None) -> Path:
        """坏料夹具里没有要批准的行；名单给空表（through＝账本行数，自洽即可）。"""
        if rows is None:
            try:
                rows = _load_rows(self.tmp / "l.ndjson")
            except (OSError, ValueError):
                rows = []
        return _write_scope(self.tmp / "scope.toml", [],
                            through_line=max(len(rows), 1))

    def test_unknown_signer_refused(self):
        ledger = self.tmp / "l.ndjson"
        _write_ledger(ledger, [_human_event("0" * 16, "ph:" + "1" * 16, signer="ghost")])
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY,
                       approval_scope_path=self._scope())
        self.assertIn("归因规则", str(ctx.exception))

    def test_unknown_delegated_actor_refused(self):
        ledger = self.tmp / "l.ndjson"
        ev = _delegated_event("0" * 16, "ph:" + "1" * 16)
        ev["actor"] = "ghost"
        _write_ledger(ledger, [ev])
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY,
                       approval_scope_path=self._scope())

    def test_unknown_kind_refused(self):
        ledger = self.tmp / "l.ndjson"
        _write_ledger(ledger, [{"kind": "signoff_event", "packet_hash": "ph:" + "1" * 16}])
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY,
                       approval_scope_path=self._scope())

    def test_bad_json_refused(self):
        ledger = self.tmp / "l.ndjson"
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text("{not json}\n", encoding="utf-8")
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY,
                       approval_scope_path=self._scope())

    def test_missing_ledger_refused(self):
        with self.assertRaises(PageLedgerError):
            MS.migrate(ledger_path=self.tmp / "nope.ndjson", root=self.root,
                       policy=POLICY, approval_scope_path=self._scope())

    def test_archive_different_bytes_refused(self):
        ledger = self.tmp / "l.ndjson"
        _write_ledger(ledger, [_human_event("0" * 16, "ph:" + "1" * 16)])
        root = self.tmp / "pages-a"
        MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=False,
                   approval_scope_path=self._scope())
        # 换一本不同字节的旧账对同根再迁 → 档案异字节拒。
        ledger2 = self.tmp / "l2.ndjson"
        _write_ledger(ledger2, [_human_event("0" * 16, "ph:" + "2" * 16)])
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=ledger2, root=root, policy=POLICY,
                       approval_scope_path=self._scope())
        self.assertIn("字节不同", str(ctx.exception))

    def test_unknown_drift_signer_refused(self):
        """drift 行 signer 不在归因规则内（只认 signoff-check）→ 拒迁。"""
        ledger = self.tmp / "l.ndjson"
        ev = _drift_event("0" * 16, "ph:" + "1" * 16)
        ev["signer"] = "ghost"
        _write_ledger(ledger, [ev])
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=ledger, root=self.root, policy=POLICY,
                       approval_scope_path=self._scope())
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

    def _scope(self, name: str, rows: list[dict]) -> Path:
        """名单随账本现算（空名单——这些夹具里没有要批准的行）。"""
        return _write_scope(self.tmp / f"{name}-scope.toml", [],
                            through_line=max(len(rows), 1))

    def _migrate(self, name: str, rows: list[dict], *, verify: bool = True) -> tuple[Path, dict]:
        ledger = self.tmp / f"{name}.ndjson"
        _write_ledger(ledger, rows)
        scope = self._scope(name, rows)
        root = self.tmp / f"{name}-pages"
        res = MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=verify,
                         approval_scope_path=scope)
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
                          policy=POLICY, verify=True,
                          approval_scope_path=self._scope("drift-dup", rows))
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
                          policy=POLICY, verify=True,
                          approval_scope_path=self._scope("drift-byte-dup", [first, second, dict(second)]))
        self.assertEqual(res2["imported"], 0)


class MigrateRealLedgerTest(unittest.TestCase):
    """五：真实账迁移（只读真实旧账/包仓/授权状账本；页账落临时目录）。

    计数一律**由账本现算＋不变量断言**（不写死行数快照）——账本每长一行这里跟着走，
    只钉不变量：批准范围恰名单 35 行／撤单 43 行 unverified／moc 直签空 basis／
    名单外机器代录人签全部 unverified／每条 delegated 页能解析到已授予且窗口内的授权状。
    """

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="v2e-real-"))
        cls.root = cls.tmp / "pages"
        cls.raw = REAL_LEDGER.read_bytes()
        cls.rows = _load_rows(REAL_LEDGER)
        cls.digests = [SP.legacy_line_digest(row) for row in cls.rows]
        cls.retracted_rows, _src, _fail = SP._row_retractions(cls.rows)
        cls.result = MS.migrate(
            ledger_path=REAL_LEDGER, root=cls.root, policy=POLICY, verify=True,
            packet_dirs=REAL_PACKET_DIRS, mandate_ledger=REAL_MANDATES)
        cls.store = PageStore(cls.root, policy=POLICY)
        cls.pages = [p for p in cls.store.iter_pages() if p["kind"] in SP.PAGE_KINDS]

    @classmethod
    def tearDownClass(cls):
        for child in sorted(cls.tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        cls.tmp.rmdir()

    def _rows_of_kind(self, kind: str) -> list[tuple[int, dict]]:
        return [(i, row) for i, row in enumerate(self.rows) if row.get("kind") == kind]

    def _agent_live_pages(self) -> list[dict]:
        """机器代录形状且**未被撤**的 sign 人签页（live=未撤；驳回页另数）。"""
        retracted, _src, _fail = SP.effective_retractions(self.pages, POLICY)
        return [p for p in self.pages if p["kind"] == "signoff_human"
                and p["via"] == SP.LEGACY_AGENT_VIA
                and p["public"].get("decision") == "sign"
                and p["page_id"] not in retracted]

    def test_counts_derived_from_ledger(self):
        """行数/页数/取件数由账本现算；恒等式：行数＝页数＋重复行。"""
        res = self.result
        unique = set(self.digests)
        self.assertEqual(res["rows"], len(self.rows))
        self.assertEqual(res["duplicate_rows"], len(self.rows) - len(unique))
        self.assertEqual(res["imported"] + res["duplicate_rows"], len(self.rows))
        self.assertEqual(len(self.pages), len(unique))          # 每唯一行一页
        self.assertEqual(sum(res["attribution"].values()), len(unique))
        # attribution 与账本 kind 现算对表（重复行只发一次页）。
        expected_kinds = {"signoff_human": 0, "signoff_process": 0,
                          "signoff_retract": 0, "signoff_delegated": 0}
        seen: set[str] = set()
        for row, digest in zip(self.rows, self.digests):
            if digest in seen:
                continue
            seen.add(digest)
            mapped = SP.OLD_KIND_MAP[row["kind"]]["kind"]
            expected_kinds[mapped] = expected_kinds.get(mapped, 0) + 1
        for kind, n in expected_kinds.items():
            if n:
                self.assertEqual(res["attribution"].get(kind), n, kind)
        # 撤单生效数＝账本行级撤单生效集大小。
        self.assertEqual(res["retracts_effective"], len(self.retracted_rows))
        self.assertEqual(res["verify_reds"], [])
        self.assertEqual(self.raw, REAL_LEDGER.read_bytes())    # 旧账原件一字不改

    def test_backfill_marker_counts(self):
        """按名单回填计数的不变量（不写死行数）：

        - user_confirmed 恰＝批准名单条数（35），且只出现在 signoff_human 的 sign 页上；
        - 名单外机器代录人签（含账本后来新增的行）全部 legacy_unverified；
        - 被撤/驳回人签全部 legacy_unverified；撤单页全部 legacy_unverified；
        - moc 直签空 basis。
        """
        scope = MS.load_approval_scope(REAL_SCOPE)
        counts: dict[tuple[str, str, str], int] = {}
        for page in self.pages:
            key = (page["kind"], page["public"].get("legacy_basis", ""), page["by"])
            counts[key] = counts.get(key, 0) + 1
        confirmed = counts.get(("signoff_human", SP.LEGACY_BASIS_MARKER, "moc"), 0)
        self.assertEqual(confirmed, scope["count"])              # 恰名单条数
        # MARKER 只出现在 signoff_human 上（无其他 kind 偷用 user_confirmed）。
        for (kind, basis, _by) in counts:
            if basis == SP.LEGACY_BASIS_MARKER:
                self.assertEqual(kind, "signoff_human")
        # 名单点名的页与批准名单一一对应（不多不少）。
        named = {p["public"]["source"] for p in self.pages
                 if p["public"].get("legacy_basis") == SP.LEGACY_BASIS_MARKER}
        self.assertEqual(named, set(scope["rows"]))
        # 名单外机器代录人签（sign 决策、未在名单）一律 unverified。
        for page in self._agent_live_pages():
            if page["public"]["source"] not in scope["rows"]:
                self.assertEqual(page["public"].get("legacy_basis"),
                                 SP.LEGACY_BASIS_UNVERIFIED, page["public"]["source"])
        # 被撤/驳回人签：机器代录形状一律 unverified；本人直签被撤则空 basis（照旧）。
        retracted, _src, _fail = SP.effective_retractions(self.pages, POLICY)
        reject_n = 0
        retracted_human_n = 0
        for page in self.pages:
            if page["kind"] != "signoff_human":
                continue
            decision = page["public"]["decision"]
            if decision == "reject":
                reject_n += 1
                self.assertEqual(page["public"].get("legacy_basis"),
                                 SP.LEGACY_BASIS_UNVERIFIED)
            elif page["page_id"] in retracted:
                retracted_human_n += 1
                if page["via"] == SP.LEGACY_AGENT_VIA:
                    self.assertEqual(page["public"].get("legacy_basis"),
                                     SP.LEGACY_BASIS_UNVERIFIED, page["public"]["source"])
                else:
                    self.assertEqual(page["public"].get("legacy_basis"), "")
        reject_rows = len(self._rows_of_kind("signoff_rejected"))
        self.assertEqual(reject_n, reject_rows)                 # 驳回页数＝账本驳回行数
        # 人签 unverified 合计＝驳回 ＋ 被撤代录人签 ＋ 名单外活人签（恒等，不写死 44）。
        agent_retracted_n = sum(
            1 for page in self.pages
            if page["kind"] == "signoff_human" and page["page_id"] in retracted
            and page["via"] == SP.LEGACY_AGENT_VIA)
        off_scope_live = sum(
            1 for page in self._agent_live_pages()
            if page["public"]["source"] not in scope["rows"])
        human_unverified = counts.get(
            ("signoff_human", SP.LEGACY_BASIS_UNVERIFIED, "moc"), 0)
        self.assertEqual(human_unverified,
                         reject_rows + agent_retracted_n + off_scope_live)
        self.assertEqual(off_scope_live, len(self._agent_live_pages()) - scope["count"])
        # 被撤人签页数＝账本里被撤的人签/驳回行数（现算，不写死 43）。
        expected_retracted_human = sum(
            1 for i, row in enumerate(self.rows)
            if i in self.retracted_rows
            and row.get("kind") in ("human_signed", "signoff_rejected"))
        self.assertEqual(retracted_human_n, expected_retracted_human)
        # 撤单页全部 unverified（行数现算）。
        retract_pages = [p for p in self.pages if p["kind"] == "signoff_retract"]
        self.assertEqual(len(retract_pages), len(self._rows_of_kind("signoff_retracted")))
        for page in retract_pages:
            self.assertEqual(page["public"].get("legacy_basis"), SP.LEGACY_BASIS_UNVERIFIED)
        # moc 直签空 basis（本人直签不论被撤否都是空 basis——账本里 signer=="moc" 的
        # human_signed 行数现算）。
        moc_rows = [row for _i, row in self._rows_of_kind("human_signed")
                    if row.get("signer") == "moc"]
        plain = counts.get(("signoff_human", "", "moc"), 0)
        self.assertEqual(plain, len(moc_rows))
        # 机器事件 by=signoff 无 basis；每 process 行一页。
        process = [p for p in self.pages if p["kind"] == "signoff_process"]
        self.assertEqual(len(process), sum(
            1 for row in self.rows if SP.OLD_KIND_MAP[row["kind"]]["kind"] == "signoff_process"))
        for page in process:
            self.assertEqual(page["by"], SP.MACHINE_BY)
            self.assertNotIn("legacy_basis", page["public"])

    def test_ledger_prefix_copy_invariants_hold(self):
        """合并兼容性钉子：把真实账本临时追加一行新 ZCode 人签后迁——

        - 新行必须是 legacy_unverified（**未来新行不许自动获得用户批准**）；
        - user_confirmed 仍恰＝名单条数（35，不多一行）；
        - 其余不变量（页数＝唯一行数、delegated 页数＝delegated 行数）跟着账本现算。
        这条同时兜住"合并到 269 行（主仓多一行 delegated）后不假红"：账本是同分支文件，
        断言全走现算，不依赖 260/268 这类快照数。
        """
        rows = _load_rows(REAL_LEDGER)
        last_prev = rows[-1].get("packet_hash")
        new_row = {"kind": "human_signed",
                   "policy": {"id": "signoff-policy", "version": "sp:fixture"},
                   "packet_hash": "ph:" + "f" * 16, "signer": "ZCode",
                   "reason": "夹具：账本未来新增的一条 ZCode 直签（未获用户批准）",
                   "prev": last_prev}
        ledger = self.tmp / "ledger-future.ndjson"
        _write_ledger(ledger, rows + [new_row])
        root = self.tmp / "pages-future"
        res = MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=True,
                         approval_scope_path=REAL_SCOPE)
        pages = [p for p in PageStore(root, policy=POLICY).iter_pages()
                 if p["kind"] in SP.PAGE_KINDS]
        self.assertEqual(res["verify_reds"], [])
        self.assertEqual(len(pages), len(rows) + 1)
        # 新行页：unverified，不是 user_confirmed。
        new_source = SP.legacy_line_digest(new_row)
        new_page = next(p for p in pages if p["public"]["source"] == new_source)
        self.assertEqual(new_page["public"].get("legacy_basis"), SP.LEGACY_BASIS_UNVERIFIED)
        self.assertEqual(new_page["via"], SP.LEGACY_AGENT_VIA)
        # user_confirmed 仍恰名单条数（新行没有自动获批）。
        confirmed = [p for p in pages
                     if p["public"].get("legacy_basis") == SP.LEGACY_BASIS_MARKER]
        self.assertEqual(len(confirmed), MS.load_approval_scope(REAL_SCOPE)["count"])
        # 页数恒等式：页数＝唯一行数。
        unique = {SP.legacy_line_digest(row) for row in rows + [new_row]}
        self.assertEqual(len(pages), len(unique))

    def test_missing_scope_file_refused(self):
        """名单件缺件 → 迁移 fail-closed 抛错（绝不静默退回按形状判）。"""
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=REAL_LEDGER, root=self.tmp / "pages-noscope",
                       policy=POLICY, verify=True,
                       approval_scope_path=self.tmp / "no-such-scope.toml")
        self.assertIn("批准范围名单缺件", str(ctx.exception))

    def test_broken_scope_file_refused(self):
        """名单件坏形（approved_count 与 rows 不符／坏指纹）→ 拒迁。"""
        bad_count = _write_scope(self.tmp / "scope-bad-count.toml",
                                 ["ev:" + "1" * 16], count=2)
        with self.assertRaises(PageLedgerError) as ctx:
            MS.migrate(ledger_path=REAL_LEDGER, root=self.tmp / "pages-badcount",
                       policy=POLICY, verify=True, approval_scope_path=bad_count)
        self.assertIn("approved_count", str(ctx.exception))
        bad_shape = self.tmp / "scope-bad-shape.toml"
        bad_shape.write_text(
            'schema = "%s"\napproved_at = "2026-12-03"\napproved_through_line = 260\n'
            'approved_basis = "%s"\napproved_count = 1\n'
            'rows = ["ev:notahex"]\n' % (MS.SCOPE_SCHEMA, SCOPE_BASIS),
            encoding="utf-8")
        with self.assertRaises(PageLedgerError) as ctx2:
            MS.migrate(ledger_path=REAL_LEDGER, root=self.tmp / "pages-badshape",
                       policy=POLICY, verify=True, approval_scope_path=bad_shape)
        self.assertIn("不合形", str(ctx2.exception))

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
        # 生效裁决数＝账本里未被撤的裁决行数（现算）：人签＋驳回＋代签。
        expected = sum(
            1 for i, row in enumerate(self.rows)
            if i not in self.retracted_rows
            and row["kind"] in ("human_signed", "signoff_rejected", "auto_signed",
                                "evidence_signed", "delegated_signed"))
        self.assertEqual(report["page_stats"]["decisions_effective"], expected)
        self.assertEqual(report["page_stats"]["retracts"], len(self.retracted_rows))

    def test_delegated_pages_resolve_real_mandate(self):
        """每条 delegated 页都能解析到账本里**已授予且窗口内**的授权状（计数现算）。"""
        mandates = _granted_mandates(REAL_MANDATES)
        delegated = [p for p in self.pages if p["kind"] == "signoff_delegated"]
        rows = self._rows_of_kind("delegated_signed")
        self.assertEqual(len(delegated), len(rows))            # 每行一页
        for page in delegated:
            mid = page["public"]["mandate_id"]
            self.assertIn(mid, mandates, f"授权状 {mid} 不在账本")
            mandate = mandates[mid]
            self.assertEqual(page["by"], "d")
            self.assertEqual(page.get("on_behalf_of"), mandate.get("principal"))
            # 窗口：迁移裁定日须落在授权状 [from, to] 内。
            self.assertLessEqual(mandate["from"], LEGACY_TS_DATE, mid)
            self.assertLessEqual(LEGACY_TS_DATE, mandate["to"], mid)
            # 用量不越上界：引用该授权状的代签行数 ≤ max_uses。
            uses = sum(1 for row in self.rows
                       if row.get("kind") == "delegated_signed"
                       and (row.get("mandate") or {}).get("id") == mid)
            self.assertLessEqual(uses, mandate["max_uses"], mid)


def _granted_mandates(path: Path) -> dict[str, dict]:
    """授权状账本 → mandate_id→授予事件（只认 event=granted；字段齐全才入）。"""
    out: dict[str, dict] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("event") != "granted" or not isinstance(row.get("mandate_id"), str):
            continue
        if not all(isinstance(row.get(k), str) for k in ("from", "to")):
            continue
        if not isinstance(row.get("max_uses"), int):
            continue
        out.setdefault(row["mandate_id"], row)
    return out


def _load_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]



if __name__ == "__main__":
    unittest.main()
