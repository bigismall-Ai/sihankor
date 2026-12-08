"""批 ⑦ 考题（bench runner 侧）：传输死局不吃判回预算。

D 臂（opencode-go 云端）第九场 28 局里约三分之一死于传输：`HTTP Error 404: Not
Found`（网关抖动形态之一）与 `Remote end closed connection without response`——
账本 AGT-05、reason_code network/env。病根二更要命：**传输死的局会占掉判回
预算**（`--judge-retry 1` 的打回次数被传输死局吃掉，真判负局反而没得打回）。

这里钉住新口径：

  ① 传输死局（终局 AGT-05＋reason_code ∈ {network, env}）→ **不计 judge_retry
     消耗**，自动重开一局（重开上限 transport_retry_max，缺省 2）；
  ② 传输重试开的局 reason 带前缀「传输重试N:」（成绩行同口径；**不加新字段**）；
  ③ 重开超限 → 如实停，reason 注明「传输重试N次后仍死」（不静默耗尽）；
  ④ 真判负局（AGT-08／节点没过／空补丁等）照旧消耗 judge_retry；
  ⑤ judge_retry=0 单发档（且无传输死局）行为逐字节不变。

跑法：cd runtime && PYTHONPATH=. python3 -m unittest discover -s tests \
          -p "test_bench_runner_transport.py" -v
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import test_bench_real as BR                     # 夹具族同源复用（mini bank＋迷你靶场＋scorecard）
from bench import runner as runnermod            # noqa: E402
from sihruntime import providers                 # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.ledger import Ledger             # noqa: E402


def _new_file_diff(name: str, content: str) -> str:
    """一注新文件补丁（git apply 直接可贴——判回累积考题用）。"""
    return (f"diff --git a/{name} b/{name}\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            f"+++ b/{name}\n"
            "@@ -0,0 +1 @@\n"
            f"+{content}\n")


def _session_with_failure(root: Path, rule: str, reason_code: str) -> Path:
    """造一个会话账：最后一条 task.failed 带 rule／reason_code。

    用**真账本**写（哈希链现算）——判读面读的就是这个形状。
    """
    session = root / "sessions" / f"fake-{rule}-{reason_code}"
    session.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(session / "ledger.ndjson")
    ledger.append("task.failed", {
        "rule": rule,
        "reason": "模型调用失败：HTTP Error 404: Not Found",
        "reason_code": reason_code,
    })
    return session


class _ScriptedRun:
    """run_real 替身：按剧本回局，并如实记账（每次调用的 reason_prefix）。

    reason 的拼法照真 run_real 的口径（传输重试前缀在前，原文不动）。
    """

    def __init__(self, script, root: Path, patch: str = ""):
        self.script = list(script)
        self.calls: list[dict] = []
        self.root = root
        self.patch = patch

    def __call__(self, bank, qid, **kw):
        self.calls.append(kw)
        kind = self.script.pop(0) if self.script else "pass"
        prefix = str(kw.get("reason_prefix") or "")
        if kind == "transport":
            return {"id": qid, "status": "completed", "verdict": "fail",
                    "reason": f"{prefix}前置闸：终态 failed，不判卷不吐 diff",
                    "terminal": "failed",
                    "session_dir": str(_session_with_failure(self.root,
                                                             "AGT-05", "network")),
                    "diff": "", "judged": {}}
        if kind == "transport_env":
            return {"id": qid, "status": "completed", "verdict": "fail",
                    "reason": f"{prefix}前置闸：终态 failed，不判卷不吐 diff",
                    "terminal": "failed",
                    "session_dir": str(_session_with_failure(self.root,
                                                             "AGT-05", "env")),
                    "diff": "", "judged": {}}
        if kind == "judge_fail":
            return {"id": qid, "status": "completed", "verdict": "fail",
                    "reason": f"{prefix}验收未过：节点 node-1 红",
                    "terminal": "failed",
                    "session_dir": str(_session_with_failure(self.root,
                                                             "AGT-08", "real")),
                    "diff": self.patch,
                    "judged": {"nodes": [{"node": "node-1", "status": "failed",
                                          "summary": "断言不过"}]}}
        return {"id": qid, "status": "completed", "verdict": "pass",
                "reason": f"{prefix}过", "terminal": "completed",
                "session_dir": "", "diff": "", "judged": {}}


class TransportDeathProbeTest(unittest.TestCase):
    """判据面：现读会话账本（rule ＋ reason_code），不拿自由文本猜。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_agt05_network_is_transport_death(self):
        out = {"session_dir": str(_session_with_failure(self.root,
                                                         "AGT-05", "network"))}
        self.assertTrue(runnermod._transport_death(out))

    def test_agt05_env_is_transport_death(self):
        out = {"session_dir": str(_session_with_failure(self.root,
                                                         "AGT-05", "env"))}
        self.assertTrue(runnermod._transport_death(out))

    def test_agt08_judge_fail_is_not_transport_death(self):
        """真判负局（AGT-08／real）→ 不是传输死局（照旧吃判回预算）。"""
        out = {"session_dir": str(_session_with_failure(self.root,
                                                         "AGT-08", "real"))}
        self.assertFalse(runnermod._transport_death(out))

    def test_timeout_reason_code_is_not_transport_death(self):
        """reason_code=timeout（读超时）不算传输死局——闭集只有 {network, env}。"""
        out = {"session_dir": str(_session_with_failure(self.root,
                                                         "AGT-05", "timeout"))}
        self.assertFalse(runnermod._transport_death(out))

    def test_reason_mark_is_the_fallback(self):
        """账本读不出时兜底看 reason 文本的「模型调用失败」标记（网关发射点原文）。"""
        self.assertTrue(runnermod._transport_death(
            {"session_dir": "", "reason": "Reject: 模型调用失败：HTTP Error 404"}))
        self.assertFalse(runnermod._transport_death(
            {"session_dir": "", "reason": "验收未过：节点 node-1 红"}))

    def test_transport_reason_codes_are_in_the_law_closure(self):
        """判据用的两个 reason_code 都在法源闭集内（core/law/context-kinds.toml）。"""
        kinds = Path("/private/tmp/core/law/context-kinds.toml")
        if not kinds.is_file():                     # 法源件不在场（本仓拷贝）→ 跳过
            self.skipTest("法源件不在场")
        text = kinds.read_text(encoding="utf-8")
        for code in runnermod.TRANSPORT_REASON_CODES:
            self.assertIn(f'"{code}"', text, code)


