"""语义闸（semantic_gate）——bench 考卷进引擎前的全本地闸。

判定次序（施工图口径，experiments/exp-semantic-gate-SPEC.md）：
  政策件装载（缺件／缺段／越闭集＝拒载 fail-closed）→ 结构完备（缺件＝hold＋点名
  缺哪项）→ 语义读数（尽力而为、缺席如实——v1 mode=observe 只读数不卡线，语义读数
  不得触发 hold）→ 终判 pass_through（直通盖章·LLM 暂退记录）。

结构完备按**考卷自身形制**取必查项（批⑤·语义闸形制感知）：法源件点名的「验收判据
项」与「基底项」是类目，各按形制落到具体字段上查——验收判据：nodes_pass 查
fail_to_pass／command 查 accept_cmds（command 形无验收节点，fail_to_pass 不查）；
基底：local-venv 查 base_commit／remote-docker 查 image＋host（远端靶场无起点提交，
base_commit 不查）。缺件名即那个具体字段名（点名要真）。形制不在已知名单＝不猜
（hold）——fail-closed 出口不松。判据只看卷面字段的有无，零任务知识。

判据住数据件（core/law/semantic-gate.toml）：结构项名／读数名／动作名全现读，
代码零闭集字面量（代码只持「已知名 → 求值器」的派发表；法源件里出现未知名＝拒载）。
金标只验在场、**绝不读内容**（金标防泄漏——runtime/tests/test_semantic_gate.py 有
金丝雀考题钉着）。零远端：闸体内无任何远端 transport 路径（本地子进程桥除外；
静态绊线＋动态零调用断言钉着）。

语义读数两项（弱信号读数，不当判卷线——报告如实说语义口径）：
  * tower_link＝判同塔拼对分：题面首段（截 tower_head_chars）↔ 每个验收节点逐对
    打分，出 max/mean＋逐对分（塔判的是同义度，此处是关联读数）；
  * fill_shape＝FT-9A 本地拆解形状：题面（截 fill_input_chars）套真实 breakdown 卡
    prompt（E2E 事故账 #4 教训——手造极简 prompt 出 0-token），读数＝子任务数＋τ
    分布（τ 猜测＝确定性关键词启发，猜不中归 code）。
"""
from __future__ import annotations

import json
import tomllib
from datetime import datetime
from pathlib import Path

from . import local_bridges as bridges_mod

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
RUNTIME = _PATHS.get("engine_runtime")
REPO = boot.repo_root(Path(__file__))
#: 法源件落点（判据住数据件——动作名/结构项名/读数名全现读）。
LAW_PATH = _PATHS.join("core_law", "semantic-gate.toml")


class GatePolicyError(Exception):
    """政策件不合口径（缺段／越闭集／缺键）：闸拒载 fail-closed。"""


# ══════════════════════════════════════════════════════════════════════
# 已知名派发表（代码零闭集字面量：法源件点名，代码只认「名 → 求值器」）
# ══════════════════════════════════════════════════════════════════════

#: 判据形 → 验收判据项的必查字段（验收面在题目册 judge 段）。
#: 形制名照题库册（bank.toml [schema].gates）——本表只给「形制怎么判」的
#: 形状映射（形状不是闭集，是执法面的实现；照 judge.py GATE_SHAPES 先例）。
ACCEPTANCE_FIELDS = {
    "nodes_pass": ("fail_to_pass",),
    "command": ("accept_cmds",),
}
#: 环境形 → 基底项的必查字段（基底面在题目册 env 段）。
#: 形制名照题库册（bank.toml [schema].env_forms）——同上先例。
BASE_FIELDS = {
    "local-venv": ("base_commit",),
    "remote-docker": ("image", "host"),
}


def _field_present(value) -> bool:
    """字段在场：非空清单或非空文本皆算在场（空串／空清单＝缺）。"""
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) > 0
    return bool(str(value or "").strip())


