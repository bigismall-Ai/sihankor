#!/usr/bin/env python3
"""只写页账接线考题面（R98.5；账本线第二段第③步）——四条流各一条「只发页、不开旧库」。

每流断言四件（写一笔）：
  1. 页多一张（该流 kind 页数 +1；gate/lease/taskbook 另核批键只由行内容派生）；
  2. 旧库 sha256 一个字节不动（写前写后各算一次）；
  3. 探针窗口内「打开旧库文件」次数＝0（sys.addaudithook；集＝旧库＋旁挂＋
     仓内三份旧账 NDJSON 只读史）——取号（页号/批号）若读旧库必被计数，此即
     「取号不读旧库」的机械证明；
  4. 旧账文件（signoff NDJSON）不产生。

形态：read_mode=page_ledger ＋ write_mode=page_ledger_only（生产切换值的组合）；
种子（探针窗口外）＝旧库三流各一行真行 → migrate 建 genesis → freeze 出档案＋cutover
——这与切换手册的「切之前」状态同构。

边界：签收流只驱动**写入口**（_append_event／sign_d0）；签收读面今天仍并读旧台账
（影子期并集口径）＝第二段第④步 R102.1 范围，不在本件。沙箱全在临时目录，不碰生产。
"""
from __future__ import annotations

import copy
import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "py"))
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

import enforcement_registry as er  # noqa: E402
import lease as lease_mod  # noqa: E402
import ledgerdb  # noqa: E402
import signoff as signoff_mod  # noqa: E402
import taskbook as taskbook_mod  # noqa: E402
from page_ledger.migrate import freeze as freeze_old_ledger  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402
from page_ledger.policy import SESSION_MODE_ENV  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
from page_ledger.writer import _mode_policy_doc  # noqa: E402

LEASE_POLICY_PATH = REPO / "core" / "law" / "lease-policy.toml"
TASKBOOK_POLICY_PATH = REPO / "core" / "law" / "taskbook-policy.toml"
DEFAULT_LEASE = REPO / "core" / "law" / "lease.ndjson"
DEFAULT_RUNS = REPO / "core" / "law" / "taskbook-runs.ndjson"
LEGACY_SUFFIXES = ("-wal", "-shm", "-journal")

ENV_KEYS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", SESSION_MODE_ENV,
            "SIH_PAGE_LEDGER", "SIH_PAGE_LEDGER_READ",
            "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
            "SIH_LEDGER_WRITE_AUTHORIZED", "SIH_LEDGER_CUTOVER_AUTHORIZED",
            "SIH_LEDGER_WRITER_REHEARSAL", "SIH_BATCH_ID", "SIH_SESSION_ID",
            "SIH_DRAWER_KEY", "SIH_DRAWER_ROOT", "SIH_DRAWER_KEY_FILE",
            "SIH_EYE_OFFLINE")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


