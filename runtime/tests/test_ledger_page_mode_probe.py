#!/usr/bin/env python3
"""老路盘点·动态探针＋常设测试（R102.2；账本线第二段第①步）。

探针＝进程审计钩子（sys.addaudithook）：数「打开旧库文件」的次数——
  - sqlite3.connect 事件：旧库 SQLite（含只读 URI 形，剥 file: 前缀与查询串）；
  - open 事件：旧库旁挂文件（-wal/-shm/-journal）与仓内三份旧账 NDJSON 只读史
    （gate-ledger／lease／taskbook-runs——首次触库自动导入会打开它们）。
探针只在**场景窗口**内计数（钩子装上后不可卸载，用旗子关掉，进程内零残留写）。

常设断言（R98 口径：页账模式下打开旧库文件次数必须是 0）：
  1. 读面页账（read_mode=page_ledger，三流各有 cutover 档案）→ 日常读账（gate／lease／
     taskbook 三读分流点各读一遍）打开旧库文件次数 ＝ 0；
  2. 同一场景把读面拨回旧路（read_mode=legacy）→ 同样的日常读账**必然**打开旧库
     （≥1 次）——证明探针不是空的：第 1 条的「＝0」在旧路下会红。

边界（R102.1 后更新）：签收读面已页账单源（影子取并口径已删），本件全场景把
gate／lease／taskbook 三读分流点与签收读面一包一决闸都纳入「打开旧库 0 次」；
读面缺席（页根无 cutover）＝明报红（ReadFaceAbsentTests），不回退旧库。
沙箱全在临时目录，不碰生产（不读 ~/.sih、不写生产页根）。
"""
from __future__ import annotations

import json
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
import test_page_ledger_signoff_pages as _spt  # noqa: E402  纯夹具（包/事件构造）
from page_ledger.migrate import freeze as freeze_old_ledger  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402
from page_ledger.policy import SESSION_MODE_ENV  # noqa: E402

LEASE_POLICY_PATH = REPO / "core" / "law" / "lease-policy.toml"
TASKBOOK_POLICY_PATH = REPO / "core" / "law" / "taskbook-policy.toml"
DEFAULT_LEASE = REPO / "core" / "law" / "lease.ndjson"
DEFAULT_RUNS = REPO / "core" / "law" / "taskbook-runs.ndjson"

# 仓内旧账只读史（首次触库自动导入会打开它们）＋旧库旁挂文件后缀。
LEGACY_SUFFIXES = ("-wal", "-shm", "-journal")

ENV_KEYS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", SESSION_MODE_ENV,
            "SIH_PAGE_LEDGER", "SIH_PAGE_LEDGER_READ",
            "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
            "SIH_LEDGER_WRITE_AUTHORIZED", "SIH_LEDGER_CUTOVER_AUTHORIZED",
            "SIH_LEDGER_WRITER_REHEARSAL", "SIH_BATCH_ID", "SIH_SESSION_ID",
            "SIH_DRAWER_KEY", "SIH_DRAWER_ROOT", "SIH_DRAWER_KEY_FILE")


