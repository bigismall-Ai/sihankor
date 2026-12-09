#!/usr/bin/env python3
"""任务书闸（taskbook）——派工前 lint 闸＋收口 close 闸＋派单 dispatch／收稿 collect 全链，判据住 core/law/taskbook-policy.toml。

用法：
    python3 py/taskbook.py lint <spec.md> [--type 施工|调研|红蓝] [--policy <件>]
    python3 py/taskbook.py close [--worktree <路径>] [--branch <名>] [--base master]
                                 [--baseline <基线红名单件>] [--policy <件>]
    python3 py/taskbook.py dispatch <spec.md> --backend mcode-exec [--seat g] [--branch 名]
                                 [--repo 仓路径] [--policy <件>] [--backend-policy <件>]
    python3 py/taskbook.py collect <run-id> [--repo 仓路径] [--main-checkout 路径]
                                 [--wait 秒] [--policy <件>]
    python3 py/taskbook.py runs [--repo 仓路径] [--ledger 账路] [--policy <件>]
    python3 py/taskbook.py runs-summary [--ledger 账路]
    python3 py/taskbook.py runs-append --ledger <账路> --row <整行 json>
退出码：0＝绿；1＝有红；2＝用法错。
stdout 末行输出单行 JSON（tool/op/status/violations…）。

判据（住 core/law/taskbook-policy.toml，本件只求值，代码零私设闭集）：
  · 骨架槽位闭集（十节）：逐槽位按标题模式/前言标记认场，按必含要素机械核；
    分型（施工／调研／红蓝）按数据件声明的节差异判——别的型的节不算缺。
  · 反模式四条（只收机械可判的）：唠叨词表／缺执行受阻协议节／考题节无先红标注／
    红蓝书交叉引用（禁词表复用 core/law/redblue-tool.toml，单一事实源）。
  · manual_only 段＝留给主编排人判的语义判据清单：机械面只出提示，不判红。
  · 收口闸五项（close）：分支有提交且 diff 含考题件／考题实跑绿／gates 两趟对照
    （第二趟不劣于基线红名单，基线从参数或台账读，不硬编码）／补笔重渲 diff 空＋handbook --check
    （跨仓收稿面＝逐条跑 profile.supplement_cmd，缺 profile 声明即拒收，不回落硬编码旧链）／
    commit 信息含批号与规范前缀。
  · 只报告不拦截（一期口径）：lint 红不挡派工跑（它是派工前闸，不是运行时闸）；close 不合并。

二期面（本批新增，判据住政策件 [dispatch]／[collect]／[runs] 三段）：
  · dispatch：lint 升级为硬闸（红即拒派并点名）→ 建场（master 最新起 worktree＋分支、
    拷机器本地件）→ 异步起后端会话（复用红蓝的后端子进程形状，不重造）→ 落账 dispatched。
  · collect：读会话产物（完整录音落 generated/taskbook/）→ close 五项自动跑（红即停
    collected 红态，不进合并）→ 机械合并收尾五步（主检出干净检查／台账行清位／
    merge＋冲突分类处置／重渲补笔一笔＋渲后 diff 空校验／gates 两趟对照）→ 落账 merged。
  · 机械合并收尾＝主编排两次失误的机械化：冲突未解连跑后续命令（→ 人判类冲突立刻
    merge --abort 退人，绝不带未解冲突往下跑）／add -A 卷入并行在途（→ 合并前查主检出
    干净面，非台账随跑行的改动即中止退人）。每一步都落账。
  · 绝不自动 push。

三期面（S3b·运行账切库）：默认运行账（policy["runs"].path 指向本仓账）读写改走 SQLite 流
  taskbook-runs（判据住 core/law/ledger-policy.toml 的流声明，底座 py/ledgerdb.py 只求值）——
  事务排队写入，并行派工/收稿不再撞同一个文件；旧账文件降为只读史（首次按「流为空且旧账在盘」
  自动 import_legacy，幂等，原件一字不改）；显式临时路径仍走文件读法（既有考题零改）。
  本批不切 lease/gate/signoff：他仓账与他面读法保持原状。

四期面（活页账 v2 D 席·work 精确判重闸，spec-page-ledger-v2 §5；用户 2026-12-03
  「复用入口流量组件——不新增意图/目标/动作三栏」）：dispatch 建场前查 work_status
  （none 放行／active 拒点 run／done 默认拒、显式 --rerun-of 才放／conflict 拒并点双方／
  unknown 退人）；work_key 三源全取既有面（intent_id＝一句话目标行的规范形哈希——
  即入口意图原文哈希；goal/action＝既有骨架槽位，映射住政策件 [work]）；租约 seal 后
  emit work_dispatch（fence=lease_id，batch=batch:run:<run_id>，public 恰五键）；
  collect/cancel 终局 emit work_result（outcome 映射住 [work].outcomes；P-227 续收留痕行
  不落结果页——一单恰一张结果页）；发射红→取消租约/终止会话/拆场删分支/拒派，不留半行。
  goal/action 原文留在入口/派单书——页只带 work_key＋引用，无抽屉无 ops。
  页账旗（SIH_PAGE_LEDGER）off＝整闸旁路，旧路一字不变。

边界：改判据＝改 core/law/taskbook-policy.toml＋随裁定（RUL taskbook-law），不许在本件私设。
"""
from __future__ import annotations

import ast
import fnmatch
import hashlib
import itertools
import json
import os
import posixpath
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(ROOT)
POLICY = ROOT / "core" / "law" / "taskbook-policy.toml"
TOOL = "taskbook"

ANTIPATTERN_KINDS = ("wordlist", "slot_missing", "slot_element", "redblue_cross")
CLOSE_KINDS = ("git_commits", "leak_screen", "unittest_discover", "gates_twice",
                "supplement_check", "commit_prefix", "prediction_reconcile")

# 二期面（dispatch／collect／runs）的判据闭集——同样住政策件，本件只认不设。
LINT_GATES = ("hard", "report")
RESOLVE_KINDS = ("union", "take_side_then_rerender", "abort")
# P0-3（秘密边界）：外部后端认证路线闭集（判据住政策件 [dispatch.secret_boundary].route）。
#   external-own-credentials（A 路）＝外部 CLI 用它自己的凭据；本仓不注入钥匙、不发死令牌。
#   broker-token（B 路）＝发本仓短效资格令牌（须另配本地兑换面）。
SECRET_BOUNDARY_ROUTES = ("external-own-credentials", "broker-token")
# 跨仓收稿面：每仓 profile 的必填声明闭集（命令形状＋gates_pass 口径）。
#   缺任一＝装载即拒／collect 拒收（fail-closed，防降级）；profile 不设「跳过」语义。
PROFILE_REQUIRED = ("repo_match", "exam_glob", "exam_run_cmd", "gates_cmd",
                     "gates_pass", "supplement_cmd")
GATES_PASS_KINDS = ("green", "same_as_first")
# 活页账 v2 D 席（work 精确判重闸）的闸形闭集——判据住政策件 [work]，本件只认不设。
WORK_GATES = ("hard", "off")
# 呈现口径（非判据）：泄漏筛上下文句的截断长度——报告可读性上限，不参与命中判定。
_LEAK_CONTEXT_MAX = 160


class PolicyError(Exception):
    """政策件不合口径（缺段/越闭集）——fail-closed，调用即拒。"""


def emit(op: str, status: str, detail, code: int, extra: dict | None = None) -> int:
    """末行单行 JSON：tool/op/status 齐（detail 装明细；extra 装顶层键如 violations 列表）。"""
    from page_ledger.policy import receipt_with_mode  # noqa: PLC0415 晚加载：回执并会话覆盖字段
    payload = receipt_with_mode({"tool": TOOL, "op": op, "status": status,
                                 "detail": detail, "forms_pending": []})
    if extra:
        payload.update(extra)
    print(json.dumps(payload, ensure_ascii=False))
    return code


# ==========================================================================
# 政策面（判据现读；装载即验）
# ==========================================================================
def load_policy(path: Path = POLICY) -> dict:
    """读政策件并加载即验（失败关闭）：缺段/越闭集即拒。

    校验面：schema 指针齐全／骨架槽位必带 id+label+至少一个认场式／必含要素带 pattern／
    分型 default 在册且各型的必查节都在册／反模式 kind 越闭集即拒／manual_only 非空／
    收口检查项 kind 越闭集即拒。
    """
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PolicyError(f"政策件读不了：{exc}") from exc

    schema = doc.get("schema", {})
    for key in ("id", "ruling", "fingerprint_prefix"):
        if not str(schema.get(key, "")).strip():
            raise PolicyError(f"政策件 [schema] 缺 {key}")

    slots = doc.get("skeleton", {}).get("slots", [])
    if not slots:
        raise PolicyError("政策件缺骨架槽位 [skeleton.slots]（空集＝判据没写）")
    slot_ids: set[str] = set()
    for slot in slots:
        sid = str(slot.get("id", "")).strip()
        if not sid:
            raise PolicyError("政策件有骨架槽位缺 id")
        if sid in slot_ids:
            raise PolicyError(f"政策件骨架槽位 id 重复：{sid}")
        slot_ids.add(sid)
        if not str(slot.get("label", "")).strip():
            raise PolicyError(f"政策件槽位 {sid} 缺 label")
        if not slot.get("heading_patterns") and not slot.get("content_markers"):
            raise PolicyError(f"政策件槽位 {sid} 既无标题模式也无前言标记（无从认场）")
        for elem in list(slot.get("required", [])) + list(slot.get("optional", [])):
            if not str(elem.get("id", "")).strip() or not str(elem.get("pattern", "")).strip():
                raise PolicyError(f"政策件槽位 {sid} 的要素缺 id 或 pattern")
            try:
                re.compile(elem["pattern"])
            except re.error as exc:
                raise PolicyError(f"政策件槽位 {sid} 的要素 {elem.get('id')} 正则编译不过：{exc}") from exc
        covered = slot.get("covered_by")
        if covered and not str(covered).strip():
            raise PolicyError(f"政策件槽位 {sid} 的 covered_by 为空串")

    types = doc.get("types", {})
    default = str(types.get("default", "")).strip()
    sets = {str(s.get("type", "")): s for s in types.get("sets", [])}
    if not default or default not in sets:
        raise PolicyError(f"政策件 [types].default={default!r} 不在 types.sets 里")
    for tname, tset in sets.items():
        req = tset.get("required", [])
        if not req:
            raise PolicyError(f"政策件分型 {tname} 的必查节清单为空")
        for sid in req:
            if sid not in slot_ids:
                raise PolicyError(f"政策件分型 {tname} 点名不存在的槽位 {sid}")
    for pos in types.get("positive", []):
        ptype = str(pos.get("type", "")).strip()
        if ptype not in sets:
            raise PolicyError(f"政策件分型信号点名未登记的分型 {ptype}")
        for sid in pos.get("slots", []):
            if sid not in slot_ids:
                raise PolicyError(f"政策件分型信号点名不存在的槽位 {sid}")

    antipatterns = doc.get("antipatterns", [])
    if not antipatterns:
        raise PolicyError("政策件缺反模式清单 [antipatterns]（空集＝没写判据）")
    ap_ids: set[str] = set()
    for ap in antipatterns:
        aid = str(ap.get("id", "")).strip()
        if not aid:
            raise PolicyError("政策件有反模式缺 id")
        if aid in ap_ids:
            raise PolicyError(f"政策件反模式 id 重复：{aid}")
        ap_ids.add(aid)
        kind = str(ap.get("kind", "")).strip()
        if kind not in ANTIPATTERN_KINDS:
            raise PolicyError(f"政策件反模式 {aid} 的 kind={kind!r} 越闭集 {list(ANTIPATTERN_KINDS)}")
        if kind == "wordlist" and not ap.get("words"):
            raise PolicyError(f"政策件反模式 {aid}（wordlist）缺词表")
        if kind in ("slot_missing", "slot_element"):
            sid = str(ap.get("slot", "")).strip()
            if sid not in slot_ids:
                raise PolicyError(f"政策件反模式 {aid} 点名不存在的槽位 {sid}")
        if kind == "redblue_cross" and not str(ap.get("forbidden_source", "")).strip():
            raise PolicyError(f"政策件反模式 {aid}（redblue_cross）缺 forbidden_source")

    manual = doc.get("manual_only", [])
    if not manual:
        raise PolicyError("政策件缺 [manual_only] 段（人判清单必须自声明——空＝没人管人判项）")
    for item in manual:
        for key in ("id", "label", "why", "judge"):
            if not str(item.get(key, "")).strip():
                raise PolicyError(f"政策件 [manual_only] 有条目缺 {key}")

    close = doc.get("close", {})
    for key in ("base_branch", "ledger_path", "exam_globs"):
        if not close.get(key):
            raise PolicyError(f"政策件 [close] 缺 {key}")
    checks = doc.get("close_checks", [])
    if not checks:
        raise PolicyError("政策件缺 [close_checks]（收口闸检查项闭集）")
    seen: set[str] = set()
    for chk in checks:
        cid = str(chk.get("id", "")).strip()
        if not cid:
            raise PolicyError("政策件有收口检查项缺 id")
        if cid in seen:
            raise PolicyError(f"政策件收口检查项 id 重复：{cid}")
        seen.add(cid)
        kind = str(chk.get("kind", "")).strip()
        if kind not in CLOSE_KINDS:
            raise PolicyError(f"政策件收口检查项 {cid} 的 kind={kind!r} 越闭集 {list(CLOSE_KINDS)}")

    # —— [close.leak_screen]：泄漏筛判据（装载即验，fail-closed）——
    #   report_only=true 硬编码于法面：v1 拒绝任何把它设 false 的政策件
    #   （转红是后续批的人裁事——本批不做开关）。
    ls = close.get("leak_screen")
    if not isinstance(ls, dict):
        raise PolicyError("政策件缺 [close.leak_screen]（泄漏筛判据没写）")
    if ls.get("report_only") is not True:
        raise PolicyError(f"政策件 [close.leak_screen].report_only={ls.get('report_only')!r} "
                          "——v1 只许 report_only=true（转红是后续批的人裁事）")
    min_len = ls.get("min_len")
    if not isinstance(min_len, int) or isinstance(min_len, bool) or min_len < 1:
        raise PolicyError("政策件 [close.leak_screen].min_len 须是正整数")
    for key, id_key in (("whitelist_paths", "path"), ("whitelist_substrings", "text")):
        items = ls.get(key, [])
        if not isinstance(items, list):
            raise PolicyError(f"政策件 [close.leak_screen].{key} 须是表")
        for it in items:
            if not isinstance(it, dict):
                raise PolicyError(f"政策件 [close.leak_screen].{key} 的条目不是表")
            if not str(it.get(id_key, "")).strip():
                raise PolicyError(f"政策件 [close.leak_screen].{key} 有条目缺 {id_key}")
            if not str(it.get("why", "")).strip():
                raise PolicyError(f"政策件 [close.leak_screen].{key} 的条目缺 why（白名单增删走人签）")

    _check_phase2_sections(doc)
    _check_work_section(doc)
    return doc


def _check_phase2_sections(doc: dict) -> None:
    """二期面三段装载即验：[dispatch]／[collect]／[runs]——缺段越闭集即拒。"""
    # —— [dispatch] ——
    disp = doc.get("dispatch")
    if not isinstance(disp, dict):
        raise PolicyError("政策件缺 [dispatch] 段（二期派单判据没写）")
    for key in ("backend_source", "backend_section", "base_branch", "branch_prefix",
                "slug_source", "slug_sep", "worktree_dir_template",
                "worktree_root_template"):
        if not str(disp.get(key, "")).strip():
            raise PolicyError(f"政策件 [dispatch] 缺 {key}")
    if disp.get("lint_gate") not in LINT_GATES:
        raise PolicyError(f"政策件 [dispatch].lint_gate={disp.get('lint_gate')!r} "
                          f"越闭集 {list(LINT_GATES)}")
    if not isinstance(disp.get("lint_violation_limit"), int):
        raise PolicyError("政策件 [dispatch].lint_violation_limit 须是整数")
    if not (ROOT / str(disp["backend_source"])).is_file():
        raise PolicyError(f"政策件 [dispatch].backend_source 指空：{disp['backend_source']}")
    if not disp.get("copy_local_files"):
        raise PolicyError("政策件 [dispatch].copy_local_files 空（建场拷贝清单闭集没写）")
    # P0-3（秘密边界）：禁拷表与清洗口径现读；缺段＝拒（fail-closed）。
    sb = disp.get("secret_boundary")
    if not isinstance(sb, dict):
        raise PolicyError("政策件 [dispatch.secret_boundary] 缺（秘密边界口径没写）")
    for key in ("deny_copy", "capability_env", "route"):
        if not sb.get(key):
            raise PolicyError(f"政策件 [dispatch.secret_boundary] 缺 {key}")
    if str(sb.get("route")) not in SECRET_BOUNDARY_ROUTES:
        raise PolicyError(f"政策件 [dispatch.secret_boundary].route={sb.get('route')!r} "
                          f"越闭集 {list(SECRET_BOUNDARY_ROUTES)}")
    if not isinstance(sb.get("backend_own_env"), dict):
        raise PolicyError("政策件 [dispatch.secret_boundary].backend_own_env 须是表")
    clash = [str(x) for x in (disp.get("copy_local_files") or [])
             if str(x) in {str(y) for y in (sb.get("deny_copy") or [])}]
    if clash:
        raise PolicyError(f"政策件自相矛盾：copy_local_files 含禁拷件 {clash}"
                          "（钥匙件不进工区）")
    if not disp.get("discipline_lines"):
        raise PolicyError("政策件 [dispatch].discipline_lines 空（执行纪律抬头没写）")

    # —— [collect] ——
    col = doc.get("collect")
    if not isinstance(col, dict):
        raise PolicyError("政策件缺 [collect] 段（二期收尾判据没写）")
    if not isinstance(col.get("close_red_limit"), int):
        raise PolicyError("政策件 [collect].close_red_limit 须是整数")
    if not col.get("abort_conditions"):
        raise PolicyError("政策件 [collect].abort_conditions 空（中止条件闭集没写）")
    if not col.get("steps"):
        raise PolicyError("政策件 [collect].steps 空（合并收尾步名闭集没写）")
    if not col.get("ledger_paths"):
        raise PolicyError("政策件 [collect].ledger_paths 空（台账行认定面没写）")
    if not col.get("gates_cmd"):
        raise PolicyError("政策件 [collect].gates_cmd 空")
    if not col.get("rerender"):
        raise PolicyError("政策件 [collect].rerender 空（重渲落点没写）")
    for key in ("merge_commit_message", "ledger_commit_message",
                "supplement_commit_message", "runs_commit_message"):
        if not str(col.get(key, "")).strip():
            raise PolicyError(f"政策件 [collect] 缺 {key}")
    kinds = col.get("conflict_kinds", [])
    if not kinds:
        raise PolicyError("政策件 [collect].conflict_kinds 空（冲突分类处置闭集没写）")
    kind_ids: list[str] = []
    for kind in kinds:
        kid = str(kind.get("id", "")).strip()
        if not kid:
            raise PolicyError("政策件有冲突分类缺 id")
        if kid in kind_ids:
            raise PolicyError(f"政策件冲突分类 id 重复：{kid}")
        kind_ids.append(kid)
        if not str(kind.get("label", "")).strip():
            raise PolicyError(f"政策件冲突分类 {kid} 缺 label")
        if not kind.get("globs"):
            raise PolicyError(f"政策件冲突分类 {kid} 缺 globs")
        resolve = str(kind.get("resolve", "")).strip()
        if resolve not in RESOLVE_KINDS:
            raise PolicyError(f"政策件冲突分类 {kid} 的 resolve={resolve!r} "
                              f"越闭集 {list(RESOLVE_KINDS)}")
        if resolve == "union" and not kind.get("merge_keys"):
            raise PolicyError(f"政策件冲突分类 {kid}（union）缺 merge_keys")
    auto = [str(k) for k in col.get("auto_resolve_kinds", [])]
    human = [str(k) for k in col.get("human_kinds", [])]
    for kid in auto + human:
        if kid not in kind_ids:
            raise PolicyError(f"政策件 [collect] 点名不存在的冲突分类：{kid}")
    if set(auto) & set(human):
        raise PolicyError(f"政策件 [collect] 的自动解类与人判类重叠：{sorted(set(auto) & set(human))}")
    if set(auto) | set(human) != set(kind_ids):
        raise PolicyError("政策件 [collect] 的冲突分类未被全部归类（auto_resolve_kinds ∪ "
                          f"human_kinds ≠ 全部分类）：{sorted(set(kind_ids) - (set(auto) | set(human)))}")

    # —— [collect.profile]：跨仓收稿面（每仓必填声明全列；缺任一／含跳过语义＝拒载）——
    profiles = col.get("profile")
    if not isinstance(profiles, dict) or not profiles:
        raise PolicyError("政策件 [collect] 缺 [collect.profile] 段（跨仓收稿需 profile）")
    for pname, prof in profiles.items():
        if not isinstance(prof, dict):
            raise PolicyError(f"政策件 profile {pname} 不是表")
        missing = [k for k in PROFILE_REQUIRED if not prof.get(k)]
        if missing:
            raise PolicyError(f"政策件 profile {pname} 缺声明：{'、'.join(missing)}"
                              f"（缺任一＝拒载，不许降级）")
        if str(prof.get("gates_pass")) not in GATES_PASS_KINDS:
            raise PolicyError(f"政策件 profile {pname} 的 gates_pass={prof.get('gates_pass')!r} "
                              f"越闭集 {list(GATES_PASS_KINDS)}")
        for key in ("exam_run_cmd", "gates_cmd"):
            cmd = prof.get(key)
            if (not isinstance(cmd, list) or not cmd
                    or not all(isinstance(x, str) and x.strip() for x in cmd)):
                raise PolicyError(f"政策件 profile {pname} 的 {key} 须是非空命令词表")
        for key in ("repo_match", "repo_markers"):
            if key in prof and (not isinstance(prof[key], list)
                                or not all(isinstance(x, str) and x.strip() for x in prof[key])):
                raise PolicyError(f"政策件 profile {pname} 的 {key} 须是字符串词表")
        sup = prof.get("supplement_cmd")
        if not isinstance(sup, list) or not sup:
            raise PolicyError(f"政策件 profile {pname} 的 supplement_cmd 须是非空步骤表")
        for i, step in enumerate(sup, start=1):
            if (not isinstance(step, list) or not step
                    or not all(isinstance(x, str) and x.strip() for x in step)):
                raise PolicyError(f"政策件 profile {pname} 的 supplement_cmd 第 {i} 步"
                                  f"不是非空命令词表")
        for key in ("exam_run_cmd", "gates_cmd", "supplement_cmd"):
            for tok in _cmd_tokens(prof.get(key, [])):
                if tok.strip().lower() in ("skip", "--skip", "none", "true", "-"):
                    raise PolicyError(f"政策件 profile {pname} 的 {key} 含跳过语义（{tok!r}）"
                                      f"——不许跳过检查")

    # —— [runs] ——
    runs = doc.get("runs")
    if not isinstance(runs, dict):
        raise PolicyError("政策件缺 [runs] 段（事件账判据没写）")
    for key in ("path", "recording_dir"):
        if not str(runs.get(key, "")).strip():
            raise PolicyError(f"政策件 [runs] 缺 {key}")
    if not runs.get("events"):
        raise PolicyError("政策件 [runs].events 空（事件型闭集没写）")
    if not runs.get("fields"):
        raise PolicyError("政策件 [runs].fields 空（字段闭集没写）")
    dup = [f for f in runs["fields"] if list(runs["fields"]).count(f) > 1]
    if dup:
        raise PolicyError(f"政策件 [runs].fields 有重复字段：{sorted(set(dup))}")


def _check_work_section(doc: dict) -> None:
    """[work] 段装载即验（活页账 v2 D 席）：闸形／槽位在册／标记非空／哈希长／映射闭集。

    铁律：goal/action 两槽**只许复用骨架槽位册里已登记的 id**（用户 2026-12-03
    「复用入口流量组件」）——点名册外槽位即拒载（不开新表单、不加三栏）。
    """
    work = doc.get("work")
    if not isinstance(work, dict):
        raise PolicyError("政策件缺 [work] 段（work_key 来源映射没写）")
    if str(work.get("gate", "")) not in WORK_GATES:
        raise PolicyError(f"政策件 [work].gate={work.get('gate')!r} 越闭集 {list(WORK_GATES)}")
    slot_ids = {str(s.get("id", "")) for s in doc.get("skeleton", {}).get("slots", [])}
    for key in ("goal_slot", "action_slot"):
        sid = str(work.get(key, "")).strip()
        if not sid:
            raise PolicyError(f"政策件 [work] 缺 {key}")
        if sid not in slot_ids:
            raise PolicyError(f"政策件 [work].{key}={sid!r} 不在骨架槽位册"
                              "（只许复用既有槽位，不得新增意图/目标/动作三栏）")
    markers = work.get("goal_line_markers")
    if (not isinstance(markers, list) or not markers
            or not all(isinstance(m, str) and m.strip() for m in markers)):
        raise PolicyError("政策件 [work].goal_line_markers 须是非空字符串列表")
    if not str(work.get("intent_id_prefix", "")).strip():
        raise PolicyError("政策件 [work] 缺 intent_id_prefix")
    hexn = work.get("intent_id_hex")
    if not isinstance(hexn, int) or isinstance(hexn, bool) or not 8 <= hexn <= 64:
        raise PolicyError("政策件 [work].intent_id_hex 须是 8–64 的整数")
    if not str(work.get("fence_source", "")).strip():
        raise PolicyError("政策件 [work] 缺 fence_source")
    for key in ("dispatch_status", "by", "via", "rerun_flag"):
        if not str(work.get(key, "")).strip():
            raise PolicyError(f"政策件 [work] 缺 {key}")
    outcomes = work.get("outcomes")
    if not isinstance(outcomes, dict) or not outcomes:
        raise PolicyError("政策件 [work].outcomes 缺（终局事件→outcome 映射没写）")
    events = {str(e) for e in (doc.get("runs", {}).get("events") or [])}
    for ev, oc in outcomes.items():
        if str(ev) not in events:
            raise PolicyError(f"政策件 [work].outcomes 点名越运行账事件闭集：{ev!r}"
                              f"（须 ⊆ {sorted(events)}）")
        if not str(oc).strip():
            raise PolicyError(f"政策件 [work].outcomes.{ev} 的 outcome 为空")