class PageOnlyBase(unittest.TestCase):
    """沙箱：临时库／页根／家；种子＝三流真行＋migrate＋freeze（切换前状态同构）。"""

    def setUp(self) -> None:
        base = REPO.parent / "experiments" / "rigs" / "redesign-2026-12-05" / \
            "ledger-mode-20261208" / "tmp-tests"
        base.mkdir(parents=True, exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="page-only-", dir=str(base))).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"
        self.page_root = self.tmp / "pageroot"
        self.signoff_ledger = self.tmp / "signoffs.ndjson"
        self.lease_policy = lease_mod.load_policy(LEASE_POLICY_PATH)
        self.taskbook_policy = taskbook_mod.load_policy(TASKBOOK_POLICY_PATH)
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        self.addCleanup(self._restore_env)
        os.environ["SIH_LEDGER_DB"] = str(self.db)
        os.environ["SIH_LEDGER_HOME"] = str(self.page_root)
        self._mode = None
        self._seed()

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _mode_set(self) -> None:
        """页账全开：read_mode=page_ledger ＋ write_mode=page_ledger_only。"""
        from _ledger_mode import ModeSwitch  # noqa: PLC0415
        if self._mode is None:
            self._mode = ModeSwitch()
            self.addCleanup(self._mode.close)
        self._mode._install({"read_mode": "page_ledger",
                             "write_mode": "page_ledger_only"})

    def _seed(self) -> None:
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, pol)
        try:
            ledgerdb.init_db(conn)
            ledgerdb.append_event(conn, "gate", "gate_run", "c" * 40,
                                  {"commit": "c" * 40, "dirty": False,
                                   "gates": {"自检": "ok"}, "gates_sha": "e" * 16},
                                  ts="2026-12-08T00:00:00Z", origin="live")
            ledgerdb.append_event(conn, "lease", "sealed", "ls-seed-1",
                                  {"lease_id": "ls-seed-1", "event": "sealed",
                                   "ts": "2026-12-08T00:00:00Z", "branch": "law/seed",
                                   "base_commit": "c" * 40, "worktree": "",
                                   "holder": "seed", "sealed_at": "2026-12-08T00:00:00Z",
                                   "run_id": "run-seed-1", "note": "种子"},
                                  ts="2026-12-08T00:00:00Z", origin="live")
            ledgerdb.append_event(conn, "taskbook-runs", "dispatched", "run-seed-1",
                                  {"run_id": "run-seed-1", "event": "dispatched",
                                   "ts": "2026-12-08T00:00:00Z",
                                   "spec_path": "spec.md", "spec_sha256": "f" * 64,
                                   "branch": "law/seed", "worktree": "",
                                   "backend": "local", "seat": "G", "session_pid": 0,
                                   "output_file": "", "note": "种子"},
                                  ts="2026-12-08T00:00:00Z", origin="live")
        finally:
            conn.close()
        previous = os.environ.get("SIH_LEDGER_CUTOVER_AUTHORIZED")
        os.environ["SIH_LEDGER_CUTOVER_AUTHORIZED"] = "1"
        try:
            migrate_old_ledger(db_path=self.db, root=self.page_root,
                               archive_path=self.tmp / "archive.ndjson")
            freeze_old_ledger(db_path=self.db, root=self.page_root, by="moc")
        finally:
            if previous is None:
                os.environ.pop("SIH_LEDGER_CUTOVER_AUTHORIZED", None)
            else:
                os.environ["SIH_LEDGER_CUTOVER_AUTHORIZED"] = previous
        self.db_sha_before = _sha256_file(self.db)

    # ── 读数帮手（探针窗口外调用——它们自己要开旧库／数页） ──
    def _db_row_count(self, stream: str) -> int:
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, pol, read_only=True)
        try:
            return ledgerdb.count_events(conn, stream)
        finally:
            conn.close()

    def _kind_pages(self, kind: str) -> list[dict]:
        return [page for page in PageStore(self.page_root).iter_pages()
                if page.get("kind") == kind]

    def _manifest_of_batch(self, batch_id: str) -> list[dict]:
        manifest_kind = "batch_manifest"
        return [page for page in PageStore(self.page_root).iter_pages()
                if page.get("batch_id") == batch_id and page.get("kind") == manifest_kind]

    def _probe(self):
        watched = {str(self.db)}
        watched |= {str(self.db) + suffix for suffix in LEGACY_SUFFIXES}
        for rel in ("core/law/gate-ledger.ndjson", "core/law/lease.ndjson",
                    "core/law/taskbook-runs.ndjson"):
            watched.add(str(REPO / rel))
        counter = {"opens": 0, "hits": [], "active": True}

        def _normalize(path) -> str:
            text = str(path)
            if text.startswith("file:"):
                text = text[len("file:"):].split("?", 1)[0]
            return text

        def hook(event, args):
            if not counter["active"] or not args:
                return
            if event in ("sqlite3.connect", "open"):
                path = _normalize(args[0])
                if path in watched:
                    counter["opens"] += 1
                    counter["hits"].append(f"{event}:{path}")

        sys.addaudithook(hook)
        return counter

    def _assert_no_old_ledger_touch(self, counter, *, note: str) -> None:
        self.assertEqual(counter["opens"], 0,
                         f"{note}：打开了旧库文件 {counter['hits'][:4]}")
        self.assertEqual(_sha256_file(self.db), self.db_sha_before,
                         f"{note}：旧库字节被改")
        self.assertFalse(self.signoff_ledger.exists(),
                         f"{note}：签收旧台账不应产生")