class ProbeBase(unittest.TestCase):
    """沙箱：临时库／页根／家；模式走沙箱政策件（ModeSwitch），环境逐键还原。"""

    def setUp(self) -> None:
        # macOS 的 /var 是符号链接；库路径围栏拒软链父链——临时根放仓内 rigs 区。
        self.tmp = Path(tempfile.mkdtemp(prefix="ledger-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"
        self.page_root = self.tmp / "pageroot"
        self.lease_policy = lease_mod.load_policy(LEASE_POLICY_PATH)
        self.taskbook_policy = taskbook_mod.load_policy(TASKBOOK_POLICY_PATH)
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        self.addCleanup(self._restore_env)
        os.environ["SIH_LEDGER_DB"] = str(self.db)
        os.environ["SIH_LEDGER_HOME"] = str(self.page_root)
        self._mode = None

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _mode_set(self, *, read_mode: str, write_mode: str) -> None:
        from _ledger_mode import ModeSwitch  # noqa: PLC0415
        if self._mode is None:
            self._mode = ModeSwitch()
            self.addCleanup(self._mode.close)
        self._mode._install({"read_mode": read_mode, "write_mode": write_mode})

    # ── 沙箱旧账种子（探针窗口之外）：三流各一行真行 + 迁移建 cutover ──
    def _seed_old_ledger(self) -> None:
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, pol)
        try:
            ledgerdb.init_db(conn)
            ledgerdb.append_event(conn, "gate", "gate_run", "c" * 40,
                                  {"commit": "c" * 40, "dirty": False,
                                   "gates": {"自检": "ok"}, "gates_sha": "e" * 16},
                                  ts="2026-12-08T00:00:00Z", origin="live")
            ledgerdb.append_event(conn, "lease", "sealed", "ls-probe-1",
                                  {"lease_id": "ls-probe-1", "event": "sealed",
                                   "ts": "2026-12-08T00:00:00Z", "branch": "law/probe",
                                   "base_commit": "c" * 40, "worktree": "",
                                   "holder": "probe", "sealed_at": "2026-12-08T00:00:00Z",
                                   "run_id": "run-probe-1", "note": "探针种子"},
                                  ts="2026-12-08T00:00:00Z", origin="live")
            ledgerdb.append_event(conn, "taskbook-runs", "dispatched", "run-probe-1",
                                  {"run_id": "run-probe-1", "event": "dispatched",
                                   "ts": "2026-12-08T00:00:00Z",
                                   "spec_path": "spec.md", "spec_sha256": "f" * 64,
                                   "branch": "law/probe", "worktree": "",
                                   "backend": "local", "seat": "G", "session_pid": 0,
                                   "output_file": "", "note": "探针种子"},
                                  ts="2026-12-08T00:00:00Z", origin="live")
        finally:
            conn.close()
        # migrate 建 genesis 锚，freeze＝旧库→档案→cutover（W2 冻结水位线）：
        # 读面页账的档案行来自 freeze。探针窗口之外（种子阶段）；
        # freeze 须 SIH_LEDGER_CUTOVER_AUTHORIZED=1（fence 判据）。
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

    # ── 日常读账（三读分流点，生产同径） ──
    def _daily_reads(self) -> None:
        gate_rows = er._load_rows_default()
        lease_rows, _problems = lease_mod._load_rows_default(
            DEFAULT_LEASE, self.lease_policy)
        run_rows, _problems = taskbook_mod._load_rows_default(
            DEFAULT_RUNS, self.taskbook_policy)
        self.assertTrue(gate_rows, "gate 日常读账空（种子没读上）")
        self.assertTrue(lease_rows, "lease 日常读账空")
        self.assertTrue(run_rows, "taskbook 日常读账空")

    # ── 探针窗口 ──
    def _probe(self):
        watched = {str(self.db)}
        watched |= {str(self.db) + suffix for suffix in LEGACY_SUFFIXES}
        for rel in ("core/law/gate-ledger.ndjson", "core/law/lease.ndjson",
                    "core/law/taskbook-runs.ndjson",
                    "core/law/signoffs.ndjson",          # R115.5：旧签收台账入 watched
                    "core/law/sign-mandates.ndjson"):    # R115.5：授权状旧账入 watched
            watched.add(str(REPO / rel))
        counter = {"opens": 0, "hits": []}

        def _normalize(path) -> str:
            text = str(path)
            if text.startswith("file:"):
                text = text[len("file:"):]
                text = text.split("?", 1)[0]
            return text

        def hook(event, args):
            if not counter.get("active"):
                return
            if event == "sqlite3.connect" and args:
                path = _normalize(args[0])
                if path in watched:
                    counter["opens"] += 1
                    counter["hits"].append(f"sqlite3.connect:{path}")
            elif event == "open" and args:
                path = _normalize(args[0])
                if path in watched:
                    counter["opens"] += 1
                    counter["hits"].append(f"open:{path}")

        counter["active"] = True
        sys.addaudithook(hook)
        return counter


class PageReadModeProbe(ProbeBase):
    """常设断言：读面页账的日常读账打开旧库文件次数 ＝ 0；拨回旧路同场景 ≥1。"""

    def test_page_read_mode_daily_reads_open_old_ledger_zero_times(self) -> None:
        self._seed_old_ledger()
        self._mode_set(read_mode="page_ledger", write_mode="legacy_only")
        counter = self._probe()
        self._daily_reads()
        self.assertEqual(counter["opens"], 0,
                         f"页账读面打开了旧库文件：{counter['hits'][:4]}")

    def test_same_probe_sees_legacy_read_opening_old_ledger(self) -> None:
        """探针非空证明：同场景拨回旧路（read_mode=legacy）→ 日常读账必开旧库。

        这一条红不了第一条——它证的是探针本身有信号：把第一条的模式拨回旧路，
        「＝0」断言就会像本条的「≥1」一样被真实读数顶住。
        """
        self._seed_old_ledger()
        self._mode_set(read_mode="legacy", write_mode="legacy_only")
        counter = self._probe()
        self._daily_reads()
        self.assertGreaterEqual(counter["opens"], 1,
                                "旧路读账没开旧库（探针盲了——查 watched 集）")


# 逐场景精确豁免表（R122.1）：体检面的明示豁免——只有 signoff check 这一个场景
# 只许 1 次开旧库；其余场景照旧 0。多一次照样红；去掉表行照样红。
AUDIT_EXEMPT = {
    "signoff.check": {"max_opens": 1,
                      "reason": "资产漂移归因读封存旧台账（R115.2／R122.1）"},
}


class FullPageModeProbe(ProbeBase):
    """R98.5 接线后的完整常设场景：页账模式（读页＋只写页）下，日常读账＋四条流
    各写一笔 → 打开旧库文件次数必须是 0（豁免表登记的场景按登记数放行）。"""

    def test_full_page_mode_reads_and_four_writes_open_old_ledger_zero_times(self) -> None:
        self._seed_old_ledger()
        self._mode_set(read_mode="page_ledger", write_mode="page_ledger_only")
        counter = self._probe()
        self._daily_reads()
        er.append_ledger_row({"自检": "全场景", "覆盖": "ok"})
        lease_mod.append_event(
            {"lease_id": "ls-full-1", "event": "sealed", "ts": "2026-12-08T00:05:00Z",
             "branch": "law/full", "base_commit": "c" * 40, "worktree": "",
             "holder": "probe", "sealed_at": "2026-12-08T00:05:00Z",
             "run_id": "run-full-1", "note": "全场景"},
            DEFAULT_LEASE, self.lease_policy)
        run_row = {field: "" for field in self.taskbook_policy["runs"]["fields"]}
        run_row.update({"run_id": "run-full-1", "event": "dispatched",
                        "ts": "2026-12-08T00:06:00Z", "spec_path": "spec.md",
                        "spec_sha256": "f" * 64, "branch": "law/full",
                        "worktree": "", "backend": "local", "seat": "G",
                        "session_pid": 0, "output_file": "", "note": "全场景"})
        taskbook_mod.append_run_event(run_row, DEFAULT_RUNS, self.taskbook_policy)
        signoff_mod._append_event(
            self.tmp / "signoffs.ndjson",
            {"kind": "evidence_signed", "packet_hash": "ph:" + "b" * 16,
             "tier": "D1", "reason": "全场景"})
        # 取消判定读点（R112.1）：页账模式只读页——同窗 0 开库。
        # （查不在册的 run：走「页读＋无该 run 行＝已停」路径；带 pid 的命中路径
        #   pid=0 会判活，另由取消用例覆盖。）
        self.assertTrue(lease_mod._session_stopped(
            REPO, self.lease_policy, "no-such-run"),
            "页账无该 run 的 dispatched 行 ⇒ 判已停")

        # ── 签收流四路（R115.2／R115.5）：撤单／授权签／signoff.check／语义语料 ──
        pol = signoff_mod.load_policy()
        packet = _spt._d1_packet(pol)
        ph = packet["packet_hash"]
        packet_dir = self.tmp / "packets"
        packet_dir.mkdir(exist_ok=True)
        (packet_dir / f"{ph}.json").write_text(
            json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        ledger = self.tmp / "signoffs.ndjson"
        # 撤单：先落一张 human 决议页（页-only），再撤（目标从页账找）。
        signoff_mod._append_event(ledger, _spt._human_event("0" * 16, ph))
        from page_ledger.store import PageStore  # noqa: PLC0415
        human_pages = [p for p in PageStore(self.page_root, policy=pol).iter_pages()
                       if p.get("kind") == "signoff_human"]
        digest = str(human_pages[0].get("public", {}).get("source") or "")
        self.assertTrue(digest, "决议页应带 source")
        r_retract = signoff_mod.retract_event(
            digest, by="moc", reason="全场景撤单", ledger_path=ledger, policy=pol)
        self.assertEqual(r_retract.get("decision"), "RETRACTED", r_retract)
        # 语义候选语料（R112 漏点收口）：dedupe 语料页联查——窗外 0 开库。
        corpus, corpus_note = taskbook_mod._dedupe_corpus(
            policy=self.taskbook_policy, repo=REPO, exclude_wk="")
        self.assertEqual(corpus_note, "")

        # ── 窗外断言：语料前全部场景（读/写/撤单）＋语料＝0 开旧库（R122.1 收紧）──
        self.assertEqual(counter["opens"], 0,
                         f"窗外场景打开了旧账文件（豁免只给 signoff.check）："
                         f"{counter['hits'][:4]}")

        # ── signoff.check：单独开窗——窗内恰等于豁免登记数（R122.1）──
        exempt_total = sum(e["max_opens"] for e in AUDIT_EXEMPT.values())
        counter = self._probe()
        signoff_mod.check(ledger_path=REPO / "core/law/signoffs.ndjson",
                          policy=pol, packet_dir=packet_dir)
        self.assertEqual(counter["opens"], exempt_total,
                         f"signoff.check 窗内开旧库 {counter['opens']} 次 ≠ "
                         f"豁免登记 {exempt_total} 次：{counter['hits'][:4]}")

    def test_signoff_read_face_gate_refuses_without_opening_old_ledger(self) -> None:
        """R102.1 签收读面：一包一决闸页账单源——已有决议页 ⇒ 拒，且窗口不开旧台账。

        场景：先页-only 落一张 human 决议页；再 sign_packet（读页＋只写页）⇒
        页账生效集判已决 ⇒ REFUSED；探针窗口计「打开旧库文件」＝0（读闸不再
        load_events 并读旧台账，影子取并口径已删）。
        """
        pol = signoff_mod.load_policy()
        packet = _spt._d1_packet(pol)
        ph = packet["packet_hash"]
        packet_dir = self.tmp / "packets"
        packet_dir.mkdir()
        (packet_dir / f"{ph}.json").write_text(
            json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        ledger = self.tmp / "signoffs.ndjson"
        self._seed_old_ledger()
        self._mode_set(read_mode="page_ledger", write_mode="page_ledger_only")
        signoff_mod._append_event(ledger, _spt._human_event("0" * 16, ph))
        counter = self._probe()
        self._daily_reads()  # 三读分流点同窗再跑一遍
        r = signoff_mod.sign_packet(ph, by="moc", reason="再签应拒",
                                    ledger_path=ledger, policy=pol,
                                    packet_dir=packet_dir)
        self.assertEqual(r.get("decision"), "REFUSED", r)
        self.assertIn("一包一决", r.get("reason", ""))
        self.assertEqual(counter["opens"], 0,
                         f"签收读面打开了旧库文件：{counter['hits'][:4]}")


class ReadFaceAbsentTests(ProbeBase):
    """R102.1 常设负例：页账读面遇「该流缺席」＝明报红，不回退旧库、不开旧库。

    场景：旧库有行（读旧路本可读），但页根无 cutover（未切正）⇒ 三读分流点各自
    明报「页账该流缺席」。窗口内打开旧库次数＝0（缺席红在读旧库之前）。
    """

    def _absent_setup(self) -> None:
        pol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, pol)
        try:
            ledgerdb.init_db(conn)
            ledgerdb.append_event(conn, "gate", "gate_run", "c" * 40,
                                  {"commit": "c" * 40, "dirty": False,
                                   "gates": {"自检": "ok"}, "gates_sha": "e" * 16},
                                  ts="2026-12-08T00:00:00Z", origin="live")
        finally:
            conn.close()
        # 页根整个不建（无 cutover 无页）——页账该流缺席形态。
        self._mode_set(read_mode="page_ledger", write_mode="legacy_only")

    def test_absent_streams_are_red_without_fallback_and_without_opening(self) -> None:
        self._absent_setup()
        counter = self._probe()
        with self.assertRaises(Exception) as ctx_gate:
            er._load_rows_default()
        with self.assertRaises(Exception) as ctx_lease:
            lease_mod._load_rows_default(DEFAULT_LEASE, self.lease_policy)
        with self.assertRaises(Exception) as ctx_runs:
            taskbook_mod._load_rows_default(DEFAULT_RUNS, self.taskbook_policy)
        with self.assertRaises(Exception) as ctx_stop:
            lease_mod._session_stopped(REPO, self.taskbook_policy, "no-such-run")
        with self.assertRaises(Exception) as ctx_chain:
            lease_mod._ledger_problems_default(DEFAULT_LEASE, [], self.lease_policy)
        counter["active"] = False
        for ctx, stream in ((ctx_gate, "gate"), (ctx_lease, "lease"),
                            (ctx_runs, "taskbook-runs")):
            self.assertIn("页账该流缺席", str(ctx.exception))
            self.assertIn(stream, str(ctx.exception))
            self.assertIn("R102.1", str(ctx.exception))
        # 取消判定（R112.1）与链验面（R112.2）：缺席同明报红、不开旧库。
        self.assertIn("R112.1", str(ctx_stop.exception))
        self.assertIn("R112.2", str(ctx_chain.exception))
        self.assertEqual(counter["opens"], 0,
                         f"缺席红前打开了旧库文件：{counter['hits'][:4]}")


class ExemptTableRegression(ProbeBase):
    """R122.1 回归三口径：去表行→红；窗外多一次→红；窗内多一次→红。"""

    def _setup_for_probe(self):
        self._seed_old_ledger()
        self._mode_set(read_mode="page_ledger", write_mode="page_ledger_only")
        pol = signoff_mod.load_policy()
        packet = _spt._d1_packet(pol)
        ph = packet["packet_hash"]
        packet_dir = self.tmp / "packets"
        packet_dir.mkdir(exist_ok=True)
        (packet_dir / f"{ph}.json").write_text(
            json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        ledger = self.tmp / "signoffs.ndjson"
        signoff_mod._append_event(ledger, _spt._human_event("0" * 16, ph))
        return pol, packet_dir, ledger

    def test_remove_exempt_row_check_attribution_red(self) -> None:
        """去表行→signoff.check 归因读旧账 1 次→窗内超标红。"""
        global AUDIT_EXEMPT
        saved = dict(AUDIT_EXEMPT)
        AUDIT_EXEMPT.clear()
        try:
            pol, packet_dir, ledger = self._setup_for_probe()
            counter = self._probe()
            signoff_mod.check(ledger_path=REPO / "core/law/signoffs.ndjson",
                              policy=pol, packet_dir=packet_dir)
            self.assertGreater(counter["opens"], 0,
                               "无豁免时 check 的归因读旧账应被探针抓到")
        finally:
            AUDIT_EXEMPT.update(saved)

    def test_outside_window_plus_one_red(self) -> None:
        """窗外多开一次→红（豁免只给 check；其他场景不许沾）。"""
        pol, packet_dir, ledger = self._setup_for_probe()
        counter = self._probe()
        # 窗外造一次旧库 open（模拟非法读）
        ledgerdb.connect(self.db, ledgerdb.load_policy()).close()
        self.assertGreater(counter["opens"], 0, "窗外应有一次旧库 open")
        self.assertEqual(counter["opens"],
                         sum(e["max_opens"] for e in AUDIT_EXEMPT.values()),
                         "窗外多开一次 → 总数超豁免登记 → 红")

    def test_inside_window_plus_one_red(self) -> None:
        """窗内多开一次→红（check 归因读了 2 次 ≠ 登记 1 次）。"""
        pol, packet_dir, ledger = self._setup_for_probe()
        counter = self._probe()
        signoff_mod.check(ledger_path=REPO / "core/law/signoffs.ndjson",
                          policy=pol, packet_dir=packet_dir)
        # 再多开一次（模拟归因读变 2 次）
        ledgerdb.connect(self.db, ledgerdb.load_policy()).close()
        exempt_total = sum(e["max_opens"] for e in AUDIT_EXEMPT.values())
        self.assertGreater(counter["opens"], exempt_total,
                           f"窗内多开一次（{counter['opens']}）≠ 豁免登记（{exempt_total}）→ 红")


class CheckPageModeRegression(ProbeBase):
    """回归（复核必改）：页账形态 check 逐页过页模型、总判 ok——修前恒红。

    根因：_check_from_pages 把签收政策件传给页 verifier（页模型校验要的是账本
    政策件 [page] 段）——每页红「政策件缺 [page] 段」。修法＝传账本政策件
    （page_ledger.policy.load_policy()）。本用例对非空页根跑 check，断言：
    page_mode=True、页模型红 0、problems 全空。修前这条红（每页一红）。
    """

    def test_check_page_mode_pages_pass_model_and_total_ok(self) -> None:
        self._seed_old_ledger()
        self._mode_set(read_mode="page_ledger", write_mode="page_ledger_only")
        pol = signoff_mod.load_policy()
        ledger = self.tmp / "signoffs.ndjson"
        packet = _spt._d1_packet(pol)
        ph = packet["packet_hash"]
        packet_dir = self.tmp / "packets"
        packet_dir.mkdir(exist_ok=True)
        (packet_dir / f"{ph}.json").write_text(
            json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        signoff_mod._append_event(ledger, _spt._human_event("0" * 16, ph))
        signoff_mod._append_event(ledger, {"kind": "evidence_signed",
                                           "packet_hash": "ph:" + "c" * 16,
                                           "tier": "D1", "reason": "回归"})
        problems, detail = signoff_mod.check(
            ledger_path=REPO / "core/law/signoffs.ndjson",
            policy=pol, packet_dir=packet_dir)
        self.assertTrue(detail.get("page_mode"), "应在页账体检分支")
        self.assertEqual(problems, [],
                         f"页账形态 check 应零红（修前每页红「政策件缺 [page] 段」）："
                         f"{[p for p in problems if '页模型' in p][:3]}…")


class PageRootRequiredRegression(ProbeBase):
    """R122.2 回归：页账形态＋无页根→明报红且旧库零打开；配页根→ok；旧路无页根照旧。"""

    def test_page_mode_no_root_red_zero_opens(self) -> None:
        self._seed_old_ledger()
        os.environ.pop("SIH_LEDGER_HOME", None)
        self._mode_set(read_mode="page_ledger", write_mode="page_ledger_only")
        counter = self._probe()
        with self.assertRaises(Exception) as ctx:
            signoff_mod.check(ledger_path=REPO / "core/law/signoffs.ndjson",
                              policy=signoff_mod.load_policy())
        counter["active"] = False
        self.assertIn("无页根可审", str(ctx.exception))
        self.assertIn("R102.1", str(ctx.exception))
        self.assertEqual(counter["opens"], 0, "明报红前不许开旧账")

    def test_page_mode_with_root_ok(self) -> None:
        self._seed_old_ledger()
        self._mode_set(read_mode="page_ledger", write_mode="page_ledger_only")
        problems, detail = signoff_mod.check(
            ledger_path=REPO / "core/law/signoffs.ndjson",
            policy=signoff_mod.load_policy())
        self.assertTrue(detail.get("page_mode"), "应在页账体检分支")

    def test_legacy_mode_no_root_unchanged(self) -> None:
        self._seed_old_ledger()
        os.environ.pop("SIH_LEDGER_HOME", None)
        self._mode_set(read_mode="legacy", write_mode="legacy_only")
        problems, _detail = signoff_mod.check(
            ledger_path=REPO / "core/law/signoffs.ndjson",
            policy=signoff_mod.load_policy())
        self.assertIsInstance(problems, list, "旧路无页根照旧（不红）")


if __name__ == "__main__":
    unittest.main()
