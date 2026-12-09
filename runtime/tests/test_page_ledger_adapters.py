#!/usr/bin/env python3
"""适配器双写考题面（test_page_ledger_adapters）——v1 §11 双写面＋v2 §2 脱敏面。

六型：
  一、开关缺省 off：gate/lease/taskbook 三适配器旧行为一字不变（DB 行照落、旧账
      文件字节不变、SIH_LEDGER_HOME 零新页）；
  二、开关 on（SIH_PAGE_LEDGER∈{"1","on","true"}）：三适配器 DB 落行后各双写一页
      （gate_run／lease_event／taskbook_run）——v2 脱敏：页只写公开字段＋refs，
      操作字段进本机工作台 ops，页面零承诺；批键＝业务批（gate 单行批／
      batch:lease:<lid>／batch:run:<run_id>）；gate 行后自动收口落清单；
  三、只读投影 read_pages_for_stream：三流投影键面/值面对表（默认读面不切换）；
  四、整链：双写页＋批清单（gate 行后自动＋lease 终局行后＋run 收口）→ 检查点 →
      verify --require-checkpoint ＋ 影子 reconcile（--db 两本对表）全绿；
  五、失败关闭：缺 SIH_LEDGER_HOME 即抛（DB 行已落——双写失败不许静默吞）；
  六、旧读法零回红：开关 off 下 load_ledger／load_runs 读路径照旧。

跑法：`cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_adapters`
库路一律 SIH_LEDGER_DB 指临时库；页根一律临时目录——不写 ~/.sih、不碰生产库、
旧账文件（core/law/*.ndjson）一字不改（只读史）。DB 行数断言一律用「基线＋增量」
（首次触库会自动导入旧 ndjson，绝对数不是常量）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11（F 席）→ 本件
→ 用户裁定 2026-12-03「只脱敏，不锁」（v2 §2／§4，A2 席）→ 本件 v2 面。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / "py"))
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

from _shared_lock import shared_test_lock  # noqa: E402

import enforcement_registry as er  # noqa: E402
# 待开口：enforcement-registry 的函数级读面无命令口——CLI 注册表
# 「enforcement-registry」行只有 scan／stats／verify／--staged 四口，
# 且都只认本仓；待设备开口「可传仓根与账路的命令口」。
import lease  # noqa: E402
# 待开口：lease 的函数级读面（load_policy／load_ledger／seal／renew／cancel／
# derive／append_event 等）无命令口——CLI 注册表「lease」行只有 status／renew／
# cancel／sweep 四口，且都只认本仓（无 --repo 参数）；待设备开口
# 「可指定账路/仓位的命令口」。
import ledgerdb  # noqa: E402
# 待开口：ledgerdb 的函数级读面（load_policy／connect／init_db／append_event／
# count_events／iter_events／verify_chain）无命令口——CLI 注册表「ledgerdb」行
# 只有 init／import／verify 三口（且账路只认本仓默认库）；待设备开口
# 「可指定账路的读写命令口」。
import taskbook  # noqa: E402
# 待开口：taskbook 的函数级读面（dispatch／collect／cancel／runs 已有登记命令口，
# 本文件已改经 boot.call；其余 load_policy／append_run_event／load_runs／
# summarize_runs／dispatch 的假后端注入无命令口）——待设备开口
# 「可注入替身后端／可指定账路的命令口」。
from page_ledger import writer  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.migrate import freeze as freeze_old_ledger  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
from tests.test_page_ledger_e2e import run_cli  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
from tests._ledger_mode import ModeSwitch  # noqa: E402

LEASE_POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"
TASKBOOK_POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"
DEFAULT_LEDGER_GATE = PATHS.get("gate_ledger")
DEFAULT_LEDGER_LEASE = PATHS.get("lease")
DEFAULT_LEDGER_RUNS = PATHS.get("taskbook_runs")
KEY = "ab" * 32

ENV_KEYS = ("SIH_LEDGER_DB", "SIH_PAGE_LEDGER", "SIH_LEDGER_HOME", "SIH_BATCH_ID",
            "SIH_SESSION_ID", "SIH_DRAWER_KEY", "SIH_DRAWER_ROOT",
            "SIH_DRAWER_KEY_FILE")


class AdapterBase(unittest.TestCase):
    """共用夹具：临时库/页根/抽屉根，全部经环境指路；收尾逐键还原环境。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._lock_ctx = shared_test_lock()
        cls._lock_ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._lock_ctx.__exit__(None, None, None)

    def setUp(self) -> None:
        # macOS 的 /var 是符号链接；迁移输入护栏要求父链全为真实目录。
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-adapt-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"
        self.page_root = self.tmp / "pageroot"
        self.drawer_root = self.tmp / "drawer"
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        # 模式开关（沙箱政策件；旧旗已作废——见 runtime/tests/_ledger_mode.py）。
        self._mode_switch = ModeSwitch()
        self.addCleanup(self._mode_switch.close)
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
        """双写开着——模式判据走**沙箱政策件**的 [page.mode] 段（旧旗 SIH_PAGE_LEDGER 已作废）。"""
        self._mode_switch.on()
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))
        self.setenv("SIH_BATCH_ID", "batch:adapt-1")
        self.setenv("SIH_DRAWER_KEY", KEY)
        self.setenv("SIH_DRAWER_ROOT", str(self.drawer_root))

    def flag_off(self) -> None:
        self._mode_switch.off()      # 模式回缺省（旧旗已作废）
        for key in ("SIH_LEDGER_HOME", "SIH_BATCH_ID",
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

    def freeze_ledger(self) -> dict:
        """诚实门（W3）绿账前提：旧库→档案→cutover 页（立即收口＋贴检查点）。

        时序口径＝真实搬账顺序：**先让旧账 legacy 行导入旧库**（第一次读/写触发），
        再 freeze（legacy 归档案面），**之后**的业务行归活动面（须条条有页）。
        这避免两个方向的假红：冻结太晚⇒活动面里页在账而旧库缺页；冻结太早⇒
        legacy 行在冻结后才出现，被当成 live 行无页。
        档案落旧库同目录 archive/（verify 缺省候选面）。
        """
        er.load_ledger(er.LEDGER)                                  # gate legacy 导入
        lease.load_ledger(DEFAULT_LEDGER_LEASE, self.lease_policy)  # lease legacy 导入
        taskbook.load_runs(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        with mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"}):
            return freeze_old_ledger(db_path=self.db, root=self.page_root, by="moc")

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
    """型二/三/四/五：开关 on——脱敏双写（public＋ops）、业务批键、投影、失败关闭。"""

    def test_20_gate_dual_write_and_page_verifiable(self) -> None:
        # 模式开关（沙箱政策件；旧旗已作废——见 runtime/tests/_ledger_mode.py）。
        self.flag_on()
        self.seed_genesis()
        row = er.append_ledger_row({"自检": "ok", "覆盖": "ok"})
        # genesis＋本次门禁页＋单行批清单（gate 行后自动收口）＋合并检查点。
        # 100→1 后每批收口多一张合并检查点（close_batch 收口即贴封条），故为 4。
        self.assertEqual(self.page_count(), 4)
        gate_pages = [p for p in self.all_pages() if p["kind"] == "gate_run"]
        self.assertEqual(len(gate_pages), 1)
        page = gate_pages[0]
        self.assertEqual(page["public"]["commit"], row["commit"])
        self.assertEqual(page["public"]["gates_sha"], row["gates_sha"])
        self.assertEqual(page["public"]["gates"], {"自检": "ok", "覆盖": "ok"})
        self.assertEqual(page["batch_id"], er.gate_batch_key(row),
                         "gate 页批键＝每行一批（ts＋门表指纹＋行指纹）")
        self.assertEqual(page["by"], "gate")
        self.assertEqual(page["via"], "gates.py")
        self.assertEqual(sorted(page["refs"]),
                         sorted([f"commit:{row['commit']}",
                                 f"gates_sha:{row['gates_sha']}"]))
        self.assertNotIn("commitment", page, "v2 脱敏 ⇒ 页面零承诺")
        manifests = [p for p in self.all_pages() if p["kind"] == "batch_manifest"]
        self.assertEqual(len(manifests), 1, "gate 行后 close_batch 恰一份清单")
        code, detail = run_cli(["verify-pages", "--root", str(self.page_root)])
        self.assertEqual(code, 0, detail)

    def test_21_lease_dual_write_public_plus_ops(self) -> None:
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
        # v2 脱敏：公开恰六键；操作字段只进本机工作台 ops；页面零承诺。
        self.assertEqual(sorted(page["public"]),
                         sorted(["lease_id", "event", "branch", "base_commit",
                                 "holder", "run_id"]))
        self.assertNotIn("commitment", page)
        self.assertNotIn("content_ref", page)
        self.assertEqual(page["batch_id"], writer.batch_key_lease("ls-on-1"))
        # R108.2 不丢字段：note 原文随 ops 走（逐键可对）。
        self.assertEqual(writer.read_ops(self.page_root, page["page_id"]),
                         {"worktree": "/tmp/wt-adapt",
                          "sealed_at": "2026-12-03T00:00:00Z",
                          "note": "适配器考题"})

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
        self.assertEqual(page["batch_id"], writer.batch_key_run("r-on-1"))
        # R108.2 不丢字段：note/steps 原文随 ops 走（逐键可对）。
        self.assertEqual(sorted(writer.read_ops(self.page_root, page["page_id"])),
                         sorted(["spec_path", "worktree", "output_file",
                                 "session_pid", "note", "steps"]))
        self.assertEqual(
            writer.read_ops(self.page_root, page["page_id"])["session_pid"], 424242)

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
        self.assertNotIn("worktree", lease_rows[0], "public 投影不含操作字段")
        run_rows = taskbook.read_pages_for_stream("taskbook-runs")
        self.assertEqual(run_rows[0]["run_id"], run_row["run_id"])
        with self.assertRaises(PageLedgerError):
            er.read_pages_for_stream("signoffs")  # 流越三流闭集即拒

    def test_24_full_chain_manifest_checkpoint_verify_reconcile(self) -> None:
        """双写页＋业务批清单（gate 行后／lease 终局行后／run 收口）→ 检查点 →
        verify --require-checkpoint ＋影子 reconcile（--db 两本对表）全绿。"""
        self.flag_on()
        self.seed_genesis()
        # 诚实门（W3）：先冻结切正（旧库全部 legacy 行→档案＋cutover 页＋收口＋贴封条）。
        # 冻结在全部业务页之前 ⇒ 之后落的每行旧库 live 行都有页，对表零差。
        self.freeze_ledger()
        er.append_ledger_row({"自检": "ok"})
        lid = "ls-on-4"
        lease.append_event(self.lease_draft(lid), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        # 终局行（returned）后批收口：清单盖住 sealed＋returned 两页。
        lease.append_event(self.lease_draft(lid, event="returned"),
                           DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(self.run_draft("r-on-4"), DEFAULT_LEDGER_RUNS,
                                  self.taskbook_policy)
        pages = self.all_pages()
        lease_batch = [p for p in pages
                       if p.get("batch_id") == writer.batch_key_lease(lid)]
        self.assertEqual(len(lease_batch), 3, "sealed＋returned＋清单")
        # run 批收口（collect 收尾/cancel 之外，本考直接走收口件）：
        closed = taskbook._page_ledger_close_run("r-on-4", policy=self.taskbook_policy)
        self.assertIsNotNone(closed["manifest"])
        pages = self.all_pages()
        run_batch = [p for p in pages
                     if p.get("batch_id") == writer.batch_key_run("r-on-4")]
        self.assertEqual(len(run_batch), 2, "dispatched＋清单")
        batches = {p["batch_id"] for p in pages
                   if p.get("batch_id", "").startswith("batch:")
                   and p.get("batch_id") != "batch:control"}
        for batch in batches:
            got = [p for p in pages if p.get("batch_id") == batch
                   and p["kind"] == "batch_manifest"]
            self.assertEqual(len(got), 1, f"批 {batch} 恰一份清单")
        code, detail = run_cli(["checkpoint", "--root", str(self.page_root),
                                "--by", "integrator", "--via", "page_ledger-adapt"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["verify", "--root", str(self.page_root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["reconcile", "--root", str(self.page_root)])
        self.assertEqual(code, 0, detail)
        # 影子对表：页账 vs 旧库（live 行全有页；legacy 行只计数）三流零差。
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 0, detail)

    def test_24b_verify_without_cutover_red(self) -> None:
        """诚实门（W3）：真实双写页账但未 freeze（无 cutover）→ verify 红「尚未切正」。"""
        self.flag_on()
        self.seed_genesis()
        er.append_ledger_row({"自检": "ok"})
        code, detail = run_cli(["verify", "--root", str(self.page_root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        self.assertIsNone(detail["detail"]["cutover"])
        self.assertTrue(any("尚未切正" in p
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_25_gate_batch_key_is_business_batch(self) -> None:
        """v2 批键＝业务批（每行一批 batch:gate:<ts>-<sha8>-<行指纹8>）；SIH_BATCH_ID 阴影批
        （batch:shadow:*）自 v2 起只作 writer 兜底面保留，适配器不再使用。"""
        self.flag_on()
        self.seed_genesis()
        row = er.append_ledger_row({"自检": "ok"})
        batches = {p["batch_id"] for p in self.all_pages()
                   if p["kind"] == "gate_run"}
        self.assertEqual(batches, {er.gate_batch_key(row)})
        # shadow_batch_id 兜底面本体仍在（writer 保留；负例照旧）。
        with self.assertRaises(PageLedgerError):
            writer.shadow_batch_id({"SIH_BATCH_ID": "not-batch-prefixed"})
        self.assertEqual(writer.shadow_batch_id({"SIH_BATCH_ID": "batch:x"}), "batch:x")

    def test_26_missing_page_home_fail_closed(self) -> None:
        """页根缺 ⇒ 红停，且**库零行**（R97.5①：半截写老形态已修——闸提到动库之前）。

        旧口径（本条曾钉的）：DB 行已落、随后发页失败 ⇒ 留下「库有行、页没有」的半截。
        新口径：写页前置校验在**动库之前**红停 ⇒ 库行数不增。
        """
        self.flag_on()
        self.setenv("SIH_LEDGER_HOME", None)
        er.load_ledger(er.LEDGER)  # 首读触发旧账自动导入，取基线
        baseline = self.db_count("gate")
        with self.assertRaises(PageLedgerError):
            er.append_ledger_row({"自检": "ok"})
        self.assertEqual(self.db_count("gate"), baseline,
                         "库零行：前置校验红停时不得动过库（旧口径是 baseline+1 的半截写）")
        self.assertEqual(self.page_count(), 0)

    def test_27_public_only_needs_no_drawer(self) -> None:
        """v2 脱敏后适配器零抽屉依赖：不给抽屉根/钥照常落页（操作字段走 ops）。"""
        self.flag_on()
        self.setenv("SIH_DRAWER_KEY", None)
        self.setenv("SIH_DRAWER_ROOT", None)
        self.seed_genesis()
        draft = self.lease_draft("ls-on-5", note="原文只留租约账")
        row = lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row["lease_id"], "ls-on-5")
        page = next(p for p in self.all_pages() if p["kind"] == "lease_event")
        self.assertNotIn("commitment", page, "v2 live 页零承诺")
        self.assertNotIn("content_ref", page)
        self.assertNotIn("note", page["public"], "note 原文不进 public 面")
        # R108.2 不丢字段：note 原文随 ops 走（逐键可对）。
        self.assertEqual(writer.read_ops(self.page_root, page["page_id"]),
                         {"worktree": "/tmp/wt-adapt",
                          "sealed_at": "2026-12-03T00:00:00Z",
                          "note": "原文只留租约账"})

    def test_28_ops_carry_empty_operational_values(self) -> None:
        # 操作字段的「空」也是操作事实（工地路径空串照进本机工作台，供扫场判读）。
        self.flag_on()
        self.seed_genesis()
        draft = self.lease_draft("ls-on-6", worktree="")
        row = lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row["lease_id"], "ls-on-6")
        page = next(p for p in self.all_pages() if p["kind"] == "lease_event"
                    and p["public"]["lease_id"] == "ls-on-6")
        self.assertNotIn("commitment", page)
        self.assertNotIn("content_ref", page)
        self.assertEqual(writer.read_ops(self.page_root, page["page_id"]),
                         {"worktree": "", "sealed_at": "2026-12-03T00:00:00Z",
                          "note": "适配器考题"})


class SameSecondBatchUniqueness(AdapterBase):
    """F5 回归（2026-07 并发真缺陷）：同秒多行必须各自一批。

    缺陷实锤（experiments/rigs/…/BATCH2C/line-b/ROOT-CAUSE.md）：批号原为
    `batch:gate:<ts秒>-<门表指纹8>`，同秒多行必然撞批 ⇒ 15 页挤进一个批，
    先到者收口出清单只盖 3 页，其余 12 页判 grown 永不收口 ⇒ verify 三红。
    """

    def test_29_same_second_rows_get_distinct_batches(self) -> None:
        self.flag_on()
        self.seed_genesis()
        rows = [er.append_ledger_row({f"same-sec-{i}": "ok"}) for i in range(3)]
        page_batches = [p["batch_id"] for p in self.all_pages()
                        if p["kind"] == "gate_run"]
        self.assertEqual(len(page_batches), 3, "三行三页")
        self.assertEqual(len(set(page_batches)), 3, "同秒三行不得并批")
        for row in rows:
            self.assertIn(er.gate_batch_key(row), page_batches)
        manifests = [p for p in self.all_pages() if p["kind"] == "batch_manifest"
                     and p["batch_id"].startswith("batch:gate:")]
        self.assertEqual(len(manifests), 3, "每批一份清单")
        for manifest in manifests:
            self.assertEqual(manifest["public"]["page_count"], 1,
                             "每行一批：清单只盖自己那一页")
        from page_ledger.manifest import verify_manifest
        from page_ledger.policy import load_policy
        policy = load_policy()
        pages = self.all_pages()
        for manifest in manifests:
            # 全账普查会点名 genesis 未切正（诚实门）——本考题只判批清单面。
            self.assertEqual(
                [p for p in verify_manifest(manifest, pages, policy)
                 if manifest["batch_id"] in p], [])

    def test_30_old_batch_key_shape_still_accepted(self) -> None:
        """兼容面：不给 row_digest 时旧形（ts＋门表指纹）仍合法（历史页号可复算）。"""
        self.assertEqual(writer.batch_key_gate("2026-12-07T11:10:57Z", "abcd1234ef99"),
                         "batch:gate:2026-12-07T11:10:57Z-abcd1234")
        # 行指纹形坏即拒（8 位小写 hex，不多不少）。
        for bad in ("ABCD1234", "abcd123", "abcd12345", "", None.__class__.__name__):
            with self.subTest(bad=bad):
                with self.assertRaises(PageLedgerError):
                    writer.batch_key_gate("2026-12-07T11:10:57Z", "abcd1234ef99", bad)


if __name__ == "__main__":
    unittest.main()
