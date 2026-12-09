#!/usr/bin/env python3
"""任务书闸开口考题面（test_taskbook_openings）——开口四面的自测。

四型（P3-B11-OPENINGS 第一批·taskbook）：
  一、dispatch --backend-policy（替身后端注入·进程级）：后端策略件里声明的 kind
      越闭集即拒（不静默降级回真后端）；策略件缺件／坏件即拒派。
  二、runs --ledger（可指定账路的读面）：读替身账路的运行账。
  三、runs-summary（只读汇总面）：行数＋事件分布＋每单事件序列。
  四、runs-append（可指定账路的写面）：追一行运行事件；字段闭集越型即拒。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


替身件一律落临时目录（不碰生产运行账 core/law/taskbook-runs.ndjson）。
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


from boot import call  # noqa: E402  唯一引导件（按名跑设备）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

TOOL = "taskbook"

RUN_FIELDS = ("run_id", "event", "ts", "spec_path", "spec_sha256", "branch",
               "worktree", "backend", "seat", "session_pid", "output_file",
               "note", "steps")

#: 一份过 lint 硬闸的施工图（骨架十节齐）——复用 test_taskbook2 的同款合法书，
#: 免得开口考题被 lint 挡在门外（后端闭集判读在 lint 之后）。
GOOD_SPEC = """# 开口考题 · 施工图（mcode 任务书，2026-12-08）

> 你在 /tmp/tb-openings/repo-wt-probe（git worktree，基线 master，分支 law/probe）干活。
> 一句话目标：**把替身后端注入口补上，并留一行可查的账**。
> 用户裁定（2026-12-08）：「这段流程必须机械。」
> 先读：py/taskbook.py、core/law/taskbook-policy.toml。

## 设计（定死，别另起）

1. 派单面：lint 硬闸 → 后端闭集判读 → 探活 → 建场 → 落账 dispatched。
2. 收尾面：close 五项自动跑 → 机械合并收尾五步。

## 执行受阻协议

宿主闸挡解释器时：绕行命令 `uv run --no-project --python-preference only-system python3` 优先用。

## 考题（先红后绿，新测试件 runtime/tests/test_taskbook_openings.py）

先红：后端型越闭集时竟派出去；修前实测红点＝越闭集不拒派。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests`；仓根 `python3 py/gates.py` 对照零回归。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: tb-openings 探针微批`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""


def _last_json(stdout: str) -> dict:
    for line in reversed(stdout.splitlines()):
        text = line.strip()
        if not text:
            continue
        return json.loads(text)
    raise AssertionError(f"命令无回执行：stdout={stdout!r}")


#: 沙盒约定随调用传给被总台起的设备（B-035）：本件考的是**旧路**运行账（`--ledger`
#: 指替身账路），模式须钉 legacy。进程内没有装载缝可依，子进程按法源缺省（页账写路）
#: 会因缺页根 fail-closed；用账本线自己的递票通道（唯一登记变量，带非空票）把形态
#: 随调用带过去——设备怎么读票一个字不动。
_DEVICE_TICKET = json.dumps({"read_mode": "legacy", "write_mode": "legacy_only",
                             "ticket": "b035-taskbook-openings", "by": "test",
                             "at": "2026-12-09T00:00:00Z"},
                            ensure_ascii=False, sort_keys=True)
_DEVICE_ENV = {"SIH_LEDGER_MODE_SESSION": _DEVICE_TICKET}


def _run(*argv: str) -> dict:
    """经总台跑 taskbook；回执＝末行 JSON＋exit＋stderr（沙盒约定随调用带过去）。"""
    res = call(TOOL, [str(a) for a in argv], env=_DEVICE_ENV)
    return {"exit": res["exit"], "json": _last_json(res["stdout"]),
            "stdout": res["stdout"], "stderr": res["stderr"]}


def _row(run_id: str = "r1", event: str = "dispatched") -> dict:
    """一行运行事件（字段闭集齐全——照政策件的字段闭集）。"""
    return {"run_id": run_id, "event": event, "ts": "2026-12-08T00:00:00Z",
            "spec_path": "spec.md", "spec_sha256": "a" * 64, "branch": "law/probe",
            "worktree": "", "backend": "mcode-exec", "seat": "g",
            "session_pid": 1234, "output_file": "", "note": "开口考题", "steps": []}