# ==========================================================================
# markdown 面：切节、认槽位
# ==========================================================================
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*$")
# 槽位只认 ## 级节（level 2）：H1 是书名、### 是子节——子节里的词不算节位。
SECTION_LEVEL = 2
# 标题里的编号前缀（中文序号／阿拉伯点号／圈号）先剥掉再匹配节位名。
NUMBER_PREFIX_RE = re.compile(
    r"^(?:[一二三四五六七八九十]+[、.．)）]|[（(]?[0-9]{1,3}[)）]?[、.．]|[①-⑳]|[a-z][)）]|[0-9]{1,3}[)）])\s*")


def section_title(title: str) -> str:
    """剥掉标题的编号前缀，返回可比对的节名。"""
    return NUMBER_PREFIX_RE.sub("", title).strip()


def split_sections(text: str) -> list[dict]:
    """切节：返回 [{level, title, line, body}]（body＝该节到下一个同级或更高级标题之间的正文）。"""
    lines = text.splitlines()
    heads: list[dict] = []
    for i, line in enumerate(lines):
        m = HEADING_RE.match(line)
        if m:
            heads.append({"level": len(m.group(1)), "title": m.group(2), "line": i})
    out: list[dict] = []
    for idx, h in enumerate(heads):
        end = len(lines)
        for nxt in heads[idx + 1:]:
            if nxt["level"] <= h["level"]:
                end = nxt["line"]
                break
        out.append({"level": h["level"], "title": h["title"], "line": h["line"],
                    "body": "\n".join(lines[h["line"] + 1:end])})
    return out


def detect_slot(slot: dict, text: str, sections: list[dict]) -> dict:
    """认一个槽位：在不在（在场源＋作用域文本）。判据全在政策件。"""
    matched: list[str] = []
    scope_texts: list[str] = []
    for pat in slot.get("heading_patterns", []):
        for sec in sections:
            if sec["level"] != SECTION_LEVEL:
                continue
            if re.search(pat, section_title(sec["title"])):
                matched.append(f"标题「{sec['title']}」")
                scope_texts.append(f"{sec['title']}\n{sec['body']}")
    marker_hit = False
    for pat in slot.get("content_markers", []):
        if re.search(pat, text):
            marker_hit = True
            break
    if matched:
        scope = "\n".join(scope_texts)
        if str(slot.get("scope", "section")) == "document":
            scope = text          # 全书找（前言块的槽位：必含要素不锁在某一节里）
        return {"present": True, "source": matched[0], "scope": scope, "by": "heading"}
    if marker_hit:
        return {"present": True, "source": "前言标记", "scope": text, "by": "marker"}
    return {"present": False, "source": "", "scope": text, "by": ""}


# ==========================================================================
# 分型
# ==========================================================================
def resolve_type(policy: dict, text: str, slots_found: dict[str, dict], override: str | None) -> dict:
    """认型：显式声明 → 数据件信号自动认 → 缺省。返回 {type, how, skipped[]}。"""
    types = policy.get("types", {})
    sets = {str(s.get("type", "")): s for s in types.get("sets", [])}
    default = str(types.get("default", "")).strip()

    if override:
        if override not in sets:
            return {"type": None, "how": "越界", "skipped": []}
        return {"type": override, "how": "命令行指定", "skipped": []}

    declared = re.search(r"类型[：:]\s*([一-鿿]{2,4})", text)
    if declared and declared.group(1) in sets:
        return {"type": declared.group(1), "how": "书内声明", "skipped": []}

    for pos in types.get("positive", []):
        ptype = str(pos.get("type", "")).strip()
        hit = ""
        for sid in pos.get("slots", []):
            if slots_found.get(sid, {}).get("present"):
                hit = f"槽位「{sid}」"
                break
        if not hit:
            for marker in pos.get("markers", []):
                if marker in text:
                    hit = f"标记「{marker}」"
                    break
        if hit:
            return {"type": ptype, "how": f"自动信号（{hit}）", "skipped": []}
    return {"type": default, "how": "缺省", "skipped": []}


# ==========================================================================
# lint 面
# ==========================================================================
def _element_missing(elem: dict, scope_text: str) -> bool:
    return not re.search(elem["pattern"], scope_text)


