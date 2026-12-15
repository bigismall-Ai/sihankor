"""命令行入口：sih。

  sih run --task "修个 bug" [--source 仓] [--mode prod|control] [--ctx] [--fixture]
  sih sessions / status / forms / approve / answer / replay / replay-check /
      rollback / view / audit

末行固定输出单行 JSON：{"tool":"sih","status":...,"detail":...,"forms_pending":[...]}
`status --json` 的 detail 里带只读块 `intent_report`（B3：会话数／intent.* 计数／
外部 token／真单夹具分开；零数据 connected=false 且 exit 0）。
退出码：0＝ok/awaiting/completed；1＝红；2＝用法错或运行时异常。
"""
from __future__ import annotations

import argparse
import hmac
import importlib
import json
import os
import subprocess
import time
import sys
from pathlib import Path

from .canon import canonical_json
from . import context as ctxmod
from . import devices as devmod
from .engine import (RUNTIME, Engine, EngineError, fold, spend_total,
                     wo_targets_open_classes)
from .tools import (DEFAULT_EXTERNAL_CALL_TOKENS,
                      DEFAULT_EXTERNAL_SESSION_TOKENS)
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
                  provider_override=(getattr(args, "provider", "")
                                     or os.environ.get("SIH_PROVIDER", "")),
                  tasks_path=Path(args.tasks) if getattr(args, "tasks", None) else None,
                  task_class=(getattr(args, "task_class", "") or
                              os.environ.get("SIH_TASK", "")),
                  allow_self_verify=bool(getattr(args, "allow_self_verify", False)))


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
    question = st.get("pending_input") or {}
    if st["done"]:
        state = st["done"]
    elif st["pending"]:
        state = "awaiting_approval"
    elif question:
        # 批 40-B：问人是与审批平级的另一种停法（不混用同一个键）。
        state = "awaiting_input"
    else:
        state = "running"
    return {
        "session": sid,
        "task": st["task"],
        "arm": st["arm"],
        "state": state,
        "steps": " ".join(marks),
        "tool_calls": calls,
        "tokens": tokens,
        "events": len(s.ledger.events),
        "head": s.ledger.head,
        "base_commit": st["base_commit"],
        "branch": st["branch"],
        "pending": (st["pending"] or {}).get("approval_id"),
        "pending_input": question.get("question_id"),
        "question": question.get("question"),
        "options": question.get("options"),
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
    if s.get("pending_input"):
        print(f"待你回答：{s['question']}（题号 {s['pending_input']}）")
        if s.get("options"):
            print(f"   可选：{'、'.join(s['options'])}")
        print(f"   作答：sih answer {s['session']} \"你的回答\"")


def _awaiting_state(summary: dict) -> bool:
    return summary["state"] in ("completed", "awaiting_approval", "awaiting_input")


def _scene_run_guard(task_class: str) -> tuple[int, int]:
    """场景级护栏读数（施工类批，law/construction-class，2026-11-15）：现读预算册
    `[scene.<任务类别>.run]`——calls／tokens 两档的护栏值。

    0＝该档不设（照预算册 0 语义；数值未校准 v1）；该类别没有声明段＝不设护栏
    （不猜不硬凑——照 bench writer_budget_pointer「缺键＝不注入」先例）；册子结构
    或值非法＝拒载点名（fail-closed，不吞）。"""
    if not str(task_class or "").strip():
        return 0, 0
    from .budget_policy import load_budget_policy, scene_budget, BudgetPolicyError
    load_budget_policy()                     # 结构非法即拒载（fail-closed）
    try:
        budget = scene_budget(str(task_class).strip(), "run")
    except BudgetPolicyError:
        return 0, 0                          # 该类别没声明护栏段（不设，不猜）
    return int(budget.get("calls") or 0), int(budget.get("tokens") or 0)


def _apply_scene_guard(eng: Engine, guard_calls: int, guard_tokens: int) -> list[str]:
    """把场景护栏掐进本次引擎实例的**工牌预算**（bench [scene.bench.writer] 同款
    机制——改内存副本，runtime/agents/capabilities.toml 一字不动）。

    只掐正值档（0＝该档不设＝工牌原值照旧）；执法面＝网关 AGT-06 既有双闸
    （calls＝invoke 次数、tokens＝model_call 花费——逐调用执法，粒度细于 CLI
    推进循环）。返回被掐的能力面名（留痕用）。"""
    touched: list[str] = []
    for name, agent in (getattr(eng, "agents", None) or {}).items():
        budget = dict(agent.get("budget") or {})
        if guard_calls:
            budget["calls"] = int(guard_calls)
        if guard_tokens:
            budget["tokens"] = int(guard_tokens)
        if budget != dict(agent.get("budget") or {}):
            agent["budget"] = budget
            touched.append(str(name))
    return sorted(touched)


def _resolve_ctx(args) -> bool | None:
    """ctx 三态解析（装配默认开批 2026-11-15）：--no-ctx 显式关（压过一切）、
    --ctx 显式开（兼容旗，现与缺省同向）、都不给＝None（engine 按计划册
    ctx_default 走——裁定原话「默认应该开」）。"""
    if getattr(args, "no_ctx", False):
        return False
    if getattr(args, "ctx", False):
        return True
    return None


def _workorder_usage(session_dir: Path) -> tuple[int, int, int]:
    """会话账读数（轮数／token 入／token 出）——bench runner 同款现读口径。"""
    sys.path.insert(0, str(RUNTIME))
    from bench import runner as benchrun
    return benchrun._session_usage_split(Path(session_dir))


#: 工单真跑档的推进循环步数保险（步＝引擎 advance 的单步；引擎侧本有 AGT-06/07
#: 有限收口，这里只防驱动层死转）。到顶＝未到终态，成绩行如实记 aborted。
WORKORDER_ADVANCE_CAP = 200


def _run_workorder_real(eng: Engine, task: str, args, workorder,
                        task_class: str, provider: str) -> str:
    """工单真跑档（施工类批，law/construction-class，2026-11-15）：推进到底＋
    场景护栏＋成绩落账一行（bench run_real 同款纪律，量级减配到单工单）。

    四件：
      ① 推进到底：create(max_steps=1) 后循环 advance(1)，停在终态（completed／
         failed／pending／awaiting_input）；
      ② 场景护栏：`[scene.<类别>.run]` 现读（0＝该档不设）——正值档掐进本次引擎
         的工牌预算（bench [scene.bench.writer] 同款机制），执法面＝网关 AGT-06
         既有双闸（逐调用，粒度细于 CLI 推进循环）；越线即 task.failed 如实终局，
         不假装跑完了；
      ③ 成绩落账：bench runner append_score 同款字段闭集——question＝工单
         sealed_hash（16 位）、verdict 照终态映射（completed→pass、failed→fail，
         其余照终态名；闭集住 bench 册子 [run].verdicts）、reason 照 task.failed
         原文（验收不过时点名红命令、预算越线时点名 AGT-06）；
      ④ 不落账的口子：无 provider（本函数不被调用）／模型缺席（ProviderError
         直接上抛，cmd_run 报错退出）——dry/缺席不落账不硬凑。
    """
    import time as _time
    sys.path.insert(0, str(RUNTIME))
    from bench import runner as benchrun

    started = _time.monotonic()
    guard_calls, guard_tokens = _scene_run_guard(task_class)
    if guard_calls or guard_tokens:
        _apply_scene_guard(eng, guard_calls, guard_tokens)
    sid = eng.create(task, plan_id=os.environ.get("SIH_PLAN") or None,
                     source=Path(args.source) if args.source else None,
                     ctx=_resolve_ctx(args),
                     max_steps=1,
                     mode=str(getattr(args, "mode", "prod") or "prod"),
                     control_id=str(getattr(args, "control_id", "") or ""),
                     batch_manifest=(Path(args.batch_manifest)
                                     if getattr(args, "batch_manifest", "")
                                     else None),
                     workorder=workorder,
                     fixture=(True if getattr(args, "fixture", False) else None))
    terminal = ""
    cap_reason = ""
    for _iteration in range(WORKORDER_ADVANCE_CAP):
        st = eng.advance(sid, max_steps=1)
        if st.get("done"):
            terminal = str(st["done"])
            break
        if st.get("pending"):
            terminal = "pending"
            break
        if st.get("pending_input"):
            terminal = "awaiting_input"
            break
    else:
        # 步数保险到顶（引擎本应靠 AGT-06/07 有限收口；到顶＝未到终态，如实记）。
        terminal = "aborted"
        cap_reason = f"推进循环步数到顶（{WORKORDER_ADVANCE_CAP}），未到终态"

    session = eng.session(sid)
    st = eng.state(sid)
    # 终态→成绩行 verdict（闭集住 bench 册子 [run].verdicts）。
    if terminal == "completed":
        verdict = "pass"
    elif terminal == "failed":
        verdict = "fail"
    else:
        verdict = terminal
    # 工单指纹（question＝工单 sealed_hash 前 16 位——密封哈希恰 16 位十六进制）。
    if isinstance(workorder, dict):
        envelope = dict(workorder)
    else:
        from .workorder import resolve_workorder
        envelope, _ref = resolve_workorder(workorder)
    reason = cap_reason
    for ev in session.ledger.events:
        if ev["type"] == "task.failed":
            reason = str((ev.get("payload") or {}).get("reason") or "")
    # 补丁抽出（bench run_real 同款）：会话工作区 → generated/bench/patches/。
    diff_path = ""
    try:
        patch_text, _patch_error = benchrun._session_patch(
            session.work, str(st.get("base_commit") or ""))
        if patch_text.strip():
            patches = benchrun.patches_root()
            patches.mkdir(parents=True, exist_ok=True)
            diff_path = str(patches / f"workorder-{sid}.diff")
            Path(diff_path).write_text(patch_text, encoding="utf-8")
    except Exception as exc:                  # noqa: BLE001 —— 抽不了如实空着
        reason = reason or f"抽补丁失败：{exc}"
    calls, tokens_in, tokens_out = _workorder_usage(session.dir)
    row = {
        "question": str(envelope.get("sealed_hash") or ""),
        "round": calls,
        "tokens": tokens_in + tokens_out,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "verdict": verdict,
        "source": task_class or "workorder",
        "wall_seconds": round(_time.monotonic() - started, 3),
        "session_id": sid,
        "diff": diff_path,
        "reason": reason,
        "abort_kind": None,
        "ts": benchrun._now_ts(),
    }
    benchrun.append_score(None, row)
    return sid


def cmd_run(args) -> int:
    eng = _engine(args)
    if args.session:
        sid = args.session
        eng.advance(sid, max_steps=args.max_steps)
    else:
        workorder = (Path(args.workorder) if getattr(args, "workorder", "") else None)
        if not args.task and not workorder:
            print("用法：sih run --task \"要干的活\" [--source 仓] "
                  "[--mode prod|control --control-id <名单内 id>] "
                  "[--workorder <工单 JSON 件>]", file=sys.stderr)
            return 2
        provider = str(getattr(args, "provider", "")
                       or os.environ.get("SIH_PROVIDER", "")).strip()
        # 工单批（AGT-17）：带 --workorder 开工（任务描述缺省＝工单指纹）；
        # 不带工单的旧 str 任务走 SIH_WO_LEGACY_WHITELIST 白名单（fail-closed）。
        task = args.task or ""
        task_class = str(getattr(args, "task_class", "")
                         or os.environ.get("SIH_TASK", "")).strip()
        if workorder is not None and not task.strip():
            from .workorder import resolve_workorder, load_policy, \
                validate_envelope, seal_problems, envelope_sha16
            envelope, _ = resolve_workorder(workorder)
            # 施工类批：包线校验带类别——targets 开集按类别放行（判据住 tasks.toml）。
            # P0-4 收口：预检带封口强制面（与 create 同闸——缺覆盖表／未钉版在这里
            # 就红，不等到开仓）。
            policy = load_policy()
            problems = validate_envelope(envelope, policy, task_class=task_class,
                                         targets_open_classes=wo_targets_open_classes(
                                             eng.tasks))
            problems += seal_problems(envelope, policy)
            if problems:
                print("工单不合口径：" + "；".join(problems), file=sys.stderr)
                return 2
            task = f"工单 {envelope_sha16(envelope)}"
        if workorder is not None and provider:
            # 真跑档（施工类批）：推进到底＋场景护栏＋成绩落账一行；
            # dry/无 provider 走旧路（不落账不硬凑）。
            sid = _run_workorder_real(eng, task, args, workorder, task_class, provider)
        else:
            sid = eng.create(task, plan_id=os.environ.get("SIH_PLAN") or None,
                             source=Path(args.source) if args.source else None,
                             ctx=_resolve_ctx(args),
                             max_steps=args.max_steps,
                             mode=str(getattr(args, "mode", "prod") or "prod"),
                             control_id=str(getattr(args, "control_id", "") or ""),
                             batch_manifest=(Path(args.batch_manifest)
                                             if getattr(args, "batch_manifest", "")
                                             else None),
                             workorder=workorder,
                             # B3：旗标为真即夹具单；否则交给环境变量 SIH_FIXTURE=1，
                             # 两者都没有＝真单（缺省 false）。
                             fixture=(True if getattr(args, "fixture", False) else None),
                             # 批⑳丙：打回证据材料件（结构化）——按面投递。
                             retry_evidence=(getattr(args, "retry_evidence", "") or None))
    summary = _session_summary(eng, sid)
    _print_summary(eng, sid)
    forms = [summary["pending"]] if summary["pending"] else []
    _emit(summary["state"], summary, forms)
    return 0 if _awaiting_state(summary) else 1


def cmd_sessions(args) -> int:
    eng = _engine(args)
    rows = eng.sessions()
    for row in rows:
        if row["done"]:
            state = row["done"]
        elif row["pending"]:
            state = f"待批 {row['pending']}"
        elif row.get("pending_input"):
            state = f"待答 {_short(row.get('question') or '', 40)}"
        else:
            state = "进行中"
        extra = f"  类别 {row['task_class']}｜判据 {row['gate']}" if row.get("task_class") else ""
        print(f"{row['id']}  臂 {row.get('arm', '?')}  {state}  {row['task']}{extra}")
    _emit("ok", {"sessions": rows})
    return 0


INTENT_SCHEMA = "intent-report@1"

#: 事件型 → 报表计数键（B2 登记的 5 型；B3 报表只读消费）。
INTENT_EVENT_KEYS = {
    "intent.compiled": "compiled",
    "intent.degraded": "degraded",
    "intent.skipped": "skipped",
    "intent.reused": "reused",
    "intent.budget.exceeded": "budget_exceeded",
}

#: 会话归口三栏：真单／夹具单／未标记（旧账缺 `fixture` 键）。
KIND_LABELS = ("real", "fixture", "unmarked")


def _intent_bucket() -> dict:
    return {"sessions": 0, "compiled": 0, "degraded": 0, "skipped": 0,
            "reused": 0, "budget_exceeded": 0,
            "external_calls": 0, "external_tokens": 0,
            "over_bound_sessions": 0}


def _ratio_text(num: int, den: int) -> str | None:
    """比率文本：分母为 0 → None（不报 0、不报 100%）；六位后去尾零。"""
    if not den:
        return None
    text = f"{num / den:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def intent_report(eng: Engine) -> dict:
    """扫 `.sessions/` 出只读报表：会话数／intent.* 计数／外部 token／真夹具分开。

    归口（B3，R3-FINAL 批 4）：
      - 真单（`fixture: false`）进分母；夹具单（`true`）单列、分母恒 0；
      - 旧账没有 `fixture` 键 → `unmarked`，不进分母、不冒充真单；
      - 零数据 → `connected=false`（「没接上」与「接上了但全跳过」分得开）。

    只读账本，不写账、不改会话（`status` 只读）。
    """
    buckets = {kind: _intent_bucket() for kind in KIND_LABELS}
    totals = _intent_bucket()
    unreadable = 0
    connected = False
    root = eng.sessions_dir
    if root.is_dir():
        for sdir in sorted(root.iterdir()):
            if not (sdir / "ledger.ndjson").is_file():
                continue
            try:
                events = eng.session(sdir.name).ledger.events
            except Exception:  # 账本坏了不拖垮报表（计坏件数，不当 0 读）
                unreadable += 1
                continue
            opened = next((ev["payload"] for ev in events
                           if ev["type"] == "session.opened"), {})
            if "fixture" not in opened:
                kind = "unmarked"
            elif opened.get("fixture") is True:
                kind = "fixture"
            elif opened.get("fixture") is False:
                kind = "real"
            else:
                kind = "unmarked"  # 非法值不冒充真单
            bucket = buckets[kind]
            for target in (bucket, totals):
                target["sessions"] += 1
            external_tokens = 0
            over_bound = False
            for ev in events:
                key = INTENT_EVENT_KEYS.get(ev["type"])
                if key:
                    bucket[key] += 1
                    totals[key] += 1
                    connected = True
                if ev["type"] == "external.called":
                    external_tokens += int(ev["payload"].get("tokens", 0))
                    bucket["external_calls"] += 1
                    totals["external_calls"] += 1
                    over_bound = over_bound or bool(ev["payload"].get("over_bound"))
                    connected = True
            for target in (bucket, totals):
                target["external_tokens"] += external_tokens
                if over_bound:
                    target["over_bound_sessions"] += 1
    real = buckets["real"]
    return {
        "schema": INTENT_SCHEMA,
        "connected": connected,
        "sessions": totals["sessions"],
        "unreadable": unreadable,
        "totals": totals,
        "by_kind": buckets,
        "denominator": real["sessions"],
        "degraded_ratio": _ratio_text(real["degraded"], real["sessions"]),
        "bounds": {"single_call": DEFAULT_EXTERNAL_CALL_TOKENS,
                   "session": DEFAULT_EXTERNAL_SESSION_TOKENS,
                   "calibration": "observed/uncalibrated"},
        "note": ("只读报表：零数据＝未接通；夹具单不进真单分母；旧账 unmarked 单列；"
                 "「装配可达」不等于「已送达」"),
    }


def _intent_line(report: dict) -> str:
    totals = report["totals"]
    kinds = report["by_kind"]
    head = ("未接通（零数据）" if not report["connected"]
            else (f"compiled {totals['compiled']} / degraded {totals['degraded']}"
                  f" / skipped {totals['skipped']}"))
    ratio = report["degraded_ratio"] if report["denominator"] else "n/a"
    return (f"意图接缝：{head}｜会话 {report['sessions']}"
            f"（真单 {kinds['real']['sessions']}／夹具 {kinds['fixture']['sessions']}"
            f"／未标记 {kinds['unmarked']['sessions']}）"
            f"｜外部 token {totals['external_tokens']}｜降级率 {ratio}")


def cmd_status(args) -> int:
    eng = _engine(args)
    sid = args.session or _latest_session(eng)
    report = intent_report(eng)
    if not sid:
        if args.json:
            # 零数据也是合法读数：connected=false，exit 0（不当用法错误）。
            _emit("ok", {"session": None, "intent_report": report})
            return 0
        print("没有会话", file=sys.stderr)
        print(_intent_line(report))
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
        print(_intent_line(report))
    summary = _session_summary(eng, sid)
    summary["intent_report"] = report
    _emit("ok", summary,
          [st["pending"]["approval_id"]] if st["pending"]
          else ([st["pending_input"]["question_id"]] if st["pending_input"] else []))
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
        if req.get("danger"):
            # 批 40-B：危险命令被动态提到 packet 档时，审批单上直接写清命中哪条规则。
            print(f"   ⚠ 危险模式：{'、'.join(req['danger'])}")
        if inner.get("message"):
            print(f"   提交说明：{inner['message']}")
        if inner.get("tree"):
            print(f"   树哈希：{inner['tree']}")
        if inner.get("cmd"):
            print(f"   命令：{inner['cmd']}")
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
    for row in eng.sessions():
        if not row.get("pending_input"):
            continue
        forms.append(row["pending_input"])
        print(f"待答 {row['pending_input']}  会话 {row['id']}  问题 {row['question']}")
        if row.get("options"):
            print(f"   可选：{'、'.join(row['options'])}")
        print(f"   作答：sih answer {row['id']} \"你的回答\"")
    if not forms:
        print("没有待批事项。")
    _emit("ok" if not forms else "awaiting", {"pending": forms}, forms)
    return 0


def _read_auth_blob(raw: str, file_arg: str) -> dict:
    """读认证回执（`--auth` 内联 JSON／`--auth-file` 文件）。读不出＝空 dict。"""
    from . import approval_auth

    text = str(file_arg or "").strip()
    if not text:
        text = str(raw or "").strip()
        if text.startswith("@"):
            text = text[1:]
        else:
            try:
                return json.loads(text) if text else {}
            except json.JSONDecodeError:
                return {}
    try:
        return json.loads(Path(text).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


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
    # P0-1：旧的无认证调用形一律判废（fail-closed）——不得留旁路。
    auth = _read_auth_blob(getattr(args, "auth", ""),
                           getattr(args, "auth_file", ""))
    if not isinstance(auth, dict) or not auth:
        print("批不了：缺认证（auth）——旧调用形已判废，先跑 `sih approval sign` "
              "拿回执再用 `--auth` 传入", file=sys.stderr)
        _emit("red", {"error": "缺认证（auth）", "approval_id": args.approval_id})
        return 2
    try:
        eng.approve(sid, args.approval_id, args.by, args.reason,
                    resume=not args.no_run, auth=auth)
    except Exception as exc:  # noqa: BLE001
        print(f"批不了：{exc}", file=sys.stderr)
        return 1
    summary = _session_summary(eng, sid)
    _print_summary(eng, sid)
    forms = [summary["pending"]] if summary["pending"] else []
    _emit(summary["state"], summary, forms)
    return 0 if _awaiting_state(summary) else 1


def cmd_approval(args) -> int:
    """`sih approval …` 缺子命令＝列用法（不静默）。"""
    print("用法：sih approval {keygen|sign|verify} …")
    return 2


def cmd_broker_status(args) -> int:
    """钥匙托管面（P0-3）：**只报面，不报钥匙**。

    报什么：宿主 broker 持哪些 scope（scope 名＋来源 env／access-file）。
    不报什么：钥匙值、令牌原文——**永不进命令面／日志／回执**（铁律五）。
    """
    from . import providers as providers_mod

    broker = providers_mod.host_broker()
    rows = [{"scope": scope, "source": broker.key_source(scope)}
            for scope in broker.scopes()]
    row = {"scopes": rows, "count": len(rows),
           "note": "只报面（scope＋来源）；钥匙值不进命令面"}
    print(json.dumps(row, ensure_ascii=False))
    _emit("ok", row)
    return 0


def cmd_broker(args) -> int:
    """钥匙托管命令面（子命令面见 usage）。"""
    print(json.dumps({"usage": "sih broker status"}, ensure_ascii=False))
    return 0


def cmd_approval_keygen(args) -> int:
    """开钥匙：写密钥环（仓外 0600；**绝不进 git**）。"""
    from . import approval_auth

    try:
        entry, path = approval_auth.new_key(
            args.owner, kid=args.kid or None,
            keyring_path=Path(args.keys) if args.keys else None)
    except approval_auth.AuthError as exc:
        print(f"开不了钥匙：{exc}", file=sys.stderr)
        return 1
    row = {"kid": entry.kid, "owner": entry.owner, "keyring": str(path),
           "secret_fp": entry.public_row()["secret_fp"]}
    print(json.dumps(row, ensure_ascii=False))
    _emit("ok", row)
    return 0


def cmd_approval_sign(args) -> int:
    """签回执：从账上取绑定（approval_id＋action_hash＋nonce），用密钥环铸一枚。"""
    from . import approval_auth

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
        auth = approval_auth.sign_pending(
            eng.session(sid).ledger, args.approval_id, args.by,
            keyring=approval_auth.load_keyring(
                keyring_path=Path(args.keys) if args.keys else None))
    except approval_auth.AuthError as exc:
        print(f"签不了：{exc}", file=sys.stderr)
        return 1
    print(json.dumps(auth, ensure_ascii=False, sort_keys=True))
    _emit("ok", {"approval_id": args.approval_id, "kid": auth.get("kid"),
                 "owner": auth.get("owner")})
    return 0


def cmd_approval_verify(args) -> int:
    """验回执：离线验签（只验形状与签名；绑定核对要带账上那件）。"""
    from . import approval_auth

    auth = _read_auth_blob(getattr(args, "auth", ""),
                           getattr(args, "auth_file", ""))
    if not auth:
        print("验不了：缺认证件", file=sys.stderr)
        return 2
    ring = approval_auth.load_keyring(
        keyring_path=Path(args.keys) if args.keys else None)
    entry = ring.get(str(auth.get("kid", "")))
    ok = False
    why = "钥匙不在册"
    if entry is not None:
        expect = approval_auth.signature(entry.secret, auth)
        ok = hmac.compare_digest(str(auth.get("sig", "")), expect)
        why = "签名对得上" if ok else "签名对不上"
    row = {"ok": bool(ok), "kid": str(auth.get("kid", "")),
           "owner": str(auth.get("owner", "")), "detail": why}
    print(json.dumps(row, ensure_ascii=False))
    _emit("ok" if ok else "red", row)
    return 0 if ok else 1


def cmd_answer(args) -> int:
    """回答 ask_user 的提问（批 40-B）：落 question.answered 并续跑。"""
    eng = _engine(args)
    sid = args.session
    if not sid:
        rows = [row for row in eng.sessions() if row.get("pending_input")]
        if not rows:
            print("没有待回答的问题", file=sys.stderr)
            return 2
        sid = rows[-1]["id"]
    try:
        eng.answer(sid, args.text, by=args.by, resume=not args.no_run)
    except Exception as exc:  # noqa: BLE001
        print(f"答不了：{exc}", file=sys.stderr)
        return 1
    summary = _session_summary(eng, sid)
    _print_summary(eng, sid)
    forms = [summary["pending_input"]] if summary.get("pending_input") else []
    _emit(summary["state"], summary, forms)
    return 0 if _awaiting_state(summary) else 1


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


def cmd_audit(args) -> int:
    """执行面审计（批 23，E-FINAL §2.4）：三数并列＋八出口闭集。

    `--json` 只打印报告本体（键闭集，没有外壳）；文本模式末行仍守 CLI 约定。
    退出码：PASS／INCOMPLETE＝0（INCOMPLETE 不是绿，但也不是红），FAIL＝1。
    """
    from . import exec_audit

    sessions = Path(args.sessions) if args.sessions else Path(args.root) / ".sessions"
    report = exec_audit.audit_dir(
        sessions,
        manifest_path=Path(args.manifest) if args.manifest else None,
        lock_path=Path(args.lock) if args.lock else None,
        signers_path=Path(args.signers) if args.signers else None,
        roster_path=Path(args.roster) if args.roster else None,
        retro=bool(args.retro),
        approval_keys=Path(args.approval_keys) if args.approval_keys else None,
    )
    if args.json:
        print(exec_audit.render_json(report))
    else:
        print(exec_audit.render_text(report))
        _emit("ok" if report["verdict"] in ("PASS", "INCOMPLETE") else "red", report)
    return 0 if report["verdict"] in ("PASS", "INCOMPLETE") else 1


def cmd_webindex(args) -> int:
    """自研索引的操作（批 49 四件＋批 61 三件）。

    批 61：`migrate`（正文进 blobstore／FTS contentless／链接图压缩）、
    `rebuild-links`（按需重建链接图）、`export`（导出冷档，可选 brotli-11）。
    R46-W38：`render-index`（从语料重渲索引投影给逻辑指纹）、`verify-index`
    （现存倒排 vs 现算重渲＋不进仓；`ok=False` 时退出码非 0）。
    输出末行单行 JSON（与 `bin/sih` 其他命令一致）。`--pack <leaf>` 时卷与
    参数取自包的 domain.toml；`--root` 是行业包根（domainpacks 目录）。
    """
    from . import webindex as store

    op = args.wi_op
    root = getattr(args, "pack_root", None)
    try:
        if op == "add":
            seeds = args.seed or []
            seed = seeds if len(seeds) > 1 else (seeds[0] if seeds else None)
            out = store.add(url=args.url, sitemap=args.sitemap, dir=args.dir,
                            seed=seed, path=args.path, pack=args.pack,
                            root=root, include=args.include,
                            exclude=args.exclude)
        elif op == "crawl":
            out = store.crawl(source_id=args.source_id,
                              max_pages=args.max_pages, depth=args.depth,
                              path=args.path, pack=args.pack, root=root,
                              revisit_days=args.revisit_days,
                              per_source_max_pages=args.per_source_max_pages)
        elif op == "stats":
            out = store.stats(path=args.path, pack=args.pack, root=root)
        elif op == "drop":
            out = store.drop(source_id=args.source_id, locator=args.locator,
                             url=args.url, path=args.path, pack=args.pack,
                             root=root)
        elif op == "migrate":
            out = store.migrate(path=args.path, vacuum=not args.no_vacuum)
        elif op == "rebuild-links":
            out = store.rebuild_links(path=args.path,
                                      vacuum=bool(args.vacuum))
        elif op == "rebuild-terms":
            out = store.rebuild_terms(path=args.path, terms=args.terms,
                                      limit=args.limit,
                                      min_freq=args.min_freq,
                                      seeds=args.seed or (),
                                      pack=args.pack, vacuum=bool(args.vacuum))
        elif op == "export":
            out = store.export(path=args.path, out=args.out,
                               codec=args.codec, level=args.level)
        elif op == "render-index":
            out = store.render_index(path=args.path, pack=args.pack,
                                     out=args.out)
        elif op == "verify-index":
            out = store.verify_index(path=args.path, pack=args.pack)
        else:
            raise store.WebIndexError(f"webindex 未知操作：{op!r}")
    except store.WebIndexError as exc:
        print(f"出错：{exc}", file=sys.stderr)
        _emit("error", {"error": str(exc), "op": op})
        return 2
    except Exception as exc:  # noqa: BLE001 —— 包加载错也照实报出
        from .domainpacks import DomainPackError
        if isinstance(exc, DomainPackError):
            print(f"出错：{exc}", file=sys.stderr)
            _emit("error", {"error": str(exc), "op": op})
            return 2
        raise
    out = dict(out)
    out["op"] = op
    status = "ok" if (op != "verify-index" or out.get("ok")) else "red"
    _emit(status, out)
    return 0 if status == "ok" else 1


def cmd_handbook(args) -> int:
    """机械投影运行时手册：默认写 generated/handbook/HANDBOOK.md，`--check` 逐字节对表。"""
    from . import handbook

    root = Path(args.handbook_root) if args.handbook_root else handbook.repo_root()
    out = Path(args.out) if args.out else root / handbook.DEFAULT_OUT
    try:
        if args.check:
            result = handbook.check_document(root, out)
            detail = {"out": handbook.display_path(out, root),
                      "ok": result.ok, "missing": result.missing}
            if result.ok:
                print(f"一致：{detail['out']}")
                _emit("ok", detail)
                return 0
            if result.missing:
                print(f"缺文件：{detail['out']}（先跑 sih handbook 生成）",
                      file=sys.stderr)
                _emit("error", detail)
                return 2
            print(result.diff)
            detail["diff"] = result.diff
            _emit("mismatch", detail)
            return 1
        written = handbook.write_document(root, out)
        detail = {"out": handbook.display_path(written, root),
                  "bytes": written.stat().st_size}
        print(f"已生成：{detail['out']}")
        _emit("ok", detail)
        return 0
    except handbook.HandbookError as exc:
        print(f"出错：{exc}", file=sys.stderr)
        _emit("error", {"error": str(exc)})
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sih", description="多代理改代码最小切片")
    parser.add_argument("--root", default=str(RUNTIME), help="运行根目录（默认 runtime/）")
    parser.add_argument("--agents", help="代理工牌文件（默认 runtime/agents/agents.toml）")
    parser.add_argument("--plans", help="计划文件（默认 runtime/agents/plan.toml）")
    parser.add_argument("--tasks", help="任务类别表（默认与计划件同目录的 tasks.toml）")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="新建或续跑一个会话")
    p.add_argument("--task", help="要干的活（不带 --workorder 时须在旧任务白名单内）")
    p.add_argument("--workorder", default="",
                   help="工单 JSON 件（包线快照五格＋sealed_hash；AGT-17 开工须认准包线）")
    p.add_argument("--source", help="源头 git 仓（默认 .playground/repo）")
    p.add_argument("--mode", default="prod", choices=["prod", "control"],
                   help="prod＝生产（恒人签）；control＝对照臂（id 须在跑前入 git 的名单）")
    p.add_argument("--control-id", default="",
                   help="对照臂 id（agents/control-sessions.txt 里的一行；未命中＝生产）")
    p.add_argument("--allow-self-verify", action="store_true",
                   help="允许同一个人既写又验（独立开关，不再藏在 --arm B 里）")
    p.add_argument("--batch-manifest", default="",
                   help="批名单 JSON（跑前入 git；指纹记进 session.opened，V8）")
    p.add_argument("--fixture", action="store_true",
                   help="夹具单标记（落 session.opened.fixture=true；也可用环境变量 SIH_FIXTURE=1）")
    p.add_argument("--ctx", action="store_true",
                   help="开上下文管理（ctx@2）——装配默认开批后此旗为冗余缺省（保留兼容）")
    p.add_argument("--no-ctx", dest="no_ctx", action="store_true",
                   help="显式关上下文装配（压过计划册 ctx_default——旧路四件套）")
    p.add_argument("--task-class", default="",
                   help="任务类别（agents/tasks.toml）；不指定＝旧行为。也可用环境变量 SIH_TASK")
    p.add_argument("--retry-evidence", default="",
                   help="打回证据材料件（批⑳丙：JSON 件，nodes/cumulative/attempt）——"
                        "开局读它：ctx 面经法册 verify-result 段类进装配，"
                        "非 ctx 面回退旧文本通知；不带＝首局零变化")
    p.add_argument("--provider", default="",
                   help="模型端口（整局换供应商，不改工牌；也可用环境变量 SIH_PROVIDER）。"
                        "工单真跑档据此落成绩账——无 provider 不落账不硬凑")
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

    p = sub.add_parser("approve", help="人签一个待批事项（P0-1：必须带认证）")
    p.add_argument("approval_id")
    p.add_argument("--by", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--auth", default="",
                   help="认证回执（JSON；@path 读文件）——P0-1：缺件即拒，"
                        "旧的无认证调用形一律判废")
    p.add_argument("--auth-file", default="",
                   help="认证回执文件（JSON）——与 --auth 二选一")
    p.add_argument("--session")
    p.add_argument("--no-run", action="store_true", help="只签字，不续跑")
    p.set_defaults(func=cmd_approve)

    # P0-1（审批认证）：认证件的命令面——开钥匙／签回执／验回执。
    p = sub.add_parser("approval", help="审批认证（密钥环／回执签发与验签）")
    ap = p.add_subparsers(dest="approval_op")
    q = ap.add_parser("keygen", help="开一把新钥匙（写密钥环；仓外不入 git）")
    q.add_argument("--owner", required=True, help="钥匙主人（=落款人 by）")
    q.add_argument("--kid", default="", help="钥匙号（不给＝自动生成）")
    q.add_argument("--keys", default="", help="密钥环路径（不给＝默认位置）")
    q.set_defaults(func=cmd_approval_keygen)
    q = ap.add_parser("sign", help="给一件待批事项签认证回执（出 JSON）")
    q.add_argument("approval_id")
    q.add_argument("--session", default="", help="会话 id（不给＝最近一个待批会话）")
    q.add_argument("--by", required=True, help="落款人（须在密钥环里有钥匙）")
    q.add_argument("--keys", default="", help="密钥环路径（不给＝默认位置）")
    q.set_defaults(func=cmd_approval_sign)
    q = ap.add_parser("verify", help="验一枚认证回执（离线验签）")
    q.add_argument("--auth", default="", help="认证回执 JSON（@path 读文件）")
    q.add_argument("--auth-file", default="", help="认证回执文件（JSON）")
    q.add_argument("--keys", default="", help="密钥环路径（不给＝默认位置）")
    q.set_defaults(func=cmd_approval_verify)
    p.set_defaults(func=cmd_approval)

    # P0-3（钥匙托管）：命令面——只报面（scope＋来源），**不报钥匙值**。
    p = sub.add_parser("broker", help="钥匙托管面（P0-3）：只报面，不报钥匙")
    ap = p.add_subparsers(dest="broker_op")
    q = ap.add_parser("status", help="这台机器持哪些钥匙面（scope＋来源；不含钥匙值）")
    q.set_defaults(func=cmd_broker_status)
    p.set_defaults(func=cmd_broker)

    p = sub.add_parser("answer", help="回答会话里的一道提问（awaiting_input）")
    p.add_argument("text", help="回答正文")
    p.add_argument("--session", help="会话 id（省略＝最近一个待答会话）")
    p.add_argument("--by", default="", help="作答人（可省）")
    p.add_argument("--no-run", action="store_true", help="只记账，不续跑")
    p.set_defaults(func=cmd_answer)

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

    p = sub.add_parser("audit", help="执行面审计（三数并列＋八出口闭集）")
    p.add_argument("--sessions", default="", help="会话目录（默认 <root>/.sessions）")
    p.add_argument("--manifest", default="", help="跑前入 git 的会话清单（A5 单调）")
    p.add_argument("--lock", default="", help="plates.lock.json 路径")
    p.add_argument("--signers", default="", help="签人册路径")
    p.add_argument("--roster", default="", help="对照名单路径")
    p.add_argument("--approval-keys", default="",
                   help="审批认证密钥环路径（P0-1：验批准回执用；不给＝默认位置）")
    p.add_argument("--retro", action="store_true",
                   help="旧账复现（默认清单＝reports/frozen-229.json）")
    p.add_argument("--json", action="store_true", help="只出报告 JSON（键闭集）")
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("handbook", help="机械投影运行时手册（generated/handbook/HANDBOOK.md）")
    p.add_argument("--out", default=None, help="输出路径（默认 generated/handbook/HANDBOOK.md）")
    p.add_argument("--check", action="store_true",
                   help="现算与盘上逐字节比较，不一致退出 1")
    p.add_argument("--root", dest="handbook_root", default=None,
                   help="输入根（默认本仓根）")
    p.set_defaults(func=cmd_handbook)

    # 批⑥（2026-11-19）：会话逐环验证器——机械重建每一步的模型可见事实。
    p = sub.add_parser("trace", help="会话逐环验证器（送达链／轮迹／查字／死因）")
    p.add_argument("session_dir", help="会话目录（含 ledger.ndjson 与 artifacts/）")
    p.add_argument("--chain", action="store_true",
                   help="送达链审计（逐环五环：账本／工件／投影／渲染／上下文计划）")
    p.add_argument("--turns", action="store_true", help="轮迹（逐轮一行）")
    p.add_argument("--turn", type=int, help="某一轮的渲染消息全文")
    p.add_argument("--grep", default="", help="查 TEXT 是否出现在模型可见层")
    p.add_argument("--deaths", action="store_true", help="死因分类（传输病／真判负）")
    p.add_argument("--json", action="store_true", help="末行加出同构 JSON（文本照旧）")
    p.set_defaults(func=cmd_trace)

    p = sub.add_parser("probe", help="跑批前探模型端口（供应商健康检查）")
    p.add_argument("--provider", default=None, help="名录里的名字；不给就全探")
    p.add_argument("--model", default=None, help="覆盖模型名")
    p.add_argument("--times", type=int, default=3, help="每家连探几次（默认 3）")
    p.set_defaults(func=cmd_probe)

    # 题库批（2026-11-14）：`sih bench …` 走题库自己的命令面（runtime/bench/cli.py）。
    # 这里只做转发——参数原样转过去，判据不住这儿。
    p = sub.add_parser("bench", help="题库：list／prepare／selfcheck／gate／run／scorecard")
    p.add_argument("bench_args", nargs=argparse.REMAINDER,
                   help="题库子命令与参数（原样转发给 bench.cli）")
    p.set_defaults(func=cmd_bench)

    # 批⑬（2026-11-19）：官方判卷桥——**引擎产补丁、官方 swebench 包出分**。
    # 双轨制的判卷轨：成绩与全球榜单直接对表（官方包原样判，我们只搬数据、只读官方的数）。
    p = sub.add_parser("grade", help="官方判卷：成绩册／会话目录 → 官方 swebench 包判卷出分")
    p.add_argument("source", nargs="?", default="",
                   help="成绩册（scorecard.ndjson）或会话目录")
    p.add_argument("--run-id", default="", help="官方 run_id（报告目录名）")
    p.add_argument("--only", default="",
                   help="题单：smoke20（冒烟 20 题）或逗号分隔 instance_id")
    p.add_argument("--install", action="store_true",
                   help="只装官方 swebench 包（考场机 ops 面；装完即退，不判卷）")
    p.add_argument("--index-url", default="", help="pip 源（--install 用）")
    p.add_argument("--local-dataset", default="",
                   help="本地数据集路径（当 --dataset_name 交官方 harness）")
    p.add_argument("--hf-endpoint", default="",
                   help="HF 镜像端点（设 HF_ENDPOINT 环境变量走镜像）")
    p.add_argument("--dataset", default="", help="官方数据集名（缺省 SWE-bench Verified）")
    p.add_argument("--max-workers", type=int, default=4, help="官方 harness 并发（缺省 4）")
    p.add_argument("--work-dir", default="/tmp", help="官方 harness 进程工作目录（缺省 /tmp）")
    p.add_argument("--log-dir", default="", help="官方日志根（缺省 <work-dir>/logs/run_evaluation）")
    p.add_argument("--predictions", default="", help="predictions JSONL 落点（缺省 <work-dir>/<run-id>.predictions.jsonl）")
    p.add_argument("--model-name", default="", help="model_name_or_path（缺省＝引擎版本号）")
    p.set_defaults(func=cmd_grade)

    p = sub.add_parser("webindex", help="自研索引：add／crawl／stats／drop")
    wi = p.add_subparsers(dest="wi_op", required=True)

    def _common(sp):
        sp.add_argument("--pack", default=None, help="行业包叶名（如 py）")
        sp.add_argument("--root", dest="pack_root", default=None,
                        help="行业包根（experiments/domainpacks 目录）")
        sp.add_argument("--path", default=None, help="卷路径（覆盖包卷）")

    a = wi.add_parser("add", help="登记源（pack 省略源＝登记包内全部种子）")
    _common(a)
    a.add_argument("--url")
    a.add_argument("--sitemap")
    a.add_argument("--dir")
    a.add_argument("--seed", action="append", help="可重复；省略类型时按 seed 扩散")
    a.add_argument("--include", default=None, help="只跟命中该正则的 URL")
    a.add_argument("--exclude", default=None, help="命中该正则的 URL 不跟")
    a.set_defaults(func=cmd_webindex)

    c = wi.add_parser("crawl", help="抓取（增量：revisit_days 内的不重抓）")
    _common(c)
    c.add_argument("--source-id", type=int, default=None)
    c.add_argument("--max-pages", type=int, default=None)
    c.add_argument("--depth", type=int, default=None)
    c.add_argument("--revisit-days", type=float, default=None,
                   help="增量窗口天数（0＝每轮重抓；缺省取包 crawl.revisit_days）")
    c.add_argument("--per-source-max-pages", type=int, default=None,
                   help="每源页配额（缺省：max_pages／源数向上取整；轮转调度）")
    c.set_defaults(func=cmd_webindex)

    s = wi.add_parser("stats", help="卷统计")
    _common(s)
    s.set_defaults(func=cmd_webindex)

    d = wi.add_parser("drop", help="删源（连带文档）或删单篇")
    _common(d)
    d.add_argument("--source-id", type=int, default=None)
    d.add_argument("--locator", default=None)
    d.add_argument("--url", default=None)
    d.set_defaults(func=cmd_webindex)

    m = wi.add_parser("migrate", help="批61：正文进 blobstore／FTS contentless／链接图压缩")
    m.add_argument("--path", default=None, help="卷路径（覆盖默认卷）")
    m.add_argument("--no-vacuum", action="store_true", help="迁完不 VACUUM")
    m.set_defaults(func=cmd_webindex)

    rl = wi.add_parser("rebuild-links", help="批61：按需重建链接图（扩散前用）")
    rl.add_argument("--path", default=None, help="卷路径（覆盖默认卷）")
    rl.add_argument("--vacuum", action="store_true", help="重建后 VACUUM")
    rl.set_defaults(func=cmd_webindex)

    rt = wi.add_parser("rebuild-terms",
                       help="批72：重建词表（termcodec）与编码后的 FTS")
    _common(rt)
    rt.add_argument("--terms", default=None,
                    help="词表文件（terms.toml／JSON）；不给则从卷内正文统计生成")
    rt.add_argument("--limit", type=int, default=None, help="词表上限（缺省 2000）")
    rt.add_argument("--min-freq", dest="min_freq", type=int, default=None,
                    help="统计生成的最低词频（缺省 2）")
    rt.add_argument("--seed", action="append", help="强制入表的词（可重复）")
    rt.add_argument("--vacuum", action="store_true", help="重建后 VACUUM")
    rt.set_defaults(func=cmd_webindex)

    ex = wi.add_parser("export", help="批61：导出整卷冷档（可选 brotli-11）")
    ex.add_argument("--path", default=None, help="卷路径（覆盖默认卷）")
    ex.add_argument("--out", default=None, help="输出文件（缺省按编码器加后缀）")
    ex.add_argument("--codec", default="zstd",
                    choices=("zstd", "brotli", "gzip", "none"),
                    help="导出编码器（热路径仍用 zstd）")
    ex.add_argument("--level", type=int, default=None, help="压缩级别")
    ex.set_defaults(func=cmd_webindex)

    ri = wi.add_parser(
        "render-index",
        help="R46-W38：从卷内语料重渲索引投影（RET-07 可重渲＋幂等）")
    ri.add_argument("--path", default=None, help="卷路径（覆盖默认卷）")
    ri.add_argument("--pack", default=None, help="行业包叶名（取包卷）")
    ri.add_argument("--out", default=None,
                    help="把重渲结果落成一枚新卷（不覆盖原卷／既有卷）")
    ri.set_defaults(func=cmd_webindex)

    vi = wi.add_parser(
        "verify-index",
        help="R46-W38：核现存倒排 vs 现算重渲指纹＋是否在仓（ok=False 退出非 0）")
    vi.add_argument("--path", default=None, help="卷路径（覆盖默认卷）")
    vi.add_argument("--pack", default=None, help="行业包叶名（取包卷）")
    vi.set_defaults(func=cmd_webindex)

    # 批 65：记忆库运维（compact／stats／verify），末行单行 JSON。
    # 批 84：加 `add`／`list`——不经过会话也能写／读 project scope（开工前用）。
    p = sub.add_parser("memory", help="记忆库：add／list／compact／stats／verify／quarantine／promote")
    mp = p.add_subparsers(dest="memory_op", required=True)

    def _mem_common(sp):
        sp.add_argument("--workspace", default=None,
                        help="工作区（project scope 落 <工作区>/.sih/；缺省＝当前目录）")
        sp.add_argument("--scope", default=None,
                        help="agent＝跨项目代理经验；project＝本项目；user＝跨项目偏好"
                             "（闭集，非法值由设备拒）")

    ma = mp.add_parser("add", help="追加一条记忆（可开工前写 project scope，不经过会话）")
    _mem_common(ma)
    ma.add_argument("--text", required=True, help="记忆正文（空串拒）")
    ma.add_argument("--kind", default=None,
                    help="pref／fact／rule／lesson（缺省 lesson）")
    ma.add_argument("--confidence", default=None, help="0–1（缺省 0.6）")
    ma.add_argument("--source", default="raw:manual",
                    help="来源标记（缺省 raw:manual）")
    ma.set_defaults(func=cmd_memory)

    ml = mp.add_parser("list", help="列记忆（scope 省略＝三档合并按分数取前 k）")
    _mem_common(ml)
    ml.add_argument("--k", default=20, type=int, help="最多几条（缺省 20）")
    ml.set_defaults(func=cmd_memory)

    mc = mp.add_parser("compact", help="合并快照＋WAL，归档并清空 WAL")
    _mem_common(mc)
    mc.set_defaults(func=cmd_memory)
    ms = mp.add_parser("stats", help="各 scope 条数／均分／WAL 水位／归档数")
    ms.add_argument("--workspace", default=None,
                    help="工作区（缺省＝当前目录；project scope 看这里）")
    ms.add_argument("--scope", default="", help="只看这一档（省略＝三档）")
    ms.set_defaults(func=cmd_memory)
    mv = mp.add_parser("verify", help="按压缩件 sha16 解压复核")
    mv.add_argument("--archive", required=True, help="compact 回执里的 archive_sha16")
    mv.add_argument("--workspace", default=None,
                    help="工作区（缺省＝当前目录）")
    mv.add_argument("--scope", default="", help="只看这一档（省略＝跨档找）")
    mv.set_defaults(func=cmd_memory)
    mq = mp.add_parser("quarantine", help="列隔离待审记忆（不进活跃召回）")
    _mem_common(mq)
    mq.set_defaults(func=cmd_memory)
    mpr = mp.add_parser("promote", help="可信转正一条隔离记忆")
    _mem_common(mpr)
    mpr.add_argument("--id", required=True, help="隔离记录 id")
    mpr.add_argument("--source", default="raw:manual", help="转正人/来源标记")
    mpr.set_defaults(func=cmd_memory)

    # 批 70：知识包新鲜度——status／update／confirm（用前或显式命令才探，无守护进程）。
    p = sub.add_parser("pack", help="知识包：status／update／confirm")
    pp = p.add_subparsers(dest="pack_op", required=True)
    ps = pp.add_parser("status", help="按 TTL 判 fresh|stale|unknown（抽样探活）")
    ps.add_argument("--pack", required=True, help="源名（sources/<name>/source.toml）")
    ps.add_argument("--root", dest="pack_root", default=None,
                    help="数据根（含 sources/ 与 domains/）")
    ps.add_argument("--no-probe", action="store_true", help="只按 TTL 判，不发探活请求")
    ps.add_argument("--sample-rate", type=float, default=None,
                    help="覆盖抽样率（默认取 refresh.sample_rate）")
    ps.set_defaults(func=cmd_pack)

    pu = pp.add_parser("update", help="增量更新：只重抓变了／新增的页")
    pu.add_argument("--pack", required=True, help="源名")
    pu.add_argument("--root", dest="pack_root", default=None)
    pu.add_argument("--auto", action="store_true", help="自动更新（不绕过法规确认闸）")
    pu.set_defaults(func=cmd_pack)

    pc = pp.add_parser("confirm", help="人签确认（法规类更新前先跑）")
    pc.add_argument("--pack", required=True, help="源名")
    pc.add_argument("--root", dest="pack_root", default=None)
    pc.add_argument("--by", required=True, help="谁签")
    pc.add_argument("--note", required=True, help="为什么签")
    pc.set_defaults(func=cmd_pack)
    return parser


def cmd_pack(args) -> int:
    """批 70：包清单版本／TTL 探活／增量更新／人签确认。"""
    from . import domainpacks, freshpack

    try:
        source = domainpacks.load_source(args.pack, args.pack_root)
        if args.pack_op == "status":
            transport = None if args.no_probe else freshpack.HttpTransport(
                timeout=float((getattr(source, "fetch", {}) or {}).get(
                    "timeout_s", 15)))
            row = freshpack.status(source, transport=transport,
                                   sample_rate=args.sample_rate)
            print("source            ttl  age_days  mode              "
                  "sampled  changed  verdict")
            print(freshpack.status_line(row))
            _emit("ok", row)
            return 0
        if args.pack_op == "update":
            event = freshpack.update(source, auto=bool(args.auto))
            _emit("ok", event)
            return 0
        event = freshpack.confirm(source, args.by, args.note)
        _emit("ok", event)
        return 0
    except domainpacks.DomainPackError as exc:
        print(f"出错：{exc}", file=sys.stderr)
        _emit("error", {"error": str(exc), "code": exc.code, "op": args.pack_op})
        return 2
    except freshpack.FreshpackError as exc:
        print(f"出错：{exc}", file=sys.stderr)
        _emit("error", {"error": str(exc), "code": exc.code, "op": args.pack_op})
        return 1 if exc.code == "confirmation_required" else 2


def _memory_workspace(args) -> Path:
    """批 84：project scope 的工作区——显式 `--workspace` > 当前目录。

    旧子命令（compact／verify）没有 `--workspace` 时仍走全局 `--root`，保持
    批 65 的旧用法；`add`／`list`／`stats` 缺省看当前目录（开工前就在仓里跑）。
    """
    explicit = getattr(args, "workspace", None)
    if explicit:
        return Path(explicit).expanduser().resolve()
    if getattr(args, "memory_op", "") in ("add", "list", "stats"):
        return Path.cwd().resolve()
    return Path(args.root)


def _ensure_sih_gitignored(workspace: Path) -> bool:
    """工作区有 `.gitignore` 且没忽略 `.sih/` 时补一行（只补这一条）。"""
    path = Path(workspace) / ".gitignore"
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    for line in text.splitlines():
        if line.strip() in (".sih/", ".sih", "/.sih/"):
            return False
    try:
        sep = "" if not text or text.endswith("\n") else "\n"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(sep + ".sih/\n")
    except OSError:
        return False
    return True


def _memory_cli_confidence(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise devmod.DeviceError(
            f"memory 的 confidence 须为数字：{value!r}") from exc


def cmd_memory(args) -> int:
    """记忆库：add／list／compact／stats／verify（末行单行 JSON）。

    批 84：`add` 与 `list` 不经过会话——别人刚 clone 下来可以先记 project 约定，
    再开会话；开仓时 `.sih/` 随工作区带过去（engine._sync_project_memory）。
    """
    root = _memory_workspace(args)
    try:
        op = args.memory_op
        if op == "add":
            scope = args.scope or "project"
            if not root.is_dir():
                raise devmod.DeviceError(f"工作区不存在：{root}")
            detail = devmod.memory(
                root, "append", scope, text=args.text, kind=args.kind,
                confidence=_memory_cli_confidence(args.confidence),
                source=args.source)
            detail = dict(detail, workspace=str(root),
                          path=str(devmod._memory_wal_path(root, scope)))
            if scope == "project":
                detail["gitignore_added"] = _ensure_sih_gitignored(root)
        elif op == "list":
            k = int(args.k)
            if k < 1:
                raise devmod.DeviceError(f"memory 的 k 必须 ≥ 1：{k}")
            scopes = [args.scope] if args.scope else list(devmod.MEMORY_SCOPES)
            results = []
            for scope in scopes:
                read = devmod.memory(root, "read", scope, text="", k=k)
                results.extend(read["results"])
            results.sort(key=lambda row: (-float(row.get("score") or 0.0),
                                         str(row.get("id") or "")))
            results = results[:k]
            detail = {"action": "list", "scope": args.scope or "all",
                      "k": k, "workspace": str(root),
                      "count": len(results), "results": results}
        elif op == "stats":
            detail = devmod.memory(root, "stats", args.scope or "")
            detail = dict(detail, workspace=str(root))
        elif op == "compact":
            detail = devmod.memory(root, "compact", args.scope or "project")
        elif op == "quarantine":
            detail = devmod.memory(root, "quarantine_list", args.scope or "project")
        elif op == "promote":
            detail = devmod.memory(root, "promote", args.scope or "project",
                                   id=args.id, source=args.source)
        else:
            detail = devmod.memory(root, "verify", args.scope or "",
                                   archive=args.archive)
    except devmod.DeviceError as exc:
        _emit("error", {"error": str(exc), "op": args.memory_op})
        return 2
    _emit("ok", detail)
    return 0


def cmd_probe(args) -> int:
    """跑批前的健康探针（批 13）：给每家供应商发最小请求，报状态与延迟。

    为什么要它：429 是**上游过载**（服务端事实，body 写着 `[overloaded]`），不是本地
    配额。开跑前连探 `--times` 次全绿再开批，别拿“样本被 429 吃掉”当实验结论。
    直接走传输层（不经过渲染器契约）——探针只要确认链路通。

    批 62：探针**按 provider 行声明的 wire/stream 发请求**（openai 非流／openai SSE／
    anthropic 双态共用端口面那套协议翻译——探针不走另一条路，否则「探通了」不等于
    「跑得通」）。模型名**读 provider 行的 `model` 键**（此前那张硬编码映射表已退役：
    同一件事两本账，provider 行是唯一的账）。
    """
    from . import providers as providers_mod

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
        wire = str(row.get("wire") or providers_mod.WIRE_OPENAI)
        stream = bool(row.get("stream"))
        # 批 62：模型名读 provider 行（硬编码映射表退役）。
        model = args.model or str(row.get("model") or "")
        codes: list[str] = []
        secs: list[float] = []
        for _ in range(max(1, int(args.times))):
            url, headers, body, transport = providers_mod.probe_target(
                row, model, wire=wire, stream=stream,
                broker=getattr(eng, "broker", None), scope=str(name))
            t0 = time.time()
            try:
                transport(url, headers, body, timeout=60, _retry=0)
                codes.append("ok")
            except Exception as exc:  # noqa: BLE001 —— 探针不挑异常类型，报出来即可
                codes.append(str(exc)[:120])
                worst = "error"
            secs.append(round(time.time() - t0, 2))
        ok_n = sum(1 for c in codes if c == "ok")
        rows.append({"provider": name, "model": model,
                     "wire": wire, "stream": stream,
                     "base_url": str(row.get("base_url") or ""),
                     "status": "ok" if ok_n == len(codes) else "error",
                     "ok": f"{ok_n}/{len(codes)}", "seconds": secs,
                     "errors": [c for c in codes if c != "ok"][:3]})
    _emit(worst, {"rows": rows})
    return 0 if worst == "ok" else 1


def cmd_jobs(argv: list[str]) -> int:
    """总台作业位：`sih runtime jobs …` 原样转发给作业位件（py/desk_jobs.py）。

    台账落 ``<仓根>/.sia/desk-jobs/jobs.ndjson``（机器本地运行态，不入 git、不进 records/）；
    子命令 list（在跑作业现算读数）／kill <job_id>（按作业号取 pgid 掐整组）／sweep（追 lost）。
    """
    import desk_jobs  # noqa: PLC0415 引导件面（导入面已含 py/）
    import desk_wake  # noqa: PLC0415 仓根只从唤醒上下文取（不自己找）
    root = desk_wake.project_dir(Path(__file__))
    return desk_jobs.main(root, list(argv))


def cmd_bench(args) -> int:
    """题库命令面：`sih bench …` 原样转发给 runtime/bench/cli.py（判据不住这儿）。"""
    sys.path.insert(0, str(RUNTIME))
    from bench import cli as benchcli
    return benchcli.main(list(getattr(args, "bench_args", []) or []))


def cmd_grade(args) -> int:
    """官方判卷桥（批⑬）：引擎产补丁 → **官方 swebench 包原样判** → 读官方数出分。

    双轨制的判卷轨：我们只做数据面（抽终局 diff → 官方 predictions JSONL →
    调官方 harness → 回读官方 report JSON）。**零判卷语义复刻**——过没过由官方
    包说了算，成绩与全球榜单直接对表。

    退出码：0＝官方成绩单出得来；1＝官方判卷红／没补丁可交；2＝用法错。
    """
    sys.path.insert(0, str(RUNTIME))
    # 按名取模块（B023 审改：importlib.import_module 走 sys.modules 优先——
    # 考试面以「同名替身注入 sys.modules」替身判卷面（test_runtime_cli_grade 的
    # 既有契约）；from 包 import 属性的取法在替身注入后被包属性上的真模块遮住
    # （整套里判卷面真件先被 import 过＝属性已绑真件），主入口就会拿到真件。
    # 生产无注入时 import_module 与旧取法等价（同一模块、同一语义）。
    og = importlib.import_module("bench.swebench.official_grade")

    if getattr(args, "install", False):
        # 装包是考场机 ops 活（走真装；不代装、不悄悄装）。
        result = og.install_swebench(index_url=getattr(args, "index_url", "") or None)
        print(f"装官方包：{'成' if result['installed'] else '败'}"
              f"（{' '.join(result['argv'])}）")
        print(result["output"][-2000:])
        _emit("ok" if result["installed"] else "reject", result)
        return 0 if result["installed"] else 1

    source = str(getattr(args, "source", "") or "")
    if not source:
        print("用法：sih grade <成绩册或会话目录> --run-id R [--only smoke20]",
              file=sys.stderr)
        _emit("error", {"error": "缺成绩册／会话目录"})
        return 2

    want = og.resolve_instance_filter(getattr(args, "only", ""))
    work = Path(getattr(args, "work_dir", "") or str(og.DEFAULT_WORK_DIR))
    run_id = str(getattr(args, "run_id", "") or "")
    preds = Path(getattr(args, "predictions", "") or
                 (work / f"{run_id or 'run'}.predictions.jsonl"))
    made = og.make_predictions(source, preds,
                               model_name=getattr(args, "model_name", "") or None,
                               instance_ids=want)
    print(f"predictions：{made['out_path']}｜写入 {made['written']} 件"
          f"｜跳过 {len(made['skipped'])} 件（没交补丁＝官方口径自动 fail，不占行）")
    for row in made["skipped"][:20]:
        print(f"  跳过：{row.get('instance_id') or row.get('question') or '—'}"
              f"｜{row.get('reason')}")
    if made["written"] == 0:
        print("没有补丁可交——官方口径：这轮等于 0 分")
        _emit("reject", {"status": "no_predictions", **made})
        return 1

    dataset = str(getattr(args, "dataset", "") or og.DEFAULT_DATASET)
    from sihruntime import concurrency
    conc_policy = concurrency.load_policy()
    workers = concurrency.effective_workers(
        "bench", int(getattr(args, "max_workers", 4) or 4), conc_policy)
    run = og.run_official(preds, dataset_name=dataset, run_id=run_id,
                           max_workers=workers,
                           instance_ids=want, work_dir=work,
                           log_dir=getattr(args, "log_dir", "") or None,
                           local_dataset=getattr(args, "local_dataset", "") or None,
                           hf_endpoint=getattr(args, "hf_endpoint", "") or None)
    print(f"官方判卷：exit {run['returncode']}｜网络路 {run['network_route']}"
          f"｜数据集 {run['dataset_name']}")
    if run["returncode"] != 0:
        print(run["output"][-4000:])
        _emit("reject", run)
        return 1
    rep = og.read_report(run_id, made["instance_ids"], work_dir=work,
                         log_dir=getattr(args, "log_dir", "") or None)
    print(f"官方口径成绩单（run_id={run_id}）：resolved {rep['resolved_count']}"
          f"/{rep['total']}")
    for iid in sorted(rep["resolved"]):
        print(f"  {iid:<40} {'resolved' if rep['resolved'][iid] else 'unresolved'}")
    if rep["unjudged"]:
        print(f"未判清单（官方报告里没有这些题）：{'、'.join(rep['unjudged'])}")
    detail = {"run_id": run_id, "predictions": made["out_path"],
              "written": made["written"], "resolved_count": rep["resolved_count"],
              "total": rep["total"], "unjudged": rep["unjudged"],
              "resolved": rep["resolved"], "report_path": rep["report_path"],
              "network_route": run["network_route"], "argv": run["argv"],
              "official": rep["official"]}
    _emit("ok", detail)
    return 0


def cmd_trace(args) -> int:
    """会话逐环验证器（批⑥）——机械重建每一步的模型可见事实。

    文本照旧打 stdout；`--json` 只**加**一份同构 JSON（末行），不减文本。
    退出码：0＝审计跑完；1＝审计跑完但**有断链**（送达链没全通）；
    2＝用法错／会话目录读不了。
    """
    from . import trace

    mode = "chain"
    if getattr(args, "deaths", False):
        mode = "deaths"
    elif str(getattr(args, "grep", "") or ""):
        mode = "grep"
    elif getattr(args, "turn", None) is not None:
        mode = "turn"
    elif getattr(args, "turns", False):
        mode = "turns"
    out = trace.run(args.session_dir, mode=mode,
                    turn=getattr(args, "turn", None),
                    grep_text=str(getattr(args, "grep", "") or ""))
    for line in out["text"]:
        print(line)
    detail = out["json"]
    if getattr(args, "json", False):
        _emit("ok", detail)
    if mode == "chain":
        rows = (detail.get("chain") or {}).get("rows") or []
        broken = [r for r in rows if not r.get("delivered")]
        return 1 if broken else 0
    return 0


def main(argv: list[str] | None = None) -> int:
    early = list(sys.argv[1:] if argv is None else argv)
    if early and early[0] == "jobs":
        # R40-W5-deskb 一期：总台作业位（list／kill／sweep）——台账与判据住 py/desk_jobs.py。
        return cmd_jobs(early[1:])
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