class GatePageOnly(PageOnlyBase):

    def test_gate_write_emits_page_only(self) -> None:
        self._mode_set()
        counter = self._probe()
        row = er.append_ledger_row({"自检": "接线", "覆盖": "ok"})
        counter["active"] = False
        gate_pages = self._kind_pages("gate_run")
        self.assertEqual(len(gate_pages), 1, "只写页应恰落一张 gate_run 页")
        self.assertEqual(gate_pages[0]["public"]["commit"], row["commit"])
        # 批键只由行内容派生（ts＋gates_sha＋行指纹）——manifest 已随单行批收口。
        self.assertEqual(len(self._manifest_of_batch(gate_pages[0]["batch_id"])), 1,
                         "单行批应已收口落清单")
        self.assertEqual(self._db_row_count("gate"), 1, "旧库 gate 流行数不变（种子 1 行）")
        self._assert_no_old_ledger_touch(counter, note="gate 只写页")


class LeasePageOnly(PageOnlyBase):

    def _draft(self, lease_id: str, event: str = "sealed") -> dict:
        return {"lease_id": lease_id, "event": event, "ts": "2026-12-08T00:01:00Z",
                "branch": "law/page-only", "base_commit": "c" * 40,
                "worktree": "", "holder": "probe", "sealed_at": "2026-12-08T00:01:00Z",
                "run_id": "run-page-only", "note": "只写页考题"}

    def test_lease_write_emits_page_only_and_terminal_closes_batch(self) -> None:
        self._mode_set()
        counter = self._probe()
        body = lease_mod.append_event(self._draft("ls-po-1"), DEFAULT_LEASE,
                                      self.lease_policy)
        self.assertEqual(body["lease_id"], "ls-po-1")
        counter["active"] = False
        lease_pages = [p for p in self._kind_pages("lease_event")
                       if p.get("public", {}).get("lease_id") == "ls-po-1"]
        self.assertEqual(len(lease_pages), 1, "只写页应恰落一张 lease_event 页")
        # 终局事件（returned）：页-only 收口走 replay=None（不开旧库补页）。
        counter["opens"] = 0
        counter["hits"] = []
        counter["active"] = True
        lease_mod.append_event(self._draft("ls-po-1", event="returned"), DEFAULT_LEASE,
                               self.lease_policy)
        counter["active"] = False
        batch_id = lease_pages[0]["batch_id"]
        self.assertEqual(batch_id, "batch:lease:ls-po-1", "批键只由 lease_id 派生")
        self.assertEqual(len(self._manifest_of_batch(batch_id)), 1,
                         "终局事件后租约生命周期批应收口落清单")
        self.assertEqual(self._db_row_count("lease"), 1, "旧库 lease 流行数不变")
        self._assert_no_old_ledger_touch(counter, note="lease 只写页（含终局收口）")


class TaskbookPageOnly(PageOnlyBase):

    def _draft(self, run_id: str, event: str = "dispatched") -> dict:
        row = {field: "" for field in self.taskbook_policy["runs"]["fields"]}
        row.update({"run_id": run_id, "event": event, "ts": "2026-12-08T00:02:00Z",
                    "spec_path": "spec.md", "spec_sha256": "f" * 64,
                    "branch": "law/page-only", "worktree": "", "backend": "local",
                    "seat": "G", "session_pid": 0, "output_file": "",
                    "note": "只写页考题", "steps": []})
        return row

    def test_taskbook_write_emits_page_only_and_close_run_reads_no_db(self) -> None:
        self._mode_set()
        counter = self._probe()
        row = taskbook_mod.append_run_event(self._draft("run-po-1"), DEFAULT_RUNS,
                                            self.taskbook_policy)
        self.assertEqual(row["run_id"], "run-po-1")
        counter["active"] = False
        run_pages = [p for p in self._kind_pages("taskbook_run")
                     if p.get("public", {}).get("run_id") == "run-po-1"]
        self.assertEqual(len(run_pages), 1, "只写页应恰落一张 taskbook_run 页")
        self.assertEqual(run_pages[0]["batch_id"], "batch:run:run-po-1",
                         "批键只由 run_id 派生")
        # 收口（collect/cancel 终局后调的同一路）：只写页形态不读旧库补页。
        counter["opens"] = 0
        counter["hits"] = []
        counter["active"] = True
        result = taskbook_mod._page_ledger_close_run("run-po-1",
                                                     policy=self.taskbook_policy)
        counter["active"] = False
        self.assertIsNotNone(result)
        self.assertEqual(len(self._manifest_of_batch("batch:run:run-po-1")), 1,
                         "run 生命周期批应收口落清单")
        self.assertEqual(self._db_row_count("taskbook-runs"), 1, "旧库 runs 流行数不变")
        self._assert_no_old_ledger_touch(counter, note="taskbook 只写页（含收口）")


