"""代理与小队计划（数据件，不写死在代码里）。

代理＝组件（ONT-10 三件齐的精神）：章程（charter，职责与禁区）＋参数（模型/预算/轮数）
＋验收（gate 在计划里挂）。计划＝装配册：谁先干、谁依赖谁。

加载即验，坏件即拒（fail-closed）。
"""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

from .budget_policy import BudgetPolicyError, resolve_budget_pointer
from .devices import PLATES


class PolicyError(Exception):
    pass


def _load_toml(path: Path) -> dict:
    try:
        return tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"读不了政策件 {path}：{exc}") from exc


#: 批 81：能力面（capability）与旧工牌（agent）的语义名对照。
#:
#: 运行时不该有「人」的概念：每一步需要的是「被授予的工具＋预算＋判据＋约束」。
#: 新计划写 `capability = "implementer"`，旧计划写 `agent = "writer"`；两种写法
#: 都认，内部统一成 capability。**行为不变**：定义文件里的旧 id 仍是运行时的
#: actor 名，这里只做语义名解析，不改工具面、预算与轮数。
CAPABILITY_ALIASES: dict[str, str] = {
    "implementer": "writer",
    "checker": "verifier",
    "implementer_self": "writer_self",
}
_CAPABILITY_CANONICAL: dict[str, str] = {
    old: new for new, old in CAPABILITY_ALIASES.items()}


def canonical_capability(name: str) -> str:
    """语义能力面名：旧 id（writer／verifier／writer_self）→ 新名（implementer…）。

    其余名字原样返回（builder／applier／preflight 等新旧同形）。
    """
    return _CAPABILITY_CANONICAL.get(str(name), str(name))


#: 轮次预算冗余收口批（2026-11-14，用户裁定「预算先给冗余、但必须有收口收敛、
#: 不许无限跑」）：调查步的两道收口阈值，**判据住能力面工牌**（数据件），代码
#: 只求值。缺键＝不投（失败关闭，不猜、不给默认值冒充判据）。
#: 收敛比例＝分数串（整数比，不走浮点——2/3 × 30 轮＝第 20 轮起，浮点会漂）。
CONVERGE_RATIO_KEY = "investigation_converge_ratio"
STALL_ROUNDS_KEY = "investigation_stall_rounds"


def parse_ratio(text: str) -> tuple[int, int] | None:
    """分数串 "2/3" → (2, 3)；非法即 None（失败关闭——不猜、不约、不取默认）。

    只认「正整数 / 正整数」这一形：分子分母都须为正，且写法是单个斜杠。
    """
    raw = str(text or "").strip()
    if raw.count("/") != 1:
        return None
    num_s, den_s = raw.split("/")
    try:
        num = int(num_s.strip())
        den = int(den_s.strip())
    except ValueError:
        return None
    if num <= 0 or den <= 0:
        return None
    return num, den


def resolve_capability(name: str, capabilities: dict[str, dict]) -> str | None:
    """把计划里的能力面名解析成定义文件里的 id；解析不到返回 None。

    先认精确同名；再按语义别名双向认（新名↔旧 id）。定义文件可只写旧名，
    也可只写新名——计划引用另一侧仍能落到同一张能力面。
    """
    name = str(name)
    if name in capabilities:
        return name
    for candidate in (CAPABILITY_ALIASES.get(name), _CAPABILITY_CANONICAL.get(name)):
        if candidate and candidate in capabilities:
            return candidate
    return None


