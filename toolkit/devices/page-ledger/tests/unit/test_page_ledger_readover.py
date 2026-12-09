#!/usr/bin/env python3
"""读投影/影子对表/旧库退役考题面（test_page_ledger_readover）——A2 席验收口径。

覆盖（spec-page-ledger-v2.md §2／§4；任务单 A2 六项）：
  一、旗 off（SIH_PAGE_LEDGER_READ 缺省）：三模块默认读路一字不变（行与红形同旧读法）；
  二、旗 on 且页＋ops 在场：lease/taskbook/gate 读页投影——行同形（public＋ts＋ops）、
      derive/failure_circuit/summarize 同读数、ops 缺项红、缺页根红；
  三、影子回退：页账缺席/空回退旧 DB（仅影子期）；
  四、两本分叉红：reconcile --db 对 ops 篡改/多余 live 行/未知流逐条红；
  五、退役：影子零差 retire-old 写 <db>.retired（旧库字节不动、幂等）；分叉拒退；
      退役后页账在场照读（审计仍验）、页账缺席不回退读源（红退人）；
  六、收口接线：cancel 终局行后租约/run 两批各恰一份清单 → 检查点 → verify 绿；
      collect 早退（空批）不落清单。

跑法：`cd runtime && env PYTHONPATH=.:../py SIH_LEDGER_DB=<tmp> python3.12 -m unittest tests.test_page_ledger_readover`
库路一律 SIH_LEDGER_DB 指临时库；页根一律临时目录——不写 ~/.sih、不碰生产库、
旧账文件（core/law/*.ndjson）一字不改（只读史）。

授权链：用户裁定 2026-12-03「只脱敏，不锁／旧账退役只有一本账」（活页账 v2）
→ experiments/rigs/spec-page-ledger-v2.md §2／§4 → 本件（考题面）。
"""
from __future__ import annotations

import os
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

from tests.test_page_ledger_adapters import (  # noqa: E402  夹具与env还原复用适配器基座
    DEFAULT_LEDGER_LEASE, DEFAULT_LEDGER_RUNS, AdapterBase,
)
import enforcement_registry as er  # noqa: E402
# 待开口：enforcement-registry 的函数级读面无命令口——CLI 注册表
# 「enforcement-registry」行只有 scan／stats／verify／--staged 四口，
# 且都只认本仓；待设备开口「可传仓根与账路的命令口」。
import lease  # noqa: E402
# 待开口：lease 的函数级读面（load_policy／load_ledger／seal／renew／cancel／
# derive／append_event 等）无命令口——CLI 注册表「lease」行只有 status／renew／
# cancel／sweep 四口，且都只认本仓（无 --repo 参数）；待设备开口
# 「可指定账路/仓位的命令口」。
import taskbook  # noqa: E402
# 待开口：taskbook 的函数级读面（dispatch／collect／cancel／runs 已有登记命令口，
# 本文件已改经 boot.call；其余 load_policy／append_run_event／load_runs／
# summarize_runs／dispatch 的假后端注入无命令口）——待设备开口
# 「可注入替身后端／可指定账路的命令口」。
import boot  # noqa: E402  唯一引导件（按名取命令句柄／按名跑设备）
from tests._tb_cli import tb_cli  # noqa: E402 共享帮手（P3-B11-OPENINGS：四处并一份）
from page_ledger import writer  # noqa: E402
from page_ledger import read as page_read  # noqa: E402
from tests.test_page_ledger_e2e import run_cli  # noqa: E402
from tests._ledger_mode import ModeSwitch  # noqa: E402
from tests._ledger_mode import mode_session  # noqa: E402  递票通道（带票、子进程可继承）

REPO = Path(__file__).resolve().parents[2]


def _tb_cli(*argv: str) -> dict:
    """经总台跑 taskbook 子命令（已登记命令口；默认仓＝本仓）。

    taskbook 的 cancel／collect 已有登记命令（CLI 注册表「taskbook」行），
    故这里改经 ``boot.call`` 走真入口，不再直调设备函数。

    实现并成一份（runtime/tests/_tb_cli.py·P3-B11-OPENINGS）：四处重复的抄本
    会各自漂；回执四格（exit/status/detail/stderr），末行 JSON 解析不出当场红。
    """
    return tb_cli(*argv)


