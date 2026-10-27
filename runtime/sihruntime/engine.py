"""小队调度器（engine）——保姆级事件溯源。

一次「跑」＝从账本现算状态，往前推一步。账本是唯一事实源：
进程崩了、人签批到一半、第二天接着跑，都靠重放账本恢复。

fix_bug 计划（git 版）：
  investigate（写手提补丁）
  → apply（打进会话克隆的当前分支，沙箱内可回滚，自动）
  → verify（独立验收员跑测试）
  → commit（写历史，必须人签；审批绑树哈希）
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from . import context as ctxmod
from .artifacts import Artifacts
from .canon import canonical_json, sha16
from .gateway import ApprovalRequired, Gateway, Reject
from .ledger import Ledger
from .policy import load_agents, load_plan
from .providers import make_provider

RUNTIME = Path(__file__).resolve().parent.parent
DEFAULT_AGENTS = RUNTIME / "agents" / "agents.toml"
DEFAULT_PLAN = RUNTIME / "agents" / "plan.toml"
DEFAULT_DEMO = RUNTIME / ".playground" / "repo"


class EngineError(Exception):
    pass


class Session:
    def __init__(self, sdir: Path, artifacts: Artifacts):
        self.dir = Path(sdir)
        self.ledger = Ledger(self.dir / "ledger.ndjson")
        self.artifacts = artifacts
        self.work = self.dir / "work"


def spend_total(session: Session) -> int:
    """花费口径（AGT-14／CTX-10）：输入（装配面）＋输出（模型回）逐条相加，与 verify 同一本账。"""
    total = 0
    for ev in session.ledger.events:
        p = ev["payload"]
        if ev["type"] == "model.requested":
            total += int(p.get("input_tokens", 0))
        elif ev["type"] == "model.responded":
            total += int(p.get("output_tokens", p.get("tokens", 0)))
    return total


def fold(session: Session) -> dict:
    """把账本折叠成当前状态（不猜、不存倒表）。"""
    st = {
        "task": None, "plan": None, "base_commit": None, "branch": None, "arm": "D",
        "done_steps": [], "pending": None, "proposals": [],
        "evidence": [], "gate": None, "done": None,
        "history": {}, "started_steps": set(), "ctx_schema": None,
    }
    invoked: dict[tuple[str, str], dict] = {}
    requested: dict[str, dict] = {}
    granted: set[str] = set()

    for ev in session.ledger.events:
        t, p = ev["type"], ev["payload"]
        if t == "session.opened":
            st["task"], st["plan"] = p["task"], p["plan"]
            st["base_commit"], st["branch"] = p.get("base_commit"), p.get("branch")
            st["arm"] = p.get("arm", "D")
            st["ctx_schema"] = p.get("ctx_schema")
        elif t == "step.started":
            st["started_steps"].add(p["step"])
        elif t == "tool.invoked":
            if "args_ref" in p:
                try:
                    invoked[(p["actor"], p["args_hash"])] = session.artifacts.get(p["args_ref"])
                except Exception:
                    invoked[(p["actor"], p["args_hash"])] = {}
            else:
                invoked[(p["actor"], p["args_hash"])] = p.get("args", {})
        elif t == "tool.returned":
            args = invoked.get((p["actor"], p["args_hash"]), {})
            try:
                result = session.artifacts.get(p["out_hash"])
            except Exception:
                result = {}
            st["history"].setdefault(p["actor"], []).append({
                "tool": p["tool"], "args": args, "result": result, "out_hash": p["out_hash"],
            })
        elif t == "tool.rejected":
            args = invoked.get((p["actor"], p["args_hash"]), {})
            try:
                result = session.artifacts.get(p["out_hash"]) if p.get("out_hash") else \
                    {"error": p.get("detail", "")}
            except Exception:
                result = {"error": p.get("detail", "")}
            st["history"].setdefault(p["actor"], []).append({
                "tool": p["tool"], "args": args, "result": result, "out_hash": p["out_hash"],
            })
        elif t == "proposal.created":
            st["proposals"].append(p)
        elif t == "approval.requested":
            requested[p["action_hash"]] = p
        elif t == "approval.granted":
            granted.add(p["action_hash"])
        elif t == "step.finished":
            st["done_steps"].append(p["step"])
        elif t == "evidence.produced":
            st["evidence"].append(p)
        elif t == "gate.evaluated":
            st["gate"] = p
        elif t == "task.completed":
            st["done"] = "completed"
        elif t == "task.failed":
            st["done"] = "failed"

    for action_hash, req in requested.items():
        if action_hash not in granted:
            st["pending"] = req
            break
    return st


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=Path(cwd), capture_output=True,
                          text=True, timeout=60)
    if proc.returncode != 0:
        raise EngineError(f"git {' '.join(args)} 失败：{proc.stderr.strip()[:300]}")
    return proc.stdout.strip()


class Engine:
    def __init__(self, root: Path, agents_path: Path | None = None,
                 plans_path: Path | None = None, demo_src: Path | None = None,
                 provider_options: dict | None = None):
        self.root = Path(root)
        self.sessions_dir = self.root / ".sessions"
        self.agents = load_agents(Path(agents_path or DEFAULT_AGENTS))
        self.plans = load_plan(Path(plans_path or DEFAULT_PLAN), self.agents)
        self.source = Path(demo_src or DEFAULT_DEMO)
        self.provider_options = provider_options or {}
        self._providers: dict[str, object] = {}

    # ---- 会话生命周期 ----
    def create(self, task: str, plan_id: str | None = None,
               source: Path | None = None, arm: str = "D", ctx: bool = False) -> str:
        if arm not in ("B", "C", "D"):
            raise EngineError(f"运行时只支持 B/C/D 臂（A 臂走裸跑器）：{arm}")
        plan_id = plan_id or ("fix_bug_self" if arm == "B" else "fix_bug")
        if plan_id not in self.plans:
            raise EngineError(f"没有这个计划：{plan_id}")
        if not task.strip():
            raise EngineError("任务不能为空")
        src = Path(source or self.source).resolve()
        if not src.exists():
            raise EngineError(f"源头不存在：{src}（先跑 python3 bin/make-playground）")

        sid = "s" + sha16(f"{task}|{plan_id}|{time.time_ns()}")[:10]
        sdir = self.sessions_dir / sid
        sdir.mkdir(parents=True, exist_ok=False)
        is_git = (src / ".git").exists()
        if is_git:
            _git(sdir, "clone", "-q", str(src), "work")
            _git(sdir / "work", "config", "user.name", "sih-agent")
            _git(sdir / "work", "config", "user.email", "sih@localhost")
            base = _git(sdir / "work", "rev-parse", "HEAD")
            branch = f"sih/{sid}"
            _git(sdir / "work", "checkout", "-q", "-b", branch)
        else:
            shutil.copytree(src, sdir / "work",
                            ignore=shutil.ignore_patterns("__pycache__", ".git"))
            base, branch = None, None

        ledger = Ledger(sdir / "ledger.ndjson")
        opened = {
            "task": task, "plan": plan_id, "source": str(src),
            "base_commit": base, "branch": branch, "arm": arm,
        }
        if ctx:                                  # C3 实验臂显式开；旧臂原样（无 ctx_schema）
            opened["ctx_schema"] = "ctx@1"
        ledger.append("session.opened", opened)
        self.advance(sid)
        return sid

    def session(self, sid: str) -> Session:
        sdir = self.sessions_dir / sid
        if not sdir.is_dir():
            raise EngineError(f"没有这个会话：{sid}")
        return Session(sdir, Artifacts(sdir / "artifacts"))

    def sessions(self) -> list[dict]:
        out = []
        if not self.sessions_dir.is_dir():
            return out
        for sdir in sorted(self.sessions_dir.iterdir()):
            if not (sdir / "ledger.ndjson").is_file():
                continue
            s = Session(sdir, Artifacts(sdir / "artifacts"))
            st = fold(s)
            out.append({"id": sdir.name, "task": st["task"], "done": st["done"],
                        "pending": (st["pending"] or {}).get("approval_id"),
                        "branch": st["branch"], "arm": st["arm"]})
        return out

    def state(self, sid: str) -> dict:
        return fold(self.session(sid))

    # ---- 推进 ----
    def advance(self, sid: str, max_steps: int = 40) -> dict:
        for _ in range(max_steps):
            s = self.session(sid)
            st = fold(s)
            if st["done"] or st["pending"]:
                return st
            if st["gate"] and st["gate"]["verdict"] != "pass":
                self._finish(s, st)
                continue
            step = self._next_step(st)
            if step is None:
                self._finish(s, st)
                continue
            try:
                if "tool" in step:
                    self._run_tool_step(s, st, step)
                else:
                    self._run_agent(s, st, step)
            except ApprovalRequired:
                continue
            except Reject as exc:
                s.ledger.append("task.failed", {"rule": exc.rule, "reason": exc.detail})
        return fold(self.session(sid))

    def _next_step(self, st: dict) -> dict | None:
        done = set(st["done_steps"])
        steps = self.plans[st["plan"]]["steps"]
        for step in steps:
            if step["id"] in done:
                continue
            if all(need in done for need in step.get("needs", [])):
                return step
        return None

    def _gateway(self, s: Session, st: dict | None = None) -> Gateway:
        state = st or fold(s)
        arm = state.get("arm", "D")
        return Gateway(s.ledger, s.artifacts, self.agents, s.work,
                       allow_self_verify=(arm == "B"),
                       require_approval=(arm == "D"))

    def _provider(self, agent: dict):
        name = agent["provider"]
        options = dict(self.provider_options.get(name, {}))
        options.setdefault("model", agent.get("model", ""))
        key = name + "|" + canonical_json(options)
        if key not in self._providers:
            self._providers[key] = make_provider(name, **options)
        return self._providers[key]

    # ---- 代理步 ----
    def _run_agent(self, s: Session, st: dict, step: dict) -> None:
        agent = self.agents[step["agent"]]
        gw = self._gateway(s, st)
        provider = self._provider(agent)
        history = st["history"].get(agent["id"], [])
        if step["id"] not in st["started_steps"]:
            s.ledger.append("step.started", {"step": step["id"], "agent": agent["id"]})

        for turn in range(int(agent["max_turns"])):
            if st.get("ctx_schema") == "ctx@1":
                try:
                    built = ctxmod.assemble_for_turn(
                        agent=agent, task=st["task"], history=history,
                        session=s.dir.name, turn=turn, step=step["id"],
                        artifacts_dir=s.dir / "artifacts",
                        budget=int(agent["budget"]["context_tokens"]))
                except ctxmod.ContextError as exc:
                    s.ledger.append("task.failed", {"rule": "CTX-02", "reason": str(exc)})
                    return
                blob = built["blob"]
                ctx_ref = s.artifacts.put(blob)
                ctx_ev = s.ledger.append("context.assembled", {
                    "actor": agent["id"], "turn": turn, "step": step["id"],
                    "ctx_version": blob["ctx_version"], "ctx_ref": ctx_ref,
                    "kinds_version": blob["kinds_version"],
                    "estimator": blob["estimator"], "tokens": blob["tokens"],
                    "budget": blob["budget"], "sections": blob["sections"],
                    "dropped": blob["dropped"], "stale": [],
                })
                request = dict(built["request"])
                request["ctx_version"] = blob["ctx_version"]
                request["ctx_ref"] = ctx_ref
                response = gw.model_call(agent["id"], turn, provider, request,
                                         ctx=ctx_ev["payload"])
            else:
                request = {
                    "agent": agent["id"], "charter": agent["charter"],
                    "task": st["task"], "turn": turn, "step": step["id"],
                    "session": s.dir.name, "history": history,
                    "tools": agent["tools"],
                }
                # 旧臂也记输入估算（同一估算器口径）——否则 C 与 C3 的 tokens 不可比。
                estimate = ctxmod.est_tokens(canonical_json(request))
                request["estimate_tokens"] = estimate
                response = gw.model_call(agent["id"], turn, provider, request,
                                         ctx={"tokens": estimate,
                                              "token_source": "estimate"})

            if response.get("action") == "tool":
                result = gw.invoke(agent["id"], response["tool"], response.get("args", {}),
                                   turn=turn, step=step["id"])
                history.append({
                    "tool": response["tool"],
                    "args": response.get("args", {}),
                    "result": result,
                    "out_hash": s.artifacts.put(result),
                })
                st["history"][agent["id"]] = history
                continue

            self._on_final(s, st, step, agent, response, history, gw)
            return
        # 轮数用尽：如果这是挂门的验收步、且测试已经真跑过，就按最后一次测试结果收口，
        # 不让模型的啰嗦把整单活判死。
        if step.get("gate"):
            runs = [h for h in history if h["tool"] == "run_tests"]
            if runs:
                verdict = "pass" if runs[-1]["result"].get("passed") else "fail"
                self._on_final(s, st, step, agent, {
                    "text": "达到轮数上限，按最后一次测试结果判定。", "verdict": verdict,
                }, history, gw)
                return
        s.ledger.append("task.failed", {
            "rule": "AGT-07", "reason": f"{agent['id']} 超过最大轮数",
        })

    def _on_final(self, s: Session, st: dict, step: dict, agent: dict,
                  response: dict, history: list, gw: Gateway) -> None:
        proposals = [h for h in history if h["tool"] == "propose_patch"]
        if proposals:
            prop = proposals[-1]["result"]
            artifact = s.artifacts.put(prop)
            s.ledger.append("proposal.created", {
                "step": step["id"], "path": prop["path"], "artifact": artifact,
                "old_sha": prop["old_sha"], "new_sha": prop["new_sha"],
                "diff_sha": sha16(prop.get("diff", "")),
            })

        gate = step.get("gate")
        if gate:
            verdict = response.get("verdict")
            if verdict is None:
                reports = [h for h in history if h["tool"] == "report_verdict"]
                if reports:
                    verdict = reports[-1]["result"].get("verdict")
            if verdict is None:
                runs = [h for h in history if h["tool"] == "run_tests"]
                if runs:
                    verdict = "pass" if runs[-1]["result"].get("passed") else "fail"
            verdict = verdict or "unknown"
            refs = [h["out_hash"] for h in history if h["tool"] == "run_tests"]
            subject = self._subject_agent(st, step)
            evidence_id = gw.record_evidence(agent["id"], gate, verdict, subject, refs)
            gw.evaluate_gate(gate, verdict, [evidence_id])

        s.ledger.append("step.finished", {
            "step": step["id"], "agent": agent["id"],
            "final": (response.get("text") or "")[:200],
        })

    def _subject_agent(self, st: dict, step: dict) -> str:
        if not st["proposals"]:
            return ""
        produced_step = st["proposals"][-1]["step"]
        for planned in self.plans[st["plan"]]["steps"]:
            if planned["id"] == produced_step:
                return planned["agent"]
        return ""

    # ---- 工具步（不经过模型：落盘、提交、回滚）----
    def _run_tool_step(self, s: Session, st: dict, step: dict) -> None:
        gw = self._gateway(s, st)
        agent_id = step["agent"]
        tool = step["tool"]
        args = dict(step.get("args", {}))

        if step.get("uses_proposal"):
            if not st["proposals"]:
                s.ledger.append("task.failed", {"rule": "AGT-03", "reason": "没有可落盘的补丁"})
                return
            prop = s.artifacts.get(st["proposals"][-1]["artifact"])
            args.update({
                "path": prop["path"],
                "expected_old_sha": prop["old_sha"],
            })
            if prop.get("kind") == "replace":
                args.update({"old": prop.get("old"), "new": prop.get("new")})
            else:
                args["new_content"] = prop["new_content"]

        if tool == "git_commit":
            tree = gw.invoke(agent_id, "git_tree", {}, step=step["id"])["tree"]
            message = str(args.get("message", "fix: {task}")).format(
                task=st["task"], session=s.dir.name)
            args = {"message": message, "tree": tree}

        result = gw.invoke(agent_id, tool, args, step=step["id"])
        if result.get("rejected"):
            s.ledger.append("task.failed", {
                "rule": "AGT-03", "reason": result.get("error", "工具失败"),
            })
            return
        s.ledger.append("step.finished", {
            "step": step["id"], "agent": agent_id,
            "final": self._result_text(tool, result),
        })

    @staticmethod
    def _result_text(tool: str, result: dict) -> str:
        if tool == "apply_patch":
            return f"已落盘 {result.get('path')}（{result.get('new_sha')}）"
        if tool == "git_commit":
            return f"已提交 {result.get('commit', '')[:12]}（{result.get('branch')}）"
        if tool == "git_rollback":
            return f"已回滚到 {result.get('reset_to', '')[:12]}"
        return json.dumps(result, ensure_ascii=False)[:180]

    def _finish(self, s: Session, st: dict) -> None:
        if st["done"]:
            return
        gate = st["gate"]
        evidence_pass = any(e["verdict"] == "pass" for e in st["evidence"])
        if gate and (gate["verdict"] != "pass" or not evidence_pass):
            s.ledger.append("task.failed", {
                "rule": "AGT-08", "reason": "验收未过（门或证据不是 pass）",
            })
            return
        tokens = spend_total(s)
        calls = sum(1 for ev in s.ledger.events if ev["type"] == "tool.invoked")
        s.ledger.append("task.completed", {
            "steps": list(st["done_steps"]), "tokens": tokens, "tool_calls": calls,
        })

    # ---- 人签 ----
    def approve(self, sid: str, approval_id: str, by: str, reason: str,
                resume: bool = True) -> dict:
        s = self.session(sid)
        gw = self._gateway(s)
        gw.grant(approval_id, by, reason)
        if resume:
            self.advance(sid)
        return fold(self.session(sid))

    # ---- 回滚 ----
    def rollback(self, sid: str) -> dict:
        s = self.session(sid)
        st = fold(s)
        base = st.get("base_commit")
        if not base:
            raise EngineError("这个会话没有 git 起点，回滚不了")
        gw = self._gateway(s)
        result = gw.invoke("applier", "git_rollback", {"target": base}, step="rollback")
        s.ledger.append("session.rolled_back", {"target": base, "head": result["head"]})
        return fold(s)

    # ---- 重放与体检 ----
    def replay(self, sid: str) -> dict:
        s = self.session(sid)
        ok = s.ledger.verify()
        problems = [] if ok else ["哈希链对不上"]
        for ev in s.ledger.events:
            if ev["type"] == "tool.returned":
                try:
                    s.artifacts.get(ev["payload"]["out_hash"])
                except Exception as exc:
                    ok = False
                    problems.append(f"物件缺失/不符：{exc}")
            if ev["type"] == "proposal.created":
                try:
                    s.artifacts.get(ev["payload"]["artifact"])
                except Exception as exc:
                    ok = False
                    problems.append(f"补丁物件缺失/不符：{exc}")
        budgets = {name: int(a["budget"]["tokens"]) for name, a in self.agents.items()}
        problems += ctxmod.verify_session(s, budgets)
        if problems:
            ok = False
        text = (s.dir / "ledger.ndjson").read_text(encoding="utf-8")
        if text != s.ledger.render():
            ok = False
            problems.append("账本字节与规范渲染不一致")
        try:
            fold(s)
        except Exception as exc:  # noqa: BLE001
            ok = False
            problems.append(f"折叠失败：{exc}")
        return {"ok": ok, "events": len(s.ledger.events), "head": s.ledger.head,
                "problems": problems}
