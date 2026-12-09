"""题库（bench bank）——「题库」为一等公民的那一面。

题库＝**判据住数据件**：册子住 `runtime/bench/bank.toml`，每题一件题目册住
`runtime/bench/questions/<…>.toml`。本件（bank.py）只求值：**装载即验、失败关闭**——
出处缺一即拒、类别越闭集即拒、judge 缺参即拒、环境形越闭集即拒、id 重复即拒。

闭集（类别四类／环境形两种／判据名／出处三字段／judge 参数／env 参数）**一律现读
册子**，代码零闭集字面量：改判据＝改册子（随裁定），不改码。

字段闭集（题册一件）：
    id        仓内唯一
    source    出处三元组：origin（出处名）／license（许可）／fingerprint（快照指纹）
    category  类别：沿用 agents/tasks.toml 的四类（bugfix_nodes／bugfix／gui_web／recreate）
    judge     判据：gate 名＋参数（nodes_pass 带 fail_to_pass 节点清单；command 带 accept_cmds）
    env       环境形＋参数（local-venv 带 repo_url／base_commit／install_cmd；
               remote-docker 带 host 别名＋image）
    enabled   在册开关

册子段 [run]（真模型档）：护栏 ＋ 成绩账字段闭集——缺一即拒载（判据不许猜）。

**册子索引行 `[[question]]`**（入册面）：必带 `id` ＋ `book`（题目册指针）；
可选 `enabled`（**册子索引级的在册开关**——给了就以它为准，「在册不跑、list
可见」靠它表达；缺省＝题目册自带的 enabled）、`category`／`source`（指针，
带了就得跟题目册对得上——对不上＝拒载点名）。
"""
from __future__ import annotations

import json
import sys
import tomllib

import desk_wake as _wake  # 唤醒面：位置按键取（R197）
import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
from dataclasses import dataclass, field
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
DEFAULT_BANK = _wake.path_join('bank_assets', 'bank.toml')

#: 题册一件的字段闭集（记录的结构面；类别／环境形等**判据闭集**在册子里现读）。
QUESTION_FIELDS = ("id", "source", "category", "judge", "env", "enabled")

#: 册子 [run] 段的必带键（真模型档：硬护栏 ＋ 成绩账字段闭集）。
RUN_FIELDS = ("max_tokens", "max_rounds", "scorecard_fields")

#: 册子 [run] 段的三闭集（现读；**值**全在册子里，码里零闭集字面量）：
#:   verdicts     —— 成绩行的终态闭集（行级值越闭集＝拒载）；
#:   abort_kinds  —— 坏收场的死因闭集（行级值越闭集＝拒载；null 不是坏收场）；
#:   skip_terminals—— 前置闸的终态闭集（空表＝闸关，如实不猜）。
RUN_CLOSED_SETS = ("verdicts", "abort_kinds", "skip_terminals")

#: 成绩账的计数轴（轴名 → 列名 → 该列可否为 null）：轴名与闭集值现读册子 [run]；
#: 列名住本表（同 QUESTION_FIELDS 例：列名闭集在码里、判据在册子里）。
SCORECARD_COUNT_AXES = (("verdicts", "verdict", False),
                         ("abort_kinds", "abort_kind", True))

#: 计数轴 → 重放口径的输出键（终态轴出 counts、死因轴出 causes；桶名在码里，
#: 桶里的值现读册子）。
AXIS_OUTPUT_KEYS = {"verdicts": "counts", "abort_kinds": "causes"}

#: 终态值 → 重放口径的桶名（前两态沿用旧键名；其余按闭集原名单列——终态值现读册子，
#: 本表只认「哪一态算过、哪一态算红」这两个角色，不复写终态闭集）。
VERDICT_BUCKET_ROLES = {"pass": "passed", "fail": "failed"}

#: 空值桶名（可空列的缺值单列一桶——存量行缺键按 null 记，不猜）。
NULL_BUCKET = "null"


class BankError(Exception):
    """题库不合口径：fail-closed，不入册。"""


