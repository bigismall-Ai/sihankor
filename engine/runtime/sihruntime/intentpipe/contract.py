"""意图管线消费侧契约（fail-closed）。

本件只认**形状与结构**，不认语义：上游（意图拆解工具）怎么拆是它的事，这里只问
三件——输入是不是那两个形之一、输出是不是那七个字段的闭集、树是不是一棵合法的树。

输入形（二选一，字段闭集）：
    decompose  {"text": str, "options"?: {...}}
    validate   {"llm_outputs": list|dict, "options"?: {...}}

输出形（字段闭集，多余键即拒）：
    ok, mode, tree, readings, rejected, errors, pipeline_sha
失败时另加一个 `reason`（枚举，见 `REASONS`），成功时不许出现。

失败一律 `ok=false`，`reason` 取下列五值之一：
    bad_input            形不对：未知 mode、缺必填、多余键、类型不对
    over_budget          超预算：输入正文超字数上限，或树节点数超上限
    domain_violation     域不在准许名单（`options.domain`）
    upstream_unavailable 拿不到上游合规答复：未配置、超时、非零退出、非 JSON
    structure_invalid    树结构不合：缺 id/title/leaf、悬空边、环、多根、孤岛

树的最小结构（B1 口径）：
    nodes[] 每项需 id（非空且唯一）/title（非空字符串）/leaf（布尔）；
    edges[] 每项 {from,to}，两端都必须是已存在的 id，不许自环、不许重复；
    每个节点最多一条入边；无入边者恰为一个（根唯一）；
    从根出发可达全部节点（有环或孤岛即拒）；
    leaf=true 不得有出边，leaf=false 至少一条出边。
    `root` 键可省（由入边推出）；若给出必须与推出的根一致。
"""
from __future__ import annotations

import hashlib
import json

from ..canon import canonical_json

# 失败枚举（闭集）：新增值须改本件并补测试，不许在调用侧临时造词。
REASONS = (
    "bad_input",
    "over_budget",
    "domain_violation",
    "upstream_unavailable",
    "structure_invalid",
)

MODES = ("decompose", "validate")

# 输入形：必填字段与可省字段（合起来就是允许的键集）。
INPUT_SPECS = {
    "decompose": {"required": ("text",), "optional": ("options",)},
    "validate": {"required": ("llm_outputs",), "optional": ("options",)},
}

# options 的字段闭集（未知选项＝bad_input，防上游悄悄改口径）。
OPTION_FIELDS = ("max_nodes", "max_text_chars", "max_depth", "domain", "timeout_s")

# 输出形字段闭集；`reason` 只许在失败时出现。
OUTPUT_FIELDS = ("ok", "mode", "tree", "readings", "rejected", "errors",
                 "pipeline_sha", "reason")

TREE_FIELDS = ("nodes", "edges", "root")
NODE_REQUIRED = ("id", "title", "leaf")

# B1 占位政策：域名单先钉成通用五档，实际取值等 B4／法源裁定再收紧。
SUPPORTED_DOMAINS = ("general", "coding", "legal", "ops", "research")

DEFAULT_BUDGET = {"max_nodes": 512, "max_text_chars": 32000, "max_depth": 32}


class ContractError(Exception):
    """契约不合：带 `reason`（闭集之一）与一句人话 `detail`。"""

    def __init__(self, reason: str, detail: str):
        if reason not in REASONS:
            raise ValueError(f"未知 reason: {reason!r}")
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


def failure(reason: str, detail: str, mode: str | None = None,
            readings: dict | None = None) -> dict:
    """失败输出：字段与成功形同集，另加 `reason`（闭集）。"""
    if reason not in REASONS:
        raise ValueError(f"未知 reason: {reason!r}")
    return {
        "ok": False,
        "mode": mode if mode in MODES else None,
        "tree": None,
        "readings": dict(readings or {}),
        "rejected": [],
        "errors": [{"code": reason, "detail": str(detail)}],
        "pipeline_sha": "",
        "reason": reason,
    }