def _judge_form(question) -> str:
    """本卷判据形（nodes_pass／command；不在已知名单＝空串＝不猜）。"""
    judge = getattr(question, "judge", None)
    if not isinstance(judge, dict):
        return ""
    gate = str(judge.get("gate") or "").strip()
    if gate in ACCEPTANCE_FIELDS:
        return gate
    if "fail_to_pass" in judge:
        return "nodes_pass"        # 有验收节点无判据名＝nodes_pass 形（现状口径保留）
    return ""


def _env_form(question) -> str:
    """本卷环境形（local-venv／remote-docker；不在已知名单＝空串＝不猜）。"""
    env = getattr(question, "env", None)
    if not isinstance(env, dict):
        return ""
    form = str(env.get("form") or "").strip()
    return form if form in BASE_FIELDS else ""


def _statement_fields(question) -> list[tuple[str, str]]:
    """题面项：题面非空（与形制无关）。"""
    if str(getattr(question, "task_text", "") or "").strip():
        return [("problem_statement", "ok")]
    return [("problem_statement", "缺：题面（problem_statement）为空")]


def _acceptance_fields(question) -> list[tuple[str, str]]:
    """验收判据项（形制感知）：判据形定必查字段——nodes_pass→fail_to_pass／
    command→accept_cmds（command 形无验收节点，fail_to_pass **不查**）。
    判据形不在已知名单＝不猜：缺项即判据形本身（judge.gate）。"""
    form = _judge_form(question)
    if not form:
        return [("judge.gate",
                 "缺：判据形不在已知名单（nodes_pass／command）——不猜（fail-closed）")]
    judge = getattr(question, "judge", None)
    judge = judge if isinstance(judge, dict) else {}
    out: list[tuple[str, str]] = []
    for field in ACCEPTANCE_FIELDS[form]:
        if _field_present(judge.get(field)):
            out.append((field, "ok"))
        else:
            out.append((field, f"缺：{field} 为空（{form} 形的验收判据）"))
    return out


def _base_fields(question) -> list[tuple[str, str]]:
    """基底项（形制感知）：环境形定必查字段——local-venv→base_commit／
    remote-docker→image＋host（remote-docker 形无起点提交，base_commit **不查**）。
    环境形不在已知名单＝不猜：缺项即环境形本身（env.form）。"""
    form = _env_form(question)
    if not form:
        return [("env.form",
                 "缺：环境形不在已知名单（local-venv／remote-docker）——不猜（fail-closed）")]
    env = getattr(question, "env", None)
    env = env if isinstance(env, dict) else {}
    out: list[tuple[str, str]] = []
    for field in BASE_FIELDS[form]:
        if _field_present(env.get(field)):
            out.append((field, "ok"))
        else:
            out.append((field, f"缺：env.{field} 不在场（{form} 形的基底面）"))
    return out


#: 结构完备项的已知求值器（值＝(字段名, 判定人话) 清单）。
#: 批⑤·形制感知：法源件点名的「验收判据项」（fail_to_pass）与「基底项」
#: （base_commit）是**类目**——各按考卷自身形制落到具体字段上查：验收判据
#: nodes_pass→fail_to_pass／command→accept_cmds；基底 local-venv→base_commit／
#: remote-docker→image＋host。缺件名即那个具体字段名（点名要真：command 卷缺
#: 的是 accept_cmds，不是 fail_to_pass；remote-docker 卷缺的是 image／host，
#: 不是 base_commit）。形制不在已知名单＝不猜（缺件 hold）——fail-closed 不松。
KNOWN_STRUCTURE_ITEMS = {
    "problem_statement": _statement_fields,
    "fail_to_pass": _acceptance_fields,
    "base_commit": _base_fields,
}


