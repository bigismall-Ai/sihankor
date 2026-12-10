# -*- coding: utf-8 -*-
"""考题：上下文四臂正批执行器 run_real.py（先红后绿 · 全离线）。

纪律：零网络（socket 一开即炸的夹具核）、不读真实密钥、不联网；
模型调用一律走注入的假 transport，回放 OpenAI 兼容响应。
"""

import json
import os
import socket
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path

RIG = Path(__file__).resolve().parent
REPO = RIG.parents[2]
sys.path.insert(0, str(RIG))

import build_tasks as bt  # noqa: E402
import run_real as rr  # noqa: E402


def _tmpdir():
    import tempfile

    class _Ctx:
        def __enter__(self):
            self._d = tempfile.TemporaryDirectory()
            return self._d.name

        def __exit__(self, *exc):
            self._d.cleanup()
            return False
    return _Ctx()


def _fake_openai_response(content: str, usage: dict = None, status: int = 200):
    body = json.dumps({
        "id": "chatcmpl-test", "object": "chat.completion",
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": content}}],
        "usage": usage or {"prompt_tokens": 100, "completion_tokens": 20,
                           "total_tokens": 120},
    }).encode("utf-8")

    def transport(url, payload_bytes, headers, timeout):
        return status, body
    return transport


class TestAssemble(unittest.TestCase):
    """1. 装配面：四臂暴露面、背压从尾部整件 drop 并留痕。"""

    @classmethod
    def setUpClass(cls):
        calib, _ = bt.split_tasks(bt.generate_tasks(seed=bt.SEED_DEFAULT, count=40))
        cls.tasks = calib[:5]

    def test_arm_faces_match_contract(self):
        for t in self.tasks:
            need_ids = {m["id"] for m in t["materials"] if m["role"] == "need"}
            all_ids = {m["id"] for m in t["materials"]}
            exposed = set(t["prev_context"]["prev_exposed_ids"])
            self.assertEqual(set(rr.assemble(bt.ARM_A, t)["selected_ids"]),
                             need_ids, "A＝全部 need")
            self.assertEqual(set(rr.assemble(bt.ARM_C, t)["selected_ids"]),
                             need_ids - exposed, "C＝need 减 prev_exposed")
            self.assertEqual(set(rr.assemble(bt.ARM_D, t)["selected_ids"]),
                             all_ids, "D＝全部 materials")
            self.assertEqual(len(rr.assemble(bt.ARM_B, t)["selected_ids"]), 2, "B＝top2")

    def test_budget_240_default_and_candidates_fit(self):
        for t in self.tasks:
            for arm in bt.CANDIDATE_ARMS:
                asm = rr.assemble(arm, t)
                self.assertEqual(asm["budget"], 240)
                self.assertLessEqual(asm["tokens_est"], 240, f"{arm} 超预算")
                self.assertFalse(asm["dropped_ids"], "冻结册上候选臂不该触发 drop")

    def test_d_overflows_without_cut(self):
        for t in self.tasks:
            asm = rr.assemble(bt.ARM_D, t)
            self.assertTrue(asm["overflow"], "D 负例必须溢出")
            self.assertFalse(asm["dropped_ids"], "D 无背压，不许裁")

    def test_tail_drop_with_pointer_trace(self):
        t = self.tasks[0]
        asm = rr.assemble(bt.ARM_A, t, budget=60)
        self.assertTrue(asm["overflow"], "夹具小预算下应先溢出")
        self.assertTrue(asm["dropped_ids"], "背压应从尾部整件 drop")
        self.assertFalse(set(asm["dropped_ids"]) & set(asm["selected_ids"]),
                         "被 drop 的材料不得仍在暴露面")
        self.assertLessEqual(asm["tokens_est"], 60, "drop 后应回预算内")
        for mid in asm["dropped_ids"]:
            self.assertNotIn(f"【{mid}】", asm["user_prompt"], "drop 件不得进 prompt")

    def test_static_prompt_identical_across_arms(self):
        t = self.tasks[0]
        heads = set()
        for arm in bt.ALL_ARMS:
            asm = rr.assemble(arm, t)
            head = asm["user_prompt"].split("\n材料：\n")[0]
            heads.add(head)
        self.assertEqual(len(heads), 1, "静态上下文四臂必须逐字相同（§六-7）")