@dataclass
class Question:
    """一道题（题册一件解析后的记录）。"""

    id: str
    source: dict
    category: str
    judge: dict
    env: dict
    enabled: bool
    task_text: str
    material: dict = field(default_factory=dict)
    path: Path | None = None
    #: 批 84：题目级**计划声明**（册子索引行的 plan 指针；空串＝没声明）。
    #: 声明的是「这一题走哪张计划」——任务类别的缺省计划（agents/tasks.toml）不受影响。
    plan: str = ""

    @property
    def origin(self) -> str:
        return str(self.source.get("origin") or "")

    @property
    def venue(self) -> str:
        """考场：按出处名前缀归（三考场：SWE-bench Lite／Terminal-Bench／自命题）。"""
        head = self.origin.split(":", 1)[0]
        return {"swe-bench-lite": "swe-bench-lite",
                "terminal-bench": "terminal-bench",
                "self": "self"}.get(head, head)

    @property
    def gate(self) -> str:
        return str(self.judge.get("gate") or "")


@dataclass
class Bank:
    """题库册：闭集 + 成员。"""

    path: Path
    root: Path
    schema: dict
    questions: list[Question]
    selection: dict = field(default_factory=dict)
    #: 真模型档的册子段 [run]（护栏 ＋ 成绩账字段闭集 ＋ 三闭集；装载即验，缺一即拒载）。
    run: dict = field(default_factory=dict)
    #: 终态名 → 引擎侧状态键（册子 [terminals] 段；跑批器零终态字面量）。
    terminals: dict = field(default_factory=dict)

    def question(self, qid: str) -> Question:
        for q in self.questions:
            if q.id == qid:
                return q
        raise BankError(f"题库里没有这一题：{qid!r}")

    def enabled_questions(self) -> list[Question]:
        return [q for q in self.questions if q.enabled]

    def by_venue(self) -> dict[str, list[Question]]:
        out: dict[str, list[Question]] = {}
        for q in self.questions:
            out.setdefault(q.venue, []).append(q)
        return out


def _read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise BankError(f"题库件缺：{path}") from exc
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise BankError(f"题库件读不了（fail-closed）：{path}：{exc}") from exc


def _require_table(value, where: str) -> dict:
    if not isinstance(value, dict):
        raise BankError(f"{where} 不是表")
    return value


