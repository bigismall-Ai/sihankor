#!/usr/bin/env python3
"""冻结＋水位线考题面（test_page_ledger_cutover）——W2 席验收口径（用户裁定 2026-04 冻结口径）。

死锁背景（本批解的就是它）：迁移只把旧行导成档案＋genesis 锚页（不逐条进页），而对表
判「旧库 live 行没页即红」（只豁免 origin=legacy）——于是 575 条 live 行永远补不上页、
旧库永远退不了。新口径（用户 2026-12-04「冻结＋水位线」）：冻结那一刻之前的全部行只进
档案＋锚页；冻结之后的行必须条条有页。分界线＝cutover 页上的三流水位。

考题七型：
  一、冻结绿：造旧库（migrate 同款造库手法）→ freeze → verify --require-checkpoint 绿；
      冻结前的行没页不红（档案面只核条数与 last_hash）；cutover 页形状合规、批清单恰一份、
      检查点覆盖全部非控制页；
  二、档案真写且可解析：档案落在指定路径（仓外）、字节＝独立复算的规范 JSONL、
      archive_root＝ar:+sha256(档案字节)；reconcile 的 detail.archive_check＝present；
  三、冻结后新增一行未双写必红：append 后 reconcile 红（post_freeze.missing_entities=1）、
      补页后零差绿；retire-old 通过并写 <db>.retired（报告含冻结面／活动面两行读数）；
  四、负例：水位不符（旧库被追加但没 refreeze＝拒冻；last_hash 不符＝档案面孔）、
      档案异字节／缺席（cutover 锚悬空＝红）、无 cutover 页时 detail 标 no_watermark、
      cutover 页缺字段／越闭集（水位形状不合＝口径无从取）；
  五、幂等：freeze 跑两遍同字节＝复用不叠账（页数不变、cutover 页不变）；refreeze 在
      水位未变时拒（不叠账）；
  六、旧锚当史：在账 genesis（含悬空档案）默认只点名 dangling_history 不判红，
      --require-archive 时升级为红；cutover 页 supersedes 记着 genesis 锚、genesis 页
      一个字节不改；
  七、CLI 面：freeze 绿 0／拒冻红 1／缺参用法 2。

跑法：`cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest discover -s tests -p 'test_page_ledger_cutover.py' -v`
坏料全住 tempfile——不写 ~/.sih、不碰生产库 ~/.sih/sihankor/ledger.sqlite、不动生产页根
ledger/；档案一律仓外临时目录。

授权链：用户裁定 2026-12-04「冻结＋水位线（冻结前只进档案，冻结后条条有页）」→ 本件
→ py/page_ledger/{migrate,cli}.py（freeze／水位对表／archive_check 执行面）。
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledgerdb  # noqa: E402
from page_ledger import cli, writer  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.migrate import (  # noqa: E402
    MIGRATED_STREAMS, archive_check, cutover_watermarks, freeze, latest_cutover,
    migrate, stream_watermarks,
)
from page_ledger.policy import CUTOVER_STREAMS, WATERMARK_KEYS, load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

POLICY = load_policy()
TS = "2026-12-04T00:00:00Z"


def run_cli(argv: list[str]) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


def gate_event(conn, commit: str, *, ts: str = TS, sha: str | None = None,
               origin: str = "legacy") -> None:
    ledgerdb.append_event(
        conn, "gate", "gate_run", commit,
        {"ts": ts, "commit": commit, "dirty": False, "gates": {"自检": "ok"},
         "gates_sha": sha or ("gs-" + hashlib.sha256(commit.encode()).hexdigest()[:12])},
        ts=ts, origin=origin)


def lease_event(conn, lease_id: str, event: str = "sealed", *,
                ts: str = TS, origin: str = "legacy") -> None:
    ledgerdb.append_event(
        conn, "lease", event, lease_id,
        {"lease_id": lease_id, "event": event, "ts": ts}, ts=ts, origin=origin)


def run_event(conn, run_id: str, event: str = "dispatched", *,
              ts: str = TS, origin: str = "legacy") -> None:
    ledgerdb.append_event(
        conn, "taskbook-runs", event, run_id,
        {"run_id": run_id, "event": event, "ts": ts}, ts=ts, origin=origin)


def gate_page_draft(commit: str, *, ts: str, sha: str | None = None) -> dict:
    """与适配器同形的 gate_run 页草稿（补页用；公开四键闭集）。"""
    sha = sha or ("gs-" + hashlib.sha256(commit.encode()).hexdigest()[:12])
    return {
        "kind": "gate_run",
        "entity_key": commit,
        "semantic_key": {"commit": commit, "gates_sha": sha},
        "decision": {"dirty": False, "gates": {"自检": "ok"}},
        "payload": {"commit": commit, "dirty": False, "gates": {"自检": "ok"},
                    "gates_sha": sha},
        "refs": [f"commit:{commit}", f"gates_sha:{sha}"],
        "by": "gate",
        "via": "gates.py",
        "batch_id": writer.batch_key_gate(ts, sha),
        "ts": ts,
    }


class CutoverBase(unittest.TestCase):
    """共用夹具：临时旧库（三流各若干 legacy 行）＋临时页根＋仓外档案路径。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-cutover-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.old_db = self.tmp / "sb" / "old.sqlite"
        self.old_db.parent.mkdir(parents=True, exist_ok=True)
        self.root = self.tmp / "ledger"
        self.archive = self.tmp / "archive-out" / "epoch-0.ndjson"
        self._seed_old_db()

    def _seed_old_db(self) -> None:
        conn = ledgerdb.connect(self.old_db, ledgerdb.load_policy())
        try:
            ledgerdb.init_db(conn)
            for commit in ("c1", "c2", "c3"):
                gate_event(conn, commit)
            gate_event(conn, "live-c1", ts="2026-12-04T00:00:01Z", origin="live")
            for lid in ("ls1", "ls2"):
                lease_event(conn, lid)
            lease_event(conn, "ls-live", ts="2026-12-04T00:00:02Z", origin="live")
            for rid in ("r1", "r2"):
                run_event(conn, rid)
            run_event(conn, "r-live", ts="2026-12-04T00:00:03Z", origin="live")
        finally:
            conn.close()

    def append_gate(self, commit: str, *, ts: str, sha: str | None = None) -> None:
        conn = ledgerdb.connect(self.old_db, ledgerdb.load_policy())
        try:
            ledgerdb.init_db(conn)
            gate_event(conn, commit, ts=ts, sha=sha, origin="live")
        finally:
            conn.close()

    def seed_genesis(self) -> dict:
        return migrate(db_path=self.old_db, root=self.root,
                       archive_path=self.archive)

    def authorized_freeze(self, **kwargs) -> dict:
        """只在合法临时 freeze/refreeze 窗口显式授权；窗口外不继承授权。"""
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            return freeze(db_path=self.old_db, root=self.root, **kwargs)

    def pages(self) -> list[dict]:
        return list(PageStore(self.root, policy=POLICY).iter_pages())

    def expected_archive_bytes(self) -> bytes:
        """按 (stream, seq) 排序的规范 JSONL（与 freeze 同算式独立复算）。"""
        conn = ledgerdb.connect(self.old_db, ledgerdb.load_policy())
        rows: list[dict] = []
        try:
            for stream in MIGRATED_STREAMS:
                rows.extend(ledgerdb.iter_events(conn, stream))
        finally:
            conn.close()
        rows.sort(key=lambda row: (str(row.get("stream")), int(row.get("seq", 0))))
        return "".join(canonical_json(row) + "\n" for row in rows).encode("utf-8")


