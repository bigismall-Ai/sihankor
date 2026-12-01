#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""上下文四臂实验正批执行器（真模型跑批 · OpenAI 兼容 /chat/completions）。

判据住 PREREG.md（rev2，2026-12-02，用户授权「同意，你来安排，子代理或者mcode cli以及siinfer」）；
本件只求值、零私设规则：
  * 臂面与预算照 `build_tasks.py`（A/B/C 背压从尾部整件 drop 并留痕；D 直塞无背压）
  * 判卷纯函数 judge_answer：非空／必引 need／零引诱饵／字数上限；臂盲（不读 selected_ids）
  * error_class 闭集：ok/timeout/transport/rate_limit/server_error/invalid_response/judge_error；
    环境错不计质量失败
  * 不自动重试、不补跑；输出存在拒覆盖；逐格写 progress.json（15 分钟心跳读数）
  * 启动即核 PIN（任务册 sha256 对 TASKS.sha256 第一行）与 D 跑前标定（D 每题 tokens>240）
  * --dry-run 零网络：装配＋D 负例＋判卷正反例全离线核

边界：本件不改产品码、不改产品法源、不写生产 bank；测试全离线（不读真实密钥、不联网）。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import os
import queue
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

RIG = Path(__file__).resolve().parent
sys.path.insert(0, str(RIG))

import build_tasks as bt  # noqa: E402

# ── 常数（口径住 PREREG.md rev2）──────────────────────────────────────────
ARM_BUDGET_TOKENS = bt.ARM_BUDGET_TOKENS       # 每格装配预算 240 tokens
CELL_TIMEOUT_S_DEFAULT = bt.CELL_BUDGET_S      # 单格墙钟上限 900 秒
TOTAL_BUDGET_S = 288000                        # 两阶段合计 320 格 × 900s（80h）
ERROR_CLASSES = ("ok", "timeout", "transport", "rate_limit",
                 "server_error", "invalid_response", "judge_error")
PORT_CHOICES = ("qwen", "qwen-small", "deepseek", "minimax", "custom")
WORD_LIMIT_RE = re.compile(r"答案不超过\s*(\d+)\s*字")

SYSTEM_PROMPT = (
    "你是上下文装配实验的答题器。只依据用户消息里给出的材料作答，"
    "逐条回指材料编号（形如 …#n1）；不得引用未给出的材料；"
    "用户消息里的约束必须遵守。"
)

# 逐格读数行字段（顺序即键序，PREREG §二之一＋工单钉死清单）
ROW_FIELDS = (
    "run_id", "arm", "task_id", "split", "port", "model",
    "selected_ids", "prompt_sha256", "budget", "tokens_est",
    "overflow", "truncation_traced", "trace_missing", "pointer_out",
    "answer", "cited_ids", "missing_ids", "forbidden_ids",
    "quality_pass", "usage", "wall_clock_s", "expand_count",
    "http_status", "error_class",
)


class CellError(Exception):
    """单格环境错（不重试、不补跑，落 error_class 后继续下一格）。"""

    def __init__(self, error_class: str, http_status=None, detail: str = ""):
        super().__init__(f"{error_class}: {detail}")
        self.error_class = error_class
        self.http_status = http_status
        self.detail = detail