def _capability_budget(name: str, raw: dict) -> dict:
    """能力面的预算来源：指针形（读册）或内联形（夹具／迁移期）——两形不许混用。

    预算册归一批（2026-11-14，用户裁定「所有的跟预算相关的地方的预算需要归一到
    某一个具体的设置」）：数值住法源册 `core/law/budget-policy.toml`，能力面件只留
    `budget_pointer = "budget-policy:agent.<name>"` 指针；装载面现读册（fail-closed：
    册缺席／段缺席／代理段缺席／缺键／值非法＝拒载点名）。
    """
    has_budget = "budget" in raw
    has_pointer = "budget_pointer" in raw
    if has_budget and has_pointer:
        raise PolicyError(
            f"能力面 {name} 同时给了 budget 与 budget_pointer（两种写法不许混用，失败关闭）")
    if has_pointer:
        pointer = raw["budget_pointer"]
        if not isinstance(pointer, str) or not pointer.strip():
            raise PolicyError(f"能力面 {name} 的 budget_pointer 必须是非空字符串")
        try:
            return dict(resolve_budget_pointer(pointer))
        except BudgetPolicyError as exc:
            raise PolicyError(
                f"能力面 {name} 的 budget_pointer 读不出（fail-closed）：{exc}") from exc
    return raw.get("budget")


def _validate_capability(name: str, raw: dict) -> dict:
    """单张能力面的加载即验（字段面与旧工牌一致，行为不变）。"""
    a = {"id": name, **raw}
    for key in ("charter", "provider", "tools", "max_turns"):
        if key not in a:
            raise PolicyError(f"能力面 {name} 缺字段 {key}")
    if "budget" not in a and "budget_pointer" not in a:
        raise PolicyError(f"能力面 {name} 缺字段 budget（或 budget_pointer 指针）")
    if not str(a["charter"]).strip():
        raise PolicyError(f"能力面 {name} 章程为空")
    if not a["tools"]:
        raise PolicyError(f"能力面 {name} 没给工具")
    for tool in a["tools"]:
        if tool not in PLATES:
            raise PolicyError(f"能力面 {name} 用了铭牌册外的工具：{tool}")
    budget = _capability_budget(name, raw)
    if not isinstance(budget, dict) or "calls" not in budget or "tokens" not in budget:
        raise PolicyError(f"能力面 {name} 预算须含 calls 与 tokens")
    # 指针形解析完即物化：能力面件只留指针，**装载结果**与迁移前逐字段同——
    # 装载后的能力面字典里不留 budget_pointer（形状零漂移，下游哈希／渲染不受影响）。
    a["budget"] = dict(budget)
    a.pop("budget_pointer", None)
    if "context_tokens" not in budget:
        raise PolicyError(f"能力面 {name} 缺每轮上下文预算 context_tokens（CTX-14 预算须声明）")
    # 预算零值批（2026-11-14，用户裁定原话：「预算不可越的数值可以改成 0，就是不设
    # 预算。」）：calls／tokens 两档数值 **0＝该档不设**（AGT-06 对该档不执法）——
    # 所以 0 是合法值，不拒载；负数不是「不设」，一律拒（fail-closed）。
    # context_tokens（单轮上下文上限）不是本批裁定对象，仍要正数。
    # 批㉞（2026-11-25 用户裁定「内层过程限制全撤」）：**形状闸补严**——三档必须是
    # 整数（布尔不是整数；改前此处用 int(...) 绕过了形状闸：布尔／数字串会被悄悄
    # 折成整数收下）。负数／非整数／布尔照旧拒载（fail-closed）：0＝不设，只有 0
    # 这一档被放行。
    for key in ("calls", "tokens", "context_tokens"):
        val = budget.get(key)
        if isinstance(val, bool) or not isinstance(val, int):
            raise PolicyError(
                f"能力面 {name} 的 {key} 预算必须是整数（0＝不设该档）：{val!r}")
    if (int(budget["calls"]) < 0 or int(budget["tokens"]) < 0
            or int(budget["context_tokens"]) <= 0):
        raise PolicyError(
            f"能力面 {name} 的 calls／tokens 预算不能为负（0＝不设预算），"
            "context_tokens 必须为正")
    # 批㉞（2026-11-25 用户裁定：内层过程限制全撤——工位自己的 calls／max_turns
    # 与外层轮数同性质，一并归 0＝不设）：max_turns **0＝不设轮数上限**（不是「上限
    # 为零」）——**改前语义：0 与负数一律拒载**（本行原为「必须为正」）。
    # 负数／非整数／布尔照旧拒载（fail-closed，负数不是「不设」）。
    # 执法面＝engine._run_agent 的轮循环（≤0＝不限轮；改前 range(0)＝一轮都不跑）。
    mt = a["max_turns"]
    if isinstance(mt, bool) or not isinstance(mt, int):
        raise PolicyError(
            f"能力面 {name} max_turns 必须是整数（0＝不设轮数上限）：{mt!r}")
    if mt < 0:
        raise PolicyError(
            f"能力面 {name} max_turns 不能为负（0＝不设轮数上限）：{mt}")
    # 轮次预算冗余收口批（2026-11-14）：两道收口阈值——写就写合法形，坏件即拒。
    ratio = a.get(CONVERGE_RATIO_KEY)
    if ratio is not None and parse_ratio(ratio) is None:
        raise PolicyError(
            f"能力面 {name} 的 {CONVERGE_RATIO_KEY} 必须是分数串"
            f"（正整数/正整数，如 \"2/3\"）：{ratio!r}")
    rounds = a.get(STALL_ROUNDS_KEY)
    if rounds is not None:
        if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds <= 0:
            raise PolicyError(
                f"能力面 {name} 的 {STALL_ROUNDS_KEY} 必须是正整数：{rounds!r}")
    return a


