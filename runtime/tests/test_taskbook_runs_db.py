"""运行账切库（S3b）考题面：默认账读写走 SQLite 流 taskbook-runs，旧账降为只读史。

法源：core/law/ledger-policy.toml（流声明 taskbook-runs／库路 SIH_LEDGER_DB／链参数）
     ＋ core/law/taskbook-policy.toml [runs]（事件型闭集＋字段闭集）
底座：py/ledgerdb.py（S1·只求值，判据住法源侧数据件）

考题五型（每型必须红得起来）：
  ① 写路径：默认账 append → 库流多行；旧账文件字节不变（只读史）。
  ② 读路径：默认账从库读；dispatched→collected 折叠正确（重放汇总）。
  ③ 迁移：空库 ＋ 旧账 N 行 ⇒ 首次读自动导入；verify_chain 绿；再读不重复（幂等）。
  ④ 显式临时路径：load_runs(tmp, policy) 仍按文件读（既有考题零改，临时账不入库）。
  ⑤ 负例：坏行／越闭集仍红（字段与事件闭集校验不放宽——切库不放宽纪律）。

诚实面：测试全程 SIH_LEDGER_DB 指临时库（不写生产库）；旧账文件只读——本考题不改它一字。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import ledgerdb  # noqa: E402 台账底座（S1·执行根只求值）
# 待开口：ledgerdb 的函数级读面（load_policy／connect／init_db／append_event／
# count_events／iter_events／verify_chain）无命令口——CLI 注册表「ledgerdb」行
# 只有 init／import／verify 三口（且账路只认本仓默认库）；待设备开口
# 「可指定账路的读写命令口」。
import taskbook  # noqa: E402 任务书闸执法面（py/taskbook.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"
STREAM = "taskbook-runs"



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


class TaskbookRunsDbTest(unittest.TestCase):
    """S3b 考题面：默认账走库流、旧账只读史、显式临时路径仍走文件。"""

    def setUp(self):
        _pin_legacy_mode(self)
        self.policy = taskbook.load_policy(POLICY_PATH)
        self.legacy = REPO_ROOT / str(self.policy["runs"]["path"])
        self.assertTrue(self.legacy.is_file(), "旧账文件不在盘（本批只作导入源与只读史）")
        self._legacy_bytes = self.legacy.read_bytes()
        self.addCleanup(self._restore_legacy)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old_env = os.environ.get("SIH_LEDGER_DB")
        os.environ["SIH_LEDGER_DB"] = str(Path(self._tmp.name) / "ledger.sqlite")
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self._old_env is None:
            os.environ.pop("SIH_LEDGER_DB", None)
        else:
            os.environ["SIH_LEDGER_DB"] = self._old_env

    def _restore_legacy(self):
        """旧账护栏：跑完把旧账文件恢复成跑前字节——本批不改它一字。

        实现坏了（走文件写）时断言照样红，但这道护栏不让坏实现污染仓内旧账。
        """
        try:
            if self.legacy.is_file() and self.legacy.read_bytes() != self._legacy_bytes:
                self.legacy.write_bytes(self._legacy_bytes)
        except OSError:
            pass

    # —— 夹具与读数小工具 ——
    def _row(self, run_id: str, event: str = "dispatched") -> dict:
        row = {f: "" for f in self.policy["runs"]["fields"]}
        row.update({"run_id": run_id, "event": event, "ts": "2026-12-02T00:00:00Z",
                    "spec_path": "spec.md", "spec_sha256": "c" * 64, "branch": "law/s3b",
                    "worktree": "/tmp/s3b", "backend": "mcode-exec", "seat": "M",
                    "session_pid": 0, "output_file": "/tmp/s3b/out.txt",
                    "note": "S3b 考题夹具", "steps": []})
        return row

    def _legacy_line_count(self) -> int:
        return len([ln for ln in self.legacy.read_text(encoding="utf-8").splitlines()
                    if ln.strip()])

    def _conn(self):
        conn = ledgerdb.connect(None, ledgerdb.load_policy())
        ledgerdb.init_db(conn)
        return conn

    def _stream_count(self) -> int:
        conn = self._conn()
        try:
            return ledgerdb.count_events(conn, STREAM)
        finally:
            conn.close()

    def _stream_payloads(self) -> list[dict]:
        conn = self._conn()
        try:
            return [dict(ev["payload"]) for ev in ledgerdb.iter_events(conn, STREAM)]
        finally:
            conn.close()

    # —— 考题①：写路径进库流；旧账文件一字不改 ——
    def test_01_write_path_goes_to_db_and_legacy_file_untouched(self):
        before_bytes = self.legacy.read_bytes()
        n_legacy = self._legacy_line_count()
        # 先读一次（触发首次自动导入），再写——计数基线清楚
        rows, problems = taskbook.load_runs(self.legacy, self.policy)
        self.assertEqual(problems, [], f"首次装载红：{problems}")
        self.assertEqual(len(rows), n_legacy, "旧账没被导入")
        taskbook.append_run_event(dict(self._row("tb-s3b-write")), self.legacy, self.policy)
        self.assertEqual(self._stream_count(), n_legacy + 1, "库流没多出这一行")
        self.assertEqual(self.legacy.read_bytes(), before_bytes, "旧账文件被改了（只读史）")
        hit = [r for r in self._stream_payloads() if r.get("run_id") == "tb-s3b-write"]
        self.assertEqual(len(hit), 1, "库流里没这一行")
        self.assertEqual(hit[0]["event"], "dispatched")

    # —— 考题②：读路径从库读；dispatched→collected 折叠正确 ——
    def test_02_read_path_from_db_and_fold(self):
        taskbook.append_run_event(dict(self._row("tb-s3b-fold")), self.legacy, self.policy)
        taskbook.append_run_event(dict(self._row("tb-s3b-fold", "collected")),
                                  self.legacy, self.policy)
        rows, problems = taskbook.load_runs(self.legacy, self.policy)
        self.assertEqual(problems, [], f"库读面装载红：{problems}")
        mine = [r for r in rows if str(r.get("run_id")) == "tb-s3b-fold"]
        self.assertEqual([r["event"] for r in mine], ["dispatched", "collected"])
        summary = taskbook.summarize_runs(rows, self.policy)
        self.assertGreaterEqual(summary["by_event"]["dispatched"], 1)
        per = [r for r in summary["runs"] if r["run_id"] == "tb-s3b-fold"]
        self.assertEqual(len(per), 1, "重放没折出这一单")
        self.assertEqual(per[0]["events"], ["dispatched", "collected"])

    # —— 考题③：迁移（空库＋旧账 ⇒ 自动导入；链绿；再读不重复）——
    def test_03_migration_auto_import_idempotent_and_chain_green(self):
        n_legacy = self._legacy_line_count()
        self.assertEqual(self._stream_count(), 0, "库本该是空的")
        rows, problems = taskbook.load_runs(self.legacy, self.policy)
        self.assertEqual(problems, [], f"迁移后装载红：{problems}")
        self.assertEqual(len(rows), n_legacy, "旧账没导全")
        conn = self._conn()
        try:
            self.assertEqual(ledgerdb.verify_chain(conn, STREAM), [], "哈希链红")
            self.assertEqual(ledgerdb.count_events(conn, STREAM), n_legacy)
        finally:
            conn.close()
        # 再读不重复（幂等）
        rows2, problems2 = taskbook.load_runs(self.legacy, self.policy)
        self.assertEqual(problems2, [])
        self.assertEqual(len(rows2), n_legacy, "再读多出重复行")
        self.assertEqual(self._stream_count(), n_legacy)

    # —— 考题④：显式临时路径仍按文件读（既有考题零改；不入库）——
    def test_04_explicit_temp_path_still_reads_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "runs.ndjson"
            taskbook.append_run_event(dict(self._row("tb-s3b-file")), p, self.policy)
            rows, problems = taskbook.load_runs(p, self.policy)
            self.assertEqual(problems, [], f"临时账装载红：{problems}")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["event"], "dispatched")
            self.assertEqual(self._stream_count(), 0, "临时路径不该写进台账库")

    # —— 考题⑤：负例——越闭集／坏行仍红（切库不放宽校验）——
    def test_05_bad_rows_and_out_of_closure_still_red(self):
        # 写侧：越闭集事件即拒（不因切库而放宽）
        bad = self._row("tb-s3b-bad")
        bad["event"] = "bogus"
        with self.assertRaises(taskbook.PolicyError):
            taskbook.append_run_event(dict(bad), self.legacy, self.policy)
        # 库侧绕过写侧塞坏行：读面照样红（字段／事件校验不放宽）
        conn = self._conn()
        try:
            ledgerdb.append_event(conn, STREAM, "bogus", "tb-s3b-bad",
                                  payload=dict(bad), ts="2026-12-02T00:00:00Z")
            ledgerdb.append_event(conn, STREAM, "taskbook_run", "tb-s3b-bad2",
                                  payload=["not", "an", "object"], ts="2026-12-02T00:00:01Z")
        finally:
            conn.close()
        rows, problems = taskbook.load_runs(self.legacy, self.policy)
        self.assertTrue(problems, "越闭集／坏行没被拒载")
        self.assertTrue(any("事件越闭集" in p for p in problems), f"没点名越闭集：{problems}")
        self.assertTrue(any("不是对象" in p for p in problems), f"没点名坏行：{problems}")


if __name__ == "__main__":
    unittest.main()
