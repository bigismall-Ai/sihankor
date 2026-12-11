#!/usr/bin/env python3
"""小模型显式状态穷举检验器（model-check）——从初始状态按动作展开到界内全部可达状态，每状态判规则，发现违反即记最短路径。

用法：
    python3 sih model-check --model <模型件> --out <输出目录> [--arm <臂名>]
                            [--max-depth N] [--max-states N]

模型件＝一个 Python 文件，暴露 ``MODELS``（臂名→模型字典）或 ``MODEL``（单臂模型字典）；
本件只求值，不私设任何具体模型的规则（形制见 SPEC.md）。
输出：``--out`` 目录下写 ``state-graph.mmd``（Mermaid 状态图）与 ``report.md``（文字报告，
每条被违反的规则给最短路径）；stdout 末行单行 JSON（tool/status/detail/forms_pending）。
退出码：0＝界内无违反；1＝有违反；2＝用法／装载错。
"""
from __future__ import annotations

import importlib.util
import itertools
import json
import sys
from pathlib import Path

TOOL = "model-check"
VERSION = "model-check@2026-12-11"

GRAPH_FILE_NAME = "state-graph.mmd"
REPORT_FILE_NAME = "report.md"

STATUS_OK = "ok"
STATUS_VIOLATION = "violation"
STATUS_ERROR = "reject"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False, sort_keys=True))
    return code


def usage() -> int:
    print(__doc__.strip())
    return emit("usage", "用法见本件头注释", 2)


# ─────────────────────── 模型装载 ───────────────────────

