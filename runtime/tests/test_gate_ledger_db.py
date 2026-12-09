#!/usr/bin/env python3
"""门禁账切库考题面（test_gate_ledger_db）——五型（S2 批次书原文口径）。

一 写路径：append_ledger_row 落 DB 流 gate 一行，旧 core/law/gate-ledger.ndjson 字节不变；
二 读路径：默认 load_ledger(LEDGER) 读 DB 流末行（含 gates 字典），注入两行后末行正确；
三 迁移：空库＋旧账 N 行 ⇒ 首读自动导入 N 行、verify_chain('gate') 绿、再读不重复导入；
四 显式路径回归：load_ledger(tmp) 仍按旧文件逐行读（旧测试面零改）；
五 失败关闭：政策件缺段／库路不可解析 ⇒ LedgerError（不静默降级回旧文件）。

跑法：`cd runtime && env PYTHONPATH=.:../py python3 -m unittest tests.test_gate_ledger_db`
坏料全住 tempfile（SIH_LEDGER_DB 指临时库）——跑考题不碰生产库、不碰旧账文件（原件一字不改）。
授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」「台账进 sqlite，用数据库排队
事务来管理」→ RUL ledger-sqlite-s1（底座批 S1）→ S2 门禁账切库批 → 本件。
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

import enforcement_registry as er  # noqa: E402
# 待开口：enforcement-registry 的函数级读面无命令口——CLI 注册表
# 「enforcement-registry」行只有 scan／stats／verify／--staged 四口，
# 且都只认本仓；待设备开口「可传仓根与账路的命令口」。
import ledgerdb  # noqa: E402
from ledgerdb import LedgerError  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

LEGACY_GATE = PATHS.get("gate_ledger")


def _row(commit: str, gates: dict | None = None, ts: str = "2026-12-02T00:00:00Z") -> dict:
    """旧门禁账行同形：{ts, commit, dirty, gates, gates_sha}。"""
    return {"ts": ts, "commit": commit, "dirty": False,
            "gates": gates if gates is not None else {"自检": "ok"},
            "gates_sha": "deadbeefdeadbeef"}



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


class _IsolatedDb(unittest.TestCase):
    """基座：每个考题用例一个临时库（SIH_LEDGER_DB 指路），绝不碰生产库。"""

    def setUp(self):
        _pin_legacy_mode(self)
        self.tmp = Path(tempfile.mkdtemp(prefix="s2-gate-ledger-"))
        self._env_backup = os.environ.get("SIH_LEDGER_DB")
        os.environ["SIH_LEDGER_DB"] = str(self.tmp / "ledger.sqlite")

    def tearDown(self):
        if self._env_backup is None:
            os.environ.pop("SIH_LEDGER_DB", None)
        else:
            os.environ["SIH_LEDGER_DB"] = self._env_backup
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _conn(self):
        policy = ledgerdb.load_policy()
        conn = ledgerdb.connect(policy=policy)
        ledgerdb.init_db(conn)
        return conn


class GateLedgerWritePath(_IsolatedDb):
    """一 写路径：落库不落文件（旧文件字节不变）。"""

    def test_append_writes_db_and_leaves_legacy_file_untouched(self):
        before = LEGACY_GATE.read_bytes()
        # 首读触发旧账自动导入（空库＋旧账在盘）——先取基线行数，再写一行
        er.load_ledger(er.LEDGER)
        conn = self._conn()
        before_n = ledgerdb.count_events(conn, "gate")
        conn.close()

        row = er.append_ledger_row({"自检": "ok", "覆盖": "ok"})

        after = LEGACY_GATE.read_bytes()
        self.assertEqual(before, after, "旧门禁账文件字节必须不变（只读史）")

        conn = self._conn()
        try:
            n = ledgerdb.count_events(conn, "gate")
            events = list(ledgerdb.iter_events(conn, "gate"))
        finally:
            conn.close()
        self.assertEqual(n, before_n + 1, "DB 流 gate 必须多一行")
        self.assertEqual(events[-1]["kind"], "gate_run", "事件型＝gate_run")
        self.assertEqual(events[-1]["entity_key"], row["commit"], "实体键＝被跑批的提交")
        payload = events[-1]["payload"]
        self.assertEqual(set(payload), set(row), "payload 字段须与旧行同形")
        self.assertEqual(payload["gates"], {"自检": "ok", "覆盖": "ok"}, "gates 字典须逐字段同")
        self.assertEqual(payload["commit"], row["commit"])
        self.assertEqual(payload["gates_sha"], row["gates_sha"])
        self.assertEqual(payload["dirty"], er.git_dirty(),
                         "dirty 记盘上实况（已跟踪件脏即 true）")

    def test_chain_stays_green_after_append(self):
        er.append_ledger_row({"自检": "ok"})
        conn = self._conn()
        try:
            problems = ledgerdb.verify_chain(conn, "gate")
        finally:
            conn.close()
        self.assertEqual(problems, [], f"写后链必须绿：{problems}")


class GateLedgerReadPath(_IsolatedDb):
    """二 读路径：默认读 DB 流末行。"""

    def _seed(self, rows: list[dict]) -> None:
        conn = self._conn()
        try:
            for r in rows:
                ledgerdb.append_event(conn, "gate", "gate_run", r["commit"], r, ts=r["ts"])
        finally:
            conn.close()

    def test_default_load_reads_db_last_row(self):
        self._seed([_row("a" * 40), _row("b" * 40, gates={"自检": "ok", "覆盖": "ok"})])
        rows = er.load_ledger(er.LEDGER)
        self.assertEqual(len(rows), 2, "DB 流两行")
        last = rows[-1]
        self.assertEqual(last["commit"], "b" * 40, "末行＝流内最后一行")
        self.assertEqual(last["gates"], {"自检": "ok", "覆盖": "ok"}, "末行含 gates 字典")

    def test_default_load_reads_empty_db_as_empty(self):
        """旧账不在盘 ⇒ 空库读面＝空行面（不造空行、不退回别处）。"""
        missing = self.tmp / "no-such-gate-ledger.ndjson"
        with mock.patch.object(er, "LEDGER", missing):
            rows = er.load_ledger(er.LEDGER)
        self.assertEqual(rows, [], "空库读面＝空行面（不退回旧文件）")

    def test_read_is_dedup_on_identical_payload(self):
        row = _row("c" * 40)
        self._seed([row, dict(row)])
        rows = er.load_ledger(er.LEDGER)
        self.assertEqual(len(rows), 1, "同 payload 只留一条（照旧文件读法去重）")


class GateLedgerMigration(_IsolatedDb):
    """三 迁移：空库首读自动导入旧账，幂等不重复落。"""

    def _legacy_with(self, n: int) -> Path:
        path = self.tmp / "gate-ledger.ndjson"
        lines = [json.dumps(_row(f"{i:040d}"), ensure_ascii=False) for i in range(n)]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_first_read_imports_legacy_rows_idempotently(self):
        legacy = self._legacy_with(3)
        with mock.patch.object(er, "LEDGER", legacy):
            rows = er.load_ledger(er.LEDGER)
            self.assertEqual(len(rows), 3, "首读自动导入 N 行")
            conn = self._conn()
            try:
                self.assertEqual(ledgerdb.count_events(conn, "gate"), 3, "库里 3 行")
                problems = ledgerdb.verify_chain(conn, "gate")
                self.assertEqual(problems, [], f"导入后链必须绿：{problems}")
                origins = {ev["origin"] for ev in ledgerdb.iter_events(conn, "gate")}
                self.assertEqual(origins, {"legacy"}, "导入行 origin＝legacy")
            finally:
                conn.close()
            # 再读一次：不得重复导入
            rows2 = er.load_ledger(er.LEDGER)
            self.assertEqual(len(rows2), 3, "再读不重复导入")
            conn = self._conn()
            try:
                self.assertEqual(ledgerdb.count_events(conn, "gate"), 3, "库里仍是 3 行")
            finally:
                conn.close()

    def test_import_does_not_touch_legacy_file_bytes(self):
        legacy = self._legacy_with(2)
        before = legacy.read_bytes()
        with mock.patch.object(er, "LEDGER", legacy):
            er.load_ledger(er.LEDGER)
        self.assertEqual(legacy.read_bytes(), before, "导入不得改旧账文件一字")

    def test_live_row_after_legacy_is_the_last_row(self):
        legacy = self._legacy_with(2)
        with mock.patch.object(er, "LEDGER", legacy):
            er.load_ledger(er.LEDGER)
            er.append_ledger_row({"自检": "ok"}, ledger_path=er.LEDGER)
            rows = er.load_ledger(er.LEDGER)
        self.assertEqual(len(rows), 3, "旧账 2 行＋新跑批 1 行")
        self.assertIn("gates", rows[-1], "末行＝新跑批行")


class GateLedgerExplicitPathRegression(_IsolatedDb):
    """四 显式路径回归：旧文件读法零改（旧测试面不动的保证）。"""

    def test_explicit_path_reads_old_file(self):
        path = self.tmp / "l.ndjson"
        row = _row("d" * 40)
        line = json.dumps(row, ensure_ascii=False)
        path.write_text(line + "\n" + line + "\n", encoding="utf-8")
        rows = er.load_ledger(path)
        self.assertEqual(len(rows), 1, "逐字节相同行读方去重（旧口径）")

        path.write_text(line + "\n"
                        + json.dumps(dict(row, gates_sha="f" * 16), ensure_ascii=False) + "\n",
                        encoding="utf-8")
        rows = er.load_ledger(path)
        self.assertEqual(len(rows), 2, "冲突行都保留（旧口径）")

    def test_explicit_path_append_still_writes_file(self):
        path = self.tmp / "l.ndjson"
        er.append_ledger_row({"自检": "ok"}, ledger_path=path)
        rows = er.load_ledger(path)
        self.assertEqual(len(rows), 1, "显式路径形态仍旧文件追加")
        self.assertEqual(rows[0]["gates"], {"自检": "ok"})

    def test_explicit_path_does_not_touch_db(self):
        path = self.tmp / "l.ndjson"
        conn = self._conn()
        before_n = ledgerdb.count_events(conn, "gate")
        conn.close()
        er.append_ledger_row({"自检": "ok"}, ledger_path=path)
        conn = self._conn()
        try:
            self.assertEqual(ledgerdb.count_events(conn, "gate"), before_n,
                             "显式路径形态不落库")
        finally:
            conn.close()


class GateLedgerFailClosed(_IsolatedDb):
    """五 失败关闭：政策件不合／库路不可解析 ⇒ LedgerError（不静默降级）。"""

    def test_broken_policy_refuses_to_load(self):
        bad = self.tmp / "bad-policy.toml"
        bad.write_text("[db]\npath_env = \"X\"\n", encoding="utf-8")  # 缺 [chain]／[streams]
        with self.assertRaises(LedgerError):
            ledgerdb.load_policy(bad)

    def test_unresolvable_db_path_refuses_to_load(self):
        bad = self.tmp / "bad-path.toml"
        bad.write_text(
            "[db]\npath_env = \"X\"\ndefault_path = \"~definitely_not_a_user~\"\n"
            "journal_mode = \"wal\"\nbusy_timeout_ms = 5000\n"
            "[chain]\ngenesis = \"G\"\nalgorithm = \"sha256\"\n"
            "[streams.gate]\nlegacy_path = \"core/law/gate-ledger.ndjson\"\n"
            "kind_key = \"\"\ndefault_kind = \"gate_run\"\nentity_key = \"commit\"\n",
            encoding="utf-8")
        with self.assertRaises(LedgerError):
            ledgerdb.load_policy(bad)

    def test_db_read_path_raises_instead_of_falling_back_to_legacy_file(self):
        """政策件装载红 ⇒ 读面抛错（不静默退回旧文件读法）。"""
        with mock.patch.object(ledgerdb, "load_policy",
                               side_effect=LedgerError("政策件装载红（fail-closed）")):
            with self.assertRaises(LedgerError):
                er.load_ledger(er.LEDGER)
            with self.assertRaises(LedgerError):
                er.append_ledger_row({"自检": "ok"})

    def test_verify_freshness_reports_red_on_broken_db(self):
        """新鲜度判读遇库面红 ⇒ 报红单（不抛异常、不静默绿）。"""
        with mock.patch.object(ledgerdb, "load_policy",
                               side_effect=LedgerError("政策件装载红（fail-closed）")):
            problems = er.ledger_freshness_problems(er.LEDGER, head="a" * 40)
        self.assertTrue(problems, "库面读不了必须报红单")
        self.assertIn("fail-closed", problems[0])


if __name__ == "__main__":
    unittest.main()
