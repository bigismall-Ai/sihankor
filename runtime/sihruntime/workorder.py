"""工单执法面（workorder）——判据住 core/law/workorder-policy.toml，本件只求值。

工单批执法面（分支 law/workorder-roundtable，2026-11-10）第 2/3/4 处改动的共底。
法源：AGT-17~20（core/mathematical-model/agent-runtime.toml，立法面已落 commit 9f8b13c）；
政策件收三件闭集（包线快照字段／来源标记／事件词表）——**本件不硬编码闭集**，
一切字段名、来源标记、事件名、verdict 值都从政策件现读；加载失败＝拒绝（fail-closed，
政策件头注释「加载即验」节）。

三处消费：
  engine.create   开仓前校验（字段闭集合规＋sealed_hash 重算对上＋来源假设认准 AGT-17）
  gateway         批次对表（重算对不上→workorder.voided，AGT-18）
  engine._finish  收工判定（包线内验收命令→batch.judged，AGT-19／AGT-20）
"""
from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

from .canon import canonical_json, sha16

ROOT = Path(__file__).resolve().parents[2]          # sihankor/（仓根，与 context.py 同口径）
POLICY_ENV = "SIH_WORKORDER_POLICY"
POLICY_PATH = ROOT / "core" / "law" / "workorder-policy.toml"
# 旧 str 任务白名单（照 SIH_CTX_LEGACY_WHITELIST 同款结构）：变量不设或文件不在
# ＝名单空＝旧任务一律拒（fail-closed）。
LEGACY_WHITELIST_ENV = "SIH_WO_LEGACY_WHITELIST"
# 意图事件账（AGT-17 的来源假设状态面）——py/intent_events.py 写、本件只读。
INTENT_EVENTS_ENV = "SIH_INTENT_EVENTS"
INTENT_EVENTS_PATH = ROOT / "core" / "law" / "intent-events.ndjson"
# 假设生命周期参数件（[hypothesis] 段：κ 两值＋状态词）——认准态词现读、缺件即拒
# （假设链接账批 law/intent-hypothesis-e2e，2026-11-10）。与 py/intent_events.py 的
# 同式读法零 import 对表（测试钉同值）。
INTENT_PARAMS_ENV = "SIH_INTENT_PARAMS"
INTENT_PARAMS_PATH = ROOT / "core" / "law" / "intent-chain-params.toml"


class WorkorderError(Exception):
    """工单不合口径：fail-closed，不开仓／不判卷。"""


#: 可选格的类型闭集（政策件声明的类型名 → 求值式）——代码只认这几名，
#: 政策件声明了表外的类型名＝政策件缺陷，拒载（fail-closed，不许当 str 蒙过）。
#: str 型：须是非空串（声明格在却填空＝没填，不许半吊子值进快照）。
OPTIONAL_TYPES = {
    "bool": lambda v: isinstance(v, bool),
    "str": lambda v: isinstance(v, str) and bool(v.strip()),
}


def policy_path() -> Path:
    return Path(os.environ.get(POLICY_ENV, "") or POLICY_PATH)


