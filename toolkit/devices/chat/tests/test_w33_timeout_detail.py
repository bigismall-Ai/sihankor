"""chat（提案员传输层超时/无返回如实标注）回归考题（R44-W33）：缺席理由闭集六值不变，
ProposerAbsent 可带可选 detail；curl 传输层把子进程超时与 rc=28 标成「超时/无返回」，
rc=22 仍是端点报错，其它非零仍是端点不可达，非 JSON 正文仍是响应不合形。

跑法（以设备卡 acceptance_cmd 为准，cwd＝仓根）：
    python3 -m unittest discover -s toolkit/devices/chat/tests

一律离线：subprocess.run 打桩，不真起 curl、不联网、不读密钥。
"""
from __future__ import annotations

import _wake_stub

_wake_stub.ensure()

import json  # noqa: E402
import subprocess  # noqa: E402
import unittest  # noqa: E402
from unittest.mock import patch  # noqa: E402

import chat_proposer as cp  # noqa: E402

URL = "fixture://localhost/chat/completions"
HEADERS = {"Content-Type": "application/json", "Authorization": "Bearer fixture"}
PAYLOAD = {"model": "fixture-actor", "messages": [{"role": "user", "content": "hi"}]}
TIMEOUT = 5


def _proc(returncode: int, stdout: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=["curl"], returncode=returncode,
                                       stdout=stdout.encode("utf-8"), stderr=b"")


class AbsentDetailShapeTest(unittest.TestCase):
    """ProposerAbsent 带 detail：闭集照旧，str(e) 仍是 reason，旧单参／关键字调用兼容。"""

    def test_detail_optional_and_default_empty(self):
        e = cp.ProposerAbsent("端点不可达")
        self.assertEqual(e.reason, "端点不可达")
        self.assertEqual(e.detail, "")
        self.assertEqual(str(e), "端点不可达")

    def test_detail_keyword_kept(self):
        e = cp.ProposerAbsent("端点不可达", detail="超时/无返回")
        self.assertEqual(e.detail, "超时/无返回")
        self.assertEqual(str(e), "端点不可达")

    def test_detail_positional_kept(self):
        e = cp.ProposerAbsent("端点不可达", "超时/无返回")
        self.assertEqual(e.detail, "超时/无返回")
        self.assertEqual(str(e), "端点不可达")

    def test_detail_none_becomes_empty(self):
        e = cp.ProposerAbsent("端点报错", detail=None)
        self.assertEqual(e.detail, "")
        self.assertEqual(str(e), "端点报错")

    def test_reason_outside_closed_set_still_rejected(self):
        with self.assertRaises(cp.ProposerError):
            cp.ProposerAbsent("瞎写")
        with self.assertRaises(cp.ProposerError):
            cp.ProposerAbsent("瞎写", detail="超时/无返回")


class CurlTransportClassifyTest(unittest.TestCase):
    """传输层失败归类：超时/无返回与普通业务错误分开报，闭集理由不变。"""

    def _call(self):
        return cp._curl_transport(URL, HEADERS, PAYLOAD, TIMEOUT)

    def test_subprocess_timeout_marks_timeout_detail(self):
        with patch("chat_proposer.subprocess.run",
                   side_effect=subprocess.TimeoutExpired(cmd="curl", timeout=TIMEOUT + 10)):
            with self.assertRaises(cp.ProposerAbsent) as ctx:
                self._call()
        self.assertEqual(ctx.exception.reason, "端点不可达")
        self.assertIn("超时/无返回", ctx.exception.detail)

    def test_curl_max_time_rc28_marks_timeout_detail(self):
        with patch("chat_proposer.subprocess.run", return_value=_proc(28)):
            with self.assertRaises(cp.ProposerAbsent) as ctx:
                self._call()
        self.assertEqual(ctx.exception.reason, "端点不可达")
        self.assertIn("超时/无返回", ctx.exception.detail)

    def test_rc22_is_endpoint_error(self):
        with patch("chat_proposer.subprocess.run", return_value=_proc(22, "{}")):
            with self.assertRaises(cp.ProposerAbsent) as ctx:
                self._call()
        self.assertEqual(ctx.exception.reason, "端点报错")
        self.assertIn(ctx.exception.reason, cp.ABSENT_REASONS)

    def test_other_nonzero_is_unreachable_not_timeout(self):
        with patch("chat_proposer.subprocess.run", return_value=_proc(1)):
            with self.assertRaises(cp.ProposerAbsent) as ctx:
                self._call()
        self.assertEqual(ctx.exception.reason, "端点不可达")
        self.assertNotIn("超时/无返回", ctx.exception.detail)

    def test_missing_curl_is_unreachable(self):
        with patch("chat_proposer.subprocess.run", side_effect=FileNotFoundError("curl")):
            with self.assertRaises(cp.ProposerAbsent) as ctx:
                self._call()
        self.assertEqual(ctx.exception.reason, "端点不可达")
        self.assertNotIn("超时/无返回", ctx.exception.detail)

    def test_non_json_body_is_bad_shape(self):
        with patch("chat_proposer.subprocess.run", return_value=_proc(0, "not json")):
            with self.assertRaises(cp.ProposerAbsent) as ctx:
                self._call()
        self.assertEqual(ctx.exception.reason, "响应不合形")

    def test_valid_json_returns_dict_and_payload_on_stdin(self):
        body = '{"choices": [{"message": {"content": "ok"}}]}'
        with patch("chat_proposer.subprocess.run",
                   return_value=_proc(0, body)) as run:
            got = self._call()
        self.assertEqual(got, json.loads(body))
        kwargs = run.call_args.kwargs
        self.assertEqual(json.loads(kwargs["input"].decode("utf-8")), PAYLOAD)
        self.assertEqual(kwargs["timeout"], TIMEOUT + 10)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:2], ["curl", "-sS"])
        self.assertIn("--max-time", cmd)
        self.assertEqual(cmd[cmd.index("--max-time") + 1], str(TIMEOUT))


if __name__ == "__main__":
    unittest.main()
__wake__ = {"tool": "runtime-tests", "env": {}, "ledger": "none"}