# ── 任务册装载与 PIN 复核 ─────────────────────────────────────────────────
def load_taskbook(path) -> list[dict]:
    """读冻结任务册；缺 prev_context 等结构性字段即红（fail-closed）。"""
    book = Path(path)
    rows = []
    for idx, line in enumerate(book.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        t = json.loads(line)
        for field in ("task_id", "split", "prompt", "materials", "gold",
                      "early_constraints", "prev_context"):
            if field not in t:
                raise ValueError(f"任务册第 {idx + 1} 行缺字段 {field}")
        rows.append(t)
    if not rows:
        raise ValueError(f"任务册为空：{book}")
    return rows


def verify_pin(taskbook_path, pin_path) -> dict:
    """PIN 复核：任务册 sha256 必须＝TASKS.sha256 第一行（跑前前置，fail-closed）。"""
    book = Path(taskbook_path)
    pin = Path(pin_path)
    if not pin.exists():
        return {"ok": False, "reason": f"PIN 件不存在：{pin}"}
    first = pin.read_text(encoding="utf-8").splitlines()[0].strip()
    expected, _, name = first.partition("  ")
    if name.strip() != book.name:
        return {"ok": False, "reason": f"PIN 第一行对不上任务册名：{first!r}"}
    digest = hashlib.sha256(book.read_bytes()).hexdigest()
    if digest != expected.strip():
        return {"ok": False, "reason": f"任务册哈希漂移：现算 {digest} ≠ PIN {expected.strip()}"}
    return {"ok": True, "sha256": digest}


# ── 装配（臂面＋背压）─────────────────────────────────────────────────────
def user_prompt_for(task: dict, selected) -> str:
    """用户消息：静态上下文（四臂逐字相同）＋本臂材料块。"""
    static = bt.static_context_text(task)
    blocks = "\n".join(f"【{m['id']}】{m['text']}" for m in selected)
    return f"{static}\n材料：\n{blocks}"


def assemble(arm: str, task: dict, budget: int = ARM_BUDGET_TOKENS) -> dict:
    """装配单格暴露面。A/B/C 超预算从尾部整件 drop 并留痕；D 直塞不裁（负例）。"""
    selected = bt.select_arm_face(arm, task)
    backpressure = arm in bt.CANDIDATE_ARMS

    def _tokens(sel) -> int:
        return bt.est_tokens(user_prompt_for(task, sel))

    working = list(selected)
    overflow = _tokens(working) > budget
    dropped: list[str] = []
    if backpressure:
        while working and _tokens(working) > budget:
            dropped.append(working.pop()["id"])
    return {
        "user_prompt": user_prompt_for(task, working),
        "selected_ids": [m["id"] for m in working],
        "dropped_ids": dropped,
        "tokens_est": _tokens(working),
        "tokens_est_raw": _tokens(selected),
        "overflow": overflow,
        "budget": budget,
    }


# ── 判卷（纯函数 · 臂盲）─────────────────────────────────────────────────
def judge_answer(gold: dict, answer_text, early_constraints=None) -> dict:
    """判卷契约（PREREG §二之一）：只读 gold＋约束＋答案文本，不读任何臂面字段。

    真答案判过；缺任一 need 判不过；引诱饵判不过；空答案判不过；超「答案不超过 N 字」判不过。
    """
    answer = str(answer_text or "")
    required = list((gold or {}).get("required_material_ids") or [])
    forbidden_all = list((gold or {}).get("must_not_include_decoy_ids") or [])
    cited = [mid for mid in required + forbidden_all if mid and mid in answer]
    cited_required = [mid for mid in required if mid in answer]
    missing = [mid for mid in required if mid not in answer]
    forbidden = [mid for mid in forbidden_all if mid in answer]
    reasons = []
    if not answer.strip():
        reasons.append("empty_answer")
    if missing:
        reasons.append("missing_required")
    if forbidden:
        reasons.append("decoy_cited")
    for c in (early_constraints or []):
        m = WORD_LIMIT_RE.search(str(c))
        if m and len(answer) > int(m.group(1)):
            reasons.append(f"over_word_limit({m.group(1)})")
            break
    return {
        "quality_pass": not reasons,
        "cited_ids": cited_required,
        "missing_ids": missing,
        "forbidden_ids": forbidden,
        "reason": ";".join(reasons),
    }


# ── 模型调用（OpenAI 兼容；transport 可注入＝测试离线）──────────────────────
def build_payload(port: str, model: str, system_prompt: str, user_prompt: str) -> dict:
    """请求体。Qwen 附 chat_template_kwargs.enable_thinking=false；DeepSeek/custom 不附。"""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "max_tokens": 256 if port in ("qwen", "qwen-small") else (8192 if port == "minimax" else 4096),
        "temperature": 0,
    }
    if port in ("qwen", "qwen-small"):
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    return payload