def tree_sha16(tree) -> str:
    """树的稳定指纹：规范 JSON（sort_keys）取 sha256 前 16 位。"""
    return hashlib.sha256(
        canonical_json(tree).encode("utf-8")).hexdigest()[:16]


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def resolve_budget(options: dict | None) -> dict:
    """预算：DEFAULT_BUDGET 打底，`options` 里的合法覆盖值优先。"""
    budget = dict(DEFAULT_BUDGET)
    if not options:
        return budget
    for key in ("max_nodes", "max_text_chars", "max_depth"):
        if key in options:
            val = options[key]
            if not _is_int(val) or val <= 0:
                raise ContractError("bad_input", f"options.{key} 须为正整数")
            budget[key] = val
    return budget


def check_input(mode, payload, budget: dict | None = None) -> dict:
    """校验输入形，返回（可能补了 options 的）载荷；不合即抛 ContractError。"""
    if mode not in MODES:
        raise ContractError("bad_input", f"未知 mode: {mode!r}（只收 {'/'.join(MODES)}）")
    if not isinstance(payload, dict):
        raise ContractError("bad_input", f"载荷须为对象，实得 {type(payload).__name__}")

    spec = INPUT_SPECS[mode]
    allowed = set(spec["required"]) | set(spec["optional"])
    extra = sorted(set(payload) - allowed)
    if extra:
        raise ContractError("bad_input", f"{mode} 不认识的键: {', '.join(extra)}")
    missing = [k for k in spec["required"] if k not in payload]
    if missing:
        raise ContractError("bad_input", f"{mode} 缺必填键: {', '.join(missing)}")

    options = payload.get("options")
    if options is None:
        options = {}
    if not isinstance(options, dict):
        raise ContractError("bad_input", "options 须为对象")
    extra_opt = sorted(set(options) - set(OPTION_FIELDS))
    if extra_opt:
        raise ContractError("bad_input", f"options 不认识的键: {', '.join(extra_opt)}")
    options = dict(options)

    domain = options.get("domain")
    if domain is not None:
        if not isinstance(domain, str) or domain not in SUPPORTED_DOMAINS:
            raise ContractError(
                "domain_violation",
                f"域 {domain!r} 不在准许名单 {'/'.join(SUPPORTED_DOMAINS)}")

    if "timeout_s" in options:
        t = options["timeout_s"]
        if isinstance(t, bool) or not isinstance(t, (int, float)) or t <= 0:
            raise ContractError("bad_input", "options.timeout_s 须为正数")

    b = resolve_budget(options) if budget is None else budget

    if mode == "decompose":
        text = payload["text"]
        if not isinstance(text, str) or not text.strip():
            raise ContractError("bad_input", "text 须为非空字符串")
        if len(text) > b["max_text_chars"]:
            raise ContractError(
                "over_budget",
                f"正文 {len(text)} 字 > 上限 {b['max_text_chars']} 字")
    else:
        outs = payload["llm_outputs"]
        if not isinstance(outs, (list, dict)):
            raise ContractError("bad_input", "llm_outputs 须为列表或对象")
        if not outs:
            raise ContractError("bad_input", "llm_outputs 为空，无可校验内容")

    out = dict(payload)
    out["options"] = options
    return out


def _edge_form(edge, idx: int) -> tuple[str, str]:
    if isinstance(edge, (list, tuple)) and len(edge) == 2:
        src, dst = edge
    elif isinstance(edge, dict):
        extra = sorted(set(edge) - {"from", "to"})
        if extra:
            raise ContractError("structure_invalid",
                                f"edges[{idx}] 多余键: {', '.join(extra)}")
        if "from" not in edge or "to" not in edge:
            raise ContractError("structure_invalid",
                                f"edges[{idx}] 须同时有 from/to")
        src, dst = edge["from"], edge["to"]
    else:
        raise ContractError("structure_invalid",
                            f"edges[{idx}] 须为 {{from,to}} 或二元组")
    if not isinstance(src, str) or not isinstance(dst, str) or not src or not dst:
        raise ContractError("structure_invalid", f"edges[{idx}] 端点须为非空字符串")
    return src, dst


