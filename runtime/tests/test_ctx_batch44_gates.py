"""批 44：两个确定性 bug 的回归门（批 41 的 TB 实测暴露）。

一 `final.rejected` 的提示**只投递一次**：投递判据必须能从账本重放得出
   （该条拒收之后出现过至少一次同 actor 的 `model.requested` 就算已投递），
   文本按**投递时**的账本现算（present 成功了就不再写「没有成功的 present」）。
   病根：TB cargo41 被同一句过期提示反复催，模型 present 了 21 次仍出不来。
二 `shell.timeout_s` 夹到 [1, 300]（缺省 120）、`background_job` 夹到 [1, 1800]：
   请求值与生效值都写进回执与账本摘要；超时被杀时回 `timed_out` 与 `killed_after_s`。
   病根：sound-change-cascade 里模型给 `timeout_s=3000`，一条命令吃光时间盒、零产物。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.devices import (DeviceError, background_job, present,  # noqa: E402
                               shell, task_done)
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.gateway import Gateway  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

BASE = "old content\n"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.name", "fixture")
    _git(root, "config", "user.email", "fixture@localhost")
    (root / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (root / "base.txt").write_text(BASE, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "初始版本")
    return root


def _engine(tmp: Path) -> Engine:
    return Engine(tmp / "run", demo_src=_repo(tmp / "repo"))


def _manual_session(eng: Engine, sid: str = "b44", base_commit: str = "0" * 40):
    """开一个空会话目录（只用来在账本上摆事件，不跑模型）。"""
    sdir = eng.sessions_dir / sid
    sdir.mkdir(parents=True, exist_ok=True)
    sess = eng.session(sid)
    sess.work.mkdir(parents=True, exist_ok=True)
    sess.ledger.append("session.opened", {
        "task": "批 44 夹具", "plan": "recreate_loop", "arm": "D",
        "ctx_schema": "none", "base_commit": base_commit, "branch": "sih/b44",
    })
    return sess


def _request(sess, actor: str, turn: int) -> None:
    """模拟网关在下一轮调用模型前落的 `model.requested`（提示已随请求发出）。"""
    sess.ledger.append("model.requested", {
        "actor": actor, "turn": turn, "ctx_hash": "0" * 16,
        "input_tokens": 1, "token_source": "estimate", "estimate_tokens": 1,
    })


class RejectionNoticeDeliveredOnce(unittest.TestCase):
    """一：同一条拒收提示只投递一次，连续两次拒收各投一次。"""

    def test_each_rejection_notice_delivered_exactly_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = _engine(Path(tmp))
            sess = _manual_session(eng)
            sess.ledger.append("evidence.required", {
                "files": ["a.py"], "source": "fixture"})

            def reject(turn: int) -> None:
                sess.ledger.append("final.rejected", {
                    "rule": "CTX-18", "actor": "builder", "step": "build",
                    "turn": turn, "missing": ["a.py"],
                })

            seen: list[str] = []
            # 第一次拒收（同一差集 → 两轮拒收的提示文本相同）
            reject(0)
            seen += eng._missing_notices(sess, "builder", "build")   # 新：投一次
            self.assertEqual(len(seen), 1, seen)
            _request(sess, "builder", 1)
            seen += eng._missing_notices(sess, "builder", "build")   # 已投过：不再给
            self.assertEqual(len(seen), 1, seen)

            # 第二次拒收：新一轮提示，同样只投一次。
            reject(1)
            second = eng._missing_notices(sess, "builder", "build")
            self.assertEqual(len(second), 1, second)
            seen += second
            _request(sess, "builder", 2)
            seen += eng._missing_notices(sess, "builder", "build")
            self.assertEqual(len(seen), 2, seen)

            # 数同文本出现次数：两条拒收同文本 → 总共两次，不是每轮重放。
            self.assertEqual(seen[0], seen[1], seen)
            self.assertEqual(seen.count(seen[0]), 2, seen)


class NoticeReflectsCurrentState(unittest.TestCase):
    """二：拒收后已 present 成功 → 提示不再写「没有成功的 present」。"""

    def test_no_present_phrase_after_successful_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp)
            work = _repo(eng.sessions_dir / "b44" / "work")
            sess = _manual_session(eng, base_commit=_git(work, "rev-parse", "HEAD"))
            (work / "new.txt").write_text("v1\n", encoding="utf-8")

            with self.assertRaises(DeviceError):
                task_done(work, "做完了", ledger=sess.ledger,
                          actor="builder", step="build")
            notice = sess.ledger.events[-1]["payload"]["notice"]
            self.assertIn("没有成功的 present", notice)

            present(work, [{"path": "new.txt"}], ledger=sess.ledger)
            # 投递时现算：交付等式已满足 → 不再催 present（没什么可催就不发提示）。
            self.assertEqual(eng._missing_notices(sess, "builder", "build"), [])

            # 换成「present 过但文件又变了」：仍是新提示，但不许再写「没有 present」。
            (work / "new.txt").write_text("v2\n", encoding="utf-8")
            fresh = eng._missing_notices(sess, "builder", "build")
            self.assertEqual(len(fresh), 1, fresh)
            self.assertIn("stale", fresh[0])
            self.assertNotIn("没有成功的 present", fresh[0])


class ReplayUnaffected(unittest.TestCase):
    """三：旧账（没有 `call` 字段的拒收）重放照旧，replay-check 仍过。"""

    def test_old_shape_ledger_replays_and_delivers_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = _engine(Path(tmp))
            sid = eng.create("修复 add 函数", arm="C", ctx=True)
            sess = eng.session(sid)
            old = "【MOD-06 交付】task_done 被拒：本会话没有成功的 present 声明。"
            sess.ledger.append("final.rejected", {
                "rule": "MOD-06", "actor": "builder", "step": "build",
                "missing": ["present:missing"], "reasons": ["本会话没有成功的 present 声明"],
                "notice": old,
            })
            self.assertEqual(eng._missing_notices(sess, "builder", "build"), [old])
            _request(sess, "builder", 9)
            self.assertEqual(eng._missing_notices(sess, "builder", "build"), [])
            report = ctxmod.replay_check(sess)
            self.assertTrue(report["ok"], report["problems"])


class ShellTimeoutClamp(unittest.TestCase):
    """四／五：shell 的 timeout_s 夹到 [1, 300]，请求值／生效值都可见。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_huge_timeout_clamped_to_300(self):
        result = shell(self.tmp, "echo ok", timeout_s=99999)
        self.assertEqual(result["requested_timeout_s"], 99999)
        self.assertEqual(result["applied_timeout_s"], 300)
        self.assertEqual(result["timeout_s"], 300)
        self.assertFalse(result["timed_out"])
        self.assertEqual(result["exit_code"], 0)
        summary = Gateway._summary("shell", result)
        self.assertEqual(summary["requested_timeout_s"], 99999)
        self.assertEqual(summary["applied_timeout_s"], 300)

    def test_zero_timeout_clamped_to_1(self):
        result = shell(self.tmp, "echo ok", timeout_s=0)
        self.assertEqual(result["requested_timeout_s"], 0)
        self.assertEqual(result["applied_timeout_s"], 1)
        self.assertFalse(result["timed_out"])

    def test_default_timeout_is_120(self):
        result = shell(self.tmp, "echo ok")
        self.assertEqual(result["requested_timeout_s"], 120)
        self.assertEqual(result["applied_timeout_s"], 120)

    def test_killed_reports_timed_out_and_killed_after(self):
        result = shell(self.tmp, "sleep 30", timeout_s=1)
        self.assertTrue(result["timed_out"])
        self.assertTrue(result["timeout"])
        self.assertIsNotNone(result["killed_after_s"])
        self.assertGreaterEqual(result["killed_after_s"], 1.0)
        self.assertLess(result["killed_after_s"], 5.0)


class BackgroundJobTimeoutClamp(unittest.TestCase):
    """六：background_job 的 timeout_s 夹到 [1, 1800]。"""

    def test_huge_timeout_clamped_to_1800(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            work = tmp / "work"
            work.mkdir()
            sess = tmp / "sess"
            sess.mkdir()
            started = background_job(work, "start", cmd="sleep 5",
                                     timeout_s=99999, session_dir=sess)
            try:
                self.assertEqual(started["requested_timeout_s"], 99999)
                self.assertEqual(started["applied_timeout_s"], 1800)
                self.assertEqual(started["timeout_s"], 1800)
            finally:
                background_job(work, "kill", job_id=started["job_id"],
                               session_dir=sess)


if __name__ == "__main__":
    unittest.main()