def load_policy(path: Path | None = None) -> dict:
    """加载政策件并取三件闭集（失败关闭——工单面无判据不执法）。"""
    p = Path(path) if path is not None else policy_path()
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise WorkorderError(f"工单政策件读不了（fail-closed）：{p}：{exc}") from exc
    try:
        envelope_fields = [str(x) for x in doc["workorder"]["envelope_fields"]]
        accept_cmd_fields = [str(x) for x in doc["workorder"]["accept_cmd_fields"]]
        provenance = [str(x) for x in doc["workorder"]["provenance"]]
        kinds = [str(x) for x in doc["events"]["kinds"]]
        verdict_values = [str(x) for x in doc["events"]["verdict_values"]]
    except (KeyError, TypeError) as exc:
        raise WorkorderError(f"工单政策件缺闭集段（fail-closed）：{exc}") from exc
    # ctx-first 实验批（experimental/ctx-loop）：判卷载荷闭集（八格）现读——
    # 越闭集拒载（fail-closed），代码零私设字段名。
    jp = (doc.get("events") or {}).get("judged_payload") or {}
    judged_payload = {
        "fields": [str(x) for x in (jp.get("fields") or [])],
        "required": [str(x) for x in (jp.get("required") or [])],
    }
    # R-07（fv 一期 2026-11-15）可选字段闭集：缺段＝无可选格（旧政策件照载）；
    # 声明了就整段合口径（表＋每格名→类型）。
    optional: dict[str, str] = {}
    opt_rows = doc["workorder"].get("envelope_fields_optional")
    types = doc["workorder"].get("envelope_optional_types")
    if opt_rows is not None:
        if not isinstance(opt_rows, list) or not isinstance(types, dict):
            raise WorkorderError(
                "工单政策件可选字段段不合口径（envelope_fields_optional 须数组、"
                "envelope_optional_types 须表，fail-closed）")
        for name in opt_rows:
            optional[str(name)] = str(types.get(str(name), ""))
        # 类型名越闭集＝政策件缺陷（fail-closed）：不许当 str 蒙过。
        for name, tname in sorted(optional.items()):
            if tname not in OPTIONAL_TYPES:
                raise WorkorderError(
                    f"工单政策件可选字段 {name} 的类型 {tname!r} 不在闭集 "
                    f"{sorted(OPTIONAL_TYPES)}（fail-closed）")
    # 意图树桥段（批 88a）：缺段＝无桥（旧政策件照载，代码零私设字段名）。
    ib = (doc.get("workorder") or {}).get("intent_bridge") or {}
    intent_bridge = {
        "event": str(ib.get("event") or ""),
        "fields": [str(x) for x in (ib.get("fields") or [])],
        "ref_field": str(ib.get("ref_field") or ""),
        "ref_pattern": str(ib.get("ref_pattern") or ""),
        "payload_keys": {str(k): str(v) for k, v in (ib.get("payload_keys") or {}).items()},
    }
    return {"envelope_fields": envelope_fields, "accept_cmd_fields": accept_cmd_fields,
            "provenance": provenance, "kinds": kinds, "verdict_values": verdict_values,
            "envelope_fields_optional": optional,
            "intent_bridge": intent_bridge,
            "judged_payload": judged_payload}


def event_kinds(policy: dict) -> dict[str, str]:
    """事件词表 → 结构角色名（封口/作废/判卷）。按尾段（最后一个 `.` 后）对应，
    名字本体从政策件 [events].kinds 现读——政策件改词，执法面自动跟（不匹配即拒）。"""
    out: dict[str, str] = {}
    for kind in policy["kinds"]:
        tail = kind.rsplit(".", 1)[-1]
        out[tail] = kind
    for role in ("sealed", "voided", "judged"):
        if role not in out:
            raise WorkorderError(
                f"工单政策件事件词表缺 .{role} 型（kinds={policy['kinds']}）")
    return out


def judged_payload_closed(policy: dict) -> tuple[list[str], list[str]]:
    """判卷载荷闭集与必备集（政策件 `[events.judged_payload]` 现读）。"""
    spec = (policy or {}).get("judged_payload") or {}
    return list(spec.get("fields") or []), list(spec.get("required") or [])


def check_judged_payload(payload: dict, policy: dict) -> None:
    """判卷载荷合不合闭集：**越闭集拒载**／缺必备即拒载（fail-closed）。

    闭集住政策件 `[events.judged_payload]`（八格）——代码零私设字段名。
    """
    fields, required = judged_payload_closed(policy)
    if not fields:
        raise WorkorderError(
            "工单政策件缺 [events.judged_payload] 段（判卷载荷闭集住数据件；"
            "fail-closed）")
    extra = sorted(set(payload or {}) - set(fields))
    if extra:
        raise WorkorderError(
            f"判卷载荷多字段 {extra}（闭集恰 {sorted(fields)}；越闭集拒载）")
    missing = sorted(set(required) - set(payload or {}))
    if missing:
        raise WorkorderError(
            f"判卷载荷缺必备字段 {missing}（闭集 {sorted(fields)}）")


def envelope_sha16(envelope: dict) -> str:
    """封口哈希：包线快照（除 sealed_hash 自身——哈希不能哈希自己）canonical JSON
    全文哈希，照仓里 sha16 口径（canon.py，与账本链同式）。"""
    body = {k: v for k, v in envelope.items() if k != "sealed_hash"}
    return sha16(canonical_json(body))