def _gold_present(question) -> str:
    """金标件在盘（只验在场，绝不读内容——金标防泄漏）。

    批⑪（2026-11-19）：swebench-verified 形考卷的金标是**内嵌全文**
    （[material].gold_patch 非空文本——真基准转换器逐字进卷），不是盘上路径。
    在场判据按形制感知：卷面带非空 gold_patch 全文即 ok（只验非空，不读内容）；
    否则照旧查盘上路径件。
    """
    mat = getattr(question, "material", None) or {}
    if str(mat.get("gold_patch") or "").strip():
        return "ok"
    from . import runner as runnermod          # 惰性 import：runner 顶层接线本件，避免环
    paths = runnermod.gold_files(question)
    if not paths:
        return "缺：金标件不在盘（题目没带金标材料）"
    absent = [str(p) for p in paths if not p.exists()]
    if absent:
        return "缺：金标件不在盘（" + "、".join(absent[:2]) + "）"
    return "ok"


def _gold_fields(question) -> list[tuple[str, str]]:
    """金标项：金标件在盘（只验在场，绝不读内容——金标防泄漏）。"""
    return [("gold_present", _gold_present(question))]


KNOWN_STRUCTURE_ITEMS["gold_present"] = _gold_fields

#: 语义读数的已知名（builder 见文件后半段；登记在 KNOWN_READINGS）。
_READING_BUILDERS: dict = {}

#: 动作闭集的已知名（pass_through＝直通盖章；hold＝结构缺件候人——fail-closed 出口）。
KNOWN_ACTIONS = ("pass_through", "hold")

#: v1 认识的语义模式（只出不卡；enforce 等立线后的模式属后续批——出现即拒载）。
KNOWN_MODES = ("observe",)

#: 闸账可产字段的已知名（法源 [ledger].fields 须是它的子集且必含 id/action）。
KNOWN_LEDGER_FIELDS = ("id", "ts", "structure", "semantic", "action", "llm_standdown")


# ══════════════════════════════════════════════════════════════════════
# 政策件装载（fail-closed：缺段／越闭集／缺键即拒载）
# ══════════════════════════════════════════════════════════════════════

def _require_table(doc: dict, section: str) -> dict:
    value = doc.get(section)
    if not isinstance(value, dict):
        raise GatePolicyError(f"政策件缺 [{section}] 段（闸拒载 fail-closed）")
    return value


def _require_names(section: dict, key: str, known, where: str,
                   *, required: tuple = ()) -> list[str]:
    """名列表现读＋越闭集即拒（required＝闸程序自身必需的名——缺一即拒）。"""
    values = section.get(key)
    if not isinstance(values, list) or not values:
        raise GatePolicyError(f"政策件 [{where}].{key} 缺或不是非空数组（闭集须现读）")
    names: list[str] = []
    for value in values:
        name = str(value or "").strip()
        if not name:
            raise GatePolicyError(f"政策件 [{where}].{key} 有空条目（闭集不许有空名）")
        if name not in known:
            raise GatePolicyError(
                f"政策件 [{where}].{key} 越闭集：{name!r} ∉ 已知名 {list(known)}")
        names.append(name)
    for want in required:
        if want not in names:
            raise GatePolicyError(
                f"政策件 [{where}].{key} 缺必需名 {want!r}（闸须有过与拦两个出口）")
    return names


def _require_pos_int(section: dict, key: str, where: str) -> int:
    value = section.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GatePolicyError(f"政策件 [{where}].{key} 缺或不是正整数")
    return value