def _exempt_spans(text: str, pairs: list[list[str]]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for pair in pairs:
        if not pair or len(pair) != 2:
            continue
        open_ch, close_ch = pair[0], pair[1]
        start = 0
        while True:
            i = text.find(open_ch, start)
            if i < 0:
                break
            j = text.find(close_ch, i + len(open_ch))
            if j < 0:
                break
            spans.append((i, j + len(close_ch)))
            start = j + len(close_ch)
    return spans


def check_wordlist(ap: dict, text: str) -> list[dict]:
    """唠叨词表扫描：命中即报「改机制不靠措辞」。词表自陈（括号/引号里的列举）豁免。"""
    spans = _exempt_spans(text, ap.get("exempt_pairs", []))
    hits: list[dict] = []
    for word in ap.get("words", []):
        for m in re.finditer(re.escape(word), text):
            if any(s <= m.start() < e for s, e in spans):
                continue
            line = text[: m.start()].count("\n") + 1
            hits.append({"id": ap["id"], "kind": ap["kind"], "label": ap.get("label", ""),
                         "msg": f"第 {line} 行出现唠叨词「{word}」——改机制不靠措辞",
                         "where": f"line {line}"})
    return hits


def check_redblue_cross(ap: dict, text: str, root: Path) -> list[dict]:
    """红蓝书交叉引用：禁词表复用红蓝工具政策件（单一事实源）；不自认席位＝不适用。"""
    src = root / str(ap.get("forbidden_source", ""))
    try:
        doc = tomllib.loads(src.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [{"id": ap["id"], "kind": ap["kind"], "label": ap.get("label", ""),
                 "msg": f"禁词表读不了（{ap.get('forbidden_source')}）：{exc}", "where": "policy"}]
    node: object = doc
    for part in str(ap.get("forbidden_path", "")).split("."):
        node = node.get(part, {}) if isinstance(node, dict) else {}
    forbidden = node if isinstance(node, dict) else {}
    self_markers = ap.get("self_markers", {})
    out: list[dict] = []
    for seat, markers in forbidden.items():
        mine = self_markers.get(seat, [])
        if not any(m in text for m in mine):
            continue
        for marker in markers:
            if marker in text:
                out.append({"id": ap["id"], "kind": ap["kind"], "label": ap.get("label", ""),
                            "msg": f"{seat} 席书出现对方侧标记「{marker}」——零交叉引用（越界即拒）",
                            "where": marker})
    return out


def lint(policy: dict, text: str, override_type: str | None, root: Path = ROOT) -> dict:
    """核一份任务书：回 {type, how, slot_checks, violations, manual}。"""
    sections = split_sections(text)
    slots = policy.get("skeleton", {}).get("slots", [])
    slot_defs = {str(s.get("id", "")): s for s in slots}
    found = {sid: detect_slot(slot, text, sections) for sid, slot in slot_defs.items()}
    tinfo = resolve_type(policy, text, found, override_type)
    tname = tinfo["type"]
    sets = {str(s.get("type", "")): s for s in policy.get("types", {}).get("sets", [])}
    required_slots = list(sets.get(tname, {}).get("required", [])) if tname else []

    ap_by_slot: dict[str, dict] = {}
    ap_by_slot_elem: dict[tuple[str, str], dict] = {}
    for ap in policy.get("antipatterns", []):
        kind = ap.get("kind")
        if kind == "slot_missing":
            ap_by_slot[str(ap.get("slot", ""))] = ap
        elif kind == "slot_element":
            ap_by_slot_elem[(str(ap.get("slot", "")), str(ap.get("element", "")))] = ap

    violations: list[dict] = []
    slot_checks: list[dict] = []

    # —— 骨架槽位 ——
    for sid in required_slots:
        slot = slot_defs.get(sid)
        if slot is None:
            continue
        info = found[sid]
        covered = str(slot.get("covered_by", "") or "")
        if not info["present"]:
            if covered:
                continue        # 由反模式规则代报（不重复计红）
            violations.append({"id": f"missing_slot:{sid}", "kind": "slot",
                               "slot": sid, "label": slot.get("label", sid),
                               "msg": f"缺节「{slot.get('label', sid)}」", "where": sid})
            slot_checks.append({"id": sid, "label": slot.get("label", sid),
                                "ok": False, "detail": "缺节"})
            continue
        missing: list[str] = []
        for elem in slot.get("required", []):
            eid = str(elem.get("id", ""))
            if (sid, eid) in ap_by_slot_elem:
                continue        # 该要素由反模式规则代报
            if _element_missing(elem, info["scope"]):
                missing.append(elem.get("label", eid))
                violations.append({"id": f"slot_element:{sid}:{eid}", "kind": "element",
                                   "slot": sid, "element": eid,
                                   "label": slot.get("label", sid),
                                   "msg": f"「{slot.get('label', sid)}」缺必含要素：{elem.get('label', eid)}",
                                   "where": sid})
        slot_checks.append({"id": sid, "label": slot.get("label", sid), "ok": not missing,
                            "detail": "全要素在位" if not missing else "缺：" + "、".join(missing)})

    # —— 反模式 ——
    for ap in policy.get("antipatterns", []):
        kind = ap.get("kind")
        if kind == "wordlist":
            hits = check_wordlist(ap, text)
            violations.extend(hits)
            continue
        if kind == "slot_missing":
            sid = str(ap.get("slot", ""))
            info = found.get(sid, {"present": False})
            if not info["present"]:
                slot = slot_defs.get(sid, {})
                violations.append({"id": ap["id"], "kind": ap["kind"],
                                   "label": ap.get("label", ""),
                                   "msg": f"缺节「{slot.get('label', sid)}」——{ap.get('label', '')}",
                                   "where": sid})
            continue
        if kind == "slot_element":
            sid = str(ap.get("slot", ""))
            eid = str(ap.get("element", ""))
            info = found.get(sid, {"present": False})
            if not info["present"]:
                continue        # 缺节已单报
            elem = next((e for e in slot_defs.get(sid, {}).get("required", [])
                         if str(e.get("id")) == eid), None)
            if elem is None:
                continue
            if _element_missing(elem, info["scope"]):
                violations.append({"id": ap["id"], "kind": ap["kind"],
                                   "label": ap.get("label", ""),
                                   "msg": f"「{slot_defs[sid].get('label', sid)}」缺 {elem.get('label', eid)}",
                                   "where": sid})
            continue
        if kind == "redblue_cross":
            violations.extend(check_redblue_cross(ap, text, root))

    # —— 人判提示（manual_only：机器不判，交给主编排）——
    manual: list[dict] = []
    for item in policy.get("manual_only", []):
        trigger = str(item.get("trigger", "") or "")
        if not trigger:
            continue
        scope_slot = str(item.get("scope_slot", "") or "")
        if scope_slot:
            info = found.get(scope_slot, {"present": False})
            if not info["present"]:
                continue        # 作用域不在场＝本项无从判起（不提示）
            scope_text = info["scope"]
        else:
            scope_text = text
        if re.search(trigger, scope_text):
            manual.append({"id": item.get("id", ""), "label": item.get("label", ""),
                           "why": item.get("why", ""), "judge": item.get("judge", "")})

    skipped = [s for s in slot_defs if s not in required_slots]
    # 预测面黄提示（OPT-N2·report-only）：缺预测节／空预测节＝黄，不进 violations
    # （lint 现行口径＝红条数计派工闸；黄不拦派工）。
    prediction_hints = prediction_lint_hints(text)
    return {"type": tname, "how": tinfo["how"], "required_slots": required_slots,
            "skipped_slots": skipped, "slot_checks": slot_checks,
            "violations": violations, "manual": manual,
            "prediction_hints": prediction_hints}


def cmd_lint(policy: dict, argv: list[str]) -> int:
    args = list(argv)
    override: str | None = None
    policy_path = POLICY
    target: str | None = None
    while args:
        arg = args.pop(0)
        if arg == "--type":
            override = args.pop(0) if args else ""
        elif arg == "--policy":
            policy_path = Path(args.pop(0)) if args else POLICY
        elif target is None:
            target = arg
        else:
            return emit("lint", "usage", "用法：lint <spec.md> [--type X] [--policy 件]", 2)
    if not target:
        return emit("lint", "usage", "用法：lint <spec.md> [--type X] [--policy 件]", 2)
    path = Path(target)
    if not path.is_file():
        return emit("lint", "usage", f"文件不在场：{target}", 2)
    text = path.read_text(encoding="utf-8")
    result = lint(policy, text, override)

    print(f"任务书 lint：{target}")
    print(f"分型：{result['type']}（{result['how']}）")
    if result["skipped_slots"]:
        print(f"（非本型必查节，未查：{'、'.join(result['skipped_slots'])}）")
    print("── 骨架槽位")
    for chk in result["slot_checks"]:
        mark = "✓" if chk["ok"] else "✗"
        print(f"  {mark} {chk['label']}——{chk['detail']}")
    print("── 反模式")
    ap_ids = [str(a.get("id")) for a in policy.get("antipatterns", [])]
    for apid in ap_ids:
        hits = [v for v in result["violations"] if v["id"] == apid]
        mark = "✓" if not hits else "✗"
        label = next((a.get("label", apid) for a in policy.get("antipatterns", [])
                      if str(a.get("id")) == apid), apid)
        detail = "无命中" if not hits else "；".join(h["msg"] for h in hits[:3])
        print(f"  {mark} {label}——{detail}")
    if result["manual"]:
        print("── 人判提示（machine 不判，归主编排人判）")
        for item in result["manual"]:
            print(f"  · {item['label']}——{item['why']}（判定人：{item['judge']}）")
    if result.get("prediction_hints"):
        print("── 预测面黄提示（report-only：不拦派工）")
        for hint in result["prediction_hints"]:
            print(f"  · {hint['msg']}")
    n = len(result["violations"])
    print(f"── 合计：{n} 条红（lint 只报告不拦截派工）")
    return emit("lint", "reject" if n else "ok",
                {"violations": result["violations"], "manual": result["manual"],
                 "type": result["type"], "how": result["how"],
                 "prediction_hints": result.get("prediction_hints", []),
                 "count": n}, 1 if n else 0,
                extra={"violations": result["violations"], "manual": result["manual"],
                       "type": result["type"], "how": result["how"], "count": n,
                       "prediction_hints": result.get("prediction_hints", [])})


# ==========================================================================
# close 面（收口闸：机械核验不合并）
# ==========================================================================
def _run(cmd: list[str], cwd: Path, timeout: int = 1800) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "", f"超时（{timeout}s）"
    except OSError as exc:
        return 127, "", f"起不来：{exc}"
    return proc.returncode, proc.stdout, proc.stderr


def _git(args: list[str], cwd: Path) -> tuple[int, str]:
    code, out, err = _run(["git", *args], cwd, timeout=120)
    return code, (out if code == 0 else (out + err))


def _read_baseline(policy: dict, baseline_file: str | None, worktree: Path) -> tuple[list[str], str]:
    """基线红名单：从参数件读，或从门禁台账最近一行读（不硬编码）。"""
    if baseline_file:
        path = Path(baseline_file)
        if not path.is_file():
            return [], f"基线件不在场：{baseline_file}"
        raw = path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                data = data.get("failed", data.get("red", []))
            return [str(x) for x in data], "参数件"
        except json.JSONDecodeError:
            pass
        return [ln.strip() for ln in raw.splitlines() if ln.strip()], "参数件"
    ledger = worktree / str(policy.get("close", {}).get("ledger_path", ""))
    if not ledger.is_file():
        return [], "台账不在场"
    last = ""
    for line in ledger.read_text(encoding="utf-8").splitlines():
        if line.strip():
            last = line
    if not last:
        return [], "台账空"
    try:
        row = json.loads(last)
    except json.JSONDecodeError as exc:
        return [], f"台账末行读不了：{exc}"
    gates = row.get("gates", {})
    reds = [name for name, val in gates.items() if val != "ok"]
    return reds, f"台账最近一行（commit={str(row.get('commit', ''))[:8]}）"


def _parse_gates_result(stdout: str) -> tuple[list[str] | None, str]:
    for line in reversed([ln.strip() for ln in stdout.splitlines() if ln.strip()]):
        if not line.startswith("{"):
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        detail = data.get("detail", {})
        if isinstance(detail, dict) and "failed" in detail:
            return [str(x) for x in detail.get("failed", [])], "ok"
        return [], "ok"
    return None, "读不出门结果"


def _cmd_tokens(raw) -> list[str]:
    """命令词表摊平（步骤表→词表）——供声明面查跳过语义。"""
    out: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, list):
                out.extend(_cmd_tokens(item))
            elif isinstance(item, str):
                out.append(item)
    return out


def expand_cmd(raw: list[str], *, exam: str = "", exam_path: str = "") -> list[str]:
    """命令词表占位符展开：{python}＝当前解释器／{exam}＝考题件名（去 .py）／{exam_path}＝仓内相对路径。

    另两个分根占位符：{exam_dir}＝考题件所在目录（仓内相对路径）／{exam_file}＝考题件文件名（含 .py）。

    占位符属命令形状（判据住政策件）；代码只做机械替换，不私设仓结构。
    """
    out: list[str] = []
    for tok in raw:
        t = str(tok).replace("{python}", sys.executable)
        t = t.replace("{exam_path}", exam_path).replace("{exam}", exam)
        t = t.replace("{exam_dir}", exam_dir(exam_path))
        t = t.replace("{exam_file}", exam_file(exam_path))
        out.append(t)
    return out


def exam_dir(exam_path: str) -> str:
    """考题件所在目录（仓内相对路径，posix 形；顶层件＝.）。"""
    parent = posixpath.dirname(str(exam_path).replace("\\", "/"))
    return parent or "."


def exam_file(exam_path: str) -> str:
    """考题件文件名（含 .py）。"""
    return posixpath.basename(str(exam_path).replace("\\", "/"))


def _profile_globs(profile: dict | None) -> list[str]:
    """profile 的考题件 glob 面（字符串或词表皆可；空＝无 profile 面）。"""
    if not profile:
        return []
    g = profile.get("exam_glob", [])
    if isinstance(g, str):
        g = [g]
    return [str(x) for x in g]


def resolve_profile(policy: dict, repo: Path) -> tuple[dict | None, str, str]:
    """按仓路径对表 profile 表（精确匹配仓绝对路径或 basename）——无匹配即拒收。

    返回（profile, profile 名, 拒收理由）；profile 为 None 时理由非空。
    不静默回落 sihankor：跨仓收稿必须显式声明 profile（fail-closed，防降级）。
    """
    profiles = policy.get("collect", {}).get("profile", {})
    try:
        abs_path = str(repo.resolve())
    except OSError:
        abs_path = str(repo)
    base = repo.name
    # 仓身份名：worktree 里目录名带后缀（sihankor-wt-xxx）——按 git 主检出名对表。
    names = {base}
    code, out = _git(["rev-parse", "--path-format=absolute", "--git-common-dir"], repo)
    if code == 0 and out.strip().endswith("/.git"):
        names.add(Path(out.strip()[:-len("/.git")]).name)
    hits: list[tuple[str, dict]] = []
    for pname, prof in profiles.items():
        for m in prof.get("repo_match", []):
            ms = str(m).strip()
            if ms and (ms == abs_path or ms in names):
                hits.append((pname, prof))
                break
        else:
            # 仓形标记：替身仓／沙箱仓的 basename 随机，靠政策件声明的标记件认形。
            markers = [str(x) for x in prof.get("repo_markers", [])]
            if markers and all((repo / mk).exists() for mk in markers):
                hits.append((pname, prof))
    if not hits:
        return None, "", (f"跨仓收稿需 profile：政策件 [collect.profile] 没有匹配 {abs_path}"
                          f"（basename {base}）的 profile——拒收，不静默回落")
    if len(hits) > 1:
        return None, "", (f"跨仓收稿需 profile：{abs_path} 同时匹配多个 profile"
                          f"（{'、'.join(n for n, _ in hits)}）——拒收")
    return hits[0][1], hits[0][0], ""


def check_commits(policy: dict, worktree: Path, base: str,
                  profile: dict | None = None) -> dict:
    cfg = policy.get("close", {})
    globs = _profile_globs(profile) or [str(g) for g in cfg.get("exam_globs", [])]
    code, out = _git(["log", "--oneline", f"{base}..HEAD"], worktree)
    if code != 0:
        return {"ok": False, "detail": f"git log {base}..HEAD 读不出来（基线分支不在场？）"}
    commits = [ln for ln in out.splitlines() if ln.strip()]
    if not commits:
        return {"ok": False, "detail": f"分支相对 {base} 没有提交（{base}..HEAD 空）"}
    code, out = _git(["diff", "--name-only", f"{base}...HEAD"], worktree)
    if code != 0:
        return {"ok": False, "detail": f"git diff {base}...HEAD 读不出来"}
    changed = [ln.strip() for ln in out.splitlines() if ln.strip()]
    hits = [p for p in changed
            for pat in globs
            if fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(p, pat.replace("/**", "/*"))]
    if not hits:
        return {"ok": False, "detail": f"diff 里没有考题件（找 {globs}）"}
    return {"ok": True, "detail": f"{len(commits)} 笔提交；考题件：{'、'.join(hits[:3])}",
            "commits": commits, "exam_files": hits}


def exam_root_for(cfg: dict, exam_path: str) -> tuple[str, list[str]] | None:
    """考题分根：按考题路径前缀分派「跑哪个根、用什么命令形状」。

    判据住政策件 [close.exam_roots]（前缀 → cwd 段＋命令词表）；代码只求值。
    未命中任何前缀＝None＝走调用方给的默认形状（runtime 根＝旧行为逐字节不变）。
    """
    roots = cfg.get("exam_roots") or {}
    if not isinstance(roots, dict):
        raise PolicyError("政策件 [close.exam_roots] 不是表")
    for name, spec in roots.items():
        if not isinstance(spec, dict):
            raise PolicyError(f"政策件 [close.exam_roots].{name} 不是表")
        prefix = str(spec.get("prefix", ""))
        if not prefix:
            raise PolicyError(f"政策件 [close.exam_roots].{name} 缺 prefix")
        cmd = [str(x) for x in (spec.get("cmd") or [])]
        if not cmd:
            raise PolicyError(f"政策件 [close.exam_roots].{name} 缺 cmd")
        if str(exam_path).startswith(prefix):
            return str(spec.get("cwd", ".")), cmd
    return None


def check_exam_run(policy: dict, worktree: Path, exam_files: list[str],
                   profile: dict | None = None) -> dict:
    cfg = policy.get("close", {})
    if profile:
        root = worktree / str(profile.get("exam_cwd", "."))
        raw_cmd = [str(x) for x in profile.get("exam_run_cmd", [])]
    else:
        root = worktree / str(cfg.get("test_root", "runtime"))
        raw_cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-k", "{exam}"]
    exam_pairs: list[tuple[str, str]] = []
    for f in exam_files:
        name = Path(f).name
        if name.startswith("test_") and name.endswith(".py"):
            exam_pairs.append((f, name[:-3]))
    stems = [stem for _, stem in exam_pairs]
    if not stems:
        return {"ok": False, "detail": "没有可跑的考题件名（test_*.py）"}
    outs = []
    for exam_file, stem in exam_pairs:
        # 分根：命中 [close.exam_roots] 的考题按该根跑（experiments 考卷走仓根，
        # 不并进 runtime 根）；未命中的走默认形状（runtime 根＝旧行为逐字节不变）。
        hit = exam_root_for(cfg, exam_file) if not profile else None
        if hit is not None:
            cwd_rel, root_cmd = hit
            run_root = worktree / cwd_rel
            cmd = expand_cmd(root_cmd, exam=stem, exam_path=exam_file)
        else:
            run_root = root
            cmd = expand_cmd(raw_cmd, exam=stem, exam_path=exam_file)
        code, out, err = _run(cmd, run_root, timeout=1800)
        outs.append(f"{stem}:{'绿' if code == 0 else '红'}")
        if code != 0:
            tail = (out + err).strip().splitlines()[-3:]
            return {"ok": False, "detail": f"考题 {stem} 实跑红（{' | '.join(tail)[:400]}）",
                    "runs": outs}
    return {"ok": True, "detail": "考题实跑绿：" + "、".join(outs), "runs": outs}



def _leak_literals(src: str, min_len: int) -> list[tuple[int, str, str]]:
    """抽考题件里的字面量（ast 解析，不裸正则）：返回 [(行号, 类别, 值文本)]。

    字符串按字符数过门槛；数值按 repr 文本长度过门槛（短数不入筛面）；bool 跳过。
    """
    out: list[tuple[int, str, str]] = []
    seen: set[tuple[str, str]] = set()
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        raise ValueError(f"语法解析不过：{exc}") from exc
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        val = node.value
        if isinstance(val, bool) or not isinstance(val, (str, int, float)):
            continue
        if isinstance(val, str):
            if len(val) < min_len:
                continue
            kind, text = "str", val
        else:
            text = repr(val)
            if len(text) < min_len:
                continue
            kind = "num"
        if (kind, text) in seen:
            continue          # 同一字面量在考题件里出现多次＝一处泄漏候选（取首处行号）
        seen.add((kind, text))
        out.append((node.lineno, kind, text))
    return out


def _leak_fingerprint(kind: str, value: str) -> str:
    """字面量指纹（sha256 前 12 位）——字面量值不进报告原文，只进指纹。"""
    material = ("s:" if kind == "str" else "n:") + value
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def _diff_added_lines(worktree: Path, base: str) -> tuple[dict[str, list[tuple[int, str]]], str]:
    """解析 git diff base...HEAD 的新增行：返回 {路径: [(新文件行号, 行文本)]} 与失败原因。"""
    code, out = _git(["diff", "--unified=0", "--no-color", f"{base}...HEAD"], worktree)
    if code != 0:
        return {}, f"git diff {base}...HEAD 读不出来：{out.strip()[:200]}"
    files: dict[str, list[tuple[int, str]]] = {}
    cur: str | None = None
    newno = 0
    for line in out.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            if path == "/dev/null":
                cur = None
                continue
            if path.startswith("b/"):
                path = path[2:]
            cur = path
            files.setdefault(cur, [])
            continue
        if line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            newno = int(m.group(1)) if m else 1
            continue
        if cur is None:
            continue
        if line.startswith("+"):
            files[cur].append((newno, line[1:]))
            newno += 1
    return files, ""


def _leak_whitelisted_path(path: str, patterns: list[str]) -> bool:
    """实现件路径命中白名单 glob 即豁免该件（法源册/生成物面不是实现件）。"""
    for pat in patterns:
        if fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(path, pat.replace("/**", "/*")):
            return True
    return False


def check_leak_screen(policy: dict, worktree: Path, base: str,
                      exam_files: list[str], profile: dict | None = None) -> dict:
    """泄漏筛（report-only）——考题件字面量 × 实现件 diff 新增行。

    对每对（考题件，实现件）：抽考题件里长度 ≥min_len 的字符串/数值字面量（ast 解析），
    在实现件 diff 的**新增行**里查原样出现；命中列四元组（考题件:行／字面量指纹／
    实现件:行／上下文一句话）。字面量值不进报告原文（只进指纹），上下文句里命中片段
    就地脱敏（照 guard-secrets 的绊线口径：记指纹不记原文）。

    判据住政策件 [close.leak_screen]（report_only／min_len／白名单两张表）；
    本面只读不动任何考题（R7：考题清单冻结口径）。report_only 时命中不拦截。
    """
    cfg = policy.get("close", {})
    spec = cfg.get("leak_screen") or {}
    if spec.get("report_only") is not True:
        return {"ok": False, "detail": "政策件 [close.leak_screen].report_only≠true——拒跑"
                                       "（v1 只许 report-only）", "hits": [], "skipped": []}
    min_len = int(spec.get("min_len", 8))
    wl_paths = [str(x.get("path", "")) for x in (spec.get("whitelist_paths") or [])
                if isinstance(x, dict)]
    wl_subs = [str(x.get("text", "")) for x in (spec.get("whitelist_substrings") or [])
               if isinstance(x, dict)]

    if not exam_files:
        return {"ok": True, "detail": "没有考题件清单（无考题面可对，泄漏筛无对象）",
                "hits": [], "skipped": []}
    added, derr = _diff_added_lines(worktree, base)
    if derr:
        return {"ok": False, "detail": derr, "hits": [], "skipped": []}

    exam_set = {str(x) for x in exam_files}
    impl_files = [p for p in added if p not in exam_set]
    hits: list[dict] = []
    skipped: list[str] = []
    wl_files: list[str] = []
    wl_literals = 0
    for exam in exam_files:
        if not str(exam).endswith(".py"):
            skipped.append(f"{exam}：非 Python 考题件（跳过并列明，不硬解析）")
            continue
        exam_path = worktree / str(exam)
        if not exam_path.is_file():
            skipped.append(f"{exam}：考题件不在场（跳过并列明）")
            continue
        try:
            lits = _leak_literals(exam_path.read_text(encoding="utf-8"), min_len)
        except (OSError, UnicodeDecodeError) as exc:
            skipped.append(f"{exam}：读不出来（{exc}）")
            continue
        except ValueError as exc:
            skipped.append(f"{exam}：{exc}")
            continue
        if not lits:
            continue
        for impl in impl_files:
            if _leak_whitelisted_path(impl, wl_paths):
                wl_files.append(impl)
                continue
            for eline, kind, value in lits:
                if any(sub and (sub in value or sub in impl) for sub in wl_subs):
                    wl_literals += 1
                    continue
                for iline, text in added[impl]:
                    if value in text:
                        ctx = text.strip().replace(value, "<字面量已脱敏>")
                        if len(ctx) > _LEAK_CONTEXT_MAX:
                            ctx = ctx[:_LEAK_CONTEXT_MAX] + "…"
                        hits.append({"exam": str(exam), "exam_line": eline,
                                     "fingerprint": _leak_fingerprint(kind, value),
                                     "impl": impl, "impl_line": iline, "context": ctx})
                        break
    detail = (f"泄漏筛（report-only）：考题 {len(exam_files)} 件 × 实现件 {len(impl_files)} 件；"
              f"命中 {len(hits)} 处（不拦截）")
    if hits:
        detail += "；命中四元组（考题件:行｜指纹｜实现件:行｜上下文）：" + "；".join(
            f"{h['exam']}:{h['exam_line']}｜{h['fingerprint']}｜{h['impl']}:{h['impl_line']}"
            f"｜{h['context']}" for h in hits)
    if wl_files:
        detail += f"；白名单路径豁免 {len(set(wl_files))} 件"
    if wl_literals:
        detail += f"；白名单子串豁免字面量 {wl_literals} 处"
    if skipped:
        detail += "；跳过并列明：" + "、".join(skipped)
    return {"ok": True, "detail": detail, "hits": hits, "skipped": skipped}


# —— 差分噪声带（OPT-N1·批次一）判据面：门对照从「红数硬比」升为「差分噪声带」——
# 带值、provenance、适用门名单全住法面件 core/law/taskbook-policy.toml [close]，
# 本段只求值（代码零字面量：δ／名单／趟数下限都不写死在代码里）。
# 判式：第二趟红数 − 第一趟红数 ≤ 带值 ＝「不劣于」；超带即劣。
# 名单（noise_band_applies_to）＝带覆盖的门（环境敏感抖动门）——名单内新红走黄报
# 点名放行；名单外新红仍按旧口径硬红（闸有牙）；锚定语义闸（六忠实锚对应机制，
# 由执法登记册 [anchors] 派生）新红无视带宽直接红（零豁免）。
NOISE_BAND_PROVENANCE_KEYS = ("measured_at", "head", "runs", "condition")
NOISE_BAND_VALUE_KEYS = ("value", "min_runs")


def load_noise_band(policy: dict) -> tuple[dict | None, list[str]]:
    """差分噪声带装载（fail-closed）：缺 provenance／趟数不足即拒载。

    带值与 provenance 四键（measured_at／head／runs／condition）全在法面件里，
    少一键即「没测过就敢用带」＝拒载（不回落旧硬比口径，也不默认 0）。
    """
    problems: list[str] = []
    band = policy.get("close", {}).get("noise_band_diff")
    if not isinstance(band, dict):
        return None, ["法面缺 [close.noise_band_diff]（差分带无判据——fail-closed）"]
    for key in (*NOISE_BAND_VALUE_KEYS, *NOISE_BAND_PROVENANCE_KEYS):
        if key not in band:
            problems.append(f"噪声带缺键：{key}")
    if problems:
        return None, problems
    try:
        value = int(band["value"])
        min_runs = int(band["min_runs"])
        runs = int(band["runs"])
    except (TypeError, ValueError):
        return None, ["噪声带数值键不是整数（value／min_runs／runs）"]
    if value < 0:
        problems.append(f"噪声带带值为负（value={value}）")
    if min_runs < 1:
        problems.append(f"噪声带趟数下限不成立（min_runs={min_runs}）")
    if runs < min_runs:
        problems.append(f"噪声带测量趟数不足（runs={runs} < min_runs={min_runs}）——"
                        "未测够不许用带（fail-closed）")
    if problems:
        return None, problems
    return {"value": value, "min_runs": min_runs, "runs": runs,
            "measured_at": str(band["measured_at"]), "head": str(band["head"]),
            "condition": str(band["condition"])}, []


def load_noise_band_scope(policy: dict) -> tuple[dict[str, str], list[str]]:
    """适用门名单装载（fail-closed）：每条须有门名＋一句理由（理由缺＝条目腐烂）。"""
    problems: list[str] = []
    rows = policy.get("close", {}).get("noise_band_applies_to") or []
    scope: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            problems.append(f"适用名单条目不成形：{row!r}")
            continue
        gate = str(row.get("gate") or "").strip()
        reason = str(row.get("reason") or "").strip()
        if not gate:
            problems.append(f"适用名单条目缺门名：{row!r}")
            continue
        if not reason:
            problems.append(f"适用名单条目缺理由：{gate}（每条须一句理由）")
            continue
        scope[gate] = reason
    if problems:
        return {}, problems
    return scope, []


def derive_anchor_gates(worktree: Path | None = None,
                         registry_path: Path | None = None) -> list[str]:
    """锚定门名单派生（零豁免面）：执法登记册 [anchors] → 锚覆盖的法条 →
    真正跑这些法条的门（entry.tests[].runned_by）。

    门名不抄进代码：法源侧登记册是唯一出处，读不出即空名单（不猜）。
    """
    path = registry_path or (Path(worktree or ".") / "core" / "law"
                             / "enforcement-registry.toml")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        return []
    covered: set[str] = set()
    for entry in (doc.get("anchors") or {}).get("entry") or []:
        if not isinstance(entry, dict):
            continue
        covered.update(str(c) for c in (entry.get("covers") or []))
    if not covered:
        return []
    gates: set[str] = set()
    for row in doc.get("entry") or []:
        if not isinstance(row, dict) or str(row.get("fact_id")) not in covered:
            continue
        for t in row.get("tests") or []:
            if not isinstance(t, dict):
                continue
            runner = str(t.get("runned_by") or "").strip()
            if runner:
                gates.add(runner)
    return sorted(gates)



def check_gates_twice(policy: dict, worktree: Path, baseline: list[str],
                      baseline_src: str, cmd: list[str] | None,
                      profile: dict | None = None) -> dict:
    cfg = policy.get("close", {})
    runs = int(cfg.get("gates_runs", 2))
    if profile:
        cmd = [str(x) for x in profile.get("gates_cmd", [])]
    cmd = cmd or list(cfg.get("cmd", []))
    if not cmd:
        return {"ok": False, "detail": "政策件没写 gates 命令"}
    cmd = expand_cmd(cmd)
    if profile and str(profile.get("gates_pass", "")) == "green":
        # 全绿口径（仓里没有门禁台账基线时用此口径）：两趟须全绿。
        green_outs: list[str] = []
        for i in range(runs):
            gcode, gout, gerr = _run(cmd, worktree, timeout=3600)
            green_outs.append(f"第 {i + 1} 趟:{'绿' if gcode == 0 else '红'}")
            if gcode != 0:
                tail = (gout + gerr).strip().splitlines()[-3:]
                return {"ok": False,
                        "detail": f"第 {i + 1} 趟全绿口径红（{' | '.join(tail)[:400]}）",
                        "runs": green_outs}
        return {"ok": True, "detail": "两趟全绿：" + "、".join(green_outs), "runs": green_outs}
    reds_per_run: list[list[str]] = []
    for i in range(runs):
        code, out, err = _run(cmd, worktree, timeout=3600)
        reds, how = _parse_gates_result(out)
        if reds is None:
            return {"ok": False, "detail": f"第 {i + 1} 趟 gates 读不出结果（{how}）：{(out + err).strip()[-200:]}"}
        reds_per_run.append(reds)
    if len(reds_per_run) < 2:
        return {"ok": False, "detail": "gates 趟数不足两趟（对照不成立）"}
    first = reds_per_run[0]
    second = reds_per_run[-1]
    band, band_problems = load_noise_band(policy)
    if band_problems:
        return {"ok": False,
                "detail": "差分带法面拒载：" + "、".join(band_problems),
                "second": second, "first": first, "baseline": baseline}
    scope, scope_problems = load_noise_band_scope(policy)
    if scope_problems:
        return {"ok": False,
                "detail": "差分带适用范围法面拒载：" + "、".join(scope_problems),
                "second": second, "first": first, "baseline": baseline}
    anchor_gates = derive_anchor_gates(worktree)
    delta = len(second) - len(first)
    if delta > band["value"]:
        return {"ok": False,
                "detail": (f"第二趟红数劣化超差分带（Δ={delta} > 带值 {band['value']}；"
                           f"第一趟红 {len(first)} 道、第二趟红 {len(second)} 道；"
                           f"带实测：{band['runs']} 趟于 {band['measured_at']}／"
                           f"head={band['head']}／{band['condition']}）"),
                "second": second, "first": first, "baseline": baseline, "delta": delta}
    new_reds = [r for r in second if r not in baseline]
    anchored_new = [r for r in new_reds if r in anchor_gates]
    if anchored_new:
        return {"ok": False,
                "detail": (f"锚定语义闸新红（零豁免，差分带不适用）：{'、'.join(anchored_new)}"
                           "（锚定门＝六忠实锚对应机制，由执法登记册 [anchors] 派生）"),
                "second": second, "first": first, "baseline": baseline, "delta": delta}
    uncovered = [r for r in new_reds if r not in scope]
    if uncovered:
        return {"ok": False,
                "detail": (f"第二趟比基线多红：{'、'.join(uncovered)}"
                           f"（不在差分带适用范围；基线来源：{baseline_src}）"),
                "second": second, "first": first, "baseline": baseline, "delta": delta}
    covered = [r for r in new_reds if r in scope]
    detail = (f"第二趟不劣于第一趟（Δ={delta} ≤ 带值 {band['value']}；"
              f"红 {len(second)} 道：{'、'.join(second) or '无'}；基线来源：{baseline_src}）")
    if covered:
        detail += f"；差分带放行（点名）：{'、'.join(covered)}"
    return {"ok": True,
            "detail": detail,
            "second": second, "first": first, "baseline": baseline,
            "delta": delta, "covered": covered,
            "band": {"value": band["value"], "runs": band["runs"],
                     "measured_at": band["measured_at"], "head": band["head"]},
            "anchor_gates": anchor_gates}


def _supplement_fail_detail(idx: int, step: list[str], cmd: list[str], cwd: Path,
                             code: int, out: str, err: str) -> str:
    """补笔命令失败的报告口径——第N步＋命令＋cwd＋退出码＋stdout 尾＋stderr 尾。

    空 stderr 是常态（test -f 之类静默命令，退出码非零但一个字都不吐）——
    只报一句「重渲命令失败：」等于没报：人判不出红在哪一步、为什么红。
    报告必须自带退出码与命令词表（stderr 空也照带，并显式写「（空）」）。
    """
    o = (out or "").strip()[-300:] or "（空）"
    e = (err or "").strip()[-300:] or "（空）"
    return (f"补笔第 {idx} 步命令失败（退出码 {code}）："
            f"命令「{' '.join(cmd)}」（cwd {cwd}）；"
            f"stdout：{o}；stderr：{e}")


def check_supplement(policy: dict, worktree: Path, agents_cmd: list[str] | None,
                     handbook_cmd: list[str] | None,
                     profile: dict | None = None,
                     require_profile: bool = False) -> dict:
    """补笔检查（命令形状按 profile 现读）：逐条跑命令，任一败即红。

    profile 在场＝跑 profile 声明的补笔命令链（跨仓收稿面：命令形状随仓而异，
      cwd＝收稿仓根，仓内相对路径成立）。
    profile 缺声明且 require_profile＝拒收（collect 路，fail-closed 不回落硬编码旧链）。
    profile 缺声明且非 require_profile＝旧硬编码面（仓内 close 一期路径，行为不变）。
    命令会改盘上文件——渲完复原（close 只报告不改文件），复原后再对 HEAD 判 diff。
    """
    cfg = policy.get("close", {})
    if profile:
        steps = [[str(x) for x in step] for step in profile.get("supplement_cmd", [])]
        restore_paths = [str(p) for p in profile.get("supplement_restore_paths", [])]
        restore_after = profile.get("supplement_restore_after")
    elif require_profile:
        return {"ok": False,
                "detail": "collect 补笔检查须消费 profile.supplement_cmd——"
                          "缺 profile 声明即拒收（不回落硬编码旧链）"}
    else:
        steps = [list(agents_cmd or cfg.get("agents_cmd", [])),
                 ["git", "diff", "--exit-code", "--", "AGENTS.md"],
                 list(handbook_cmd or cfg.get("handbook_cmd", []))]
        restore_paths = ["AGENTS.md"]
        restore_after = 2
    if not steps or any(not st for st in steps):
        return {"ok": False, "detail": "政策件没写重渲命令"}
    snapshot: dict[str, bytes | None] = {}
    for rel in restore_paths:
        rp = worktree / rel
        snapshot[rel] = rp.read_bytes() if rp.is_file() else None

    def restore() -> None:
        for rel, data in snapshot.items():
            rp = worktree / rel
            if data is None:
                if rp.is_file():
                    rp.unlink()
            else:
                rp.write_bytes(data)

    for i, step in enumerate(steps, start=1):
        cmd = expand_cmd(step)
        code, out, err = _run(cmd, worktree, timeout=600)
        if code != 0:
            restore()
            joined = " ".join(step)
            if "--exit-code" in joined and "diff" in joined:
                return {"ok": False,
                        "detail": "AGENTS.md 重渲后与提交里那件不同（补笔没做或做了没提交）——"
                                  + _supplement_fail_detail(i, step, cmd, worktree, code, out, err)}
            return {"ok": False,
                    "detail": _supplement_fail_detail(i, step, cmd, worktree, code, out, err)}
        if restore_after is not None and i == int(restore_after):
            restore()
    restore()
    if profile:
        return {"ok": True, "detail": f"补笔命令链全绿（profile 声明 {len(steps)} 步）"}
    return {"ok": True, "detail": "重渲 diff 空＋handbook --check 绿"}


def check_commit_prefix(policy: dict, worktree: Path) -> dict:
    cfg = policy.get("close", {})
    prefixes = [str(p) for p in cfg.get("commit_prefixes", [])]
    min_body = int(cfg.get("min_subject_body", 4))
    code, out = _git(["log", "-1", "--format=%s"], worktree)
    if code != 0:
        return {"ok": False, "detail": "git log 读不出末笔提交"}
    subject = out.strip()
    if not prefixes:
        return {"ok": False, "detail": "政策件没写 commit 前缀闭集"}
    hit = next((p for p in prefixes if subject.startswith(p)), None)
    if not hit:
        return {"ok": False, "detail": f"末笔提交信息不以规范前缀开头（要 {'/'.join(prefixes)}）：{subject[:80]}"}
    body = subject[len(hit):].lstrip("：: ")
    if len(body) < min_body:
        return {"ok": False, "detail": f"末笔提交信息只有前缀没有批号描述：{subject[:80]}"}
    # merge-review-shadow 件1 接进：主题行还须过固定模板 lint（判据住
    # core/law/merge-review-policy.toml；局部 import 避免模块顶层路径耦合）
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from runtime.sihruntime.merge_reviewer import lint_commit_msg
    lint = lint_commit_msg(subject)
    if not lint["ok"]:
        return {"ok": False,
                "detail": f"末笔提交主题行不合固定模板（样例：{lint['sample']}）：{subject[:80]}"}
    return {"ok": True, "detail": f"前缀「{hit}」＋批号描述在位＋主题行合固定模板"}


def cmd_close(policy: dict, argv: list[str]) -> int:
    args = list(argv)
    worktree: str | None = None
    branch: str | None = None
    base: str | None = None
    baseline_file: str | None = None
    policy_path = POLICY
    gates_cmd: list[str] | None = None
    while args:
        arg = args.pop(0)
        if arg == "--worktree":
            worktree = args.pop(0) if args else ""
        elif arg == "--branch":
            branch = args.pop(0) if args else ""
        elif arg == "--base":
            base = args.pop(0) if args else ""
        elif arg == "--baseline":
            baseline_file = args.pop(0) if args else ""
        elif arg == "--gates-cmd":
            gates_cmd = args.pop(0).split() if args else []
        elif arg == "--policy":
            policy_path = Path(args.pop(0)) if args else POLICY
        else:
            return emit("close", "usage", f"不认的参数：{arg}", 2)

    wt = Path(worktree).resolve() if worktree else Path.cwd().resolve()
    if not (wt / ".git").exists():
        return emit("close", "usage", f"不是 git 工作树：{wt}", 2)
    if branch:
        code, out = _git(["rev-parse", "--verify", branch], wt)
        if code != 0:
            return emit("close", "usage", f"分支不在场：{branch}", 2)
    base = base or str(policy.get("close", {}).get("base_branch", "master"))
    results, exam_files, baseline, baseline_src = run_close_checks(
        policy, wt, base, baseline_file, gates_cmd)

    print(f"收口闸 close：{wt}（分支 {branch or '当前'}／基线 {base}）")
    print(f"基线红名单来源：{baseline_src}（{len(baseline)} 道红）")
    for res in results:
        mark = "✓" if res["ok"] else "✗"
        print(f"  {mark} {res['label']}——{res['detail']}")
        if not res["ok"] and res.get("repro"):
            print(f"      复现：{res['repro']}")
    n = sum(1 for r in results if not r["ok"])
    print(f"── 合计：{n}/{len(results)} 项红（close 只核验，不合并）")
    return emit("close", "reject" if n else "ok",
                {"checks": results, "failed": n, "baseline": baseline,
                 "baseline_source": baseline_src}, 1 if n else 0,
                extra={"checks": results, "failed": n, "baseline": baseline,
                       "baseline_source": baseline_src})


# ==========================================================================
# 二期面：dispatch（派单）／collect（收稿＋机械合并收尾）／runs（事件账）
# ==========================================================================
# 病灶（主编排两次合并收尾失误，二期要机械化的正主）：
#   甲 冲突未解连跑后续命令 → 冲突分类处置写成闭集流程：台账类自动并集解、生成物类
#      取侧后重渲、其余任何冲突立刻 git merge --abort 退人——绝不带未解冲突往下跑。
#   乙 add -A 卷入并行在途 → 合并前先查主检出干净面：非「台账随跑行」的未提交改动
#      即中止退人；台账行照惯例单独提交清位。
# 每一步都落账（[runs].steps 字段）：机械化的凭据是账，不是人记性。

_SESSIONS: dict[str, subprocess.Popen] = {}     # 起过的会话（防 GC 掉 Popen 对象）


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# run-id 进程内序数（itertools.count.next 在 CPython 下原子，线程安全，不加锁）。
_RUN_ID_SEQ = itertools.count(1)


def _new_run_id(spec_sha: str) -> str:
    """run-id＝UTC 时刻（毫秒）＋spec 哈希头＋进程序数＋随机尾（人面可读；同秒同书必不同）。

    熵三重防撞号：毫秒时刻（同秒两次调用几乎必不同）＋进程内单调序数（同进程
    同毫秒也必不同）＋4 位十六进制随机尾（跨进程同毫秒防撞）。run_id 仍只是
    不透明串：批键 batch:run:<run_id> 一个 run 一批、rerun 重派走 rerun_of 显式
    指页——幂等语义不靠 run_id 相等（同秒同书重派各有各的 run）。
    """
    ms = time.time_ns() // 1_000_000
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime(ms / 1000))
    seq = next(_RUN_ID_SEQ)
    return f"tb-{stamp}{ms % 1000:03d}Z-{spec_sha[:8]}-{seq:04d}-{secrets.token_hex(2)}"


def _import_redblue():
    """复用红蓝工具件（后端闭集与调用形状的真身在那件——本面不重造）。"""
    if str(ROOT / "py") not in sys.path:
        sys.path.insert(0, str(ROOT / "py"))
    import redblue  # noqa: PLC0415
    return redblue


