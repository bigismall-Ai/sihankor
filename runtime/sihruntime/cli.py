"""命令行入口：sih。

  sih run --task "修个 bug" [--source 仓] [--arm B|C|D] [--ctx]
  sih sessions / status / forms / approve / replay / replay-check / rollback / view

末行固定输出单行 JSON：{"tool":"sih","status":...,"detail":...,"forms_pending":[...]}
退出码：0＝ok/awaiting/completed；1＝红；2＝用法错或运行时异常。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import sys
from pathlib import Path

from .canon import canonical_json
from . import context as ctxmod
from .engine import RUNTIME, Engine, EngineError, fold, spend_total
from .policy import PolicyError


def _emit(status: str, detail: dict, forms: list[str] | None = None) -> None:
    print(json.dumps({"tool": "sih", "status": status, "detail": detail,
                      "forms_pending": forms or []}, ensure_ascii=False))


def _engine(args) -> Engine:
    options = {}
    if os.environ.get("SIH_BASE_URL"):
        options["openai-compatible"] = {
            "base_url": os.environ["SIH_BASE_URL"],
            "api_key": os.environ.get("SIH_API_KEY", ""),
        }
    return Engine(Path(args.root),
                  agents_path=Path(args.agents) if args.agents else None,
                  plans_path=Path(args.plans) if args.plans else None,
                  provider_options=options,
                  provider_override=os.environ.get("SIH_PROVIDER", ""),
                  tasks_path=Path(args.tasks) if getattr(args, "tasks", None) else None,
                  task_class=(getattr(args, "task_class", "") or
                              os.environ.get("SIH_TASK", "")))


def _git_info(work: Path) -> dict:
    def run(*cmd: str) -> str:
        proc = subprocess.run(["git", "-C", str(work), *cmd], capture_output=True, text=True)
        return proc.stdout.strip() if proc.returncode == 0 else ""
    return {
        "git_head": run("rev-parse", "--short", "HEAD"),
        "git_branch": run("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(run("status", "--porcelain")),
    }


def _short(value, limit: int = 90) -> str:
    text = value if isinstance(value, str) else canonical_json(value)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _session_summary(eng: Engine, sid: str) -> dict:
    st = eng.state(sid)
    s = eng.session(sid)
    steps = eng.plans[st["plan"]]["steps"]
    marks = []
    paused_marked = False
    for step in steps:
        if step["id"] in st["done_steps"]:
            marks.append(f"{step['id']}✓")
        elif st["pending"] and not paused_marked:
            marks.append(f"{step['id']}⏸")
            paused_marked = True
        else:
            marks.append(f"{step['id']}·")
    tokens = spend_total(s)
    calls = sum(1 for ev in s.ledger.events if ev["type"] == "tool.invoked")
    git = _git_info(s.work)
    return {
        "session": sid,
        "task": st["task"],
        "arm": st["arm"],
        "state": st["done"] or ("awaiting_approval" if st["pending"] else "running"),
        "steps": " ".join(marks),
        "tool_calls": calls,
        "tokens": tokens,
        "events": len(s.ledger.events),
        "head": s.ledger.head,
        "base_commit": st["base_commit"],
        "branch": st["branch"],
        "pending": (st["pending"] or {}).get("approval_id"),
        "task_class": st.get("task_class", ""),
        "gate": st.get("gate_name", ""),
        **git,
    }


def _print_summary(eng: Engine, sid: str) -> None:
    s = _session_summary(eng, sid)
    print(f"会话 {s['session']}  ｜  臂 {s['arm']}  ｜  {s['task']}")
    print(f"状态：{s['state']}   步骤：{s['steps']}")
    git = f"分支 {s['git_branch'] or '—'} @ {s['git_head'] or '—'}"
    if s["dirty"]:
        git += "（有未提交改动）"
    print(f"{git}  ｜  工具调用 {s['tool_calls']} 次 ｜ tokens {s['tokens']} ｜ 账本 {s['events']} 事件")
    if s["pending"]:
        print(f"待你签字：{s['pending']}（跑 sih forms 看详情）")


def cmd_run(args) -> int:
    eng = _engine(args)
    if args.session:
        sid = args.session
        eng.advance(sid, max_steps=args.max_steps)
    else:
        if not args.task:
            print("用法：sih run --task \"要干的活\" [--source 仓] [--arm B|C|D]", file=sys.stderr)
            return 2
        if args.arm == "A":
            print("A 臂不经过运行时：请用 experiments/exp-runtime-ab/run_arm.py --arm A", file=sys.stderr)
            return 2
        sid = eng.create(args.task, plan_id=os.environ.get("SIH_PLAN") or None,
                         source=Path(args.source) if args.source else None,
                         arm=args.arm, ctx=bool(getattr(args, "ctx", False)),
                         max_steps=args.max_steps)
    summary = _session_summary(eng, sid)
    _print_summary(eng, sid)
    forms = [summary["pending"]] if summary["pending"] else []
    _emit(summary["state"], summary, forms)
    return 0 if summary["state"] in ("completed", "awaiting_approval") else 1


def cmd_sessions(args) -> int:
    eng = _engine(args)
    rows = eng.sessions()
    for row in rows:
        state = row["done"] or (f"待批 {row['pending']}" if row["pending"] else "进行中")
        extra = f"  类别 {row['task_class']}｜判据 {row['gate']}" if row.get("task_class") else ""
        print(f"{row['id']}  臂 {row.get('arm', '?')}  {state}  {row['task']}{extra}")
    _emit("ok", {"sessions": rows})
    return 0


def cmd_status(args) -> int:
    eng = _engine(args)
    sid = args.session or _latest_session(eng)
    if not sid:
        print("没有会话", file=sys.stderr)
        return 2
    st = eng.state(sid)
    if not args.json:
        _print_summary(eng, sid)
        if st.get("task_class") or st.get("gate_name"):
            print(f"任务类别 {st.get('task_class') or '—'}：判据 {st.get('gate_name') or '—'}")
        if st["gate"]:
            print(f"验收门 {st['gate']['gate']}：{st['gate']['verdict']}")
        for ev in st["evidence"]:
            print(f"证据 {ev['id']}  {ev['claim']}={ev['verdict']}  出证人 {ev['producer']}  被验 {ev['subject']}")
    _emit("ok", _session_summary(eng, sid),
          [st["pending"]["approval_id"]] if st["pending"] else [])
    return 0


def cmd_forms(args) -> int:
    eng = _engine(args)
    forms = []
    for row in eng.sessions():
        if not row["pending"]:
            continue
        s = eng.session(row["id"])
        st = fold(s)
        req = st["pending"]
        proposal = st["proposals"][-1] if st["proposals"] else None
        forms.append(req["approval_id"])
        print(f"待批 {req['approval_id']}  会话 {row['id']}  臂 {st['arm']}  动作 {req['tool']}")
        inner = req.get("args", {})
        if inner.get("message"):
            print(f"   提交说明：{inner['message']}")
        if inner.get("tree"):
            print(f"   树哈希：{inner['tree']}")
        if proposal:
            try:
                diff = s.artifacts.get(proposal["artifact"]).get("diff", "")
            except Exception:
                diff = ""
            for line in diff.strip().splitlines()[:14]:
                print("   " + line)
        for ev in st["evidence"]:
            print(f"   验收：{ev['claim']}={ev['verdict']}（出证人 {ev['producer']}）")
        print(f"   签字：sih approve {req['approval_id']} --by 你的名字 --reason \"理由\"")
    if not forms:
        print("没有待批事项。")
    _emit("ok" if not forms else "awaiting", {"pending": forms}, forms)
    return 0


def cmd_approve(args) -> int:
    eng = _engine(args)
    sid = args.session
    if not sid:
        for row in eng.sessions():
            if row["pending"] == args.approval_id:
                sid = row["id"]
                break
    if not sid:
        print(f"找不到待批事项：{args.approval_id}", file=sys.stderr)
        return 2
    try:
        eng.approve(sid, args.approval_id, args.by, args.reason, resume=not args.no_run)
    except Exception as exc:  # noqa: BLE001
        print(f"批不了：{exc}", file=sys.stderr)
        return 1
    summary = _session_summary(eng, sid)
    _print_summary(eng, sid)
    forms = [summary["pending"]] if summary["pending"] else []
    _emit(summary["state"], summary, forms)
    return 0 if summary["state"] in ("completed", "awaiting_approval") else 1


def cmd_replay(args) -> int:
    eng = _engine(args)
    result = eng.replay(args.session)
    print(f"重放 {args.session}：{'绿' if result['ok'] else '红'}  "
          f"{result['events']} 事件  头 {result['head']}")
    if result.get("ctx_note"):
        print(f"  上下文面：{result['ctx_note']}")
    for idx in result.get("answers_without_ref") or []:
        print(f"  旧账回答 #{idx} 无 response_ref（批 4A 之前只记 16 位；不追）")
    for problem in result["problems"]:
        print("  - " + problem)
    _emit("ok" if result["ok"] else "red", result)
    if args.check and not result["ok"]:
        return 1
    return 0


def cmd_replay_check(args) -> int:
    """批 3：重放比对（请求可复现性，不是模型输出复现）。"""
    if args.turn is not None and args.turn < 0:
        print("用法：sih replay-check <会话> [--turn N]（N 须 ≥0）", file=sys.stderr)
        return 2
    eng = _engine(args)
    s = eng.session(args.session)
    report = ctxmod.replay_check(s, turn=args.turn)
    head = f"重放比对 {args.session}"
    if args.turn is not None:
        head += f"  t{args.turn}"
    print(f"{head}：{'绿' if report['ok'] else '红'}")
    if report.get("applicable") is False:
        print("  装配面：不适用（本单未启用上下文）")
    else:
        print("  比对层：产物层＝装配产物（ctx blob：sections／dropped／tokens／kinds_version）；"
              "账上 payload_hash 记的是外层请求层（request＋ctx_version＋ctx_ref），"
              "本命令取原文重算，并把请求里的 ctx_ref 绑回重跑产物。")
    for rec in report["turns"]:
        if "ctx_ref_rerun" in rec:
            print(f"  轮 t{rec['turn']} {rec['actor']}  产物 {rec['ctx_ref_rerun']}"
                  f" ｜ ctx_version {rec['ctx_version_rerun']}"
                  f" ｜ plan_hash {rec.get('plan_hash_actual', '—')[:16]}…"
                  f" ｜ 请求层绑回产物：{'是' if rec.get('payload_bound_to_rerun') else '否'}")
        else:
            print(f"  轮 t{rec['turn']} {rec['actor']}  plan_ref {rec['plan_ref'] or '缺'}")
    for problem in report["problems"]:
        print("  - " + problem)
    print(f"  边界：{report['boundary']}")
    print(f"  回答面：核 {report['answers_checked']} 条回答记录自洽；{report['answer_note']}")
    _emit("ok" if report["ok"] else "red", report)
    return 0 if report["ok"] else 1


def cmd_rollback(args) -> int:
    eng = _engine(args)
    st = eng.rollback(args.session)
    s = _session_summary(eng, args.session)
    print(f"已回滚 {args.session} 到起点 {st['base_commit']}；当前 HEAD {s['git_head']}")
    _emit("ok", {"session": args.session, "base_commit": st["base_commit"],
                 "git_head": s["git_head"]})
    return 0


def cmd_view(args) -> int:
    eng = _engine(args)
    s = eng.session(args.session)
    for ev in s.ledger.events:
        kind = ev["type"]
        payload = ev["payload"]
        actor = payload.get("actor") or payload.get("agent") or payload.get("producer") or ""
        detail = {k: v for k, v in payload.items()
                  if k not in ("actor", "agent", "producer", "args", "new_content")}
        print(f"#{ev['t']:>3} {kind:<20} {actor:<10} {_short(detail)}")
    _emit("ok", {"session": args.session, "events": len(s.ledger.events)})
    return 0


def _latest_session(eng: Engine) -> str | None:
    rows = eng.sessions()
    return rows[-1]["id"] if rows else None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sih", description="多代理改代码最小切片")
    parser.add_argument("--root", default=str(RUNTIME), help="运行根目录（默认 runtime/）")
    parser.add_argument("--agents", help="代理工牌文件（默认 runtime/agents/agents.toml）")
    parser.add_argument("--plans", help="计划文件（默认 runtime/agents/plan.toml）")
    parser.add_argument("--tasks", help="任务类别表（默认与计划件同目录的 tasks.toml）")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="新建或续跑一个会话")
    p.add_argument("--task", help="要干的活")
    p.add_argument("--source", help="源头 git 仓（默认 .playground/repo）")
    p.add_argument("--arm", default="D", choices=["B", "C", "D"], help="治理臂")
    p.add_argument("--ctx", action="store_true", help="开上下文管理（ctx@2；不开也落 ctx_schema=none）")
    p.add_argument("--task-class", default="",
                   help="任务类别（agents/tasks.toml）；不指定＝旧行为。也可用环境变量 SIH_TASK")
    p.add_argument("--max-steps", type=int, default=40,
                   help="本轮最多推进几步（默认 40＝推到底）；批 19 干跑预检用 1（只跑 preflight，不调模型）")
    p.add_argument("--session")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("sessions", help="列会话")
    p.set_defaults(func=cmd_sessions)

    p = sub.add_parser("status", help="看状态")
    p.add_argument("--session")
    p.add_argument("--json", action="store_true", help="只出末行 JSON")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("forms", help="列待批事项")
    p.set_defaults(func=cmd_forms)

    p = sub.add_parser("approve", help="人签一个待批事项")
    p.add_argument("approval_id")
    p.add_argument("--by", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--session")
    p.add_argument("--no-run", action="store_true", help="只签字，不续跑")
    p.set_defaults(func=cmd_approve)

    p = sub.add_parser("replay", help="重放体检")
    p.add_argument("session")
    p.add_argument("--check", action="store_true", help="不一致时退出码 1")
    p.set_defaults(func=cmd_replay)

    p = sub.add_parser("replay-check", help="重放比对（请求可复现性，不证模型输出）")
    p.add_argument("session")
    p.add_argument("--turn", type=int, default=None, help="只查这一轮（默认全查）")
    p.set_defaults(func=cmd_replay_check)

    p = sub.add_parser("rollback", help="回滚到会话起点")
    p.add_argument("session")
    p.set_defaults(func=cmd_rollback)

    p = sub.add_parser("view", help="时间线")
    p.add_argument("session")
    p.set_defaults(func=cmd_view)

    p = sub.add_parser("probe", help="跑批前探模型端口（供应商健康检查）")
    p.add_argument("--provider", default=None, help="名录里的名字；不给就全探")
    p.add_argument("--model", default=None, help="覆盖模型名")
    p.add_argument("--times", type=int, default=3, help="每家连探几次（默认 3）")
    p.set_defaults(func=cmd_probe)
    return parser


def cmd_probe(args) -> int:
    """跑批前的健康探针（批 13）：给每家供应商发最小请求，报状态与延迟。

    为什么要它：429 是**上游过载**（服务端事实，body 写着 `[overloaded]`），不是本地
    配额。开跑前连探 `--times` 次全绿再开批，别拿“样本被 429 吃掉”当实验结论。
    直接走 `_http_json`（不经过渲染器契约）——探针只要确认链路通。
    """
    from .providers import _http_json

    eng = _engine(args)
    names = [args.provider] if args.provider else list(eng.providers)
    if not names:
        _emit("error", {"error": "providers.toml 里没有可用项"})
        return 2
    rows = []
    worst = "ok"
    for name in names:
        row = eng.providers.get(name)
        if row is None:
            rows.append({"provider": name, "status": "unknown_provider"})
            worst = "error"
            continue
        key_env = row.get("api_key_env") or ""
        key = os.environ.get(key_env, "") if key_env else ""
        model = args.model or {"opencode-go": "deepseek-v4.1-flash",
                               "minimax": "MiniMax-M3.1-Flash",
                               "local-qwen": "qwen3.8-27b"}.get(name, "")
        codes: list[str] = []
        secs: list[float] = []
        for _ in range(max(1, int(args.times))):
            headers = {"Content-Type": "application/json",
                       "x-opencode-session": "probe"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            body = {"model": model, "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 4}
            t0 = time.time()
            try:
                _http_json(f"{row['base_url']}/chat/completions", headers, body,
                           timeout=60, _retry=0)
                codes.append("ok")
            except Exception as exc:  # noqa: BLE001 —— 探针不挑异常类型，报出来即可
                codes.append(str(exc)[:120])
                worst = "error"
            secs.append(round(time.time() - t0, 2))
        ok_n = sum(1 for c in codes if c == "ok")
        rows.append({"provider": name, "model": model,
                     "status": "ok" if ok_n == len(codes) else "error",
                     "ok": f"{ok_n}/{len(codes)}", "seconds": secs,
                     "errors": [c for c in codes if c != "ok"][:3]})
    _emit(worst, {"rows": rows})
    return 0 if worst == "ok" else 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (EngineError, PolicyError, Exception) as exc:  # noqa: BLE001
        print(f"出错：{exc}", file=sys.stderr)
        _emit("error", {"error": str(exc)})
        return 2


if __name__ == "__main__":
    sys.exit(main())