class ReadoverBase(AdapterBase):
    """共用夹具：AdapterBase 全套（临时库/页根/env 还原）＋读旗的保存还原。"""

    def setUp(self) -> None:
        super().setUp()
        self._saved["SIH_PAGE_LEDGER_READ"] = os.environ.get("SIH_PAGE_LEDGER_READ")
        # 模式开关在基类 AdapterBase 建（沙箱政策件；旧旗已作废——见 _ledger_mode.py）。
        self.read_flag_on()
        # 读旗测试默认不双写（模式缺省＝只写旧库），按需 self.read_flag_on()。

    def read_flag_on(self) -> None:
        """读面切页账——模式判据走**沙箱政策件**的 [page.mode] 段（旧旗已作废）。

        旧口径两旗独立（读切页 ≠ 双写开着）；用例里需要双写时用 flag_on() 显式开，
        两者互不牵动——故这里只切读面，写面沿用当前值。
        """
        self._mode_switch.read_pages()

    def read_flag_off(self) -> None:
        self._mode_switch.off()

    def set_ops(self, page_id: str, ops: dict) -> None:
        """直改本机工作台（篡改考题用；值按索引库口径 JSON 化落 TEXT）。"""
        import json
        conn = sqlite3.connect(str(self.page_root / "index.sqlite"))
        try:
            conn.execute("DELETE FROM ops WHERE page_id = ?", (page_id,))
            for key, value in ops.items():
                conn.execute("INSERT INTO ops (page_id, key, value) VALUES (?, ?, ?)",
                             (page_id, key, json.dumps(value)))
            conn.commit()
        finally:
            conn.close()


