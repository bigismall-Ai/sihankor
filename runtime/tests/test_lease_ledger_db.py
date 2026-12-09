#!/usr/bin/env python3
"""租约账切库考题面（test_lease_ledger_db）——五型（S3a 微批）。

判据：core/law/lease-policy.toml（账字段闭集／事件闭集／链头）；
底座判据：core/law/ledger-policy.toml（流声明 lease／库路／链参数）；
执法面：py/lease.py（默认账读写走 SQLite 流 lease）＋py/ledgerdb.py（底座，本批不改）。

五型（每型必须红得起来——断言「拒」而不是「没发生」）：
  一、写路径：默认账 append → 底座流 lease 多一行；旧账文件**字节不变**（只读史）；
  二、读路径：默认账 load_ledger 从 DB 读；注入 sealed→returned 后状态折叠＝returned；
  三、迁移：空库＋旧账 N 行 ⇒ 首次读自动导入（幂等）、verify_chain('lease') 绿、再读不重复；
  四、显式临时路径：load_ledger(临时件) 仍按文件读（既有考题零改），写面也不碰库；
  五、负例：坏行／越闭集／多键缺键仍红（字段校验一字不放宽——DB 面同样抓得住）。

纪律：库路一律显式临时路径（SIH_LEDGER_DB 指 tmp 库）——不写生产库、不碰旧账文件。
"""

from __future__ import annotations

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

import lease  # noqa: E402  租约执法面（py/lease.py）
import ledgerdb  # noqa: E402  台账底座（py/ledgerdb.py，S1 基建批）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
# 待开口：ledgerdb 的函数级读面（load_policy／connect／init_db／append_event／
# count_events／iter_events／verify_chain）无命令口——CLI 注册表「ledgerdb」行
# 只有 init／import／verify 三口（且账路只认本仓默认库）；待设备开口
# 「可指定账路的读写命令口」。

POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"
DEFAULT_LEDGER = PATHS.get("lease")
STREAM = "lease"



# 模式显式钉死（R97.7 迁移收尾／R98.7 生产值笔前置）：本件全部用例钉 legacy
# （读旧库、只写旧库）——旧路面机制考题不随法源 [page.mode] 生产值漂移。
_TEST_DIR = Path(__file__).resolve().parent
if str(_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(_TEST_DIR))
from _ledger_mode import ModeSwitch as _ModeSwitch  # noqa: E402


def _pin_legacy_mode(testcase) -> None:
    switch = _ModeSwitch()
    testcase.addCleanup(switch.close)
    switch._install({"read_mode": "legacy", "write_mode": "legacy_only"})


