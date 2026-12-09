"""bench 钥匙环＋容器空摘录修复批考题（2026-12-04，四题复验两真 bug）。

出处（只读证据 experiments/rigs/bench-recheck-20261204T043710Z/）：
  Bug 1（P0）钥匙环参数名错 → 无人代签恒败：`_bench_env` 调
      `new_key(..., path=_keys)`，而 `approval_auth.new_key` 现签名是
      `keyring_path=`——TypeError 被try/except 静默吞成「正常」→ 钥匙环从未
      装上 → `_grant_commit_approval` 的 sign_pending 找不到 exam-ops 的
      钥匙 → git_commit 人签闸如实挂 pending（matplotlib-29411 两局实锤：
      前置闸终态 pending，2/2 不判卷不吐 diff）。修法：参数名对齐；fail-closed
      **不放宽**（装不上＝环境变量不设＝谁签都不算），但失败必须可见（stderr
      醒目行，不再吞成「正常」）。
  Bug 2 容器 run_tests 空摘录未走回退：设备面 P1.4 已落
      `_failure_excerpt_or_tail`（断言段空手 ⇒ 原始输出尾部），但容器路径
      （`run_tests_in_container`）漏吃——sqlfluff 四题批 18 次
      `failure_excerpt=""`（模型只见 pip／pytest 弃用警告盲修）。修法：容器
      失败摘录走同一套回退＋`collect_error` 结构化标记；rc 单源＝本次
      docker exec 的退出码；判卷面不动。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import sys  # noqa: E402

from sihruntime import approval_auth                 # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from bench import runner as runnermod                # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _clear_keyring_env(case: unittest.TestCase) -> None:
    """把密钥环环境变量清出环境（用例间不串味；完归还原值）。"""
    name = approval_auth.keyring_env()
    old = os.environ.pop(name, None)
    case.addCleanup(lambda: (os.environ.pop(name, None),
                             os.environ.__setitem__(name, old) if old is not None
                             else None))


def _bench_material() -> dict:
    """最小材料面（走 legacy 白名单路——accept_cmds 空、selector 空）。"""
    return {"task": "钥匙环夹具单：修一个函数。", "accept_cmds": [],
            "selector": ""}


# ---------------------------------------------------------------------------
# Bug 1 考题：钥匙环装载／无人代签／装环失败可见
# ---------------------------------------------------------------------------
class ExamKeyringInstall(unittest.TestCase):
    """`_bench_env` 必须真把 exam-ops 钥匙装上（修前 TypeError 被吞）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="keyring-fix-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        _clear_keyring_env(self)
        self.scratch = self.tmp / "sessions"
        self.scratch.mkdir()                     # _bench_env 往里写白名单件

    def _env(self):
        return runnermod._bench_env(None, None, _bench_material(),
                                    self.tmp, self.scratch)[0]

    def test_keyring_is_installed_and_loadable(self):
        """① 装载成功：钥匙环文件在位、钥匙可读、环境变量指向它。"""
        env = self._env()
        keys = self.scratch.parent / "bench-approval-keys.toml"
        self.assertTrue(keys.is_file(), "修前＝TypeError 被吞，文件根本不存在")
        ring = approval_auth.load_keyring(keys)
        self.assertIn("exam-ops", ring)
        self.assertEqual(ring["exam-ops"].owner, "exam-ops")
        self.assertEqual(env.get(approval_auth.keyring_env()), str(keys))
        # 复跑（同批下一轮）幂等：文件已在 → 不再 new_key、照旧指环。
        env2 = self._env()
        self.assertEqual(env2.get(approval_auth.keyring_env()), str(keys))

    def test_unattended_sign_path_can_sign(self):
        """② 无人考场代签路径能落签（`_grant_commit_approval` fixture 复刻）。

        修前链条断在第一环（钥匙环没装上 ⇒ sign_pending 找不到 exam-ops 的
        钥匙 ⇒ except 吞掉 ⇒ return False ⇒ pending）；本考题从 `_bench_env`
        装环起整链走通，并用 `verify_auth` 验签（账面与真人签同款可验证）。
        """
        env = self._env()
        keys = self.scratch.parent / "bench-approval-keys.toml"
        os.environ[approval_auth.keyring_env()] = env[approval_auth.keyring_env()]
        aid, action_hash, nonce = "ap:fixture01", "h" * 16, "n" * 8
        events = [
            {"type": "session.opened",
             "payload": {"approval_nonce": nonce}},
            {"type": "gate.evaluated", "payload": {"verdict": "pass"}},
            {"type": "approval.requested",
             "payload": {"approval_id": aid, "action_hash": action_hash}},
        ]
        led_path = self.tmp / "ledgers" / "s1"
        led_path.mkdir(parents=True)
        (led_path / "ledger.ndjson").write_text(
            "".join(json.dumps({"type": e["type"], "payload": e["payload"]},
                               ensure_ascii=False) + "\n" for e in events),
            encoding="utf-8")

        class _Sess:
            dir = led_path
            ledger = SimpleNamespace(events=events)

        captured: dict = {}

        class _Eng:
            def session(self, sid):
                return _Sess()

            def approve(self, sid, approval_id, *, by, reason, auth):
                captured.update({"sid": sid, "approval_id": approval_id,
                                 "by": by, "reason": reason, "auth": auth})

        self.assertTrue(runnermod._grant_commit_approval(_Eng(), "s1"),
                        "修前＝False（钥匙环不在，sign_pending 空手）")
        self.assertEqual(captured.get("by"), "exam-ops")
        auth = captured["auth"]
        ok, why = approval_auth.verify_auth(
            auth, approval_id=aid, action_hash=action_hash, nonce=nonce,
            by="exam-ops", keyring=approval_auth.load_keyring(keys))
        self.assertTrue(ok, why)
        self.assertEqual(auth.get("kid"), "exam-ops")

    def test_install_failure_is_visible_and_fail_closed(self):
        """③ 装环失败仍 fail-closed 且**可见**（不再静默吞成「正常」）。"""
        stderr = io.StringIO()
        with mock.patch.object(approval_auth, "new_key",
                               side_effect=RuntimeError("boom")):
            with contextlib.redirect_stderr(stderr):
                env = self._env()
        name = approval_auth.keyring_env()
        self.assertNotIn(name, env,
                         "fail-closed：装不上＝环境变量不设（谁签都不算）")
        self.assertFalse((self.scratch.parent
                          / "bench-approval-keys.toml").exists())
        out = stderr.getvalue()
        self.assertIn("钥匙环装配失败", out)
        self.assertIn("boom", out)