class TransportRetryLoopTest(BR.BenchRealBase):
    """循环面：传输死局分家——不吃判回预算，自动重开（缝在 run_real 替身上）。"""

    def _run(self, script, **kw):
        patch_path = self.tmp / "note.patch"
        patch_path.write_text(_new_file_diff("note_keep.txt", "kept"), encoding="utf-8")
        fake = _ScriptedRun(script, self.tmp, patch=str(patch_path))
        orig = runnermod.run_real
        runnermod.run_real = fake
        try:
            out = runnermod.run_real_iterative(self.bank, self.qid,
                                               provider="scripted-writer", **kw)
        finally:
            runnermod.run_real = orig
        return out, fake

    def test_transport_death_reopens_without_spending_judge_retry(self):
        """传输死局自动重开且**不吃判回预算**——真判负局照样还有打回。

        剧本：传输死 → 真判负（吃打回）→ 过。若传输死局占了判回预算，第 2 局就
        该停（没有第三次），本考题即红。
        """
        out, fake = self._run(["transport", "judge_fail", "pass"], judge_retry_max=1)
        self.assertEqual(len(fake.calls), 3, fake.calls)
        self.assertEqual(fake.calls[1].get("reason_prefix"), "传输重试1:")
        # 第 3 局是判回开的（不是传输重试开的）→ 前缀回空，打回通知照旧注入。
        self.assertEqual(fake.calls[2].get("reason_prefix"), "")
        self.assertIn("上一轮验收失败", str(fake.calls[2].get("extra_task")))
        self.assertEqual(out.get("verdict"), "pass", out)

    def test_transport_reopen_limit_stops_honestly(self):
        """重开超 2 次如实停，reason 注明「传输重试N次后仍死」（不静默耗尽）。"""
        out, fake = self._run(["transport"] * 5, judge_retry_max=0)
        self.assertEqual(len(fake.calls), 3, fake.calls)      # 首发 ＋ 2 次重开
        self.assertEqual(fake.calls[1].get("reason_prefix"), "传输重试1:")
        self.assertEqual(fake.calls[2].get("reason_prefix"), "传输重试2:")
        self.assertIn("传输重试2次后仍死", str(out.get("reason")), out)

    def test_transport_retry_max_zero_stops_immediately(self):
        """上限 0 → 第一次传输死局就如实停（不重开）。"""
        out, fake = self._run(["transport", "pass"], judge_retry_max=0,
                              transport_retry_max=0)
        self.assertEqual(len(fake.calls), 1, fake.calls)
        self.assertIn("传输重试0次后仍死", str(out.get("reason")), out)

    def test_real_judge_fail_still_spends_judge_retry(self):
        """真判负局照旧消耗 judge_retry（判回预算没被传输分家顺手改掉）。"""
        out, fake = self._run(["judge_fail", "judge_fail"], judge_retry_max=1)
        self.assertEqual(len(fake.calls), 2, fake.calls)
        self.assertEqual(out.get("verdict"), "fail", out)

    def test_single_shot_judge_retry_zero_unchanged(self):
        """judge_retry=0 单发档：只跑一局、reason 无前缀（逐字节不变的口径）。"""
        out, fake = self._run(["judge_fail"], judge_retry_max=0)
        self.assertEqual(len(fake.calls), 1, fake.calls)
        self.assertEqual(fake.calls[0].get("reason_prefix"), "")
        self.assertNotIn("传输重试", str(out.get("reason")), out)
        self.assertEqual(str(out.get("reason")), "验收未过：节点 node-1 红")

    def test_env_reason_code_also_reopens(self):
        """reason_code=env（连接断那一形态）同样算传输死局。"""
        out, fake = self._run(["transport_env", "pass"], judge_retry_max=0)
        self.assertEqual(len(fake.calls), 2, fake.calls)
        self.assertEqual(fake.calls[1].get("reason_prefix"), "传输重试1:")

    def test_transport_limit_is_two_by_default(self):
        """缺省重开上限＝2（与工单口径一致）。"""
        self.assertEqual(runnermod.TRANSPORT_RETRY_MAX, 2)
        self.assertEqual(runnermod._transport_retry_max(self.bank), 2)
        self.assertEqual(runnermod._transport_retry_max(self.bank, 5), 5)