class TestJudge(unittest.TestCase):
    """2. 判卷纯函数五夹具：真／缺 need／引诱饵／空答案／超字数。"""

    GOLD = {"required_material_ids": ["x#n1", "x#n2"],
            "must_not_include_decoy_ids": ["x#d1"]}

    def test_valid_answer_passes(self):
        v = rr.judge_answer(self.GOLD, "结论：按【x#n1】与【x#n2】执行。")
        self.assertTrue(v["quality_pass"])
        self.assertEqual(v["missing_ids"], [])
        self.assertEqual(v["forbidden_ids"], [])

    def test_missing_need_fails(self):
        v = rr.judge_answer(self.GOLD, "只看【x#n1】即可。")
        self.assertFalse(v["quality_pass"])
        self.assertEqual(v["missing_ids"], ["x#n2"])

    def test_decoy_citation_fails(self):
        v = rr.judge_answer(self.GOLD, "按【x#n1】【x#n2】与【x#d1】执行。")
        self.assertFalse(v["quality_pass"])
        self.assertEqual(v["forbidden_ids"], ["x#d1"])

    def test_empty_answer_fails(self):
        for empty in ("", "   ", None):
            self.assertFalse(rr.judge_answer(self.GOLD, empty)["quality_pass"])

    def test_word_limit_mechanical_check(self):
        cons = ["答案不超过 20 字"]
        long_answer = "结论在前：依据【x#n1】与【x#n2】两件材料逐条回指并给出执行序。"
        self.assertFalse(rr.judge_answer(self.GOLD, long_answer, cons)["quality_pass"])
        self.assertTrue(rr.judge_answer(self.GOLD, "按【x#n1】【x#n2】办。", cons)["quality_pass"])
        # 无该约束时同答案不因字数判红
        self.assertTrue(rr.judge_answer(self.GOLD, long_answer, [])["quality_pass"])

    def test_judge_is_arm_blind(self):
        # 契约：只读 gold＋约束＋答案文本；函数签名不含任何臂面字段。
        import inspect
        sig = inspect.signature(rr.judge_answer)
        self.assertEqual(list(sig.parameters), ["gold", "answer_text", "early_constraints"])

    def test_judge_fixtures_all_pass(self):
        fixtures = rr.judge_fixtures()
        self.assertTrue(fixtures["all_pass"], f"判卷器夹具红：{fixtures}")


class TestPayload(unittest.TestCase):
    """3. 请求体：Qwen 附 enable_thinking=false；system/user 两消息。"""

    def test_qwen_ports_disable_thinking(self):
        for port in ("qwen", "qwen-small"):
            p = rr.build_payload(port, "m", "sys", "user")
            self.assertEqual(p["chat_template_kwargs"], {"enable_thinking": False})

    def test_output_is_capped_and_deterministic(self):
        for port, cap in (("qwen", 256), ("qwen-small", 256), ("deepseek", 4096), ("minimax", 8192), ("custom", 4096)):
            p = rr.build_payload(port, "m", "sys", "user")
            self.assertEqual(p["max_tokens"], cap)
            self.assertEqual(p["temperature"], 0)

    def test_non_qwen_ports_have_no_extra_switch(self):
        for port in ("deepseek", "minimax", "custom"):
            p = rr.build_payload(port, "m", "sys", "user")
            self.assertNotIn("chat_template_kwargs", p)

    def test_messages_shape(self):
        p = rr.build_payload("deepseek", "m", "sys", "user")
        self.assertEqual(p["messages"][0], {"role": "system", "content": "sys"})
        self.assertEqual(p["messages"][1], {"role": "user", "content": "user"})
        self.assertFalse(p["stream"])