def validate_envelope(envelope, policy: dict, task_class: str = "",
                      targets_open_classes: tuple[str, ...] | list[str] = ()) -> list[str]:
    """包线快照合不合口径（政策件三闭集逐条求值）；返回问题清单（空＝合规）。

    施工类批（law/construction-class，2026-11-15）按类别放行 targets 开集：
      * ``output_schema`` 是结构表且显式带 ``targets`` 键、值为空表时——
        - 类别在 ``targets_open_classes``（住 tasks.toml ``wo_targets_open``，施工类）
          → 合法（目标不预钉，交付集合由 present 对账纪律守）；
        - 类别给了但不在开集（bugfix/recreate 等照旧）→ 拒（targets 空＝没预钉目标）；
        - 类别没给（旧 str 任务路径/旧工单）→ 照旧行为逐字节不变（不拒）。
      * ``targets`` 键不在（bench 形 string schema 等）→ 不在本规则的辖域，照旧。
    开集类清单由调用方从任务类别表现算（判据住数据件，本件不写类别名面量）。
    """
    if not isinstance(envelope, dict):
        return [f"包线快照不是表：{type(envelope).__name__}"]
    problems: list[str] = []
    want = set(policy["envelope_fields"])
    # R-07（fv 一期）/批 88a（意图树桥）：可选声明格（pure——声明幂等，缺省 true；
    # intent_tree_*——树指纹）在闭集外另有小闭集；在则合型（类型照政策件声明），
    # 不在＝缺省，不报缺不报多。政策件给了类型名却不在类型闭集＝政策件缺陷，拒。
    opt_spec = policy.get("envelope_fields_optional") or {}
    if isinstance(opt_spec, dict):
        optional_types = {str(k): str(v) for k, v in opt_spec.items()}
    else:
        optional_types = {str(k): "" for k in opt_spec}
    optional = set(optional_types)
    got = set(envelope)
    missing = sorted(want - got)
    extra = sorted(got - want - optional)
    if missing:
        problems.append(f"包线字段缺 {missing}（闭集恰 {sorted(want)}）")
    if extra:
        problems.append(f"包线字段多 {extra}（闭集恰 {sorted(want | optional)}，"
                        f"其中可选 {sorted(optional)}）")
    if missing:
        return problems                      # 缺字段时后面判不了，先报缺
    for field in sorted(optional & got):
        tname = optional_types.get(field, "")
        if not tname:
            continue                       # 政策件没声明类型＝判不了型（不越判）
        check = OPTIONAL_TYPES.get(tname)
        if check is None:
            problems.append(f"包线可选字段 {field} 的类型 {tname!r} 不在闭集 "
                            f"{sorted(OPTIONAL_TYPES)}（政策件缺陷，fail-closed）")
            continue
        if not check(envelope[field]):
            problems.append(
                f"包线可选字段 {field} 越型（政策件声明类型 {tname!r}；"
                f"str 型须非空串，bool 型须 true/false）：{envelope[field]!r}")
    # 意图树桥（批 88a）：引用格只许指向本会话物件库的 artifact: ref——
    # 形状照政策件声明的正则（代码不私设形状）。
    bridge = policy.get("intent_bridge") or {}
    ref_field = str(bridge.get("ref_field") or "")
    ref_pattern = str(bridge.get("ref_pattern") or "")
    if ref_field and ref_pattern and ref_field in got:
        ref_val = envelope.get(ref_field)
        if not isinstance(ref_val, str) or not re.fullmatch(ref_pattern, ref_val):
            problems.append(
                f"包线可选字段 {ref_field} 形状不合（须匹配 {ref_pattern}——"
                f"只许指向本会话物件库的 artifact: ref）：{ref_val!r}")
    if not str(envelope.get("source_hyp") or "").strip():
        problems.append("source_hyp 为空（AGT-17：开工吃的包线须挂来源假设）")
    kappa = envelope.get("kappa_at_seal")
    if isinstance(kappa, bool) or not isinstance(kappa, (int, float)) \
            or not (0.0 <= float(kappa) <= 1.0):
        problems.append(f"kappa_at_seal 越值域（0≤κ≤1，INT-21）：{kappa!r}")
    cmds = envelope.get("accept_cmds")
    if not isinstance(cmds, list) or not cmds:
        problems.append("accept_cmds 为空（AGT-17：包线非空）")
    else:
        cmd_fields = set(policy["accept_cmd_fields"])
        for i, row in enumerate(cmds, 1):
            if not isinstance(row, dict):
                problems.append(f"accept_cmds 第 {i} 条不是表")
                continue
            bad = sorted(set(row) ^ cmd_fields)
            if bad:
                problems.append(f"accept_cmds 第 {i} 条字段不符闭集（差 {bad}）")
                continue
            if not str(row.get("cmd") or "").strip():
                problems.append(f"accept_cmds 第 {i} 条 cmd 为空")
            if row.get("provenance") not in policy["provenance"]:
                problems.append(
                    f"accept_cmds 第 {i} 条 provenance 越闭集 "
                    f"（{row.get('provenance')!r} 不在 {policy['provenance']}）")
    if envelope.get("output_schema") is None:
        problems.append("output_schema 缺位（验收命令的判值对象形）")
    # 施工类批：targets 开集按类别放行（上面注释里的三条）。
    schema = envelope.get("output_schema")
    if isinstance(schema, dict) and "targets" in schema:
        targets = schema.get("targets")
        if isinstance(targets, list) and not targets:
            cls = str(task_class or "").strip()
            open_classes = {str(c) for c in (targets_open_classes or ())}
            if cls and cls not in open_classes:
                problems.append(
                    f"output_schema.targets 空（类别 {cls} 的工单须预钉目标；"
                    "targets 开集类别："
                    f"{'、'.join(sorted(open_classes)) if open_classes else '无'}）")
    sealed = envelope.get("sealed_hash")
    if not isinstance(sealed, str) or not sealed.strip():
        problems.append("sealed_hash 缺位（AGT-17：未封口不许开工）")
    elif sealed != envelope_sha16(envelope):
        problems.append(f"sealed_hash 与重算不符：记 {sealed}，算 {envelope_sha16(envelope)}")
    return problems