def load_capabilities(path: Path) -> dict[str, dict]:
    """读一份能力面定义（`[capability.x]` 新形／`[agent.x]` 旧形都认）。

    同一文件里两种表同时出现时，**capability 表优先**（旧 agent 表只作兼容
    别名）；同名定义以 capability 为准。返回 {id: 定义}，加载即验。
    """
    doc = _load_toml(path)
    capability_table = doc.get("capability") or {}
    agent_table = doc.get("agent") or {}
    if not isinstance(capability_table, dict) or not isinstance(agent_table, dict):
        raise PolicyError(f"{path} 的 capability／agent 必须是表")
    merged: dict[str, dict] = dict(agent_table)
    merged.update(capability_table)  # 批 81：capability 优先
    capabilities: dict[str, dict] = {}
    for name, raw in merged.items():
        if not isinstance(raw, dict):
            raise PolicyError(f"能力面 {name} 不是表")
        capabilities[name] = _validate_capability(name, raw)
    if not capabilities:
        raise PolicyError(f"{path} 里没有能力面")
    return capabilities


def load_capability_set(directory: Path) -> tuple[dict[str, dict], str]:
    """按目录解析能力面定义：`capabilities.toml` 优先，`agents.toml` 兼容兜底。

    两件同时存在（迁移期）→ 以 `capabilities.toml` 为准，并返回一条提示；
    提示只描述口径，不写盘、不影响加载。
    """
    directory = Path(directory)
    new_path = directory / "capabilities.toml"
    old_path = directory / "agents.toml"
    if new_path.is_file():
        notice = ""
        if old_path.is_file():
            notice = (f"同时存在 {new_path.name} 与 {old_path.name}："
                      f"以 {new_path.name} 为准，{old_path.name} 仅作兼容别名")
        return load_capabilities(new_path), notice
    if old_path.is_file():
        return load_capabilities(old_path), ""
    raise PolicyError(f"{directory} 里既没有 capabilities.toml 也没有 agents.toml")


