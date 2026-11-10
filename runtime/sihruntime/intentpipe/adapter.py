"""外部命令适配：把意图管线当子进程用，零 import 对方代码。

**兼容／回退面**（M1 起）：默认链路走本仓本地 `pipeline`，不 import 本件；只有
显式设了 `SIH_INTENTPIPE_CMD` 才走这里（旧外部上游／应急回退）。因此本件是全包
唯一允许 import `subprocess` 的模块——M4 的静态扫描把这一点钉成硬例（见
`runtime/tests/test_intent_m4_independence.py`）。

往返协议（本件与上游的唯一接口，一行 JSON 进、一行 JSON 出）：

    stdin   {"mode": "decompose"|"validate", "payload": {...}}
    stdout  {"ok": true, "mode": ..., "tree": ..., "readings": {...},
             "rejected": [], "errors": [], "pipeline_sha": "..."}

命令形由 `SIH_INTENTPIPE_CMD` 给出（shlex 拆词，不经 shell）；超时取
`SIH_INTENTPIPE_TIMEOUT`（秒）。未配置即 `upstream_unavailable`——不静默、不假装
「没有意图」，否则下游会把「没接上」当成「没有树」继续跑。

所有失败都按契约转成闭集输出：超时／非零／坏 JSON／输出形状不对，一个都不例外。
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import time

from ..canon import sha16
from .contract import (ContractError, check_input, failure,
                       normalize_output)

CMD_ENV = "SIH_INTENTPIPE_CMD"
TIMEOUT_ENV = "SIH_INTENTPIPE_TIMEOUT"
DEFAULT_TIMEOUT_S = 60.0


def _resolve_cmd(cmd_env) -> str:
    cmd = cmd_env if cmd_env is not None else os.environ.get(CMD_ENV, "")
    return cmd.strip() if isinstance(cmd, str) else ""


def _timeout(explicit, options: dict) -> float:
    if explicit is not None:
        return float(explicit)
    raw = os.environ.get(TIMEOUT_ENV, "").strip()
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    opt = options.get("timeout_s")
    if isinstance(opt, (int, float)) and not isinstance(opt, bool) and opt > 0:
        return float(opt)
    return DEFAULT_TIMEOUT_S


def _parse_stdout(stdout: str):
    """先整段解析，再退到末个非空行（工具惯例：单行 JSON 收尾）。"""
    text = (stdout or "").strip()
    if not text:
        raise ValueError("stdout 为空")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line:
            continue
        return json.loads(line)
    raise ValueError("stdout 无 JSON 行")


def _tail(text: str, limit: int = 400) -> str:
    text = (text or "").strip().replace("\n", " ⏎ ")
    return text if len(text) <= limit else "…" + text[-limit:]


def run(mode, payload, cmd_env=None, *, timeout=None,
        budget=None) -> dict:
    """跑一次上游；返回契约输出（永不抛业务异常）。"""
    started = time.monotonic()

    def elapsed_ms() -> int:
        return int(round((time.monotonic() - started) * 1000))

    try:
        payload = check_input(mode, payload)
    except ContractError as exc:
        return failure(exc.reason, exc.detail, mode,
                       readings={"elapsed_ms": elapsed_ms()})

    options = payload.get("options") or {}
    cmd = _resolve_cmd(cmd_env)
    if not cmd:
        return failure("upstream_unavailable",
                       f"未配置 {CMD_ENV}（上游命令缺失，不静默跳过）", mode,
                       readings={"elapsed_ms": elapsed_ms(), "cmd_sha16": ""})

    try:
        argv = shlex.split(cmd)
    except ValueError as exc:
        return failure("upstream_unavailable", f"命令无法拆词: {exc}", mode,
                       readings={"elapsed_ms": elapsed_ms(), "cmd_sha16": ""})
    if not argv:
        return failure("upstream_unavailable", f"{CMD_ENV} 为空命令", mode,
                       readings={"elapsed_ms": elapsed_ms(), "cmd_sha16": ""})

    cmd_sha = sha16(" ".join(argv))
    body = json.dumps({"mode": mode, "payload": payload},
                      ensure_ascii=False, sort_keys=True)
    limit = _timeout(timeout, options)

    try:
        proc = subprocess.run(
            argv, input=body, capture_output=True, text=True,
            timeout=limit, cwd=os.getcwd(), env=dict(os.environ))
    except subprocess.TimeoutExpired:
        return failure("upstream_unavailable",
                       f"上游超时（>{limit:g}s）", mode,
                       readings={"elapsed_ms": elapsed_ms(),
                                 "cmd_sha16": cmd_sha, "timeout_s": limit})
    except (OSError, subprocess.SubprocessError) as exc:
        return failure("upstream_unavailable", f"上游起不来: {exc}", mode,
                       readings={"elapsed_ms": elapsed_ms(),
                                 "cmd_sha16": cmd_sha})

    readings = {"elapsed_ms": elapsed_ms(), "cmd_sha16": cmd_sha,
                "exit_code": proc.returncode}
    if proc.returncode != 0:
        return failure("upstream_unavailable",
                       f"上游非零退出（{proc.returncode}）: {_tail(proc.stderr)}",
                       mode, readings=readings)

    try:
        raw = _parse_stdout(proc.stdout)
    except (ValueError, json.JSONDecodeError) as exc:
        return failure("upstream_unavailable",
                       f"上游输出不是 JSON: {exc}（原文前 200 字："
                       f"{_tail(proc.stdout, 200)}）", mode, readings=readings)

    out = normalize_output(raw, mode, budget)
    # 耗时与指纹由本侧记账（上游自报的不覆盖本侧实测）。
    merged = dict(out.get("readings") or {})
    merged["elapsed_ms"] = readings["elapsed_ms"]
    merged["cmd_sha16"] = cmd_sha
    merged["exit_code"] = proc.returncode
    out["readings"] = merged
    if not out.get("pipeline_sha"):
        out["pipeline_sha"] = ""
    return out