def _require_text(value, where: str, needle: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise BankError(f"{where} 为空（{needle}缺一即拒）")
    return text


def _load_run(raw) -> dict:
    """册子 [run] 段（真模型档）：硬护栏 ＋ 成绩账字段闭集——缺一即拒载。

    护栏（max_tokens／max_rounds）是**越线即中止**的那条线；成绩账字段闭集
    决定一行成绩记哪些键。两者都现读册子，代码零字面量（改判据＝改册子）。

    2026-11-25 用户裁定——`max_tokens` 是**会计账**，是用户的主动配置项，引擎不替
    用户定：**默认 0＝不限制**。原话：「这个是会计账，不是我们引擎要管的地方，这个
    是一个用户的主动配置项目，我们不能做默认的配置，必须是默认是 0，就是不限制。
    而且这个裁定我很早很早已经说了无数遍了，我们只有这么一个 max tokens 的配置
    选项，其他所有的 max tokens 不应该有，也不能有。」
    ——同 core/law/budget-policy.toml 的「0＝不设该档」（「预算不可越的数值可以
    改成 0，就是不设预算」）。此前本装载面要求正整数，写 0 即拒载——等于逼着必须
    有个默认数字（曾默认 1500000）。现：max_tokens 允许 0（0＝不设，越线检查跳过）；
    负数／非整数／缺键照旧拒载。max_rounds 同批㉚（2026-11-25 用户裁定）一并归
    0＝该档不设（轮数上限撤除；负数／非整数／缺键照旧拒载）。
    """
    if not isinstance(raw, dict):
        raise BankError("册子缺 [run] 段（真模型档护栏与成绩账字段闭集须现读；"
                        f"必带键 {list(RUN_FIELDS)}）")
    out: dict = {}
    # token 账（`max_tokens`）：**0＝该档不设**（2026-11-25 用户裁定：引擎不替用户
    # 定钱数，用户要设上限自己给正数）。轮数护栏（`max_rounds`）：**0＝该档不设**
    # （批㉚，2026-11-25 用户裁定原话：「轮数上限也是要取消的，防止无限跑，或者模型
    # 内部幻觉死循环，是引擎的防故障机制，而不是你说的设置一个拍脑袋的机制来兜底」）。
    # 两档的负数／非整数／布尔／缺键照旧拒载（fail-closed）。
    for key in ("max_tokens", "max_rounds"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise BankError(f"册子 [run].{key} 缺或不是非负整数（0＝不设；负／非整数＝拒载）")
        out[key] = value
    # 冻笔自动拆批（exp-freeze-split）判据面三键：缺键给缺省（缺省值如设计），
    # 形坏即拒载（照 max_tokens 的护栏措辞同款——BankError 点名）。
    value = raw.get("freeze_split", False)
    if not isinstance(value, bool):
        raise BankError("册子 [run].freeze_split 不是布尔（缺键＝缺省 False）")
    out["freeze_split"] = value
    # 批㊻ 第②件：每题墙钟预算（**跑批级实验配置**）。**缺省无值＝不设**：
    # 缺键给 0（照旧走旧路径，行为逐字节不变）；负数／非整数／布尔＝拒载。
    # 到点＝强制交卷（judged），**不是 abort**——与显式取消语义分开。
    value = raw.get("wall_budget_s", 0)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BankError("册子 [run].wall_budget_s 缺或不是非负整数"
                        "（0＝不设；负／非整数＝拒载）")
    out["wall_budget_s"] = value
    # 批83：**外层**墙钟预算（跑批调用面的输入——外层 `timeout` 的秒数由人给）。
    # 缺省无值＝不设（缺键给 0 ⇒ 跑批层不知道外层剩余 ⇒ 旧路径逐字节不变）；
    # 负数／非整数／布尔＝拒载（照 wall_budget_s 同款）。
    value = raw.get("outer_wall_budget_s", 0)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise BankError("册子 [run].outer_wall_budget_s 缺或不是非负整数"
                        "（0＝不设；负／非整数＝拒载）")
    out["outer_wall_budget_s"] = value
    # 批83：传输死**退避**的启用面（跑批调用面的**运行决策**，不是判据——法册给
    # 「等多久是对的」：core/law/liveness-policy.toml [transport_backoff].base_s）。
    # 缺键＝缺省 False＝关＝零间隔重开＝批⑦ 旧路径逐字节不变；非布尔＝拒载
    # （照 freeze_split 同款）。
    value = raw.get("transport_backoff_enabled", False)
    if not isinstance(value, bool):
        raise BankError("册子 [run].transport_backoff_enabled 不是布尔"
                        "（缺键＝缺省 False＝关）")
    out["transport_backoff_enabled"] = value
    for key, default in (("freeze_split_unit_nodes", 3),
                         ("freeze_split_max_units", 6)):
        value = raw.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise BankError(f"册子 [run].{key} 不是正整数（缺键＝缺省 {default}）")
        out[key] = value
    # 意图循环（exp-intent-loop）判据面三键：缺键给缺省，形坏即拒载（同款措辞）。
    seat = raw.get("intent_loop_seat", "")
    if isinstance(seat, bool) or not isinstance(seat, str):
        raise BankError("册子 [run].intent_loop_seat 不是字符串（缺键＝缺省空串＝缺席）")
    out["intent_loop_seat"] = seat
    rounds = raw.get("intent_loop_gate_rounds", 1)
    if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds <= 0:
        raise BankError("册子 [run].intent_loop_gate_rounds 不是正整数（缺键＝缺省 1）")
    out["intent_loop_gate_rounds"] = rounds
    fb = raw.get("intent_loop_fallback", True)
    if not isinstance(fb, bool):
        raise BankError("册子 [run].intent_loop_fallback 不是布尔（缺键＝缺省 True）")
    out["intent_loop_fallback"] = fb
    fields = raw.get("scorecard_fields")
    if not isinstance(fields, list) or not fields:
        raise BankError("册子 [run].scorecard_fields 缺（成绩账字段闭集须现读）")
    names: list[str] = []
    for name in fields:
        text = str(name or "").strip()
        if not text:
            raise BankError("册子 [run].scorecard_fields 有空条目（字段闭集不许有空名）")
        names.append(text)
    out["scorecard_fields"] = names
    # 三闭集（现读；值在册子里，码里零闭集字面量）：
    #   verdicts／abort_kinds 空表＝拒载（闭集不许空）；skip_terminals 空表＝闸关
    #   （如实，不猜——没有终态可跳，前置闸就是关着的）。
    for key in RUN_CLOSED_SETS:
        values = raw.get(key)
        if values is None:
            values = []
        if not isinstance(values, list):
            raise BankError(f"册子 [run].{key} 缺或不是数组（闭集须现读）")
        closed: list[str] = []
        for value in values:
            text = str(value or "").strip()
            if not text:
                raise BankError(f"册子 [run].{key} 有空条目（闭集不许有空名）")
            closed.append(text)
        if not closed and key != "skip_terminals":
            raise BankError(f"册子 [run].{key} 空表＝拒载（闭集不许空）")
        out[key] = closed
    # 计数轴用的列必须在成绩账字段闭集里（缺列＝轴算不了，拒载不猜）。
    for axis, column, _nullable in SCORECARD_COUNT_AXES:
        if column not in names:
            raise BankError(f"册子 [run].scorecard_fields 缺列 {column!r}"
                            f"（计数轴 {axis} 要用）")
    # 前置闸的终态名与成绩行可记的终态闭集是两处口径：册子改了闭集就改了行为
    # （改判据＝改册子），两处对不上时**不在装载面猜**——真跑到那一步时，行级
    # 校验会按当时的闭集如实判（越闭集即拒载）。
    # 内层写作预算（可选键）：**只留指针**——数值住法源册 core/law/budget-policy.toml
    # 的 [scene.bench.writer]（预算册归一批，2026-11-14，用户裁定「所有的跟预算相关
    # 的地方的预算需要归一到某一个具体的设置」）。缺键＝不注入（工牌原值照旧，不猜）；
    # 指针形不合＝拒载（fail-closed）。旧形 writer_budget_override 退役——原址还留着
    # 数值＝拒载点名（预算数值不许散落：原址只留指针）。
    if "writer_budget_override" in raw:
        raise BankError("册子 [run].writer_budget_override 已退役：预算数值归一到法源册 "
                        "core/law/budget-policy.toml（改写 writer_budget_pointer）")
    if "writer_budget_pointer" in raw:
        pointer = raw["writer_budget_pointer"]
        if not isinstance(pointer, str) or not pointer.strip():
            raise BankError("册子 [run].writer_budget_pointer 必须是非空字符串"
                            "（缺键＝不注入）")
        out["writer_budget_pointer"] = pointer
    return out


def _load_terminals(raw, run: dict) -> dict:
    """册子 [terminals] 段：终态名 → 引擎侧状态键（现读；终态名住册子，码里零字面量）。

    终态名是判据侧的字面量（与 [run].skip_terminals／[run].verdicts 同源），引擎侧的
    状态键是机制侧的名字——两边的对应关系住本段，跑批器据此判「这单停在哪」
    （**推进循环靠它收口**——认不出停法就会空转，所以本段必在）。
    前置闸开关另说：skip_terminals 空表＝闸关（照样判卷，照旧口径）。
    """
    skip_names = list(run.get("skip_terminals") or [])
    if not isinstance(raw, dict):
        raise BankError("册子缺 [terminals] 段（终态名 ↔ 引擎状态键的对应须现读——"
                        "推进循环靠它收口，缺了会空转）")
    states = raw.get("states")
    if not isinstance(states, dict) or not states:
        raise BankError("册子 [terminals].states 缺（终态名 → 引擎状态键的映射须现读）")
    out: dict[str, str] = {}
    for name, key in states.items():
        terminal = str(name or "").strip()
        state_key = str(key or "").strip()
        if not terminal or not state_key:
            raise BankError("册子 [terminals].states 有空条目（终态名与状态键都不许空）")
        out[terminal] = state_key
    verdicts = list(run.get("verdicts") or [])
    # 预算口径批搭车件（2026-11-15）：映射键（终态名——落成绩行 verdict 列的
    # 字面量）必须在 [run].verdicts 闭集内，越集＝拒载点名。这是 bank.toml 头注
    # 「终态闭集与本段对不上＝装载即拒，不猜」的装载面落地：终态名越了闭集，
    # 跑批器落的成绩行在重放面（load_rows）必被拒——与其跑完才炸，装载即拒。
    # 引擎侧状态键（映射的值）是机制侧名字，无闭集可校，不在本面猜。
    # 空段照旧：[terminals] 缺席／states 空＝维持上面的既有拒载口径，本段不新增。
    for name in out:
        if name not in verdicts:
            raise BankError(f"册子 [terminals].states 终态 {name!r} 越 "
                            "[run].verdicts 闭集（闭集须现读："
                            f"{verdicts}；越集＝拒载，不猜）")
    for name in skip_names:
        if name not in out:
            raise BankError(f"册子 [terminals].states 缺终态 {name!r} 的状态键"
                            "（终态闭集与映射对不上＝拒载，不猜）")
    return out


def load_rows(bank, path: Path) -> list[dict]:
    """装载成绩账行（逐行验口径：行级值越闭集＝拒载；缺键记 null 不猜）。

    存量行不打回：没有 abort_kind／ts 键的旧行按 null 记（既有口径——存量行不回填）。
    """
    run = dict(getattr(bank, "run", None) or {})
    verdicts = set(run.get("verdicts") or [])
    kinds = set(run.get("abort_kinds") or [])
    rows: list[dict] = []
    target = Path(path)
    if not target.is_file():
        return rows
    for lineno, line in enumerate(target.read_text(encoding="utf-8").splitlines(),
                                  start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise BankError(f"成绩账第 {lineno} 行不是 JSON：{exc}") from exc
        if not isinstance(row, dict):
            raise BankError(f"成绩账第 {lineno} 行不是表（一行一件）")
        value = str(row.get("verdict"))
        if value not in verdicts:
            raise BankError(f"成绩账第 {lineno} 行 verdict={value!r} 越闭集"
                            f"（闭集须现读：{sorted(verdicts)}）")
        kind = row.get("abort_kind")
        if kind is not None and str(kind) not in kinds:
            raise BankError(f"成绩账第 {lineno} 行 abort_kind={kind!r} 越闭集"
                            f"（闭集须现读：{sorted(kinds)}）")
        rows.append(row)
    return rows


def count_axes(bank) -> list[dict]:
    """成绩账的计数轴清单（轴名／列名／闭集值）：轴名与闭集值现读册子，码里零闭集字面量。

    每根轴一条：{"axis": 轴名, "column": 列名, "values": 闭集值, "nullable": 该列可否缺}。
    可空的轴（死因列）由报告件另立 null 桶——存量行缺键按 null 记（不猜）。
    """
    run = dict(getattr(bank, "run", None) or {})
    out: list[dict] = []
    for axis, column, nullable in SCORECARD_COUNT_AXES:
        out.append({"axis": axis, "column": column,
                    "values": [str(v) for v in (run.get(axis) or [])],
                    "nullable": nullable})
    return out


def load_bank(path: Path | None = None) -> Bank:
    """装载题库（册子 + 题目册），逐题验口径；任一题不合即拒载（fail-closed）。"""
    # 数据根规矩（B-25）：缺省册 ⇒ 数据根＝`bench_data` 键（题面／金标／材料都在那儿）；
    # 调用方自带册子 ⇒ 数据根＝该册所在目录（老规矩：自带的小册子照旧自带题面）。
    if path is None:
        bank_path = DEFAULT_BANK
        root = _wake.path('bench_data')
    else:
        bank_path = Path(path)
        root = bank_path.parent
    doc = _read_toml(bank_path)

    schema_raw = _require_table(doc.get("schema"), "册子 [schema]")
    schema: dict = {}
    for key in ("categories", "env_forms", "gates", "source_fields"):
        values = schema_raw.get(key)
        if not isinstance(values, list) or not values:
            raise BankError(f"册子 [schema].{key} 缺或不是非空数组（闭集须现读）")
        schema[key] = [str(v) for v in values]
    gate_params = schema_raw.get("gate_params")
    if not isinstance(gate_params, dict) or not gate_params:
        raise BankError("册子 [schema].gate_params 缺（judge 参数闭集须现读）")
    schema["gate_params"] = {str(k): [str(p) for p in (v or [])]
                             for k, v in gate_params.items()}
    env_params = schema_raw.get("env_params")
    if not isinstance(env_params, dict) or not env_params:
        raise BankError("册子 [schema].env_params 缺（env 参数闭集须现读）")
    schema["env_params"] = {str(k): [str(p) for p in (v or [])]
                            for k, v in env_params.items()}
    category_map = schema_raw.get("category_map")
    if not isinstance(category_map, dict) or not category_map:
        raise BankError("册子 [schema].category_map 缺（类别→任务类别映射须现读）")
    schema["category_map"] = {str(k): str(v) for k, v in category_map.items()}
    # 批 84：类别级**计划声明**（[schema].plan_map：类别 → 计划名）——可选段。
    # 缺＝没有类别级声明（跑批面照旧走任务类别的缺省计划，逐字节不变）。
    # 在＝装载即验：值须是非空字符串（空串＝形态不合，**拒载**，不许静默回退）；
    # 键须在本册类别闭集里（不在＝非法映射，拒载点名）。
    plan_map_raw = schema_raw.get("plan_map")
    if plan_map_raw is not None:
        if not isinstance(plan_map_raw, dict):
            raise BankError("册子 [schema].plan_map 缺或不是表（类别→计划名映射）")
        plan_map: dict[str, str] = {}
        for key, value in plan_map_raw.items():
            if str(key) not in schema["categories"]:
                raise BankError(
                    f"册子 [schema].plan_map 的类别 {key!r} 不在类别闭集 "
                    f"{schema['categories']}（非法映射）")
            if not isinstance(value, str) or not value.strip():
                raise BankError(
                    f"册子 [schema].plan_map[{key!r}] 缺或不是非空字符串"
                    "（形态不合——不许回退缺省计划）")
            plan_map[str(key)] = value.strip()
        schema["plan_map"] = plan_map

    index = doc.get("question")
    if not isinstance(index, list) or not index:
        raise BankError("册子零题——题库必须有人入册（每考场各就各位）")

    questions: list[Question] = []
    seen: set[str] = set()
    for row in index:
        row = _require_table(row, "册子 [[question]]")
        qid = _require_text(row.get("id"), "册子 [[question]].id", "id")
        book = _require_text(row.get("book"), f"册子 [[question]]（{qid}）.book", "book")
        if qid in seen:
            raise BankError(f"题库 id 重复：{qid!r}（仓内唯一）")
        seen.add(qid)
        # 索引行的在册开关（可选）：**册子索引级说了算**（在册＝在册子索引里）；
        # 缺省＝题目册自带的 enabled（老形照旧，逐字节不变）。
        index_enabled = row.get("enabled")
        if index_enabled is not None and not isinstance(index_enabled, bool):
            raise BankError(f"册子 [[question]]（{qid}）.enabled 不是真布尔")
        # 索引行的类别／出处指针（可选）：带了就得跟题目册**对得上**（对不上
        # ＝拒载点名——指针不许与册面各说各话）。
        index_category = row.get("category")
        if index_category is not None and not isinstance(index_category, str):
            raise BankError(f"册子 [[question]]（{qid}）.category 不是字符串")
        index_source = row.get("source")
        if index_source is not None and not isinstance(index_source, str):
            raise BankError(f"册子 [[question]]（{qid}）.source 不是字符串")
        # 批 84：索引行的**计划声明**（可选）：这一题走哪张计划。
        # 给了就以它为准（跑批面的计划解析入口读它）；缺省＝没声明（照旧走任务类别缺省）。
        index_plan = row.get("plan")
        if index_plan is not None:
            if not isinstance(index_plan, str) or not index_plan.strip():
                raise BankError(
                    f"册子 [[question]]（{qid}）.plan 缺或不是非空字符串"
                    "（形态不合——不许回退缺省计划）")
            index_plan = index_plan.strip()
        questions.append(_load_question(root / book, qid, schema,
                                         enabled_override=index_enabled,
                                         index_category=index_category,
                                         index_source=index_source,
                                         index_plan=index_plan))

    selection = doc.get("selection") if isinstance(doc.get("selection"), dict) else {}
    run = _load_run(doc.get("run"))
    return Bank(path=bank_path, root=root, schema=schema, questions=questions,
                selection=dict(selection), run=run,
                terminals=_load_terminals(doc.get("terminals"), run))


def _validate_verify_targets(qid: str, targets) -> None:
    """卷面 `[question.judge].verify_targets` 验装（批61 件1；可选声明——缺省不验）。

    判据住数据件 core/law/judge-adapters.toml（适配器注册表，代码只求值）：
      * 声明面：表清单，每条 {id, kind}——id 非空文本（验证目标身份）、
        kind 须在适配器注册表 kind 闭集内；
      * 注册面：kind 的注册行 **installed 必须 true**——未注册／注册占位
        （反例床纪律：有真题需求才装）一律拒载（fail-closed）；
      * 越闭集／形不对＝BankError（题目册装载即拒，与 judge 缺参同待遇）。

    **批81 两态化**（工单件2：从零面 F 锚点——「卷面 verify_targets 声明『空』
    合法」）：
      * **缺省（None）** ＝ **不声明**——现状逐字节不变（照批61 先例）；
      * **空表（[]）** ＝ **显式声明「本题没有验证目标」**——**合法**（从零题：
        起点零失败是**常态不是异常**——没有 F 锚点不等于卷面有病）；
      * **非空表** ＝ 逐条验装（照旧）。
    两态的差别是**声明面**的：空表与缺省在**判卷行为**上等价（都没有验证目标），
    差别在**卷面作者是否明说**——明说了＝「本题从零起步，没有失败面锚点」。
    """
    if targets is None:
        return                                  # 可选声明——缺省＝现状逐字节不变
    if not isinstance(targets, list):
        raise BankError(f"题目册 {qid} verify_targets 必须是表清单（可选声明，"
                        "缺省＝不声明；空表＝显式声明「本题无验证目标」；"
                        "整段删掉＝恢复缺省）")
    if not targets:
        return                                  # 批81：空声明合法（从零题）
    registry = _judge_adapters_registry()
    kinds = registry["kinds"]
    seen: set[str] = set()
    for i, row in enumerate(targets):
        if not isinstance(row, dict):
            raise BankError(f"题目册 {qid} verify_targets[{i}] 不是表（要 {{id, kind}}）")
        tid = str(row.get("id") or "").strip()
        if not tid:
            raise BankError(f"题目册 {qid} verify_targets[{i}] 缺 id（验证目标身份不许空）")
        kind = str(row.get("kind") or "").strip()
        if not kind:
            raise BankError(f"题目册 {qid} verify_targets[{i}]（id={tid!r}）缺 kind")
        if kind not in kinds:
            raise BankError(f"题目册 {qid} verify_targets[{i}] kind 越闭集：{kind!r} "
                            f"∉ {list(kinds)}（闭集住 core/law/judge-adapters.toml）")
        if not registry["installed"].get(kind, False):
            raise BankError(f"题目册 {qid} verify_targets[{i}] 引用未安装适配器："
                            f"kind={kind!r} 注册行在册但 installed=false（fail-closed；"
                            "反例床纪律——有真题需求才装）")
        if tid in seen:
            raise BankError(f"题目册 {qid} verify_targets 重复 id：{tid!r}（一目标一行）")
        seen.add(tid)


def _judge_adapters_registry() -> dict:
    """适配器注册表装载（lazy import py/failure_set——单一装载面，不复制判据）。

    py/ 不在盘（判卷独立部署形态）＝fail-closed 拒载：verify_targets 的闭集
    校验缺不了注册表，缺了就别装这份卷面。
    """
    for _d in boot.import_surface_dirs():
        if _d not in sys.path:
            sys.path.insert(0, _d)
    try:
        import failure_set  # noqa: PLC0415——惰性 import（只验装 verify_targets 时走）
    except ImportError as exc:                  # pragma: no cover——部署缺 py/ 面
        raise BankError(f"适配器注册表装载失败（fail-closed）：{exc}") from exc
    reg = failure_set.load_registry()
    return {"kinds": reg["kinds"],
            "installed": {k: bool(row.get("installed", False))
                          for k, row in reg["adapters"].items()}}


def _load_question(path: Path, index_id: str, schema: dict,
                   *, enabled_override: bool | None = None,
                   index_category: str | None = None,
                   index_source: str | None = None,
                   index_plan: str | None = None) -> Question:
    """装载一件题目册并验口径（缺出处／越闭集／judge 缺参／env 缺参一律拒）。

    `enabled_override`（可选）＝**册子索引级的在册开关**：给了就以它为准（索引
    是在册的地方——「在册不跑」靠它表达）；缺省＝题目册自带的 enabled（老形照旧）。
    `index_category`／`index_source`（可选）＝索引行的指针：带了就得跟题目册
    对得上（对不上＝拒载点名）。
    """
    doc = _read_toml(path)
    raw = _require_table(doc.get("question"), f"题目册 {path.name} [question]")
    missing = [f for f in QUESTION_FIELDS if f not in raw]
    if missing:
        # 字段名 → 缺它的说法（缺出处／缺判据／缺环境形——报错要说人话）
        needles = {"source": "出处", "judge": "judge", "env": "环境形"}
        detail = "、".join(f"{f}（{needles.get(f, f)}）" for f in missing)
        raise BankError(f"题目册 {path.name} 缺字段 {missing}（{detail}缺一即拒；"
                        f"字段闭集 {list(QUESTION_FIELDS)}）")
    qid = _require_text(raw.get("id"), f"题目册 {path.name} id", "id")
    if qid != index_id:
        raise BankError(f"题目册 id 与册子索引不一致：册子 {index_id!r} vs "
                        f"题目册 {qid!r}")

    source = _require_table(raw.get("source"), f"题目册 {qid} source")
    origin = _require_text(source.get("origin"), f"题目册 {qid} 出处 origin", "出处")
    license_ = _require_text(source.get("license"), f"题目册 {qid} 出处 license", "许可")
    fingerprint = _require_text(source.get("fingerprint"), f"题目册 {qid} 出处 fingerprint",
                                 "快照指纹")
    source_keys = sorted(source)
    if source_keys != sorted(schema["source_fields"]):
        raise BankError(f"题目册 {qid} 出处字段闭集不符：{source_keys} ≠ "
                        f"{sorted(schema['source_fields'])}")

    category = _require_text(raw.get("category"), f"题目册 {qid} category", "类别")
    if category not in schema["categories"]:
        raise BankError(f"题目册 {qid} 类别越闭集：{category!r} ∉ "
                        f"{schema['categories']}")
    if index_category is not None and index_category != category:
        raise BankError(f"题目册 {qid} 类别与册子索引对不上：索引 {index_category!r} "
                        f"vs 册面 {category!r}（指针不许各说各话）")
    if index_source is not None and index_source != origin:
        raise BankError(f"题目册 {qid} 出处与册子索引对不上：索引 {index_source!r} "
                        f"vs 册面 {origin!r}（指针不许各说各话）")

    judge = _require_table(raw.get("judge"), f"题目册 {qid} judge")
    gate = _require_text(judge.get("gate"), f"题目册 {qid} judge.gate", "judge")
    if gate not in schema["gates"]:
        raise BankError(f"题目册 {qid} judge 判据名越闭集：{gate!r} ∉ {schema['gates']}")
    for param in schema["gate_params"].get(gate, []):
        value = judge.get(param)
        if not isinstance(value, list) or not value:
            raise BankError(f"题目册 {qid} judge 缺参数 {param!r}（判据 {gate} 要求）")
    _validate_verify_targets(qid, judge.get("verify_targets"))

    env = _require_table(raw.get("env"), f"题目册 {qid} env")
    form = _require_text(env.get("form"), f"题目册 {qid} env.form", "环境形")
    if form not in schema["env_forms"]:
        raise BankError(f"题目册 {qid} 环境形越闭集：{form!r} ∉ {schema['env_forms']}")
    for param in schema["env_params"].get(form, []):
        _require_text(env.get(param), f"题目册 {qid} env {param}", "环境形")

    enabled = raw.get("enabled")
    if not isinstance(enabled, bool):
        raise BankError(f"题目册 {qid} enabled 必须是真布尔")
    if enabled_override is not None:
        # 册子索引级的在册开关说了算（「在册不跑」靠它表达）。
        enabled = enabled_override

    task = _require_table(doc.get("task"), f"题目册 {qid} [task]")
    text = _require_text(task.get("text"), f"题目册 {qid} 题面 text", "题面")

    material = doc.get("material") if isinstance(doc.get("material"), dict) else {}
    return Question(id=qid,
                    source={"origin": origin, "license": license_,
                            "fingerprint": fingerprint},
                    category=category, judge=judge, env=env, enabled=enabled,
                    task_text=text, material=dict(material), path=path,
                    plan=str(index_plan or ""))
