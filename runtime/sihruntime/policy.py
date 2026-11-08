"""代理与小队计划（数据件，不写死在代码里）。

代理＝组件（ONT-10 三件齐的精神）：章程（charter，职责与禁区）＋参数（模型/预算/轮数）
＋验收（gate 在计划里挂）。计划＝装配册：谁先干、谁依赖谁。

加载即验，坏件即拒（fail-closed）。
"""
from __future__ import annotations

import json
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
                       "test_selector": selector.strip(),
                       # 批 48：产物截止轮（0＝关；缺省不写键，由引擎按默认 15 兜底）。
                       "artifact_deadline_turn": _optional_int(
                           raw, "artifact_deadline_turn", f"计划 {name}", minimum=0)}
    if not plans:
        raise PolicyError(f"{path} 里没有计划")
    return plans


#: 任务类别（批 22）数据件的合法字段集。多一个字段就是坏件——不允许「顺手塞元数据」。
#: 批 29A 加 `tool_specs`（外部工具表文件）／`tool_specs_inline`（内联同形 JSON）：
#: 由任务类别决定「发给模型的工具菜单」，不再只认写死的 bugfix 16 件。
#: 批 26 加 `require_sign_for_effects`（副作用须人签的政策开关，缺省 false）。
TASK_FIELDS = frozenset({"description", "plan", "profile", "gate", "command",
                         "tool_specs", "tool_specs_inline", "reasoning_effort",
                         "require_sign_for_effects",
                         # 批 48：产物截止轮（0＝关）与轮数覆盖（不覆盖预算）。
                         "artifact_deadline_turn", "max_turns_override",
                         # 批 51：产物清单（路径＋最小字节数）。
                         "required_artifacts"})

#: 批 32：任务类别可声明的思考档位（与 providers.REASONING_EFFORTS 同集；此处
#: 复制一份是为了让数据件校验不依赖模型端口模块——两处取值必须一致，测试盯着）。
REASONING_EFFORTS = frozenset({"low", "medium", "high"})


def _optional_int(raw: dict, key: str, where: str, *, minimum: int,
                  maximum: int | None = None) -> int | None:
    """可选整数字段（批 48）：缺省 None；布尔不是整数，显式拒。"""
    value = raw.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise PolicyError(f"{where} 的 {key} 必须是整数")
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"[{minimum}, {maximum}]" if maximum is not None else f">= {minimum}"
        raise PolicyError(f"{where} 的 {key} 越界：{value}（须 {bound}）")
    return value


def _validate_required_artifacts(raw, where: str) -> list[dict] | None:
    """产物清单校验（批 51，失败关闭）。

    形状：`[{path = "相对工作区路径", min_bytes = 0}, …]`。字段闭集只许这两个；
    `path` 非空、不得绝对、不得用 `..` 越出工作区；`min_bytes` 为 ≥0 的整数。
    返回归一化后的清单（path 去冗余段）；没声明＝None。
    """
    value = raw.get("required_artifacts")
    if value is None:
        return None
    if not isinstance(value, list):
        raise PolicyError(f"{where} 的 required_artifacts 必须是数组")
    rows: list[dict] = []
    seen: set[str] = set()
    for idx, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise PolicyError(f"{where} 的 required_artifacts 第 {idx} 项不是表")
        unknown = sorted(set(item) - {"path", "min_bytes"})
        if unknown:
            raise PolicyError(
                f"{where} 的 required_artifacts 第 {idx} 项有未知字段："
                f"{'、'.join(unknown)}")
        path = item.get("path")
        if not isinstance(path, str) or not path.strip():
            raise PolicyError(f"{where} 的 required_artifacts 第 {idx} 项 path 为空")
        raw_path = path.strip()
        if Path(raw_path).is_absolute():
            raise PolicyError(
                f"{where} 的 required_artifacts 第 {idx} 项 path 不得为绝对路径：{raw_path}")
        parts: list[str] = []
        for part in Path(raw_path).parts:
            if part in ("", "."):
                continue
            if part == "..":
                if not parts:
                    raise PolicyError(
                        f"{where} 的 required_artifacts 第 {idx} 项 path 越界：{raw_path}")
                parts.pop()
            else:
                parts.append(part)
        norm = "/".join(parts)
        if not norm:
            raise PolicyError(f"{where} 的 required_artifacts 第 {idx} 项 path 为空")
        if norm in seen:
            raise PolicyError(
                f"{where} 的 required_artifacts 里路径重复：{norm}")
        seen.add(norm)
        min_bytes = item.get("min_bytes", 0)
        if isinstance(min_bytes, bool) or not isinstance(min_bytes, int):
            raise PolicyError(
                f"{where} 的 required_artifacts 第 {idx} 项 min_bytes 必须是整数")
        if min_bytes < 0:
            raise PolicyError(
                f"{where} 的 required_artifacts 第 {idx} 项 min_bytes 越界：{min_bytes}")
        rows.append({"path": norm, "min_bytes": min_bytes})
    return rows