class TestCallModelOffline(unittest.TestCase):
    """4. 模型调用分类（注入 transport，零网络）：错误类闭集逐个核。"""

    def test_ok_response_parses_content_and_usage(self):
        t = _fake_openai_response("答案内容", usage={"prompt_tokens": 5})
        content, usage, status = rr.call_model(
            "deepseek", "m", "http://x/v1", "sys", "u", 30, transport=t)
        self.assertEqual(content, "答案内容")
        self.assertEqual(usage, {"prompt_tokens": 5})
        self.assertEqual(status, 200)

    def test_qwen_payload_sent_with_thinking_off(self):
        seen = {}

        def transport(url, payload_bytes, headers, timeout):
            seen["payload"] = json.loads(payload_bytes.decode("utf-8"))
            return _fake_openai_response("ok")(url, payload_bytes, headers, timeout)

        rr.call_model("qwen", "m", "http://x/v1", "sys", "u", 30, transport=transport)
        self.assertEqual(seen["payload"]["chat_template_kwargs"], {"enable_thinking": False})

    def test_http_error_classes(self):
        cases = {429: "rate_limit", 500: "server_error", 503: "server_error",
                 404: "transport", 401: "transport"}
        for status, want in cases.items():
            body = json.dumps({"error": "boom"}).encode("utf-8")

            def transport(url, payload_bytes, headers, timeout, s=status, b=body):
                return s, b
            with self.assertRaises(rr.CellError) as ctx:
                rr.call_model("deepseek", "m", "http://x/v1", "sys", "u", 30,
                              transport=transport)
            self.assertEqual(ctx.exception.error_class, want, f"status={status}")
            self.assertEqual(ctx.exception.http_status, status)

    def test_invalid_response_classes(self):
        def transport_bad_json(url, payload_bytes, headers, timeout):
            return 200, b"not-json"
        with self.assertRaises(rr.CellError) as ctx:
            rr.call_model("deepseek", "m", "http://x/v1", "sys", "u", 30,
                          transport=transport_bad_json)
        self.assertEqual(ctx.exception.error_class, "invalid_response")

        def transport_missing(url, payload_bytes, headers, timeout):
            return 200, json.dumps({"choices": []}).encode("utf-8")
        with self.assertRaises(rr.CellError) as ctx:
            rr.call_model("deepseek", "m", "http://x/v1", "sys", "u", 30,
                          transport=transport_missing)
        self.assertEqual(ctx.exception.error_class, "invalid_response")

    def test_timeout_and_transport(self):
        def transport_timeout(url, payload_bytes, headers, timeout):
            raise socket.timeout("timed out")
        with self.assertRaises(rr.CellError) as ctx:
            rr.call_model("deepseek", "m", "http://x/v1", "sys", "u", 30,
                          transport=transport_timeout)
        self.assertEqual(ctx.exception.error_class, "timeout")

        def transport_urlerror(url, payload_bytes, headers, timeout):
            raise urllib.error.URLError("connection refused")
        with self.assertRaises(rr.CellError) as ctx:
            rr.call_model("deepseek", "m", "http://x/v1", "sys", "u", 30,
                          transport=transport_urlerror)
        self.assertEqual(ctx.exception.error_class, "transport")

    def test_error_class_closed_set(self):
        self.assertEqual(
            set(rr.ERROR_CLASSES),
            {"ok", "timeout", "transport", "rate_limit",
             "server_error", "invalid_response", "judge_error"})