def load_policy(path: Path | None = None) -> dict:
    """装载法源件并验口径（缺段／越闭集／缺键＝GatePolicyError——闸拒载）。"""
    law_path = Path(path) if path is not None else LAW_PATH
    try:
        doc = tomllib.loads(law_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GatePolicyError(f"政策件缺：{law_path}（闸拒载 fail-closed）") from exc
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise GatePolicyError(f"政策件读不了（fail-closed）：{law_path}：{exc}") from exc

    structure = _require_table(doc, "structure")
    items = _require_names(structure, "items", tuple(KNOWN_STRUCTURE_ITEMS), "structure")

    semantic = _require_table(doc, "semantic")
    mode = str(semantic.get("mode") or "").strip()
    if mode not in KNOWN_MODES:
        raise GatePolicyError(
            f"政策件 [semantic].mode 越闭集：{mode!r} ∉ {list(KNOWN_MODES)}"
            "（v1 只出读数不卡线）")
    readings = _require_names(semantic, "readings", tuple(_READING_BUILDERS), "semantic")
    tau_kinds = semantic.get("tau_kinds")
    if not isinstance(tau_kinds, list) or not tau_kinds or \
            not all(isinstance(k, str) and k.strip() for k in tau_kinds) or \
            len(set(tau_kinds)) != len(tau_kinds):
        raise GatePolicyError("政策件 [semantic].tau_kinds 缺或不是无重复的字符串数组")
    if not isinstance(semantic.get("thresholds"), dict):
        raise GatePolicyError("政策件缺 [semantic.thresholds] 段（阈值留位段须在——"
                              "未校准 v1 标注住此）")
    thresholds = semantic["thresholds"]
    # 校准开关接闸（立线批前的捎带件）：旧名 calibrated 已根除——它与
    # [chat.thresholds] 的同名异义撞车（两处一个名、两个意思）。段内出现旧名
    # ＝拒载（防新旧并存）；新名 bench_calibrated 翻旗而本闸仍不消费阈值
    # （mode 在只读数的一档）＝拒载——翻旗未接线不许静默。
    if "calibrated" in thresholds:
        raise GatePolicyError("政策件 [semantic.thresholds].calibrated 是旧名（已根除）"
                              "——新名 bench_calibrated（根除与 [chat.thresholds] 的同名异义）")
    bench_calibrated = thresholds.get("bench_calibrated", False)
    if not isinstance(bench_calibrated, bool):
        raise GatePolicyError("政策件 [semantic.thresholds].bench_calibrated 必须是真布尔")
    if bench_calibrated and mode in KNOWN_MODES:
        raise GatePolicyError(
            f"翻旗未接线：{mode} 不消费阈值"
            "（[semantic.thresholds].bench_calibrated=true 而本闸仍只出读数）")
    # 读数参数：只有截长两项（2026-11-25 裁定撤掉 fill_max_tokens——引擎不替模型
    # 定输出额度，FT-9A 的天花板在模型资产侧）。
    params = {key: _require_pos_int(semantic, key, "semantic")
              for key in ("tower_head_chars", "fill_input_chars")}

    action = _require_table(doc, "action")
    names = _require_names(action, "names", KNOWN_ACTIONS, "action",
                           required=KNOWN_ACTIONS)

    bridge = _require_table(doc, "bridge")
    for key in ("tower_runner", "judge_runner", "fill_runner"):
        rel = str(bridge.get(key) or "").strip()
        if not rel or not (REPO / rel).is_file():
            raise GatePolicyError(f"政策件 [bridge].{key} 缺或 runner 脚本不在盘：{rel}")
    for key in ("tower_python_env", "fill_python_env"):
        if not str(bridge.get(key) or "").strip():
            raise GatePolicyError(f"政策件 [bridge].{key} 缺（解释器 env 名须现读）")
    for key in ("tower_read_timeout", "fill_read_timeout"):
        _require_pos_int(bridge, key, "bridge")
    if not str(bridge.get("keys_rel") or "").strip():
        raise GatePolicyError("政策件 [bridge].keys_rel 缺（接入件落点须现读）")
    for sub, keys in (("tower_files", ("env_onnx", "env_vocab", "section", "onnx", "vocab")),
                      ("fill_files", ("env_wiring", "section", "wiring"))):
        table = bridge.get(sub)
        if not isinstance(table, dict):
            raise GatePolicyError(f"政策件缺 [bridge.{sub}] 段（模型件路径键须现读）")
        for key in keys:
            if not str(table.get(key) or "").strip():
                raise GatePolicyError(f"政策件 [bridge.{sub}].{key} 缺")

    # 模型资产面（模型资产入仓批）：装载即验的清单落点与消费面指认（fail-closed——
    # 清单不在盘／面不在册即闸拒载；面角色闭集住清单 [faces]）。
    models = bridge.get("models")
    if not isinstance(models, dict):
        raise GatePolicyError("政策件缺 [bridge.models] 段（装载即验须现读）")
    assets_law = str(models.get("assets_law") or "").strip()
    if not assets_law or not (REPO / assets_law).is_file():
        raise GatePolicyError(f"政策件 [bridge.models].assets_law 缺或清单不在盘：{assets_law}")
    from . import model_assets as ma
    assets = ma.load_law(REPO / assets_law)
    for key in ("tower_face", "fill_face"):
        face = str(models.get(key) or "").strip()
        if not face:
            raise GatePolicyError(f"政策件 [bridge.models].{key} 缺（消费面须现读）")
        if face not in assets["faces"]:
            raise GatePolicyError(
                f"政策件 [bridge.models].{key} 越清单 [faces] 闭集：{face!r}")

    ledger = _require_table(doc, "ledger")
    fields = _require_names(ledger, "fields", KNOWN_LEDGER_FIELDS, "ledger")
    for want in ("id", "action"):
        if want not in fields:
            raise GatePolicyError(f"政策件 [ledger].fields 缺必需键 {want!r}")

    return {"structure": {"items": items},
            "semantic": {"mode": mode, "readings": readings,
                         "tau_kinds": [str(k) for k in tau_kinds],
                         "bench_calibrated": bench_calibrated, **params},
            "action": {"names": names},
            "bridge": dict(bridge),
            "ledger": {"fields": fields}}


def ledger_profile(policy: dict) -> dict:
    """闸账的现读档案：字段闭集、出路闭集、出路列名。

    给日报投影件用——**段名与闭集名都住在闸体**，投影件源码里零闭集字面量
    （闭集单一事实源：政策件现读，投影件只读不算）。
    """
    return {"fields": list(policy["ledger"]["fields"]),
            "outs": list(policy["action"]["names"]),
            "out_column": "action"}


def default_bridges(policy: dict) -> bridges_mod.BridgeSet:
    """缺省桥对（判同塔＋填卡；判桥在册占位不消费）——懒启动，缺席首问才现。"""
    cfg = policy["bridge"]
    return bridges_mod.BridgeSet(tower=bridges_mod.TowerLinkBridge(cfg),
                                 fill=bridges_mod.FillCardBridge(cfg))


# ══════════════════════════════════════════════════════════════════════
# 填卡 prompt（真实流水线形）＋宽松 JSON 抽出＋τ 猜测——逐字承 py/chat_entry.py
# （E2E-V4 谱系；runtime 侧不 import py/——两根纪律，故同文持有）
# ══════════════════════════════════════════════════════════════════════

FILL_PROMPT_BODY = (
    "\n\n根容器教学：本命题是意图根容器——容器不是需求，本身没有可验收的交付，不许裁叶"
    "（leaf 只能 false）。必须把整条意图拆成至少一条子命题（children 非空）。\n\n"
    "拆解教学：子命题＝交付必须满足的最小可独立显现的性质，再拆必出无法独立显现的碎片"
    "（原子口径）。拆不动就裁叶。子命题各管一事、互相不重；不要把交付物本体或本命题的"
    "复述当子命题。并列默认合为一条：共享同一交付面的并列对象（含连词并列与列举）一律"
    "合成一条子命题，不是一条对一条。唯一的例外：命题原文用顿号逐字列了清单（「A、B、C」形），"
    "且每一项确能各自独立验收时，才许按清单逐项拆——此时每条子项用对象形"
    "（text＋independent_acceptance 写明各自的验收办法），且子项文字必须逐字落在原文列举的"
    "元素上（元素取纯词：首项句首成分与末项句尾成分不是元素，别抄进子项；两字元素须整词逐字）。\n"
    "清单之外没有逐项拆；拿不准就合并。\n\n"
    "叶判教学：何答叶——本命题已经是单一可独立验收的交付（有自己的验收命令可写）、"
    "没有需要分别验收的独立子面时，答 {\"children\": [], \"leaf\": true}。何拆细——子命题"
    "各有独立的验收面（各自要一条判据来验）才值得各成一条；「一句话里的多个动作」不等于"
    "「多个子命题」。一句纪律：拆细不是必选项、叶是正常答——深度超界的节点会被流水线自动"
    "判叶（decompose 0.9.1 深度界），指望它兜底＝白烧轮数。\n\n"
    "answer 的固定 JSON 结构（逐槽照填）：\n"
    "{\"children\": [\"一句话子命题\", {\"text\": \"一句话子命题\", \"independent_acceptance\": "
    "\"一句话：这条各自怎么独立验收\"}], \"leaf\": false}\n"
    "children＝子命题清单（每条一句、能独立验收——普通子命题给字符串；只有原文顿号清单的"
    "逐项拆给对象形：text＋independent_acceptance 两键，子项文字逐字落在原文列举的元素上）；"
    "leaf＝本命题是否拆到头（叶）。\n\n"
    "规矩：children 非空则 leaf 必为 false；children 空则 leaf 必为 true。本卡只问拆解，"
    "不问疑问、不问验收。收表闸按字段名如实报违例。"
)


def fill_prompt(intent: str) -> str:
    """deep 席 prompt 面（机械拼装）：[breakdown卡] 前缀＋命题＋节点＋内容/源句＋教学段
    （逐字承 py/chat_entry.py fill_prompt——FT-9A 按卡形训练，判同归一不劳填卡器）。"""
    it = str(intent)
    return (f"[breakdown卡]\n命题（只问拆解）：\n节点：N-0001\n内容：{it}\n源句：\nS01：{it}\n"
            + FILL_PROMPT_BODY)


def extract_json(text: str):
    """宽松 JSON 抽出（首个 { 起配平括号取一段解析；抠不出返回 None——照 driver 哑通道）。"""
    if not isinstance(text, str):
        return None
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except Exception:                    # noqa: BLE001——配平段解析不了即弃
                    return None
    return None


def guess_tau(text: str) -> str:
    """τ 猜测（确定性关键词启发，MVP 粗粒度；猜不中归 code——逐字承 py/chat_entry.py）。"""
    t = str(text).casefold()
    if any(k in t for k in ("测试", "断言", "selftest", "test")):
        return "test"
    if any(k in t for k in ("文档", "说明", "铭牌", "readme", "doc")):
        return "doc"
    if any(k in t for k in ("配置", "参数", "政策", "toml", "config")):
        return "config"
    return "code"


def parse_children(raw: str) -> list[str]:
    """从填卡回复抠子命题文本（children 主形＋items 容错形——承 py/chat_entry.py
    DeepDecomposer._parse；越形抛 ValueError("响应不合形")——不收残破半截）。"""
    doc = extract_json(raw)
    if not isinstance(doc, dict):
        raise ValueError("响应不合形")
    if isinstance(doc.get("children"), list):
        if not isinstance(doc.get("leaf"), bool):
            raise ValueError("响应不合形")
        if doc["leaf"] or not doc["children"]:
            return []                               # 拆到头＝空子命题，如实入账
        out = []
        for c in doc["children"]:
            if isinstance(c, str):
                text = c.strip()
            elif isinstance(c, dict):
                text = str(c.get("text") or c.get("content") or "").strip()
            else:
                raise ValueError("响应不合形")
            if not text:
                raise ValueError("响应不合形")
            out.append(text)
        return out
    if isinstance(doc.get("items"), list):          # llm 席出口形（容错面）
        out = []
        for c in doc["items"]:
            if not isinstance(c, dict):
                raise ValueError("响应不合形")
            text = str(c.get("text", "")).strip()
            if not text:
                raise ValueError("响应不合形")
            out.append(text)
        return out
    raise ValueError("响应不合形")


# ══════════════════════════════════════════════════════════════════════
# 语义读数（弱信号关联读数——v1 mode=observe 只出读数不卡线）
# ══════════════════════════════════════════════════════════════════════

def _read_tower_link(question, policy: dict, bridges) -> dict:
    """tower_link：题面首段↔每个验收节点逐对打分（max/mean＋逐对分）。"""
    head = str(question.task_text or "").strip().split("\n\n")[0]
    head = head[:policy["semantic"]["tower_head_chars"]]
    judge = getattr(question, "judge", None)
    judge = judge if isinstance(judge, dict) else {}
    nodes = [str(n) for n in (judge.get("fail_to_pass") or [])]
    pairs = [(head, node) for node in nodes]
    if not pairs:
        # command 形考卷无验收节点——无对可打（如实记缺席，不冒充读数；读数不卡线）
        return {"status": "absent", "reason": "无验收节点——无对可打（command 形考卷）"}
    try:
        scores = bridges.tower.scores(pairs)
    except bridges_mod.BridgeAbsent as exc:
        return {"status": "absent", "reason": str(exc)}
    if len(scores) != len(pairs):
        return {"status": "absent", "reason": bridges_mod.TOWER_ABSENT[0]}  # 答非所问＝缺席
    rounded = [round(float(s), 6) for s in scores]
    return {"status": "ok", "pairs": len(pairs), "max": max(rounded),
            "mean": round(sum(rounded) / len(rounded), 6), "scores": rounded}


def _read_fill_shape(question, policy: dict, bridges) -> dict:
    """fill_shape：FT-9A 吃题面（截 fill_input_chars）的拆解形状（子任务数＋τ 分布）。

    2026-11-25 裁定：**不向上限参数传值**——引擎不替模型定输出额度（原先传的是
    法源册的 fill_max_tokens＝320，该键已撤）。填卡器桥按模型资产自带的天花板走。
    """
    text = str(question.task_text or "")[:policy["semantic"]["fill_input_chars"]]
    try:
        resp = bridges.fill.generate(fill_prompt(text))
    except bridges_mod.BridgeAbsent as exc:
        return {"status": "absent", "reason": str(exc)}
    gen = int(resp.get("n_gen_tokens") or 0)
    if resp.get("truncated"):
        # 截断＝JSON 残缺即弃（不猜半截）——如实记缺席，不冒充读数
        return {"status": "absent", "reason": "响应不合形",
                "n_gen_tokens": gen, "truncated": True}
    try:
        children = parse_children(resp.get("content") or "")
    except ValueError:
        return {"status": "absent", "reason": "响应不合形", "n_gen_tokens": gen}
    tau = {kind: 0 for kind in policy["semantic"]["tau_kinds"]}
    for child in children:
        guess = guess_tau(child)
        tau[guess] = tau.get(guess, 0) + 1
    return {"status": "ok", "children": len(children), "tau": tau,
            "n_gen_tokens": gen}


_READING_BUILDERS.update({"tower_link": _read_tower_link,
                          "fill_shape": _read_fill_shape})


# ══════════════════════════════════════════════════════════════════════
# 闸判定（结构完备→语义读数→终判）＋闸账（append-only，独立于成绩账）
# ══════════════════════════════════════════════════════════════════════

def _hold_name(policy: dict) -> str:
    return "hold" if "hold" in policy["action"]["names"] else policy["action"]["names"][-1]


def _pass_name(policy: dict) -> str:
    return "pass_through" if "pass_through" in policy["action"]["names"] \
        else policy["action"]["names"][0]


def structure_face(question, policy: dict) -> dict:
    """结构完备面（逐项求值；缺件点名——名按考卷形制现读）。

    法源件点名的结构项是**类目**（题面／验收判据／基底／金标）：每个类目按
    考卷自身形制落到具体字段上查（nodes_pass→fail_to_pass、command→accept_cmds；
    local-venv→base_commit、remote-docker→image＋host）——缺件名即那个具体
    字段名（点名要真：command 卷缺的是 accept_cmds，不是 fail_to_pass）。
    """
    items: dict = {}
    for name in policy["structure"]["items"]:
        for field, verdict in KNOWN_STRUCTURE_ITEMS[name](question):
            items[field] = verdict
    missing = [field for field, verdict in items.items() if verdict != "ok"]
    return {"verdict": "incomplete" if missing else "complete",
            "items": items, "missing": missing}


def evaluate(question, *, policy: dict | None = None,
             bridges=None) -> dict:
    """单题过闸（纯求值不落账）：结构完备→语义读数→终判。"""
    policy = policy if policy is not None else load_policy()
    if bridges is None:
        bridges = default_bridges(policy)
    structure = structure_face(question, policy)
    semantic: dict = {}
    if structure["missing"]:
        # 结构缺件＝hold（fail-closed 出口）：语义读数不出（候人补件后再读）
        for name in policy["semantic"]["readings"]:
            semantic[name] = {"status": "absent",
                              "reason": "结构缺件 hold——不读数"}
        action, standdown = _hold_name(policy), False
    else:
        for name in policy["semantic"]["readings"]:
            semantic[name] = _READING_BUILDERS[name](question, policy, bridges)
        # mode=observe：语义读数不卡线——读数缺席/低分都不拦（不冒充也不拦人）
        action, standdown = _pass_name(policy), True
    row = {"id": question.id,
           "ts": datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z"),
           "structure": structure, "semantic": semantic, "action": action,
           "llm_standdown": standdown}
    return {field: row[field] for field in policy["ledger"]["fields"]}


def gate_ledger_path(root=None) -> Path:
    """闸账落点（generated/bench/gate.ndjson——独立于成绩账）。"""
    from . import runner as runnermod
    base = Path(root) if root is not None else runnermod.bench_root()
    return base / "gate.ndjson"


def append_gate_row(row: dict, *, policy: dict | None = None, root=None) -> Path:
    """追加一行闸账（只追加不改写；字段闭集现读法源件）。"""
    policy = policy if policy is not None else load_policy()
    path = gate_ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {k: row.get(k) for k in policy["ledger"]["fields"]}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return path


def read_gate_ledger(root=None) -> list[dict]:
    """读闸账（重放可重算报告）。"""
    path = gate_ledger_path(root)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def gate_one(bank, qid: str, *, policy: dict | None = None,
             bridges=None, root=None) -> dict:
    """单题过闸并落闸账（`sih bench gate <id>` 的体；run 前置闸同款）。"""
    policy = policy if policy is not None else load_policy()
    row = evaluate(bank.question(qid), policy=policy, bridges=bridges)
    append_gate_row(row, policy=policy, root=root)
    return row


def gate_all(bank, *, ids: list[str] | None = None,
             policy: dict | None = None, bridges=None, root=None) -> dict:
    """全量过闸（缺省逐题全册；缺席/红逐题兜住不炸整批）。"""
    policy = policy if policy is not None else load_policy()
    targets = list(ids) if ids else [q.id for q in bank.questions]
    rows = []
    for qid in targets:
        try:
            rows.append(gate_one(bank, qid, policy=policy, bridges=bridges, root=root))
        except Exception as exc:                    # noqa: BLE001——逐题兜住，如实记
            rows.append({"id": qid, "action": "error",
                         "error": f"{type(exc).__name__}: {exc}"})
    by_action: dict[str, int] = {}
    for row in rows:
        name = str(row.get("action") or "error")
        by_action[name] = by_action.get(name, 0) + 1
    return {"total": len(rows), "by_action": by_action, "rows": rows}