def default_transport(url: str, payload_bytes: bytes, headers: dict, timeout: float):
    """默认 HTTP 传输（urllib）。返回 (status, body_bytes)；网络类异常折成 CellError。"""
    req = urllib.request.Request(url, data=payload_bytes, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read()
    except (socket.timeout, TimeoutError) as exc:
        raise CellError("timeout", None, str(exc)) from exc
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:
            body = b""
        return int(exc.code), body
    except urllib.error.URLError as exc:
        raise CellError("transport", None, str(exc)) from exc
    except OSError as exc:
        raise CellError("transport", None, str(exc)) from exc


def classify_http_status(status: int) -> str:
    if status == 429:
        return "rate_limit"
    if status >= 500:
        return "server_error"
    if status != 200:
        return "transport"          # 其余 4xx＝接线/鉴权类环境错
    return "ok"


def call_model(port: str, model: str, base_url: str, system_prompt: str,
               user_prompt: str, cell_timeout: float, api_key: str = None,
               transport=None) -> tuple[str, dict, int]:
    """调一次 /chat/completions（不重试）。返回 (content, usage, http_status)。"""
    url = base_url.rstrip("/") + "/chat/completions"
    payload = build_payload(port, model, system_prompt, user_prompt)
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    send = transport or default_transport
    try:
        status, body = send(url, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                            headers, cell_timeout)
    except CellError:
        raise
    except (socket.timeout, TimeoutError) as exc:
        raise CellError("timeout", None, str(exc)) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise CellError("transport", None, str(exc)) from exc
    ec = classify_http_status(status)
    if ec != "ok":
        raise CellError(ec, status, body[:200].decode("utf-8", "replace"))
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CellError("invalid_response", status, f"非 JSON 响应：{exc}") from exc
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise CellError("invalid_response", status, f"缺 choices[0].message.content：{exc}") from exc
    if not isinstance(content, str):
        raise CellError("invalid_response", status, "choices[0].message.content 非字符串")
    usage = data.get("usage")
    return content, usage, status


# ── 单格执行 ──────────────────────────────────────────────────────────────
def execute_cell(task: dict, arm: str, port: str, model: str, base_url: str,
                 cell_timeout: float = CELL_TIMEOUT_S_DEFAULT, api_key: str = None,
                 transport=None, run_id: str = None) -> dict:
    """跑一格：装配→调用→判卷→读数行。环境错落 error_class 后返回（不重试）。"""
    t0 = time.monotonic()
    asm = assemble(arm, task)
    row = {
        "run_id": run_id or f"{port}-{task['split']}-{arm}-{uuid.uuid4().hex[:8]}",
        "arm": arm,
        "task_id": task["task_id"],
        "split": task["split"],
        "port": port,
        "model": model,
        "selected_ids": asm["selected_ids"],
        "prompt_sha256": hashlib.sha256(asm["user_prompt"].encode("utf-8")).hexdigest(),
        "budget": asm["budget"],
        "tokens_est": asm["tokens_est"],
        "overflow": asm["overflow"],
        "truncation_traced": bool(asm["overflow"] and asm["dropped_ids"]),
        "trace_missing": bool(asm["overflow"] and arm == bt.ARM_D),
        "pointer_out": asm["dropped_ids"],
        "answer": None,
        "cited_ids": [],
        "missing_ids": [],
        "forbidden_ids": [],
        "quality_pass": False,
        "usage": None,
        "wall_clock_s": 0.0,
        "expand_count": 0,          # 本批恒 0（不外取，如实记）
        "http_status": None,
        "error_class": "ok",
    }
    try:
        content, usage, status = call_model(
            port, model, base_url, SYSTEM_PROMPT, asm["user_prompt"],
            cell_timeout=cell_timeout, api_key=api_key, transport=transport)
        row["answer"] = content
        row["usage"] = usage
        row["http_status"] = status
        verdict = judge_answer(task["gold"], content, task.get("early_constraints"))
        row["cited_ids"] = verdict["cited_ids"]
        row["missing_ids"] = verdict["missing_ids"]
        row["forbidden_ids"] = verdict["forbidden_ids"]
        row["quality_pass"] = verdict["quality_pass"]
    except CellError as exc:
        row["error_class"] = exc.error_class
        row["http_status"] = exc.http_status
    except Exception as exc:  # 判卷或装配意外＝judge_error（判卷器夹具红 ⇒ 停批，见 PREREG §五-9）
        row["error_class"] = "judge_error"
        row["answer"] = f"__judge_error__: {exc}"
    row["wall_clock_s"] = round(time.monotonic() - t0, 3)
    return {k: row[k] for k in ROW_FIELDS}


# ── 跑前标定（D 负例 · fail-closed）───────────────────────────────────────
def preflight_calibration(tasks, arms, budget: int = ARM_BUDGET_TOKENS) -> dict:
    """跑前冻结核：D 每题装配后必须超预算；候选臂 drop 后必须回预算内。"""
    d_over, cand_within, cand_dropped = 0, 0, 0
    bad = []
    cand_tasks = [t for t in tasks]
    for t in cand_tasks:
        asm_d = assemble(bt.ARM_D, t, budget=budget)
        if asm_d["overflow"]:
            d_over += 1
        else:
            bad.append(f"D 不溢出：{t['task_id']}")
        ok_arm = True
        for arm in [a for a in arms if a in bt.CANDIDATE_ARMS]:
            asm = assemble(arm, t, budget=budget)
            if asm["tokens_est"] <= budget:
                pass
            else:
                ok_arm = False
            if asm["dropped_ids"]:
                cand_dropped += 1
        if ok_arm:
            cand_within += 1
    n = len(tasks)
    return {
        "task_count": n,
        "cell_count": n * len(arms),
        "d_overflow_count": d_over,
        "d_overflow_all": bool(n and d_over == n),
        "candidates_within_budget_count": cand_within,
        "candidates_within_budget": cand_within == n,
        "candidates_dropped_cells": cand_dropped,
        "calibration_ok": bool(n and d_over == n and cand_within == n),
        "bad_cells": bad[:10],
    }


# ── 判卷器夹具（正反例 · --dry-run 必核）──────────────────────────────────
def judge_fixtures() -> dict:
    """五夹具：真答案判过／缺 need 判不过／引诱饵判不过／空答案判不过／超字数判不过。"""
    gold = {"required_material_ids": ["x#n1", "x#n2"],
            "must_not_include_decoy_ids": ["x#d1"]}
    short = "答案不超过 20 字"
    cases = {
        "valid_true": (judge_answer(gold, "结论：按【x#n1】与【x#n2】执行。", [short]),
                       True),
        "missing_need_false": (judge_answer(gold, "只看【x#n1】即可。", [short]), False),
        "decoy_false": (judge_answer(gold, "按【x#n1】【x#n2】与【x#d1】执行。", [short]),
                        False),
        "empty_false": (judge_answer(gold, "   ", [short]), False),
        "over_limit_false": (judge_answer(gold, "结论在前：依据【x#n1】与【x#n2】两件材料逐条回指并给出执行序。", [short]),
                             False),
    }
    out = {}
    for name, (verdict, want) in cases.items():
        out[name] = {"got": bool(verdict["quality_pass"]), "want": want,
                     "pass": bool(verdict["quality_pass"]) == want}
    out["all_pass"] = all(v["pass"] for k, v in out.items() if isinstance(v, dict) and "pass" in v)
    return out


# ── 批执行器 ──────────────────────────────────────────────────────────────
def _utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class Runner:
    """单端口×单切分×臂子集的批执行。不重试、不补跑；逐格写行与 progress.json。"""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.out_path = Path(cfg["out"])
        self.out_dir = self.out_path.parent
        self.progress_path = self.out_dir / f"progress-{cfg['port']}-{cfg['split']}.json"
        self.done_marker = self.out_dir / f"RUN-DONE-{cfg['port']}-{cfg['split']}.txt"
        self._lock = threading.Lock()
        self.rows_done = 0
        self.wall_sum = 0.0
        self.env_errors: dict[str, int] = {}

    def _write_progress(self, total: int, status: str = "running"):
        payload = {
            "done": self.rows_done,
            "total": total,
            "last_ts": _utcnow(),
            "pid": os.getpid(),
            "port": self.cfg["port"],
            "split": self.cfg["split"],
            "status": status,
            "wall_clock_s_sum": round(self.wall_sum, 3),
            "env_errors": dict(self.env_errors),
        }
        tmp = self.progress_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                       encoding="utf-8")
        tmp.replace(self.progress_path)

    def _record(self, fh, row: dict, total: int):
        with self._lock:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            self.rows_done += 1
            self.wall_sum += float(row.get("wall_clock_s", 0.0))
            ec = row.get("error_class") or "ok"
            if ec != "ok":
                self.env_errors[ec] = self.env_errors.get(ec, 0) + 1
            status = "running"
            if self.wall_sum > self.cfg["stage_budget_s"]:
                status = "budget_exhausted"
            self._write_progress(total, status=status)

    def run(self, tasks, arms) -> dict:
        cfg = self.cfg
        cells = [(t, arm) for arm in arms for t in tasks]
        total = len(cells)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._write_progress(total, status="running")
        stop = threading.Event()
        workers = int(cfg["workers"])
        with open(self.out_path, "a", encoding="utf-8") as fh:
            pending: queue.Queue = queue.Queue()
            for cell in cells:
                pending.put(cell)
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                in_flight = {}

                def _submit():
                    while not pending.empty() and len(in_flight) < workers and not stop.is_set():
                        task, arm = pending.get_nowait()
                        fut = pool.submit(
                            execute_cell, task, arm, cfg["port"], cfg["model"],
                            cfg["base_url"], cfg["cell_timeout"], cfg["api_key"])
                        in_flight[fut] = (task, arm)

                _submit()
                while in_flight:
                    done, _ = concurrent.futures.wait(
                        in_flight, return_when=concurrent.futures.FIRST_COMPLETED)
                    for fut in done:
                        task, arm = in_flight.pop(fut)
                        row = fut.result()
                        self._record(fh, row, total)
                        if self.wall_sum > self.cfg["stage_budget_s"]:
                            stop.set()      # 超预算：停，不补跑（PREREG §五-2）
                    _submit()
        summary = {
            "cells_total": total,
            "cells_done": self.rows_done,
            "wall_clock_s_sum": round(self.wall_sum, 3),
            "env_errors": dict(self.env_errors),
            "status": "budget_exhausted" if stop.is_set() else "done",
        }
        marker = {"marker": "C4-RUN-DONE", "port": cfg["port"], "split": cfg["split"],
                  **summary, "last_ts": _utcnow()}
        self.done_marker.write_text(json.dumps(marker, ensure_ascii=False, sort_keys=True) + "\n",
                                    encoding="utf-8")
        self._write_progress(total, status=summary["status"])
        return summary