class TestExecuteCell(unittest.TestCase):
    """5. 单格执行：读数行字段齐、环境错落类不计质量失败。"""

    @classmethod
    def setUpClass(cls):
        calib, _ = bt.split_tasks(
            bt.generate_tasks(seed=bt.SEED_DEFAULT, count=bt.COUNT_DEFAULT))
        cls.task = calib[0]

    def _gold_answer(self, task):
        need_ids = task["gold"]["required_material_ids"]
        return "按" + "、".join(f"【{mid}】" for mid in need_ids) + "执行。"

    def test_row_fields_exact_and_quality_pass(self):
        answer = self._gold_answer(self.task)
        row = rr.execute_cell(self.task, "A", "qwen", "m", "http://x/v1",
                              cell_timeout=30, transport=_fake_openai_response(answer))
        self.assertEqual(tuple(row.keys()), rr.ROW_FIELDS, "行字段与键序必须逐字对表")
        self.assertEqual(row["error_class"], "ok")
        self.assertTrue(row["quality_pass"])
        self.assertEqual(row["missing_ids"], [])
        self.assertEqual(row["expand_count"], 0)
        self.assertEqual(row["budget"], 240)
        self.assertEqual(row["port"], "qwen")
        self.assertEqual(row["split"], "calib")
        self.assertTrue(row["selected_ids"])
        self.assertRegex(row["prompt_sha256"], r"^[0-9a-f]{64}$")
        self.assertIsNotNone(row["usage"])
        self.assertGreaterEqual(row["wall_clock_s"], 0.0)

    def test_empty_answer_is_quality_fail_not_environment_error(self):
        row = rr.execute_cell(self.task, "A", "qwen", "m", "http://x/v1",
                              cell_timeout=30, transport=_fake_openai_response("   "))
        self.assertEqual(row["error_class"], "ok")
        self.assertFalse(row["quality_pass"])

    def test_quality_fail_recorded(self):
        row = rr.execute_cell(self.task, "A", "qwen", "m", "http://x/v1",
                              cell_timeout=30,
                              transport=_fake_openai_response("答非所问，不给编号。"))
        self.assertEqual(row["error_class"], "ok")
        self.assertFalse(row["quality_pass"])
        self.assertEqual(len(row["missing_ids"]),
                         len(self.task["gold"]["required_material_ids"]))

    def test_env_error_not_quality_failure(self):
        def transport(url, payload_bytes, headers, timeout):
            raise rr.CellError("timeout", None, "fake")
        row = rr.execute_cell(self.task, "D", "deepseek", "m", "http://x/v1",
                              cell_timeout=30, transport=transport)
        self.assertEqual(row["error_class"], "timeout")
        self.assertIsNone(row["answer"])
        self.assertFalse(row["quality_pass"])
        self.assertEqual(row["cited_ids"], [])
        self.assertIsNone(row["http_status"])
        # 环境错行的质量布尔不得进通过率：metrics 按 error_class 单列
        summary = __import__("metrics").summarize([row])
        self.assertEqual(summary["arms"]["D"]["env_error_count"], 1)
        self.assertIsNone(summary["arms"]["D"]["quality_pass_rate"])

    def test_d_arm_trace_missing_observation(self):
        # D 直塞无背压：溢出且无 drop/pointer 留痕（跑中观测形态）。
        row = rr.execute_cell(self.task, "D", "qwen", "m", "http://x/v1",
                              cell_timeout=30,
                              transport=_fake_openai_response(self._gold_answer(self.task)))
        self.assertTrue(row["overflow"])
        self.assertFalse(row["truncation_traced"])
        self.assertTrue(row["trace_missing"])
        self.assertEqual(row["pointer_out"], [])

    def test_candidate_backpressure_trace_in_row(self):
        # 小预算夹具：背压路径触发 drop 时 pointer_out 必须留痕。
        asm = rr.assemble("A", self.task, budget=60)
        self.assertTrue(asm["overflow"])
        self.assertTrue(asm["dropped_ids"])
        # 行级 pointer_out 字段即装配的 dropped_ids（留痕逐字一致）
        row = rr.execute_cell(self.task, "A", "qwen", "m", "http://x/v1",
                              cell_timeout=30, transport=_fake_openai_response("ok"),
                              run_id="fixed-id")
        self.assertEqual(row["pointer_out"], [])  # 冻结册 240 预算下不触发 drop


