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

P0-4 任务有效性闸（law/p0-task-validity，2026-12-01）：开仓校验并入 spec 验收子句→
accept 断言覆盖表（coverage_table／coverage_problems）——封口时每条 spec 验收子句
至少被一条验收命令覆盖，缺覆盖／伪覆盖即拒封口；判据住政策件
[workorder.task_validity]，本件零私设字段名。

P0-4 收口（二审同日）：封口与读取分治——封口强制面 seal_problems（新封口必须带
覆盖表＋逐条 covers＋钉 policy_fp 现行法版；无钉版旧形只在覆盖豁免白名单
coverage_whitelist 在册时放行，豁免判据＝登记在册的封口哈希，不是「两格都不带」
的形状推断）；读取面（批次对表／账本折叠／判卷收口）不重验封口口径，既存旧账
照 AGT-18 冻结面照旧可读可判。
"""
from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

from .canon import canonical_json, sha16

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
ROOT = boot.repo_root(Path(__file__))               # sihankor/（仓根，与 context.py 同口径）
POLICY_ENV = "SIH_WORKORDER_POLICY"
POLICY_PATH = _PATHS.join("core_law", "workorder-policy.toml")
# 旧 str 任务白名单（照 SIH_CTX_LEGACY_WHITELIST 同款结构）：变量不设或文件不在
# ＝名单空＝旧任务一律拒（fail-closed）。
LEGACY_WHITELIST_ENV = "SIH_WO_LEGACY_WHITELIST"
# 覆盖豁免名单（P0-4 收口）：既存旧账（无 policy_fp 的完整旧形工单）逐条登记
# sealed_hash 才许封口／续跑——变量不设或文件不在＝名单空＝不放行（fail-closed）。
COVERAGE_WHITELIST_ENV = "SIH_WO_COVERAGE_WHITELIST"
# 意图事件账（AGT-17 的来源假设状态面）——py/intent_events.py 写、本件只读。
INTENT_EVENTS_ENV = "SIH_INTENT_EVENTS"
INTENT_EVENTS_PATH = _PATHS.join("core_law", "intent-events.ndjson")
# 假设生命周期参数件（[hypothesis] 段：κ 两值＋状态词）——认准态词现读、缺件即拒
# （假设链接账批 law/intent-hypothesis-e2e，2026-11-10）。与 py/intent_events.py 的
# 同式读法零 import 对表（测试钉同值）。
INTENT_PARAMS_ENV = "SIH_INTENT_PARAMS"
INTENT_PARAMS_PATH = _PATHS.join("core_law", "intent-chain-params.toml")


class WorkorderError(Exception):
    """工单不合口径：fail-closed，不开仓／不判卷。"""


#: 可选格的类型闭集（政策件声明的类型名 → 求值式）——代码只认这几名，
#: 政策件声明了表外的类型名＝政策件缺陷，拒载（fail-closed，不许当 str 蒙过）。
#: str 型：须是非空串（声明格在却填空＝没填，不许半吊子值进快照）。
#: clause_list 型（P0-4 任务有效性闸，law/p0-task-validity）：spec 验收子句清单——
#: 非空表、逐条是表（行形与覆盖判据住政策件 [workorder.task_validity]，本闭集只管形状）。
OPTIONAL_TYPES = {
    "bool": lambda v: isinstance(v, bool),
    "str": lambda v: isinstance(v, str) and bool(v.strip()),
    "clause_list": lambda v: isinstance(v, list) and bool(v)
                          and all(isinstance(row, dict) for row in v),
}


def policy_path() -> Path:
    return Path(os.environ.get(POLICY_ENV, "") or POLICY_PATH)


def policy_version(text: str) -> str:
    """政策指纹＝全文哈希（含注释与空白；前缀 wp:）——机器派生，政策件不写字面量
    version（政策件头注声明本式；与 canon.sha16 同式，py/eyes.policy_version 同款）。"""
    return "wp:" + sha16(text)


def load_policy(path: Path | None = None) -> dict:
    """加载政策件并取三件闭集（失败关闭——工单面无判据不执法）。"""
    p = Path(path) if path is not None else policy_path()
    try:
        text = p.read_text(encoding="utf-8")
        doc = tomllib.loads(text)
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
    # 修订链 [[superseded]]（P0-4 起有链）：被本版取代的政策指纹入链——旧形工单按其
    # 封口时口径验（版本豁免，不静默降级；政策件头注声明本口径）。装载即验：条目须
    # 是表、指纹须形如 wp:<16hex>（越形＝政策件缺陷，拒载）。链上放谁的指纹属立法
    # 内容（是否真为被取代版本由人对法面审——数据断言在测试面钉链首≠本版）。
    current_fp = policy_version(text)
    superseded = doc.get("superseded") or []
    if not isinstance(superseded, list):
        raise WorkorderError("工单政策件 [[superseded]] 须是条目数组（fail-closed）")
    for i, row in enumerate(superseded, 1):
        if not isinstance(row, dict):
            raise WorkorderError(
                f"工单政策件 [[superseded]] 第 {i} 条不是表（fail-closed）")
        fp = str(row.get("fingerprint") or "")
        if not re.fullmatch(r"wp:[0-9a-f]{16}", fp):
            raise WorkorderError(
                f"工单政策件 [[superseded]] 第 {i} 条指纹须形如 wp:<16hex>，收到 {fp!r}")
    # P0-4 任务有效性闸判据段（[workorder.task_validity]，law/p0-task-validity）：
    # 段缺＝闸未立（旧政策件照载，零执法——与 intent_bridge 同款口径）；段在则逐键
    # 必齐＋与可选格声明交叉对表（错一件＝政策件缺陷，拒载——判据住数据件，本件
    # 零私设字段名）。
    tv_raw = (doc.get("workorder") or {}).get("task_validity")
    tv: dict = {}
    if tv_raw is not None:
        if not isinstance(tv_raw, dict):
            raise WorkorderError(
                "工单政策件 [workorder.task_validity] 不是表（fail-closed）")
        try:
            clauses_field = str(tv_raw["clauses_field"])
            clause_id_field = str(tv_raw["clause_id_field"])
            clause_fields = [str(x) for x in tv_raw["clause_fields"]]
            clause_id_pattern = str(tv_raw["clause_id_pattern"])
            covers_field = str(tv_raw["covers_field"])
        except (KeyError, TypeError) as exc:
            raise WorkorderError(
                f"工单政策件 [workorder.task_validity] 缺键（fail-closed）：{exc}") from exc
        # 交叉对表三道（政策件自洽——错一件即缺陷，拒载）：
        #   ① clauses_field 须已入包线可选格闭集、且类型声明为 clause_list；
        #   ② clause_fields 须含 id 格；id 形须可编译；
        #   ③ covers_field 须非空、不撞 accept_cmd 必填格（它是行上可选格）。
        if clauses_field not in optional:
            raise WorkorderError(
                f"工单政策件 task_validity.clauses_field {clauses_field!r} 未入 "
                f"envelope_fields_optional（可选格闭集；fail-closed）")
        if optional.get(clauses_field) != "clause_list":
            raise WorkorderError(
                f"工单政策件 {clauses_field} 的类型须声明为 clause_list"
                f"（现 {optional.get(clauses_field)!r}；fail-closed）")
        if clause_id_field not in clause_fields:
            raise WorkorderError(
                f"工单政策件 task_validity.clause_fields 缺 id 格 "
                f"{clause_id_field!r}（fail-closed）")
        try:
            re.compile(clause_id_pattern)
        except re.error as exc:
            raise WorkorderError(
                f"工单政策件 task_validity.clause_id_pattern 编译不了（fail-closed）：{exc}") from exc
        if not covers_field or covers_field in set(accept_cmd_fields):
            raise WorkorderError(
                f"工单政策件 task_validity.covers_field {covers_field!r} 为空或撞 "
                f"accept_cmd 必填格（fail-closed）")
        # 收口交叉对表（二审）：封口强制面开了，law_fp_field 须已声明为 str 可选格
        # ——钉版格没立＝政策件缺陷，拒载（钉版是「新封口≠既存旧账」的判据本体）。
        if tv_raw.get("seal_requires_clauses"):
            law_fp_field = str(tv_raw.get("law_fp_field") or "")
            if not law_fp_field or optional.get(law_fp_field) != "str":
                raise WorkorderError(
                    f"工单政策件 task_validity.seal_requires_clauses=true 须有 "
                    f"law_fp_field 且已在 envelope_fields_optional 声明为 str 可选格"
                    f"（现 {law_fp_field!r}→{optional.get(law_fp_field)!r}；fail-closed）")
        else:
            law_fp_field = str(tv_raw.get("law_fp_field") or "")
        tv = {"seal_requires_clauses": bool(tv_raw.get("seal_requires_clauses")),
              "clauses_field": clauses_field,
              "clause_id_field": clause_id_field,
              "clause_fields": clause_fields,
              "clause_id_pattern": clause_id_pattern,
              "covers_field": covers_field,
              "law_fp_field": law_fp_field}
    return {"envelope_fields": envelope_fields, "accept_cmd_fields": accept_cmd_fields,
            "provenance": provenance, "kinds": kinds, "verdict_values": verdict_values,
            "envelope_fields_optional": optional,
            "intent_bridge": intent_bridge,
            "judged_payload": judged_payload,
            "task_validity": tv,
            "policy_version": current_fp}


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


# ---- P0-4 任务有效性闸（law/p0-task-validity，2026-12-01）----
# spec 验收子句→accept 断言覆盖表。病根＝验收命令真跑过、但没测 spec 要求的那件事
# （命令级通过≠任务有效）。判据全住政策件 [workorder.task_validity]，本件只求值：
#   * 子句带稳定 id（形状照政策件声明的 clause_id_pattern 整串匹配）；
#   * 每条 accept_cmd 必须声明 covers（覆盖的子句 id 清单）；
#   * 封口时每个子句至少被一条 accept_cmd 覆盖——缺覆盖即拒封口；
#   * covers 引未声明 id＝伪覆盖，同拒（覆盖表只认声明过的 id）。
# 旧工单兼容（版本豁免，不静默降级）：accept_clauses 与 covers 两格全不带的完整旧形
# 工单照政策件 [[superseded]] 链首条声明的旧口径验（封口哈希逐字节不变）；有 covers
# 无子句表的半新半旧形＝伪覆盖形，拒——豁免只认完整旧形。


def task_validity(policy: dict) -> dict | None:
    """覆盖闸判据（政策件 [workorder.task_validity] 现读）；段缺＝闸未立（None）。"""
    tv = (policy or {}).get("task_validity")
    return tv if isinstance(tv, dict) and tv else None


def coverage_table(envelope: dict, policy: dict) -> dict:
    """覆盖表机械复算（P0-4）：纯函数零 IO，封口校验、测试与账面复算同锚这一张表。

    返回：
      {"table":    {子句 id: [覆盖它的 accept_cmd 序号（1 起始），升序]},
       "uncovered": [无任何命令覆盖的子句 id（升序)],
       "dangling":  [covers 引了但子句表没声明的 id（升序)]}
    子句表不在场（旧形工单／闸未立）＝无覆盖表可言，三键皆空表。
    """
    empty = {"table": {}, "uncovered": [], "dangling": []}
    tv = task_validity(policy)
    if not tv or not isinstance(envelope, dict):
        return empty
    rows = envelope.get(tv["clauses_field"])
    if not isinstance(rows, list):
        return empty
    cmds = envelope.get("accept_cmds") or []
    table: dict[str, list[int]] = {}
    id_field = tv["clause_id_field"]
    covers_field = tv["covers_field"]
    for row in rows:
        if isinstance(row, dict):
            cid = str(row.get(id_field) or "")
            if cid:
                table[cid] = []
    for i, cmd in enumerate(cmds, 1):
        if not isinstance(cmd, dict):
            continue
        for raw in cmd.get(covers_field) or []:
            cid = str(raw)
            if cid in table and i not in table[cid]:
                table[cid].append(i)
    uncovered = sorted(cid for cid, covered in table.items() if not covered)
    declared = set(table)
    dangling = sorted({str(raw) for cmd in cmds if isinstance(cmd, dict)
                       for raw in (cmd.get(covers_field) or [])
                       if str(raw) not in declared})
    return {"table": table, "uncovered": uncovered, "dangling": dangling}


def coverage_problems(envelope: dict, policy: dict) -> list[str]:
    """P0-4 任务有效性闸求值（封口校验的组成面）；返回问题清单（空＝合规）。

    口径（判据全住政策件 [workorder.task_validity]，本件零私设字段名）：
      ① 子句表不在场：任一 accept_cmd 行带了 covers＝伪覆盖形（覆盖表无从对表），拒；
        两格全不带＝完整旧形，版本豁免照旧放行（[[superseded]] 链首条声明的口径）；
      ② 子句表在场：须非空（空表＝假声明）；子句行恰合 clause_fields 闭集、id 合形
        且唯一、其余格非空串；每条 accept_cmd 必须声明 covers（非空、无重、逐个 id
        在子句表内）；每个子句至少被一条命令覆盖（缺覆盖＝封口拒）。
    """
    tv = task_validity(policy)
    if not tv:
        return []
    clauses_field = tv["clauses_field"]
    covers_field = tv["covers_field"]
    id_field = tv["clause_id_field"]
    pattern = tv["clause_id_pattern"]
    problems: list[str] = []
    envelope = envelope if isinstance(envelope, dict) else {}
    rows = envelope.get(clauses_field)
    cmds = envelope.get("accept_cmds") or []
    if not isinstance(rows, list):
        if any(isinstance(c, dict) and covers_field in c for c in cmds):
            problems.append(
                f"accept_cmds 声明了 {covers_field} 却无 {clauses_field} 子句表"
                f"（覆盖表无从对表——伪覆盖形，拒）")
        return problems                      # 完整旧形＝版本豁免，无覆盖问题
    if not rows:
        problems.append(
            f"{clauses_field} 为空表（要么声明子句要么不带此格——空表＝假声明，拒）")
        return problems
    clause_fields = set(tv["clause_fields"])
    content_fields = [f for f in tv["clause_fields"] if f != id_field]
    seen: dict[str, int] = {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            problems.append(f"{clauses_field} 第 {i} 条不是表")
            continue
        bad = sorted(set(row) ^ clause_fields)
        if bad:
            problems.append(f"{clauses_field} 第 {i} 条字段不符闭集（差 {bad}）")
            continue
        cid = str(row.get(id_field) or "")
        if not re.fullmatch(pattern, cid):
            problems.append(
                f"{clauses_field} 第 {i} 条 id 越形（须整串匹配 {pattern}）：{cid!r}")
            continue
        if cid in seen:
            problems.append(
                f"{clauses_field} 子句 id 重复：{cid!r}（第 {seen[cid]} 条与第 {i} 条"
                "——id 稳定唯一，覆盖表按 id 对表）")
            continue
        seen[cid] = i
        for field in content_fields:
            value = row.get(field)
            if not isinstance(value, str) or not value.strip():
                problems.append(
                    f"{clauses_field} 第 {i} 条 {field} 为空（子句须带非空内容）")
    declared = set(seen)
    for i, cmd in enumerate(cmds, 1):
        if not isinstance(cmd, dict):
            continue                         # 非表行已由包线闭集检查点名，不重报
        covers = cmd.get(covers_field)
        if covers_field not in cmd:
            problems.append(
                f"accept_cmds 第 {i} 条未声明 {covers_field}（{clauses_field} 在场时"
                "每条验收命令必须声明覆盖的子句 id）")
            continue
        if not isinstance(covers, list) or not covers:
            problems.append(
                f"accept_cmds 第 {i} 条 {covers_field} 须是非空 id 清单"
                "（声明覆盖却一条不指＝没指）")
            continue
        ids = [str(c) for c in covers]
        if len(set(ids)) != len(ids):
            problems.append(f"accept_cmds 第 {i} 条 {covers_field} 有重复 id：{ids}")
        unknown = sorted({c for c in ids if c not in declared})
        if unknown:
            problems.append(
                f"accept_cmds 第 {i} 条 {covers_field} 引用未声明的子句 id {unknown}"
                f"（伪覆盖——覆盖表只认 {clauses_field} 里声明过的 id）")
    ct = coverage_table(envelope, policy)
    if ct["uncovered"]:
        problems.append(
            f"验收子句 {ct['uncovered']} 无任何 accept_cmd 覆盖（缺覆盖——封口拒："
            "每条 spec 验收子句至少被一条验收命令覆盖）")
    return problems


# ---- P0-4 收口（二审，2026-12-01）：封口强制面——「新封口」与「既存旧账读取」分治 ----
#
# 一审的豁免判据是「accept_clauses 与 covers 两格都不带」这一**形状**——新工单也照
# 这个形状封口就永久绕闸。收口把两件事分开：
#   * **封口**（engine.create／cli 预检／bench 备单自检＝seal_problems 的辖域）：
#     必须钉现行法版（law_fp_field 格＝policy_version）＋带覆盖表＋逐条 covers；
#     三缺一即拒。无钉版格的旧形工单只在显式白名单（SIH_WO_COVERAGE_WHITELIST，
#     逐条 sealed_hash＋非空 why＋signed_by，fail-closed）登记在册才放行——豁免
#     判据＝登记在册的封口哈希，不是形状推断。
#   * **读取**（批次对表重算哈希、账本折叠、判卷收口）：不重验封口口径——既存
#     旧账照 AGT-18 冻结面照旧可读可判（本件与执法点都不在读取路径加闸）。


def coverage_whitelist() -> tuple[list[dict], list[str]]:
    """读覆盖豁免名单（既存旧账显式登记）；返回 (合法条目, 问题)。

    变量不设／文件不在＝条目空＝不放行（fail-closed）。文件形（TOML，只认这几键）：

        [[exempt]]
        sealed_hash = "<16位十六进制：包线封口哈希>"
        why = "…"            # 非空理由必填
        signed_by = "…"      # 登记人（不参与匹配）
    """
    raw = os.environ.get(COVERAGE_WHITELIST_ENV, "").strip()
    if not raw:
        return [], []                    # 缺省：没有豁免名单这回事
    path = Path(raw)
    if not path.is_file():
        return [], [f"覆盖豁免名单文件不在场：{path}（{COVERAGE_WHITELIST_ENV} 指了路；不放行）"]
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [], [f"覆盖豁免名单读不了：{exc}（不放行）"]
    entries = doc.get("exempt", [])
    if not isinstance(entries, list):
        return [], ["覆盖豁免名单形状不合口径：`exempt` 须是条目数组（不放行）"]
    clean: list[dict] = []
    problems: list[str] = []
    for n, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            problems.append(f"覆盖豁免名单第 {n} 条不是表（拒）")
            continue
        bad: list[str] = []
        digest = entry.get("sealed_hash")
        if not isinstance(digest, str) or len(digest) != 16 \
                or not all(ch in "0123456789abcdefABCDEF" for ch in digest):
            bad.append("sealed_hash 不是 16 位十六进制")
        if not isinstance(entry.get("why"), str) or not entry["why"].strip():
            bad.append("缺 why（非空理由必填）")
        if bad:
            problems.append(f"覆盖豁免名单第 {n} 条不合口径：{'；'.join(bad)}（拒）")
            continue
        clean.append(entry)
    return clean, problems


def coverage_exempt(sealed_hash: str) -> tuple[bool, str]:
    """既存旧账在不在豁免名单（逐条 sealed_hash 对上＋why 非空）。

    返回 (在册?, 说明)——不在册的说明带着名单指针，给拒绝消息指路。"""
    digest = str(sealed_hash or "").strip().lower()
    clean, problems = coverage_whitelist()
    if problems:
        return False, "；".join(problems)
    for entry in clean:
        if str(entry["sealed_hash"]).lower() == digest:
            return True, f"豁免在册（why={entry['why']}）"
    return False, (f"未登记进覆盖豁免名单（sealed_hash={digest or '缺封口哈希'}；"
                   f"{COVERAGE_WHITELIST_ENV}）")


def seal_problems(envelope: dict, policy: dict) -> list[str]:
    """P0-4 封口强制面（**只执法封口**；读取面不调本函数）。

    判据（全住政策件 [workorder.task_validity]，seal_requires_clauses=true 时执法）：
      ① law_fp_field 格在场但 ≠ 现行法版（policy_version）→ 拒（封口只认现行法，
        钉修订链旧版也拒——想按旧口径走的是既存旧账，出路是白名单不是谎报版本）；
      ② 未登记白名单的新封口：缺钉版格、缺 clauses_field、任一 accept_cmd 行缺
        covers——三缺一即拒；
      ③ 白名单在册（sealed_hash 对上）→ 旧形放行（钉版／覆盖表／covers 不强制；
        声明了覆盖表的结构检查照走——validate_envelope 辖域）。
    accept_cmds 空的包线已由 AGT-17（包线非空）拒，此处不重复点名。闸未立
    （段缺／seal_requires_clauses 非真）＝零执法（旧政策件照载）。
    """
    tv = task_validity(policy)
    if not tv or not tv.get("seal_requires_clauses"):
        return []
    envelope = envelope if isinstance(envelope, dict) else {}
    if not envelope.get("accept_cmds"):
        return []                        # AGT-17 辖域：包线非空
    problems: list[str] = []
    fp_field = str(tv.get("law_fp_field") or "")
    current = str((policy or {}).get("policy_version") or "")
    clauses_field = tv["clauses_field"]
    covers_field = tv["covers_field"]
    whitelisted, why = coverage_exempt(envelope.get("sealed_hash"))
    if fp_field:
        fp = str(envelope.get(fp_field) or "").strip()
        if fp:
            if fp != current:
                problems.append(
                    f"包线 {fp_field} {fp!r} 不是现行法版（{current}）——封口须钉"
                    "现行法版重封；既存旧账读取不走封口面，旧形豁免走白名单")
        elif not whitelisted:
            problems.append(
                f"新封口必须钉现行法版：包线缺 {fp_field}（应为 {current}）"
                "——P0-4 任务有效性闸（seal_requires_clauses）；既存旧账的出路是"
                f"豁免名单不是免钉：{why}")
    if not whitelisted:
        if clauses_field not in envelope:
            problems.append(
                f"新封口必须带覆盖表：缺 {clauses_field}（spec 验收子句清单，逐条"
                "带稳定 id）——「不带此格」只放行豁免名单登记过的既存旧账，"
                f"本包线不在册：{why}")
        missing_covers = [
            str(i) for i, row in enumerate(envelope.get("accept_cmds") or [], 1)
            if isinstance(row, dict) and covers_field not in row]
        if missing_covers:
            problems.append(
                f"accept_cmds 第 {'、'.join(missing_covers)} 条未声明 {covers_field}"
                "（新封口每条验收命令必须声明覆盖的子句 id——P0-4 收口）")
    return problems


def validate_envelope(envelope, policy: dict, task_class: str = "",
                      targets_open_classes: tuple[str, ...] | list[str] = ()) -> list[str]:
    """包线快照合不合口径（政策件三闭集逐条求值）；返回问题清单（空＝合规）。

    P0-4（law/p0-task-validity）：任务有效性闸并入本出口——政策件
    [workorder.task_validity] 在场时逐条求值 spec 验收子句→accept 断言覆盖表
    （子句合形、covers 逐个可对表、每子句至少一条命令覆盖）；缺覆盖／伪覆盖即拒
    封口。闸未立（段缺）＝零执法，旧政策件逐字节照旧。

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
        # P0-4：covers 是行上可选格（政策件 [workorder.task_validity].covers_field
        # 现读；闸未立＝无此可选格——旧政策件行闭集逐字节同旧）。
        _covers_field = str((policy.get("task_validity") or {}).get("covers_field") or "")
        _optional_cmd = {_covers_field} if _covers_field else set()
        for i, row in enumerate(cmds, 1):
            if not isinstance(row, dict):
                problems.append(f"accept_cmds 第 {i} 条不是表")
                continue
            bad = sorted((set(row) ^ cmd_fields) - _optional_cmd)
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
    # P0-4 任务有效性闸：spec 验收子句→accept 断言覆盖表（判据住政策件
    # [workorder.task_validity]；缺覆盖／伪覆盖即拒封口——问题并入包线校验出口，
    # 封口走 validate_envelope 的调用方一律拿到同一份红面）。
    problems.extend(coverage_problems(envelope, policy))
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

    **作废认账（out-loop 失效批·缺口 B）**：最后一条 sealed 的账行序之后出现过
    voided（作废后没有再封）⇒ 返回 `{}`——旧封口已被作废，旧四件不许再当绑定
    返回；voided 后再 sealed ⇒ sealed 行序更新在前，自然取新 seal。voided 事件型
    照 sealed 同款尾段取法从政策件 kinds 闭集现读（代码零私设事件名）。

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
    # 作废事件型：同款尾段取法（`voided` 那一族）——缺型＝词表没这一族，
    # 序号哨兵恒 -1，作废闸永不触发（旧政策件照旧）。
    voided_event = ""
    for kind in policy["kinds"]:
        if kind.rsplit(".", 1)[-1] == "voided":
            voided_event = kind
            break
    if not sealed_event or not compiled_event or not payload_keys:
        # 政策件缺桥段／缺事件型＝无桥可读（fail-closed：不猜，返回无绑定）。
        return {}
    ledger_path = Path(session_dir) / "ledger.ndjson"
    if not ledger_path.is_file():
        return {}
    sealed_payload: dict | None = None
    compiled_payload: dict | None = None
    sealed_seq = -1                       # 最后一条 sealed 的账行序
    voided_seq = -1                       # 最新一条 voided 的账行序（-1＝无作废）
    try:
        lines = ledger_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    for seq, line in enumerate(lines):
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
            sealed_seq = seq
        elif kind == compiled_event:
            compiled_payload = payload
        elif kind == voided_event:
            voided_seq = seq             # 作废事件（取最新一条的行序）
    if sealed_payload is None or compiled_payload is None:
        return {}                         # 缺任一事件＝无绑定
    if voided_seq > sealed_seq:
        return {}                         # 作废后没有再封＝绑定失效（缺口 B）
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