# ---------------------------------------------------------------------------
# Bug 2 考题：容器 run_tests 失败摘录走同款空手回退
# ---------------------------------------------------------------------------
NOISE = ("DEPRECATION: Legacy editable install is deprecated. pip 25.1 will "
         "enforce this behaviour change.\n"
         "WARNING: Running pip as the 'root' user can result in broken "
         "permissions.\n")

RAW_FAILED_WITH_E = (NOISE
                     + "FAILED pkg/tests/test_a.py::test_one - AssertionError:"
                       " add 不对\n"
                     "E       assert 3 == 4\n"
                     "1 failed in 0.04s\n")

RAW_COLLECT_ERROR = (NOISE
                     + "ERROR collecting test/core/parser/markers_test.py\n"
                     "ImportError while importing test module "
                     "'/testbed/test/core/parser/markers_test.py': "
                     "No module named 'test.core.parser'\n"
                     "1 error in 0.42s\n")

RAW_USAGE_ERROR = (NOISE
                   + "ERROR: usage: pytest [options] [file_or_dir] [...]\n"
                   "pytest: error: unrecognized arguments: -start_pos2]\n")

RAW_FAILED_NEWLINE_ID = (NOISE
                         + "FAILED test/core/parser/markers_test.py::"
                           "test_markers__infer_next_position[\n"
                         "-start_pos2-end_pos2]\n"
                         "1 failed in 0.03s\n")