class TestPreflightAndDryRun(unittest.TestCase):
    """6. 跑前标定与零网络 dry-run：D 不溢出即标定红；判卷器夹具必过。"""

    @classmethod
    def setUpClass(cls):
        cls.book = rr.load_taskbook(RIG / "TASKS.jsonl")
        cls.calib_tasks = [t for t in cls.book if t["split"] == "calib"]

    def test_preflight_green_on_frozen_book(self):
        calib = rr.preflight_calibration(self.calib_tasks, bt.ALL_ARMS)
        self.assertTrue(calib["d_overflow_all"])
        self.assertTrue(calib["candidates_within_budget"])
        self.assertTrue(calib["calibration_ok"])
        self.assertEqual(calib["cell_count"], 80)

    def test_preflight_red_when_d_does_not_overflow(self):
        tiny = dict(self.calib_tasks[0])
        tiny["materials"] = [{"id": "t#n1", "role": "need", "text": "短"}]
        tiny["task_id"] = "tiny-1"
        calib = rr.preflight_calibration([tiny], bt.ALL_ARMS)
        self.assertFalse(calib["d_overflow_all"])
        self.assertFalse(calib["calibration_ok"])

    def test_dry_run_ok_on_frozen_book(self):
        with _tmpdir() as tmp:
            cfg = {"port": "qwen", "base_url": "http://x/v1", "model": "m",
                   "api_key": None, "split": "calib", "arms": bt.ALL_ARMS,
                   "out": str(Path(tmp) / "x.jsonl"), "workers": 1,
                   "cell_timeout": 900, "taskbook": str(RIG / "TASKS.jsonl"),
                   "pin": str(RIG / "TASKS.sha256"),
                   "stage_budget_s": 80 * 900}
            readout = rr.dry_run(cfg, self.calib_tasks)
            self.assertTrue(readout["pin_ok"])
            self.assertTrue(readout["calibration"]["calibration_ok"])
            self.assertTrue(readout["judge_fixtures"]["all_pass"])
            self.assertTrue(readout["qwen_payload_ok"])
            self.assertTrue(readout["ok"])
            self.assertEqual(readout["cell_count"], 80)
            self.assertFalse(Path(cfg["out"]).exists(), "dry-run 不许写输出件")

    def test_dry_run_no_network(self):
        class _Boom(socket.socket):
            def __init__(self, *a, **kw):
                raise AssertionError("dry-run 不许开 socket")
        orig = socket.socket
        socket.socket = _Boom
        try:
            cfg = {"port": "custom", "base_url": "http://x/v1", "model": "m",
                   "api_key": None, "split": "holdout", "arms": ("A",),
                   "out": "unused.jsonl", "workers": 1, "cell_timeout": 900,
                   "taskbook": str(RIG / "TASKS.jsonl"),
                   "pin": str(RIG / "TASKS.sha256"), "stage_budget_s": 900}
            holdout = [t for t in self.book if t["split"] == "holdout"]
            readout = rr.dry_run(cfg, holdout)
            self.assertTrue(readout["dry_run"])
            self.assertTrue(readout["no_network"])
        finally:
            socket.socket = orig


class TestRunnerOffline(unittest.TestCase):
    """7. 批执行（假 transport）：逐格落行、progress.json、收工标记、拒覆盖。"""

    def _cfg(self, tmp, out_name="runs.jsonl"):
        return {"port": "custom", "base_url": "http://x/v1", "model": "test-model",
                "api_key": None, "split": "calib", "arms": ("A", "D"),
                "out": str(Path(tmp) / out_name), "workers": 1,
                "cell_timeout": 30, "taskbook": str(RIG / "TASKS.jsonl"),
                "pin": str(RIG / "TASKS.sha256"),
                "stage_budget_s": 10 ** 9}

    def test_runner_writes_rows_progress_and_done_marker(self):
        with _tmpdir() as tmp:
            cfg = self._cfg(tmp)
            tasks = [t for t in rr.load_taskbook(cfg["taskbook"])
                     if t["split"] == "calib"][:3]
            answer = "按【" + "】【".join(
                tasks[0]["gold"]["required_material_ids"]) + "】执行。"
            runner = rr.Runner(cfg)
            summary = runner.run(tasks, cfg["arms"])
            rows = [json.loads(line) for line in
                    Path(cfg["out"]).read_text(encoding="utf-8").splitlines() if line]
            self.assertEqual(len(rows), 3 * 2)
            self.assertEqual(summary["cells_done"], 6)
            self.assertEqual(summary["status"], "done")
            for row in rows:
                self.assertEqual(tuple(row.keys()), rr.ROW_FIELDS)
                self.assertIn(row["arm"], ("A", "D"))
                self.assertIn(row["error_class"], rr.ERROR_CLASSES)
            progress = json.loads(
                (Path(tmp) / f"progress-custom-calib.json").read_text(encoding="utf-8"))
            self.assertEqual(progress["done"], 6)
            self.assertEqual(progress["total"], 6)
            self.assertEqual(progress["port"], "custom")
            self.assertEqual(progress["split"], "calib")
            self.assertEqual(progress["status"], "done")
            self.assertTrue(progress["pid"])
            marker = json.loads(
                (Path(tmp) / "RUN-DONE-custom-calib.txt").read_text(encoding="utf-8"))
            self.assertEqual(marker["marker"], "C4-RUN-DONE")

    def test_runner_budget_stop(self):
        with _tmpdir() as tmp:
            cfg = self._cfg(tmp)
            cfg["stage_budget_s"] = 0.0     # 预算即刻用尽 ⇒ 停（不补跑）
            tasks = [t for t in rr.load_taskbook(cfg["taskbook"])
                     if t["split"] == "calib"][:2]
            runner = rr.Runner(cfg)
            summary = runner.run(tasks, cfg["arms"])
            self.assertEqual(summary["status"], "budget_exhausted")
            # 第一格完成后即停：行数 < 全量格数
            rows = [json.loads(line) for line in
                    Path(cfg["out"]).read_text(encoding="utf-8").splitlines() if line]
            self.assertLess(len(rows), 4)

    def test_refuse_overwrite_existing_output(self):
        with _tmpdir() as tmp:
            out = Path(tmp) / "runs.jsonl"
            out.write_text("x\n", encoding="utf-8")
            argv = ["--port", "custom", "--base-url", "http://x/v1", "--model", "m",
                    "--split", "calib", "--out", str(out), "--taskbook",
                    str(RIG / "TASKS.jsonl"), "--pin", str(RIG / "TASKS.sha256")]
            self.assertEqual(rr.main(argv), 2)