class _NotFoundServer:
    """本地假网关：一律回 404（复刻 D 臂的传输抖动形态之一）。"""

    def __init__(self):
        self.requests = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):                      # noqa: N802——http.server 的接口名
                outer.requests += 1
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"error":"Not Found"}')

            def log_message(self, *args):           # 静音
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)
        return False

    @property
    def base_url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/v1"


class TransportEndToEndTest(BR.BenchRealBase):
    """整链考题：真引擎＋真传输层——404 → AGT-05/network → 传输死局 → 重开。

    零真模型调用（端口指向本地假网关）。
    """

    def test_404_death_reopens_and_score_row_carries_prefix(self):
        with _NotFoundServer() as srv:
            env = {"SIH_BASE_URL": srv.base_url, "SIH_API_KEY": "k-test"}
            with mock.patch.dict(os.environ, env):
                # 退避表缩到毫秒级（测试不等真退避；机制照旧走 RETRY_SLEEPS）。
                with mock.patch.object(providers, "RETRY_SLEEPS", (0.01, 0.02)):
                    out = runnermod.run_real_iterative(self.bank, self.qid,
                                                       provider="openai-compatible",
                                                       judge_retry_max=0)
            requests = srv.requests
        # 每次模型调用 3 发（首发＋2 次 404 重试）→ 修笔一在整链上真生效。
        self.assertGreaterEqual(requests, 9, requests)
        self.assertEqual(requests % 3, 0, requests)
        # 三局成绩行：第 2／3 局是传输重试开的 → reason 带前缀（字段闭集不扩）。
        rows = self._rows()
        self.assertEqual(len(rows), 3, rows)
        self.assertNotIn("传输重试", str(rows[0].get("reason")), rows[0])
        self.assertTrue(str(rows[1].get("reason")).startswith("传输重试1:"), rows[1])
        self.assertTrue(str(rows[2].get("reason")).startswith("传输重试2:"), rows[2])
        # 传输重试不改变 verdict 口径（还是 fail——模型没答，不冒充过）。
        for row in rows:
            self.assertEqual(row.get("verdict"), "fail", row)
        self.assertIn("传输重试2次后仍死", str(out.get("reason")), out)


