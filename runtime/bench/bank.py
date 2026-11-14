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
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
DEFAULT_BANK = BENCH_DIR / "bank.toml"

#: 题册一件的字段闭集（记录的结构面；类别／环境形等**判据闭集**在册子里现读）。
QUESTION_FIELDS = ("id", "source", "category", "judge", "env", "enabled")

#: 册子 [run] 段的必带键（真模型档：硬护栏 ＋ 成绩账字段闭集）。
RUN_FIELDS = ("max_tokens", "max_rounds", "scorecard_fields")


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
    #: 真模型档的册子段 [run]（护栏 ＋ 成绩账字段闭集；装载即验，缺一即拒载）。
    run: dict = field(default_factory=dict)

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
    """
    if not isinstance(raw, dict):
        raise BankError("册子缺 [run] 段（真模型档护栏与成绩账字段闭集须现读；"
                        f"必带键 {list(RUN_FIELDS)}）")
    out: dict = {}
    for key in ("max_tokens", "max_rounds"):
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise BankError(f"册子 [run].{key} 缺或不是正整数（护栏缺一即拒）")
        out[key] = value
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
    # 内层写作预算覆盖（可选键）：0＝不设（外层护栏独扛收口）；缺键＝不注入。
    # 坏形即拒载——判据不许猜（fail-closed）。
    if "writer_budget_override" in raw:
        override = raw["writer_budget_override"]
        if isinstance(override, bool) or not isinstance(override, int) or override < 0:
            raise BankError("册子 [run].writer_budget_override 不是非负整数"
                            "（0＝不设预算；缺键＝不注入）")
        out["writer_budget_override"] = override
    return out


def load_bank(path: Path | None = None) -> Bank:
    """装载题库（册子 + 题目册），逐题验口径；任一题不合即拒载（fail-closed）。"""
    bank_path = Path(path) if path is not None else DEFAULT_BANK
    doc = _read_toml(bank_path)
    root = bank_path.parent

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
        questions.append(_load_question(root / book, qid, schema))

    selection = doc.get("selection") if isinstance(doc.get("selection"), dict) else {}
    return Bank(path=bank_path, root=root, schema=schema, questions=questions,
                selection=dict(selection), run=_load_run(doc.get("run")))


def _load_question(path: Path, index_id: str, schema: dict) -> Question:
    """装载一件题目册并验口径（缺出处／越闭集／judge 缺参／env 缺参一律拒）。"""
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

    judge = _require_table(raw.get("judge"), f"题目册 {qid} judge")
    gate = _require_text(judge.get("gate"), f"题目册 {qid} judge.gate", "judge")
    if gate not in schema["gates"]:
        raise BankError(f"题目册 {qid} judge 判据名越闭集：{gate!r} ∉ {schema['gates']}")
    for param in schema["gate_params"].get(gate, []):
        value = judge.get(param)
        if not isinstance(value, list) or not value:
            raise BankError(f"题目册 {qid} judge 缺参数 {param!r}（判据 {gate} 要求）")

    env = _require_table(raw.get("env"), f"题目册 {qid} env")
    form = _require_text(env.get("form"), f"题目册 {qid} env.form", "环境形")
    if form not in schema["env_forms"]:
        raise BankError(f"题目册 {qid} 环境形越闭集：{form!r} ∉ {schema['env_forms']}")
    for param in schema["env_params"].get(form, []):
        _require_text(env.get(param), f"题目册 {qid} env {param}", "环境形")

    enabled = raw.get("enabled")
    if not isinstance(enabled, bool):
        raise BankError(f"题目册 {qid} enabled 必须是真布尔")

    task = _require_table(doc.get("task"), f"题目册 {qid} [task]")
    text = _require_text(task.get("text"), f"题目册 {qid} 题面 text", "题面")

    material = doc.get("material") if isinstance(doc.get("material"), dict) else {}
    return Question(id=qid,
                    source={"origin": origin, "license": license_,
                            "fingerprint": fingerprint},
                    category=category, judge=judge, env=env, enabled=enabled,
                    task_text=text, material=dict(material), path=path)
