#!/usr/bin/env python3
"""适配器双写考题面（test_page_ledger_adapters）——F 席验收口径（spec §11 双写面）。

六型：
  一、开关缺省 off：gate/lease/taskbook 三适配器旧行为一字不变（DB 行照落、旧账
      文件字节不变、SIH_LEDGER_HOME 零新页）；
  二、开关 on（SIH_PAGE_LEDGER∈{"1","on","true"}）：三适配器 DB 落行后各双写一页
      （gate_run／lease_event／taskbook_run），批号取 SIH_BATCH_ID，页面可过
      verify-pages，整链（清单＋检查点）可过 verify --require-checkpoint；
  三、只读投影 read_pages_for_stream：三流投影键面/值面对表（默认读面不切换）；
  四、缺省批号：无 SIH_BATCH_ID ⇒ batch:shadow:<SIH_SESSION_ID 或 pid-…>；
  五、失败关闭：缺 SIH_LEDGER_HOME 即抛（DB 行已落——双写失败不许静默吞）；
      敏感非空而缺抽屉根/钥即抛；敏感全空 ⇒ 不建抽屉不承诺照常落页；
  六、旧读法零回红：开关 off 下 load_ledger／load_runs 读路径照旧。

跑法：`cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_adapters`
库路一律 SIH_LEDGER_DB 指临时库；页根/抽屉根一律临时目录——不写 ~/.sih、不碰生产库、
旧账文件（core/law/*.ndjson）一字不改（只读史）。DB 行数断言一律用「基线＋增量」
（首次触库会自动导入旧 ndjson，绝对数不是常量）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11（F 席）→ 本件。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import enforcement_registry as er  # noqa: E402
import lease  # noqa: E402
import ledgerdb  # noqa: E402
import taskbook  # noqa: E402
from page_ledger import cli, dag, writer  # noqa: E402
from page_ledger.drawer import Drawer, verify_commitment  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
from page_ledger.manifest import build_manifest  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
from tests.test_page_ledger_e2e import run_cli  # noqa: E402

LEASE_POLICY_PATH = REPO / "core" / "law" / "lease-policy.toml"
TASKBOOK_POLICY_PATH = REPO / "core" / "law" / "taskbook-policy.toml"
DEFAULT_LEDGER_GATE = REPO / "core" / "law" / "gate-ledger.ndjson"
DEFAULT_LEDGER_LEASE = REPO / "core" / "law" / "lease.ndjson"
DEFAULT_LEDGER_RUNS = REPO / "core" / "law" / "taskbook-runs.ndjson"
KEY = "ab" * 32

ENV_KEYS = ("SIH_LEDGER_DB", "SIH_PAGE_LEDGER", "SIH_LEDGER_HOME", "SIH_BATCH_ID",
            "SIH_SESSION_ID", "SIH_DRAWER_KEY", "SIH_DRAWER_ROOT",
            "SIH_DRAWER_KEY_FILE")


class AdapterBase(unittest.TestCase):
    """共用夹具：临时库/页根/抽屉根，全部经环境指路；收尾逐键还原环境。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-adapt-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"
        self.page_root = self.tmp / "pageroot"
        self.drawer_root = self.tmp / "drawer"
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        self.addCleanup(self._restore_env)
        self.setenv("SIH_LEDGER_DB", str(self.db))
        self.lease_policy = lease.load_policy(LEASE_POLICY_PATH)
        self.taskbook_policy = taskbook.load_policy(TASKBOOK_POLICY_PATH)

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def setenv(self, key: str, value: str | None) -> None:
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value

    def flag_on(self) -> None:
        self.setenv("SIH_PAGE_LEDGER", "1")
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))
        self.setenv("SIH_BATCH_ID", "batch:adapt-1")
        self.setenv("SIH_DRAWER_KEY", KEY)
        self.setenv("SIH_DRAWER_ROOT", str(self.drawer_root))

    def flag_off(self) -> None:
        for key in ("SIH_PAGE_LEDGER", "SIH_LEDGER_HOME", "SIH_BATCH_ID",
                    "SIH_SESSION_ID", "SIH_DRAWER_KEY", "SIH_DRAWER_ROOT",
                    "SIH_DRAWER_KEY_FILE"):
            self.setenv(key, None)

    def db_count(self, stream: str) -> int:
        """当前临时库某流行数（直连底座；表不在先建——空表＝0）。"""
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, pol)
        try:
            ledgerdb.init_db(conn)
            return ledgerdb.count_events(conn, stream)
        finally:
            conn.close()

    # ── 页根读数 ──────────────────────────────────────────────────────────
    def page_count(self) -> int:
        pages_dir = self.page_root / "pages"
        if not pages_dir.is_dir():
            return 0
        return sum(1 for entry in pages_dir.iterdir() if entry.is_file())

    def all_pages(self) -> list[dict]:
        return list(PageStore(self.page_root).iter_pages())

    def seed_genesis(self) -> None:
        """给页根先落 genesis（迁移空库）——双写前提（空账只允许 genesis）。"""
        if not self.db.is_file():  # 旧库未建：先落一只空库（迁移读零行）
            pol = ledgerdb.load_policy()
            conn = ledgerdb.connect(self.db, pol)
            try:
                ledgerdb.init_db(conn)
            finally:
                conn.close()
        migrate_old_ledger(db_path=self.db, root=self.page_root,
                           archive_path=self.tmp / "archive.ndjson")

    # ── 旧账草稿 ──────────────────────────────────────────────────────────
    def lease_draft(self, lease_id: str, event: str = "sealed", *,
                    worktree: str = "/tmp/wt-adapt", note: str = "适配器考题") -> dict:
        return {"lease_id": lease_id, "event": event, "ts": "2026-12-03T00:00:00Z",
                "branch": "law/adapt", "base_commit": "0" * 40,
                "worktree": worktree, "holder": "test",
                "sealed_at": "2026-12-03T00:00:00Z", "run_id": "run-adapt",
                "note": note}

    def run_draft(self, run_id: str, event: str = "dispatched") -> dict:
        return {"run_id": run_id, "event": event, "ts": "2026-12-03T00:01:00Z",
                "spec_path": "/tmp/spec-adapt.md", "spec_sha256": "f" * 64,
                "branch": "law/adapt", "worktree": "/tmp/wt-adapt",
                "backend": "local", "seat": "G", "session_pid": 424242,
                "output_file": "/tmp/out-adapt.md", "note": "适配器考题",
                "steps": []}