def check_tree(tree, budget: dict | None = None) -> dict:
    """校验树的最小结构；返回 {nodes_by_id, children, root, depth}。"""
    if not isinstance(tree, dict):
        raise ContractError("structure_invalid",
                            f"tree 须为对象，实得 {type(tree).__name__}")
    extra = sorted(set(tree) - set(TREE_FIELDS))
    if extra:
        raise ContractError("structure_invalid",
                            f"tree 多余键: {', '.join(extra)}")
    nodes = tree.get("nodes")
    edges = tree.get("edges")
    if not isinstance(nodes, list) or not nodes:
        raise ContractError("structure_invalid", "tree.nodes 须为非空列表")
    if not isinstance(edges, list):
        raise ContractError("structure_invalid", "tree.edges 须为列表")

    by_id: dict[str, dict] = {}
    order: list[str] = []
    for i, node in enumerate(nodes):
        if not isinstance(node, dict):
            raise ContractError("structure_invalid", f"nodes[{i}] 须为对象")
        for key in NODE_REQUIRED:
            if key not in node:
                raise ContractError("structure_invalid",
                                    f"nodes[{i}] 缺字段 {key}")
        nid, title, leaf = node["id"], node["title"], node["leaf"]
        if not isinstance(nid, str) or not nid.strip():
            raise ContractError("structure_invalid", f"nodes[{i}].id 须为非空字符串")
        if not isinstance(title, str) or not title.strip():
            raise ContractError("structure_invalid",
                                f"nodes[{i}].title 须为非空字符串")
        if not isinstance(leaf, bool):
            raise ContractError("structure_invalid",
                                f"nodes[{i}].leaf 须为布尔")
        if nid in by_id:
            raise ContractError("structure_invalid", f"节点 id 重复: {nid}")
        by_id[nid] = node
        order.append(nid)

    children: dict[str, list[str]] = {nid: [] for nid in order}
    parent: dict[str, str] = {}
    seen_edges: set[tuple[str, str]] = set()
    for i, edge in enumerate(edges):
        src, dst = _edge_form(edge, i)
        if src not in by_id or dst not in by_id:
            raise ContractError("structure_invalid",
                                f"edges[{i}] 引用不存在的节点: {src}->{dst}")
        if src == dst:
            raise ContractError("structure_invalid", f"edges[{i}] 自环: {src}")
        if (src, dst) in seen_edges:
            raise ContractError("structure_invalid", f"edges[{i}] 重复边: {src}->{dst}")
        seen_edges.add((src, dst))
        if dst in parent:
            raise ContractError("structure_invalid",
                                f"节点 {dst} 有多条入边（{parent[dst]}、{src}）")
        parent[dst] = src
        children[src].append(dst)

    roots = [nid for nid in order if nid not in parent]
    if len(roots) != 1:
        raise ContractError(
            "structure_invalid",
            f"根须唯一，实得 {len(roots)} 个: {', '.join(roots) or '无'}（孤岛或多根）")
    root = roots[0]

    hinted = tree.get("root")
    if hinted is not None and hinted != root:
        raise ContractError("structure_invalid",
                            f"tree.root={hinted!r} 与入边推出的根 {root!r} 不一致")

    # 从根可达全部节点：到不了＝有环或孤岛。
    depth = {root: 0}
    stack = [root]
    while stack:
        cur = stack.pop()
        for child in children[cur]:
            if child in depth:
                raise ContractError("structure_invalid",
                                    f"环：{cur}->{child} 已访问过")
            depth[child] = depth[cur] + 1
            stack.append(child)
    unreached = [nid for nid in order if nid not in depth]
    if unreached:
        raise ContractError("structure_invalid",
                            f"有环或孤岛，从根不可达: {', '.join(unreached)}")

    for nid in order:
        kids = children[nid]
        if by_id[nid]["leaf"] and kids:
            raise ContractError("structure_invalid",
                                f"叶子 {nid} 却有出边: {', '.join(kids)}")
        if not by_id[nid]["leaf"] and not kids:
            raise ContractError("structure_invalid", f"非叶子 {nid} 没有子节点")

    b = budget or DEFAULT_BUDGET
    if len(order) > b["max_nodes"]:
        raise ContractError(
            "over_budget",
            f"节点 {len(order)} > 上限 {b['max_nodes']}")
    deepest = max(depth.values())
    if deepest > b["max_depth"]:
        raise ContractError("over_budget",
                            f"深度 {deepest} > 上限 {b['max_depth']}")

    return {"nodes_by_id": by_id, "order": order, "children": children,
            "parent": parent, "root": root, "depth": depth}