class _BoomProvider:
    """假端口：一调用就抛结构化传输死因（[http] 契约形）——复刻 D 臂的传输死局。

    口径变更（bench 引擎修复批 P0.2，2026-12-04）：传输死的判据＝provider 的
    **契约括号头**（`[kind] …`）——批㉑乙 E1 起真传输层的异常一律包成
    TransportError（带括号头）；无括号头的非传输异常（渲染政策缺项等确定性
    引擎故障）由引擎落账处复核成 reason_code=real，**不再**按传输死重开
    （四题批实锤：8 个重开局全同死）。本假端口照生产传输层同款抛**结构化**
    死因；裸 ProviderError（无括号头）的确定性语义由
    test_bench_engine_fixes_p0.py 整链钉住。
    """

    name = "boom-provider@1"

    def complete(self, request):
        raise providers.TransportError("http", "模拟传输死局：远端把连接关了")


class TransportProviderErrorEndToEndTest(BR.BenchRealBase):
    """整链考题（结构化传输死因形态）：provider 抛 [http] 死因 → 传输死局 → 重开。

    零真模型调用（端口是本地假演员）。
    """

    def test_provider_error_death_reopens_with_prefix(self):
        with mock.patch.dict(providers.PROVIDERS, {"boom-provider": _BoomProvider}):
            out = runnermod.run_real_iterative(self.bank, self.qid,
                                               provider="boom-provider",
                                               judge_retry_max=0)
        rows = self._rows()
        self.assertEqual(len(rows), 3, rows)          # 首发 ＋ 2 次传输重开
        self.assertNotIn("传输重试", str(rows[0].get("reason")), rows[0])
        self.assertTrue(str(rows[1].get("reason")).startswith("传输重试1:"), rows[1])
        self.assertTrue(str(rows[2].get("reason")).startswith("传输重试2:"), rows[2])
        self.assertIn("传输重试2次后仍死", str(out.get("reason")), out)

    def test_provider_error_classifies_as_network(self):
        """ProviderError 在网关发射点按型别现判成 network（D 臂实证形态之一）；
        引擎落账处对**无契约括号头**的 AGT-05 复核为确定性引擎失败（real）。"""
        from sihruntime import gateway as gwmod
        from sihruntime import engine as engine_mod
        self.assertEqual(gwmod._provider_failure_code(
            providers.ProviderError("连不上")), "network")
        # 复核面：裸 ProviderError 形态的 Reject → real（无传输括号头）。
        rejected = gwmod.Reject("AGT-05", "模型调用失败：模拟传输死局", "network")
        verdict = engine_mod._classify_model_reject(rejected)
        self.assertEqual(verdict["reason_code"], "real")
        self.assertNotIn("模型调用失败", verdict["reason"])
        # 契约括号头形态的 Reject → 逐字节照旧（真传输死）。
        bracketed = gwmod.Reject("AGT-05", "模型调用失败：[http] HTTP Error 404",
                                 "network")
        kept = engine_mod._classify_model_reject(bracketed)
        self.assertEqual(kept["reason_code"], "network")
        self.assertEqual(kept["reason"], bracketed.detail)


if __name__ == "__main__":
    unittest.main()