# ── dry-run（零网络）──────────────────────────────────────────────────────
def dry_run(cfg: dict, tasks) -> dict:
    """零网络自检：PIN／装配／D 负例跑前标定／判卷正反例／Qwen 载荷开关。不写输出件。"""
    pin = verify_pin(cfg["taskbook"], cfg["pin"])
    calib = preflight_calibration(tasks, cfg["arms"], budget=ARM_BUDGET_TOKENS)
    fixtures = judge_fixtures()
    sample = next((t for t in tasks if t["split"] == cfg["split"]), None)
    qwen_payload_ok = ("chat_template_kwargs" in build_payload(
        "qwen", "m", "s", "u")
        and build_payload("qwen", "m", "s", "u")["chat_template_kwargs"] == {"enable_thinking": False}
        and "chat_template_kwargs" not in build_payload("deepseek", "m", "s", "u"))
    readout = {
        "dry_run": True,
        "no_network": True,
        "port": cfg["port"],
        "split": cfg["split"],
        "arms": list(cfg["arms"]),
        "task_count": len(tasks),
        "cell_count": calib["cell_count"],
        "pin_ok": pin["ok"],
        "pin_reason": pin.get("reason", ""),
        "calibration": calib,
        "judge_fixtures": fixtures,
        "qwen_payload_ok": qwen_payload_ok,
        "cell_timeout_s": cfg["cell_timeout"],
        "stage_budget_s": cfg["stage_budget_s"],
        "total_budget_s": TOTAL_BUDGET_S,
        "ok": bool(pin["ok"] and calib["calibration_ok"] and fixtures["all_pass"]
                   and qwen_payload_ok),
        "note": "零网络自检；不发真实请求、不写输出件。",
    }
    return readout