def load_declaration(path: Path) -> dict:
    """按文件位置装载模型件，返回 ``{臂名: 模型}``（单臂件也折成一条臂）。"""
    if not path.is_file():
        raise ValueError(f"模型件缺件：{path}")
    spec = importlib.util.spec_from_file_location("model_declaration", str(path))
    if spec is None or spec.loader is None:
        raise ValueError(f"模型件装载不成：{path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    models = getattr(module, "MODELS", None)
    if isinstance(models, dict) and models:
        return dict(models)
    single = getattr(module, "MODEL", None)
    if isinstance(single, dict) and single:
        return {str(single.get("name") or "model"): single}
    raise ValueError("模型件既无 MODELS 也无 MODEL（形制见 SPEC.md）")


def check_shape(model: dict) -> list[str]:
    """模型形制机械校验（缺件即拒，不猜）。"""
    problems: list[str] = []
    for key in ("name", "vars", "init", "actions", "invariants"):
        if key not in model:
            problems.append(f"模型缺键 {key}")
    if problems:
        return problems
    names = list(model["vars"])
    if not names:
        problems.append("vars 为空")
    for key in names:
        if key not in model["init"]:
            problems.append(f"init 缺变量 {key}")
    for inv in model["invariants"]:
        if not callable(inv.get("holds")):
            problems.append(f"规则 {inv.get('name')!r} 的 holds 不是可调用件")
    for act in model["actions"]:
        if not callable(act.get("effect")):
            problems.append(f"动作 {act.get('name')!r} 的 effect 不是可调用件")
    return problems


# ─────────────────────── 穷举（BFS，最短路径） ───────────────────────

def _freeze(value):
    """状态值折成可哈希形：映射按名排序成元组，其余原样（值本身须可哈希）。"""
    if isinstance(value, dict):
        return tuple((str(k), _freeze(value[k])) for k in sorted(value))
    return value


def _key(state: dict, names: list[str]) -> tuple:
    return tuple(_freeze(state[name]) for name in names)


def _label_of(model: dict, state: dict) -> str:
    label = model.get("label")
    if callable(label):
        return str(label(state))
    parts = []
    for name in model["vars"]:
        value = state[name]
        if isinstance(value, dict):
            inner = "，".join(f"{k}={v}" for k, v in value.items())
            parts.append(f"{name}（{inner}）")
        else:
            parts.append(f"{name}={value}")
    return "，".join(parts)


def _param_space(action: dict) -> list[dict]:
    params = action.get("params") or []
    if not params:
        return [{}]
    names = [p[0] for p in params]
    domains = [tuple(p[1]) for p in params]
    return [dict(zip(names, combo)) for combo in itertools.product(*domains)]


def _action_label(action: dict, args: dict) -> str:
    if not args:
        return str(action["name"])
    body = ",".join(f"{k}={v}" for k, v in args.items())
    return f"{action['name']}({body})"


def explore(model: dict, max_depth: int, max_states: int) -> dict:
    """从初始状态做 BFS：界内全部可达状态、转移边、每条规则的最短违反路径。"""
    names = list(model["vars"])
    init = dict(model["init"])
    start_key = _key(init, names)
    states: dict[tuple, dict] = {start_key: init}
    depth: dict[tuple, int] = {start_key: 0}
    parent: dict[tuple, tuple | None] = {start_key: None}
    order: dict[tuple, int] = {start_key: 0}
    edges: list[tuple[tuple, tuple, str]] = []
    seen_edges: set[tuple] = set()
    truncated = False

    kind_of = model.get("violation_kind")
    violations: dict[str, dict] = {}
    for inv in model["invariants"]:
        violations[str(inv["name"])] = {"first": None, "count": 0, "kinds": {}}

    frontier = [start_key]
    while frontier:
        nxt: list[tuple] = []
        for current in frontier:
            state = states[current]
            for inv in model["invariants"]:
                slot = violations[str(inv["name"])]
                if not inv["holds"](state):
                    slot["count"] += 1
                    if slot["first"] is None:
                        slot["first"] = current
                    if callable(kind_of):
                        row = slot["kinds"].setdefault(str(kind_of(state)),
                                                       {"first": current, "count": 0})
                        row["count"] += 1
            if depth[current] >= max_depth:
                continue
            for action in model["actions"]:
                for args in _param_space(action):
                    enabled = action.get("enabled")
                    if enabled is not None and not enabled(state, args):
                        continue
                    produced = action["effect"](state, args)
                    if produced is None:
                        continue
                    next_key = _key(produced, names)
                    tag = _action_label(action, args)
                    edge = (current, next_key, tag)
                    if edge not in seen_edges:
                        seen_edges.add(edge)
                        edges.append(edge)
                    if next_key in states:
                        continue
                    if len(states) >= max_states:
                        truncated = True
                        continue
                    states[next_key] = produced
                    depth[next_key] = depth[current] + 1
                    parent[next_key] = (current, tag)
                    order[next_key] = len(order)
                    nxt.append(next_key)
        frontier = nxt

    return {"model": model, "names": names, "states": states, "depth": depth,
            "parent": parent, "order": order, "edges": edges,
            "violations": violations, "truncated": truncated,
            "max_depth": max_depth, "max_states": max_states}


def shortest_path(run: dict, target: tuple) -> list[tuple]:
    """回溯到目标状态的最短路径：[（状态键, 进入该步的动作名）…]，首步动作名为 None。"""
    chain: list[tuple] = []
    current = target
    while current is not None:
        link = run["parent"][current]
        if link is None:
            chain.append((current, None))
            break
        chain.append((current, link[1]))
        current = link[0]
    chain.reverse()
    return chain


# ─────────────────────── 出报告 ───────────────────────

def _node_id(run: dict, key: tuple) -> str:
    return f"s{run['order'][key]}"


def render_mermaid(run: dict, cap: int = 80) -> str:
    """Mermaid 状态图：状态用读者能看懂的词标注，转移边写动作名。"""
    model = run["model"]
    lines = ["stateDiagram-v2"]
    violating = []
    for name, slot in run["violations"].items():
        if slot["first"] is None:
            continue
        violating.append((name, slot["first"]))
        for row in (slot.get("kinds") or {}).values():
            violating.append((name, row["first"]))
    if len(run["states"]) <= cap:
        shown = sorted(run["states"], key=lambda k: run["order"][k])
        note = f"界内可达状态 {len(run['states'])} 个，全量画出。"
    else:
        keep: list[tuple] = []
        for _name, first in violating:
            for key, _tag in shortest_path(run, first):
                if key not in keep:
                    keep.append(key)
        shown = keep
        note = (f"界内可达状态 {len(run['states'])} 个，超过 {cap} 个：本图只画违反"
                f"路径上的 {len(shown)} 个状态（全量读数见 report.md）。")
    lines.append(f"    %% {note}")
    start = _key(dict(model["init"]), run["names"])
    lines.append(f"    [*] --> {_node_id(run, start)} : 初始")
    for key in shown:
        text = _label_of(model, run["states"][key]).replace('"', "'").replace("\n", " ")
        lines.append(f"    {_node_id(run, key)} : {text}")
    shown_set = set(shown)
    for left, right, tag in run["edges"]:
        if left in shown_set and right in shown_set:
            lines.append(f"    {_node_id(run, left)} --> {_node_id(run, right)} : {tag}")
    return "\n".join(lines) + "\n"


def _path_lines(run: dict, model: dict, target: tuple) -> list[str]:
    chain = shortest_path(run, target)
    lines = [f"步数 {len(chain) - 1}：", ""]
    for index, (key, tag) in enumerate(chain):
        head = "初始状态" if index == 0 else f"第 {index} 步（{tag}）"
        lines.append(f"{index + 1}. {head}：{_label_of(model, run['states'][key])}")
    lines.append("")
    return lines


def render_report(run: dict, mermaid_text: str) -> str:
    model = run["model"]
    out: list[str] = []
    out.append(f"# 显式状态穷举报告：{model.get('name', '')}")
    out.append("")
    if model.get("note"):
        out.append(str(model["note"]))
        out.append("")
    out.append(f"- 界：深度 ≤ {run['max_depth']}，状态上界 {run['max_states']}"
               f"（触界截断：{'是' if run['truncated'] else '否'}）")
    out.append(f"- 界内可达状态 {len(run['states'])} 个，转移边 {len(run['edges'])} 条")
    out.append("")
    out.append("## 规则判定")
    out.append("")
    violated = 0
    for inv in model["invariants"]:
        slot = run["violations"][str(inv["name"])]
        if slot["first"] is None:
            out.append(f"- **{inv['name']}**：界内无违反")
        else:
            violated += 1
            out.append(f"- **{inv['name']}**：违反（界内违反状态 {slot['count']} 个，"
                       f"下面给最短的一条）")
    out.append("")
    if violated:
        out.append("## 最短反例路径")
        out.append("")
        for inv in model["invariants"]:
            slot = run["violations"][str(inv["name"])]
            if slot["first"] is None:
                continue
            out.append(f"### {inv['name']}")
            if inv.get("why"):
                out.append(f"（{inv['why']}）")
            out.append("")
            kinds = slot.get("kinds") or {}
            if kinds:
                for kind, row in kinds.items():
                    out.append(f"#### 反例形：{kind}（界内 {row['count']} 个）")
                    out.append("")
                    out.extend(_path_lines(run, model, row["first"]))
            else:
                out.extend(_path_lines(run, model, slot["first"]))
    refs = model.get("rule_refs") or []
    if refs:
        out.append("## 模型规则 ↔ 被验代码对照")
        out.append("")
        out.append("| 模型规则 | 落到哪一处 | 代码里的实际行为 |")
        out.append("|---|---|---|")
        for row in refs:
            out.append(f"| {row.get('rule', '')} | {row.get('where', '')} | "
                       f"{row.get('behaviour', '')} |")
        out.append("")
    out.append("## 状态图")
    out.append("")
    out.append("```mermaid")
    out.append(mermaid_text.rstrip("\n"))
    out.append("```")
    out.append("")
    return "\n".join(out)


# ─────────────────────── 入口 ───────────────────────

def main(argv: list[str]) -> int:
    args = argv[1:]
    model_path = out_dir = arm = None
    max_depth = max_states = None
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--model" and index + 1 < len(args):
            model_path = args[index + 1]
            index += 2
        elif arg == "--out" and index + 1 < len(args):
            out_dir = args[index + 1]
            index += 2
        elif arg == "--arm" and index + 1 < len(args):
            arm = args[index + 1]
            index += 2
        elif arg == "--max-depth" and index + 1 < len(args):
            max_depth = int(args[index + 1])
            index += 2
        elif arg == "--max-states" and index + 1 < len(args):
            max_states = int(args[index + 1])
            index += 2
        else:
            return usage()
    if not model_path or not out_dir:
        return usage()

    try:
        models = load_declaration(Path(model_path))
    except (ValueError, OSError, SyntaxError) as exc:
        return emit(STATUS_ERROR, {"model": model_path, "why": str(exc)}, 2)

    if arm is None:
        if len(models) != 1:
            return emit(STATUS_ERROR, {"model": model_path, "arms": sorted(models),
                                       "why": "模型件有多臂：用 --arm 指定"}, 2)
        arm = next(iter(models))
    if arm not in models:
        return emit(STATUS_ERROR, {"model": model_path, "arm": arm,
                                   "arms": sorted(models), "why": "无此臂"}, 2)

    model = models[arm]
    problems = check_shape(model)
    if problems:
        return emit(STATUS_ERROR, {"model": model_path, "arm": arm,
                                   "why": problems}, 2)

    bound = model.get("bound") or {}
    if max_depth is None:
        max_depth = int(bound.get("max_depth", 6))
    if max_states is None:
        max_states = int(bound.get("max_states", 200000))

    run = explore(model, max_depth, max_states)
    mermaid_text = render_mermaid(run)
    report_text = render_report(run, mermaid_text)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    graph_file = out / GRAPH_FILE_NAME
    report_file = out / REPORT_FILE_NAME
    graph_file.write_text(mermaid_text, encoding="utf-8")
    report_file.write_text(report_text, encoding="utf-8")

    broken = {name: slot["count"] for name, slot in run["violations"].items()
              if slot["first"] is not None}
    shapes = {name: sorted(slot.get("kinds") or {})
              for name, slot in run["violations"].items() if slot["first"] is not None}
    detail = {"model": str(model.get("name") or ""), "arm": arm,
              "states": len(run["states"]), "edges": len(run["edges"]),
              "max_depth": max_depth, "truncated": run["truncated"],
              "violated": sorted(broken), "violating_states": broken,
              "counterexample_shapes": shapes,
              "graph": str(graph_file), "report": str(report_file)}
    if broken:
        return emit(STATUS_VIOLATION, detail, 1)
    return emit(STATUS_OK, detail, 0)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