class FlagOffUnchanged(ReadoverBase):
    """型一：读旗缺省 off——三模块默认读路与旧读法逐行同形。"""

    def test_01_lease_taskbook_gate_rows_identical_when_off(self) -> None:
        self.read_flag_off()
        self.flag_on()  # 双写 on 造数据；读旗仍 off
        self.seed_genesis()
        lease.append_event(self.lease_draft("ls-off-r1"), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        taskbook.append_run_event(self.run_draft("r-off-r1"), DEFAULT_LEDGER_RUNS,
                                  self.taskbook_policy)
        er.append_ledger_row({"自检": "ok"})
        self.read_flag_off()
        for (split_rows, old_rows) in (
            (lease._load_rows_default(DEFAULT_LEDGER_LEASE, self.lease_policy),
             lease.load_ledger(DEFAULT_LEDGER_LEASE, self.lease_policy)),
            (taskbook._load_rows_default(DEFAULT_LEDGER_RUNS, self.taskbook_policy),
             taskbook.load_runs(DEFAULT_LEDGER_RUNS, self.taskbook_policy)),
            (er._load_rows_default(er.LEDGER), er.load_ledger(er.LEDGER)),
        ):
            self.assertEqual(split_rows, old_rows, "off＝旧路一字不变")


class FlagOnReadover(ReadoverBase):
    """型二/三：旗 on——页 public＋ops 同形行、derive 同读数、影子回退、失败关闭。"""

    def seed_shadow(self) -> dict:
        """双写 on 造一套完整影子数据：lease sealed→renewed→returned（收口）、
        run dispatched→merged（收口）、gate 一行（行后自动收口）。"""
        self.flag_on()
        self.seed_genesis()
        lid = "ls-ro-1"
        lease.append_event(self.lease_draft(lid), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        lease.append_event(self.lease_draft(lid, event="renewed"),
                           DEFAULT_LEDGER_LEASE, self.lease_policy)
        lease.append_event(self.lease_draft(lid, event="returned"),
                           DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(self.run_draft("r-ro-1"), DEFAULT_LEDGER_RUNS,
                                  self.taskbook_policy)
        taskbook.append_run_event(self.run_draft("r-ro-1", event="merged"),
                                  DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        taskbook._page_ledger_close_run("r-ro-1", policy=self.taskbook_policy)
        gate_row = er.append_ledger_row({"自检": "ok"})
        return {"lease_id": lid, "run_id": "r-ro-1", "gate_row": gate_row}

    def test_10_lease_rows_from_pages_same_derive(self) -> None:
        seeded = self.seed_shadow()
        rows, problems = lease._load_rows_default(DEFAULT_LEDGER_LEASE,
                                                  self.lease_policy)
        self.assertEqual(problems, [])
        hit = {str(r["lease_id"]) for r in rows}
        self.assertIn(seeded["lease_id"], hit)
        # 行形＝public＋ts＋ops：worktree/sealed_at 在（本机工作台）；note 原文
        # R108.2 起随页 ops 走（逐键可对）；链字段（prev/hash）不在。
        row = next(r for r in rows if str(r.get("lease_id")) == seeded["lease_id"]
                   and r.get("event") == "returned")
        self.assertEqual(row["worktree"], "/tmp/wt-adapt")
        self.assertEqual(row["sealed_at"], "2026-12-03T00:00:00Z")
        self.assertEqual(row["note"], "适配器考题")
        self.assertNotIn("prev", row)
        self.assertNotIn("hash", row)
        # 行序＝因果序（sealed→renewed→returned）⇒ derive 末事件定态与旧库同。
        events = [str(r["event"]) for r in rows
                  if str(r.get("lease_id")) == seeded["lease_id"]]
        self.assertEqual(events, ["sealed", "renewed", "returned"])
        db_rows, db_problems = lease.load_ledger(DEFAULT_LEDGER_LEASE,
                                                 self.lease_policy)
        self.assertEqual(db_problems, [])
        states_pages = {L["lease_id"]: L["state"] for L in lease.derive(
            rows, self.lease_policy, lambda L: 0)}
        states_db = {L["lease_id"]: L["state"] for L in lease.derive(
            db_rows, self.lease_policy, lambda L: 0)}
        self.assertEqual(states_pages[seeded["lease_id"]],
                         states_db[seeded["lease_id"]])
        self.assertEqual(states_pages[seeded["lease_id"]], "returned")

    def test_11_taskbook_rows_from_pages_same_shape(self) -> None:
        self.seed_shadow()
        rows, problems = taskbook._load_rows_default(DEFAULT_LEDGER_RUNS,
                                                     self.taskbook_policy)
        self.assertEqual(problems, [])
        row = next(r for r in rows if str(r.get("run_id")) == "r-ro-1"
                   and r.get("event") == "dispatched")
        self.assertEqual(row["spec_path"], "/tmp/spec-adapt.md")
        self.assertEqual(row["worktree"], "/tmp/wt-adapt")
        self.assertEqual(row["output_file"], "/tmp/out-adapt.md")
        self.assertEqual(row["session_pid"], 424242)
        # R108.2 不丢字段：note/steps 原文随页 ops 走，逐键可对（夹具 steps=[]）。
        self.assertEqual(row["note"], "适配器考题")
        self.assertEqual(row["steps"], [])
        # summarize 消费页行与消费库行同读数（同形；按本 run 的行数对表）。
        db_rows, _ = taskbook.load_runs(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        pages_by_event = taskbook.summarize_runs(
            [r for r in rows if str(r.get("run_id")) == "r-ro-1"],
            self.taskbook_policy)["by_event"]
        db_by_event = taskbook.summarize_runs(
            [r for r in db_rows if str(r.get("run_id")) == "r-ro-1"],
            self.taskbook_policy)["by_event"]
        self.assertEqual(pages_by_event, db_by_event)

    def test_12_gate_rows_from_pages(self) -> None:
        seeded = self.seed_shadow()
        rows = er._load_rows_default(er.LEDGER)
        self.assertTrue(rows)
        last = rows[-1]
        self.assertEqual(last["commit"], seeded["gate_row"]["commit"])
        self.assertEqual(last["gates"], {"自检": "ok"})
        self.assertEqual(last["gates_sha"], seeded["gate_row"]["gates_sha"])

    def test_13_absent_pages_red_no_fallback(self) -> None:
        """R102.1：页账缺席（无 cutover）⇒ 明报「页账该流缺席」，不回退旧 DB。

        旧口径（影子期回退）已删：读页账模式只认页账——旧库有行也读不到，
        先切正（migrate/freeze）或改法源。legacy 读法（_mode_switch.off）不受影响。
        """
        self._mode_switch.off()
        self.setenv("SIH_LEDGER_HOME", str(self.tmp / "empty-pageroot"))
        lease.append_event(self.lease_draft("ls-ro-2"), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        self.read_flag_on()
        with self.assertRaises(lease.LeaseError) as caught:
            lease._load_rows_default(DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertIn("页账该流缺席", str(caught.exception))
        self.assertIn("R102.1", str(caught.exception))

    def test_14_flag_on_without_page_home_red(self) -> None:
        self.read_flag_on()
        self.setenv("SIH_LEDGER_HOME", None)
        with self.assertRaises(lease.LeaseError):
            lease._load_rows_default(DEFAULT_LEDGER_LEASE, self.lease_policy)
        with self.assertRaises(taskbook.PolicyError):
            taskbook._load_rows_default(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        with self.assertRaises(er.ledgerdb.LedgerError):
            er._load_rows_default(er.LEDGER)

    def test_15_ops_missing_red_not_fallback(self) -> None:
        seeded = self.seed_shadow()
        # 页账在场但工作台残缺（sealed 页 ops 被清）⇒ 读投影红点名，不静默回退旧库。
        store_pages = self.all_pages()
        sealed_page = next(p for p in store_pages if p["kind"] == "lease_event"
                           and p["public"]["event"] == "sealed")
        self.set_ops(sealed_page["page_id"], {})
        with self.assertRaises(lease.LeaseError) as caught:
            lease._load_rows_default(DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertIn("操作字段", str(caught.exception))
        self.assertIn(seeded["lease_id"], str(caught.exception))

    def test_16_session_stopped_reads_ops_pid(self) -> None:
        self.flag_on()
        self.seed_genesis()
        # dispatched 行 session_pid＝本进程（活）⇒ 页账读源判「在跑」；空 pid＝已停。
        live = self.run_draft("r-ro-live")
        live["session_pid"] = os.getpid()
        taskbook.append_run_event(live, DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.read_flag_on()
        self.assertFalse(lease._session_stopped(REPO, self.lease_policy, "r-ro-live"),
                         "ops 的活 pid ⇒ 会话在跑")
        self.assertTrue(lease._session_stopped(REPO, self.lease_policy, "r-ro-1"),
                        "无页行且库无行 ⇒ 如实已停（不存在即停）")


class ReconcileCli(ReadoverBase):
    """型四：影子对表 reconcile --db——零差绿；ops 篡改/多余 live 行/坏流名红。"""

    def seed_closed(self) -> None:
        self.flag_on()
        self.seed_genesis()
        # 诚实门（W3）：绿账须先冻结切正（旧库 legacy 行→档案＋cutover 页＋收口）。
        # 冻结点在业务行之前 ⇒ 之后落的 live 行条条有页，对表零差。
        self.freeze_ledger()
        lid = "ls-rc-1"
        lease.append_event(self.lease_draft(lid), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        lease.append_event(self.lease_draft(lid, event="returned"),
                           DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(self.run_draft("r-rc-1"), DEFAULT_LEDGER_RUNS,
                                  self.taskbook_policy)
        taskbook.append_run_event(self.run_draft("r-rc-1", event="cancelled"),
                                  DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        taskbook._page_ledger_close_run("r-rc-1", policy=self.taskbook_policy)
        er.append_ledger_row({"自检": "ok"})

    def test_20_clean_shadow_reconcile_green(self) -> None:
        self.seed_closed()
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 0, detail)
        streams = detail["detail"]["streams"]
        self.assertEqual(streams["lease"]["problems"], [])
        self.assertEqual(streams["taskbook-runs"]["problems"], [])
        self.assertEqual(streams["gate"]["problems"], [])
        self.assertGreaterEqual(streams["lease"]["legacy_only_entities"], 0)

    def test_21_ops_tamper_divergence_red(self) -> None:
        self.seed_closed()
        page = next(p for p in self.all_pages() if p["kind"] == "taskbook_run")
        self.set_ops(page["page_id"], {"spec_path": "/tmp/spec-adapt.md",
                                       "worktree": "/tmp/wt-adapt",
                                       "output_file": "/tmp/out-adapt.md",
                                       "session_pid": 999999})
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 1, "ops 篡改 ⇒ 两本分叉红")
        self.assertIn("仅", str(detail))

    def test_22_extra_live_db_row_red(self) -> None:
        self.seed_closed()
        # 旗 off 落一行 live DB 行（无页）⇒ live 行在旧库而页账缺 ⇒ 红且批缺清单。
        self._mode_switch.off()
        lease.append_event(self.lease_draft("ls-rc-2"), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 1, "多余 live 行无页 ⇒ 红")
        self.assertIn("live 行在旧库而页账缺", str(detail))

    def test_23_streams_arg_alias_and_usage(self) -> None:
        self.seed_closed()
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db), "--streams", "gate,taskbook"])
        self.assertEqual(code, 0, detail)
        self.assertNotIn("lease", detail["detail"]["streams"])
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db), "--streams", "signoffs"])
        self.assertEqual(code, 2, "越三流闭集＝用法错")
        self.assertEqual(detail["status"], "usage")


class RetireOld(ReadoverBase):
    """型五：retire-old——零差才退、标记旁挂、幂等；退役后不回退读源。"""

    def seed_closed(self) -> None:
        ReconcileCli.seed_closed(self)

    @mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_30_retire_writes_marker_and_is_idempotent(self) -> None:
        self.seed_closed()
        before = self.db.read_bytes()
        code, detail = run_cli(["retire-old", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 0, detail)
        marker = page_read.retire_marker_path(self.db)
        self.assertTrue(marker.is_file())
        self.assertTrue(page_read.is_retired(self.db))
        self.assertEqual(self.db.read_bytes(), before, "退役不写旧库本体一字")
        code, detail = run_cli(["retire-old", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 0, detail)
        self.assertTrue(detail["detail"]["already_retired"])

    @mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_31_retire_refused_when_divergent(self) -> None:
        self.seed_closed()
        self._mode_switch.off()
        lease.append_event(self.lease_draft("ls-rc-9"), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        code, detail = run_cli(["retire-old", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 1, "两本未零差——不许退役")
        self.assertFalse(page_read.is_retired(self.db), "拒退不落标记")

    @mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_33_reconcile_after_retire_ignores_page_only_facts(self) -> None:
        """R⑤：退役后对账只核到退役序号——页-only 新事实对旧库不算「缺」。

        改前口径：活动面把「页在账而冻结后旧库缺」报红（退役后页-only 新事实必红
        ——对账自此永红，等于靠人记）。R98 目标三：退役后旧库封存，新事实只在
        页账；本用例钉退役态下 reconcile 绿。
        """
        self.seed_closed()
        code, detail = run_cli(["retire-old", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 0, detail)
        # 退役后页-only 再写一笔（页有旧库无——R⑤ 的「不算缺」形态）。
        # 写面必须真页-only：退役库 legacy 写＝红停（R97.6 退役库不许写）。
        # 事件取终局（returned）⇒ 租约生命周期批即收口，不留给 pending 面红。
        self._mode_switch._install({"read_mode": "page_ledger",
                                    "write_mode": "page_ledger_only"})
        lid = "ls-post-retire"
        lease.append_event(self.lease_draft(lid, event="returned"),
                           DEFAULT_LEDGER_LEASE, self.lease_policy)
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 0,
                         f"退役态对账不该把页-only 新事实当缺：{detail}")
        streams = detail["detail"]["streams"]
        self.assertEqual(streams["lease"]["problems"], [])

    @mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_34_before_retire_page_only_facts_still_count_as_missing(self) -> None:
        """对照：同一形态（页有旧库无）在**非退役态**照红、退役被拒——证明 R⑤ 的
        豁免确实由退役标记驱动，不是把「页有旧库缺」检查整个摘掉。"""
        self.seed_closed()
        self._mode_switch._install({"read_mode": "page_ledger",
                                    "write_mode": "page_ledger_only"})
        lease.append_event(self.lease_draft("ls-pre-retire"), DEFAULT_LEDGER_LEASE,
                           self.lease_policy)
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 1, "非退役态：页有旧库无照红")
        self.assertTrue(any("页在账" in p and "旧库缺" in p
                            for p in detail["detail"]["streams"]["lease"]["problems"]),
                        detail["detail"]["streams"]["lease"]["problems"])
        # 活动面未零差 ⇒ 不许退役（边界由退役动作自己守）。
        code, detail = run_cli(["retire-old", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 1, "未对平不许退役")
        self.assertFalse(page_read.is_retired(self.db))

    @mock.patch.dict(os.environ, {"SIH_LEDGER_CUTOVER_AUTHORIZED": "1"})
    def test_32_after_retire_reads_pages_and_never_falls_back(self) -> None:
        self.seed_closed()
        code, _ = run_cli(["retire-old", "--root", str(self.page_root),
                           "--db", str(self.db)])
        self.assertEqual(code, 0)
        # 审计仍验：页账全账判定绿（批清单齐、页合规）。
        code, detail = run_cli(["verify", "--root", str(self.page_root)])
        self.assertEqual(code, 0, detail)
        # 页账在场照读（退役不影响正常读面）。
        rows, problems = lease._load_rows_default(DEFAULT_LEDGER_LEASE,
                                                  self.lease_policy)
        self.assertEqual(problems, [])
        self.assertTrue(any(str(r.get("lease_id")) == "ls-rc-1" for r in rows))
        # 页账缺席 ⇒ 不回退读退役旧库（R102.1：读面不再看退役标记——缺席即明报红，
        # 退役核对归对账面，读面只有页账一本）。
        self.setenv("SIH_LEDGER_HOME", str(self.tmp / "no-pageroot"))
        with self.assertRaises(lease.LeaseError) as caught:
            lease._load_rows_default(DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertIn("页账该流缺席", str(caught.exception))
        with self.assertRaises(taskbook.PolicyError):
            taskbook._load_rows_default(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        with self.assertRaises(er.ledgerdb.LedgerError):
            er._load_rows_default(er.LEDGER)
        # 旧路保留：旗关（read_mode=legacy）照旧读库——R98.6 回滚路径一字不改。
        self.read_flag_off()
        rows, problems = lease._load_rows_default(DEFAULT_LEDGER_LEASE,
                                                  self.lease_policy)
        self.assertEqual(problems, [])
        self.assertTrue(any(str(r.get("lease_id")) == "ls-rc-1" for r in rows))


class CloseWiring(ReadoverBase):
    """型六：终局行后收口接线——cancel 双批清单；collect 早退空批不落清单。"""

    def test_40_cancel_closes_lease_and_run_batches(self) -> None:
        import subprocess
        self.flag_on()
        self.seed_genesis()
        # 诚实门（W3）：绿账须先冻结切正（旧库 legacy 行→档案＋cutover 页＋收口）。
        self.freeze_ledger()
        lid, rid = "ls-rw-1", "r-rw-1"
        # 取消事实要「清楚」（分支在场＋基线后零提交）——在本工作树的 git 里建一枚
        # 指向 HEAD 的临时分支（additive，收尾 -D 清掉），零工地（worktree 空串）。
        head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        self.assertTrue(head)
        branch = "law/readover-cancel-zx9"
        subprocess.run(["git", "-C", str(REPO), "branch", branch, head],
                       capture_output=True, text=True)
        self.addCleanup(subprocess.run,
                        ["git", "-C", str(REPO), "branch", "-D", branch],
                        capture_output=True)
        draft = self.lease_draft(lid)
        draft["run_id"] = rid
        draft["branch"] = branch
        draft["base_commit"] = head
        lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(self.run_draft(rid), DEFAULT_LEDGER_RUNS,
                                  self.taskbook_policy)
        # 已登记命令口：taskbook cancel（默认仓＝本仓，与直调同面）。
        # 沙盒约定随调用带过去（B-035）：本用例当场装上的模式只在进程内生效——子进程
        # 按法源缺省（页账写路）走会因缺页根 fail-closed；把同一形态经递票通道（带票）
        # 传给子进程（设备怎么读票一个字不动）。
        mode = self._mode_switch._current()
        with mode_session(read_mode=mode["read_mode"], write_mode=mode["write_mode"],
                          ticket="b035-readover-cancel"):
            result = _tb_cli("cancel", rid)
        self.assertEqual(result["status"], "ok", result)
        pages = self.all_pages()
        for batch in (writer.batch_key_lease(lid), writer.batch_key_run(rid)):
            got = [p for p in pages if p.get("batch_id") == batch
                   and p["kind"] == "batch_manifest"]
            self.assertEqual(len(got), 1, f"批 {batch} 终局行后恰一份清单")
        code, detail = run_cli(["checkpoint", "--root", str(self.page_root),
                                "--by", "integrator", "--via", "page_ledger-readover"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["verify", "--root", str(self.page_root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["reconcile", "--root", str(self.page_root),
                                "--db", str(self.db)])
        self.assertEqual(code, 0, detail)

    def test_41_collect_early_reject_closes_empty_batch(self) -> None:
        self.flag_on()
        # R102.1：页账读面遇「未切正页根」明报缺席红——本用例钉的是 collect 的
        # 早退语义（找不到 run 不落清单），读面回 legacy（写面双写不动）。
        self.read_flag_off()
        self.seed_genesis()
        # 沙盒约定随调用带过去（B-035）：子进程须与进程内同形态（读 legacy／写双写），
        # 否则按法源缺省（只写页）走，与断言口径漂。
        mode = self._mode_switch._current()
        with mode_session(read_mode=mode["read_mode"], write_mode=mode["write_mode"],
                          ticket="b035-readover-collect"):
            result = _tb_cli("collect", "no-such-run")
        self.assertEqual(result["status"], "reject", result)
        self.assertEqual([p for p in self.all_pages()
                          if p["kind"] == "batch_manifest"], [],
                         "空批收口不落清单")
        code, detail = run_cli(["verify-pages", "--root", str(self.page_root)])
        self.assertEqual(code, 0, detail)


if __name__ == "__main__":
    unittest.main()
