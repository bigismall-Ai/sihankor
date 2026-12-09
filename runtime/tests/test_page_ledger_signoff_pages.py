#!/usr/bin/env python3
"""签收页考题面（test_page_ledger_signoff_pages）——波三 E 席验收口径（verifier／双写／读分流）。

覆盖（spec-page-ledger-v2.md §8；任务单 E 五项）：
  一、公式钉死：行指纹/指纹公式与旧面逐行对表（行数由账本现算，legacy_line_digest ==
      signoff.event_digest；sha16 公式同源）；
  二、映射表：十种旧事件→六 kind 页草稿一比一（含 drift_attributed→signoff_process；
      retract 带 attests/refs/target；
      坏 kind/坏 packet_hash/retract 缺 target 拒）；
  三、撤单生效集：撤后重签合法（绿）；四负例逐型红（指空／撤撤单／重复撤／对不上）；
  四、一包一决：生效集内同包双决跨 kind 红；被撤页退出后同包重签绿；
  五、页 verifier：页模型红（篡改 page_id 重算不符）；改 live 行 signer/reason 必红
      （来源行解析——旧面盲区，页面对齐补位）；legacy_basis 配对规则；包仓/授权状
      解析（指空红、在场绿）；批准范围解析（MARKER 页须在名单内——单向安全校验）；
      行面（prev 链断／auto 体重算不符／行级双签红）；
  六、影子同形矩阵：旧 check 与页 verifier 对同一批夹具同判（旧红则页红；
      P4「改人签行 reason」页面更严——旧面盲区正是本迁移要补的洞）；
  七、双写/读分流：旗缺省 off 旧路径零变化；旗 on 落行即发页（撤单页 attests 指向
      实时页）；读分流一包一决闸两面取并（拒绝闸从宽）；GRA-14 旧 check 不受旗影响。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py SIH_LEDGER_DB=/tmp/v2e-old.sqlite python3.12 -m unittest \
      tests.test_page_ledger_signoff_pages
坏料全住 tempfile；旗用环境字典注入或 setUp/tearDown 换境；不写 ~/.sih、不碰生产库。

授权链：用户裁定 2026-12-03「只脱敏，不锁」＋35 行批准回填 → 2026-12-04 回炉（批准
范围改点名名单制 core/law/signoff-approval-scope.toml）→ experiments/rigs/spec-page-ledger-v2.md §8
→ py/page_ledger/signoff_pages.py ＋ py/signoff.py 五之二节 → 本件。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import signoff as S  # noqa: E402
from page_ledger import migrate_signoffs as MS  # noqa: E402
from page_ledger import signoff_pages as SP  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = load_policy()
SIGNOFF_POL = S.load_policy()
POLICY_META = {"id": SIGNOFF_POL["policy"]["id"], "version": SIGNOFF_POL["_version"]}
TS = "2026-12-03T00:00:00Z"

# 会话覆盖载荷（与总台正门同形状：带票的 JSON）——旧四枚模式旗已作废（R97.1／R97.2）。
def _session(read_mode: str | None = None, write_mode: str | None = None) -> str:
    payload = {"ticket": "test-session", "by": "test", "at": "2026-12-08T00:00:00Z"}
    if read_mode is not None:
        payload["read_mode"] = read_mode
    if write_mode is not None:
        payload["write_mode"] = write_mode
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


_SESSION_DUAL_WRITE = _session(write_mode="dual_write")
_SESSION_READ_PAGES = _session(read_mode="page_ledger")
_SESSION_LEGACY_ONLY = _session()
# 显式 legacy 载荷（R98.7 生产值笔后，空载荷＝落法源值＝页-only——钉 legacy 必须写全两键）。
_SESSION_LEGACY_EXPLICIT = _session(read_mode="legacy", write_mode="legacy_only")
_SESSION_DUAL_WRITE_READ = _session(read_mode="page_ledger", write_mode="dual_write")
BATCH = "batch:signoff-test"
REAL_LEDGER = PATHS.get("signoffs")

_DIGEST_KEYS = ("identities_digest", "closure_digest", "dedup_digest", "lint_digest",
                "rt_digest", "neighbors_digest")


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _sha16(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _write_ledger(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(_canon(r) + "\n" for r in rows), encoding="utf-8")


def _auto_event(prev: str, *, packet_hash: str | None = None) -> dict:
    body = {"policy": dict(POLICY_META),
            "tier": "D0", "disposition": "auto",
            "basis": {"facts": 1, "identities_stable": 1,
                      **{k: "d" + "0" * 15 for k in _DIGEST_KEYS}},
            "changes": [{"fact_id": "T-1", "kinds": ["gloss"]}]}
    return {"kind": "auto_signed", "policy": body["policy"], "tier": "D0",
            "disposition": "auto", "basis": body["basis"], "changes": body["changes"],
            "prev": prev,
            "packet_hash": packet_hash or ("ph:" + _sha16(_canon(body)))}


def _human_event(prev: str, packet_hash: str, signer: str = "moc",
                 reason: str = "人签理由") -> dict:
    return {"kind": "human_signed", "policy": dict(POLICY_META),
            "packet_hash": packet_hash, "signer": signer, "reason": reason, "prev": prev}


def _retract_event(prev: str, target_digest: str, target_kind: str,
                   packet_hash: str, signer: str = "moc") -> dict:
    return {"kind": "signoff_retracted", "policy": dict(POLICY_META),
            "packet_hash": packet_hash, "target": {"digest": target_digest,
                                                   "kind": target_kind},
            "signer": signer, "reason": "误签撤单", "prev": prev}


_MACHINE_OLD_KINDS = ("neighbor_escalated", "signoff_blocked_neighbor",
                      "neighbor_disposition", "auto_signed", "evidence_signed",
                      "drift_attributed")


def _draft(row: dict, **kw) -> dict:
    """旧行 → 页草稿（测试快捷形；机器事件 by=signoff，其余 moc 直签形）。"""
    kw.setdefault("by", SP.MACHINE_BY if row.get("kind") in _MACHINE_OLD_KINDS else "moc")
    kw.setdefault("via", SP.VIA_SIGNOFF)
    kw.setdefault("ts", TS)
    kw.setdefault("batch_id", BATCH)
    return SP.event_to_page_draft(row=row, source=SP.legacy_line_digest(row), **kw)


def _emit_page(root: Path, row: dict, **kw) -> dict:
    origin = kw.pop("origin", "live")
    if not (Path(root) / "pages").exists() or not any((Path(root) / "pages").iterdir()):
        _seed_genesis(Path(root))                   # 空根先种锚（对齐 migrate 行为）
    return MS.emit_signoff_page(root=root, draft=_draft(row, **kw), policy=POLICY,
                                origin=origin)


LEGACY_AGENT_VIA_TAG = "实时机器代签 fail-closed 拒写"


def _seed_genesis(root: Path) -> dict:
    """空页根先种 genesis（签收页发射要求账非空——生产路径由 v1 migrate 先建锚）。"""
    from page_ledger import writer
    ar = "ar:" + "0" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        payload={"archive_root": ar, "archive_page_count": 0,
                 "ledger_version": "page-v1", "created_at": TS},
        parents=[], refs=[f"archive:{ar}"], by="moc", via="signoff-pages-test",
        batch_id="batch:control", ts=TS, policy=POLICY)


class FormulaParityTest(unittest.TestCase):
    """一：行指纹公式与旧面逐行对表（行数随真账走；公式漂移即红）。

    行数随真账走（不钉死历史值）：账本每长一行这里就跟着走，只钉「读取行数＝真账
    现算行数」与「公式同源」；260/268/279 都只是历史快照，不作判据。
    """

    def test_legacy_line_digest_matches_old_face_on_real_ledger(self):
        events, bad = S.load_events(REAL_LEDGER)
        self.assertEqual(bad, [])
        real_rows = [line for line in REAL_LEDGER.read_text(encoding="utf-8").splitlines()
                     if line.strip()]
        self.assertEqual(len(events), len(real_rows))
        self.assertGreaterEqual(len(events), 260)
        for i, ev in enumerate(events):
            if i % 7 == 0 or i == len(events) - 1:   # 抽七分之一＋末行全查（全量对表在迁移测试的真账面）
                with self.subTest(line=i):
                    self.assertEqual(SP.legacy_line_digest(ev), S.event_digest(ev))

    def test_reason_fingerprint_shape(self):
        self.assertEqual(SP.reason_fingerprint("理由"), "rf:" + _sha16("理由"))
        self.assertEqual(SP.reason_fingerprint("理由"), SP.reason_fingerprint("理由"))
        self.assertNotEqual(SP.reason_fingerprint("理由"), SP.reason_fingerprint("别的理由"))


class MappingTableTest(unittest.TestCase):
    """二：十种旧事件 → 六 kind 一比一映射。"""

    def test_human_sign_and_reject(self):
        for kind, decision in (("human_signed", "sign"), ("signoff_rejected", "reject")):
            row = _human_event("0" * 16, "ph:" + "1" * 16)
            row["kind"] = kind
            row["reason"] = "驳包理由" if kind == "signoff_rejected" else "人签理由"
            draft = _draft(row)
            self.assertEqual(draft["kind"], "signoff_human")
            self.assertEqual(draft["semantic_key"], {"packet_hash": "ph:" + "1" * 16,
                                                     "slot": "decision"})
            self.assertEqual(draft["decision"]["decision"], decision)
            self.assertEqual(draft["decision"]["reason_ref"],
                             SP.reason_fingerprint(row["reason"]))
            self.assertEqual(set(draft["payload"]), {
                "packet_hash", "slot", "decision", "reason_ref", "legacy_basis", "source"})

    def test_auto_evidence_delegated_process_retract(self):
        auto = _auto_event("0" * 16)
        d = _draft(auto)
        self.assertEqual(d["kind"], "signoff_auto")
        self.assertEqual(d["decision"], {"verdict": "sign"})
        self.assertEqual(d["payload"]["tier"], "D0")
        self.assertNotIn("reason_ref", d["payload"])
        d = _draft(self._delegated_row())
        self.assertEqual(d["kind"], "signoff_delegated")
        self.assertEqual(d["decision"]["mandate_id"], "m:" + "a" * 16)
        for old_kind, process in (("signoff_blocked_neighbor", "blocked_neighbor"),
                                  ("neighbor_escalated", "escalated"),
                                  ("neighbor_disposition", "disposition"),
                                  ("drift_attributed", "drift")):
            row = {"kind": old_kind, "packet_hash": "ph:" + "9" * 16,
                   "signer": "signoff-check" if old_kind == "drift_attributed" else "ZCode",
                   "reason": "过程", "prev": "0" * 16, "neighbors": []}
            d = _draft(row)
            self.assertEqual(d["kind"], "signoff_process")
            self.assertEqual(d["decision"]["process"], process)
            self.assertEqual(d["semantic_key"]["slot"], "process")
        target_pg = "pg:" + "b" * 64
        row = _retract_event("0" * 16, "ev:" + "c" * 16, "human_signed", "ph:" + "1" * 16)
        d = _draft(row, target_page_id=target_pg)
        self.assertEqual(d["kind"], "signoff_retract")
        self.assertEqual(d["payload"]["target"], target_pg)
        self.assertEqual(d["decision"], {"target": target_pg,
                                         "reason_ref": SP.reason_fingerprint("误签撤单"),
                                         "legacy_basis": ""})
        self.assertEqual(d["attests"], target_pg)
        self.assertIn(f"page:{target_pg}", d["refs"])

    def _delegated_row(self) -> dict:
        return {"kind": "delegated_signed",
                "policy": {"id": "signoff-policy", "version": "sp:fixture"},
                "tier": "E1", "disposition": "evidence",
                "basis": {"facts": 1, "identities_stable": 1},
                "changes": [{"fact_id": "T", "kinds": ["expression"]}],
                "evidence": {"digest": "ed:" + "e" * 16},
                "mandate": {"id": "m:" + "a" * 16}, "actor": "d",
                "reason": "代签", "prev": "0" * 16, "packet_hash": "ph:" + "3" * 16}

    def test_bad_shapes_refused(self):
        with self.assertRaises(PageLedgerError):
            _draft({"kind": "signoff_event", "packet_hash": "ph:" + "1" * 16})
        with self.assertRaises(PageLedgerError):
            _draft(_human_event("0" * 16, "PK-BAD"))
        with self.assertRaises(PageLedgerError):
            _draft(_retract_event("0" * 16, "ev:" + "c" * 16, "human_signed",
                                  "ph:" + "1" * 16))  # retract 缺 target_page_id
        with self.assertRaises(PageLedgerError):
            SP.event_to_page_draft(row=_human_event("0" * 16, "ph:" + "1" * 16),
                                   source="BAD", by="moc", via="signoff", ts=TS,
                                   batch_id=BATCH)


def _d1_packet(pol: dict) -> dict:
    """造一个能过四查的最小 D1 签核包（四查全部按旧面公式重算）。"""
    identity_table = [["T-1", "a", "a"]]
    basis = {
        "facts": 1,
        "identities_stable": 1,                       # 与身份对比表一致（一行恒等）
        "identities_digest": "idx:" + _sha16(_canon(identity_table)),
        "closure_digest": "cl:" + _sha16(_canon([])),
        "dedup_digest": "dd:" + _sha16(_canon([])),
        "lint_digest": "gl:" + _sha16(_canon([])),
        "rt_digest": "rt:" + _sha16(_canon({})),
        "neighbors_digest": "nb:" + _sha16(_canon({"sim": None})),
    }
    changes = [{"fact_id": "T-1", "kinds": ["gloss"]}]
    body = {"policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
            "tier": "D1", "disposition": "packet", "basis": basis, "changes": changes}
    packet = {
        "policy": body["policy"], "tier": "D1", "tier_name": "方向类（测试包）",
        "disposition": "packet", "basis": basis, "changes": changes,
        "change_detail": [], "identity_table": identity_table, "signals": {},
        "blast_closure": [], "dedup_scan": [], "gloss_lint": [],
        "rt_four_check": {}, "neighbors": {"sim": None},
        "packet_hash": "ph:" + _sha16(_canon(body)),
    }
    packet["content_hash"] = "pp:" + _sha16(_canon(
        {k: v for k, v in packet.items() if k != "content_hash"}))
    return packet


class RetractEffectiveSetTest(unittest.TestCase):
    """三、四：撤单生效集与一包一决（撤后重签绿／四负例红／跨 kind 双决红）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v2e-sp-"))
        self.addCleanup(self._cleanup)
        self.root = self.tmp / "pages"
        _seed_genesis(self.root)
        self.ph = "ph:" + "1" * 16
        self.sign_row = _human_event("0" * 16, self.ph)
        self.sign_page = _emit_page(self.root, self.sign_row, origin="legacy")
        self.sign_digest = SP.legacy_line_digest(self.sign_row)

    def _cleanup(self):
        for child in sorted(self.tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        self.tmp.rmdir()

    def _pages(self) -> list[dict]:
        return list(PageStore(self.root, policy=POLICY).iter_pages())

    def test_retract_then_resign_green(self):
        """生效撤单 → 同包重签合法：生效集只余新签，verifier 绿。"""
        _emit_page(self.root, _retract_event("0" * 16, self.sign_digest,
                                             "human_signed", self.ph),
                   target_page_id=self.sign_page["page_id"])
        resign = _human_event("0" * 16, self.ph, reason="撤后重签")
        _emit_page(self.root, resign)
        pages = self._pages()
        retracted, source, failed = SP.effective_retractions(pages, POLICY)
        self.assertEqual(failed, {})
        self.assertEqual(len(retracted), 1)
        self.assertIn(self.sign_page["page_id"], retracted)
        reds, stats = SP.verify_signoff_pages(pages, policy=POLICY)
        self.assertEqual(reds, [])
        self.assertEqual(stats["retracts"], 1)
        decisions, _f = SP.effective_decisions(pages, POLICY)
        self.assertEqual(len(decisions[self.ph]), 1)         # 只余重签页

    def test_four_retract_negatives_red(self):
        """撤单四负例逐型红：指空／撤撤单／重复撤／对不上。"""
        # 一、指空：target 页不在账。
        _emit_page(self.root, _retract_event("0" * 16, "ev:" + "f" * 16,
                                             "human_signed", self.ph),
                   target_page_id="pg:" + "d" * 64)
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY)
        self.assertTrue(any("指空" in r for r in reds), reds)
        # 二、撤撤单：先造有效撤单，再撤该撤单页。
        root2 = self.tmp / "pages2"
        sign_in_root2 = _emit_page(root2, self.sign_row, origin="legacy")
        retract_page = _emit_page(root2, _retract_event(
            "0" * 16, self.sign_digest, "human_signed", self.ph),
            target_page_id=sign_in_root2["page_id"])
        _emit_page(root2, _retract_event(
            "0" * 16, SP.legacy_line_digest(_retract_event(
                "0" * 16, self.sign_digest, "human_signed", self.ph)),
            "signoff_retracted", self.ph),
            target_page_id=retract_page["page_id"])
        pages2 = list(PageStore(root2, policy=POLICY).iter_pages())
        reds2, _ = SP.verify_signoff_pages(pages2, policy=POLICY)
        self.assertTrue(any("撤单不可撤" in r for r in reds2), reds2)
        self.assertEqual(retract_page["kind"], "signoff_retract")
        # 三、重复撤：两张撤单指向同一被撤页（撤因不同故两页不同）。
        root3 = self.tmp / "pages3"
        sign3 = _emit_page(root3, self.sign_row, origin="legacy")
        _emit_page(root3, _retract_event("0" * 16, self.sign_digest,
                                         "human_signed", self.ph),
                   target_page_id=sign3["page_id"])
        second = _retract_event("0" * 16, self.sign_digest, "human_signed", self.ph)
        second["reason"] = "第二次撤（重复撤负例）"
        _emit_page(root3, second, target_page_id=sign3["page_id"])
        reds3, _ = SP.verify_signoff_pages(
            list(PageStore(root3, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertTrue(any("重复撤" in r for r in reds3), reds3)
        # 四、对不上：撤单 packet_hash 与被撤页不一致。
        root4 = self.tmp / "pages4"
        sign4 = _emit_page(root4, self.sign_row, origin="legacy")
        _emit_page(root4, _retract_event("0" * 16, self.sign_digest,
                                         "human_signed", "ph:" + "9" * 16),
                   target_page_id=sign4["page_id"])
        reds4, _ = SP.verify_signoff_pages(
            list(PageStore(root4, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertTrue(any("引用对不上" in r for r in reds4), reds4)

    def test_one_packet_two_decisions_red_across_kinds(self):
        """一包二决跨裁决 kind 红（human＋auto 同包）；被撤页退出后绿。"""
        auto_row = _auto_event("0" * 16, packet_hash=self.ph)   # auto 复用同包（构造面）
        _emit_page(self.root, auto_row)
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY)
        self.assertTrue(any("一包二决" in r for r in reds), reds)
        # 同包重签：human 签被撤后仅剩 auto——一包一决恢复绿。
        root2 = self.tmp / "pages-x"
        sign_x = _emit_page(root2, self.sign_row, origin="legacy")
        _emit_page(root2, _retract_event("0" * 16, self.sign_digest, "human_signed", self.ph),
                   target_page_id=sign_x["page_id"])
        _emit_page(root2, auto_row)
        reds2, _ = SP.verify_signoff_pages(
            list(PageStore(root2, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertEqual([r for r in reds2 if "一包二决" in r], [])
        # 过程页不进判重面：同包 escalated＋human 并存绿。
        root3 = self.tmp / "pages-y"
        _emit_page(root3, self.sign_row, origin="legacy")
        _emit_page(root3, {"kind": "neighbor_escalated", "packet_hash": self.ph,
                           "signer": "ZCode", "reason": "转人裁", "prev": "0" * 16,
                           "neighbors": []})
        reds3, _ = SP.verify_signoff_pages(
            list(PageStore(root3, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertEqual([r for r in reds3 if "一包二决" in r], [])


class VerifierRedsTest(unittest.TestCase):
    """五：页 verifier 的红面（页模型／来源行解析／legacy_basis 配对／包仓解析）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v2e-red-"))
        self.addCleanup(self._cleanup)
        self.root = self.tmp / "pages"
        self.ledger = self.tmp / "signoffs.ndjson"
        self.ph = "ph:" + "1" * 16
        self.row = _human_event("0" * 16, self.ph)
        _write_ledger(self.ledger, [self.row])
        _seed_genesis(self.root)
        self.page = _emit_page(self.root, self.row, origin="legacy")
        archive_dir = self.root / MS.ARCHIVE_DIRNAME
        archive_dir.mkdir(parents=True, exist_ok=True)
        _write_ledger(archive_dir / MS.ARCHIVE_FILENAME, [self.row])  # 冻结档案（对齐 migrate）

    def _cleanup(self):
        for child in sorted(self.tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        self.tmp.rmdir()

    def _pages(self) -> list[dict]:
        return list(PageStore(self.root, policy=POLICY).iter_pages())

    def _verify(self, *, archive=True) -> list[str]:
        archive_path = (self.root / MS.ARCHIVE_DIRNAME / MS.ARCHIVE_FILENAME
                        if archive else None)
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY,
                                          ledger_path=self.ledger,
                                          archive_path=archive_path)
        return reds

    def test_green_baseline(self):
        self.assertEqual(self._verify(), [])

    def test_tamper_page_field_red(self):
        """改页内 reason_ref → page_id 重算不符（内容寻址必红）。"""
        page = self._pages()[0]
        page["public"]["reason_ref"] = "rf:" + "0" * 16
        reds, _ = SP.verify_signoff_pages([page], policy=POLICY)
        self.assertTrue(any("不过页模型" in r for r in reds), reds)

    def test_tamper_live_row_signer_or_reason_red(self):
        """改 live 行 signer／reason → 行指纹变，页 source 对不上必红（旧面盲区补位）。"""
        for mutate in (lambda r: r.update(signer="ZCode"),
                       lambda r: r.update(reason="被改过的理由")):
            with self.subTest(field=mutate):
                tampered = dict(self.row)
                mutate(tampered)
                bad_ledger = self.tmp / "tampered.ndjson"
                _write_ledger(bad_ledger, [tampered])
                reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY,
                                                  ledger_path=bad_ledger)
                self.assertTrue(any("找不到" in r for r in reds), reds)

    def test_legacy_basis_pairing_rules(self):
        """via=ZCode 的 legacy 页必须带回填依据；live 页带依据即红。"""
        alias_row = _human_event("0" * 16, "ph:" + "2" * 16,
                                 signer="moc（用户批准，ZCode 编排代录）")
        _emit_page(self.root, alias_row, via=SP.LEGACY_AGENT_VIA, origin="legacy",
                   legacy_basis=SP.LEGACY_BASIS_MARKER)
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY)
        self.assertEqual([r for r in reds if "legacy_basis" in r], [])  # 带依据＝合形
        # 缺依据即红。
        root2 = self.tmp / "pages2"
        _emit_page(root2, alias_row, via=SP.LEGACY_AGENT_VIA, origin="legacy",
                   legacy_basis="")
        reds2, _ = SP.verify_signoff_pages(
            list(PageStore(root2, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertTrue(any("缺回填依据" in r for r in reds2), reds2)
        # live 页带依据即红。
        root3 = self.tmp / "pages3"
        _emit_page(root3, self.row, legacy_basis=SP.LEGACY_BASIS_MARKER)
        reds3, _ = SP.verify_signoff_pages(
            list(PageStore(root3, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertTrue(any("回填依据只许 legacy" in r for r in reds3), reds3)

    def test_rework_basis_rules(self):
        """回炉口径：live 机器代签 via=ZCode 即红；撤单页 MARKER 红／UNVERIFIED 绿；
        机器事件 by 必须为 signoff。"""
        # live human 经 ZCode 通道 → 红（实时机器代签 fail-closed，页账不该出现）。
        root_a = self.tmp / "pages-live-zcode"
        _seed_genesis(root_a)
        _emit_page(root_a, _human_event("0" * 16, "ph:" + "5" * 16, signer="ZCode"),
                   via=SP.LEGACY_AGENT_VIA)
        reds_a, _ = SP.verify_signoff_pages(
            list(PageStore(root_a, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertTrue(any(LEGACY_AGENT_VIA_TAG in r for r in reds_a), reds_a)
        # 撤单页：MARKER 红（撤单不在批准范围）；UNVERIFIED 绿。
        ph = "ph:" + "6" * 16
        sign_row = _human_event("0" * 16, ph)
        source = SP.legacy_line_digest(sign_row)
        target_pg = "pg:" + "c" * 64
        retract_row = {"kind": "signoff_retracted", "policy": dict(POLICY_META),
                       "packet_hash": ph, "target": {"digest": source,
                                                     "kind": "human_signed"},
                       "signer": "ZCode", "reason": "误签撤单", "prev": "0" * 16}
        root_b = self.tmp / "pages-retract-marker"
        _seed_genesis(root_b)
        _emit_page(root_b, retract_row, via=SP.LEGACY_AGENT_VIA, origin="legacy",
                   target_page_id=target_pg, legacy_basis=SP.LEGACY_BASIS_MARKER)
        reds_b, _ = SP.verify_signoff_pages(
            list(PageStore(root_b, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertTrue(any("撤单不在 user_confirmed 批准范围" in r for r in reds_b), reds_b)
        root_c = self.tmp / "pages-retract-unverified"
        _seed_genesis(root_c)
        _emit_page(root_c, retract_row, via=SP.LEGACY_AGENT_VIA, origin="legacy",
                   target_page_id=target_pg, legacy_basis=SP.LEGACY_BASIS_UNVERIFIED)
        reds_c, _ = SP.verify_signoff_pages(
            list(PageStore(root_c, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertEqual([r for r in reds_c if "legacy_basis" in r], [])
        # 机器事件 by=moc → 红（必须 by=signoff）。
        esc_row = {"kind": "neighbor_escalated", "packet_hash": ph, "signer": "ZCode",
                   "reason": "转人裁", "prev": "0" * 16, "neighbors": []}
        root_d = self.tmp / "pages-proc-moc"
        _seed_genesis(root_d)
        _emit_page(root_d, esc_row, by="moc", via=SP.LEGACY_AGENT_VIA)
        reds_d, _ = SP.verify_signoff_pages(
            list(PageStore(root_d, policy=POLICY).iter_pages()), policy=POLICY)
        self.assertTrue(any("不记到人名下" in r for r in reds_d), reds_d)

    def test_approval_scope_bijection(self):
        """批准范围双向校验：MARKER 页须在名单内／名单内每条须对上 MARKER 页。"""
        row = _human_event("0" * 16, "ph:" + "7" * 16, signer="ZCode")
        digest = SP.legacy_line_digest(row)
        root = self.tmp / "pages-scope"
        _seed_genesis(root)
        _emit_page(root, row, via=SP.LEGACY_AGENT_VIA, origin="legacy",
                   legacy_basis=SP.LEGACY_BASIS_MARKER)
        pages = list(PageStore(root, policy=POLICY).iter_pages())
        # 名单含该行 → 绿。
        ok_scope = {"rows": frozenset({digest})}
        reds_ok, _ = SP.verify_signoff_pages(pages, policy=POLICY,
                                             approval_scope=ok_scope)
        self.assertEqual([r for r in reds_ok if "批准名单" in r], [])
        # 名单不含该行 → 红（没批过的被算成批过的）。
        empty_scope = {"rows": frozenset()}
        reds_bad, _ = SP.verify_signoff_pages(pages, policy=POLICY,
                                              approval_scope=empty_scope)
        self.assertTrue(any("不在批准名单内" in r for r in reds_bad), reds_bad)
        # 多名单一条不红（本 verifier 只做单向安全校验；完整性由迁移面集合相等断言）。
        extra_scope = {"rows": frozenset({digest, "ev:" + "1" * 16})}
        reds_extra, _ = SP.verify_signoff_pages(pages, policy=POLICY,
                                                approval_scope=extra_scope)
        self.assertEqual([r for r in reds_extra if "批准名单" in r], [])

    def test_packet_and_mandate_resolution(self):
        """包仓/授权状解析：包在场绿；指空红；mandate 不在账红。"""
        store_dir = self.tmp / "packets"
        store_dir.mkdir()
        (store_dir / "p.json").write_text(json.dumps({"packet_hash": self.ph}),
                                          encoding="utf-8")
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY,
                                          packet_dirs=(store_dir,))
        self.assertEqual([r for r in reds if "指空" in r], [])
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY,
                                          packet_dirs=(self.tmp / "empty",))
        self.assertTrue(any("指空" in r for r in reds), reds)
        # delegated 页 mandate 解析。
        del_row = {"kind": "delegated_signed",
                   "policy": {"id": "x", "version": "sp:y"}, "tier": "E1",
                   "disposition": "evidence", "basis": {"facts": 1, "identities_stable": 1},
                   "changes": [], "evidence": {"digest": "ed:" + "e" * 16},
                   "mandate": {"id": "m:" + "a" * 16}, "actor": "d", "reason": "代签",
                   "prev": "0" * 16, "packet_hash": "ph:" + "3" * 16}
        _emit_page(self.root, del_row, by="d", via="d", on_behalf_of="moc")
        mandates = self.tmp / "mandates.ndjson"
        mandates.write_text(json.dumps({"mandate_id": "m:" + "a" * 16,
                                        "event": "granted"}) + "\n", encoding="utf-8")
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY,
                                          mandate_ledger=mandates)
        self.assertEqual([r for r in reds if "授权状" in r], [])
        reds, _ = SP.verify_signoff_pages(self._pages(), policy=POLICY,
                                          mandate_ledger=self.tmp / "empty.ndjson")
        self.assertTrue(any("授权状" in r for r in reds), reds)

    def test_row_face_reds(self):
        """行面：prev 链断／auto 体重算不符／行级双签红（与旧 check 同判）。"""
        good = [_auto_event("0" * 16),
                _human_event(_auto_event("0" * 16)["packet_hash"], self.ph)]
        self.assertEqual(SP.verify_rows(good), [])
        broken = good[:]
        broken[1] = dict(broken[1], prev="ph:" + "0" * 16)
        self.assertTrue(any("prev 链断" in r for r in SP.verify_rows(broken)))
        tampered = [_auto_event("0" * 16)]
        tampered[0] = dict(tampered[0], basis=dict(tampered[0]["basis"], facts=999))
        self.assertTrue(any("重算不符" in r for r in SP.verify_rows(tampered)))
        double = [_human_event("0" * 16, self.ph),
                  _human_event(self.ph, self.ph)]
        self.assertTrue(any("同包双签" in r for r in SP.verify_rows(double)))

    def test_drift_rows_face_and_process_pages(self):
        """drift 行行面绿：kind 在册；同 packet_hash 两行是过程事件不算同包双签；
        过程页（process=drift）过 verifier 且不进裁决计数。"""
        ph = "ph:" + "7" * 16

        def drift(prev: str, fact: str, reason: str) -> dict:
            return {"kind": "drift_attributed", "policy": dict(POLICY_META),
                    "packet_hash": ph, "signer": SP.CHECKER_SIGNER, "reason": reason,
                    "drift": {"fact_id": fact, "from": "si:" + "a" * 16,
                              "to": "si:" + "b" * 16,
                              "chain": [{"fact_id": fact, "packet_hash": ph}]},
                    "prev": prev}

        rows = [drift("0" * 16, "CTX-18", "归因甲"), drift(ph, "CTX-20", "归因乙")]
        self.assertEqual(SP.verify_rows(rows), [])           # 过程事件同包多行＝合法
        root_d = self.tmp / "pages-drift"
        _seed_genesis(root_d)
        for row in rows:
            _emit_page(root_d, row, origin="legacy")
        pages = list(PageStore(root_d, policy=POLICY).iter_pages())
        reds, stats = SP.verify_signoff_pages(pages, policy=POLICY)
        self.assertEqual(reds, [])
        self.assertEqual(stats["decisions_effective"], 0)    # 过程页不进裁决计数
        self.assertEqual(len([p for p in pages if p["kind"] == "signoff_process"]), 2)


class ShadowParityTest(unittest.TestCase):
    """六：影子同形矩阵——旧 check 与页 verifier 对同一批夹具同判。

    同判口径：旧面红 ⇒ 页面红（不丢红）；P4（改人签行 reason）页面更严——
    旧面盲区正是本迁移要补的洞（plan §1 发现五），如实记为「页面更严」非失配。
    夹具带 human 行时配真 D1 包（过旧面四查与包仓指空面——packet_dir 注入临时仓）。
    """

    PACKET_PH = _d1_packet(S.load_policy())["packet_hash"]

    def _parity(self, rows: list[dict]) -> tuple[bool, bool]:
        """返回（旧面绿，页面绿）。旧面跑完整 check（包/资产/授权状面注入临时或真仓）。"""
        tmp = Path(tempfile.mkdtemp(prefix="v2e-parity-"))
        self.addCleanup(self._rm(tmp))
        ledger = tmp / "signoffs.ndjson"
        _write_ledger(ledger, rows)
        packet_dir = tmp / "packets"
        needs_packet = any(r.get("kind") in S.HUMAN_KINDS or r.get("kind") in S.PROCESS_KINDS
                           or r.get("kind") == S.VOLUNTARY_KIND or r.get("kind") == "signoff_retracted"
                           for r in rows)
        if needs_packet:
            packet_dir.mkdir()
            (packet_dir / f"{self.PACKET_PH}.json").write_text(
                json.dumps(_d1_packet(S.load_policy()), ensure_ascii=False,
                           sort_keys=True, indent=2) + "\n", encoding="utf-8")
        problems, _stats = S.check(ledger_path=ledger, packet_dir=packet_dir,
                                   mandate_ledger=tmp / "mandates.ndjson",
                                   evidence_packet_dir=tmp / "evp")
        old_green = not problems
        root = tmp / "pages"
        # 夹具账里没有要批准的行：名单给空表（判据件缺件即拒，故必须显式给）。
        scope = tmp / "approval-scope.toml"
        scope.write_text(
            'schema = "%s"\napproved_at = "2026-12-03"\napproved_through_line = %d\n'
            'approved_basis = "%s"\napproved_count = 0\nrows = []\n'
            % (MS.SCOPE_SCHEMA, max(len(rows), 1), SP.LEGACY_BASIS_MARKER),
            encoding="utf-8")
        try:
            MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=True,
                       approval_scope_path=scope)
            page_green = True
        except PageLedgerError:
            page_green = False
        return old_green, page_green

    def _rm(self, tmp: Path):
        def _clean():
            for child in sorted(tmp.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink()
                elif child.is_dir():
                    child.rmdir()
            tmp.rmdir()
        return _clean

    def test_green_parity(self):
        """P1 清白账（auto 链）：两面同绿。"""
        first = _auto_event("0" * 16)
        second = _auto_event(first["packet_hash"])
        second["changes"] = [{"fact_id": "T-2", "kinds": ["gloss"]}]
        second["basis"] = dict(second["basis"], facts=2)
        body = {k: second[k] for k in ("policy", "tier", "disposition", "basis", "changes")}
        second["packet_hash"] = "ph:" + _sha16(_canon(body))
        rows = [first, second]
        old_green, page_green = self._parity(rows)
        self.assertTrue(old_green)
        self.assertTrue(page_green)

    def test_tampered_auto_body_parity_red(self):
        """P5 auto 事件体被改：旧面红（重算不符），页面红（行面重算）——同判。"""
        ev = _auto_event("0" * 16)
        ev["basis"] = dict(ev["basis"], facts=999)      # 改体不改哈希
        old_green, page_green = self._parity([ev])
        self.assertFalse(old_green)
        self.assertFalse(page_green)

    def test_prev_break_parity_red(self):
        """P6 prev 链断：旧面红，页面红（行面链判）——同判。"""
        rows = [_auto_event("0" * 16),
                _auto_event("ph:" + "0" * 16)]          # 第二行 prev 对不上
        old_green, page_green = self._parity(rows)
        self.assertFalse(old_green)
        self.assertFalse(page_green)

    def test_double_decision_parity_red(self):
        """P3 同包双签：旧面红（一包一决），页面红（行面＋页面）——同判。"""
        ph = self.PACKET_PH
        rows = [_human_event("0" * 16, ph),
                _human_event(ph, ph)]
        old_green, page_green = self._parity(rows)
        self.assertFalse(old_green)
        self.assertFalse(page_green)

    def test_bogus_retract_parity_red(self):
        """P2 撤单指空：旧面红，页面红（迁移自验拒）——同判。"""
        ph = self.PACKET_PH
        ev = _human_event("0" * 16, ph)
        rows = [ev, _retract_event(ph, "ev:" + "0" * 16, "human_signed", ph)]
        old_green, page_green = self._parity(rows)
        self.assertFalse(old_green)
        self.assertFalse(page_green)

    def test_page_stricter_on_human_row_edit(self):
        """P4 改人签行 reason：旧面绿（盲区），页面红（来源解析）——页面更严，如实记。"""
        ev = _human_event("0" * 16, self.PACKET_PH)
        old_green, page_green = self._parity([ev])
        self.assertTrue(old_green)
        self.assertTrue(page_green)
        # 改行后：旧面仍绿（活人签行可改不红＝plan §1 发现五），页面必红。
        tmp = Path(tempfile.mkdtemp(prefix="v2e-p4-"))
        self.addCleanup(self._rm(tmp))
        ledger = tmp / "signoffs.ndjson"
        _write_ledger(ledger, [ev])
        root = tmp / "pages"
        scope = tmp / "approval-scope.toml"
        scope.write_text(
            'schema = "%s"\napproved_at = "2026-12-03"\napproved_through_line = 1\n'
            'approved_basis = "%s"\napproved_count = 0\nrows = []\n'
            % (MS.SCOPE_SCHEMA, SP.LEGACY_BASIS_MARKER), encoding="utf-8")
        MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=False,
                   approval_scope_path=scope)
        tampered = dict(ev, reason="被篡改的理由")
        _write_ledger(tmp / "t.ndjson", [tampered])
        reds, _ = SP.verify_signoff_pages(
            list(PageStore(root, policy=POLICY).iter_pages()), policy=POLICY,
            ledger_path=tmp / "t.ndjson")
        self.assertTrue(any("找不到" in r for r in reds), reds)


class DualWriteAndReadSwitchTest(unittest.TestCase):
    """七：双写/读分流开关（缺省 off 旧路径零变化；旗 on 落行即发页）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v2e-dw-"))
        self.addCleanup(self._rm(self.tmp))
        self.ledger = self.tmp / "signoffs.ndjson"
        self.root = self.tmp / "pages"
        self._env = {k: os.environ.pop(k, None)
                     for k in ("SIH_LEDGER_MODE_SESSION",
                               "SIH_LEDGER_HOME", "SIH_BATCH_ID")}
        self.ph = "ph:" + "1" * 16
        _seed_genesis(self.root)        # 双写要求已初始化的页根（生产路径由 v1 migrate 建锚）

    def _rm(self, tmp: Path):
        def _clean():
            for child in sorted(tmp.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink()
                elif child.is_dir():
                    child.rmdir()
            tmp.rmdir()
        return _clean

    def tearDown(self):
        for key, old in self._env.items():
            if old is not None:
                os.environ[key] = old
            else:
                os.environ.pop(key, None)

    def _page_count(self) -> int:
        if not (self.root / "pages").exists():
            return 0
        return sum(1 for p in PageStore(self.root, policy=POLICY).iter_pages()
                   if p["kind"] in SP.PAGE_KINDS)

    def test_flag_off_old_path_untouched(self):
        """写面 legacy（显式钉死，R98.7）：落行不产页——旧路径一字不变。"""
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_LEGACY_EXPLICIT
        self.assertFalse(S.signoff_page_enabled())
        S._append_event(self.ledger, _human_event("0" * 16, self.ph))
        self.assertEqual(self._page_count(), 0)

    def test_flag_on_dual_write_and_retract_attests(self):
        """旗 on：落行即发页；撤单行发撤单页且 attests 指向实时页；verifier 绿。"""
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_DUAL_WRITE
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        ev = _human_event("0" * 16, self.ph)
        S._append_event(self.ledger, ev)
        self.assertEqual(self._page_count(), 1)
        digest = S.event_digest(ev)
        S.retract_event(digest, by="moc", reason="误签撤单",
                        ledger_path=self.ledger)
        self.assertEqual(self._page_count(), 2)
        pages = [p for p in PageStore(self.root, policy=POLICY).iter_pages()
                 if p["kind"] in SP.PAGE_KINDS]
        reds, stats = SP.verify_signoff_pages(pages, policy=POLICY,
                                              ledger_path=self.ledger)
        self.assertEqual(reds, [])
        self.assertEqual(stats["retracts"], 1)
        retract = next(p for p in pages if p["kind"] == "signoff_retract")
        sign_page = next(p for p in pages if p["kind"] == "signoff_human")
        self.assertEqual(retract["attests"], sign_page["page_id"])
        self.assertEqual(retract["origin"], "live")
        self.assertEqual(retract["public"]["legacy_basis"], "")   # 实时本人撤单＝空 basis

    def test_flag_on_unknown_signer_fails_closed(self):
        """旗 on 且 signer 形状不在归因规则内：拒写页（fail-closed，不静默掉页）。"""
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_DUAL_WRITE
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        with self.assertRaises(PageLedgerError):
            S._append_event(self.ledger,
                            _human_event("0" * 16, self.ph, signer="ghost"))

    def test_flag_on_agent_signed_human_refused(self):
        """回炉负例：旗 on 时实时机器代签人签（signer=ZCode）fail-closed 拒写。"""
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_DUAL_WRITE
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        with self.assertRaises(PageLedgerError) as ctx:
            S._append_event(self.ledger,
                            _human_event("0" * 16, self.ph, signer="ZCode"))
        self.assertIn("机器代录", str(ctx.exception))
        self.assertEqual(self._page_count(), 0)   # 拒写＝零页

    def test_flag_on_machine_event_by_signoff(self):
        """旗 on 时机器事件（escalated，signer=ZCode）落 by=signoff 页（不记人名下）。"""
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_DUAL_WRITE
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        esc = {"kind": "neighbor_escalated", "policy": dict(POLICY_META),
               "packet_hash": self.ph, "signer": "ZCode", "reason": "转人裁",
               "prev": "0" * 16, "neighbors": []}
        S._append_event(self.ledger, esc)
        self.assertEqual(self._page_count(), 1)
        page = next(p for p in PageStore(self.root, policy=POLICY).iter_pages()
                    if p["kind"] in SP.PAGE_KINDS)
        self.assertEqual(page["by"], SP.MACHINE_BY)
        self.assertEqual(page["via"], SP.LEGACY_AGENT_VIA)
        self.assertNotIn("legacy_basis", page["public"])

    def test_flag_on_drift_event_dual_writes_process_page(self):
        """旗 on 时 drift_attributed 过程事件落 signoff_process 页（process=drift，
        by=signoff、via=signoff-check——不冒名 ZCode 不记人名下；verifier 绿）。"""
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_DUAL_WRITE
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        ev = {"kind": "drift_attributed", "policy": dict(POLICY_META),
              "packet_hash": self.ph, "signer": SP.CHECKER_SIGNER,
              "reason": "身份漂移归因：包内公式身份由签发时点漂到现语料，已签包链找得到路",
              "drift": {"fact_id": "CTX-1", "from": "si:" + "a" * 16,
                        "to": "si:" + "b" * 16,
                        "chain": [{"fact_id": "CTX-1", "packet_hash": self.ph}]},
              "prev": "0" * 16}
        S._append_event(self.ledger, ev)                     # 行＋页同落
        self.assertEqual(self._page_count(), 1)
        page = next(p for p in PageStore(self.root, policy=POLICY).iter_pages()
                    if p["kind"] in SP.PAGE_KINDS)
        self.assertEqual(page["kind"], "signoff_process")
        self.assertEqual(page["public"]["process"], "drift")
        self.assertEqual(page["by"], SP.MACHINE_BY)
        self.assertEqual(page["via"], SP.CHECKER_VIA)
        self.assertEqual(page["origin"], "live")
        self.assertNotIn("legacy_basis", page["public"])
        reds, stats = SP.verify_signoff_pages(
            [p for p in PageStore(self.root, policy=POLICY).iter_pages()
             if p["kind"] in SP.PAGE_KINDS],
            policy=POLICY, ledger_path=self.ledger)
        self.assertEqual(reds, [])
        self.assertEqual(stats["decisions_effective"], 0)    # 过程事件不进裁决计数

    def test_read_switch_page_source_gate(self):
        """读分流（R102.1 页账单源）：一包一决闸只认页账生效集——已决即拒；
        撤单落页后重签放行（撤后重签合法）；legacy 读法走旧路同判。"""
        pol = S.load_policy()
        packet = _d1_packet(pol)
        self.ph = packet["packet_hash"]
        packet_dir = self.tmp / "packets"
        packet_dir.mkdir()
        (packet_dir / f"{self.ph}.json").write_text(
            json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_DUAL_WRITE
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        ev = _human_event("0" * 16, self.ph)
        S._append_event(self.ledger, ev)                     # 行＋页同落
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_READ_PAGES
        r = S.sign_packet(self.ph, by="moc", reason="再签应拒", ledger_path=self.ledger,
                          policy=pol, packet_dir=packet_dir)
        self.assertEqual(r["decision"], "REFUSED", r)
        self.assertIn("一包一决", r["reason"])
        # 撤单落页（双写：行＋撤单页）⇒ 页账生效集已撤 ⇒ 读页账重签放行（撤后重签合法）。
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_DUAL_WRITE
        digest = S.event_digest(ev)
        S.retract_event(digest, by="moc", reason="误签撤单", ledger_path=self.ledger)
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_READ_PAGES
        r2 = S.sign_packet(self.ph, by="moc", reason="撤后重签放行", ledger_path=self.ledger,
                           policy=pol, packet_dir=packet_dir)
        self.assertEqual(r2["decision"], "SIGNED", r2)
        # legacy 读法（R98.6 回滚路径）：旧路只看行——行面 sign+retract 都在 ⇒ 拒（一包一决）。
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_LEGACY_ONLY
        r3 = S.sign_packet(self.ph, by="moc", reason="旧路面一包一决应拒", ledger_path=self.ledger,
                           policy=pol, packet_dir=packet_dir)
        self.assertEqual(r3["decision"], "REFUSED", r3)


class D0HardConditionTest(unittest.TestCase):
    """R108.3 硬条件：旧台账有 D0（auto_signed）行、页账无对应页 ⇒ 对账面报差。

    sign_d0 双写径不动（R98.6）：legacy 形落行不发页——「切页-only 前 D0 页补齐」
    由对账机械执法（verify_signoff_pages 五之二反向核），不许靠人记。补发页后红消。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="v2e-d0-hard-"))
        self.addCleanup(self._rm(self.tmp))
        self.ledger = self.tmp / "signoffs.ndjson"
        self.root = self.tmp / "pages"
        self._env = {k: os.environ.pop(k, None)
                     for k in ("SIH_LEDGER_MODE_SESSION", "SIH_LEDGER_HOME",
                               "SIH_BATCH_ID")}
        _seed_genesis(self.root)

    def _rm(self, tmp: Path):
        def _clean():
            for child in sorted(tmp.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink()
                elif child.is_dir():
                    child.rmdir()
            tmp.rmdir()
        return _clean

    def tearDown(self):
        for key, old in self._env.items():
            if old is not None:
                os.environ[key] = old
            else:
                os.environ.pop(key, None)

    @staticmethod
    def _d0_event(packet_hash: str) -> dict:
        """auto_signed 行（sign_d0 legacy 形的同构事件体；packet_hash 指事件体哈希）。"""
        return {"kind": "auto_signed", "policy": dict(POLICY_META),
                "packet_hash": packet_hash, "tier": "D0",
                "disposition": "auto",
                "basis": {"facts": 1}, "changes": [], "prev": "GENESIS"}

    def test_old_d0_row_without_page_is_red_and_page_cures_it(self):
        ev = self._d0_event("ph:" + "3" * 16)
        _write_ledger(self.ledger, [ev])           # 旧行在、页没有（sign_d0 legacy 形态）
        reds, _stats = SP.verify_signoff_pages(
            [p for p in PageStore(self.root, policy=POLICY).iter_pages()
             if p["kind"] in SP.PAGE_KINDS],
            policy=POLICY, ledger_path=self.ledger)
        self.assertTrue(any("R108.3" in r for r in reds), reds)
        self.assertTrue(any("auto_signed" in r for r in reds), reds)
        # 对账面同读数（page_shadow_reconcile 的页 verifier 同源）。
        r = S.page_shadow_reconcile(self.root, self.ledger, policy=POLICY)
        self.assertFalse(r["zero_diff"])
        self.assertTrue(any("R108.3" in p for p in r["page_problems"]), r["page_problems"])
        # 补发页（双写同径直发，不重复落行）⇒ 红消。
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        os.environ["SIH_LEDGER_MODE_SESSION"] = _session(write_mode="dual_write")
        S._page_dual_write(ev, self.ledger)
        pages = [p for p in PageStore(self.root, policy=POLICY).iter_pages()
                 if p["kind"] in SP.PAGE_KINDS]
        reds2, stats2 = SP.verify_signoff_pages(pages, policy=POLICY,
                                                ledger_path=self.ledger)
        self.assertFalse(any("R108.3" in r for r in reds2), reds2)
        self.assertEqual(stats2["by_kind"].get("signoff_auto"), 1)


class Gra14UntouchedTest(unittest.TestCase):
    """GRA-14 旧 check 不受旗影响：旗全 on 时旧 check 对真实台账仍是旧读数（行数现算）。

    行数随真账走（不钉死历史值）——账本再长不假红，只钉「旧 check 读数＝真账现算
    行数」；260/268/279 都只是历史快照，不作判据。
    """

    def test_old_check_ignores_flags(self):
        """旧面 GRA-14 显式钉 legacy 会话（R98.7 生产值笔后缺省 check 走页账体检；
        旧面考「真实台账旧读数＝行数现算」经显式 legacy 会话）。"""
        os.environ["SIH_LEDGER_MODE_SESSION"] = _SESSION_LEGACY_EXPLICIT
        os.environ.pop("SIH_LEDGER_HOME", None)
        events, bad = S.load_events(REAL_LEDGER)
        self.assertEqual(bad, [])
        try:
            problems, stats = S.check()
            self.assertEqual(problems, [])
            real_rows = [line for line in REAL_LEDGER.read_text(encoding="utf-8").splitlines()
                         if line.strip()]
            self.assertEqual(stats["events"], len(real_rows))
            self.assertGreaterEqual(stats["events"], 260)
        finally:
            for key in ("SIH_LEDGER_MODE_SESSION",
                        "SIH_LEDGER_HOME"):
                os.environ.pop(key, None)


if __name__ == "__main__":
    unittest.main()
