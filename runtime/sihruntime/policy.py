"""代理与小队计划（数据件，不写死在代码里）。

代理＝组件（ONT-10 三件齐的精神）：章程（charter，职责与禁区）＋参数（模型/预算/轮数）
＋验收（gate 在计划里挂）。计划＝装配册：谁先干、谁依赖谁。

加载即验，坏件即拒（fail-closed）。
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from .devices import PLATES


class PolicyError(Exception):
    pass


def _load_toml(path: Path) -> dict:
    try:
        return tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"读不了政策件 {path}：{exc}") from exc


def load_agents(path: Path) -> dict[str, dict]:
    doc = _load_toml(path)
    agents: dict[str, dict] = {}
    for name, raw in doc.get("agent", {}).items():
        a = {"id": name, **raw}
        for key in ("charter", "provider", "tools", "budget", "max_turns"):
            if key not in a:
                raise PolicyError(f"代理 {name} 缺字段 {key}")
        if not str(a["charter"]).strip():
            raise PolicyError(f"代理 {name} 章程为空")
        if not a["tools"]:
            raise PolicyError(f"代理 {name} 没给工具")
        for tool in a["tools"]:
            if tool not in PLATES:
                raise PolicyError(f"代理 {name} 用了铭牌册外的工具：{tool}")
        budget = a["budget"]
        if not isinstance(budget, dict) or "calls" not in budget or "tokens" not in budget:
            raise PolicyError(f"代理 {name} 预算须含 calls 与 tokens")
        if "context_tokens" not in budget:
            raise PolicyError(f"代理 {name} 缺每轮上下文预算 context_tokens（CTX-14 预算须声明）")
        if (int(budget["calls"]) <= 0 or int(budget["tokens"]) <= 0
                or int(budget["context_tokens"]) <= 0):
            raise PolicyError(f"代理 {name} 预算必须为正")
        if int(a["max_turns"]) <= 0:
            raise PolicyError(f"代理 {name} max_turns 必须为正")
        agents[name] = a
    if not agents:
        raise PolicyError(f"{path} 里没有代理")
    return agents


def load_plan(path: Path, agents: dict[str, dict]) -> dict[str, dict]:
    doc = _load_toml(path)
    plans: dict[str, dict] = {}
    for name, raw in doc.get("plan", {}).items():
        steps = raw.get("step", [])
        if not steps:
            raise PolicyError(f"计划 {name} 没有步骤")
        seen: set[str] = set()
        for step in steps:
            for key in ("id", "agent"):
                if key not in step:
                    raise PolicyError(f"计划 {name} 有步骤缺 {key}")
            sid = step["id"]
            if sid in seen:
                raise PolicyError(f"计划 {name} 步骤重名：{sid}")
            seen.add(sid)
            if step["agent"] not in agents:
                raise PolicyError(f"计划 {name} 的步骤 {sid} 指向未知代理：{step['agent']}")
            for need in step.get("needs", []):
                if need not in {s["id"] for s in steps}:
                    raise PolicyError(f"计划 {name} 的步骤 {sid} 依赖不存在：{need}")
            if step.get("gate") not in (None, "tests_pass"):
                raise PolicyError(f"计划 {name} 的步骤 {sid} 挂了未知验收门：{step['gate']}")
            if "tool" in step:
                tool = step["tool"]
                if tool not in PLATES:
                    raise PolicyError(f"计划 {name} 的步骤 {sid} 用了铭牌册外的工具：{tool}")
                if tool not in agents[step["agent"]]["tools"]:
                    raise PolicyError(f"计划 {name} 的步骤 {sid}：{step['agent']} 没被授予 {tool}")
                if not isinstance(step.get("args", {}), dict):
                    raise PolicyError(f"计划 {name} 的步骤 {sid} 的 args 必须是表")
                if not isinstance(step.get("uses_proposal", False), bool):
                    raise PolicyError(f"计划 {name} 的步骤 {sid} 的 uses_proposal 必须是布尔")
        _check_acyclic(name, steps)
        plans[name] = {"id": name, "description": raw.get("description", ""),
                       "profile": str(raw.get("profile", "") or ""), "steps": steps}
    if not plans:
        raise PolicyError(f"{path} 里没有计划")
    return plans


def _check_acyclic(plan_name: str, steps: list[dict]) -> None:
    graph = {s["id"]: list(s.get("needs", [])) for s in steps}
    state: dict[str, int] = {}

    def visit(node: str) -> None:
        if state.get(node) == 1:
            raise PolicyError(f"计划 {plan_name} 有环：{node}")
        if state.get(node) == 2:
            return
        state[node] = 1
        for dep in graph[node]:
            visit(dep)
        state[node] = 2

    for node in graph:
        visit(node)