class SignoffPageOnly(PageOnlyBase):

    def test_signoff_append_event_emits_page_only(self) -> None:
        self._mode_set()
        counter = self._probe()
        ev = {"kind": "evidence_signed", "packet_hash": "ph:" + "a" * 16,
              "tier": "D1", "reason": "只写页考题", "fid": "F-OPS",
              "policy": {"id": "signoff-policy", "version": "sp:test"},
              "basis": {"facts": 1}, "changes": [], "prev": "GENESIS"}
        returned = signoff_mod._append_event(self.signoff_ledger, ev)
        counter["active"] = False
        self.assertIs(returned, ev)
        evidence_pages = self._kind_pages("signoff_evidence")
        self.assertEqual(len(evidence_pages), 1, "只写页应恰落一张 signoff_evidence 页")
        source = evidence_pages[0].get("public", {}).get("source", "")
        self.assertTrue(source, "签收页必须带 source（事件规范形指纹）")
        # 原文位（R115.4a）：事件原文（除 kind/packet_hash）逐键进本机工作台 ops。
        from page_ledger.index import PageIndex  # noqa: PLC0415
        index = PageIndex(self.page_root / "index.sqlite")
        try:
            ops = index.read_ops(evidence_pages[0]["page_id"])
        finally:
            index.close()
        for key in ("reason", "fid", "policy", "basis", "changes", "prev"):
            self.assertIn(key, ops, f"原文键 {key} 应在页 ops")
            self.assertEqual(ops[key], ev[key], f"原文键 {key} 逐值可对")
        self.assertEqual(len(self._manifest_of_batch(evidence_pages[0]["batch_id"])), 1,
                         "单页批应已收口落清单")
        self._assert_no_old_ledger_touch(counter, note="signoff 只写页")


class SignD0PageOnly(PageOnlyBase):
    """sign_d0（D0 自动签第二写入口）：只写页形态不发旧台账、不读旧账链。"""

    def test_sign_d0_emits_page_only(self) -> None:
        import signoff as so
        os.environ["SIH_EYE_OFFLINE"] = "1"
        pol = so.load_policy()
        before = so.repo_snapshot()
        self.assertTrue(before.get("facts"), "repo_snapshot 快照空（夹具失效）")
        after = copy.deepcopy(before)
        after["facts"]["GRA-02"]["gloss"] = "谁产出过什么，以账本为准。"
        self._mode_set()
        counter = self._probe()
        result = so.sign_d0(before, after, pol, self.signoff_ledger)
        counter["active"] = False
        self.assertEqual(result.get("decision"), "SIGNED", result.get("reason", ""))
        auto_pages = self._kind_pages("signoff_auto")
        self.assertEqual(len(auto_pages), 1, "只写页应恰落一张 signoff_auto 页")
        self._assert_no_old_ledger_touch(counter, note="sign_d0 只写页")