class ContainerExcerptFallback(unittest.TestCase):
    """容器路径与设备面同款回退：摘录不得空手（sqlfluff 18 次空摘录病根）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="excerpt-fix-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(
            self.tmp, ignore_errors=True))
        # conda 探测不进真 docker（本考题只考摘录口径；布局缺省＝官方路径）。
        patcher = mock.patch.object(runnermod.judgemod,
                                    "probe_container_conda",
                                    return_value={})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.question = SimpleNamespace(judge={}, env={}, material={})

    def _run(self, *, stdout: str, stderr: str = "", returncode: int = 1,
             timed_out: bool = False) -> dict:
        res = {"returncode": -1 if timed_out else returncode,
               "timed_out": timed_out,
               "argv": [], "stdout": stdout, "stderr": stderr,
               "output": stdout + stderr}
        patcher = mock.patch.object(runnermod, "_docker_exec",
                                    return_value=res)
        patcher.start()
        self.addCleanup(patcher.stop)
        return runnermod.run_tests_in_container(
            "c1", self.tmp, "",                      # base_commit 空＝跳过同步
            question=self.question, selector="test/x.py::t1")

    def test_failed_with_assertion_form_keeps_assertion_segment(self):
        """有断言结构（E 行）⇒ 照旧取断言段（回退只在空手时发生，不放宽）。"""
        res = self._run(stdout=RAW_FAILED_WITH_E, returncode=1)
        self.assertFalse(res["passed"])
        self.assertEqual(res["returncode"], 1)
        self.assertIn("assert 3 == 4", res["failure_excerpt"])
        self.assertFalse(res["collect_error"])

    def test_collect_error_form_gets_raw_tail(self):
        """收集错误形态 ⇒ 摘录取原始尾部（非空且含收集错误行），标记在场。"""
        res = self._run(stdout=RAW_COLLECT_ERROR, returncode=1)
        excerpt = res["failure_excerpt"]
        self.assertTrue(excerpt, "修前＝空摘录（容器路径漏吃回退）")
        self.assertIn("ERROR collecting", excerpt)
        self.assertIn("No module named", excerpt)
        self.assertTrue(res["collect_error"])

    def test_usage_error_form_gets_raw_tail(self):
        """usage 错形态（rc=4）⇒ 尾部带 unrecognized 行；rc 单源同值。"""
        res = self._run(stdout=RAW_USAGE_ERROR, returncode=4)
        excerpt = res["failure_excerpt"]
        self.assertTrue(excerpt, "修前＝空摘录")
        self.assertIn("unrecognized arguments", excerpt)
        self.assertEqual(res["returncode"], 4)
        self.assertTrue(res["collect_error"], "rc=4 ∈ 收集崩传统形态")

    def test_failed_line_with_newline_id_form_gets_tail(self):
        """参数化 id 含换行的 FAILED 形态（sqlfluff 原样）⇒ 尾部带关键行。"""
        res = self._run(stdout=RAW_FAILED_NEWLINE_ID, returncode=1)
        excerpt = res["failure_excerpt"]
        self.assertTrue(excerpt, "修前＝空摘录")
        self.assertIn("test_markers__infer_next_position[", excerpt)
        self.assertIn("-start_pos2-end_pos2]", excerpt)
        self.assertFalse(res["collect_error"])

    def test_timeout_partial_output_still_carries_excerpt(self):
        """超时截断（部分输出无断言段）⇒ 照样给原始尾部，不给空串。"""
        res = self._run(stdout=RAW_FAILED_NEWLINE_ID, timed_out=True)
        self.assertFalse(res["passed"])
        self.assertEqual(res["returncode"], -1)
        self.assertTrue(res["failure_excerpt"])
        self.assertIn("test_markers__infer_next_position[",
                      res["failure_excerpt"])

    def test_green_run_has_no_excerpt_keys(self):
        """跑绿照旧：不带 failure_excerpt／collect_error 键（口径零漂移）。"""
        res = self._run(stdout="pkg/tests/test_a.py::test_one PASSED\n"
                               "1 passed in 0.03s\n", returncode=0)
        self.assertTrue(res["passed"])
        self.assertNotIn("failure_excerpt", res)
        self.assertNotIn("collect_error", res)


if __name__ == "__main__":
    unittest.main()
