"""S3c 考题面：租约取消的「在跑会话」判定读 SQLite 流 taskbook-runs（切库收口）。

判据：core/law/ledger-policy.toml（流声明 taskbook-runs：kind_key=event／entity_key=run_id／
     库路 SIH_LEDGER_DB）＋ core/law/lease-policy.toml [wiring].taskbook_runs_path（旧账只读史）
执法面：py/lease.py::_session_stopped（S3c 切库）＋ py/ledgerdb.py（S1 底座，本批不改）

考题五型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 红例（核心）：库流 taskbook-runs 里 dispatched 行带活 pid ⇒ 取消必须拒
     （旧实现只读文件 → 看不到新派单行 → 误判已停 → 误放行取消）。
  ② 反例：库里 dispatched 行带死 pid ⇒ 取消放行（其余闸照旧：零提交／干净／身份一致）。
  ③ 回退：库不在盘 或 流无行 ⇒ 回退旧文件读法（迁移期兼容，S3b 之前的老派单行只在文件里）。
  ④ 坏库：库文件不是 SQLite 库 ⇒ 抛 LeaseError，拒取消，不静默放行（失败关闭）。
  ⑤ 零回红：既有 test_lease_cancel 全绿（在跑会话必须拒的那条不许回红）。

诚实面：全程 SIH_LEDGER_DB 指临时库（不写生产库）；旧账文件只读——本考题不改它一字。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
RUNS_STREAM = "taskbook-runs"


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and p.returncode:
        raise AssertionError(f"git {' '.join(args)} 红：{p.stdout}{p.stderr}")
    return p


def _sandbox(tmp: Path) -> Path:
    """沙箱仓（真 git，不碰仓内主检出）。"""
    repo = tmp / "repo"
    (repo / "core" / "law").mkdir(parents=True)
    (repo / "core" / "law" / "lease.ndjson").write_text("", encoding="utf-8")
    (repo / "core" / "law" / "taskbook-runs.ndjson").write_text("", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "master")
    _git(repo, "config", "user.email", "s3c@test.local")
    _git(repo, "config", "user.name", "s3c-test")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--no-verify", "-m", "base")
    return repo


def _site(repo: Path, tmp: Path, name: str = "one") -> tuple[Path, dict]:
    """建工地＋签租约（run_id＝run-<name>，与运行账的 entity_key 对齐）。"""
    wt = tmp / f"wt-{name}"
    branch = f"law/{name}"
    _git(repo, "worktree", "add", "-q", "-b", branch, str(wt), "master")
    policy = lease.load_policy(POLICY_PATH)
    base = _git(repo, "rev-parse", "master").stdout.strip()
    row = lease.seal(branch=branch, base_commit=base, holder="test",
                     worktree=str(wt), run_id=f"run-{name}", policy=policy, repo=repo)
    return wt, row


def _states(repo: Path) -> dict[str, str]:
    policy = lease.load_policy(POLICY_PATH)
    rows, problems = lease.load_ledger(repo / policy["ledger"]["path"], policy)
    if problems:
        raise AssertionError(problems)
    return {x["lease_id"]: x["state"] for x in lease.derive(rows, policy, lease.ahead_fn(repo))}


def _dead_pid() -> int:
    """一个确实不存在的 pid（先试 999999；不在盘就撞进程号段，再扫一段取第一个死的）。"""
    candidates = [999999, 999998, 999997, 4194303, 4194302]
    candidates.extend(range(99990, 99960, -1))
    for pid in candidates:
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, OverflowError, ValueError):
            return pid
        except PermissionError:
            continue
    raise AssertionError("找不到一个已死的 pid——造不了反例")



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


class LeaseCancelDbRunsTest(unittest.TestCase):
    """S3c 考题面：在跑会话判定切库（DB 优先／文件回退／坏库失败关闭）。"""

    def setUp(self) -> None:
        _pin_legacy_mode(self)
        self.tmp = Path(tempfile.mkdtemp(prefix="lease-s3c-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "ledger.sqlite"
        self._old_env = os.environ.get("SIH_LEDGER_DB")
        os.environ["SIH_LEDGER_DB"] = str(self.db)      # 库路隔离：不写生产库
        self.addCleanup(self._restore_env)
        self.policy = lease.load_policy(POLICY_PATH)

    def _restore_env(self) -> None:
        if self._old_env is None:
            os.environ.pop("SIH_LEDGER_DB", None)
        else:
            os.environ["SIH_LEDGER_DB"] = self._old_env

    # —— 夹具：往库流 taskbook-runs 写一行 dispatched ——
    def _payload(self, run_id: str, session_pid: int) -> dict:
        return {"run_id": run_id, "event": "dispatched", "ts": "2026-12-02T00:00:00Z",
                "spec_path": "spec.md", "spec_sha256": "d" * 64, "branch": "law/one",
                "worktree": str(self.tmp / "wt-one"), "backend": "mcode-exec", "seat": "M",
                "session_pid": session_pid, "output_file": str(self.tmp / "out.txt"),
                "note": "S3c 考题夹具", "steps": []}

    def _write_db_dispatched(self, run_id: str, session_pid: int) -> None:
        lpol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, lpol)
        self.addCleanup(conn.close)
        ledgerdb.init_db(conn)
        payload = self._payload(run_id, session_pid)
        ledgerdb.append_event(conn, RUNS_STREAM, "dispatched", run_id, payload,
                              ts=str(payload["ts"]), origin="live", policy=lpol)
        self.assertTrue(self.db.is_file(), "库文件没落盘")

    def _write_file_dispatched(self, repo: Path, run_id: str, session_pid: int) -> None:
        path = repo / "core" / "law" / "taskbook-runs.ndjson"
        row = self._payload(run_id, session_pid)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    # —— 型一：红例（核心）——
    def test_10_live_session_in_db_refuses_cancel(self):
        """库里有活会话 ⇒ 取消必须拒（旧实现读文件看不到 → 误放行）。"""
        repo = _sandbox(self.tmp)
        wt, row = _site(repo, self.tmp)
        self._write_db_dispatched(row["run_id"], os.getpid())
        with self.assertRaises(lease.LeaseError) as ctx:
            lease.cancel(row["lease_id"], policy=self.policy, repo=repo, reason="db 在跑")
        self.assertIn("在跑", str(ctx.exception))
        self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled", "取消竟然落了终态")
        self.assertTrue(wt.exists(), "取消竟然清了场")

    # —— 型二：反例 ——
    def test_20_dead_session_in_db_allows_cancel(self):
        """库里会话已停 ⇒ 取消放行（其余闸照旧：零提交／干净／身份一致）。"""
        repo = _sandbox(self.tmp)
        wt, row = _site(repo, self.tmp)
        self._write_db_dispatched(row["run_id"], _dead_pid())
        event = lease.cancel(row["lease_id"], policy=self.policy, repo=repo, reason="db 会话已停")
        self.assertEqual(event["event"], "cancelled")
        self.assertEqual(_states(repo)[row["lease_id"]], "cancelled")
        self.assertFalse(wt.exists(), "取消后工地仍在盘")

    # —— 型三：回退（迁移期兼容）——
    def test_30_db_absent_falls_back_to_legacy_file(self):
        """库不在盘 ⇒ 回退旧文件读法：文件里的活会话照样拒取消。"""
        repo = _sandbox(self.tmp)
        wt, row = _site(repo, self.tmp)
        self.assertFalse(self.db.exists(), "库本该不在盘（回退路径）")
        self._write_file_dispatched(repo, row["run_id"], os.getpid())
        with self.assertRaises(lease.LeaseError) as ctx:
            lease.cancel(row["lease_id"], policy=self.policy, repo=repo, reason="文件在跑")
        self.assertIn("在跑", str(ctx.exception))
        self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled")
        self.assertTrue(wt.exists())

    def test_31_db_stream_empty_falls_back_to_legacy_file(self):
        """库在盘但流无行 ⇒ 回退旧文件读法（S3b 之前的老派单行只在文件里）。"""
        repo = _sandbox(self.tmp)
        wt, row = _site(repo, self.tmp)
        lpol = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, lpol)
        self.addCleanup(conn.close)
        ledgerdb.init_db(conn)
        self.assertEqual(ledgerdb.count_events(conn, RUNS_STREAM), 0, "流本该是空的")
        self._write_file_dispatched(repo, row["run_id"], os.getpid())
        with self.assertRaises(lease.LeaseError) as ctx:
            lease.cancel(row["lease_id"], policy=self.policy, repo=repo, reason="文件在跑")
        self.assertIn("在跑", str(ctx.exception))
        self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled")

    # —— 型四：坏库 ⇒ 失败关闭 ——
    def test_40_corrupt_db_refuses_cancel(self):
        """库文件坏（不是 SQLite 库）⇒ 抛 LeaseError，拒取消，不静默放行。"""
        repo = _sandbox(self.tmp)
        wt, row = _site(repo, self.tmp)
        self.db.write_bytes(b"this is not a sqlite database at all")
        with self.assertRaises(lease.LeaseError) as ctx:
            lease.cancel(row["lease_id"], policy=self.policy, repo=repo, reason="坏库")
        self.assertIn("取消拒", str(ctx.exception))
        self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled", "坏库竟然放行了取消")
        self.assertTrue(wt.exists(), "坏库竟然清了场")

    # —— 型五：坏库时旧文件也不许当后门（文件说有活会话，库坏 ⇒ 仍拒）——
    def test_50_corrupt_db_does_not_fall_back_to_file(self):
        """库坏 ⇒ 失败关闭：即使旧文件说会话已停，也不许当「已停」放行。"""
        repo = _sandbox(self.tmp)
        wt, row = _site(repo, self.tmp)
        self._write_file_dispatched(repo, row["run_id"], _dead_pid())
        self.db.write_bytes(b"not a sqlite database")
        with self.assertRaises(lease.LeaseError) as ctx:
            lease.cancel(row["lease_id"], policy=self.policy, repo=repo, reason="坏库不放行")
        self.assertIn("取消拒", str(ctx.exception))
        self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled")


if __name__ == "__main__":
    unittest.main()