class ProductionRootAuthTests(PageOnlyBase):
    """R108.1 授权对齐：写「生产页根」与旧路写「生产库」同一枚旗同一语义。

    生产页根用**沙箱替身**（注入政策件文档把 [page.production] 指到沙箱对——
    写面判据经模式装载缝与本文档同源），绝不写真生产页根：
      - 沙箱仿制生产页根＋没旗 ⇒ 红停「生产页根红停未授权写」（写前拒，零落笔）；
      - 带旗 SIH_LEDGER_WRITE_AUTHORIZED=1 ⇒ 放行（gate 流真写一笔验页）；
      - 非生产沙箱页根＋没旗 ⇒ 不触旗照写（演练/测试口径不变）。
    """

    def _impersonate_production(self):
        """注入政策件文档：[page.production] 指到沙箱对（home=沙箱家，须在盘），
        模式一并写进本文档（读页＋只写页）——写面判据与本文档同源。"""
        import tomllib
        home = self.tmp / "declared-home"
        home.mkdir(exist_ok=True)
        pages = home / "pages"
        pages.mkdir(exist_ok=True)
        doc = tomllib.loads((REPO / "core" / "law" / "ledger-policy.toml").read_text(
            encoding="utf-8"))
        doc["page"]["production"]["home"] = str(home)
        doc["page"]["production"]["page_root"] = str(pages)
        doc["page"]["production"]["db_path"] = str(self.db)
        doc["page"]["mode"] = {"read_mode": "page_ledger",
                               "write_mode": "page_ledger_only",
                               "session_env": SESSION_MODE_ENV}
        from page_ledger import policy as page_policy  # noqa: PLC0415
        previous = page_policy.set_mode_policy_loader(lambda: doc)
        self.addCleanup(page_policy.set_mode_policy_loader, previous)
        os.environ["SIH_LEDGER_HOME"] = str(pages)
        # 仿制页根建锚（空账只允许 genesis）：与种子库同源迁移（探针窗口外）。
        migrate_old_ledger(db_path=self.db, root=pages,
                           archive_path=self.tmp / "archive-imp.ndjson")
        return pages

    def test_production_root_without_flag_is_red_before_any_write(self) -> None:
        pages = self._impersonate_production()
        counter = self._probe()
        with self.assertRaises(Exception) as ctx:
            er.append_ledger_row({"自检": "授权", "覆盖": "ok"})
        counter["active"] = False
        self.assertIn("生产页根红停未授权写", str(ctx.exception))
        self.assertIn("SIH_LEDGER_WRITE_AUTHORIZED", str(ctx.exception))
        gate_pages = [page for page in PageStore(pages).iter_pages()
                      if page.get("kind") == "gate_run"]
        self.assertEqual(gate_pages, [], "红停前不许落任何业务页")
        self.assertEqual(_sha256_file(self.db), self.db_sha_before, "旧库一字不动")

    def test_production_root_with_flag_writes(self) -> None:
        pages = self._impersonate_production()
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        row = er.append_ledger_row({"自检": "有旗放行", "覆盖": "ok"})
        gate_pages = [page for page in PageStore(pages).iter_pages()
                      if page.get("kind") == "gate_run"]
        self.assertEqual(len(gate_pages), 1, "有旗应放行并落一张 gate_run 页")
        self.assertEqual(gate_pages[0]["public"]["commit"], row["commit"])

    def test_sandbox_root_without_flag_is_untouched(self) -> None:
        """非生产页根（普通沙箱）不触旗：没旗照写（演练/测试口径不变）。"""
        self._mode_set()
        row = er.append_ledger_row({"自检": "沙箱不触旗", "覆盖": "ok"})
        self.assertEqual(len(self._kind_pages("gate_run")), 1, "沙箱页根没旗照写")