class FreezeGreen(CutoverBase):
    """型一/二：冻结绿＋冻结前无页不红＋档案真写可解析＋检查点覆盖。"""

    def test_10_freeze_green_pre_freeze_rows_not_red(self) -> None:
        self.seed_genesis()
        result = self.authorized_freeze(by="moc")
        self.assertFalse(result["reused"])
        self.assertTrue(result["frozen_at"])  # 冻结时刻必在
        # 档案字节＝独立复算；archive_root＝ar:+sha256(字节)。
        expected = self.expected_archive_bytes()
        self.assertEqual(Path(result["archive"]).read_bytes(), expected)
        self.assertEqual(result["archive_root"],
                         "ar:" + hashlib.sha256(expected).hexdigest())
        self.assertEqual(result["archive_page_count"], len(expected.splitlines()))
        # 档案必须落在本用例的隔离临时目录；验收命令可把 TMPDIR 指到仓内 fix-tmp，
        # 因此只核隔离边界，不再把「路径字面不在仓内」当生产不变量。
        self.assertTrue(Path(result["archive"]).resolve().is_relative_to(self.tmp.resolve()))

        # cutover 页形状：kind／parents 非空／三流水位齐／batch 用自己的批。
        cutover = latest_cutover(self.pages(), POLICY)
        self.assertIsNotNone(cutover)
        self.assertEqual(cutover["kind"], "cutover")
        self.assertTrue(cutover["parents"], "cutover 页 parents 接当前头，不得空父")
        self.assertTrue(cutover["batch_id"].startswith(f"batch:cutover:{result['frozen_at']}"),
                        "批号＝batch:cutover:<ts>[:<档案前缀>]")
        self.assertEqual(result["frozen_at"],
                         cutover["public"]["frozen_at"])
        marks = cutover_watermarks(cutover, POLICY)
        self.assertEqual(sorted(marks), sorted(CUTOVER_STREAMS))
        for stream in CUTOVER_STREAMS:
            self.assertEqual(sorted(marks[stream]),
                             sorted(k for k in WATERMARK_KEYS if k != "stream"))
        self.assertEqual(marks["gate"]["rows"], 4)       # 3 legacy + 1 live
        self.assertEqual(marks["gate"]["legacy_rows"], 3)
        self.assertEqual(marks["lease"]["rows"], 3)
        self.assertEqual(marks["taskbook-runs"]["rows"], 3)
        # supersedes／refs 记着 genesis 锚（旧锚当史）。
        genesis_ids = [p["page_id"] for p in self.pages() if p["kind"] == "genesis"]
        self.assertEqual(result["supersedes"], genesis_ids)
        self.assertIn(f"page:{genesis_ids[0]}", cutover["refs"])

        # 冻结批恰一份清单；合并检查点覆盖全部非控制页 ⇒ verify --require-checkpoint 绿。
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--db", str(self.old_db),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        self.assertGreaterEqual(detail["detail"]["checkpoints"], 1)
        self.assertEqual(detail["detail"]["problems"], [])

    def test_11_frozen_face_reconcile_green(self) -> None:
        """冻结前的行没页：档案面只核条数与 last_hash——reconcile --db 绿。"""
        self.seed_genesis()
        self.authorized_freeze(by="moc")
        code, detail = run_cli(["reconcile", "--root", str(self.root),
                                "--db", str(self.old_db)])
        self.assertEqual(code, 0, detail)
        streams = detail["detail"]["streams"]
        self.assertTrue(detail["detail"]["watermark"]["present"])
        for stream in ("gate", "lease", "taskbook-runs"):
            face = streams[stream]
            self.assertNotIn("no_watermark", face, "有水位页时不标 no_watermark")
            self.assertEqual(face["watermark"]["rows"],
                             face["db_rows"])
            self.assertEqual(face["post_freeze"]["rows"], 0,
                             "冻结面全在档案侧，活动面零行")
            self.assertEqual(face["problems"], [])

    def test_12_archive_check_present(self) -> None:
        self.seed_genesis()
        result = self.authorized_freeze(by="moc",
                        archive_path=self.tmp / "arc" / "e1.ndjson")
        face = archive_check(self.root, [result["archive"]], policy=POLICY)
        self.assertEqual(face["state"], "ok", face)
        self.assertEqual(face["problems"], [])
        cutover_anchor = next(a for a in face["anchors"] if a["kind"] == "cutover")
        self.assertEqual(cutover_anchor["state"], "present")
        self.assertTrue(cutover_anchor["count_ok"])