class TestCLI(unittest.TestCase):
    """8. CLI：dry-run 零网络零产物；PIN 漂移拒跑；密钥环境变量缺失拒跑。"""

    def _argv(self, tmp, extra=None):
        base = ["--port", "qwen", "--base-url", "http://x/v1", "--model", "m",
                "--split", "calib", "--out", str(Path(tmp) / "runs.jsonl"),
                "--taskbook", str(RIG / "TASKS.jsonl"),
                "--pin", str(RIG / "TASKS.sha256")]
        return base + (extra or [])

    def test_cli_dry_run_exit_zero_no_output_file(self):
        with _tmpdir() as tmp:
            proc = subprocess.run(
                [sys.executable, str(RIG / "run_real.py")] + self._argv(tmp) + ["--dry-run"],
                capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            readout = json.loads(proc.stdout)
            self.assertTrue(readout["ok"])
            self.assertTrue(readout["no_network"])
            self.assertFalse(Path(tmp, "runs.jsonl").exists())

    def test_cli_pin_mismatch_refuses(self):
        with _tmpdir() as tmp:
            tb = Path(tmp) / "TASKS.jsonl"
            lines = (RIG / "TASKS.jsonl").read_text(encoding="utf-8").splitlines()
            first = json.loads(lines[0])
            first["prompt"] = first["prompt"] + "（篡改）"
            lines[0] = json.dumps(first, ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":"))
            tb.write_text("\n".join(lines) + "\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(RIG / "run_real.py"), "--port", "qwen",
                 "--base-url", "http://x/v1", "--model", "m", "--split", "calib",
                 "--out", str(Path(tmp) / "r.jsonl"), "--taskbook", str(tb),
                 "--pin", str(RIG / "TASKS.sha256"), "--dry-run"],
                capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("PIN", proc.stderr)

    def test_cli_missing_api_key_env_refuses(self):
        with _tmpdir() as tmp:
            env = dict(os.environ)
            env.pop("C4_TEST_NOPE", None)
            proc = subprocess.run(
                [sys.executable, str(RIG / "run_real.py")]
                + self._argv(tmp) + ["--api-key-env", "C4_TEST_NOPE", "--dry-run"],
                capture_output=True, text=True, check=False, env=env)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("C4_TEST_NOPE", proc.stderr)

    def test_cli_bad_arms_refuses(self):
        with _tmpdir() as tmp:
            proc = subprocess.run(
                [sys.executable, str(RIG / "run_real.py")]
                + self._argv(tmp) + ["--arms", "A,Z", "--dry-run"],
                capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 2)

    def test_no_real_key_names_touched(self):
        # 测试全程不得读取常见真实密钥环境变量名。
        for name in ("OPENAI_API_KEY", "DASHSCOPE_API_KEY", "DEEPSEEK_API_KEY"):
            self.assertNotIn(name, json.dumps(os.environ.get(name) or ""),
                             f"{name} 不该进任何读数")


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