def resolve_workorder(workorder) -> tuple[dict, str]:
    """工单引用（JSON 件路径）或对象 → (envelope, wo_ref)；引用读不了即拒。"""
    if isinstance(workorder, dict):
        return dict(workorder), ""
    p = Path(workorder)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkorderError(f"工单件读不了（fail-closed）：{p}：{exc}") from exc
    if not isinstance(doc, dict):
        raise WorkorderError(f"工单件不是表：{p}")
    return doc, str(p)


def read_workorder_file(wo_ref: str) -> dict:
    """批次对表用：按引用重读工单件（读不了即拒——不许静默继续，AGT-18）。"""
    p = Path(wo_ref)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise WorkorderError(f"工单件重读失败（AGT-18 对不了表）：{wo_ref}：{exc}") from exc
    if not isinstance(doc, dict):
        raise WorkorderError(f"工单件不是表：{wo_ref}")
    return doc


# ---- 意图事件账（只读面；写者＝py/intent_events.py，口径 sha16(prev|type|canon)) ----

def _intent_events_path() -> Path:
    return Path(os.environ.get(INTENT_EVENTS_ENV, "") or INTENT_EVENTS_PATH)


def hypothesis_params(path: Path | None = None) -> dict:
    """读参数件 [hypothesis] 段（κ 两值＋状态词两枚）——与 py/intent_events.hyp_params
    同式（零 import，对表测试钉同值）。缺件/缺段/缺键/κ 越承诺域/状态词空或同词
    ＝ WorkorderError（fail-closed，不许硬编码兜底）。"""
    p = Path(path) if path is not None else Path(
        os.environ.get(INTENT_PARAMS_ENV, "") or INTENT_PARAMS_PATH)
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise WorkorderError(f"假设参数件读不了（fail-closed）：{p}：{exc}") from exc
    if not isinstance(doc.get("hypothesis"), dict):
        raise WorkorderError(f"假设参数件缺 [hypothesis] 段（fail-closed）：{p}")
    sec = doc["hypothesis"]
    try:
        out = {"kappa_initial": str(sec["kappa_initial"]),
               "kappa_confirmed": str(sec["kappa_confirmed"]),
               "state_unconfirmed": str(sec["state_unconfirmed"]),
               "state_confirmed": str(sec["state_confirmed"])}
    except (KeyError, TypeError) as exc:
        raise WorkorderError(
            f"假设参数件 [hypothesis] 段缺键（fail-closed）：{exc}") from exc
    from fractions import Fraction
    for key in ("kappa_initial", "kappa_confirmed"):
        try:
            v = Fraction(out[key])
        except (ValueError, ZeroDivisionError) as exc:
            raise WorkorderError(
                f"假设参数件 {key} 不是有理数串：{out[key]!r}") from exc
        if not (0 <= v <= 1):
            raise WorkorderError(
                f"假设参数件 {key} 越承诺域 [0,1]（INT-21）：{out[key]!r}")
    if not out["state_unconfirmed"] or not out["state_confirmed"] \
            or out["state_unconfirmed"] == out["state_confirmed"]:
        raise WorkorderError(
            f"假设参数件状态词不合口径（须两枚非空异词）：{out!r}")
    return out