class PostFreezeLive(CutoverBase):
    """型三：冻结后新增一行未双写必红 → 补页后零差绿 → retire-old 通过。"""

    def _freeze(self) -> dict:
        self.seed_genesis()
        return self.authorized_freeze(by="moc")

    def test_20_post_freeze_row_without_page_red_then_page_green(self) -> None:
        self._freeze()
        self.append_gate("pf1", ts="2026-12-05T00:00:00Z")
        code, detail = run_cli(["reconcile", "--root", str(self.root),
                                "--db", str(self.old_db)])
        self.assertEqual(code, 1, "冻结后未双写 ⇒ 必红")
        gate = detail["detail"]["streams"]["gate"]
        self.assertEqual(gate["post_freeze"]["rows"], 1)
        self.assertEqual(gate["post_freeze"]["missing_entities"], 1)
        self.assertTrue(any("pf1" in p for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

        # 补页（双写同形）＋收口 ⇒ 活动面零差绿。
        draft = gate_page_draft("pf1", ts="2026-12-05T00:00:00Z")
        writer.emit(root=self.root, **draft)
        writer.close_batch(root=self.root, batch_id=draft["batch_id"],
                           replay=[draft], by="gate", via="gates.py")
        code, detail = run_cli(["reconcile", "--root", str(self.root),
                                "--db", str(self.old_db)])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["streams"]["gate"]["post_freeze"],
                         {"rows": 1, "missing_entities": 0})

    def test_21_retire_old_after_zero_diff(self) -> None:
        self._freeze()
        self.append_gate("pf1", ts="2026-12-05T00:00:00Z")
        draft = gate_page_draft("pf1", ts="2026-12-05T00:00:00Z")
        writer.emit(root=self.root, **draft)
        writer.close_batch(root=self.root, batch_id=draft["batch_id"],
                           replay=[draft], by="gate", via="gates.py")
        marker = Path(str(self.old_db) + ".retired")
        # 无切换授权：退役被拒且不落标记。
        with mock.patch.dict(os.environ, {}, clear=True):
            code, detail = run_cli(["retire-old", "--root", str(self.root),
                                    "--db", str(self.old_db)])
        self.assertEqual(code, 1, detail)
        self.assertFalse(marker.exists())

        before = self.old_db.read_bytes()
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            code, detail = run_cli(["retire-old", "--root", str(self.root),
                                    "--db", str(self.old_db)])
            self.assertEqual(code, 0, detail)
            self.assertTrue(marker.is_file())
            self.assertEqual(self.old_db.read_bytes(), before, "退役不写旧库本体一字")
            self.assertEqual(detail["detail"]["frozen_face"],
                             {"gate": 4, "lease": 3, "taskbook-runs": 3})
            self.assertEqual(detail["detail"]["active_face"],
                             {"gate": 1, "lease": 0, "taskbook-runs": 0})
            # 幂等：再退一次仍旧绿。
            code, detail = run_cli(["retire-old", "--root", str(self.root),
                                    "--db", str(self.old_db)])
            self.assertEqual(code, 0, detail)
            self.assertTrue(detail["detail"]["already_retired"])


class Negatives(CutoverBase):
    """型四：水位不符／档案异字节／无水位线／cutover 页坏形——逐型红。"""

    def test_30_watermark_drift_no_refreeze_refused(self) -> None:
        self.seed_genesis()
        self.authorized_freeze(by="moc")
        self.append_gate("drift1", ts="2026-12-05T00:00:00Z")
        with self.assertRaises(PageLedgerError) as caught:
            self.authorized_freeze(by="moc")
        self.assertIn("水位已变", str(caught.exception))
        # 显式 refreeze 才落新页（旧 cutover 留史）。
        result = self.authorized_freeze(by="moc", refreeze=True)
        cutovers = [p for p in self.pages() if p["kind"] == "cutover"]
        self.assertEqual(len(cutovers), 2, "refreeze 留旧 cutover，加新一张")
        self.assertTrue(result["reused"] is False)

    def test_31_archive_byte_mismatch_red(self) -> None:
        """档案被改字节 ⇒ cutover 锚 root_mismatch 红（过时/异字节不许冒充）。"""
        self.seed_genesis()
        result = self.authorized_freeze(by="moc")
        archive = Path(result["archive"])
        archive.write_bytes(archive.read_bytes() + b"tampered\n")
        face = archive_check(self.root, [str(archive)], policy=POLICY)
        self.assertEqual(face["state"], "red", face)
        cutover_anchor = next(a for a in face["anchors"] if a["kind"] == "cutover")
        self.assertEqual(cutover_anchor["state"], "root_mismatch")
        self.assertTrue(any("哈希不符" in p for p in face["problems"]), face["problems"])

    def test_32_archive_missing_red(self) -> None:
        """档案缺席 ⇒ cutover 锚悬空红（活锚无档案＝对表无底稿）。"""
        self.seed_genesis()
        result = self.authorized_freeze(by="moc")
        Path(result["archive"]).unlink()
        face = archive_check(self.root, [], policy=POLICY)
        self.assertEqual(face["state"], "red", face)
        cutover_anchor = next(a for a in face["anchors"] if a["kind"] == "cutover")
        self.assertEqual(cutover_anchor["state"], "missing")
        self.assertTrue(any("档案缺席" in p for p in face["problems"]), face["problems"])

    def test_33_no_watermark_marked(self) -> None:
        """无 cutover 页而旧库在场：detail 标 no_watermark（交 W3 门判红）。"""
        self.seed_genesis()  # 只迁移、不冻结
        code, detail = run_cli(["reconcile", "--root", str(self.root),
                                "--db", str(self.old_db)])
        self.assertEqual(code, 1, "无水位线 ⇒ 逐实体比，live 无页即红")
        for stream in ("gate", "lease", "taskbook-runs"):
            self.assertTrue(detail["detail"]["streams"][stream]["no_watermark"])
        self.assertFalse(detail["detail"]["watermark"]["present"])

    def test_34_cutover_page_bad_shape_rejected(self) -> None:
        """cutover 页缺字段/越闭集 ⇒ 水位形状不合（口径无从取）。"""
        self.seed_genesis()
        self.authorized_freeze(by="moc")
        cutover = latest_cutover(self.pages(), POLICY)
        # 缺 last_hash 的水位条目。
        bad = dict(cutover)
        public = dict(cutover["public"])
        public["watermarks"] = [dict(entry) for entry in public["watermarks"]]
        public["watermarks"][0].pop("last_hash")
        bad["public"] = public
        with self.assertRaises(PageLedgerError) as caught:
            cutover_watermarks(bad, POLICY)
        self.assertIn("last_hash", str(caught.exception))
        # 越流闭集。
        public2 = dict(cutover["public"])
        public2["watermarks"] = [dict(cutover["public"]["watermarks"][0]),
                                 dict(cutover["public"]["watermarks"][1]),
                                 dict(cutover["public"]["watermarks"][2])]
        public2["watermarks"][0]["stream"] = "signoffs"
        bad2 = dict(cutover)
        bad2["public"] = public2
        with self.assertRaises(PageLedgerError) as caught2:
            cutover_watermarks(bad2, POLICY)
        self.assertIn("流闭集", str(caught2.exception))


class Idempotent(CutoverBase):
    """型五：同字节幂等＋refreeze 无事可做拒。"""

    def test_40_freeze_twice_same_bytes_no_double_entry(self) -> None:
        self.seed_genesis()
        first = self.authorized_freeze(by="moc")
        page_count = len(self.pages())
        archive_bytes = Path(first["archive"]).read_bytes()
        second = self.authorized_freeze(by="moc")
        self.assertTrue(second["reused"], "同水位＝复用不叠账")
        self.assertEqual(second["cutover"], first["cutover"])
        self.assertEqual(len(self.pages()), page_count, "复用不落新页")
        self.assertEqual(Path(first["archive"]).read_bytes(), archive_bytes)

    def test_41_refreeze_when_no_change_refused(self) -> None:
        self.seed_genesis()
        self.authorized_freeze(by="moc")
        with self.assertRaises(PageLedgerError) as caught:
            self.authorized_freeze(by="moc", refreeze=True)
        self.assertIn("无事可做", str(caught.exception))


class HistoryAnchor(CutoverBase):
    """型六：旧悬空 genesis 当史——默认点名不判红，--require-archive 升级为红。"""

    def test_50_historical_dangling_not_red_and_named(self) -> None:
        self.seed_genesis()
        # 旧库冻结前又长了行 ⇒ 冻结档案与 genesis 档案字节不同（hash 不同），
        # 才复刻生产形：genesis 锚指向一份不在盘的旧档案、cutover 锚指向在盘新档案。
        self.append_gate("grown-1", ts="2026-12-04T00:00:09Z")
        result = self.authorized_freeze(by="moc",
                        archive_path=self.tmp / "cut" / "e1.ndjson")
        self.assertNotEqual(result["archive_root"],
                            next(p for p in self.pages()
                                 if p["kind"] == "genesis")["public"]["archive_root"])
        self.archive.unlink()  # genesis 档案不在盘（生产账那张 genesis 即此形）
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--archive", result["archive"],
                                "--require-checkpoint"])
        self.assertEqual(code, 0, f"史锚悬空默认不判红：{detail}")
        face = detail["detail"]["archive_check"]
        self.assertEqual(face["state"], "ok")
        self.assertEqual(face["problems"], [])
        self.assertEqual(len(face["dangling_history"]), 1)
        self.assertEqual(face["dangling_history"][0]["kind"], "genesis")
        cutover_anchor = next(a for a in face["anchors"] if a["kind"] == "cutover")
        self.assertEqual(cutover_anchor["state"], "present", "活锚档案在盘＝present")
        # genesis 页一字不改。
        genesis = next(p for p in self.pages() if p["kind"] == "genesis")
        genesis_before = PageStore(self.root, policy=POLICY).read(genesis["page_id"])
        self.assertEqual(canonical_json(genesis), canonical_json(genesis_before))

    def test_51_require_archive_escalates_history(self) -> None:
        self.seed_genesis()
        self.append_gate("grown-2", ts="2026-12-04T00:00:09Z")
        result = self.authorized_freeze(by="moc",
                        archive_path=self.tmp / "cut" / "e1.ndjson")
        self.archive.unlink()
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--archive", result["archive"],
                                "--require-checkpoint", "--require-archive"])
        self.assertEqual(code, 1, "--require-archive 升级史锚为红")
        self.assertTrue(any("genesis" in p and ("哈希不符" in p or "档案缺席" in p)
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])
        anchors = detail["detail"]["archive_check"]["anchors"]
        genesis_anchor = next(a for a in anchors if a["kind"] == "genesis")
        self.assertIn(genesis_anchor["state"], ("missing", "root_mismatch"))

    def test_52_genesis_page_untouched_by_freeze(self) -> None:
        self.seed_genesis()
        genesis = next(p for p in self.pages() if p["kind"] == "genesis")
        path = PageStore(self.root, policy=POLICY).path_for(genesis["page_id"])
        before = path.read_bytes()
        self.authorized_freeze(by="moc")
        self.assertEqual(path.read_bytes(), before, "冻结不碰 genesis 页一个字节")


