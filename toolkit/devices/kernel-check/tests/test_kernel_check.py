"""kernel-check 自测：身份对表差值计数、命令退出码、子进程失败即红（不跑 cargo）。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/kernel-check/tests

Rust 面（cargo build／cargo test）不在本测试里跑：需要工具链且耗时长；
本件只钉纯 Python 面与子进程纪律。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import unittest  # noqa: E402

import kernel_check as kc  # noqa: E402


class DiffLinesTest(unittest.TestCase):
    """逐行差：相同为 0；改一行记 1；长度差按行数补。"""

    def test_identical(self):
        self.assertEqual(kc.diff_lines('a\nb\n', 'a\nb\n'), 0)

    def test_one_changed_line(self):
        self.assertEqual(kc.diff_lines('a\nb\n', 'a\nc\n'), 1)

    def test_length_difference(self):
        self.assertEqual(kc.diff_lines('a\n', 'a\nb\n'), 1)
        self.assertEqual(kc.diff_lines('', 'a\nb\n'), 2)


class EmitContractTest(unittest.TestCase):
    """末行单行 JSON：tool／status 原样带出，退出码真返回。"""

    def test_ok_payload(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = kc.emit('ok', {'rows': 3}, 0)
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue().strip().splitlines()[-1])
        self.assertEqual(payload['tool'], 'kernel_check')
        self.assertEqual(payload['status'], 'ok')
        self.assertEqual(payload['detail'], {'rows': 3})

    def test_reject_payload_and_code(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = kc.emit('reject', {'problems': ['x']}, 1)
        self.assertEqual(code, 1)
        payload = json.loads(buffer.getvalue().strip().splitlines()[-1])
        self.assertEqual(payload['status'], 'reject')


class MainUsageTest(unittest.TestCase):
    """用法错即 2，不落盘、不构建。"""

    def _run(self, argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = kc.main(argv)
        return code, json.loads(buffer.getvalue().strip().splitlines()[-1])

    def test_unknown_flag_is_usage(self):
        code, payload = self._run(['--bogus'])
        self.assertEqual(code, 2)
        self.assertEqual(payload['status'], 'usage')

    def test_check_with_extra_argument_is_usage(self):
        code, payload = self._run(['--check', 'extra'])
        self.assertEqual(code, 2)
        self.assertEqual(payload['status'], 'usage')


class RunProcTest(unittest.TestCase):
    """子进程非零退出即抛 RuntimeError（红因带尾巴，不吞成绿）。"""

    def test_failing_command_raises(self):
        with self.assertRaises(RuntimeError) as ctx:
            kc.run_proc([sys.executable, '-c', 'import sys; sys.exit(3)'], '演示')
        self.assertIn('红', str(ctx.exception))

    def test_passing_command_returns_proc(self):
        proc = kc.run_proc([sys.executable, '-c', 'print("ok")'], '演示')
        self.assertEqual(proc.returncode, 0)
        self.assertIn('ok', proc.stdout)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'none'}
