"""判据注册表（批 22）——「哪类任务用哪套判据」的接缝。

此前验收判据硬编码在 `engine._on_final`（只认 `tests_pass`）。本批把判据做成
可注册函数：任务类别（`agents/tasks.toml`）挂一个判据名，引擎按名字查表调用，
未知名字失败关闭（`PolicyError`）。判据只求值，不落账、不发事件——出证据与记门
仍由引擎／网关做（EVI 规矩不变）。

统一签名（批 22 冻结）：

    fn(session_work: Path, agent: dict, step: dict, run_tests_fn) -> dict
        {"verdict": "pass" | "fail" | "unknown", "detail": {...}}

`run_tests_fn(selector=None)` 由引擎注入（跑会话工作区里的测试，返回
`devices.run_tests` 的结果表）。`step` 是计划里的步骤表；引擎会临时附一个
`_gate_ctx`（**不入账**）：

    {"verdict": 本回合模型自报判定或 None, "history": 本步工具历史,
     "selector": 本单测试节点选择器, "command": 任务定义里的命令}
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .policy import PolicyError

COMMAND_TIMEOUT = 180   # 与 devices.run_tests 同口径，别让一条命令挂死整单


def _ctx(step: dict) -> dict:
    ctx = (step or {}).get("_gate_ctx")
    return dict(ctx) if isinstance(ctx, dict) else {}


def _summarize(text: str, *, lines: int = 8, line_limit: int = 200,
               total_limit: int = 1200) -> list[str]:
    tail = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()][-lines:]
    out = [ln if len(ln) <= line_limit else ln[: line_limit - 1] + "…" for ln in tail]
    while out and sum(len(x) + 1 for x in out) > total_limit:
        out.pop(0)
    return out


def gate_tests_pass(session_work, agent, step, run_tests_fn) -> dict:
    """旧判据（行为逐字节不变）：模型自报 → report_verdict → 最后一次 run_tests。

    判据本身不再跑测试：验收员的 run_tests 结果已经在 `history` 里，重复跑会多一次
    副作用（时间、外部服务），也会让旧账本的证据面漂移。
    """
    ctx = _ctx(step)
    history = list(ctx.get("history") or [])
    verdict = ctx.get("verdict")
    if verdict is None:
        reports = [h for h in history if h.get("tool") == "report_verdict"]
        if reports:
            verdict = (reports[-1].get("result") or {}).get("verdict")
    if verdict is None:
        runs = [h for h in history if h.get("tool") == "run_tests"]
        if runs:
            verdict = "pass" if (runs[-1].get("result") or {}).get("passed") else "fail"
    return {"verdict": verdict or "unknown", "detail": {}}


def gate_nodes_pass(session_work, agent, step, run_tests_fn) -> dict:
    """按测试节点判卷：SIH_TEST_SELECTOR > 计划 test_selector > 整项目（旧行为）。

    选择器是一串空格分隔的 pytest 节点（批 19 口径）。`run_tests` 的返回码 0 即
    「选中的节点全过」，非 0 即「至少一个没过／收集失败」。
    """
    ctx = _ctx(step)
    selector = (os.environ.get("SIH_TEST_SELECTOR", "").strip()
                or str(ctx.get("selector") or "").strip())
    detail: dict = {"selector": selector}
    try:
        result = run_tests_fn(selector=selector or None)
    except Exception as exc:  # noqa: BLE001 —— 跑不起来＝判不了，不冒充 pass
        detail["error"] = str(exc)[:300]
        return {"verdict": "unknown", "detail": detail}
    detail["returncode"] = int(result.get("returncode", -1))
    detail["summary"] = _summarize("\n".join(result.get("summary") or []))
    return {"verdict": "pass" if result.get("passed") else "fail", "detail": detail}


def gate_command(session_work, agent, step, run_tests_fn) -> dict:
    """跑任务定义里的 `command`（会话工作区里、经 shell）：退出码 0 即 pass。

    输出摘要必须进证据（`detail.summary`），否则「过了／没过」只是一句话。
    """
    ctx = _ctx(step)
    command = str(ctx.get("command") or "").strip()
    detail: dict = {"command": command}
    if not command:
        detail["error"] = "任务定义没有 command"
        return {"verdict": "unknown", "detail": detail}
    try:
        proc = subprocess.run(command, shell=True, cwd=str(Path(session_work)),
                              capture_output=True, text=True, timeout=COMMAND_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        detail["error"] = str(exc)[:300]
        return {"verdict": "unknown", "detail": detail}
    raw = (proc.stdout or "") + (proc.stderr or "")
    detail["returncode"] = int(proc.returncode)
    detail["summary"] = _summarize(raw)
    return {"verdict": "pass" if proc.returncode == 0 else "fail", "detail": detail}


#: 判据名 → 函数。新增判据只在这里登记；名字进任务定义即被校验。
GATES = {
    "tests_pass": gate_tests_pass,
    "nodes_pass": gate_nodes_pass,
    "command": gate_command,
}


def gate_names() -> tuple[str, ...]:
    return tuple(GATES)


def evaluate(name: str, session_work, agent, step, run_tests_fn) -> dict:
    """按名字调判据。未知名字／越界判定一律失败关闭（`PolicyError`）。"""
    fn = GATES.get(str(name or ""))
    if fn is None:
        raise PolicyError(f"未知判据：{name!r}（在册：{'、'.join(gate_names())}）")
    outcome = fn(session_work, agent, step, run_tests_fn) or {}
    verdict = str(outcome.get("verdict") or "unknown")
    if verdict not in ("pass", "fail", "unknown"):
        raise PolicyError(f"判据 {name} 返回越界判定：{verdict!r}")
    return {"verdict": verdict, "detail": dict(outcome.get("detail") or {})}