class CliFace(CutoverBase):
    """型七：CLI 面（绿 0／拒冻红 1／缺参 2）。"""

    @mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_60_cli_freeze_ok_then_refuse(self) -> None:
        self.seed_genesis()
        code, detail = run_cli(["freeze", "--db", str(self.old_db),
                                "--root", str(self.root), "--by", "moc"])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["status"], "ok")
        self.assertTrue(detail["detail"]["cutover"].startswith("pg:"))
        # 水位变后无 --refreeze ⇒ 红 1。
        self.append_gate("drift2", ts="2026-12-05T00:00:00Z")
        code, detail = run_cli(["freeze", "--db", str(self.old_db),
                                "--root", str(self.root), "--by", "moc"])
        self.assertEqual(code, 1, detail)
        self.assertEqual(detail["status"], "red")

    def test_61_cli_freeze_missing_args_usage(self) -> None:
        code, detail = run_cli(["freeze", "--db", str(self.old_db)])
        self.assertEqual(code, 2, detail)
        self.assertEqual(detail["status"], "usage")

    def test_62_cli_freeze_missing_db_usage(self) -> None:
        code, detail = run_cli(["freeze", "--db", str(self.tmp / "nope.sqlite"),
                                "--root", str(self.root)])
        self.assertEqual(code, 2, detail)
        self.assertEqual(detail["status"], "usage")


class WatermarkApi(CutoverBase):
    """水位现算面（stream_watermarks）与档案面语义。"""

    def test_70_stream_watermarks_shape(self) -> None:
        marks = stream_watermarks(self.old_db)
        self.assertEqual(sorted(marks), sorted(MIGRATED_STREAMS))
        for stream in MIGRATED_STREAMS:
            entry = marks[stream]
            self.assertEqual(sorted(entry), sorted(WATERMARK_KEYS))
            self.assertEqual(entry["stream"], stream)
            self.assertEqual(entry["rows"],
                             {"gate": 4, "lease": 3, "taskbook-runs": 3}[stream])
            self.assertIsInstance(entry["max_seq"], int)
            self.assertTrue(entry["last_hash"])
        self.assertEqual(marks["gate"]["rows"], 4)
        self.assertEqual(marks["gate"]["legacy_rows"], 3)

    def test_71_missing_db_refused(self) -> None:
        with self.assertRaises(PageLedgerError) as caught:
            stream_watermarks(self.tmp / "nope.sqlite")
        self.assertIn("旧库缺件", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