def load_agents(path: Path) -> dict[str, dict]:
    """旧入口（兼容别名）：等价于 :func:`load_capabilities`。"""
    return load_capabilities(path)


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
            if not isinstance(step, dict):
                raise PolicyError(f"计划 {name} 有步骤不是表")
            if "id" not in step:
                raise PolicyError(f"计划 {name} 有步骤缺 id")
            sid = step["id"]
            if sid in seen:
                raise PolicyError(f"计划 {name} 步骤重名：{sid}")
            seen.add(sid)
            # 批 81：步骤引用能力面。新写法 capability=，旧写法 agent= 兼容；
            # 同一步两种都写＝口径混用，失败关闭（不猜以哪个为准）。
            has_capability = "capability" in step
            has_agent = "agent" in step
            if has_capability and has_agent:
                raise PolicyError(
                    f"计划 {name} 的步骤 {sid} 同时给了 agent 与 capability"
                    f"（两种写法不许混用，失败关闭）")
            if not has_capability and not has_agent:
                raise PolicyError(
                    f"计划 {name} 的步骤 {sid} 缺 capability（旧写法 agent 兼容）")
            requested = step["capability"] if has_capability else step["agent"]
            if not isinstance(requested, str) or not requested.strip():
                raise PolicyError(f"计划 {name} 的步骤 {sid} 的能力面名必须是非空字符串")
            resolved = resolve_capability(requested, agents)
            if resolved is None:
                raise PolicyError(
                    f"计划 {name} 的步骤 {sid} 指向未知能力面：{requested}")
            # 内部统一到 capability：capability＝语义名（implementer／checker…），
            # agent＝定义文件里的 id（运行时兼容镜像，账上 actor 名逐字节不变）。
            step["capability"] = canonical_capability(resolved)
            step["agent"] = resolved
            for need in step.get("needs", []):
                if need not in {s["id"] for s in steps}:
                    raise PolicyError(f"计划 {name} 的步骤 {sid} 依赖不存在：{need}")
            if step.get("gate") not in (None, "tests_pass"):
                raise PolicyError(f"计划 {name} 的步骤 {sid} 挂了未知验收门：{step['gate']}")
            if "tool" in step:
                tool = step["tool"]
                if tool not in PLATES:
                    raise PolicyError(f"计划 {name} 的步骤 {sid} 用了铭牌册外的工具：{tool}")
                if tool not in agents[resolved]["tools"]:
                    raise PolicyError(f"计划 {name} 的步骤 {sid}：{step['capability']} 没被授予 {tool}")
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
                           raw, "artifact_deadline_turn", f"计划 {name}", minimum=0),
                       # live3（2026-11-13）：催交提醒起始轮（0＝关；缺省不写键，
                       # 引擎按默认 1 兜底——任务类别同名键优先于计划）。
                       "wrapup_nudge_turn": _optional_int(
                           raw, "wrapup_nudge_turn", f"计划 {name}", minimum=0),
                       # 打回重试机关批（2026-11-13）：验收打回重试上限（0＝关——
                       # 现行「fail 即终局」行为逐字节不变；缺省不写键＝按 0 读）。
                       "accept_retry_max": _optional_int(
                           raw, "accept_retry_max", f"计划 {name}", minimum=0),
                       # ctx-first 实验批（experimental/ctx-loop，2026-11-17）：ctx-first
                       # 装配模式开关（true＝history 不继承、装投影集；false＝缺省
                       # chat-first，行为逐字节不变）。缺省 false＝关。
                       "ctx_first": _optional_bool(
                           raw, "ctx_first", f"计划 {name}"),
                       # 无提案收口批（2026-11-14）：产提案步轮数过半仍无一次成功
                       # 补丁提案 → 恰投一次收口提醒的比例（缺省 None＝关；"0"＝关）。
                       "no_proposal_nudge_ratio": _optional_ratio(
                           raw, "no_proposal_nudge_ratio", f"计划 {name}"),
                       # 交付面收口批（law/delivery-nudge，2026-11-15）：交付型步
                       # 轮数过半仍无一次 present 声明 → 恰投一次交付提醒的比例
                       # （缺省 None＝关；"0"＝关）。
                       "delivery_nudge_ratio": _optional_ratio(
                           raw, "delivery_nudge_ratio", f"计划 {name}")}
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
                         "required_artifacts",
                         # live3（2026-11-13）：催交提醒起始轮（0＝关）。
                         "wrapup_nudge_turn",
                         # 施工类批（law/construction-class，2026-11-15）：工单 targets
                         # 开集声明——true＝该类别工单允许 output_schema.targets 空
                         # （目标不预钉）；缺省 false＝照旧点名。执法面在
                         # sihruntime/workorder.validate_envelope（按类别放行）。
                         "wo_targets_open",
                         # 盖章批（law/construction-render，2026-11-15）：验收前的
                         # 机械重渲命令表（命令形串列表）——投影重渲由验收执行面
                         # 机械承担，不给模型（三局实证转化 0 次）。执法面在
                         # sihruntime/engine._render_cmds（包线验收之前逐条执行）。
                         "render_cmds"})