def _validate_tool_specs(specs, where: str) -> None:
    """外部工具表形状校验（失败关闭）：OpenAI `[{"type":"function","function":…}]`。

    只验**发得出去**所需的最少形状：条目是表、type 是 function、function 里有
    非空 name；名字不许重复（重复会让适配器分不清该调哪个）。参数 schema 原样
    放行——那是任务方的契约，运行时不改写。
    """
    if not isinstance(specs, list):
        raise PolicyError(f"{where} 的 tool_specs 必须是数组")
    seen: set[str] = set()
    for i, row in enumerate(specs, 1):
        if not isinstance(row, dict):
            raise PolicyError(f"{where} 的 tool_specs 第 {i} 项不是表")
        if row.get("type") != "function":
            raise PolicyError(f"{where} 的 tool_specs 第 {i} 项 type 须是 function")
        fn = row.get("function")
        if not isinstance(fn, dict):
            raise PolicyError(f"{where} 的 tool_specs 第 {i} 项缺 function 表")
        name = fn.get("name")
        if not isinstance(name, str) or not name.strip():
            raise PolicyError(f"{where} 的 tool_specs 第 {i} 项 function.name 为空")
        if name in seen:
            raise PolicyError(f"{where} 的 tool_specs 里工具名重复：{name}")
        seen.add(name)


def _load_tool_specs_file(base: Path, rel: str, task: str) -> list[dict]:
    """读任务类别指向的工具表文件（相对 tasks.toml 所在目录，越界即拒）。

    加载即验、失败关闭：文件缺失／不是 JSON／形状不对都在**建 Engine 时**抛，
    不拖到第一轮模型调用才炸（那时账上已经开了档，更难收拾）。
    """
    rel_path = Path(rel)
    if rel_path.is_absolute():
        raise PolicyError(f"任务类别 {task} 的 tool_specs 必须是相对路径：{rel}")
    base_dir = Path(base).resolve()
    target = (base_dir / rel_path).resolve()
    if target != base_dir and base_dir not in target.parents:
        raise PolicyError(f"任务类别 {task} 的 tool_specs 越出任务目录：{rel}")
    if not target.is_file():
        raise PolicyError(f"任务类别 {task} 的 tool_specs 文件不存在：{rel}（失败关闭）")
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PolicyError(f"任务类别 {task} 的 tool_specs 不是合法 JSON：{rel}：{exc}") from exc
    _validate_tool_specs(doc, f"任务类别 {task}")
    return doc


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
        # 批 29A：外部工具表（文件或内联，二选一；都给＝坏件）。
        spec_file = raw.get("tool_specs")
        spec_inline = raw.get("tool_specs_inline")
        if spec_file is not None and spec_inline is not None:
            raise PolicyError(f"任务类别 {name} 同时给了 tool_specs 与 tool_specs_inline")
        specs: list[dict] | None = None
        spec_source = ""
        if spec_file is not None:
            if not isinstance(spec_file, str) or not spec_file.strip():
                raise PolicyError(f"任务类别 {name} 的 tool_specs 必须是非空字符串路径")
            rel = spec_file.strip()
            specs = _load_tool_specs_file(path.parent, rel, name)
            spec_source = rel
        elif spec_inline is not None:
            _validate_tool_specs(spec_inline, f"任务类别 {name}")
            specs = spec_inline
            spec_source = "inline"
        # 批 32：思考档位（可选；给了就必须是低／中／高之一，未知值失败关闭）。
        effort = raw.get("reasoning_effort")
        if effort is not None and not isinstance(effort, str):
            raise PolicyError(f"任务类别 {name} 的 reasoning_effort 必须是字符串")
        effort = str(effort or "").strip()
        if effort and effort not in REASONING_EFFORTS:
            raise PolicyError(
                f"任务类别 {name} 的 reasoning_effort 不在可选集内：{effort!r}"
                f"（可选：{'、'.join(sorted(REASONING_EFFORTS))}）")
        # 批 26：副作用须人签开关。缺省 false；显式给就必须是布尔（"true"／1 都拒）。
        sign_flag = raw.get("require_sign_for_effects", False)
        if not isinstance(sign_flag, bool):
            raise PolicyError(
                f"任务类别 {name} 的 require_sign_for_effects 必须是布尔")
        # 批 48：「产物截止」轮（0＝关；缺省不声明，引擎按默认 15）与轮数覆盖
        # （覆盖工牌 max_turns，不覆盖预算——tokens／calls 仍按工牌）。
        deadline = _optional_int(raw, "artifact_deadline_turn",
                                 f"任务类别 {name}", minimum=0)
        max_turns_override = _optional_int(raw, "max_turns_override",
                                           f"任务类别 {name}", minimum=1)
        required_artifacts = _validate_required_artifacts(
            raw, f"任务类别 {name}")
        tasks[name] = {
            "description": str(raw["description"]).strip(),
            "plan": plan,
            "profile": profile,
            "gate": gate,
            "command": str(command).strip() if command else "",
            # None＝本类别不声明外部工具表（走内置白名单，旧请求体逐字节不变）。
            "tool_specs": specs,
            "tool_specs_source": spec_source,
            # 批 32：空串＝本类别不指定思考档位（走供应商默认）。
            "reasoning_effort": effort,
            "require_sign_for_effects": sign_flag,
            # 批 48：None＝本类别没声明（计划值／默认值兜底）。
            "artifact_deadline_turn": deadline,
            "max_turns_override": max_turns_override,
            # 批 51：None＝本类别没声明产物清单（不查件）。
            "required_artifacts": required_artifacts,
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