class OpeningsBase(unittest.TestCase):
    """共用夹具：临时替身账路＋临时替身后端策略件。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="taskbook-openings-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ledger = self.tmp / "runs.ndjson"

    def write_backend_policy(self, kinds: list[str], *, spec_cmd: str = "true",
                             probe: list[str] | None = None) -> Path:
        """写一份替身后端策略件（红蓝策略件的同款形状：闭集＋每个 kind 的形状＋探活）。

        只声明后端面（探活 argv＋会话 argv）；其余段照真策略件补齐（红蓝装载器
        对 [diff]／[ledger]／[absence] 三段有闭集校验）。
        """
        lines = ["[backend]", "kinds = " + json.dumps(kinds), "",
                 "[backend.probe]",
                 f'  "{kinds[0]}" = ' + json.dumps(probe or ["/usr/bin/true"])
                 if kinds else ""]
        for kind in kinds:
            lines += ["", f"[backend.spec.{kind}]", f'cmd = "{spec_cmd}"',
                      'args = []', 'model_flag = ""']
        lines += ["", "[diff]",
                  'buckets = ["red_only", "blue_only", "same_divergent", "same_agree"]',
                  'item_patterns = ["x"]', "", "[ledger]", 'fields = ["a"]', "",
                  "[absence]", 'reasons = ["后端不在场"]']
        p = self.tmp / "backend-policy.toml"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return p


class DispatchBackendPolicyTest(OpeningsBase):
    """型一：dispatch 的替身后端注入（进程级）。"""

    def test_10_backend_kind_outside_closed_set_refuses(self):
        """后端型不在策略件闭集内 ⇒ 拒派（不静默降级回真后端）。"""
        pol = self.write_backend_policy(["stub-exec"])
        spec = self.tmp / "spec.md"
        spec.write_text(GOOD_SPEC, encoding="utf-8")
        res = _run("dispatch", str(spec), "--backend", "mcode-exec",
                   "--backend-policy", str(pol), "--repo", str(self.tmp))
        self.assertNotEqual(res["exit"], 0, "越闭集后端竟绿了")
        blob = res["stdout"] + res["stderr"]
        self.assertIn("越闭集", blob)

    def test_11_missing_backend_policy_refuses(self):
        """替身策略件缺件 ⇒ 拒派（不建场、不冒充）。"""
        spec = self.tmp / "spec.md"
        spec.write_text(GOOD_SPEC, encoding="utf-8")
        res = _run("dispatch", str(spec), "--backend", "stub-exec",
                   "--backend-policy", str(self.tmp / "not-there.toml"),
                   "--repo", str(self.tmp))
        self.assertNotEqual(res["exit"], 0, "缺策略件竟绿了")
        blob = res["stdout"] + res["stderr"]
        self.assertIn("策略件", blob)


class RunsLedgerFaceTest(OpeningsBase):
    """型二/三/四：可指定账路的运行账读写面。"""

    def test_20_runs_append_then_read_back(self):
        res = _run("runs-append", "--ledger", str(self.ledger),
                   "--row", json.dumps(_row(), ensure_ascii=False))
        self.assertEqual(res["exit"], 0, res["stdout"])
        detail = res["json"]["detail"]
        self.assertEqual(detail["run_id"], "r1")
        self.assertEqual(detail["event"], "dispatched")

        read = _run("runs", "--ledger", str(self.ledger))
        self.assertEqual(read["exit"], 0, read["stdout"])
        self.assertEqual(read["json"]["detail"]["rows"], 1)

    def test_21_runs_summary_reports_by_event_and_runs(self):
        _run("runs-append", "--ledger", str(self.ledger),
             "--row", json.dumps(_row("r1", "dispatched"), ensure_ascii=False))
        _run("runs-append", "--ledger", str(self.ledger),
             "--row", json.dumps(_row("r1", "collected"), ensure_ascii=False))
        res = _run("runs-summary", "--ledger", str(self.ledger))
        self.assertEqual(res["exit"], 0, res["stdout"])
        summary = res["json"]["detail"]["summary"]
        self.assertEqual(summary["rows"], 2)
        self.assertEqual(summary["by_event"]["dispatched"], 1)
        self.assertEqual(summary["by_event"]["collected"], 1)
        self.assertEqual(summary["runs"][0]["events"], ["dispatched", "collected"])

    def test_22_runs_append_rejects_field_outside_closed_set(self):
        bad = _row()
        del bad["backend"]
        res = _run("runs-append", "--ledger", str(self.ledger),
                   "--row", json.dumps(bad, ensure_ascii=False))
        self.assertNotEqual(res["exit"], 0, "字段闭集越型竟绿了")
        blob = res["stdout"] + res["stderr"]
        self.assertIn("闭集", blob)

    def test_23_runs_append_rejects_broken_json(self):
        res = _run("runs-append", "--ledger", str(self.ledger), "--row", "not-json")
        self.assertNotEqual(res["exit"], 0, "坏 JSON 竟绿了")
        blob = res["stdout"] + res["stderr"]
        self.assertIn("JSON", blob)

    def test_24_runs_reads_missing_ledger_as_empty(self):
        res = _run("runs", "--ledger", str(self.tmp / "nothing-here.ndjson"))
        self.assertEqual(res["exit"], 0, res["stdout"])
        self.assertEqual(res["json"]["detail"]["rows"], 0)

    def test_25_runs_summary_never_writes(self):
        before = sorted(p.name for p in self.tmp.iterdir())
        _run("runs-summary", "--ledger", str(self.tmp / "absent.ndjson"))
        after = sorted(p.name for p in self.tmp.iterdir())
        self.assertEqual(before, after, "只读面竟在盘上落了件")


if __name__ == "__main__":
    unittest.main()