def confirmed_state() -> str:
    """认准态词（AGT-17 的 intent.C）从参数件 [hypothesis] 现读——缺件/缺段即拒。"""
    return hypothesis_params()["state_confirmed"]


def hypothesis_confirmed(h: str) -> tuple[bool, str, str]:
    """来源假设认准没有（AGT-17：intent.state(h) = intent.C——C 字面住参数件）。

    重放意图事件账取该假设最新 (state, kappa)；账不在场／假设不在账＝未认准
    （fail-closed：不猜、不放行）。返回 (认准?, kappa串, 说明)。
    """
    h = str(h or "").strip()
    if not h:
        return False, "", "source_hyp 为空"
    want_state = confirmed_state()                     # 认准态词现读（fail-closed）
    p = _intent_events_path()
    if not p.is_file():
        return False, "", f"意图事件账不在场：{p}（假设状态无从对表）"
    import hashlib
    state, kappa = "", ""
    prev = "0" * 16
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as exc:
            raise WorkorderError(f"意图事件账坏行（fail-closed）：{exc}") from exc
        payload = ev.get("payload") or {}
        if not isinstance(payload, dict):
            raise WorkorderError("意图事件账坏行：payload 不是表（fail-closed）")
        if str(payload.get("h") or "") == h:
            state = str(payload.get("state") or "")
            kappa = str(payload.get("kappa") or "")
        # 哈希链逐行验（与 py/intent_events 同式）：账被改过就不许开工
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        want = hashlib.sha256((prev + "|" + str(ev.get("type") or "") + "|" + body)
                              .encode("utf-8")).hexdigest()[:16]
        if ev.get("hash") != want or ev.get("prev") != prev:
            raise WorkorderError("意图事件账哈希链断（fail-closed，不认准）")
        prev = str(ev.get("hash") or "")
    if state != want_state:
        return False, kappa, f"假设 {h} 现态 {state!r}≠认准（{want_state}）"
    return True, kappa, ""


# ---- 旧 str 任务白名单（照 SIH_CTX_LEGACY_WHITELIST 同款结构）----

def legacy_whitelist() -> tuple[list[dict], list[str]]:
    """读旧任务白名单；返回 (合法条目, 问题)。变量不设／文件不在＝条目空＝不放行。

    文件形（TOML，只认这几个键）：

        [[legacy]]
        task_sha16 = "<16位十六进制：任务全文 sha16>"
        why = "…"            # 人读理由（必填、非空）
        signed_by = "…"      # 登记人（不参与匹配）
    """
    raw = os.environ.get(LEGACY_WHITELIST_ENV, "").strip()
    if not raw:
        return [], []                    # 缺省：没有白名单这回事
    path = Path(raw)
    if not path.is_file():
        return [], [f"旧任务白名单文件不在场：{path}（{LEGACY_WHITELIST_ENV} 指了路；不放行）"]
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [], [f"旧任务白名单读不了：{exc}（不放行）"]
    entries = doc.get("legacy", [])
    if not isinstance(entries, list):
        return [], ["旧任务白名单形状不合口径：`legacy` 须是条目数组（不放行）"]
    clean: list[dict] = []
    problems: list[str] = []
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            problems.append(f"旧任务白名单第 {n} 条不是表（拒）")
            continue
        bad: list[str] = []
        digest = entry.get("task_sha16")
        if not isinstance(digest, str) or len(digest) != 16 \
                or not all(ch in "0123456789abcdefABCDEF" for ch in digest):
            bad.append("task_sha16 不是 16 位十六进制")
        if not isinstance(entry.get("why"), str) or not entry["why"].strip():
            bad.append("缺 why（非空理由必填）")
        if bad:
            problems.append(f"旧任务白名单第 {n} 条不合口径：{'；'.join(bad)}（拒）")
            continue
        clean.append(entry)
    return clean, problems