# ── CLI ───────────────────────────────────────────────────────────────────
def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="上下文四臂：真模型执行器（OpenAI 兼容）")
    ap.add_argument("--port", required=True, choices=PORT_CHOICES,
                    help="端口类别：qwen（附 enable_thinking=false）／deepseek（只取 message.content）／custom")
    ap.add_argument("--base-url", required=True,
                    help="OpenAI 兼容根（如 http://siinfer-si:8220/v1）")
    ap.add_argument("--model", required=True, help="模型名（服务端 model 字段）")
    ap.add_argument("--api-key-env", default=None,
                    help="鉴权环境变量名（可空；给出而环境变量缺失即拒跑）")
    ap.add_argument("--split", required=True, choices=("calib", "holdout"),
                    help="只跑该半集（calib=烟雾/校准，holdout=正批）")
    ap.add_argument("--arms", default="A,B,C,D",
                    help="臂子集（逗号分隔，A/B/C/D 的子集）")
    ap.add_argument("--out", required=True, help="逐格读数 JSONL 输出路径（存在即拒覆盖）")
    ap.add_argument("--workers", type=int, default=1, choices=(1, 2),
                    help="并发格数上限（本机并发纪律：≤2）")
    ap.add_argument("--cell-timeout", type=float, default=CELL_TIMEOUT_S_DEFAULT,
                    help=f"单格墙钟上限秒（默认 {CELL_TIMEOUT_S_DEFAULT}）")
    ap.add_argument("--taskbook", default=str(RIG / "TASKS.jsonl"))
    ap.add_argument("--pin", default=str(RIG / "TASKS.sha256"))
    ap.add_argument("--dry-run", action="store_true",
                    help="零网络自检：PIN＋装配＋D 负例＋判卷正反例；不写输出件")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    arms = tuple(a.strip().upper() for a in str(args.arms).split(",") if a.strip())
    if not arms or any(a not in bt.ALL_ARMS for a in arms):
        print(f"--arms 必须是 A/B/C/D 的子集，收到：{args.arms}", file=sys.stderr)
        return 2
    api_key = None
    if args.api_key_env:
        api_key = os.environ.get(args.api_key_env)
        if not api_key:
            print(f"环境变量 {args.api_key_env} 未设或为空：拒跑（不读真实密钥入码）。",
                  file=sys.stderr)
            return 2
    pin_check = verify_pin(args.taskbook, args.pin)
    if not pin_check["ok"]:
        print(f"PIN 复核红：{pin_check['reason']}", file=sys.stderr)
        return 2
    tasks = load_taskbook(args.taskbook)
    tasks = [t for t in tasks if t["split"] == args.split]
    if not tasks:
        print(f"任务册中没有 split={args.split} 的题。", file=sys.stderr)
        return 2
    cfg = {
        "port": args.port, "base_url": args.base_url, "model": args.model,
        "api_key": api_key, "split": args.split, "arms": arms,
        "out": args.out, "workers": args.workers,
        "cell_timeout": args.cell_timeout,
        "taskbook": args.taskbook, "pin": args.pin,
        "stage_budget_s": len(tasks) * len(arms) * args.cell_timeout,
    }

    if args.dry_run:
        readout = dry_run(cfg, tasks)
        print(json.dumps(readout, ensure_ascii=False, sort_keys=True, indent=2))
        return 0 if readout["ok"] else 2

    out_path = Path(args.out)
    if out_path.exists():
        print(f"输出已存在，拒覆盖（不补跑）：{out_path}", file=sys.stderr)
        return 2
    calib = preflight_calibration(tasks, arms, budget=ARM_BUDGET_TOKENS)
    if not calib["calibration_ok"]:
        print(f"跑前标定红（不开跑）：{calib['bad_cells']}", file=sys.stderr)
        return 2
    runner = Runner(cfg)
    summary = runner.run(tasks, arms)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