class LeaseLedgerDbBase(unittest.TestCase):
    """共用夹具：tmp 库路（SIH_LEDGER_DB 指临时库）＋仓内政策件。"""

    def setUp(self) -> None:
        _pin_legacy_mode(self)
        self.tmp = Path(tempfile.mkdtemp(prefix="lease-db-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"
        # 库路隔离：显式临时库——不写生产库
        patcher = mock.patch.dict(os.environ, {"SIH_LEDGER_DB": str(self.db)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.policy = lease.load_policy(POLICY_PATH)
        self.lpol = ledgerdb.load_policy()

    def conn(self):
        conn = ledgerdb.connect(self.db, self.lpol)
        self.addCleanup(conn.close)
        ledgerdb.init_db(conn)
        return conn

    def draft(self, lease_id: str, event: str, note: str | None = None) -> dict:
        """一行租约账草稿（恰是政策件的字段闭集——多一个少一个都不行）。"""
        return {"lease_id": lease_id, "event": event, "ts": "2026-12-02T00:00:00Z",
                "branch": "law/ledger-db-test", "base_commit": "0" * 40, "worktree": "",
                "holder": "test", "sealed_at": "2026-12-02T00:00:00Z",
                "run_id": "run-ledger-db-test",
                "note": note or f"db 测试行 {lease_id} {event}"}

    def file_row(self, event: str, lease_id: str = "ls-file-1") -> dict:
        """文件面的一行（12 键齐全：体＋prev＋hash——链由本件补）。"""
        body = self.draft(lease_id, event)
        body["prev"] = str(self.policy["ledger"]["genesis"])
        body["hash"] = lease.row_hash(body, body["prev"])
        return body

    def legacy_lines(self) -> list[str]:
        return [ln for ln in DEFAULT_LEDGER.read_text(encoding="utf-8").splitlines()
                if ln.strip()]


class WritePathTest(LeaseLedgerDbBase):
    """型一：写路径——默认账 append 落底座流 lease；旧账文件字节不变。"""

    def test_10_default_append_lands_in_db_and_legacy_file_untouched(self):
        before = DEFAULT_LEDGER.read_bytes()
        draft = self.draft("ls-db-write-1", "sealed")
        row = lease.append_event(draft, DEFAULT_LEDGER, self.policy)
        self.assertEqual(row["event"], "sealed")
        self.assertEqual(row["lease_id"], "ls-db-write-1")
        self.assertEqual(DEFAULT_LEDGER.read_bytes(), before,
                         "旧账文件被改了（它该是只读史）")
        conn = self.conn()
        hit = [r for r in ledgerdb.iter_events(conn, STREAM)
               if r["payload"].get("note") == draft["note"]]
        self.assertEqual(len(hit), 1, "默认账没写进底座流 lease")
        self.assertEqual(hit[0]["entity_key"], "ls-db-write-1")
        self.assertEqual(hit[0]["kind"], "sealed")
        self.assertEqual(ledgerdb.verify_chain(conn, STREAM, self.lpol), [],
                         "写完链不绿")


class ReadPathTest(LeaseLedgerDbBase):
    """型二：读路径——默认账从 DB 读；注入 sealed→returned 后状态折叠正确。"""

    def test_20_default_read_from_db_and_state_folds_to_returned(self):
        lid = "ls-db-read-1"
        lease.append_event(self.draft(lid, "sealed"), DEFAULT_LEDGER, self.policy)
        lease.append_event(self.draft(lid, "returned"), DEFAULT_LEDGER, self.policy)
        rows, problems = lease.load_ledger(DEFAULT_LEDGER, self.policy)
        self.assertEqual(problems, [], "默认账装载即验没过")
        mine = [r for r in rows if str(r.get("lease_id")) == lid]
        self.assertEqual(len(mine), 2, "DB 面没读到注入的两行")
        self.assertEqual([r["event"] for r in mine], ["sealed", "returned"])
        states = {L["lease_id"]: L["state"] for L in
                  lease.derive(rows, self.policy, lease.ahead_fn(REPO))}
        self.assertEqual(states[lid], "returned", "状态折叠错了")

    def test_21_sealed_only_row_reads_as_sealed(self):
        lid = "ls-db-read-2"
        lease.append_event(self.draft(lid, "sealed"), DEFAULT_LEDGER, self.policy)
        rows, problems = lease.load_ledger(DEFAULT_LEDGER, self.policy)
        self.assertEqual(problems, [])
        states = {L["lease_id"]: L["state"] for L in
                  lease.derive(rows, self.policy, lease.ahead_fn(REPO))}
        self.assertEqual(states[lid], "sealed")


class MigrationTest(LeaseLedgerDbBase):
    """型三：迁移——空库＋旧账 N 行 ⇒ 首次读自动导入（幂等）＋链绿＋再读不重复。"""

    def test_30_first_read_auto_imports_legacy_idempotently(self):
        legacy = self.legacy_lines()
        self.assertTrue(legacy, "旧账文件没行——测不到迁移")
        conn = self.conn()
        self.assertEqual(ledgerdb.count_events(conn, STREAM), 0,
                         "库本该是空的（导入还没发生）")
        rows, problems = lease.load_ledger(DEFAULT_LEDGER, self.policy)
        self.assertEqual(problems, [], "导入后装载即验没过")
        self.assertEqual(len(rows), len(legacy), "导入行数与旧账对不上")
        self.assertEqual(ledgerdb.count_events(conn, STREAM), len(legacy))
        self.assertEqual(ledgerdb.verify_chain(conn, STREAM, self.lpol), [],
                         "导入后链不绿")
        # 再读：不重复导入
        rows2, problems2 = lease.load_ledger(DEFAULT_LEDGER, self.policy)
        self.assertEqual(problems2, [])
        self.assertEqual(len(rows2), len(legacy), "二次读重复导入")
        self.assertEqual(ledgerdb.count_events(conn, STREAM), len(legacy),
                         "二次读多落了行")

    def test_31_imported_payload_equals_legacy_rows(self):
        conn = self.conn()
        lease.load_ledger(DEFAULT_LEDGER, self.policy)
        src = [json.loads(ln) for ln in self.legacy_lines()]
        got = [r["payload"] for r in ledgerdb.iter_events(conn, STREAM)]
        self.assertEqual(got, src, "导入的 payload 与旧账行逐条对不上")
        self.assertTrue(all(r["origin"] == "legacy" for r in
                            ledgerdb.iter_events(conn, STREAM)))


class ExplicitPathTest(LeaseLedgerDbBase):
    """型四：显式临时路径——仍按文件读（既有考题零改），写面也不碰库。"""

    def test_40_explicit_temp_path_reads_and_writes_file(self):
        tmp_ledger = self.tmp / "lease-tmp.ndjson"
        tmp_ledger.write_text(
            json.dumps(self.file_row("sealed"), ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8")
        rows, problems = lease.load_ledger(tmp_ledger, self.policy)
        self.assertEqual(problems, [], "显式临时路径装载即验没过")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event"], "sealed")
        conn = self.conn()
        before = ledgerdb.count_events(conn, STREAM)
        lease.append_event(self.draft("ls-db-file-1", "renewed"), tmp_ledger, self.policy)
        self.assertEqual(ledgerdb.count_events(conn, STREAM), before,
                         "显式临时路径写进了底座流")
        rows2, problems2 = lease.load_ledger(tmp_ledger, self.policy)
        self.assertEqual(problems2, [])
        self.assertEqual(len(rows2), 2, "显式临时路径没追加到文件")


class NegativeTest(LeaseLedgerDbBase):
    """型五：负例——坏行／越闭集／多键缺键仍红（字段校验不放宽）。"""

    def test_50_bad_json_line_still_red_in_file_mode(self):
        bad = self.tmp / "bad.ndjson"
        bad.write_text('{"lease_id": "x"}\nnot-json\n', encoding="utf-8")
        _rows, problems = lease.load_ledger(bad, self.policy)
        self.assertTrue(problems, "坏行没被抓住")
        self.assertTrue(any("不是 JSON" in p for p in problems), problems)

    def test_51_extra_and_missing_keys_still_red_in_file_mode(self):
        row = self.file_row("sealed")
        row["bogus"] = 1
        bad = self.tmp / "extra.ndjson"
        bad.write_text(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n",
                       encoding="utf-8")
        _rows, problems = lease.load_ledger(bad, self.policy)
        self.assertTrue(problems, "多键没被抓住")
        self.assertTrue(any("多键" in p for p in problems), problems)
        row2 = self.file_row("sealed")
        row2.pop("holder")
        bad2 = self.tmp / "missing.ndjson"
        bad2.write_text(json.dumps(row2, ensure_ascii=False, sort_keys=True) + "\n",
                        encoding="utf-8")
        _rows2, problems2 = lease.load_ledger(bad2, self.policy)
        self.assertTrue(problems2, "缺键没被抓住")
        self.assertTrue(any("缺键" in p for p in problems2), problems2)

    def test_52_event_outside_closed_set_still_red_in_file_mode(self):
        row = self.file_row("sealed")
        row["event"] = "not_an_event"
        bad = self.tmp / "event.ndjson"
        bad.write_text(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n",
                       encoding="utf-8")
        _rows, problems = lease.load_ledger(bad, self.policy)
        self.assertTrue(problems, "越事件闭集没被抓住")
        self.assertTrue(any("事件越闭集" in p for p in problems), problems)

    def test_53_append_with_extra_key_refused_in_db_mode(self):
        draft = self.draft("ls-db-neg-1", "sealed")
        draft["bogus"] = 1
        with self.assertRaises(lease.LeaseError) as cm:
            lease.append_event(draft, DEFAULT_LEDGER, self.policy)
        self.assertIn("字段越闭集", str(cm.exception))
        self.assertEqual(ledgerdb.count_events(self.conn(), STREAM), 0,
                         "越闭集的行还是落了库")

    def test_54_append_with_event_outside_closed_set_refused_in_db_mode(self):
        draft = self.draft("ls-db-neg-2", "not_an_event")
        with self.assertRaises(lease.LeaseError) as cm:
            lease.append_event(draft, DEFAULT_LEDGER, self.policy)
        self.assertIn("事件越闭集", str(cm.exception))
        self.assertEqual(ledgerdb.count_events(self.conn(), STREAM), 0)

    def test_55_bad_row_injected_into_db_is_caught_by_reader(self):
        """绕过写面闸手写进库的坏行，读面照样抓（闸可杀，不自证）。"""
        conn = self.conn()
        ledgerdb.append_event(conn, STREAM, "sealed", "ls-db-neg-3",
                              {"lease_id": "ls-db-neg-3", "event": "sealed", "bogus": 1},
                              ts="2026-12-02T00:00:00Z", origin="live", policy=self.lpol)
        _rows, problems = lease.load_ledger(DEFAULT_LEDGER, self.policy)
        self.assertTrue(problems, "库里越闭集的行没被读面抓住")
        self.assertTrue(any("缺键" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