def legacy_task_allowed(task: str) -> tuple[bool, str]:
    """旧 str 任务在不在白名单（逐条 task_sha16 对上＋why 非空）。"""
    clean, problems = legacy_whitelist()
    if problems:
        return False, "；".join(problems)
    digest = sha16(task)
    for entry in clean:
        if entry["task_sha16"].lower() == digest:
            return True, str(entry.get("signed_by", ""))
    return False, f"旧 str 任务不在白名单（task_sha16={digest}；SIH_WO_LEGACY_WHITELIST）"


# ---- 同会话绑定（批 88b）：工单封口 ↔ 意图树编译（读侧派生，零写）----

def intent_workorder_binding(session_dir) -> dict:
    """**同会话账**里取「工单封口 ↔ 意图树编译」绑定（读侧派生，零写）。

    绑定四件：`{sealed_hash, tree_sha16, pipeline_sha, tree_ref}`——
      * `sealed_hash`：该会话账上**最近**一条 `workorder.sealed` 事件的封口哈希；
      * `tree_sha16`／`pipeline_sha`／`tree_ref`：该会话账上**最近**一条
        `intent.compiled` 事件的载荷键（键名与载荷取数映射**现读**政策件
        `[workorder.intent_bridge]`，代码零私设字段名）。

    **缺任一事件＝无绑定**（返回 `{}`，不猜、不跨会话重放）：没有封口就没有工单，
    没有编译就没有树——两件缺一即不成立。

    **绝不改写已封口包线**：本函数只读账，既不写事件、也不写第二本权威账，
    更不把树节点复制进 `targets`／`accept_cmds`（AGT-18/19 冻结面不动）。

    口径（全在政策件里）：
      * 事件型（`workorder.sealed`／`intent.compiled`）→ 政策件 `[events].kinds`
        与 `[workorder.intent_bridge].event` 现读；
      * 载荷取数键 → 政策件 `[workorder.intent_bridge].payload_keys` 现读。

    旧非 intent_pre 会话（账上无 `intent.compiled`）→ 返回 `{}`（无绑定），
    旧路径逐字节不变。
    """
    policy = load_policy()
    bridge = policy.get("intent_bridge") or {}
    compiled_event = str(bridge.get("event") or "")
    payload_keys = {str(k): str(v) for k, v in (bridge.get("payload_keys") or {}).items()}
    # 封口事件型：从政策件事件词表按尾段取（`sealed` 那一族）。
    sealed_event = ""
    for kind in policy["kinds"]:
        if kind.rsplit(".", 1)[-1] == "sealed":
            sealed_event = kind
            break
    if not sealed_event or not compiled_event or not payload_keys:
        # 政策件缺桥段／缺事件型＝无桥可读（fail-closed：不猜，返回无绑定）。
        return {}
    ledger_path = Path(session_dir) / "ledger.ndjson"
    if not ledger_path.is_file():
        return {}
    sealed_payload: dict | None = None
    compiled_payload: dict | None = None
    try:
        lines = ledger_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    for line in lines:
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue                      # 坏行跳过（账坏由别处执法），不猜
        if not isinstance(ev, dict):
            continue
        kind = str(ev.get("type") or "")
        payload = ev.get("payload")
        if not isinstance(payload, dict):
            continue
        if kind == sealed_event:
            sealed_payload = payload     # 后写的盖前写的（取最近一条）
        elif kind == compiled_event:
            compiled_payload = payload
    if sealed_payload is None or compiled_payload is None:
        return {}                         # 缺任一事件＝无绑定
    sealed_hash = str(sealed_payload.get("sealed_hash") or "")
    if not sealed_hash:
        return {}
    binding = {"sealed_hash": sealed_hash}
    # 三格取数：载荷键名现读政策件映射（可选格名 → 载荷键）；缺一格＝该格空串
    # （半棵指纹不补、不猜）。返回键＝载荷键名（tree_sha16／pipeline_sha／tree_ref）。
    for cell, key in payload_keys.items():
        value = compiled_payload.get(key) if key else None
        binding[key] = str(value) if isinstance(value, str) else ""
    return binding