class EmitFaceAuthSinkTests(PageOnlyBase):
    """R115.3 授权关下沉：**任何**页发射面写生产页根都须带旗——写页之前红、零落笔。

    三个曾被点名的旁路面（work_dispatch／work_result／sign_d0 页-only 分支）与
    writer.emit 直发全部过同一道闸（ensure_root_write_authorized）。生产对＝沙箱
    替身（注入政策件文档），绝不写真生产页根。
    """

    def _impersonate_production(self):
        import tomllib
        home = self.tmp / "declared-home-sink"
        home.mkdir(exist_ok=True)
        pages = home / "pages"
        pages.mkdir(exist_ok=True)
        doc = tomllib.loads((REPO / "core" / "law" / "ledger-policy.toml").read_text(
            encoding="utf-8"))
        doc["page"]["production"]["home"] = str(home)
        doc["page"]["production"]["page_root"] = str(pages)
        doc["page"]["production"]["db_path"] = str(self.db)
        doc["page"]["mode"] = {"read_mode": "page_ledger",
                               "write_mode": "page_ledger_only",
                               "session_env": SESSION_MODE_ENV}
        from page_ledger import policy as page_policy  # noqa: PLC0415
        previous = page_policy.set_mode_policy_loader(lambda: doc)
        self.addCleanup(page_policy.set_mode_policy_loader, previous)
        os.environ["SIH_LEDGER_HOME"] = str(pages)
        migrate_old_ledger(db_path=self.db, root=pages,
                           archive_path=self.tmp / "archive-sink.ndjson")
        return pages

    def _assert_zero_pages(self, pages: Path, note: str) -> None:
        kinds = [page.get("kind") for page in PageStore(pages).iter_pages()]
        self.assertEqual([k for k in kinds if k != "genesis"], [],
                         f"{note}：零落笔（genesis 除外，实际 {kinds}）")

    def test_work_dispatch_emit_red_without_flag(self) -> None:
        pages = self._impersonate_production()
        emit_ctx = {"work_key": "wk:sink", "intent_id": "i", "goal": "g",
                    "action": "a", "rerun_of": ""}
        lease_row = {"lease_id": "ls-sink", "sealed_at": "2026-12-08T00:10:00Z"}
        with self.assertRaises(Exception) as ctx:
            taskbook_mod._work_emit_dispatch(emit_ctx, lease_row=lease_row,
                                             run_id="run-sink",
                                             ts="2026-12-08T00:10:00Z",
                                             policy=self.taskbook_policy)
        self.assertIn("生产页根红停未授权写", str(ctx.exception))
        self._assert_zero_pages(pages, "work_dispatch 无旗")

    def test_writer_emit_direct_red_without_flag(self) -> None:
        """writer.emit 直发（复核探针 Q4 的形态）＝同一道闸、写页之前红。"""
        from page_ledger import writer as page_writer  # noqa: PLC0415
        pages = self._impersonate_production()
        page_policy = page_writer._mode_policy_doc()
        with self.assertRaises(Exception) as ctx:
            page_writer.emit(root=pages, kind="gate_run", entity_key="c" * 40,
                             semantic_key={"commit": "c" * 40, "gates_sha": "e" * 16},
                             decision={"dirty": False, "gates": {}},
                             payload={"commit": "c" * 40, "dirty": False,
                                      "gates": {}, "gates_sha": "e" * 16},
                             refs=["commit:" + "c" * 40], by="gate", via="probe",
                             batch_id="batch:gate:x", ts="2026-12-08T00:11:00Z",
                             policy=page_policy)
        self.assertIn("生产页根红停未授权写", str(ctx.exception))
        self._assert_zero_pages(pages, "writer.emit 直发无旗")

    def test_sign_d0_page_only_emit_red_without_flag(self) -> None:
        import signoff as so
        os.environ["SIH_EYE_OFFLINE"] = "1"
        pol = so.load_policy()
        before = so.repo_snapshot()
        after = copy.deepcopy(before)
        after["facts"]["GRA-02"]["gloss"] = "授权关下沉考题。"
        pages = self._impersonate_production()
        with self.assertRaises(Exception) as ctx:
            so.sign_d0(before, after, pol, self.signoff_ledger)
        self.assertIn("生产页根红停未授权写", str(ctx.exception))
        self._assert_zero_pages(pages, "sign_d0 无旗")

    def test_emit_many_red_without_flag(self) -> None:
        from page_ledger import writer as page_writer  # noqa: E402
        pages = self._impersonate_production()
        page_policy = page_writer._mode_policy_doc()
        draft = {"kind": "gate_run", "entity_key": "c" * 40,
                 "semantic_key": {"commit": "c" * 40, "gates_sha": "e" * 16},
                 "decision": {"dirty": False, "gates": {}},
                 "payload": {"commit": "c" * 40, "dirty": False, "gates": {},
                             "gates_sha": "e" * 16},
                 "refs": [], "by": "gate", "via": "probe",
                 "batch_id": "batch:gate:y", "ts": "2026-12-08T00:12:00Z"}
        with self.assertRaises(Exception) as ctx:
            page_writer.emit_many(root=pages, drafts=[draft], policy=page_policy)
        self.assertIn("生产页根红停未授权写", str(ctx.exception))
        self._assert_zero_pages(pages, "emit_many 无旗")