def _import_lease():
    """复用租约工具件（工地签还执法面的真身在那件——本面不重造）。"""
    if str(ROOT / "py") not in sys.path:
        sys.path.insert(0, str(ROOT / "py"))
    import lease  # noqa: PLC0415
    return lease


def _import_model_snapshot():
    """复用模型快照身份件（金丝雀台账读面的真身在那件——本面不重造，P0-5）。"""
    if str(ROOT / "py") not in sys.path:
        sys.path.insert(0, str(ROOT / "py"))
    import model_snapshot  # noqa: PLC0415
    return model_snapshot


def _import_concurrency():
    """复用跨进程并发槽位（4+4 的 OS 级硬闸）。"""
    runtime = str(ROOT / "runtime")
    if runtime not in sys.path:
        sys.path.insert(0, runtime)
    from sihruntime import concurrency  # noqa: PLC0415
    return concurrency


def _slug_from_text(text: str, cfg: dict) -> str:
    """从 spec 标题取 slug（口径住政策件：取哪一行、几个词、怎么连、兜底是什么）。"""
    title = ""
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break
    head = re.split(r"[·・]", title)[0]
    tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9]+", head)]
    kept = tokens[: int(cfg.get("slug_max_tokens", 4))]
    if not kept:
        kept = [str(cfg.get("slug_fallback", "taskbook"))]
    return str(cfg.get("slug_sep", "-")).join(kept)


def _main_worktree(repo: Path, base_branch: str) -> Path:
    """主检出＝检出着 base_branch 的那个工作树（机器解析，不手填路径）。"""
    code, out = _git(["worktree", "list", "--porcelain"], repo)
    if code != 0:
        return repo
    cur: Path | None = None
    for line in out.splitlines():
        if line.startswith("worktree "):
            cur = Path(line[len("worktree "):].strip())
        elif cur is not None and line.strip() == f"branch refs/heads/{base_branch}":
            return cur
    return repo


def _parse_status(out: str) -> list[str]:
    """git status --porcelain 的路径清单（改名项取新路径）。"""
    paths: list[str] = []
    for line in out.splitlines():
        if not line.strip():
            continue
        p = line[3:].strip()
        if " -> " in p:
            p = p.split(" -> ")[-1].strip()
        paths.append(p)
    return paths


def _dirty_paths(repo: Path, scope: str = "all") -> list[str]:
    """脏面＝未提交改动清单。

    scope="all"（缺省）：已跟踪件的改动＋未跟踪件——未跟踪件也算，因为病灶乙的
    手法就是 git add -A 把未跟踪的在途件卷进来；scope="tracked"：只看去跟踪件
    （执法登记门判「门禁台账过旧」时用的是那一档口径）。口径住政策件 [collect].dirty_scope。
    """
    args = ["status", "--porcelain"]
    if scope == "tracked":
        args.append("--untracked-files=no")
    else:
        # 全展开：目录折叠成一行（?? generated/）时无法逐件判豁免——展开成逐件清单。
        args.append("--untracked-files=all")
    code, out = _git(args, repo)
    if code != 0:
        return []
    return _parse_status(out)


def _spec_relpath(spec_path: Path, main_dir: Path) -> tuple[str, ...]:
    """本单 spec 件相对主检出的路径（spec 在仓内时，它不算「脏」——它是工具的输入）。"""
    try:
        rel = Path(spec_path).resolve().relative_to(Path(main_dir).resolve())
    except (ValueError, OSError):
        return ()
    return (str(rel),)


def main_clean_check(main_dir: Path, policy: dict,
                     exempt_paths: tuple[str, ...] = ()) -> tuple[bool, list[str], str]:
    """主检出干净面（台账随跑行豁免）——返回（是否干净, 脏路径清单, 理由）。

    这是失误乙（add -A 卷入并行在途）的根治面：主检出有非台账随跑行的未提交改动
    ⇒ 派单拒（不把在途活带进新场）＋ 合并中止（不把在途活卷进合并）。
    豁免面：①本单自带的输入件（spec 本体——它是工具的输入，不是并行在途）；
    ②工具自己的产物面（[runs].recording_dir 录音落盘面——工具不扫自己的鞋印）。
    豁免清单住政策件（[collect].dirty_exempt_globs ＋ 政策件现读的录音面）。
    """
    cfg = policy["collect"]
    dirty = _dirty_paths(main_dir, str(cfg.get("dirty_scope", "all")))
    exempt = [str(g) for g in cfg.get("dirty_exempt_globs", [])]
    rec_dir = str(policy["runs"].get("recording_dir", "")).strip()
    if rec_dir:
        exempt.append(rec_dir.rstrip("/") + "/**")
    if exempt:
        dirty = [p for p in dirty
                 if not any(fnmatch.fnmatch(p, g) or fnmatch.fnmatch(p, g.replace("/**", "/*"))
                            for g in exempt)]
    if exempt_paths:
        dirty = [p for p in dirty if p not in set(exempt_paths)]
    ledger_paths = {str(p) for p in cfg["ledger_paths"]}
    non_ledger = [p for p in dirty if p not in ledger_paths]
    ledger_rows_ok = all(_append_only(p, main_dir) for p in dirty if p in ledger_paths)
    clean = (not dirty) or (not non_ledger and ledger_rows_ok)
    if not dirty:
        reason = "主检出干净"
    elif clean:
        reason = f"仅台账随跑行 {len(dirty)} 件（照惯例清位）"
    else:
        reason = (f"主检出有非台账随跑行的未提交改动：{'、'.join(non_ledger) or '台账行非纯追加'}")
    return clean, dirty, reason


