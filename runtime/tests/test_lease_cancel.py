"""P-228 / LSE-14：零提交废弃工地必须有正规取消出口；有活、脏面、在跑都必须拒。

S3c 起取消前的「在跑会话」判定先读台账库流 taskbook-runs（S3b 后新派单行只进库）；
库面没有可判的行时回退旧文件读法——既有考题的语义不变（沙箱仓的运行账仍走文件面）。
本文件另加库路隔离（SIH_LEDGER_DB 指临时库）——既有考题不碰生产库，断言一字未改。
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
import boot  # noqa: E402  唯一引导件（根／路径句柄／按名取命令句柄／按名跑设备）
PATHS = boot.paths(REPO)
import lease  # noqa: E402
import taskbook  # noqa: E402
from tests._tb_cli import tb_cli  # noqa: E402 共享帮手（P3-B11-OPENINGS：四处并一份）
# 待开口：taskbook 的函数级读面（dispatch／collect／cancel／runs 已有登记命令口，
# 本文件已改经 boot.call；其余 load_policy／append_run_event／load_runs／
# summarize_runs／dispatch 的假后端注入无命令口）——待设备开口
# 「可注入替身后端／可指定账路的命令口」。

POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"
TB_POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"


def _tb_cli(*argv: str) -> dict:
    """经总台跑 taskbook 子命令（已登记命令口；沙箱仓经 --repo 给）。

    taskbook 的 cancel／collect 已有登记命令（CLI 注册表「taskbook」行），
    故这里改经 ``boot.call`` 走真入口，不再直调设备函数。

    实现并成一份（runtime/tests/_tb_cli.py·P3-B11-OPENINGS）：四处重复的抄本
    会各自漂；回执四格（exit/status/detail/stderr），末行 JSON 解析不出当场红。

    **沙盒约定随调用带过去（B-035）**：本件钉 legacy（读旧库、只写旧库）——进程内
    那条装载缝只对本进程有效，子进程按法源缺省（页账写路）走会因缺页根 fail-closed。
    故起设备时把同一形态经账本线自己的递票通道（带非空票）带过去；设备怎么读票不动。
    """
    with _session_pin(read_mode="legacy", write_mode="legacy_only",
                      ticket="b035-lease-cancel"):
        return tb_cli(*argv)


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and p.returncode:
        raise AssertionError(f"git {' '.join(args)} 红：{p.stdout}{p.stderr}")
    return p


def _sandbox(tmp: Path) -> Path:
    repo = tmp / "repo"
    (repo / "core" / "law").mkdir(parents=True)
    (repo / "core" / "law" / "lease.ndjson").write_text("", encoding="utf-8")
    (repo / "core" / "law" / "taskbook-runs.ndjson").write_text("", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "master")
    _git(repo, "config", "user.email", "cancel@test.local")
    _git(repo, "config", "user.name", "cancel-test")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--no-verify", "-m", "base")
    return repo


def _site(repo: Path, tmp: Path, name: str = "one") -> tuple[Path, dict]:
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



# 模式显式钉死（R97.7 迁移收尾／R98.7 生产值笔前置）：本件全部用例钉 legacy
# （读旧库、只写旧库）——旧路面机制考题不随法源 [page.mode] 生产值漂移。
_TEST_DIR = Path(__file__).resolve().parent
if str(_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(_TEST_DIR))
from _ledger_mode import ModeSwitch as _ModeSwitch  # noqa: E402
from _ledger_mode import session_pin as _session_pin  # noqa: E402  递票通道（带票、子进程可继承）


def _pin_legacy_mode(testcase) -> None:
    switch = _ModeSwitch()
    testcase.addCleanup(switch.close)
    switch._install({"read_mode": "legacy", "write_mode": "legacy_only"})


class _DbIsolation(unittest.TestCase):
    """库路隔离：SIH_LEDGER_DB 指临时库——既有考题零写生产库（断言不变）。"""

    def setUp(self) -> None:
        _pin_legacy_mode(self)
        tmp = tempfile.mkdtemp(prefix="lease-cancel-db-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self._old_env = os.environ.get("SIH_LEDGER_DB")
        os.environ["SIH_LEDGER_DB"] = str(Path(tmp) / "ledger.sqlite")
        self.addCleanup(self._restore_env)

    def _restore_env(self) -> None:
        if self._old_env is None:
            os.environ.pop("SIH_LEDGER_DB", None)
        else:
            os.environ["SIH_LEDGER_DB"] = self._old_env


class LeaseCancelTest(_DbIsolation):
    def test_zero_commit_clean_site_cancel_returns_slot_and_removes_site(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            wt, row = _site(repo, tmp)
            policy = lease.load_policy(POLICY_PATH)
            event = lease.cancel(row["lease_id"], policy=policy, repo=repo,
                                 reason="zero-commit abandoned")
            self.assertEqual(event["event"], "cancelled")
            self.assertEqual(_states(repo)[row["lease_id"]], "cancelled")
            self.assertFalse(wt.exists(), "取消后工地仍在盘")
            self.assertNotEqual(_git(repo, "rev-parse", "--verify", "refs/heads/law/one",
                                     check=False).returncode, 0,
                                "取消后零提交分支仍在盘")
            # 终态不占排他，也不占押金。
            lease.seal(branch="law/one", base_commit=_git(repo, "rev-parse", "master").stdout.strip(),
                       holder="test", worktree="", run_id="run-new", policy=policy, repo=repo)

    def test_dirty_site_refused_without_event(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            wt, row = _site(repo, tmp)
            (wt / "dirty.txt").write_text("work\n", encoding="utf-8")
            policy = lease.load_policy(POLICY_PATH)
            with self.assertRaises(lease.LeaseError) as ctx:
                lease.cancel(row["lease_id"], policy=policy, repo=repo, reason="dirty")
            self.assertIn("脏", str(ctx.exception))
            self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled")
            self.assertTrue(wt.exists())

    def test_committed_site_refused_without_event(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            wt, row = _site(repo, tmp)
            (wt / "work.txt").write_text("real work\n", encoding="utf-8")
            _git(wt, "add", "-A")
            _git(wt, "commit", "-q", "--no-verify", "-m", "feat: real work")
            policy = lease.load_policy(POLICY_PATH)
            with self.assertRaises(lease.LeaseError) as ctx:
                lease.cancel(row["lease_id"], policy=policy, repo=repo, reason="has commit")
            self.assertIn("提交", str(ctx.exception))
            self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled")
            self.assertTrue(wt.exists())

    def test_cancel_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            _wt, row = _site(repo, tmp)
            policy = lease.load_policy(POLICY_PATH)
            first = lease.cancel(row["lease_id"], policy=policy, repo=repo, reason="done")
            second = lease.cancel(row["lease_id"], policy=policy, repo=repo, reason="again")
            self.assertEqual(first["hash"], second["hash"])
            rows, problems = lease.load_ledger(repo / policy["ledger"]["path"], policy)
            self.assertEqual(problems, [])
            self.assertEqual(len([r for r in rows if r["event"] == "cancelled"]), 1)

    def test_running_taskbook_session_refused(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            wt, row = _site(repo, tmp)
            # 当前测试进程 pid 必然活着；写进运行账即模拟在跑会话。
            run = {"run_id": row["run_id"], "event": "dispatched", "ts": "2026-12-01T00:00:00Z",
                   "spec_path": "spec.md", "spec_sha256": "0" * 64, "branch": row["branch"],
                   "worktree": str(wt), "backend": "test", "seat": "test",
                   "session_pid": __import__("os").getpid(), "output_file": "out.txt",
                   "note": "running fixture", "steps": []}
            taskbook.append_run_event(run, repo / "core" / "law" / "taskbook-runs.ndjson",
                                      taskbook.load_policy(TB_POLICY_PATH))
            policy = lease.load_policy(POLICY_PATH)
            with self.assertRaises(lease.LeaseError) as ctx:
                lease.cancel(row["lease_id"], policy=policy, repo=repo, reason="running")
            self.assertIn("在跑", str(ctx.exception))
            self.assertNotEqual(_states(repo)[row["lease_id"]], "cancelled")


class TaskbookCancelTest(_DbIsolation):
    def test_taskbook_cancel_writes_both_ledgers_and_collect_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            wt, row = _site(repo, tmp)
            policy = taskbook.load_policy(TB_POLICY_PATH)
            run = {"run_id": row["run_id"], "event": "dispatched", "ts": "2026-12-01T00:00:00Z",
                   "spec_path": "spec.md", "spec_sha256": "0" * 64, "branch": row["branch"],
                   "worktree": str(wt), "backend": "test", "seat": "test",
                   "session_pid": 0, "output_file": "out.txt", "note": "stopped fixture",
                   "steps": []}
            taskbook.append_run_event(run, repo / policy["runs"]["path"], policy)
            # 已登记命令口：taskbook cancel（沙箱仓经 --repo 给）。
            result = _tb_cli("cancel", row["run_id"], "--repo", str(repo),
                             "--reason", "zero-commit abandoned")
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(_states(repo)[row["lease_id"]], "cancelled")
            rows, problems = taskbook.load_runs(repo / policy["runs"]["path"], policy)
            self.assertEqual(problems, [])
            self.assertEqual(rows[-1]["event"], "cancelled")
            # 已登记命令口：taskbook collect（取消后收稿应拒）。
            refused = _tb_cli("collect", row["run_id"], "--repo", str(repo),
                              "--main-checkout", str(repo), "--wait", "0")
            self.assertEqual(refused["status"], "reject")
            self.assertIn("取消", refused["detail"].get("reason", ""))

    def test_partial_cancel_repairs_lease_without_duplicate_run_event(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _sandbox(tmp)
            wt, row = _site(repo, tmp)
            policy = taskbook.load_policy(TB_POLICY_PATH)
            base = {"run_id": row["run_id"], "ts": "2026-12-01T00:00:00Z",
                    "spec_path": "spec.md", "spec_sha256": "0" * 64, "branch": row["branch"],
                    "worktree": str(wt), "backend": "test", "seat": "test",
                    "session_pid": 0, "output_file": "out.txt", "note": "fixture", "steps": []}
            taskbook.append_run_event({**base, "event": "dispatched"}, repo / policy["runs"]["path"], policy)
            taskbook.append_run_event({**base, "event": "cancelled"}, repo / policy["runs"]["path"], policy)
            # 已登记命令口：taskbook cancel（沙箱仓经 --repo 给）。
            result = _tb_cli("cancel", row["run_id"], "--repo", str(repo),
                             "--reason", "repair")
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(_states(repo)[row["lease_id"]], "cancelled")
            rows, problems = taskbook.load_runs(repo / policy["runs"]["path"], policy)
            self.assertEqual(problems, [])
            self.assertEqual(len([r for r in rows if r["event"] == "cancelled"]), 1)


if __name__ == "__main__":
    unittest.main()