class FlagOff(AdapterBase):
    """型一/六：缺省 off——旧行为一字不变、零新页。"""

    def test_10_gate_off_no_pages_and_legacy_file_untouched(self) -> None:
        self.flag_off()
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))  # 页根在也不许写
        before_file = DEFAULT_LEDGER_GATE.read_bytes()
        er.load_ledger(er.LEDGER)  # 首读触发旧账自动导入，取基线
        baseline = self.db_count("gate")
        row = er.append_ledger_row({"自检": "ok", "覆盖": "ok"})
        self.assertEqual(sorted(row), ["commit", "dirty", "gates", "gates_sha", "ts"])
        self.assertEqual(DEFAULT_LEDGER_GATE.read_bytes(), before_file,
                         "旧门禁账文件被改（它该是只读史）")
        self.assertEqual(self.page_count(), 0, "开关 off 却写了页")
        self.assertEqual(self.db_count("gate"), baseline + 1, "DB 行照落")

    def test_11_lease_off_no_pages(self) -> None:
        self.flag_off()
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))
        before = DEFAULT_LEDGER_LEASE.read_bytes()
        row = lease.append_event(self.lease_draft("ls-off-1"), DEFAULT_LEDGER_LEASE,
                                 self.lease_policy)
        self.assertEqual(row["lease_id"], "ls-off-1")
        self.assertEqual(DEFAULT_LEDGER_LEASE.read_bytes(), before)
        self.assertEqual(self.page_count(), 0)

    def test_12_taskbook_off_no_pages(self) -> None:
        self.flag_off()
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))
        before = DEFAULT_LEDGER_RUNS.read_bytes()
        row = taskbook.append_run_event(self.run_draft("r-off-1"),
                                        DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.assertEqual(row["run_id"], "r-off-1")
        self.assertEqual(DEFAULT_LEDGER_RUNS.read_bytes(), before)
        self.assertEqual(self.page_count(), 0)

    def test_13_off_read_path_unchanged(self) -> None:
        """旧读法零回红：DB 写入后 load_ledger／load_runs 照旧读回。"""
        self.flag_off()
        er.append_ledger_row({"自检": "ok"})
        rows = er.load_ledger(er.LEDGER)
        self.assertTrue(any(r.get("gates") == {"自检": "ok"} for r in rows))
        lease.append_event(self.lease_draft("ls-off-2"), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        lease_rows, problems = lease.load_ledger(DEFAULT_LEDGER_LEASE,
                                                 self.lease_policy)
        self.assertEqual(problems, [])
        self.assertTrue(any(r.get("lease_id") == "ls-off-2" for r in lease_rows))
        taskbook.append_run_event(self.run_draft("r-off-2"), DEFAULT_LEDGER_RUNS,
                                  self.taskbook_policy)
        runs, problems = taskbook.load_runs(DEFAULT_LEDGER_RUNS,
                                            self.taskbook_policy)
        self.assertEqual(problems, [])
        self.assertTrue(any(r.get("run_id") == "r-off-2" for r in runs))


class FlagOn(AdapterBase):
    """型二/三/四/五：开关 on——双写、投影、缺省批号、失败关闭。"""

    def test_20_gate_dual_write_and_page_verifiable(self) -> None:
        self.flag_on()
        self.seed_genesis()
        row = er.append_ledger_row({"自检": "ok", "覆盖": "ok"})
        self.assertEqual(self.page_count(), 2, "genesis＋本次门禁页")
        gate_pages = [p for p in self.all_pages() if p["kind"] == "gate_run"]
        self.assertEqual(len(gate_pages), 1)
        page = gate_pages[0]
        self.assertEqual(page["public"]["commit"], row["commit"])
        self.assertEqual(page["public"]["gates_sha"], row["gates_sha"])
        self.assertEqual(page["public"]["gates"], {"自检": "ok", "覆盖": "ok"})
        self.assertEqual(page["batch_id"], "batch:adapt-1")
        self.assertEqual(page["by"], "gate")
        self.assertEqual(page["via"], "gates.py")
        self.assertEqual(sorted(page["refs"]),
                         sorted([f"commit:{row['commit']}",
                                 f"gates_sha:{row['gates_sha']}"]))
        self.assertNotIn("commitment", page, "gate 无敏感面 ⇒ 无承诺")
        code, detail = run_cli(["verify-pages", "--root", str(self.page_root)])
        self.assertEqual(code, 0, detail)

    def test_21_lease_dual_write_sensitive_drawer_disclosure(self) -> None:
        self.flag_on()
        self.seed_genesis()
        draft = self.lease_draft("ls-on-1")
        row = lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row["lease_id"], "ls-on-1")
        page = next(p for p in self.all_pages() if p["kind"] == "lease_event")
        self.assertEqual(page["public"]["lease_id"], "ls-on-1")
        self.assertEqual(page["public"]["event"], "sealed")
        self.assertEqual(page["entity_key"], "ls-on-1")
        self.assertRegex(page["semantic_id"], r"^sid:[0-9a-f]{64}$")
        self.assertIn("commitment", page)
        drawer = Drawer(self.drawer_root, bytes.fromhex(KEY))
        disclosed = drawer.disclose(page["content_ref"])
        self.assertEqual(disclosed["payload"], {"worktree": "/tmp/wt-adapt",
                                                "note": "适配器考题"})
        self.assertEqual(disclosed["commitment"], page["commitment"])
        self.assertTrue(verify_commitment(page["commitment"], disclosed["payload"],
                                          disclosed["salt_hex"]))

    def test_22_taskbook_dual_write(self) -> None:
        self.flag_on()
        self.seed_genesis()
        row = taskbook.append_run_event(self.run_draft("r-on-1"),
                                        DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.assertEqual(row["run_id"], "r-on-1")
        page = next(p for p in self.all_pages() if p["kind"] == "taskbook_run")
        self.assertEqual(page["public"]["run_id"], "r-on-1")
        self.assertEqual(page["public"]["seat"], "G")
        self.assertEqual(sorted(page["refs"]),
                         sorted(["run:r-on-1", f"spec:{'f' * 64}"]))
        self.assertEqual(page["by"], "taskbook")

    def test_23_read_pages_for_stream_projections(self) -> None:
        self.flag_on()
        self.seed_genesis()
        gate_row = er.append_ledger_row({"自检": "ok"})
        lease_row = lease.append_event(self.lease_draft("ls-on-3"),
                                       DEFAULT_LEDGER_LEASE, self.lease_policy)
        run_row = taskbook.append_run_event(self.run_draft("r-on-3"),
                                            DEFAULT_LEDGER_RUNS,
                                            self.taskbook_policy)
        gate_rows = er.read_pages_for_stream("gate")
        self.assertEqual(len(gate_rows), 1)
        self.assertEqual(gate_rows[0]["commit"], gate_row["commit"])
        self.assertEqual(gate_rows[0]["gates_sha"], gate_row["gates_sha"])
        self.assertEqual(gate_rows[0]["ts"], gate_row["ts"])
        self.assertIn("page_id", gate_rows[0])
        lease_rows = lease.read_pages_for_stream("lease")
        self.assertEqual(lease_rows[0]["lease_id"], lease_row["lease_id"])
        self.assertEqual(lease_rows[0]["event"], "sealed")
        self.assertNotIn("worktree", lease_rows[0], "敏感面不进投影")
        run_rows = taskbook.read_pages_for_stream("taskbook-runs")
        self.assertEqual(run_rows[0]["run_id"], run_row["run_id"])
        with self.assertRaises(PageLedgerError):
            er.read_pages_for_stream("signoffs")  # 流越三流闭集即拒

    def test_24_full_chain_manifest_checkpoint_verify(self) -> None:
        """双写三页 → 清单 → CLI 检查点 → verify／reconcile 全绿。"""
        self.flag_on()
        self.seed_genesis()
        er.append_ledger_row({"自检": "ok"})
        lease.append_event(self.lease_draft("ls-on-4"), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        taskbook.append_run_event(self.run_draft("r-on-4"), DEFAULT_LEDGER_RUNS,
                                  self.taskbook_policy)
        pages = self.all_pages()
        batch_pages = [p for p in pages if p.get("batch_id") == "batch:adapt-1"]
        self.assertEqual(len(batch_pages), 3)
        store = PageStore(self.page_root, policy=load_policy())
        manifest = build_manifest(
            batch_id="batch:adapt-1", pages_in_batch=batch_pages,
            parents=[dag.heads(pages)[0]], by="integrator",
            via="page_ledger adapt", ts="2026-12-03T00:02:00Z",
            policy=load_policy())
        path = store.write(manifest)
        index = PageIndex(self.page_root / "index.sqlite")
        try:
            index.upsert(manifest, str(path))
        finally:
            index.close()
        code, detail = run_cli(["checkpoint", "--root", str(self.page_root),
                                "--by", "integrator", "--via", "page_ledger-adapt"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["verify", "--root", str(self.page_root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["reconcile", "--root", str(self.page_root)])
        self.assertEqual(code, 0, detail)

    def test_25_default_batch_id_shadow(self) -> None:
        self.flag_on()
        self.setenv("SIH_BATCH_ID", None)
        self.setenv("SIH_SESSION_ID", "sess-abc")
        self.seed_genesis()
        er.append_ledger_row({"自检": "ok"})
        batches = {p["batch_id"] for p in self.all_pages()
                   if p["kind"] == "gate_run"}
        self.assertEqual(batches, {"batch:shadow:sess-abc"})
        self.setenv("SIH_SESSION_ID", None)
        er.append_ledger_row({"自检": "ok"})
        batches = {p["batch_id"] for p in self.all_pages()
                   if p["kind"] == "gate_run"}
        self.assertEqual(len(batches), 2)
        self.assertTrue(any(b == "batch:shadow:sess-abc" for b in batches))
        self.assertTrue(any(b.startswith("batch:shadow:pid-") for b in batches),
                        batches)
        # shadow_batch_id 直接负例：SIH_BATCH_ID 不带 batch: 前缀即拒。
        with self.assertRaises(PageLedgerError):
            writer.shadow_batch_id({"SIH_BATCH_ID": "not-batch-prefixed"})
        self.assertEqual(writer.shadow_batch_id({"SIH_BATCH_ID": "batch:x"}), "batch:x")

    def test_26_missing_page_home_fail_closed(self) -> None:
        self.flag_on()
        self.setenv("SIH_LEDGER_HOME", None)
        er.load_ledger(er.LEDGER)  # 首读触发旧账自动导入，取基线
        baseline = self.db_count("gate")
        with self.assertRaises(PageLedgerError):
            er.append_ledger_row({"自检": "ok"})
        self.assertEqual(self.db_count("gate"), baseline + 1,
                         "DB 行已落（双写失败不许静默吞，也不回滚旧账）")
        self.assertEqual(self.page_count(), 0)

    def test_27_missing_drawer_key_fail_closed(self) -> None:
        self.flag_on()
        self.setenv("SIH_DRAWER_KEY", None)
        self.setenv("SIH_DRAWER_ROOT", None)
        self.seed_genesis()
        lease.load_ledger(DEFAULT_LEDGER_LEASE, self.lease_policy)  # 基线（含自动导入）
        baseline = self.db_count("lease")
        with self.assertRaises(PageLedgerError):
            lease.append_event(self.lease_draft("ls-on-5"), DEFAULT_LEDGER_LEASE,
                               self.lease_policy)  # note 非空 ⇒ 必须有抽屉
        self.assertEqual(self.page_count(), 1, "拒写不落页（账上仍只有 genesis）")
        self.assertEqual(self.db_count("lease"), baseline + 1,
                         "DB 行已落（fail-closed 不吞）")

    def test_28_empty_sensitive_needs_no_drawer(self) -> None:
        self.flag_on()
        self.setenv("SIH_DRAWER_KEY", None)
        self.setenv("SIH_DRAWER_ROOT", None)
        self.seed_genesis()
        draft = self.lease_draft("ls-on-6", worktree="", note="")
        row = lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row["lease_id"], "ls-on-6")
        page = next(p for p in self.all_pages() if p["kind"] == "lease_event"
                    and p["public"]["lease_id"] == "ls-on-6")
        self.assertNotIn("commitment", page, "敏感全空 ⇒ 不承诺")
        self.assertNotIn("content_ref", page)


if __name__ == "__main__":
    unittest.main()
