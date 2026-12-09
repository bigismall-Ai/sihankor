#!/usr/bin/env python3
"""切换操作单工具单测（test_ledger_cutover_tool）——计划零执行／缺 env 即拒／
断言不满足即失败／回滚动作表齐全／七步顺序固定。

只测工具面本身：所有子进程用注入的假执行器（不真开库、不碰生产、零写盘）。
真跑的端到端在 B 线副本上演；本件守「工具判断红绿」这一层。

跑法：:

    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
sys.path.insert(0, str(REPO / "tools"))


import ledger_cutover as lc  # noqa: E402


def _json_line(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


class FakeRunner:
    """假执行器：给定每步退出码与末行 payload；记录真被叫到的 argv/env。

    缺省按命令特征回「全绿读数」（页数由调用方注入），使未显式打桩的步骤也能过。
    """

    def __init__(self, responses: dict[str, lc.StepResult] | None = None,
                 page_count: int = 1) -> None:
        self.responses = responses or {}
        self.page_count = page_count
        self.calls: list[tuple[tuple[str, ...], dict[str, str]]] = []

    def _default_ok(self, argv, environ, root: str, db: str) -> lc.StepResult:
        text = " ".join(argv)
        if "cutover-flags-off" in text:
            detail = {"read_enabled": False, "rows": 3, "db_rows": 3}
            status = "ok"
        elif "cutover-flags" in text:
            detail = {"write_enabled": True, "read_enabled": False,
                      "root": root}
            status = "ok"
        elif "cutover-test-row" in text:
            detail = {"row": {"ts": "2026-12-07T00:00:00Z", "commit": "deadbeef"}}
            status = "ok"
        elif "cutover-projection" in text:
            detail = {"streams": {s: {"projection": 0, "db": 0} for s in lc.STREAMS},
                      "all_equal": True}
            status = "ok"
        elif "verify-pages" in text:
            detail = {"root": root, "pages": self.page_count, "problems": []}
            status = "ok"
        elif "reconcile" in text:
            detail = {"problems": [],
                      "streams": {s: {"problems": [],
                                      "post_freeze": {"rows": 0, "missing_entities": 0}}
                                  for s in lc.STREAMS}}
            status = "ok"
        elif "retire-old" in text:
            detail = {"retired": True}
            status = "ok"
        else:
            detail = {}
            status = "ok"
        payload = {"tool": "fake", "status": status, "detail": detail}
        return lc.StepResult(0, payload, _json_line(payload))

    def __call__(self, argv, environ) -> lc.StepResult:
        self.calls.append((tuple(argv), dict(environ)))
        joined = " ".join(argv)
        for marker, result in self.responses.items():
            if marker in joined:
                return result
        return self._default_ok(argv, environ,
                                environ.get(lc.ROOT_ENV, ""),
                                environ.get(lc.DB_ENV, ""))


class CutoverToolTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_ctx = tempfile.TemporaryDirectory(prefix="cutover-tool-")
        self.addCleanup(self.tmp_ctx.cleanup)
        self.tmp = Path(self.tmp_ctx.name).resolve()
        self.root = self.tmp / "pages"
        (self.root / "pages").mkdir(parents=True)
        self.db = self.tmp / "ledger.sqlite"
        self.db.write_bytes(b"")  # 只需「在盘且是文件」，工具不读库内容

    def _run_main(self, argv, *, env=None, runner=None) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = lc.main(list(argv), runner=runner, environ=env or {})
        return code, out.getvalue()

    def _last_json(self, text: str) -> dict:
        lines = [line for line in text.splitlines() if line.strip()]
        return json.loads(lines[-1])

    def _env(self, **extra) -> dict[str, str]:
        env = {lc.ROOT_ENV: str(self.root), lc.DB_ENV: str(self.db)}
        env.update(extra)
        return env

    # ── 1: 计划模式零执行、退出码 2 ──
    def test_plan_mode_executes_nothing(self) -> None:
        runner = FakeRunner()
        code, text = self._run_main(["--plan"], env=self._env(), runner=runner)
        self.assertEqual(code, 2)
        self.assertEqual(runner.calls, [], "计划模式不许叫任何子进程")
        payload = self._last_json(text)
        self.assertEqual(payload["tool"], lc.TOOL)
        self.assertEqual(payload["status"], "plan")
        self.assertEqual(
            payload["detail"]["steps"],
            ["1-flags-on", "2-test-row", "3-page-gen", "4-reconcile",
             "5-retire", "6-read-projection", "7-flags-off"],
        )
        # 每步四件齐全（计划文本里逐项出现）
        for label in ("前置断言：", "命令原文：", "读数断言：", "回滚动作："):
            self.assertGreaterEqual(text.count(label), 7, f"计划缺 {label}")

    # ── 2: 缺 SIH_CUTOVER_EXECUTE=1 即拒（即便 env 齐也绝不执行） ──
    def test_missing_execute_env_is_refused(self) -> None:
        runner = FakeRunner()
        code, text = self._run_main([], env=self._env(), runner=runner)
        self.assertEqual(code, 2, "非执行模式必须退出 2")
        self.assertEqual(runner.calls, [])
        self.assertEqual(self._last_json(text)["status"], "plan")
        # SIH_CUTOVER_EXECUTE 非字面量 1 也一样拒
        code, text = self._run_main(
            [], env=self._env(**{lc.EXECUTE_ENV: "true"}), runner=runner)
        self.assertEqual(code, 2)
        self.assertEqual(runner.calls, [])

    # ── 3: 执行模式缺授权／缺路径即拒 ──
    def test_execute_requires_authorization_and_paths(self) -> None:
        runner = FakeRunner()
        env = self._env(**{lc.EXECUTE_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 2)
        self.assertEqual(runner.calls, [])
        self.assertEqual(self._last_json(text)["tool"], lc.TOOL)
        # 有授权但缺 SIH_LEDGER_HOME
        env_missing_root = {lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1", lc.DB_ENV: str(self.db)}
        code, text = self._run_main([], env=env_missing_root, runner=runner)
        self.assertEqual(code, 2)
        self.assertEqual(runner.calls, [])
        self.assertIn("SIH_LEDGER_HOME", json.dumps(self._last_json(text), ensure_ascii=False))

    # ── 4: 断言不满足即失败（页数没有增加 → 停在该步、给回滚） ──
    #   契约是「严格大于原页数」而不是「原 + 1」：一次双写可能落 gate_run 页，同笔
    #   还会落批清单页与检查点页（政策件 checkpoint_every_batches=1），故多落几张是
    #   正常；一张不多才是红。
    def test_page_count_not_increased_fails_the_step(self) -> None:
        bad_pages = lc.StepResult(
            0, {"tool": "page-ledger", "status": "ok",
                "detail": {"root": str(self.root), "pages": 0, "problems": []}},
            _json_line({"tool": "page-ledger", "status": "ok", "detail": {}}))
        runner = FakeRunner({"verify-pages": bad_pages})
        env = self._env(**{lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 1)
        payload = self._last_json(text)
        self.assertEqual(payload["status"], "red")
        self.assertEqual(payload["detail"]["stopped_at"], "3-page-gen")
        self.assertTrue(payload["detail"]["problems"])
        self.assertTrue(any("未增加" in p for p in payload["detail"]["problems"]))
        self.assertIn("回滚", payload["detail"]["rollback"])

    # ── 4b: 一次双写多落几张页（批清单／检查点）不算红，必须放行 ──
    def test_page_count_grows_by_more_than_one_is_green(self) -> None:
        runner = FakeRunner(page_count=3)  # 原 0 页 → 现 3 页（gate_run＋清单＋检查点）
        Path(str(self.db) + ".retired").write_text('{"retired":true}\n', encoding="utf-8")
        env = self._env(**{lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 0, text)
        payload = self._last_json(text)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["pages_after"], 3)
        self.assertEqual(payload["detail"]["pages_before"], 0)

    # ── 5: 对账 missing_entities 非 0 即失败（不靠 exit 0 假绿） ──
    def test_reconcile_missing_entities_nonzero_fails(self) -> None:
        bad = lc.StepResult(
            0,
            {"tool": "page-ledger", "status": "ok", "detail": {
                "problems": [],
                "streams": {
                    "gate": {"problems": [],
                             "post_freeze": {"rows": 2, "missing_entities": 1}},
                    "lease": {"problems": [],
                              "post_freeze": {"rows": 0, "missing_entities": 0}},
                    "taskbook-runs": {"problems": [],
                                      "post_freeze": {"rows": 0, "missing_entities": 0}},
                },
            }},
            _json_line({"tool": "page-ledger", "status": "ok", "detail": {}}),
        )
        runner = FakeRunner({"reconcile": bad})
        env = self._env(**{lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 1)
        payload = self._last_json(text)
        self.assertEqual(payload["detail"]["stopped_at"], "4-reconcile")
        self.assertTrue(any("missing_entities" in p for p in payload["detail"]["problems"]))

    # ── 6: 末行不是 JSON ＝判红（fail-closed，不「大概对」） ──
    def test_unparseable_output_is_red(self) -> None:
        garbage = lc.StepResult(0, None, "not-json", "")
        runner = FakeRunner({"verify-pages": garbage})
        env = self._env(**{lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 1)
        payload = self._last_json(text)
        self.assertEqual(payload["detail"]["stopped_at"], "3-page-gen")
        self.assertTrue(any("末行不是 JSON" in p for p in payload["detail"]["problems"]))

    # ── 7: 七步全绿 → exit 0、步骤表齐全 ──
    def test_full_green_run_all_steps(self) -> None:
        pages_ok = lc.StepResult(0, {"tool": "page-ledger", "status": "ok", "detail": {
            "root": str(self.root), "pages": 1, "problems": []}},
            _json_line({"tool": "page-ledger", "status": "ok", "detail": {}}))
        reconcile_ok = lc.StepResult(
            0,
            {"tool": "page-ledger", "status": "ok", "detail": {
                "problems": [],
                "streams": {s: {"problems": [],
                                "post_freeze": {"rows": 0, "missing_entities": 0}}
                            for s in lc.STREAMS}},
            },
            _json_line({"tool": "page-ledger", "status": "ok", "detail": {}}),
        )
        runner = FakeRunner({
            "verify-pages": pages_ok,
            "reconcile": reconcile_ok,
        })
        # retire 步的真执行器会写 <db>.retired；假执行器不写盘，按契约等价造出该标记。
        Path(str(self.db) + ".retired").write_text('{"retired":true}\n', encoding="utf-8")
        env = self._env(**{lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 0, text)
        payload = self._last_json(text)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual([r["step"] for r in payload["detail"]["steps"]],
                         ["1-flags-on", "2-test-row", "3-page-gen", "4-reconcile",
                          "5-retire", "6-read-projection", "7-flags-off"])

    # ── 8: 回滚动作表齐全（每步一条，非空） ──
    def test_every_step_declares_rollback(self) -> None:
        ctx = lc.Context(root=self.root, db=self.db, by="moc", via="test")
        steps = lc.build_steps(ctx)
        self.assertEqual(len(steps), 7)
        for step in steps:
            with self.subTest(step=step.step_id):
                self.assertTrue(step.rollback.strip(), f"{step.step_id} 缺回滚动作")
                self.assertTrue(step.precondition_text.strip())
                self.assertTrue(step.command_text.strip())
                self.assertTrue(step.assertion_text.strip())
                self.assertTrue(step.argv)

    # ── 9: --production-plan 零执行退 2，且输出里不含「测试行」字样 ──
    def test_production_plan_prints_no_synthetic_row(self) -> None:
        runner = FakeRunner()
        code, text = self._run_main(["--production-plan"], env=self._env(), runner=runner)
        self.assertEqual(code, 2, "生产计划模式必须退出 2（只打印、不执行）")
        self.assertEqual(runner.calls, [], "生产计划模式不许叫任何子进程")
        payload = self._last_json(text)
        self.assertEqual(payload["status"], "production-plan")
        self.assertIs(payload["detail"]["synthetic_rows"], False)
        self.assertEqual(
            payload["detail"]["steps"],
            ["P0-preflight", "P1-main-switch", "P2-writer-wrapper",
             "P3-optional-upgrade", "P4-first-real-write", "P5-post-write-check",
             "P6-read-flag-deferred"],
        )
        # 生产面不得出现合成行／测试行（裁定：合成行不许进生产）
        for banned in ("测试行", "合成行"):
            self.assertNotIn(banned, text, f"生产计划里出现「{banned}」——违反生产零合成行")
        for label in ("前置断言：", "命令原文：", "读数断言：", "回滚动作："):
            self.assertGreaterEqual(text.count(label), 7, f"生产计划缺 {label}")

    # ── 10: SIH_CUTOVER_PRODUCTION=1 时第 2 步拒执行（红单、退 1、不叫子进程） ──
    def test_production_mode_refuses_synthetic_row_step(self) -> None:
        runner = FakeRunner()
        env = self._env(**{lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1",
                           lc.PRODUCTION_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 1, "生产模式下第 2 步必须红（退 1）")
        payload = self._last_json(text)
        self.assertEqual(payload["status"], "red")
        self.assertEqual(payload["detail"]["stopped_at"], "2-test-row")
        joined = " ".join(payload["detail"]["problems"])
        self.assertIn("生产模式禁止合成行", joined)
        # 只有第 1 步（开旗探针）跑过；第 2 步的子进程一次都没起
        self.assertEqual(len(runner.calls), 1, "第 2 步不得启动任何子进程")
        self.assertTrue(any("cutover-flags" in " ".join(argv)
                            for argv, _env in runner.calls))

    # ── 12: 第 6 步前置「读投影档案在不在」真跑（防 hashlib 漏 import 一类回归） ──
    def test_read_archive_precondition_finds_and_reports(self) -> None:
        root = self.tmp / "pages-with-cutover"
        (root / "pages").mkdir(parents=True)
        (root / "archive").mkdir()
        body = b'{"seq":1}\n'
        archive = root / "archive" / "a.ndjson"
        archive.write_bytes(body)
        digest = __import__("hashlib").sha256(body).hexdigest()
        page = {
            "kind": "cutover", "ts": "2026-12-07T00:00:00Z", "page_id": "pg-cut",
            "public": {"archive_root": f"ar:{digest}"},
        }
        (root / "pages" / "pg-cut.json").write_text(
            json.dumps(page, ensure_ascii=False), encoding="utf-8")
        ctx = lc.Context(root=root, db=self.tmp / "x.sqlite", by="moc", via="test")
        # 2d 起：本前置与读投影共用同一候选面（旧库旁 → **页根自己的 archive/** → 页根上级）。
        # 档案正住在页根自己的 archive/ 里 ⇒ 必须找到（B-01 前这里是假红的主现场）。
        self.assertEqual(lc._check_read_archive_available(ctx), [],
                         "档案在页根自己的 archive/ 里时必须找到（与读投影同口径）")
        self.assertEqual(ctx.observations.get("read_archive"), str(archive))

    def test_read_archive_precondition_production_layout(self) -> None:
        """生产真实摆法：库位只有旧档案、现行档案在页根里、库与页根不同父。"""
        home = self.tmp / "home"
        root = self.tmp / "ws" / "ledger"
        (root / "pages").mkdir(parents=True)
        (root / "archive").mkdir()
        (home / "archive").mkdir(parents=True)
        old_body = b'{"seq":0}\n'
        (home / "archive" / "old.ndjson").write_bytes(old_body)
        new_body = b'{"seq":1}\n'
        (root / "archive" / "new.ndjson").write_bytes(new_body)
        digest = __import__("hashlib").sha256(new_body).hexdigest()
        page = {
            "kind": "cutover", "ts": "2026-12-07T00:00:00Z", "page_id": "pg-cut",
            "public": {"archive_root": f"ar:{digest}"},
        }
        (root / "pages" / "pg-cut.json").write_text(
            json.dumps(page, ensure_ascii=False), encoding="utf-8")
        db = home / "ledger.sqlite"
        db.write_bytes(b"")
        ctx = lc.Context(root=root, db=db, by="moc", via="test")
        self.assertEqual(lc._check_read_archive_available(ctx), [],
                         "生产摆法下第 6 步前置不得假红")
        self.assertEqual(ctx.observations.get("read_archive"),
                         str(root / "archive" / "new.ndjson"),
                         "必须选中页根里的现行档案（不是库位里的旧档案）")

    def test_read_archive_precondition_still_red_when_absent(self) -> None:
        """三个候选面都没有该档案 ⇒ 仍必须报红（且提示指向页根自己的 archive/）。"""
        root = self.tmp / "pages-absent"
        (root / "pages").mkdir(parents=True)
        page = {
            "kind": "cutover", "ts": "2026-12-07T00:00:00Z", "page_id": "pg-cut",
            "public": {"archive_root": "ar:" + "0" * 64},
        }
        (root / "pages" / "pg-cut.json").write_text(
            json.dumps(page, ensure_ascii=False), encoding="utf-8")
        ctx = lc.Context(root=root, db=self.tmp / "x.sqlite", by="moc", via="test")
        problems = lc._check_read_archive_available(ctx)
        self.assertTrue(problems, "候选面全找不到档案时必须报红（不静默放行）")
        self.assertTrue(any("找不到" in p for p in problems))
        self.assertTrue(any(str(root / "archive") in p for p in problems),
                        "报红提示必须指向页根自己的 archive/（不是「挪到旧库旁」）")

    # ── 13: 第 6 步「关旗读面」只比 gate 流（不比三流总数，防假红） ──
    def test_flags_off_compares_gate_stream_only(self) -> None:
        good = lc.StepResult(0, {"tool": "cutover-flags-off", "status": "ok", "detail": {
            "read_enabled": False, "rows": 917, "db_rows": 917, "db_total": 1442}},
            _json_line({"tool": "cutover-flags-off", "status": "ok", "detail": {}}))
        ctx = lc.Context(root=self.root, db=self.db, by="moc", via="test")
        self.assertEqual(lc._check_flags_off(good, ctx), [],
                         "gate 流行数相等即绿——拿三流总数比必假红")

    # ── 14: 退役读数以 .retired 标记内容为准（首次 already_retired=false 也须判绿） ──
    def test_retire_accepts_first_run_and_checks_marker_body(self) -> None:
        path = Path(str(self.db) + ".retired")
        path.write_text(json.dumps({"retired": True, "by": "moc"}), encoding="utf-8")
        ctx = lc.Context(root=self.root, db=self.db, by="moc", via="test")
        first = lc.StepResult(0, {"tool": "page-ledger", "status": "ok",
                                  "detail": {"retired": True, "already_retired": False}},
                              _json_line({"status": "ok"}))
        self.assertEqual(lc._check_retire(first, ctx), [],
                         "首次退役 retired=true、already_retired=false 必须判绿")
        replay = lc.StepResult(0, {"tool": "page-ledger", "status": "ok",
                                   "detail": {"already_retired": True}},
                               _json_line({"status": "ok"}))
        self.assertEqual(lc._check_retire(replay, ctx), [])
        # 标记内容不合（retired 非 true）→ 红，即便 payload 说 ok
        path.write_text(json.dumps({"retired": False}), encoding="utf-8")
        self.assertTrue(lc._check_retire(first, ctx), "标记内容说假话时必须报红")

    def test_without_production_mode_test_row_step_still_runs(self) -> None:
        runner = FakeRunner()
        Path(str(self.db) + ".retired").write_text('{"retired":true}\n', encoding="utf-8")
        env = self._env(**{lc.EXECUTE_ENV: "1", lc.AUTH_ENV: "1"})
        code, text = self._run_main([], env=env, runner=runner)
        self.assertEqual(code, 0, text)
        payload = self._last_json(text)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual([r["step"] for r in payload["detail"]["steps"]], [
            "1-flags-on", "2-test-row", "3-page-gen", "4-reconcile",
            "5-retire", "6-read-projection", "7-flags-off"])
        self.assertEqual(len(runner.calls), 7, "非生产模式仍是完整七步")
        self.assertTrue(any("cutover-test-row" in " ".join(argv)
                            for argv, _env in runner.calls), "第 2 步应照旧真跑")


if __name__ == "__main__":
    unittest.main()