def _check_output_fields(raw: dict) -> str | None:
    """字段闭集：返回首个问题（None＝过关）。"""
    extra = sorted(set(raw) - set(OUTPUT_FIELDS))
    if extra:
        return f"输出多余键: {', '.join(extra)}"
    if "ok" not in raw:
        return "输出缺 ok"
    if not isinstance(raw["ok"], bool):
        return "ok 须为布尔"
    if "mode" not in raw:
        return "输出缺 mode"
    if raw["mode"] not in MODES:
        return f"输出 mode 非法: {raw['mode']!r}"
    if "tree" not in raw:
        return "输出缺 tree"
    if "readings" not in raw:
        return "输出缺 readings"
    if not isinstance(raw["readings"], dict):
        return "readings 须为对象"
    if "rejected" not in raw or not isinstance(raw["rejected"], list):
        return "rejected 须为列表"
    if "errors" not in raw or not isinstance(raw["errors"], list):
        return "errors 须为列表"
    if "pipeline_sha" not in raw or not isinstance(raw["pipeline_sha"], str):
        return "pipeline_sha 须为字符串"
    if raw["ok"]:
        if "reason" in raw:
            return "成功输出不许带 reason"
    else:
        if raw.get("reason") not in REASONS:
            return f"输出缺合法 reason（实得 {raw.get('reason')!r}）"
    return None


def normalize_output(raw, mode: str, budget: dict | None = None) -> dict:
    """把上游答复收敛成输出形；任何不合规都转成 `ok=false` 闭集输出。

    这是适配器与测试共用的唯一收口：不让坏形状流进下游。
    """
    if mode not in MODES:
        return failure("bad_input", f"未知 mode: {mode!r}")
    if not isinstance(raw, dict):
        return failure("upstream_unavailable",
                       f"上游输出须为对象，实得 {type(raw).__name__}", mode)
    problem = _check_output_fields(raw)
    if problem:
        return failure("bad_input", problem, mode)
    if raw["mode"] != mode:
        return failure("bad_input",
                       f"输出 mode={raw['mode']!r} 与请求 {mode!r} 不一致", mode)
    if not raw["ok"]:
        # 上游自报失败：照契约收回，但 reason 必须是闭集里的（上面已验）。
        return failure(raw["reason"], _error_detail(raw, raw["reason"]), mode,
                       readings=_readings(raw))

    b = budget or DEFAULT_BUDGET
    try:
        check_tree(raw["tree"], b)
    except ContractError as exc:
        return failure(exc.reason, exc.detail, mode, readings=_readings(raw))

    sha = raw["pipeline_sha"].strip()
    if not sha:
        return failure("upstream_unavailable",
                       "上游未声明 pipeline_sha（来源声明缺失）", mode,
                       readings=_readings(raw))
    readings = _readings(raw)
    readings.setdefault("tree_sha16", tree_sha16(raw["tree"]))
    readings.setdefault("nodes", len(raw["tree"]["nodes"]))
    return {
        "ok": True,
        "mode": mode,
        "tree": raw["tree"],
        "readings": readings,
        "rejected": list(raw["rejected"]),
        "errors": list(raw["errors"]),
        "pipeline_sha": sha,
    }


def _readings(raw: dict) -> dict:
    out = {}
    if isinstance(raw.get("readings"), dict):
        out.update(raw["readings"])
    return out


def _error_detail(raw: dict, reason: str) -> str:
    for err in raw.get("errors") or []:
        if isinstance(err, dict) and err.get("detail"):
            return str(err["detail"])
        if isinstance(err, str):
            return err
    return f"上游自报失败（{reason}）"


def dumps_output(out: dict) -> str:
    """输出唯一序列化口径（与 canon 同式，便于跨进程比对）。"""
    return json.dumps(out, ensure_ascii=False, sort_keys=True)