def _append_only(path: str, repo: Path) -> bool:
    """判一段未提交改动是不是「随跑行」＝纯追加（无删除行）。"""
    try:
        proc = subprocess.run(["git", "diff", "--numstat", "--", path], cwd=str(repo),
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if proc.returncode != 0:
        return False
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        if parts[1] not in ("0", ""):
            return False
    return True


def _stage_blob(repo: Path, path: str, stage: int) -> str:
    """取冲突两侧的内容（stage 2＝ours／3＝theirs）。"""
    try:
        proc = subprocess.run(["git", "show", f":{stage}:{path}"], cwd=str(repo),
                              capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout if proc.returncode == 0 else ""


def _union_rows(ours_text: str, theirs_text: str, merge_keys: list[str]) -> str:
    """台账并集解：双侧行按 merge_keys 去重（先到先得）＋按 ts 排序＋无冲突标记残留。"""
    rows: list[dict] = []
    for text in (ours_text, theirs_text):
        for line in text.splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    merged: dict[tuple, dict] = {}
    for row in rows:
        key = tuple(str(row.get(k, "")) for k in merge_keys)
        merged.setdefault(key, row)
    ordered = sorted(merged.values(),
                     key=lambda r: (str(r.get("ts", "")),
                                    tuple(str(r.get(k, "")) for k in merge_keys)))
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in ordered)


def classify_conflict(path: str, kinds: list[dict]) -> dict | None:
    """冲突分类：按文件路径落政策件声明的类（先到先中；分类闭集住政策件）。"""
    for kind in kinds:
        for pat in kind.get("globs", []):
            pat = str(pat)
            if fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(path, pat.replace("/**", "/*")):
                return kind
    return None


# —— 运行账（append-only；事件型闭集＋字段闭集；装载即验）——
def _runs_optional_fields(policy: dict) -> list[str]:
    """运行账**可选字段**闭集（政策件 [runs].optional_fields 现读；缺键＝空表）。

    可选字段＝「写必须落在闭集内（fields∪optional_fields）、缺省不红」的键
    （P0-5 模型快照身份批：model／model_snapshot）——旧账行没有这些键照常装载，
    不回红；越闭集的键仍然拒（fail-closed 纪律不松）。
    """
    fields = policy["runs"].get("optional_fields", [])
    return [str(f) for f in fields] if isinstance(fields, list) else []


# —— 运行账切库（S3b）：默认账读写走 SQLite 流，旧文件降为只读史 ——
# 判据住 core/law/ledger-policy.toml（流声明／库路／链参数），底座住 py/ledgerdb.py（S1）——
# 本件只求值、零私设规则：流名现读政策件声明，不写死第二套账规。
RUNS_STREAM = "taskbook-runs"


# ── 活页账双写（v2 A2 脱敏口径，spec-page-ledger-v2 §2／§4；缺省 off 零行为变化） ──
# 页面投影（政策件 [page.kinds.taskbook_run]，v2 脱敏后恰公开六键）：spec_path/worktree/
#   output_file/session_pid/model/model_snapshot 只进本机工作台 ops，note/steps 原文留在
#   运行账——页不搬原文；v2 live 页无承诺（无抽屉）。批＝run 生命周期 batch:run:<run_id>；
#   终局操作（collect 收尾／cancel）后 close_batch 落清单。
_TASKBOOK_PAGE_PUBLIC = ("run_id", "event", "branch", "spec_sha256", "backend", "seat")
# ops 必带 note、可选 steps（R108.2 不丢字段：只写页形态下运行账原文随页走，逐键可对）。
_TASKBOOK_PAGE_OPS_REQUIRED = ("spec_path", "worktree", "output_file", "session_pid",
                               "note")
_TASKBOOK_PAGE_OPS_OPTIONAL = ("model", "model_snapshot", "steps")


def _taskbook_page_draft(row: dict) -> dict:
    """运行账行 → taskbook_run 页草稿（emit 与 close_batch replay 共用一投影）。

    payload＝公开六键恰闭集；ops＝必需五键（含 note 原文，R108.2）＋可选 model 面与
    steps（行里有才带）；批键＝batch:run:<run_id>；ts 取行 ts（重放同字节幂等的前提）。
    """
    from page_ledger import writer  # noqa: PLC0415
    run_id = str(row.get("run_id", ""))
    event = str(row.get("event", ""))
    values = {key: ("" if row.get(key) is None else row.get(key))
              for key in _TASKBOOK_PAGE_PUBLIC}
    ops = {key: ("" if row.get(key) is None else row.get(key))
           for key in _TASKBOOK_PAGE_OPS_REQUIRED}
    if row.get("session_pid") is not None:
        try:
            ops["session_pid"] = int(row.get("session_pid"))
        except (TypeError, ValueError):
            ops["session_pid"] = row.get("session_pid")
    for key in _TASKBOOK_PAGE_OPS_OPTIONAL:
        if row.get(key) is not None:
            ops[key] = row.get(key)
    return {
        "kind": "taskbook_run",
        "entity_key": run_id,
        "semantic_key": {"run_id": run_id, "event": event},
        "decision": {"run_id": run_id, "event": event},
        "payload": values,
        "refs": [f"run:{run_id}", f"spec:{row.get('spec_sha256', '')}"],
        "by": "taskbook",
        "via": "taskbook.py",
        "batch_id": writer.batch_key_run(run_id),
        "ts": str(row.get("ts") or ""),
        "ops": ops,
    }


def _page_ledger_emit_taskbook(draft: dict) -> None:
    """页写开着（双写或只写页，R98.5）才把本次派工行写成 taskbook_run 页；失败即抛，不吞。

    v2 脱敏：payload＝公开六键；ops＝spec_path/worktree/output_file/session_pid
    （＋可得的 model 面）进本机工作台；无抽屉无承诺。by="taskbook"、via="taskbook.py"；
    refs＝run:<run_id>／spec:<spec_sha256>；批键＝batch:run:<run_id>（收口在终局操作
    后统一做，见 _page_ledger_close_run）。缺 SIH_LEDGER_HOME 即抛——fail-closed。
    """
    from page_ledger import writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
    if not writer.page_write_enabled():
        return
    page_policy = writer.load_policy()
    page_draft = _taskbook_page_draft(draft)
    writer.emit(root=writer.shadow_root(), policy=page_policy, **page_draft)


def _batch_settlement_state(root, batch_id: str, policy: dict) -> str:
    """批结算态（与 lease 同口径）：empty／open／settled／grown（grown＝收口后再写同批，
    v2 设计红由 verify 点名；本读数只决定「要不要收口」，不定红绿）。"""
    from page_ledger.canon import tagged_hash  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    store = PageStore(root, policy=policy)
    manifest_kind = str((policy.get("page") or policy).get("manifest_kind", "batch_manifest"))
    pages = [p for p in store.iter_pages() if p.get("batch_id") == batch_id]
    if not pages:
        return "empty"
    ids = sorted(p["page_id"] for p in pages if p.get("kind") != manifest_kind)
    manifests = [p for p in pages if p.get("kind") == manifest_kind]
    if not manifests:
        return "open"
    roots = {p.get("public", {}).get("page_ids_root") for p in manifests}
    if len(manifests) == 1 and roots == {tagged_hash("pr", ids)}:
        return "settled"
    return "grown"


def _page_ledger_close_run(run_id: str, *, policy: dict) -> dict | None:
    """run 生命周期批收口（终局操作后调：collect 收尾 finally／cancel 落行后）。

    双写形态：replay＝该 run 全部旧账行的页草稿（自带确定性 ts/ops）——跨进程先落
    的事件页若缺，收口按 sid 对差补页（同字节幂等）。只写页形态（R98.5）：不开旧库
    ——页已是唯一账面，收口只建清单（replay=None；发页失败即整事件失败，不存在
    「旧行有、页缺」的可补差）。批 empty（本操作没落任何行）不建清单；
    settled（已收口未增长）／grown（收口后增长——P-225 式重开批）跳过不二次收口，
    grown 的根不符红由 verify 点名。页写 off 即返回 None。
    """
    from page_ledger import writer  # noqa: PLC0415
    if not writer.page_write_enabled():
        return None
    run_id = str(run_id or "")
    if not run_id:
        return None
    page_policy = writer.load_policy()
    drafts = None
    if not writer.page_only_write_enabled():
        conn, ld, _pol = _runs_db(policy)
        try:
            rows = [rec.get("payload") for rec in ld.iter_events(conn, RUNS_STREAM)
                    if isinstance(rec.get("payload"), dict)
                    and str(rec["payload"].get("run_id", "")) == run_id]
        finally:
            conn.close()
        drafts = [_taskbook_page_draft(row) for row in rows if row is not None]
    batch_id = writer.batch_key_run(run_id)
    root = writer.shadow_root()
    state = _batch_settlement_state(root, batch_id, page_policy)
    if state in ("empty", "settled", "grown"):
        return {"batch_id": batch_id, "state": state, "manifest": None}
    return writer.close_batch(root=root, batch_id=batch_id, replay=drafts,
                              by="taskbook", via="taskbook.py", policy=page_policy)


# ── work 精确判重闸（活页账 v2 D 席，spec-page-ledger-v2 §5；用户 2026-12-03
#    「复用入口流量组件——不新增意图/目标/动作三栏」）──
# work_key 三源全取既有面（映射住政策件 [work]，本件只求值）：
#   intent_id ＝ 入口意图原文哈希（一句话目标行的 wk-v1 规范形 sha256 截头；
#               聊天口 intent.received 的意图原文随派单书落在这一行）；
#   goal      ＝ 既有骨架槽位 goal（一句话目标）行原文；
#   action    ＝ 既有骨架槽位 acceptance（验收）节原文。
# 执法点：dispatch 建场前查 work_status（none 放行／active 拒点 run／done 默认拒、
#   显式 rerun_of 才放／conflict 拒并点双方／unknown 退人）；租约 seal 后 emit
#   work_dispatch（fence=lease_id，batch=batch:run:<run_id>，public 恰五键）；
#   collect/cancel 终局 emit work_result（outcome 映射住 [work].outcomes）。
#   goal/action 原文留在入口/派单书——页只带 work_key＋引用，无抽屉无 ops。
#   页写 off（write_mode=legacy_only）＝整闸旁路，旧路一字不变。


def _work_cfg(policy: dict) -> dict:
    """[work] 段现读（装载即验已过；直读兜底仍 fail-closed）。"""
    cfg = policy.get("work")
    if not isinstance(cfg, dict):
        raise PolicyError("政策件缺 [work] 段（work_key 来源映射没写）")
    return cfg


def _work_goal_line(text: str, cfg: dict) -> str:
    """一句话目标行窄提取：含任一标记的首行，取标记之后的原文（剥行首引用记号）。

    窄提取（不取全书）防「无关小改抖动 work_key」；换说法判同交给 wk-v1 normalize。
    """
    for raw in text.splitlines():
        line = raw.strip()
        while line.startswith(">"):
            line = line[1:].lstrip()
        for marker in (str(m) for m in cfg["goal_line_markers"]):
            idx = line.find(marker)
            if idx < 0:
                continue
            return line[idx + len(marker):].strip()
    return ""


def _work_sources(text: str, policy: dict) -> dict:
    """work_key 三源提取（缺项即空串——调用方 fail-closed 退人）。"""
    from page_ledger.work import normalize  # noqa: PLC0415 晚加载：旗 off 零导入成本
    cfg = _work_cfg(policy)
    sections = split_sections(text)
    slot_defs = {str(s.get("id", "")): s for s in policy["skeleton"]["slots"]}
    goal_text = _work_goal_line(text, cfg)
    action_slot = detect_slot(slot_defs[str(cfg["action_slot"])], text, sections)
    action_text = str(action_slot.get("scope", "")) if action_slot.get("present") else ""
    intent_id = ""
    if goal_text:
        digest = hashlib.sha256(
            normalize(goal_text).encode("utf-8")).hexdigest()
        intent_id = (str(cfg["intent_id_prefix"]) + ":"
                     + digest[: int(cfg["intent_id_hex"])])
    return {"intent_id": intent_id, "goal": goal_text, "action": action_text}


def _work_key_of(text: str, policy: dict) -> str:
    """spec 文本 → work_key（三源缺项＝空串，不抛）；结果发射的旧行兜底用。"""
    from page_ledger.work import work_key as page_work_key  # noqa: PLC0415
    sources = _work_sources(text, policy)
    if not all(sources[k] for k in ("intent_id", "goal", "action")):
        return ""
    try:
        return page_work_key(sources["intent_id"], sources["goal"], sources["action"])
    except Exception:  # noqa: BLE001 —— 兜底算号：坏形如实记空，不冒充
        return ""


def _work_related_pages(pages: list[dict], wk: str) -> list[dict]:
    """某 work_key 的相关页（work_dispatch／work_result；按 page_id 排序确定性）。"""
    hits = [p for p in pages
            if p.get("kind") in ("work_dispatch", "work_result")
            and isinstance(p.get("public"), dict)
            and p["public"].get("work_key") == wk]
    hits.sort(key=lambda p: str(p.get("page_id")))
    return hits


def _work_runs_of(related: list[dict]) -> set[str]:
    """相关页 → 涉事 run 清单（work 页 batch=batch:run:<run_id>，从批键反提）。"""
    runs: set[str] = set()
    for page in related:
        bid = str(page.get("batch_id", ""))
        if bid.startswith("batch:run:"):
            runs.add(bid[len("batch:run:"):])
    return runs


def _work_rerun_target(pages: list[dict], wk: str, rerun_of: str) -> dict | None:
    """rerun_of 校验：须指到本 work_key 的一张既有 work_dispatch 页；不对即 None。"""
    target = str(rerun_of or "").strip()
    if not target:
        return None
    for page in pages:
        if (page.get("page_id") == target and page.get("kind") == "work_dispatch"
                and isinstance(page.get("public"), dict)
                and page["public"].get("work_key") == wk):
            return page
    return None


def work_gate(spec_text: str, *, policy: dict, rerun_of: str = "") -> dict | None:
    """派单前 work_status 读数（建场前闸；页账旗 off 或 [work].gate=off ⇒ None＝旁路）。

    返回 {"verdict": "pass"|"reject", "detail": {...}, "emit": {...}|None}：
      none    → pass（emit 上下文随行，seal 后发射用）；
      active  → reject 点 run（work 页批键反提 run_id）与租约；
      done    → 默认拒；显式 rerun_of 指到本 work_key 的既有 work_dispatch 页才放；
      conflict→ reject 并点双方页；
      unknown → reject 退人（读页账红／折叠红／坏形——fail-closed，不静默放行）。
    """
    cfg = _work_cfg(policy)
    if str(cfg.get("gate")) == "off":
        return None
    from page_ledger import writer as page_writer  # noqa: PLC0415 晚加载：旗 off 零导入成本
    from page_ledger.errors import PageLedgerError  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    from page_ledger.work import work_key as page_work_key, work_status  # noqa: PLC0415
    if not page_writer.page_write_enabled():
        return None
    sources = _work_sources(spec_text, policy)
    missing = [k for k in ("intent_id", "goal", "action") if not sources[k]]
    if missing:
        return {"verdict": "reject", "emit": None,
                "detail": {"reason": "work_key 源缺项（fail-closed）——拒派退人"
                                     "（复用既有槽位，不新增三栏）",
                           "missing": missing}}
    try:
        wk = page_work_key(sources["intent_id"], sources["goal"], sources["action"])
    except PageLedgerError as exc:
        return {"verdict": "reject", "emit": None,
                "detail": {"reason": f"work_key 算不出（fail-closed）——退人：{exc}",
                           "status": "unknown"}}
    try:
        root = page_writer.shadow_root()
        page_policy = page_writer.load_policy()
        pages = list(PageStore(root, policy=page_policy).iter_pages())
        status = work_status(pages, wk, page_policy)
    except PageLedgerError as exc:
        return {"verdict": "reject", "emit": None,
                "detail": {"reason": f"work 闸读页账红（fail-closed）——退人：{exc}",
                           "work_key": wk, "status": "unknown"}}
    base = {"work_key": wk, "intent_id": sources["intent_id"],
            "goal": sources["goal"], "action": sources["action"], "status": status}
    emit_ctx = {"work_key": wk, "intent_id": sources["intent_id"],
                "goal": sources["goal"], "action": sources["action"], "rerun_of": ""}
    related = _work_related_pages(pages, wk)
    page_ids = [str(p["page_id"]) for p in related]
    if status == "none":
        return {"verdict": "pass", "detail": dict(base), "emit": emit_ctx}
    if status == "active":
        return {"verdict": "reject", "emit": None,
                "detail": dict(base,
                               reason="同一件活已在跑（work_status=active）——拒派（点 run）",
                               pages=page_ids,
                               runs=sorted(_work_runs_of(related)),
                               leases=sorted({str(p["public"].get("lease_id", ""))
                                              for p in related
                                              if p.get("kind") == "work_dispatch"}))}
    if status == "conflict":
        return {"verdict": "reject", "emit": None,
                "detail": dict(base,
                               reason="同一件活双派并发（work_status=conflict）——拒派并点双方",
                               pages=page_ids)}
    if status == "done":
        target = _work_rerun_target(pages, wk, rerun_of)
        if target is None:
            return {"verdict": "reject", "emit": None,
                    "detail": dict(base,
                                   reason=f"同一件活已收（work_status=done）——默认拒派；"
                                          f"显式 {cfg['rerun_flag']} <既有 work_dispatch 页 id> 才放",
                                   pages=page_ids)}
        emit_ctx["rerun_of"] = str(target["page_id"])
        return {"verdict": "pass", "detail": dict(base, rerun_of=emit_ctx["rerun_of"]),
                "emit": emit_ctx}
    return {"verdict": "reject", "emit": None,
            "detail": dict(base, reason="work_status=unknown——退人（人工对账后重试）",
                           pages=page_ids)}


# ── work 簇路由＋语义候选附注（活页账 v2 G 席，spec-page-ledger-v2 §10）──
# 簇（cluster）：人签「同活并簇」页（conflict_resolved kind，by 必人）只改以后路由——
#   成员 work_key → 拒派并指路 canonical；canonical 未 applied → 放行且派工页随发
#   page:<cluster 页 ID> 引用（发射即施用＝applied）；canonical 已 applied → 不另设闸
#   （D 精确闸照常判，在跑即 active 拒）。判据住 page_ledger/cluster.py，本件只求值。
# 语义候选（work_dedupe）：L2 词族＋L3 塔/眼提名，**只列不判**——输出只进 dispatch
#   报告附注（detail.dedupe／detail.cluster），永不单独否决/合并；塔/眼缺席如实注记，
#   退精确层；unknown 退人。AI 提名不是审计证据，无 cluster 页不产生任何路由效果。
# 页账旗 off＝两附注整面旁路（None），旧路一字不变。


def _cluster_route(wk: str, *, policy: dict) -> dict | None:
    """簇路由读数（D 闸之后求值；判据住 page_ledger/cluster.py）。

    页账旗 off／wk 空＝None 旁路；簇页读红＝reject 退人（fail-closed，unknown 同口）。
    """
    if not wk:
        return None
    from page_ledger import writer as page_writer  # noqa: PLC0415 晚加载：旗 off 零成本
    from page_ledger.cluster import route as cluster_route  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    if not page_writer.page_write_enabled():
        return None
    try:
        root = page_writer.shadow_root()
        page_policy = page_writer.load_policy()
        pages = list(PageStore(root, policy=page_policy).iter_pages())
        return cluster_route(wk, pages, page_policy)
    except Exception as exc:  # noqa: BLE001 —— 簇面红形 fail-closed 退人（不静默放行）
        return {"verdict": "reject",
                "detail": {"reason": f"cluster 路由读红（fail-closed）——退人：{exc}",
                           "work_key": wk, "status": "unknown"},
                "cluster_page_id": None, "applied": False}


def _dedupe_corpus(*, policy: dict, repo: Path, exclude_wk: str) -> tuple[list[dict], str]:
    """既有活语料：运行账 dispatched 行（带 work_key 的）按 spec_path 回读派单书 goal 行。

    原文留在派单书（v2 脱敏口径——页只带 work_key），语义层顺着引用查原件；
    spec 不在/提不出 goal/行装载红的条目如实跳过，不造噪声。返回 (items, 红注记)。
    页账读面（R112.2，读面任何一段不开旧库）：行取自页投影（_load_rows_default，
    缺席即如实注记），work_key 取 work_dispatch 页按 run_id（批键 batch:run:<run_id>）
    联查——构造上每个带 key 的 dispatched 行都有同批派工页（WorkKeyPageProof）。
    """
    ledger = repo / str(policy["runs"]["path"])
    from page_ledger import read as page_read  # noqa: PLC0415 晚加载：旗 off 零成本
    if page_read.read_enabled():
        try:
            rows, problems = _load_rows_default(ledger, policy)
        except PolicyError as exc:
            return [], f"页账该流缺席（语义候选退精确层）：{exc}"
        if problems:
            return [], f"运行账装载红（语义候选退精确层）：{problems[0]}"
        wk_by_run = _dispatch_work_keys_by_run()
    else:
        rows, problems = load_runs(ledger, policy)
        if problems:
            return [], f"运行账装载红（语义候选退精确层）：{problems[0]}"
        wk_by_run = None      # legacy：work_key 在行可选字段里
    cfg = _work_cfg(policy)
    items: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        if row.get("event") != "dispatched":
            continue
        if wk_by_run is not None:
            wk = wk_by_run.get(str(row.get("run_id", "")), "")
        else:
            wk = str(row.get("work_key", "") or "")
        if not wk or wk == exclude_wk or wk in seen:
            continue
        spec_path = Path(str(row.get("spec_path", "")))
        if not spec_path.is_file():
            continue
        try:
            goal = _work_goal_line(spec_path.read_text(encoding="utf-8"), cfg)
        except OSError:
            continue
        if not goal:
            continue
        items.append({"key": wk, "text": goal})
        seen.add(wk)
    return items, ""


def _dispatch_work_keys_by_run() -> dict[str, str]:
    """work_dispatch 页 ⇒ run_id → work_key（批键 batch:run:<run_id> 反解；页账读面专用）。"""
    from page_ledger import writer as page_writer  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    root = page_writer.shadow_root()
    page_policy = page_writer.load_policy()
    out: dict[str, str] = {}
    for page in PageStore(root, policy=page_policy).iter_pages():
        if page.get("kind") != "work_dispatch" or not isinstance(page.get("public"), dict):
            continue
        run_id = str(page.get("batch_id", "")).removeprefix("batch:run:")
        if run_id:
            out.setdefault(run_id, str(page["public"].get("work_key", "")))
    return out


def _dedupe_note(spec_text: str, *, policy: dict, repo: Path,
                 exclude_wk: str = "") -> dict | None:
    """语义候选附注（只列不判；本函数永不抛——设备缺席/红形一律如实注记）。

    exclude_wk＝本单自己的 work_key（D 闸已算出）——语料里剔除，不把自己当候选。
    """
    from page_ledger import writer as page_writer  # noqa: PLC0415 晚加载：旗 off 零成本
    if not page_writer.page_write_enabled():
        return None
    try:
        import work_dedupe  # noqa: PLC0415
        sources = _work_sources(spec_text, policy)
        goal = sources["goal"]
        corpus, corpus_note = _dedupe_corpus(policy=policy, repo=repo,
                                             exclude_wk=exclude_wk)
        note = work_dedupe.assess(goal, corpus)
        if corpus_note:
            note["notes"].insert(0, corpus_note)
        if not goal:
            note["notes"].insert(0, "goal 行缺项——语义候选无从起（退精确层）")
        return note
    except Exception as exc:  # noqa: BLE001 —— 附注面永不阻塞派工（红形如实点名）
        return {"layer": "l2", "query_terms": [], "candidates": [], "judged": False,
                "notes": [f"语义候选器红（如实记，不阻塞派工）："
                          f"{type(exc).__name__}: {exc}"]}


def _work_dispatch_draft(emit_ctx: dict, *, lease_row: dict, run_id: str, ts: str,
                         policy: dict) -> dict:
    """work_dispatch 页草稿（public 恰五键；fence 取租约行声明格；同输入同字节）。"""
    from page_ledger import writer  # noqa: PLC0415
    cfg = _work_cfg(policy)
    wk = str(emit_ctx["work_key"])
    fence = str(lease_row.get(str(cfg["fence_source"]), "") or "").strip()
    if not fence:
        raise PolicyError(f"work_dispatch 发不出：租约行缺 fence 源格"
                          f"（[work].fence_source={cfg['fence_source']!r}）——拒派")
    lease_id = str(lease_row.get("lease_id", "") or "")
    refs = [f"lease:{lease_id}"]
    rerun_of = str(emit_ctx.get("rerun_of") or "").strip()
    if rerun_of:
        refs.append(f"page:{rerun_of}")
    # G 席簇施用引用（spec-page-ledger-v2 §10）：canonical 派工页随发 page:<cluster
    # 页 ID>——存在此后代引用即 applied。无簇路由时缺省无此键，页字节与 D 原形同。
    cluster_page_id = str(emit_ctx.get("cluster_page_id") or "").strip()
    if cluster_page_id:
        refs.append(f"page:{cluster_page_id}")
    status = str(cfg["dispatch_status"])
    return {
        "kind": "work_dispatch",
        "entity_key": wk,
        "semantic_key": {"work_key": wk},
        "decision": {"work_key": wk, "lease_id": lease_id, "fence": fence,
                     "status": status},
        "payload": {"work_key": wk, "intent_id": str(emit_ctx["intent_id"]),
                    "lease_id": lease_id, "fence": fence, "status": status},
        "refs": refs,
        "by": str(cfg["by"]),
        "via": str(cfg["via"]),
        "batch_id": writer.batch_key_run(run_id),
        "ts": ts,
    }


def _work_emit_dispatch(emit_ctx: dict, *, lease_row: dict, run_id: str, ts: str,
                        policy: dict) -> dict:
    """租约 seal 后 emit work_dispatch 页（失败即抛，不吞——调用方回滚）。"""
    from page_ledger import writer  # noqa: PLC0415
    draft = _work_dispatch_draft(emit_ctx, lease_row=lease_row, run_id=run_id,
                                 ts=ts, policy=policy)
    # R115.3：旁路发射面不过四流前置校验——政策件与授权关同走模式缝（同源判生产对）。
    page_policy = writer._mode_policy_doc()
    return writer.emit(root=writer.shadow_root(), policy=page_policy, **draft)


def _work_key_from_spec_row(d: dict, policy: dict) -> str:
    """旧行兜底：按派单行 spec_path 现算 work_key（spec 不在/提不出＝空串，不抛）。"""
    spec_path = Path(str(d.get("spec_path", "")))
    if not spec_path.is_file():
        return ""
    try:
        return _work_key_of(spec_path.read_text(encoding="utf-8"), policy)
    except OSError:
        return ""


def _work_result_draft(d: dict, outcome: str, *, commit: str, dispatch_page_id: str,
                       ts: str, policy: dict) -> dict:
    """work_result 页草稿（public 恰四键：work_key/outcome/result_ref/commit）。"""
    from page_ledger import writer  # noqa: PLC0415
    cfg = _work_cfg(policy)
    wk = str(d.get("work_key", ""))
    run_id = str(d.get("run_id", ""))
    result_ref = f"commit:{commit}" if commit else f"run:{run_id}"
    refs = [f"page:{dispatch_page_id}"] if dispatch_page_id else []
    if commit:
        refs.append(f"commit:{commit}")
    return {
        "kind": "work_result",
        "entity_key": wk,
        "semantic_key": {"work_key": wk},
        "decision": {"work_key": wk, "outcome": outcome, "result_ref": result_ref},
        "payload": {"work_key": wk, "outcome": outcome,
                    "result_ref": result_ref, "commit": commit},
        "refs": refs,
        "by": str(cfg["by"]),
        "via": str(cfg["via"]),
        "batch_id": writer.batch_key_run(run_id),
        "ts": ts,
    }


def _work_emit_result(d: dict, event: str, *, ts: str, policy: dict,
                      commit: str = "") -> dict | None:
    """终局运行行 → work_result 页（outcome 映射住 [work].outcomes；失败即抛）。

    - 事件不在映射内（如 P-227「按分支产物续收」的留痕 expired 行）＝不落结果页
      ——一单恰一张结果页，不造「同活并发异 outcome」的假冲突；
    - 幂等守卫：同 work_key 已有同 outcome 结果页＝跳过（补办收稿不双计）；
    - work_key 取派单行随跑的可选字段；旧行（闸上线前/闸旁路的派单）没有则按
      spec 现算兜底，仍提不出＝**跳过不落页**（该单在页账里本无 work 身份——
      无 work_dispatch 页即无结果页可落；不阻塞旧账的 collect/cancel）。
    """
    from page_ledger import writer  # noqa: PLC0415
    from page_ledger.errors import PageLedgerError  # noqa: PLC0415
    from page_ledger.store import PageStore  # noqa: PLC0415
    if not writer.page_write_enabled():
        return None
    cfg = _work_cfg(policy)
    outcomes = {str(k): str(v) for k, v in (cfg.get("outcomes") or {}).items()}
    if str(event) not in outcomes:
        return None
    wk = str(d.get("work_key", "") or "")
    if not wk:
        wk = _work_key_from_spec_row(d, policy)
    if not wk:
        return None  # 闸前旧单：无 work 身份即无页可收口（不阻塞旧路 collect/cancel）
    outcome = outcomes[str(event)]
    root = writer.shadow_root()
    page_policy = writer._mode_policy_doc()   # R115.3：与授权关同源（同上）
    pages = list(PageStore(root, policy=page_policy).iter_pages())
    for page in pages:
        if (page.get("kind") == "work_result"
                and isinstance(page.get("public"), dict)
                and page["public"].get("work_key") == wk
                and page["public"].get("outcome") == outcome):
            return None  # 幂等：同 outcome 已落页（补办收稿不双计）
    run_batch = writer.batch_key_run(str(d.get("run_id", "")))
    dispatch_page_id = ""
    for page in pages:
        if (page.get("kind") == "work_dispatch"
                and isinstance(page.get("public"), dict)
                and page["public"].get("work_key") == wk
                and page.get("batch_id") == run_batch):
            dispatch_page_id = str(page["page_id"])
    draft = _work_result_draft(d, outcome, commit=commit,
                               dispatch_page_id=dispatch_page_id, ts=ts,
                               policy=policy)
    try:
        return writer.emit(root=root, policy=page_policy, **draft)
    except PageLedgerError as exc:
        raise PolicyError(f"work_result 页发射红（fail-closed）——退人：{exc}") from exc


def _work_dispatch_rollback(*, lease_mod, lease_policy, lease_id: str, repo: Path,
                            wt_dir: Path, rec_dir: Path, br: str, pid: int,
                            out_path: Path, reason: str) -> dict:
    """work_dispatch 发射红回滚：取消租约→终止会话→拆场删分支——不留半行。

    各步 best-effort 不互相阻断（页账整体坏形时租约取消页也写不出——如实记，
    租约 sweep 兜底；会话不在场＝无需终止）。回滚读数随拒派 detail 点名。
    """
    steps: list[str] = []
    try:
        lease_mod.cancel(lease_id, policy=lease_policy, repo=repo, reason=reason)
        steps.append("租约已取消")
    except lease_mod.LeaseError as exc:
        steps.append(f"租约取消红（sweep 兜底）：{exc}")
    proc = _SESSIONS.pop(str(out_path), None)
    if proc is not None:
        try:
            proc.terminate()
            steps.append("会话已终止")
        except OSError as exc:
            steps.append(f"会话终止红：{exc}")
    else:
        try:
            pid_n = int(pid)
        except (TypeError, ValueError):
            pid_n = 0
        if pid_n > 0:  # pid≤0（替身会话/未起会话）不发信号——os.kill(0) 会误伤整个进程组
            try:
                os.kill(pid_n, signal.SIGTERM)
                steps.append("会话已终止（按 pid）")
            except OSError as exc:
                steps.append(f"会话终止红：{exc}")
        else:
            steps.append("会话不在场（无需终止）")
    shutil.rmtree(wt_dir, ignore_errors=True)
    shutil.rmtree(rec_dir, ignore_errors=True)
    _git(["worktree", "prune"], repo)   # 已拆工地的 git 记录先清，分支才删得掉
    code, out = _git(["branch", "-D", br], repo)
    steps.append("工地已拆" if not Path(wt_dir).exists() else "工地拆除红（手工清）")
    if code == 0:
        steps.append("分支已删")
    elif "not found" in out:
        # 租约取消（cancel.remove_worktree/delete_branch）已顺手清场删分支——不在场＝清
        steps.append("分支已不在场（租约取消已清）")
    else:
        steps.append("分支删除红（手工清）")
    return {"steps": steps}


def read_pages_for_stream(stream: str) -> list[dict]:
    """只读投影：SIH_LEDGER_HOME 页集合里流 stream（taskbook-runs）的行。

    默认读面不切换（读分流见 _load_rows_default）——只供测试与一致对表用。
    """
    from page_ledger import writer  # noqa: PLC0415
    return writer.read_pages_for_stream(writer.shadow_root(), stream)


# ── 默认读面分流（v2 A2，spec-page-ledger-v2 §4；缺省 off＝旧路一字不变） ──
def _page_read_rows_or_red(stream: str) -> list[dict] | None:
    """旗开时的页账行：有页→行投影（ops 缺项红）；页根缺席/流空→None（影子回退）。"""
    from page_ledger import read as page_read  # noqa: PLC0415
    from page_ledger.errors import PageLedgerError  # noqa: PLC0415
    if not page_read.read_enabled():
        return None
    try:
        root = page_read.page_root()
        return page_read.rows_if_available(root, stream)
    except PageLedgerError as exc:
        raise PolicyError(f"页账读源红（fail-closed）：{exc}") from exc


def _runs_ledger(policy: dict) -> Path:
    """运行账默认位：政策给的**登记串**经键表解析（按键取位，不手拼仓根）。

    解析口径与统一入口（sih／gates／guide）同一读法（``cli_registry`` 家族）：
    登记串对不上任何逻辑键即红（失败关闭，不回退成「仓根＋串」）。
    """
    return PATHS.resolve_declared(str(policy["runs"]["path"]))


def _load_rows_default(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """运行账默认读法：read_mode=legacy（缺省）＝旧路一字不变（含退役标记不问）。

    read_mode=page_ledger ⇒ 只读页投影（public＋本机工作台 ops；ops 缺项红退人），
    **一次都不打开旧库文件**——影子回退分支已删（R102.1）：页账该流缺席＝明报红，
    不回退旧库、不看退役标记。只在档案里才有的行走页账自己的档案面。
    """
    if _is_default_runs_path(path, policy):
        from page_ledger import read as page_read  # noqa: PLC0415
        if page_read.read_enabled():
            rows = _page_read_rows_or_red("taskbook-runs")
            if rows is not None:
                return rows, []
            raise PolicyError(
                "页账该流缺席（taskbook-runs）：页账读面不回退旧库（R102.1）——"
                "法源 read_mode=page_ledger 时只认页账；先切正（migrate/freeze）或改法源")
    return load_runs(path, policy)


def _ledgerdb():
    """装载台账底座（py/ledgerdb.py·S1）——执行根只求值，判据住 ledger-policy.toml。"""
    if str(ROOT / "py") not in sys.path:
        sys.path.insert(0, str(ROOT / "py"))
    import ledgerdb  # noqa: PLC0415 —— 晚加载：底座不反向依赖本件
    return ledgerdb


def _is_default_runs_path(path: Path, policy: dict) -> bool:
    """默认账判定：本仓默认运行账（ROOT/policy["runs"].path）⇒ 走 SQLite 流 taskbook-runs。

    其余路径仍走文件读法：显式临时路径（既有考题的临时账夹具）零改；他仓账不混进本仓流
    （流是本仓账的声明，跨仓 dispatch/collect 的账仍落他仓自己的文件）。
    """
    try:
        default = (ROOT / str(policy["runs"]["path"])).resolve()
        return Path(path).resolve() == default
    except OSError:
        return False


def _runs_db(policy: dict, *, for_write: bool = True):
    """开台账库——库路现读政策件（环境变量 SIH_LEDGER_DB 优先，缺省落用户家目录）。

    `for_write=False`＝读路径：只核验表在位，不建表不升级（R97.5②）。
    """
    ld = _ledgerdb()
    pol = ld.load_policy()
    conn = ld.connect(None, pol)
    ld.init_db(conn, for_write=for_write)
    return conn, ld, pol


def _ensure_legacy_imported(conn, ld, pol, legacy_path: Path) -> dict | None:
    """旧账自动导入（幂等）：流为空且旧账文件在盘 ⇒ import_legacy；已导过则不重复导。

    旧账原件一字不改（只作导入源与只读史）；导入行 origin="legacy"、行序即 legacy_line。
    """
    if ld.count_events(conn, RUNS_STREAM) > 0:
        return None
    src = Path(legacy_path)
    if not src.is_file():
        return None
    return ld.import_legacy(conn, RUNS_STREAM, src, pol)


def _load_runs_db(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """从台账库读运行账（默认账）——装载即验与文件面同一闭集（校验不放宽）。"""
    runs = policy["runs"]
    fields = list(runs["fields"])
    optional = _runs_optional_fields(policy)
    conn, ld, pol = _runs_db(policy, for_write=False)   # 读路径：只核验表在位（R97.5②）
    try:
        _ensure_legacy_imported(conn, ld, pol, path)
        events = list(ld.iter_events(conn, RUNS_STREAM))
    finally:
        conn.close()
    rows: list[dict] = []
    problems: list[str] = []
    for i, ev in enumerate(events, start=1):
        row = ev.get("payload")
        if not isinstance(row, dict):
            problems.append(f"第 {i} 行不是对象")
            continue
        extra = sorted(set(row) - set(fields) - set(optional))
        missing = sorted(set(fields) - set(row))
        if extra:
            problems.append(f"第 {i} 行多键 {extra}（字段闭集）")
        if missing:
            problems.append(f"第 {i} 行缺键 {missing}")
        if row.get("event") not in runs["events"]:
            problems.append(f"第 {i} 行事件越闭集 {runs['events']}：{row.get('event')!r}")
        rows.append(row)
    return rows, problems


def load_runs(path: Path, policy: dict) -> tuple[list[dict], list[str]]:
    """装载运行账并即验（越型事件／多键／缺键＝红单；可选字段缺省不红）。

    默认账（本仓 policy["runs"].path）走 SQLite 流 taskbook-runs；显式临时路径走文件。
    """
    if _is_default_runs_path(path, policy):
        return _load_runs_db(Path(path), policy)
    runs = policy["runs"]
    fields = list(runs["fields"])
    optional = _runs_optional_fields(policy)
    rows: list[dict] = []
    problems: list[str] = []
    if not path.exists():
        return rows, problems
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {i} 行不是 JSON（{exc}）")
            continue
        if not isinstance(row, dict):
            problems.append(f"第 {i} 行不是对象")
            continue
        extra = sorted(set(row) - set(fields) - set(optional))
        missing = sorted(set(fields) - set(row))
        if extra:
            problems.append(f"第 {i} 行多键 {extra}（字段闭集）")
        if missing:
            problems.append(f"第 {i} 行缺键 {missing}")
        if row.get("event") not in runs["events"]:
            problems.append(f"第 {i} 行事件越闭集 {runs['events']}：{row.get('event')!r}")
        rows.append(row)
    return rows, problems


def append_run_event(draft: dict, path: Path, policy: dict) -> dict:
    """追加一行运行账（字段闭集越型即拒；可选字段缺省合法；只追加，不改历史行）。

    默认账 ⇒ 追加进 SQLite 流 taskbook-runs（事务排队，并行派工/收稿不撞文件）；
    显式临时路径 ⇒ 旧文件追加（既有考题零改）。旧账文件本身一字不改（只读史）。
    只写页形态（R98.5，默认账形）：不发旧库——行只落页，不开库不导旧账。

    配对护栏（2c）：页写开（双写或只写页）且页根已设时，先核「库↔页根同属一对」，
    错配在任何行写入之前就拒（2026-12-07T10:22Z 的根因；判据住政策件 [page.production]）。
    """
    from page_ledger import pairing  # noqa: PLC0415 晚加载：双写 off 时零导入成本
    # 写页前置校验（R97.5①）：**在动库之前**（_runs_db 开库之前）核页根在位可写——
    # 半截写的老形态是「行先落库、随后发页失败」。
    from page_ledger import writer as _writer  # noqa: PLC0415 晚加载：开关 off 时零导入成本
    _writer.precheck_page_write()
    pairing.guard_ledger_write()
    runs = policy["runs"]
    fields = list(runs["fields"])
    allowed = set(fields) | set(_runs_optional_fields(policy))
    extra = sorted(set(draft) - allowed)
    missing = sorted(set(fields) - set(draft))
    if extra or missing:
        raise PolicyError(f"运行账行字段越闭集：多键 {extra}／缺键 {missing}（须 {fields}）")
    if draft.get("event") not in runs["events"]:
        raise PolicyError(f"运行账事件越闭集 {runs['events']}：{draft.get('event')!r}")
    if _is_default_runs_path(path, policy):
        if _writer.page_only_write_enabled():
            # 只写页账（R98.5）：派工行只发页——不开旧库；批号只由行内容派生
            # （batch_key_run 取 run_id），终局收口只认页账自己（replay=None）。
            _page_ledger_emit_taskbook(draft)
            return draft
        conn, ld, pol = _runs_db(policy)
        try:
            _ensure_legacy_imported(conn, ld, pol, Path(path))
            ts = str(draft.get("ts") or "")
            ld.append_event(conn, RUNS_STREAM, str(draft.get("event")),
                            str(draft.get("run_id") or ""), payload=draft,
                            ts=ts or None, policy=pol)
            _page_ledger_emit_taskbook(draft)
        finally:
            conn.close()
        return draft
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(draft, ensure_ascii=False) + "\n")
    return draft


def failure_circuit(spec_sha: str, *, policy: dict, repo: Path) -> dict:
    """失败熔断读数：同 spec_sha256 的历史失败数（只数 expired）＋阈值现读。

    失败＝expired 事件（超时／断流／零产物）。collected（红）与 merged **不算失败**；
    走了 P-227「分支有提交→按分支产物续收」而后又 merged 的那一单，其 expired 只是
    留痕（那单最终做成了），不计失败。

    返回 {"failures": N, "threshold": M, "tripped": bool, "failed_run_ids": [...]}；
    阈值现读政策件 [dispatch].failure_circuit_max（代码零字面量）；账坏即红（fail-closed）。
    """
    threshold = int(policy["dispatch"].get("failure_circuit_max", 0) or 0)
    ledger = Path(repo) / str(policy["runs"]["path"])
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        raise PolicyError("运行账装载红（越型事件／缺字段）——熔断读数不可信："
                          + "；".join(problems[:3]))
    merged_runs = {str(r.get("run_id", "")) for r in rows if str(r.get("event")) == "merged"}
    failed: list[str] = []
    for r in rows:
        if str(r.get("event")) != "expired":
            continue
        if str(r.get("spec_sha256", "")) != spec_sha:
            continue
        rid = str(r.get("run_id", ""))
        if rid in merged_runs:
            continue
        failed.append(rid)
    return {"failures": len(failed), "threshold": threshold,
            "tripped": threshold > 0 and len(failed) >= threshold,
            "failed_run_ids": failed}


def summarize_runs(rows: list[dict], policy: dict) -> dict:
    """重放汇总：按事件型计数＋逐单读数（现算，不抄）。"""
    by_event: dict[str, int] = {}
    for ev in policy["runs"]["events"]:
        by_event[ev] = 0
    per_run: dict[str, dict] = {}
    for row in rows:
        ev = str(row.get("event", ""))
        by_event[ev] = by_event.get(ev, 0) + 1
        rid = str(row.get("run_id", ""))
        entry = per_run.setdefault(rid, {"run_id": rid, "events": [], "branch": row.get("branch", ""),
                                         "backend": row.get("backend", ""),
                                         "worktree": row.get("worktree", ""),
                                         "spec_path": row.get("spec_path", ""),
                                         "model": row.get("model", ""),
                                         "model_snapshot": row.get("model_snapshot", "")})
        entry["events"].append(ev)
    return {"rows": len(rows), "by_event": by_event, "runs": list(per_run.values())}


# —— 会话面（后端子进程：形状复用红蓝，异步起，起完即返回 run-id）——
def _default_session_runner(argv: list[str], cwd: Path, out_path: Path,
                            err_path: Path, pass_fds: tuple[int, ...] = ()) -> int:
    """真起后端会话（异步子进程）——返回 pid；输出落盘，收稿归 collect。"""
    out_fh = open(out_path, "w", encoding="utf-8")
    err_fh = open(err_path, "w", encoding="utf-8")
    # P0-3（秘密边界）：子进程环境由派单面备好（长期钥匙已洗掉，只留短期资格）。
    env = _SESSION_ENV.pop(str(out_path), None)
    try:
        proc = subprocess.Popen(argv, cwd=str(cwd), stdout=out_fh, stderr=err_fh,
                                stdin=subprocess.DEVNULL, env=env, pass_fds=pass_fds)
    finally:
        out_fh.close()
        err_fh.close()
    _SESSIONS[str(out_path)] = proc
    return proc.pid


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


# —— P0-3（秘密边界）：钥匙托管口径（宿主侧持钥匙；代理侧不持长期钥匙）——
#   禁拷表：政策件 [dispatch.secret_boundary].deny_copy ＋ 席位薄政策声明的接入件
#   落点（keys_rel）——法源侧说私密，代码就一律不拷进工区。
#   子进程环境：见 `child_env`（A 路＝外部后端用自有凭据；本仓钥匙洗出去，
#   死令牌不发——发了也没人兑）。
_SESSION_ENV: dict[str, dict] = {}     # out_path → 子进程环境（派单面用）


def _seat_keys_rel() -> str:
    """接入件（钥匙件）落点——现读席位薄政策（法源侧；代码零字面量）。"""
    path = ROOT / "core" / "law" / "seat-policy.toml"
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    return str(((doc.get("schema") or {}).get("keys_rel")) or "")


def plan_local_copies(cfg: dict, src_root: Path) -> list[str]:
    """建场拷贝计划：政策件清单 ∩ 在场件 − **禁拷件**（P0-3：钥匙件不进工区）。"""
    sb = dict((cfg or {}).get("secret_boundary") or {})
    denied = {str(x) for x in (sb.get("deny_copy") or [])}
    keys_rel = _seat_keys_rel()
    if keys_rel:
        denied.add(str(keys_rel))
    out: list[str] = []
    for rel in (cfg or {}).get("copy_local_files") or []:
        rel = str(rel)
        if rel in denied:
            continue
        if not (Path(src_root) / rel).is_file():
            continue
        out.append(rel)
    return out


def _provider_key_env_names() -> list[str]:
    """在册 provider 的钥匙变量名（现读 runtime/agents/providers.toml；只读名不读值）。"""
    path = ROOT / "runtime" / "agents" / "providers.toml"
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    out: list[str] = []
    for row in (doc.get("provider") or {}).values():
        name = str((row or {}).get("api_key_env") or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def _host_provider_keys() -> dict[str, str]:
    """宿主侧 provider 钥匙面（scope＝provider 名 → 钥匙原文；只在宿主内存）。

    A 路下**不外发**：外部后端用自有凭据——本仓的钥匙只留在宿主侧 broker 面。
    """
    path = ROOT / "runtime" / "agents" / "providers.toml"
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    out: dict[str, str] = {}
    for name, row in (doc.get("provider") or {}).items():
        env_name = str((row or {}).get("api_key_env") or "").strip()
        if not env_name:
            continue
        value = str(os.environ.get(env_name) or "").strip()
        if value:
            out[str(name)] = value
    return out


def child_env(cfg: dict, base_env: dict | None = None, *,
              keys: dict | None = None, backend: str = "") -> dict:
    """代理子进程环境：**洗掉本仓自有的长期钥匙变量**（A 路：不注入任何钥匙）。

    A 路（`route = "external-own-credentials"`）：外部 CLI 用**它自己的**凭据
    认证——本仓不替它注入钥匙，**也不发不可兑换的死令牌**（发了没人兑＝假安全）。
    本仓只负责把自己那把钥匙**洗出**子进程环境。

    洗哪些（判据现读，代码零字面量）：
      ① 本仓自有变量族（`scrub_env_patterns`，fnmatch 口径）；
      ② 本仓老路单钥匙（`scrub_extra_env`）；
      ③ provider 名录里的钥匙变量名（`api_key_env`，现读 runtime/agents/providers.toml）
         ——**除非**该后端在 `backend_own_env` 里声明它自有：那把钥匙是后端自己
         认证用的（洗了它就登不上）；**这就是「本仓的钥匙」与「后端自有凭据」的
         区分口径**（判据在件里，码不猜）。
      ④ 本仓短效资格变量（`capability_env`）——A 路下它**必须不在**子进程里。
    """
    sb = dict((cfg or {}).get("secret_boundary") or {})
    env = dict(os.environ if base_env is None else base_env)
    own = {str(x) for x in (sb.get("backend_own_env") or {}).get(str(backend or ""), [])}
    patterns = [str(x) for x in (sb.get("scrub_env_patterns") or [])]
    extra = [str(x) for x in (sb.get("scrub_extra_env") or [])]
    if str(sb.get("key_env_scrub") or "") == "auto":
        extra += _provider_key_env_names()
    for name in list(extra):
        if name and name not in own:
            env.pop(name, None)
    for name in list(env):
        if name in own:
            continue
        if any(fnmatch.fnmatch(name, pat) for pat in patterns if pat):
            env.pop(name, None)
    cap_env = str(sb.get("capability_env") or "")
    if cap_env and not bool(sb.get("inject_capability")):
        env.pop(cap_env, None)          # A 路：死令牌不发（发了也没人兑）
    return env


def dispatch(spec_path: Path, *, policy: dict, backend: str, seat: str = "",
             branch: str | None = None, repo_dir: Path | None = None,
             type_override: str | None = None, model: str = "",
             runner=None, prober=None, timeout: int | None = None,
             backend_policy_path: Path | None = None,
             rerun_of: str = "") -> dict:
    """派一单：lint 硬闸 → work 判重闸 → 建场 → 异步起后端会话 → 落账 dispatched。

    返回 {"status": "ok"|"reject", "detail": {...}}；reject 时 detail 带逐条点名。
    rerun_of：done 态放行的显式旗（须指到本 work_key 的既有 work_dispatch 页 id）。
    """
    repo = Path(repo_dir).resolve() if repo_dir else ROOT
    cfg = policy["dispatch"]
    spec_path = Path(spec_path)
    if not spec_path.is_file():
        return {"status": "reject", "detail": {"reason": "spec 不在场", "path": str(spec_path)}}
    text = spec_path.read_text(encoding="utf-8")
    spec_sha = _sha256_text(text)

    # ⓪ 失败熔断闸（先红后绿批一）：同一 spec 连续失败到阈值即拒派。
    #   只数 expired（超时／断流／零产物）——collected 红或 merged 不算失败。
    #   阈值现读政策件 [dispatch].failure_circuit_max（代码零字面量）。
    #   执法点在建场**之前**：熔断命中则不建场、不起会话、不落 dispatched 账。
    circuit = failure_circuit(spec_sha, policy=policy, repo=repo)
    if circuit["tripped"]:
        return {"status": "reject",
                "detail": {"reason": f"失败熔断：同一 spec 已失败 {circuit['failures']} 次"
                                     f"（阈值 {circuit['threshold']}）——拒派（不建场）",
                           "spec_sha256": spec_sha,
                           "failures": circuit["failures"],
                           "threshold": circuit["threshold"],
                           "failed_run_ids": circuit["failed_run_ids"]}}

    # ① lint 硬闸（一期是报告制，二期升级为硬闸——红即拒派并点名）
    override = type_override if type_override is not None else (
        str(cfg.get("lint_type_override") or "") or None)
    lint_res = lint(policy, text, override)
    n_red = len(lint_res["violations"])
    limit = int(cfg.get("lint_violation_limit", 0))
    if str(cfg.get("lint_gate")) == "hard" and n_red > limit:
        return {"status": "reject",
                "detail": {"reason": f"lint 红 {n_red} 条（硬闸）——拒派", "count": n_red,
                           "type": lint_res["type"], "how": lint_res["how"],
                           "violations": lint_res["violations"]}}

    # ② 后端闭集（引红蓝的那件——单一事实源；越型即拒，不静默降级）
    redblue = _import_redblue()
    bp = Path(backend_policy_path) if backend_policy_path else (
        ROOT / str(cfg["backend_source"]))
    rb_doc = redblue.load_policy(bp)
    be = rb_doc.get(str(cfg.get("backend_section", "backend")), {})
    kinds = list(be.get("kinds", []))
    if backend not in kinds:
        return {"status": "reject",
                "detail": {"reason": f"后端 {backend!r} 越闭集 {kinds}（不许静默降级）"}}

    # ③ 探活（后端不在场即拒——不建场、不冒充）
    prober = prober or redblue.default_prober
    probe_argv = [str(t) for t in be.get("probe", {}).get(backend, [])]
    if probe_argv:
        prc, pout, perr = prober(probe_argv)
        if prc != 0:
            return {"status": "reject",
                    "detail": {"reason": "后端不在场（探活红）——拒派",
                               "probe": probe_argv, "stderr": (perr or "")[-300:]}}

    # ③之二 work 精确判重闸（spec-page-ledger-v2 §5：建场前查 work_status——
    #   none 放行／active 拒点 run／done 默认拒、显式 rerun_of 才放／conflict 拒并点
    #   双方／unknown 退人。页账旗 off＝None＝旁路，旧路一字不变。）
    gate = work_gate(text, policy=policy, rerun_of=str(rerun_of or ""))
    # ③之三 G 席附注与簇路由（spec-page-ledger-v2 §10；页账旗 off＝整面旁路）：
    #   语义候选只列不判进报告附注；簇路由在 D 闸之后——成员拒派指路 canonical，
    #   canonical 未 applied 放行且派工页随发 cluster 引用，已 applied 不另设闸。
    wk_of_gate = ""
    if gate is not None:
        wk_of_gate = str((gate.get("emit") or {}).get("work_key")
                         or gate.get("detail", {}).get("work_key") or "")
    route = _cluster_route(wk_of_gate, policy=policy)
    dedupe = _dedupe_note(text, policy=policy, repo=repo, exclude_wk=wk_of_gate)
    if gate is not None and gate.get("verdict") == "reject":
        detail = dict(gate["detail"])
        if route is not None:
            rdetail = route.get("detail") or {}
            if rdetail.get("status") == "cluster-member":
                detail["cluster"] = {key: rdetail[key]
                                     for key in ("cluster_page_id", "canonical",
                                                 "relation") if key in rdetail}
            elif rdetail.get("reason") and rdetail.get("status") == "unknown":
                detail["cluster"] = {"note": str(rdetail["reason"])}
        if dedupe is not None:
            detail["dedupe"] = dedupe
        return {"status": "reject", "detail": detail}
    if route is not None and route.get("verdict") == "reject":
        detail = dict(route.get("detail") or {"reason": "cluster 路由拒——退人"})
        if dedupe is not None:
            detail["dedupe"] = dedupe
        return {"status": "reject", "detail": detail}
    if route is not None and route.get("cluster_page_id") \
            and isinstance(gate.get("emit"), dict):
        # canonical 未 applied：派工页随发 page:<cluster 页 ID>——发射即施用（applied）。
        gate["emit"]["cluster_page_id"] = str(route["cluster_page_id"])

    # ④ 建场：从 base 分支最新起 worktree＋分支
    base = str(cfg["base_branch"])
    main_wt = _main_worktree(repo, base)
    clean, dirty_paths, clean_reason = main_clean_check(
        main_wt, policy, exempt_paths=_spec_relpath(spec_path, main_wt))
    if not clean:
        # 主编排口味裁定（2026-11-16）：dispatch 建场不碰主检出工作区，脏面只警告
        # 不拒派——硬闸归 collect（合并前）那道。并行会话在途不再阻塞派单。
        print(f"  ⚠ 主检出有未提交改动（不阻塞派单，collect 合并前须清）：{clean_reason}")
        print(f"    脏面：{dirty_paths}")
    slug = _slug_from_text(text, cfg)
    br = str(branch) if branch else (str(cfg["branch_prefix"]) + slug)
    # worktree 目录名跟着分支尾段走（分支名由标题 slug 派生或 --branch 指定——
    # 两种情形下目录名都跟分支尾段一致，不出现「目录叫 A、分支叫 B」的拧巴）。
    slug = br.rsplit("/", 1)[-1] if "/" in br else slug
    code, _ = _git(["rev-parse", "--verify", f"refs/heads/{br}"], repo)
    if code == 0:
        return {"status": "reject",
                "detail": {"reason": f"分支已在场：{br}——换 --branch 或改标题（不静默换名）"}}
    wt_dir = Path(str(cfg["worktree_root_template"]).format(
        main_parent=str(main_wt.parent), main_basename=main_wt.name, slug=slug)) / str(
        str(cfg["worktree_dir_template"]).format(
            main_parent=str(main_wt.parent), main_basename=main_wt.name, slug=slug))
    if wt_dir.exists():
        return {"status": "reject",
                "detail": {"reason": f"worktree 路径已在场：{wt_dir}"}}
    # ④之一 租约预检（排他 LSE-01／押金 LSE-06）——先判后建场：不许先建了工地再拒签。
    lease_mod = _import_lease()
    try:
        lease_policy = lease_mod.load_policy()
        lease_mod.precheck(branch=br, policy=lease_policy, repo=repo)
    except lease_mod.LeaseError as exc:
        return {"status": "reject",
                "detail": {"reason": f"租约闸红——拒派（建场前）：{exc}"}}
    code, out = _git(["worktree", "add", "-b", br, str(wt_dir), base], repo)
    if code != 0:
        return {"status": "reject",
                "detail": {"reason": "建场失败（git worktree add 红）", "git": out[-400:]}}
    # P-225：**施工前**冻结真建场基线（旧实现是在施工代理跑完后才读 HEAD，
    # 把「完工 HEAD」误当基线——已合并旧活因此无法补办验收）。这个值同时
    # 写进派单账 note 与租约 sealed 行，两账可对表。
    site_base_code, site_base_out = _git(["rev-parse", "HEAD"], wt_dir)
    if site_base_code != 0:
        return {"status": "reject",
                "detail": {"reason": "建场后读不出真基线——拒派（不落半行账）",
                           "git": site_base_out[-200:]}}
    site_base = site_base_out.strip()

    # ⑤ 机器本地件（存在才拷——清单闭集住政策件；**禁拷件不进工区**：P0-3 钥匙件）
    copied: list[str] = []
    for rel in plan_local_copies(cfg, main_wt):
        src = main_wt / str(rel)
        dst = wt_dir / str(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(str(rel))

    # ⑥ 喂书起会话（异步：起完即返回 run-id，不阻塞等待）
    discipline = "\n".join(f"{i}. {ln}" for i, ln in enumerate(cfg["discipline_lines"], 1))
    prompt = (text.rstrip() + f"\n\n## 执行纪律（本单 {len(cfg['discipline_lines'])} 条，照做）\n\n"
              + discipline + "\n")
    model = model or str(be.get("model_default", ""))
    # 施工超时现读 taskbook 政策件（30 分钟）；红蓝后端原 600s 缺省不动。
    tmo = int(timeout or cfg.get("timeout_seconds", be.get("timeout_seconds", 600)))
    argv = redblue.build_argv(be["spec"][backend], cwd=str(wt_dir), model=model,
                              timeout=tmo, prompt=prompt, policy=rb_doc)
    spec_sha = _sha256_text(text)
    run_id = _new_run_id(spec_sha)
    rec_dir = repo / str(policy["runs"]["recording_dir"]) / run_id
    rec_dir.mkdir(parents=True, exist_ok=True)
    # mcode 施工必须流式留痕：text 模式超时时 stdout 常被缓冲成 0 字节，
    # 只剩通用 stderr，既看不到进度，也无法诊断。stream-json＋diagnostics-dir
    # 让超时前的工具调用/思考/测试输出可回放；diagnostics 目录必须新鲜。
    diagnostics_dir = ""
    if backend == "mcode-exec":
        diagnostics_dir = str(rec_dir / "diagnostics")
        argv = ([argv[0], argv[1], "--output-format", "stream-json",
                 "--diagnostics-dir", diagnostics_dir] + argv[2:])
    out_path = rec_dir / "session.stdout.txt"
    err_path = rec_dir / "session.stderr.txt"
    # AGT-45：派单前拿施工位；满位即拒，不建会话、不落 dispatched。
    conc = _import_concurrency()
    try:
        conc_policy = conc.load_policy()
        conc_slot = conc.acquire("construction", repo, conc_policy)
    except conc.ConcurrencyError as exc:
        try:
            lease_mod.cancel(lease_id, policy=lease_policy, repo=repo,
                             reason=f"并发满位自动取消未起会话工地：{exc}")
        except lease_mod.LeaseError:
            pass
        return {"status": "reject",
                "detail": {"reason": f"并发闸红——拒派（未起会话）：{exc}",
                           "worktree": str(wt_dir), "branch": br,
                           "lease_id": lease_id}}
    runner = runner or _default_session_runner
    # P0-3（秘密边界）：备好子进程环境——本仓自有的长期钥匙变量洗掉；不发死令牌。
    _SESSION_ENV[str(out_path)] = child_env(cfg, os.environ, backend=str(backend))
    try:
        if runner is _default_session_runner:
            pid = int(runner(argv, wt_dir, out_path, err_path,
                             pass_fds=(conc_slot.fd,)))
            conc_slot.detach_to_child()  # 子进程继承锁 fd，父进程退出不提前释放
        else:
            pid = int(runner(argv, wt_dir, out_path, err_path))
            conc_slot.release()          # 替身不继承锁，测试进程自行释放
    except Exception:
        conc_slot.release()
        raise
    (rec_dir / "session.json").write_text(json.dumps(
        {"run_id": run_id, "pid": pid, "backend": backend, "seat": seat,
         "started_at": _utc_now(), "argv_head": argv[:-1],
         "prompt_sha256": _sha256_text(prompt), "worktree": str(wt_dir),
         "stdout": str(out_path), "stderr": str(err_path),
         "diagnostics_dir": diagnostics_dir},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ⑦ 建场即签约（租约）：落 sealed 行——带**施工前真基线**＋run_id
    try:
        lease_row = lease_mod.seal(branch=br, base_commit=site_base,
                                   holder=seat or "unknown", worktree=str(wt_dir),
                                   run_id=run_id, policy=lease_policy, repo=repo,
                                   note="taskbook dispatch 建场即签约")
    except lease_mod.LeaseError as exc:
        return {"status": "reject",
                "detail": {"reason": f"租约闸红——拒派（工地已建，未签约）：{exc}",
                           "worktree": str(wt_dir), "branch": br}}
    lease_id = str(lease_row.get("lease_id", ""))

    # ⑦之二 work_dispatch 页发射（租约 seal 后；fence=lease_id，batch=batch:run:<run_id>）。
    #   发射红→取消租约/终止会话/拆场删分支/拒派——不留半行（spec-page-ledger-v2 §5）。
    row_ts = _utc_now()
    if gate is not None and gate.get("verdict") == "pass":
        try:
            _work_emit_dispatch(gate["emit"], lease_row=lease_row, run_id=run_id,
                                ts=row_ts, policy=policy)
        except Exception as exc:  # noqa: BLE001 —— 发射红＝整单回滚（页账红形逐类如实点名）
            rolled = _work_dispatch_rollback(
                lease_mod=lease_mod, lease_policy=lease_policy, lease_id=lease_id,
                repo=repo, wt_dir=wt_dir, rec_dir=rec_dir, br=br,
                pid=pid, out_path=out_path,
                reason=f"work_dispatch 页发射红——回滚（不留半行）：{exc}")
            return {"status": "reject",
                    "detail": {"reason": f"work_dispatch 页发射红——拒派"
                                         f"（已取消租约＋拆场，不留半行）：{exc}",
                               "work_key": str(gate["emit"].get("work_key", "")),
                               "lease_id": lease_id, "branch": br,
                               "rollback": rolled}}

    # ⑧ 落账 dispatched
    ledger = repo / str(policy["runs"]["path"])
    # P0-5（模型快照身份批，2026-12-01）：运行账补 model＋可得到的快照标识——
    #   model＝本单真派的模型名（必写）；model_snapshot＝金丝雀台账里该模型最新
    #   一行的快照指纹（可得到才写：探过且端点给了身份＝「ms:…」，探过但端点
    #   不给＝如实「unknown」，压根没探过＝不写——不冒充已钉）。台账读不得
    #   （坏行／越闭集）时快照标识如实记「unknown」并把缘由并进 note 留痕，
    #   不挡派工（台账健康归 model_snapshot 面与 health 门管，本面不重复执法）。
    snapshot_read_error = ""
    try:
        ms = _import_model_snapshot()
        snapshot = ms.latest_fingerprint_for_model(repo, model)
    except Exception as exc:  # noqa: BLE001 —— 标识不可得＝如实 unknown，缘由留痕
        snapshot = "unknown"
        snapshot_read_error = f"{type(exc).__name__}: {exc}"[:120]
    row = {"run_id": run_id, "event": "dispatched", "ts": row_ts,
           "spec_path": str(spec_path), "spec_sha256": spec_sha, "branch": br,
           "worktree": str(wt_dir), "backend": backend, "seat": seat,
           "session_pid": pid, "output_file": str(out_path),
           "note": f"lint={lint_res['type']}／{lint_res['how']}；纪律三行随书喂入；"
                   f"拷贝本地件 {len(copied)} 件；租约 {lease_id} 已签；"
                   f"建场基线={site_base}", "steps": [], "model": model}
    if snapshot:
        row["model_snapshot"] = str(snapshot)
    if gate is not None and gate.get("verdict") == "pass":
        row["work_key"] = str(gate["emit"]["work_key"])  # 可选字段（[runs].optional_fields）
    if snapshot_read_error:
        row["note"] += f"；快照标识读红（记 unknown）：{snapshot_read_error}"
    append_run_event(row, ledger, policy)
    detail = {"run_id": run_id, "branch": br, "worktree": str(wt_dir),
              "backend": backend, "seat": seat, "session_pid": pid,
              "spec_sha256": spec_sha, "copied_local_files": copied,
              "output_file": str(out_path), "ledger": str(ledger),
              "lease_id": lease_id,
              "model": model,
              "model_snapshot": str(snapshot or ""),
              "lint_type": lint_res["type"], "manual_hints": lint_res["manual"]}
    if gate is not None and gate.get("verdict") == "pass":
        detail["work_key"] = str(gate["emit"]["work_key"])
        if gate["emit"].get("rerun_of"):
            detail["rerun_of"] = str(gate["emit"]["rerun_of"])
    if route is not None and route.get("cluster_page_id"):
        detail["cluster"] = {"cluster_page_id": str(route["cluster_page_id"]),
                             "canonical": wk_of_gate}
    if dedupe is not None:
        detail["dedupe"] = dedupe
    return {"status": "ok", "detail": detail}


# ==========================================================================
# close 五项（程序化调用面——collect 直接调，不经 CLI）
# ==========================================================================
def run_close_checks(policy: dict, wt: Path, base: str, baseline_file: str | None,
                     gates_cmd: list[str] | None,
                     profile: dict | None = None,
                     require_profile: bool = False,
                     ctx: dict | None = None) -> tuple[list[dict], list[str], list[str], str]:
    """跑 close 五项机械核验——返回（逐项结果, 考题件清单, 基线红名单, 基线来源）。

    profile 非空＝五项检查的命令形状按仓现读（跨仓收稿面）；profile 为空＝旧硬编码面。
    require_profile＝collect 路（跨仓收稿）：补笔检查只认 profile.supplement_cmd，
      缺声明即拒收——不回落硬编码旧链（fail-closed，沿用前批口径）。
    ctx＝新增检查项的上下文（OPT-N2 预测面对账要施工单路径与 run_id）——缺省空。
    """
    baseline, baseline_src = _read_baseline(policy, baseline_file, wt)
    results: list[dict] = []
    exam_files: list[str] = []
    for chk in policy.get("close_checks", []):
        cid = str(chk.get("id", ""))
        kind = str(chk.get("kind", ""))
        if kind == "git_commits":
            res = check_commits(policy, wt, base, profile)
            exam_files = res.get("exam_files", [])
        elif kind == "unittest_discover":
            res = check_exam_run(policy, wt, exam_files, profile)
        elif kind == "leak_screen":
            res = check_leak_screen(policy, wt, base, exam_files, profile)
        elif kind == "gates_twice":
            res = check_gates_twice(policy, wt, baseline, baseline_src,
                                    gates_cmd or chk.get("cmd"), profile)
        elif kind == "supplement_check":
            res = check_supplement(policy, wt, chk.get("agents_cmd"),
                                    chk.get("handbook_cmd"), profile, require_profile)
        elif kind == "commit_prefix":
            res = check_commit_prefix(policy, wt)
        elif kind == "prediction_reconcile":
            res = check_prediction_reconcile(
                policy, wt, chk,
                spec_path=str((ctx or {}).get("spec_path", "")),
                run_id=str((ctx or {}).get("run_id", "")),
                prior_results=results)
        else:
            res = {"ok": False, "detail": f"不识别的检查项 kind={kind}"}
        res.update({"id": cid, "label": chk.get("label", cid), "kind": kind,
                    "repro": chk.get("repro", "")})
        results.append(res)
    return results, exam_files, baseline, baseline_src


# ==========================================================================
# 预测面（prediction face）——评价前冻结＋收稿机械对账（OPT-N2·report-only）
# ==========================================================================
# 口径（design 1）：施工单可含 `## 预测` 节，行形「预测：<对象>：<预期>」
#   （对象＝门名或读数名；预期＝绿／红／具体读数）。至少一条**与现状不同的可核项**；
#   没有就写一行「预测：无差异预测」——显式标计黄，防仪式化（过拟合节 R5）。
# 三态语义**对齐 py/certificates.py 的证据欠账三态**（绿＝proof/property/
#   counterexample 有证据；黄＝none 未验、可递延不阻塞；红＝falsified 被闸打回）
#   ——本单不自造第二套词汇表（design 5）。
# 不阻塞（design 4）：本检查 ok 恒 true（v1）；落空（missed）只记账不罚——
#   门禁保下限、账本管翻案，惩罚面留给人裁；misses 不改 collect 结论。
# 事件闭集零改动（design 6）：侧车档承载，不往 taskbook-runs 加新事件型。

PRED_STATE_FIXED = "predicted-fixed"      # 绿：预测与实测相符
PRED_STATE_MISSED = "missed"              # 红：预测落空（仅报告不阻塞）
PRED_STATE_UNRESOLVED = "unresolved"      # 黄：未决（无机械源／无差异预测）
PRED_STATES = (PRED_STATE_FIXED, PRED_STATE_MISSED, PRED_STATE_UNRESOLVED)
PRED_SECTION_TITLE = "预测"
PRED_NO_DIFF_MARK = "无差异预测"
PRED_LINE_RE = re.compile(r"^预测[：:]\s*([^：:]+?)\s*[：:]\s*(.+?)\s*$")
PRED_SIDECAR_FIELDS = ("spec_sha", "predictions", "actual", "states")
# 词汇对齐钉：本面三态与 py/certificates.py 证据欠账三态一一对位（防词汇漂移）——
#   绿＝proof/property/counterexample（有证据）／黄＝none（未验可递延）／红＝falsified（被闸打回）。
PRED_TIER_ALIGNMENT = ("三态对齐 certificates.py 证据欠账三态"
                        "（绿＝proof/property/counterexample、黄＝none、红＝falsified）")


def parse_prediction_face(text: str) -> dict:
    """解析施工单的「预测」节。

    返回 {present, entries, no_diff, malformed, section_title}：
      entries——[{object, expect, raw}]（行形「预测：<对象>：<预期>」）；
      no_diff——是否写了「预测：无差异预测」标记行；
      malformed——认不出的预测行（如实记账，不抛错不阻塞）。
    旧格式施工单（无预测节）＝ present=False——按黄提示路径走，不报错。
    """
    target = None
    for sec in split_sections(str(text or "")):
        if sec["level"] == SECTION_LEVEL and section_title(sec["title"]) == PRED_SECTION_TITLE:
            target = sec
            break
    if target is None:
        return {"present": False, "entries": [], "no_diff": False,
                "malformed": [], "section_title": None}
    entries: list[dict] = []
    malformed: list[str] = []
    no_diff = False
    for raw in target["body"].splitlines():
        line = raw.strip().lstrip("-*").lstrip("|").strip()
        if not line or not line.startswith("预测"):
            continue
        if PRED_NO_DIFF_MARK in line:
            no_diff = True
            continue
        m = PRED_LINE_RE.match(line)
        if not m:
            malformed.append(line)
            continue
        entries.append({"object": m.group(1).strip(), "expect": m.group(2).strip(),
                        "raw": line})
    return {"present": True, "entries": entries, "no_diff": no_diff,
            "malformed": malformed, "section_title": target["title"]}


def prediction_lint_hints(text: str) -> list[dict]:
    """预测面黄提示（report-only：缺预测节＝黄；有节但既无差异项也无无差异标记＝黄）。

    黄提示**不进 violations**——lint 现行口径是红条数计派工闸；黄不拦派工。
    """
    parsed = parse_prediction_face(text)
    if not parsed["present"]:
        return [{"id": "prediction_missing", "level": "yellow",
                 "msg": "缺节「预测」——评价前冻结缺面（黄提示·不拦派工）"}]
    if not parsed["entries"] and not parsed["no_diff"]:
        return [{"id": "prediction_empty", "level": "yellow",
                 "msg": "预测节既无差异项也无「预测：无差异预测」标记（黄提示·不拦派工）"}]
    return []


def reconcile_prediction_face(spec_text: str, gates_red: list[str] | None,
                              gate_roster: list[str] | None = None) -> dict:
    """预测 × 第二趟门结果机械对账——三态落账（绿／红／黄）。

    门名在册：不在第二趟红名单＝绿，在红名单＝红；读数名／具体读数无机械源＝黄（未决）。
    「预测：无差异预测」＝计黄一行，不算命中也不算 miss。
    """
    parsed = parse_prediction_face(spec_text)
    roster = [str(x) for x in (gate_roster or [])]
    reds = {str(x) for x in (gates_red or [])}
    rows: list[dict] = []
    for entry in parsed["entries"]:
        obj = str(entry["object"])
        expect = str(entry["expect"])
        if obj in roster:
            actual = "红" if obj in reds else "绿"
        else:
            actual = "未决"
        want_green = expect in ("绿", "green")
        want_red = expect in ("红", "red")
        if obj in roster and (want_green or want_red):
            state = PRED_STATE_FIXED if actual == expect else PRED_STATE_MISSED
        else:
            state = PRED_STATE_UNRESOLVED
        rows.append({"object": obj, "expect": expect, "actual": actual,
                     "state": state, "kind": "prediction"})
    if parsed["no_diff"]:
        rows.append({"object": PRED_NO_DIFF_MARK, "expect": PRED_NO_DIFF_MARK,
                     "actual": "未决", "state": PRED_STATE_UNRESOLVED,
                     "kind": "no-diff"})
    states = {r["object"]: r["state"] for r in rows}
    counts = {s: sum(1 for r in rows if r["state"] == s) for s in PRED_STATES}
    return {"present": parsed["present"], "entries": parsed["entries"],
            "no_diff": parsed["no_diff"], "malformed": parsed["malformed"],
            "rows": rows, "states": states, "counts": counts}


def _prediction_gate_roster() -> list[str]:
    """门名册＝py/gates.py 的 GATES 表（门名唯一事实源在那件，本面不重造）。

    读不出＝空册——空册时一切预测落黄（未决），绝不冒充绿。
    """
    try:
        if str(ROOT / "py") not in sys.path:
            sys.path.insert(0, str(ROOT / "py"))
        import gates  # noqa: PLC0415
        return [str(g[0]) for g in gates.GATES]
    except Exception:  # noqa: BLE001  门名册读不出＝空册（退黄，不冒充绿）
        return []


def _prediction_sidecar_path(worktree: Path, run_id: str, spec_sha: str,
                             sidecar_dir: str) -> Path:
    """侧车档路径＝<sidecar_dir>/<run_id>.json（run_id 缺省退回 spec 哈希头）。"""
    rid = str(run_id or "").strip() or f"pred-{str(spec_sha or '')[:8]}"
    return Path(worktree) / str(sidecar_dir or "generated/predictions") / f"{rid}.json"


def check_prediction_reconcile(policy: dict, worktree: Path, chk: dict, *,
                                spec_path: str = "", run_id: str = "",
                                prior_results: list[dict] | None = None) -> dict:
    """close 新检查：预测面机械对账（report-only——ok 恒 true，落空只记账不阻塞）。

    判据住政策件（[[close_checks]] 项：sidecar_dir 等），代码只求值。
    三态对齐 certificates.py 证据欠账三态（见 PRED_TIER_ALIGNMENT）。
    """
    sidecar_dir = str(chk.get("sidecar_dir", "generated/predictions"))
    spec_text = ""
    spec_sha = ""
    spec = Path(str(spec_path)) if spec_path else None
    if spec is not None and spec.is_file():
        spec_text = spec.read_text(encoding="utf-8")
        spec_sha = _sha256_text(spec_text)
    else:
        return {"ok": True,
                "detail": ("本单无预测面——施工单路径不在场（黄·不阻塞）；" + PRED_TIER_ALIGNMENT),
                "states": {}, "counts": {}, "rows": [], "sidecar": ""}

    gates_red: list[str] = []
    for res in (prior_results or []):
        if str(res.get("kind", "")) == "gates_twice":
            gates_red = [str(x) for x in (res.get("second") or [])]
            break
    rec = reconcile_prediction_face(spec_text, gates_red, _prediction_gate_roster())
    counts = rec["counts"]
    if not rec["present"]:
        # 无预测面＝不落侧车档（无预测可记）——detail 如实标「本单无预测面」，不阻塞。
        return {"ok": True,
                "detail": ("本单无预测面——缺「预测」节（黄·不阻塞）；" + PRED_TIER_ALIGNMENT),
                "states": {}, "counts": {}, "rows": [], "sidecar": "",
                "spec_sha": spec_sha}
    detail = (f"预测对账：predicted-fixed {counts[PRED_STATE_FIXED]}／"
              f"missed {counts[PRED_STATE_MISSED]}／"
              f"unresolved {counts[PRED_STATE_UNRESOLVED]}"
              f"（差异预测 {len(rec['entries'])} 条"
              f"／无差异预测行 {1 if rec['no_diff'] else 0}）；"
              f"落空只记账不阻塞（门禁保下限·账本管翻案）；" + PRED_TIER_ALIGNMENT)
    if rec["malformed"]:
        detail += f"；认不出的预测行 {len(rec['malformed'])} 条（记账不阻塞）"
    sidecar = _prediction_sidecar_path(worktree, run_id, spec_sha, sidecar_dir)
    payload = {
        "spec_sha": spec_sha,
        "predictions": [{"object": e["object"], "expect": e["expect"], "raw": e["raw"]}
                        for e in rec["entries"]],
        "actual": {"gates_red": gates_red, "rows": rec["rows"],
                   "no_diff": bool(rec["no_diff"])},
        "states": rec["states"],
    }
    sidecar_note = ""
    if sidecar.is_file():
        sidecar_note = f"；侧车档已在场（不重写）：{sidecar}"
    else:
        try:
            sidecar.parent.mkdir(parents=True, exist_ok=True)
            sidecar.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
            sidecar_note = f"；侧车档已落：{sidecar}"
        except OSError as exc:
            sidecar_note = f"；侧车档写不进（如实记账）：{exc}"
    return {"ok": True, "detail": detail + sidecar_note,
            "states": rec["states"], "counts": counts, "rows": rec["rows"],
            "sidecar": str(sidecar), "spec_sha": spec_sha,
            "sidecar_fields": list(PRED_SIDECAR_FIELDS)}


# ==========================================================================
# 机械合并收尾（五步——步序与步名住政策件；每步落账）
# ==========================================================================
def merge_finish(*, policy: dict, main_dir: Path, branch: str, base: str,
                 gates_cmd: list[str] | None = None,
                 baseline_file: str | None = None,
                 exempt_paths: tuple[str, ...] = (),
                 profile: dict | None = None) -> dict:
    """机械合并收尾五步：干净检查 → 台账清位 → merge＋冲突分类处置 → 重渲补笔 → gates 对照。

    人判类冲突立刻 git merge --abort 退人（绝不带未解冲突往下跑——这是失误甲的根治）；
    合并前查主检出干净面（非台账随跑行的改动即中止——失误乙的根治）。
    """
    cfg = policy["collect"]
    steps: list[dict] = []
    allowed = list(cfg["steps"])

    def step(name: str, ok: bool, detail: str) -> None:
        if name not in allowed:
            raise PolicyError(f"步名 {name!r} 不在政策件步名闭集 {allowed}")
        steps.append({"step": name, "ok": bool(ok), "detail": str(detail)[:2000]})

    def done(abort: str, detail: dict) -> dict:
        if abort not in set(cfg["abort_conditions"]):
            raise PolicyError(f"中止理由 {abort!r} 不在政策件中止条件闭集 {cfg['abort_conditions']}")
        return {"ok": False, "abort": abort, "steps": steps, "detail": detail}

    no_verify = ["--no-verify"] if cfg.get("commit_no_verify", True) else []

    # ① 主检出干净检查（台账随跑行豁免——其余一切未提交改动即中止退人）
    clean_ok, dirty, clean_reason = main_clean_check(main_dir, policy, exempt_paths=exempt_paths)
    step("main_clean_check", clean_ok, clean_reason)
    if not clean_ok:
        return done("main_dirty", {"dirty": dirty, "reason": clean_reason})

    # ② 台账行单独提交清位（照惯例：台账行随跑落盘，合并前清位）
    if dirty:
        clear_paths = [p for p in dirty]
        code, out = _git(["add", "--"] + clear_paths, main_dir)
        if code != 0:
            step("ledger_clear_commit", False, f"git add 红：{out[-200:]}")
            return done("merge_failed", {"git": out[-400:]})
        code, out = _git(["commit", *no_verify, "-m", str(cfg["ledger_commit_message"]),
                          "--"] + clear_paths, main_dir)
        if code != 0:
            step("ledger_clear_commit", False, f"台账清位提交红：{out[-300:]}")
            return done("merge_failed", {"git": out[-400:]})
        step("ledger_clear_commit", True, f"台账行随跑落盘已单独提交（{len(clear_paths)} 件）")
    else:
        step("ledger_clear_commit", True, "无待清位的台账行")

    # ③ merge＋冲突分类处置（分类闭集住政策件；人判类冲突即中止退人）
    code, cur = _git(["rev-parse", "--abbrev-ref", "HEAD"], main_dir)
    if cur.strip() != base:
        step("merge", False, f"主检出不在 {base} 分支上（当前 {cur.strip()}）")
        return done("main_not_base", {"branch": cur.strip()})
    merge_msg = str(cfg["merge_commit_message"]).format(branch=branch, base=base)
    code, out = _git(["merge", "--no-ff", "--no-commit", branch], main_dir)
    resolved: list[str] = []
    if code != 0:
        ccode, cout = _git(["diff", "--name-only", "--diff-filter=U"], main_dir)
        conflicted = [ln.strip() for ln in cout.splitlines() if ln.strip()]
        if not conflicted:
            step("merge", False, f"merge 红（非冲突）：{out[-300:]}")
            return done("merge_failed", {"git": out[-400:]})
        kinds = list(cfg["conflict_kinds"])
        for path in conflicted:
            kind = classify_conflict(path, kinds)
            kid = str(kind.get("id", "")) if kind else ""
            if kind is None or str(kind.get("resolve")) == "abort":
                _git(["merge", "--abort"], main_dir)
                step("merge", False,
                     f"冲突落在人判类（{path}／{kid or '未分类'}）——已 merge --abort 退人")
                return done("conflict_human_kind",
                            {"conflicts": conflicted, "file": path, "kind": kid})
            if str(kind.get("resolve")) == "union":
                ours = _stage_blob(main_dir, path, 2)
                theirs = _stage_blob(main_dir, path, 3)
                merged_text = _union_rows(ours, theirs, list(kind.get("merge_keys", [])))
                (main_dir / path).parent.mkdir(parents=True, exist_ok=True)
                (main_dir / path).write_text(merged_text, encoding="utf-8")
                label = f"{path}＝并集解（{kind.get('label', kid)}）"
            else:
                side = str(kind.get("take_side", "ours"))
                _git(["checkout", f"--{side}", "--", path], main_dir)
                label = f"{path}＝取{side}侧（{kind.get('label', kid)}）"
            code, out = _git(["add", "--", path], main_dir)
            if code != 0:
                _git(["merge", "--abort"], main_dir)
                step("merge", False, f"冲突解完但 git add 红（{path}）——已 abort 退人")
                return done("merge_failed", {"git": out[-400:], "file": path})
            resolved.append(label)
    # 合并提交必单独成一笔（不夹带暂存区里的别的东西）。
    # 「已在目标分支上」＝merge 无新东西可提（Already up to date，此时没有 MERGE_HEAD）——
    # 不硬造空提交，照实记「无新提交」（重跑 collect 的常态：上一趟已合过）。
    # 判据用 MERGE_HEAD 在不在，不看暂存区差异：冲突解出来的内容可能与 HEAD 相同，
    # 那时暂存区是「空的」但合并仍须提交——看暂存区会漏提合并（合并态悬着）。
    merge_head_code, _ = _git(["rev-parse", "--verify", "-q", "MERGE_HEAD"], main_dir)
    if merge_head_code != 0:
        step("merge", True, f"merge {branch} → {base} 无新提交（分支已在目标分支上）")
    else:
        code, out = _git(["commit", *no_verify, "-m", merge_msg], main_dir)
        if code != 0:
            step("merge", False, f"合并提交红：{out[-300:]}")
            return done("merge_failed", {"git": out[-400:]})
        step("merge", True,
             ("merge 完（冲突自动解：" + "；".join(resolved) + "）" if resolved
              else f"merge {branch} → {base} 完（无冲突）"))

    # ④ 重渲＋补笔一笔（渲后 diff 空校验——渲完对盘逐字节比）
    rerender = list(cfg["rerender"])
    changed: list[str] = []
    for target in rerender:
        path = str(target.get("path", ""))
        cmd = [str(c) for c in target.get("cmd", [])]
        if not path or not cmd:
            step("rerender_supplement", False, "重渲落点声明不全（path/cmd）")
            return done("rerender_failed", {"target": str(target)})
        code, out, err = _run(cmd, main_dir, timeout=600)
        if code != 0:
            step("rerender_supplement", False,
                 f"重渲失败（{path}）：{(out + err).strip()[-300:]}")
            return done("rerender_failed", {"path": path, "output": (out + err)[-400:]})
        dcode, _ = _git(["diff", "--exit-code", "--", path], main_dir)
        if dcode != 0:
            changed.append(path)
    if changed:
        code, out = _git(["add", "--"] + changed, main_dir)
        if code != 0:
            step("rerender_supplement", False, f"补笔 git add 红：{out[-200:]}")
            return done("rerender_failed", {"git": out[-400:]})
        code, out = _git(["commit", *no_verify, "-m",
                          str(cfg["supplement_commit_message"]), "--"] + changed, main_dir)
        if code != 0:
            step("rerender_supplement", False, f"补笔提交红：{out[-300:]}")
            return done("rerender_failed", {"git": out[-400:]})
    for target in rerender:
        path = str(target.get("path", ""))
        cmd = [str(c) for c in target.get("cmd", [])]
        code, out, err = _run(cmd, main_dir, timeout=600)
        if code != 0:
            step("rerender_supplement", False,
                 f"补笔后重渲失败（{path}）：{(out + err).strip()[-300:]}")
            return done("rerender_failed", {"path": path})
        dcode, _ = _git(["diff", "--exit-code", "--", path], main_dir)
        if dcode != 0:
            step("rerender_supplement", False, f"渲后 diff 非空（{path}）——重渲非确定")
            return done("rerender_failed", {"path": path})
    step("rerender_supplement", True,
         ("补笔一笔（" + "、".join(changed) + "）" if changed else "重渲无差异（无需补笔）")
         + "；渲后 diff 空")

    # ⑤ gates 两趟对照（第二趟不劣于基线红名单；绿→merged，红→报告不回滚）
    baseline, baseline_src = _read_baseline(policy, baseline_file, main_dir)
    res = check_gates_twice(policy, main_dir, baseline, baseline_src,
                            gates_cmd or list(cfg["gates_cmd"]), profile)
    step("gates_compare", res["ok"], res["detail"])
    if not res["ok"]:
        return done("gates_regression", {"second": res.get("second"),
                                         "baseline": res.get("baseline"),
                                         "baseline_source": baseline_src})
    return {"ok": True, "abort": "", "steps": steps,
            "detail": {"gates": res.get("detail", "")}}


def close_base_for(*, base: str, branch: str, lease_base: str,
                   already_collected: bool, repo: Path) -> str:
    """收稿比较基线：正常未合并分支对 master；已合并旧活才按建场基线补办。

    P-225 纠正：旧实现只要 lease_base 在场就用它，导致主仓在派工后的所有提交
    都被算成本批差异（decision 批实测 29 笔而非 1 笔）。只有分支已经并入
    master、但 taskbook 没收过稿时，才需要用建场基线补办 close 五项。
    """
    if already_collected:
        return base
    merged = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", branch, base],
        capture_output=True, text=True, timeout=60)
    if merged.returncode == 0 and lease_base:
        return lease_base
    return base


def cancel(run_id: str, *, policy: dict, repo_dir: Path | None = None,
           reason: str = "") -> dict:
    """正规取消零提交废弃工单：租约与运行账都落 cancelled，之后不许 collect。"""
    repo = Path(repo_dir).resolve() if repo_dir else ROOT
    ledger = repo / str(policy["runs"]["path"])
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        return {"status": "reject", "detail": {"reason": "运行账装载红——取消拒", "problems": problems}}
    disp = [r for r in rows if str(r.get("run_id")) == run_id and r.get("event") == "dispatched"]
    if not disp:
        return {"status": "reject", "detail": {"reason": f"运行账里没有 {run_id} 的 dispatched 行"}}
    if any(str(r.get("run_id")) == run_id and r.get("event") == "merged" for r in rows):
        return {"status": "reject", "detail": {"reason": f"{run_id} 已合并——不许取消"}}
    d = disp[-1]
    lease_mod = _import_lease()
    try:
        lease_policy = lease_mod.load_policy()
        lease_ledger = repo / str(lease_policy["ledger"]["path"])
        lease_rows, lease_problems = lease_mod._load_rows_default(lease_ledger, lease_policy)
        if lease_problems:
            raise lease_mod.LeaseError("租约账装载红：" + "；".join(lease_problems[:3]))
        sealed = [r for r in lease_rows if str(r.get("run_id")) == run_id
                  and r.get("event") == lease_policy["wiring"]["dispatch_event"]]
        if not sealed:
            raise lease_mod.LeaseError(f"租约账里没有 {run_id} 的 sealed 行")
        lease_id = str(sealed[-1]["lease_id"])
        event = lease_mod.cancel(lease_id, policy=lease_policy, repo=repo,
                                 reason=reason or "taskbook 正规取消零提交废弃工单")
    except lease_mod.LeaseError as exc:
        return {"status": "reject", "detail": {"reason": f"租约取消拒：{exc}", "run_id": run_id}}
    if not any(str(r.get("run_id")) == run_id and r.get("event") == "cancelled" for r in rows):
        row = {"run_id": run_id, "event": "cancelled", "ts": _utc_now(),
               "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
               "branch": str(d.get("branch", "")), "worktree": str(d.get("worktree", "")),
               "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
               "session_pid": int(d.get("session_pid") or 0), "output_file": str(d.get("output_file", "")),
               "note": reason or f"正规取消；租约 {lease_id} 已落 cancelled", "steps": []}
        _work_emit_result(d, "cancelled", ts=str(row["ts"]), policy=policy)  # 页先行：红即不落行
        append_run_event(row, ledger, policy)
        _page_ledger_close_run(run_id, policy=policy)  # 终局行后批收口（v2 A2）
    return {"status": "ok", "detail": {"run_id": run_id, "event": "cancelled",
                                         "lease_id": lease_id, "branch": str(d.get("branch", ""))}}


def collect(run_id: str, *, policy: dict, repo_dir: Path | None = None,
            main_dir: Path | None = None, wait_seconds: int | None = None,
            gates_cmd: list[str] | None = None, baseline_file: str | None = None,
            base_commit: str | None = None) -> dict:
    """收稿一单：读会话产物 → close 五项自动跑 → 机械合并收尾 → 落账。

    close 有红即停在 collected(红) 态——不进合并，报告逐条点名。
    v2 批收口：无论走到哪个终局出口（expired 退人／collected 红停／merged 收尾），
    收尾 finally 对 batch:run:<run_id> 收口一次（页账收口点＝终局操作之后——collected
    与 merged 两行背靠背落账，逐行收口会把同批收成两份清单）。
    """
    try:
        return _collect_impl(run_id, policy=policy, repo_dir=repo_dir, main_dir=main_dir,
                             wait_seconds=wait_seconds, gates_cmd=gates_cmd,
                             baseline_file=baseline_file, base_commit=base_commit)
    finally:
        _page_ledger_close_run(run_id, policy=policy)


def _collect_impl(run_id: str, *, policy: dict, repo_dir: Path | None = None,
                  main_dir: Path | None = None, wait_seconds: int | None = None,
                  gates_cmd: list[str] | None = None, baseline_file: str | None = None,
                  base_commit: str | None = None) -> dict:
    """collect 本体（批收口由 collect 的 finally 统一做，见上）。"""
    repo = Path(repo_dir).resolve() if repo_dir else ROOT
    cfg = policy["collect"]
    ledger = repo / str(policy["runs"]["path"])
    rows, problems = _load_rows_default(ledger, policy)
    if problems:
        return {"status": "reject",
                "detail": {"reason": "运行账装载红（越型事件／缺字段）——拒收", "problems": problems}}
    if any(str(r.get("run_id")) == run_id and r.get("event") == "cancelled" for r in rows):
        return {"status": "reject",
                "detail": {"reason": f"{run_id} 已正规取消——不许收稿合并", "run_id": run_id}}
    # 跨仓收稿：先对表 profile（无匹配即拒收——不静默回落 sihankor）。
    profile, profile_name, profile_err = resolve_profile(policy, repo)
    if profile is None:
        return {"status": "reject",
                "detail": {"reason": profile_err, "repo": str(repo)}}
    disp = [r for r in rows if str(r.get("run_id")) == run_id and r.get("event") == "dispatched"]
    if not disp:
        return {"status": "reject",
                "detail": {"reason": f"运行账里没有 {run_id} 的 dispatched 行"}}
    d = disp[-1]
    base = str(policy["dispatch"]["base_branch"])
    # P-225：真建场基线优先取调用方显式声明（旧账补办），否则取新派单账
    # note 里的「建场基线=」。旧租约 sealed 行记的是完工 HEAD，不能拿来当基线。
    lease_base = str(base_commit or "")
    if not lease_base:
        _m = re.search(r"建场基线=([0-9a-fA-F]{7,64})", str(d.get("note", "")))
        if _m:
            lease_base = _m.group(1)

    # ① 等/读会话产物（超时不候＝expired；无产物＝expired）
    out_path = Path(str(d.get("output_file", "")))
    pid = int(d.get("session_pid") or 0)
    wait = int(wait_seconds if wait_seconds is not None else cfg.get("session_wait_seconds", 1800))
    deadline = time.monotonic() + wait
    while _pid_alive(pid) and time.monotonic() < deadline:
        time.sleep(1.0)
    if _pid_alive(pid):
        exp = {"run_id": run_id, "event": "expired", "ts": _utc_now(),
               "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
               "branch": str(d.get("branch", "")), "worktree": str(d.get("worktree", "")),
               "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
               "session_pid": pid, "output_file": str(out_path),
               "note": f"会话超时未完成（等 {wait}s）", "steps": []}
        _work_emit_result(d, "expired", ts=str(exp["ts"]), policy=policy)  # 页先行：红即不落行
        append_run_event(exp, ledger, policy)
        return {"status": "reject",
                "detail": {"reason": "会话超时未完成（expired）——退人", "run_id": run_id,
                           "session_pid": pid}}
    stdout_text = out_path.read_text(encoding="utf-8") if out_path.is_file() else ""
    stderr_text = ""
    err_path = out_path.with_name("session.stderr.txt")
    if err_path.is_file():
        stderr_text = err_path.read_text(encoding="utf-8")
    if not stdout_text.strip():
        # P-227：会话 stdout 空 ≠ 无产物——**分支提交面也是产物**（mcode 超时把
        # 错误写 stderr、但代码已落盘并提交：2026-12-01 P-200 r3 棒实测，7 新题
        # ＋252 回归绿却因 stdout 空被拒收，只能手动合并——那正是「补合并」的口子，
        # 用户 2026-12-01 令堵住）。worktree 相对建场基线有提交 ⇒ 按分支产物续收，
        # 交 close 五项判真伪（考题实跑等闸一件不少）。
        wt_dir = Path(str(d.get("worktree", "")))
        base_c = str(d.get("base_commit", "") or "") or lease_base
        n_commits = -1
        if wt_dir.is_dir():
            # 建场基线有则用之；缺省取 master 与本分支的共同祖先（已合并分支
            # 也能认出「当初那几枚提交」，零提交分支恒空，不会误判）。
            if not base_c:
                probe_base = subprocess.run(
                    ["git", "-C", str(wt_dir), "merge-base", "master", "HEAD"],
                    capture_output=True, text=True, timeout=60)
                if probe_base.returncode == 0:
                    base_c = probe_base.stdout.strip()
            rng = f"{base_c}..HEAD" if base_c else "HEAD"
            probe = subprocess.run(["git", "-C", str(wt_dir), "log", "--oneline",
                                    rng], capture_output=True, text=True,
                                   timeout=60)
            if probe.returncode == 0:
                n_commits = len([x for x in probe.stdout.splitlines() if x.strip()])
        if n_commits <= 0:
            exp = {"run_id": run_id, "event": "expired", "ts": _utc_now(),
                   "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
                   "branch": str(d.get("branch", "")), "worktree": str(d.get("worktree", "")),
                   "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
                   "session_pid": pid, "output_file": str(out_path),
                   "note": "会话无产物（空输出且分支无提交）", "steps": []}
            _work_emit_result(d, "expired", ts=str(exp["ts"]), policy=policy)  # 页先行
            append_run_event(exp, ledger, policy)
            return {"status": "reject",
                    "detail": {"reason": "会话无产物（expired）——退人", "run_id": run_id}}
        # 分支有提交：落一行 expired 留痕（会话面）但**不退人**——续走收稿；
        # note 如实记「按分支产物续收」。此行不落 work_result（终局 outcome 以
        # 本单最终出口为准——续收后 merged 落 done，避免假造并发异 outcome 冲突）。
        exp = {"run_id": run_id, "event": "expired", "ts": _utc_now(),
               "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
               "branch": str(d.get("branch", "")), "worktree": str(d.get("worktree", "")),
               "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
               "session_pid": pid, "output_file": str(out_path),
               "note": f"会话 stdout 空（超时/断流）；分支有 {n_commits} 枚提交——按分支产物续收（P-227）",
               "steps": []}
        append_run_event(exp, ledger, policy)

    # ② 完整录音落盘（可回放可审计——照红蓝录音先例）
    rec_dir = repo / str(policy["runs"]["recording_dir"]) / run_id
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / "recording.json").write_text(json.dumps(
        {"run_id": run_id, "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
         "ts": str(d.get("ts", "")), "returncode": 0, "stdout": stdout_text,
         "stderr": stderr_text, "output_hash": "sha256:" + _sha256_text(stdout_text)},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ③ close 五项自动跑（一期 close 的程序化调用）
    wt_dir = Path(str(d.get("worktree", "")))
    # P-225：**已合并但没收稿**的旧活允许补办验收——close 仍逐项真跑，
    # 但比较基线取 master 与本分支的共同祖先（不是 master 本身，否则
    # master..HEAD 恒空、第一项必红）。已正规 collect 过的重收仍照旧拒，
    # 不把幂等重收伪装成补办。
    already_collected = any(
        str(r.get("run_id")) == run_id and r.get("event") == "merged" for r in rows)
    close_base = close_base_for(
        base=base, branch=str(d.get("branch", "")), lease_base=lease_base,
        already_collected=already_collected, repo=repo)
    close_results, exam_files, baseline, baseline_src = run_close_checks(
        policy, wt_dir, close_base, baseline_file, gates_cmd, profile, require_profile=True,
        ctx={"spec_path": str(d.get("spec_path", "")), "run_id": run_id})
    close_steps = [{"step": f"close:{r.get('id', '')}", "ok": bool(r.get("ok")),
                    "detail": str(r.get("detail", ""))} for r in close_results]
    reds = [r for r in close_results if not r.get("ok")]
    limit = int(cfg.get("close_red_limit", 0))
    if len(reds) > limit:
        row = {"run_id": run_id, "event": "collected", "ts": _utc_now(),
               "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
               "branch": str(d.get("branch", "")), "worktree": str(wt_dir),
               "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
               "session_pid": pid, "output_file": str(out_path),
               "note": f"close 五项有 {len(reds)} 红——停在 collected 红态，不进合并",
               "steps": close_steps}
        _work_emit_result(d, "collected", ts=str(row["ts"]), policy=policy)  # 页先行
        append_run_event(row, ledger, policy)
        return {"status": "reject",
                "detail": {"reason": f"close 五项有 {len(reds)} 红——不进合并，退人",
                           "run_id": run_id, "checks": close_results,
                           "failed": [r.get("id") for r in reds]}}

    # ④ 机械合并收尾五步
    main = Path(main_dir).resolve() if main_dir else _main_worktree(repo, base)
    spec_abs = Path(str(d.get("spec_path", "")))
    exempt = _spec_relpath(spec_abs, main) if spec_abs.is_file() else ()
    mf = merge_finish(policy=policy, main_dir=main, branch=str(d.get("branch", "")),
                      base=base, gates_cmd=gates_cmd, baseline_file=baseline_file,
                      exempt_paths=exempt, profile=profile)
    steps_all = close_steps + list(mf.get("steps", []))
    if not mf.get("ok"):
        row = {"run_id": run_id, "event": "collected", "ts": _utc_now(),
               "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
               "branch": str(d.get("branch", "")), "worktree": str(wt_dir),
               "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
               "session_pid": pid, "output_file": str(out_path),
               "note": f"机械合并收尾中止（{mf.get('abort')}）——退人，不回滚",
               "steps": steps_all}
        _work_emit_result(d, "collected", ts=str(row["ts"]), policy=policy)  # 页先行
        append_run_event(row, ledger, policy)
        return {"status": "reject",
                "detail": {"reason": f"机械合并收尾中止：{mf.get('abort')}", "run_id": run_id,
                           "abort": mf.get("abort"), "steps": steps_all,
                           "merge_detail": mf.get("detail", {})}}

    # ⑤ 收工即归还（租约）：合并成功后落 returned 行（LSE-05 的 close 五绿＋合并＋清场＋账行）
    lease_status = {"status": "skipped", "reason": "没找到对应租约"}
    lease_mod = _import_lease()
    try:
        lease_policy = lease_mod.load_policy()
        lrows, lproblems = lease_mod._load_rows_default(
            lease_mod.ledger_path(lease_policy, repo), lease_policy)
        if lproblems:
            lease_status = {"status": "error",
                            "reason": "租约账装载红：" + "；".join(lproblems[:3])}
        else:
            master_ref = str(lease_policy["params"].get("master_ref", "master"))
            lleases = lease_mod.derive(lrows, lease_policy, lease_mod.ahead_fn(repo, master_ref))
            hit = [L for L in lleases
                   if str(L.get("branch", "")) == str(d.get("branch", ""))
                   and str(L.get("state", "")) != "returned"]
            if hit:
                lrow = lease_mod.returned(str(hit[-1]["lease_id"]), policy=lease_policy,
                                          repo=repo, run_id=run_id,
                                          branch=str(d.get("branch", "")),
                                          note="taskbook collect 合并成功——收工即归还")
                lease_status = {"status": "ok", "lease_id": str(lrow.get("lease_id", "")),
                                "event": str(lrow.get("event", ""))}
            else:
                lease_status = {"status": "skipped", "reason": "没找到对应租约"}
    except lease_mod.LeaseError as exc:
        lease_status = {"status": "error", "reason": str(exc)}
    if lease_status.get("status") == "error":
        print(f"  [RED] 租约归还行未落：{lease_status.get('reason')}——租约保持未归还，下趟 sweep 会现形")

    # ⑥ 落账 collected（收稿＋验收落账）＋ merged（合并收尾落账）
    #   work_result（outcome=done）页先行：发射红即中止落行——不留「合了没账」的半行。
    no_verify = ["--no-verify"] if cfg.get("commit_no_verify", True) else []
    merge_commit = ""
    if _work_cfg(policy).get("gate") != "off":
        from page_ledger import writer as _pw  # noqa: PLC0415
        if _pw.page_write_enabled():
            ccode, cout = _git(["rev-parse", "HEAD"], main)
            if ccode == 0:
                merge_commit = cout.strip()
    row_ts = _utc_now()
    _work_emit_result(d, "merged", ts=row_ts, policy=policy, commit=merge_commit)
    row = {"run_id": run_id, "event": "collected", "ts": row_ts,
           "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
           "branch": str(d.get("branch", "")), "worktree": str(wt_dir),
           "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
           "session_pid": pid, "output_file": str(out_path),
           "note": f"收稿完成：close 五项全绿；机械合并收尾五步全绿（合并到 {base}）——未 push",
           "steps": steps_all}
    append_run_event(row, ledger, policy)
    row = {"run_id": run_id, "event": "merged", "ts": row_ts,
           "spec_path": str(d.get("spec_path", "")), "spec_sha256": str(d.get("spec_sha256", "")),
           "branch": str(d.get("branch", "")), "worktree": str(wt_dir),
           "backend": str(d.get("backend", "")), "seat": str(d.get("seat", "")),
           "session_pid": pid, "output_file": str(out_path),
           "note": f"机械合并收尾五步全绿（合并到 {base}）——未 push；"
                   f"租约 {lease_status.get('status')}", "steps": steps_all}
    append_run_event(row, ledger, policy)
    code, out = _git(["add", "--", str(policy["runs"]["path"])], repo)
    if code == 0:
        _git(["commit", *no_verify, "-m", str(cfg["runs_commit_message"]),
              "--", str(policy["runs"]["path"])], repo)
    return {"status": "ok",
            "detail": {"run_id": run_id, "branch": str(d.get("branch", "")),
                       "merged_into": base, "main_checkout": str(main),
                       "steps": steps_all, "recording": str(rec_dir / "recording.json"),
                       "lease": lease_status,
                       "push": "no（本工具绝不自动 push）"}}


def cmd_dispatch(policy: dict, argv: list[str]) -> int:
    """派一单：lint 硬闸 → work 判重闸 → 建场 → 异步起后端会话 → 落账 dispatched。"""
    args = list(argv)
    spec: str | None = None
    backend = "mcode-exec"
    seat = ""
    branch: str | None = None
    repo: str | None = None
    type_override: str | None = None
    model = ""
    rerun_of = ""
    policy_path = POLICY
    backend_policy: str | None = None
    while args:
        arg = args.pop(0)
        if arg == "--backend":
            backend = args.pop(0) if args else ""
        elif arg == "--seat":
            seat = args.pop(0) if args else ""
        elif arg == "--branch":
            branch = args.pop(0) if args else ""
        elif arg == "--repo":
            repo = args.pop(0) if args else ""
        elif arg == "--type":
            type_override = args.pop(0) if args else ""
        elif arg == "--model":
            model = args.pop(0) if args else ""
        elif arg == "--rerun-of":
            rerun_of = args.pop(0) if args else ""
        elif arg == "--policy":
            policy_path = Path(args.pop(0)) if args else POLICY
        elif arg == "--backend-policy":
            # 替身后端注入口（进程级）：后端策略件里声明的 kind（探活 argv＋会话 argv）。
            # 越闭集即拒（不静默降级回真后端）——闭集判据在策略件里，本件只求值。
            backend_policy = args.pop(0) if args else ""
        elif spec is None:
            spec = arg
        else:
            return emit("dispatch", "usage", f"不认的参数：{arg}", 2)
    if not spec:
        return emit("dispatch", "usage",
                    "用法：dispatch <spec.md> --backend mcode-exec [--seat g] [--branch 名]"
                    " [--rerun-of <work_dispatch 页 id>]"
                    " [--backend-policy <后端策略件>]", 2)
    try:
        res = dispatch(Path(spec), policy=policy, backend=backend, seat=seat, branch=branch,
                       repo_dir=Path(repo) if repo else None, type_override=type_override,
                       model=model, rerun_of=rerun_of,
                       backend_policy_path=Path(backend_policy) if backend_policy else None)
    except Exception as exc:  # noqa: BLE001 —— 替身策略件不合即拒派（不建场、不冒充）
        return emit("dispatch", "reject",
                    {"reason": f"后端策略件红（失败关闭）：{exc}"}, 1)
    detail = res.get("detail", {})
    if res["status"] == "reject":
        print(f"派单拒（{spec}）——{detail.get('reason', '不合口径')}")
        for v in detail.get("violations", []):
            print(f"  ✗ {v.get('id', '')}：{v.get('msg', '')}（{v.get('where', '')}）")
        for p in detail.get("problems", []):
            print(f"  ✗ {p}")
        if detail.get("stderr"):
            print(f"  ✗ 探活输出：{detail['stderr']}")
        return emit("dispatch", "reject", detail, 1)
    print(f"已派单：{detail['run_id']}")
    if detail.get("work_key"):
        print(f"  work：{detail['work_key']}"
              + (f"（rerun_of={detail['rerun_of']}）" if detail.get("rerun_of") else ""))
    print(f"  分支：{detail['branch']}｜worktree：{detail['worktree']}")
    print(f"  后端：{detail['backend']}｜席：{detail['seat'] or '（未指定）'}｜pid：{detail['session_pid']}")
    print(f"  产物落盘：{detail['output_file']}")
    print(f"  运行账：{detail['ledger']}")
    print("  异步：起完即返回，收稿走 `sih taskbook collect " + detail["run_id"] + "`")
    return emit("dispatch", "ok", detail, 0)


def cmd_collect(policy: dict, argv: list[str]) -> int:
    """收稿一单：读会话产物 → close 五项自动跑 → 机械合并收尾 → 落账 merged。"""
    args = list(argv)
    run_id: str | None = None
    repo: str | None = None
    main_dir: str | None = None
    wait: int | None = None
    baseline_file: str | None = None
    base_commit: str | None = None
    policy_path = POLICY
    while args:
        arg = args.pop(0)
        if arg == "--repo":
            repo = args.pop(0) if args else ""
        elif arg == "--main-checkout":
            main_dir = args.pop(0) if args else ""
        elif arg == "--wait":
            wait = int(args.pop(0)) if args else None
        elif arg == "--baseline":
            baseline_file = args.pop(0) if args else ""
        elif arg == "--base-commit":
            base_commit = args.pop(0) if args else ""
        elif arg == "--policy":
            policy_path = Path(args.pop(0)) if args else POLICY
        elif run_id is None:
            run_id = arg
        else:
            return emit("collect", "usage", f"不认的参数：{arg}", 2)
    if not run_id:
        return emit("collect", "usage", "用法：collect <run-id> [--repo 仓] [--main-checkout 路径]", 2)
    res = collect(run_id, policy=policy, repo_dir=Path(repo) if repo else None,
                  main_dir=Path(main_dir) if main_dir else None, wait_seconds=wait,
                  baseline_file=baseline_file, base_commit=base_commit)
    detail = res.get("detail", {})
    if res["status"] == "reject":
        print(f"收稿退人（{run_id}）——{detail.get('reason', '不合口径')}")
        for chk in detail.get("checks", []):
            mark = "✓" if chk.get("ok") else "✗"
            print(f"  {mark} {chk.get('label', '')}——{chk.get('detail', '')}")
        for st in detail.get("steps", []):
            mark = "✓" if st.get("ok") else "✗"
            print(f"  {mark} {st.get('step', '')}——{st.get('detail', '')}")
        for p in detail.get("problems", []):
            print(f"  ✗ {p}")
        return emit("collect", "reject", detail, 1)
    print(f"已收稿并合并：{detail['run_id']}（分支 {detail['branch']} → {detail['merged_into']}）")
    for st in detail.get("steps", []):
        mark = "✓" if st.get("ok") else "✗"
        print(f"  {mark} {st.get('step', '')}——{st.get('detail', '')}")
    print(f"  push：{detail.get('push', 'no')}")
    return emit("collect", "ok", detail, 0)


def cmd_cancel(policy: dict, argv: list[str]) -> int:
    args = list(argv)
    run_id: str | None = None
    repo: str | None = None
    reason = ""
    while args:
        arg = args.pop(0)
        if arg == "--repo":
            repo = args.pop(0) if args else ""
        elif arg == "--reason":
            reason = args.pop(0) if args else ""
        elif run_id is None:
            run_id = arg
        else:
            return emit("cancel", "usage", f"不认的参数：{arg}", 2)
    if not run_id:
        return emit("cancel", "usage", "用法：cancel <run-id> [--repo 仓] [--reason 理由]", 2)
    res = cancel(run_id, policy=policy, repo_dir=Path(repo) if repo else None, reason=reason)
    detail = res.get("detail", {})
    if res["status"] == "reject":
        print(f"取消拒（{run_id}）——{detail.get('reason', '不合口径')}")
        return emit("cancel", "reject", detail, 1)
    print(f"已正规取消 {run_id}：租约 {detail.get('lease_id', '')} 落 cancelled")
    return emit("cancel", "ok", detail, 0)


def cmd_runs(policy: dict, argv: list[str]) -> int:
    """运行账读面：装载即验＋重放汇总。

    `--ledger <账路>`：指定运行账（可指定账路的读面）——缺省＝本仓默认运行账。
    """
    args = list(argv)
    repo: str | None = None
    ledger_arg: str | None = None
    policy_path = POLICY
    while args:
        arg = args.pop(0)
        if arg == "--repo":
            repo = args.pop(0) if args else ""
        elif arg == "--ledger":
            ledger_arg = args.pop(0) if args else ""
        elif arg == "--policy":
            policy_path = Path(args.pop(0)) if args else POLICY
        else:
            return emit("runs", "usage", f"不认的参数：{arg}", 2)
    repo_dir = Path(repo).resolve() if repo else ROOT
    ledger = Path(ledger_arg).expanduser() if ledger_arg else (
        repo_dir / str(policy["runs"]["path"]))
    rows, problems = _load_rows_default(ledger, policy)
    summary = summarize_runs(rows, policy)
    if _is_default_runs_path(ledger, policy):
        ld = _ledgerdb()
        source = f"台账库 {ld.resolve_db_path(ld.load_policy(), None)}（流 {RUNS_STREAM}）"
    else:
        source = str(ledger)
    print(f"运行账：{source}（{summary['rows']} 行）")
    for ev, n in summary["by_event"].items():
        print(f"  {ev}：{n}")
    for r in summary["runs"]:
        print(f"  · {r['run_id']}｜{r['branch']}｜{r['backend']}｜{'→'.join(r['events'])}")
    if problems:
        for p in problems:
            print(f"  ✗ {p}")
        return emit("runs", "reject", {"problems": problems, "summary": summary}, 1)
    return emit("runs", "ok", summary, 0)


def cmd_runs_summary(policy: dict, argv: list[str]) -> int:
    """运行账汇总读面（只读）：行数＋事件分布＋每单事件序列。"""
    args = list(argv)
    ledger_arg: str | None = None
    while args:
        arg = args.pop(0)
        if arg == "--ledger":
            ledger_arg = args.pop(0) if args else ""
        else:
            return emit("runs-summary", "usage", f"不认的参数：{arg}", 2)
    ledger = Path(ledger_arg).expanduser() if ledger_arg else _runs_ledger(policy)
    rows, problems = _load_rows_default(ledger, policy)
    summary = summarize_runs(rows, policy)
    if problems:
        for p in problems:
            print(f"  ✗ {p}")
        return emit("runs-summary", "reject",
                    {"ledger": str(ledger), "problems": problems}, 1)
    return emit("runs-summary", "ok", {"ledger": str(ledger), "summary": summary}, 0)


def cmd_runs_append(policy: dict, argv: list[str]) -> int:
    """运行账写面：追一行运行事件（只追加；字段闭集照政策件，越型即拒）。

    `--ledger <账路>`：指定运行账（可指定账路的写面）——缺省＝本仓默认运行账。
    `--row <json>`：整行 JSON 入参（字段闭集由设备校验，不在命令面私设）。
    """
    args = list(argv)
    ledger_arg: str | None = None
    row_raw: str | None = None
    while args:
        arg = args.pop(0)
        if arg == "--ledger":
            ledger_arg = args.pop(0) if args else ""
        elif arg == "--row":
            row_raw = args.pop(0) if args else ""
        else:
            return emit("runs-append", "usage", f"不认的参数：{arg}", 2)
    if not row_raw:
        return emit("runs-append", "usage",
                    "用法：runs-append --ledger <账路> --row <整行 json>", 2)
    try:
        row = json.loads(row_raw)
    except json.JSONDecodeError as exc:
        return emit("runs-append", "reject", {"reason": f"--row 不是合法 JSON：{exc}"}, 2)
    if not isinstance(row, dict):
        return emit("runs-append", "reject", {"reason": "--row 必须是 JSON 对象"}, 2)
    ledger = Path(ledger_arg).expanduser() if ledger_arg else _runs_ledger(policy)
    try:
        written = append_run_event(row, ledger, policy)
    except PolicyError as exc:
        return emit("runs-append", "reject",
                    {"reason": f"运行账行越闭集：{exc}", "ledger": str(ledger)}, 1)
    return emit("runs-append", "ok",
                {"ledger": str(ledger), "run_id": written.get("run_id"),
                 "event": written.get("event")}, 0)


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.splitlines()[0])
        print("用法：taskbook lint <spec.md> | taskbook close [--worktree 路径]"
              " | taskbook dispatch <spec.md> | taskbook collect <run-id>"
              " | taskbook cancel <run-id> | taskbook runs")
        return emit("usage", "usage", "无参显用法", 2)
    op = argv[0]
    rest = argv[1:]
    policy_path = POLICY
    for i, a in enumerate(rest):
        if a == "--policy" and i + 1 < len(rest):
            policy_path = Path(rest[i + 1])
    try:
        policy = load_policy(policy_path)
    except PolicyError as exc:
        print(f"政策件红（失败关闭，不猜）：{exc}")
        return emit(op, "reject", {"policy": str(exc)}, 2)
    if op == "lint":
        return cmd_lint(policy, rest)
    if op == "close":
        return cmd_close(policy, rest)
    if op == "dispatch":
        return cmd_dispatch(policy, rest)
    if op == "collect":
        return cmd_collect(policy, rest)
    if op == "cancel":
        return cmd_cancel(policy, rest)
    if op == "runs":
        return cmd_runs(policy, rest)
    if op == "runs-summary":
        return cmd_runs_summary(policy, rest)
    if op == "runs-append":
        return cmd_runs_append(policy, rest)
    print(f"不认的子命令：{op}")
    return emit("usage", f"不认的子命令 {op}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