class WorkKeyPageProof(PageOnlyBase):
    """R108.2 work_key 证明：带 work_key 的行必有对应 work_dispatch 页——机制证。

    dispatch 流的构造次序（py/taskbook.py，AST 机械核）：work 闸 pass ⇒ **先发
    work_dispatch 页（发射红＝整单回滚，行不落）**，行才带 work_key；闸关/页写关
    ⇒ 闸为 None ⇒ 行不带 work_key。故「行带 key 而页缺」在构造上不可能。
    """

    def test_dispatch_emits_page_before_row_carries_work_key(self) -> None:
        import ast as _ast
        source = (REPO / "py" / "taskbook.py").read_text(encoding="utf-8")
        tree = _ast.parse(source)
        funcs = [node for node in tree.body
                 if isinstance(node, _ast.FunctionDef) and node.name == "dispatch"]
        self.assertEqual(len(funcs), 1, "dispatch 应恰一个")
        fn = funcs[0]

        def dotted(node):  # noqa: ANN202
            parts = []
            while isinstance(node, _ast.Attribute):
                parts.append(node.attr)
                node = node.value
            if isinstance(node, _ast.Name):
                parts.append(node.id)
            return ".".join(reversed(parts))

        def innermost_if(node):  # noqa: ANN202 含 node 的最内层 If（AST 父链现算）
            spans = [candidate for candidate in _ast.walk(fn)
                     if isinstance(candidate, _ast.If)
                     and candidate.lineno <= node.lineno
                     and (candidate.end_lineno or 0) >= node.lineno
                     and candidate is not node]
            return max(spans, key=lambda c: c.lineno) if spans else None

        emit_calls = [n for n in _ast.walk(fn) if isinstance(n, _ast.Call)
                      and dotted(n.func) == "_work_emit_dispatch"]
        key_assigns = [n for n in _ast.walk(fn) if isinstance(n, _ast.Assign)
                       and any(isinstance(t, _ast.Subscript)
                               and getattr(t.value, "id", "") == "row"
                               and getattr(t.slice, "value", "") == "work_key"
                               for t in n.targets)]
        appends = [n for n in _ast.walk(fn) if isinstance(n, _ast.Call)
                   and dotted(n.func) == "append_run_event"]
        self.assertEqual(len(emit_calls), 1, "dispatch 应恰一个 work_dispatch 发射点")
        self.assertEqual(len(key_assigns), 1, "dispatch 应恰一处行带 work_key")
        self.assertEqual(len(appends), 1, "dispatch 应恰一个落账点")
        self.assertLess(emit_calls[0].lineno, key_assigns[0].lineno,
                        "work_dispatch 页必须先于行落（发射红＝回滚无行）")
        self.assertLess(emit_calls[0].lineno, appends[0].lineno,
                        "页发射必须在落账之前（页缺即无行——不变量的构造根据）")
        # 发射点与行 key 同受「闸 pass」管辖：两处的最内层 If 判同一 verdict pass。
        for node, label in ((emit_calls[0], "发射点"), (key_assigns[0], "行 key")):
            guard = innermost_if(node)
            self.assertIsNotNone(guard, f"{label} 应在闸分支内")
            test_src = _ast.get_source_segment(source, guard.test) or ""
            self.assertIn("verdict", test_src, f"{label} 的守卫应判闸 verdict")
            self.assertIn('"pass"', test_src, f"{label} 的守卫应判 verdict==pass")


if __name__ == "__main__":
    unittest.main()
