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


def _load_constraints(plan_name: str, raw: dict) -> list[dict]:
    """计划上的约束段（批 16）：`[[plan.<id>.constraint]]` → [{id, text}]。

    约束是「进程规矩」的可审计数据件（几步内交卷／别重读／别长篇），装配时
    由运行时作为 `kind="project-rule"` 小节注入。这里只做形状校验并把规范化
    后的表交出去——注入策略不在这里私设。
    """
    rows = raw.get("constraint", [])
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise PolicyError(f"计划 {plan_name} 的 constraint 须是条目数组")
    out: list[dict] = []
    seen: set[str] = set()
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise PolicyError(f"计划 {plan_name} 第 {i} 条约束不是表")
        cid = str(row.get("id", "")).strip()
        text = str(row.get("text", "")).strip()
        if not cid:
            raise PolicyError(f"计划 {plan_name} 第 {i} 条约束缺 id")
        if not text:
            raise PolicyError(f"计划 {plan_name} 的约束 {cid} 缺 text")
        if cid in seen:
            raise PolicyError(f"计划 {plan_name} 的约束 id 重复：{cid}")
        seen.add(cid)
        out.append({"id": cid, "text": text})
    return out


def load_plan(path: Path, agents: dict[str, dict]) -> dict[str, dict]:
    doc = _load_toml(path)
    plans: dict[str, dict] = {}
    for name, raw in doc.get("plan", {}).items():
        steps = raw.get("step", [])
        constraints = _load_constraints(name, raw)
        if not steps and not constraints:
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
        # 批 19：测试节点选择器（空格分隔的 pytest 节点参数，如
        # "tests/test_x.py::test_a tests/test_x.py::test_b"）。空串＝跑整个项目
        # （旧行为不变）。环境变量 SIH_TEST_SELECTOR 优先于这里。
        selector = raw.get("test_selector", "")
        if not isinstance(selector, str):
            raise PolicyError(f"计划 {name} 的 test_selector 必须是字符串")
        plans[name] = {"id": name, "description": raw.get("description", ""),
                       "profile": str(raw.get("profile", "") or ""), "steps": steps,
                       "constraints": constraints,
                       "test_selector": selector.strip()}
    if not plans:
        raise PolicyError(f"{path} 里没有计划")
    return plans


#: 任务类别（批 22）数据件的合法字段集。多一个字段就是坏件——不允许「顺手塞元数据」。
#: 批 26：新增可选 `require_sign_for_effects`（副作用须人签的政策开关，缺省 false）。
TASK_FIELDS = frozenset({"description", "plan", "profile", "gate", "command",
                         "require_sign_for_effects"})


def load_tasks(path: Path, plans: dict[str, dict], profiles: dict[str, dict],
               gate_names) -> dict[str, dict]:
    """`agents/tasks.toml` → {类别名: 定义}，加载即验（失败关闭）。

    任务类别是「接缝」不是能力：它只把 计划／预算档（profile）／判据（gate）
    绑成一个名字。**未知字段、未知 plan／profile／gate 一律拒**；`gate="command"`
    必须给 `command`。文件不存在＝本仓没有类别表（空表），不凭空造默认。
    """
    path = Path(path)
    if not path.exists():
        return {}
    doc = _load_toml(path)
    known_gates = {str(g) for g in gate_names}
    tasks: dict[str, dict] = {}
    for name, raw in (doc.get("task") or {}).items():
        if not isinstance(raw, dict):
            raise PolicyError(f"任务类别 {name} 不是表")
        unknown = sorted(set(raw) - TASK_FIELDS)
        if unknown:
            raise PolicyError(f"任务类别 {name} 有未知字段：{'、'.join(unknown)}")
        for key in ("description", "plan", "profile", "gate"):
            if key not in raw or not str(raw[key]).strip():
                raise PolicyError(f"任务类别 {name} 缺字段 {key}")
        plan = str(raw["plan"]).strip()
        if plan not in plans:
            raise PolicyError(f"任务类别 {name} 指向未知计划：{plan}")
        profile = str(raw["profile"]).strip()
        if profile not in profiles:
            raise PolicyError(f"任务类别 {name} 指向未知预算档：{profile}")
        gate = str(raw["gate"]).strip()
        if gate not in known_gates:
            raise PolicyError(f"任务类别 {name} 指向未知判据：{gate}")
        command = raw.get("command")
        if command is not None and not isinstance(command, str):
            raise PolicyError(f"任务类别 {name} 的 command 必须是字符串")
        if gate == "command" and not str(command or "").strip():
            raise PolicyError(f"任务类别 {name} 用 command 判据但没给 command")
        # 批 26：副作用须人签开关。缺省 false；显式给就必须是布尔（"true"／1 都拒）。
        sign_flag = raw.get("require_sign_for_effects", False)
        if not isinstance(sign_flag, bool):
            raise PolicyError(
                f"任务类别 {name} 的 require_sign_for_effects 必须是布尔")
        tasks[name] = {
            "description": str(raw["description"]).strip(),
            "plan": plan,
            "profile": profile,
            "gate": gate,
            "command": str(command).strip() if command else "",
            "require_sign_for_effects": sign_flag,
        }
    return tasks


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