#: 批 32：任务类别可声明的思考档位（与 providers.REASONING_EFFORTS 同集；此处
#: 复制一份是为了让数据件校验不依赖模型端口模块——两处取值必须一致，测试盯着）。
REASONING_EFFORTS = frozenset({"low", "medium", "high"})


def _optional_bool(raw: dict, key: str, where: str) -> bool:
    """可选布尔字段（ctx-first 实验批）：缺省 False（关）；非布尔一律拒载。"""
    value = raw.get(key, False)
    if not isinstance(value, bool):
        raise PolicyError(f"{where} 的 {key} 必须是布尔（true／false）")
    return value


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


def _optional_ratio(raw: dict, key: str, where: str) -> str | None:
    """可选比例字段（无提案收口批，2026-11-14）：缺省 None（＝关）；值 "0" 是
    合法的「关」写法；其余只认「正整数/正整数」的分数串——坏形即拒载（失败关闭，
    不猜、不给默认值冒充判据）。"""
    value = raw.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, str):
        raise PolicyError(f"{where} 的 {key} 必须是字符串（分数串，如 \"1/2\"）")
    text = value.strip()
    if text == "0":
        return "0"
    if parse_ratio(text) is None:
        raise PolicyError(
            f"{where} 的 {key} 形状不合：{value}"
            "（须 \"正整数/正整数\" 的分数串，或 \"0\"＝关）")
    return text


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
        # 批㉞（2026-11-25 用户裁定：内层过程限制全撤）：**0＝不设该档**——放行 0
        # （改前语义：minimum=1，0 拒载）。读取侧语义「0＝不覆盖工牌 max_turns」照旧
        # （engine._run_agent：override 为 0 时回退工牌；工牌批㉞亦归 0＝不限轮——
        # 两读数在「不限轮」处汇合）。负数／非整数／布尔照旧拒载（_optional_int 内）。
        max_turns_override = _optional_int(raw, "max_turns_override",
                                           f"任务类别 {name}", minimum=0)
        required_artifacts = _validate_required_artifacts(
            raw, f"任务类别 {name}")
        # live3（2026-11-13）：催交提醒起始轮（0＝关；缺省不声明，引擎按默认 1
        # 兜底——live3 现场 sdd48cbc08d 测试第 24 轮即绿、产物已齐，此后 13 轮
        # 只打磨不交卷、AGT-06 预算熄火，催交须从一开始就可能生效）。
        nudge_turn = _optional_int(raw, "wrapup_nudge_turn",
                                   f"任务类别 {name}", minimum=0)
        # 施工类批：工单 targets 开集声明。缺省 false（照旧点名）；显式给必须是
        # 布尔（"true"／1 都拒——加载即验，失败关闭）。
        targets_open = raw.get("wo_targets_open", False)
        if not isinstance(targets_open, bool):
            raise PolicyError(f"任务类别 {name} 的 wo_targets_open 必须是布尔")
        # 盖章批：机械重渲命令表。无键＝零渲染（旧行为逐字节不变）；给了必须
        # 是「非空命令串组成的非空列表」（空表/混入非串＝拒载，失败关闭）。
        render_cmds = []
        if "render_cmds" in raw:
            render_cmds_raw = raw["render_cmds"]
            if not isinstance(render_cmds_raw, list) or not render_cmds_raw or any(
                    not isinstance(c, str) or not c.strip()
                    for c in render_cmds_raw):
                raise PolicyError(
                    f"任务类别 {name} 的 render_cmds 必须是非空命令串组成的非空列表")
            render_cmds = [str(c).strip() for c in render_cmds_raw]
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
            # 盖章批：验收前机械重渲命令表（无键类别＝空表，零渲染）。
            "render_cmds": render_cmds,
            # live3：None＝本类别没声明催交起始轮（计划值／默认值兜底）。
            "wrapup_nudge_turn": nudge_turn,
            # 施工类批：false＝本类别工单 targets 照旧须预钉（点名）；true＝开集。
            "wo_targets_open": targets_open,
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
