"""会话收敛面（convergence）——F 轨迹求值＋CONV-03 缠斗判定＋best 快照选优。

授权链：工单批61（防缠斗机制终版）件4 → 本件 → engine.py（闸的投递与收口，
标记挂既有事件不新增事件型）＋ runner.py（强制收卷收 best 快照走判卷）。
判据公式住数学册 core/mathematical-model/session-convergence.toml
（CONV-01..06）；数值住探活册 core/law/liveness-policy.toml [convergence]
（**0／缺省＝闸休眠**——照 LIV-05 先例，引擎零字面量）。

口径（与数学册逐条对表）：
  * F ＝ 失败测试集（py/failure_set.py 求值：skip 不进 F、error 进 F、
    JSON/文本两提取面同一套三元组闭集）；
  * 观测三值（批72 公式 2）：green（F=∅ 有效）／fail（F≠∅ 有效）／
    gap（收集崩 rc∈{4,5} 或无身份——**F 无定义，不入序、不计时**，另账计数）；
  * progress（CONV-02）＝F 严格下降（F_new ⊊ F_old）——任何一例红转绿即
    进步，窗口归零；**F 缓慢改善的会话永不开火**（978 型负例）；
  * 全绿面（F=∅）不进窗口（归 LIV-04 全绿不交卷闸管——两闸各管各面，
    批68 蓝【新发现·乙】的教训）；
  * 缓刑级（CONV-03）：窗口（连续零 progress 的失败面观测数）≥ W_min →
    投提醒「失败集 X 轮未缩小，换路或交卷」——提醒不是判死；
  * 强制收卷级：缓刑投出后窗口再涨 W_min×mult → 收 **best 快照**走判卷
    （收口归 LIV-05 既有路径——`task.failed` 落账，不新增闭集值）；
  * best 快照（护栏）：候选必须有 run_tests 证据（没跑过测试的 diff 无资格
    参选）；每轮 |F| 新低时存档；判据＝通过数 desc → 失败数 asc → F 字典序。

判卷零 LLM：本件全部是账本面上的集合运算与排序，零模型调用。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import liveness

#: 收敛闸的 rule 码（成绩行照 `rule=CONV-03` 形制单列；不新增死因闭集值——
#: 终态走既有 task.failed／judged 路径）。
CONV_RULE = "CONV-03"

#: 缓刑提醒的投递标记（挂 model.requested 载荷——照 stall_nudge 先例，
#: 不新增事件型；带窗口锚＝换段重置，不占旧额度）。
CONV_PROBATION_MARK = "conv_probation"
#: 缓刑锚（本段首枚失败面观测的 F 指纹——F 一变即换段，不占旧额度）。
CONV_ANCHOR_MARK = "conv_anchor"

#: py/ 面的 F 求值器（单一装载面——判卷面与引擎面共用一份，零第二事实面）。
import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
#: py 面（引导件导入面：现布局＝py/；目标布局＝各设备 src 面，恒含引导件的家）。
_PY_DIRS = boot.import_surface_dirs()


def _failure_set_mod():
    """lazy import py/failure_set（部署缺 py/ 面＝返回 None——F 无数据，闸休眠）。"""
    for _d in _PY_DIRS:
        if _d not in sys.path:
            sys.path.insert(0, _d)
    try:
        import failure_set  # noqa: PLC0415
    except ImportError:
        return None
    return failure_set


# ────────────────────────────────────────────────────────────────────────
# 观测三值（批72 公式 2）：green／fail／gap
# ────────────────────────────────────────────────────────────────────────

#: 批87：**无有效证据**的机械闭集（目标没执行那几种形态）。
#:
#: 病根（smoke8 905 真工件）：跑测回执逐字为
#: `passed=true, returncode=0, acceptance_green=false`，summary 含
#: 「2 passed, **5 deselected**」——登记目标被 deselect（**未执行**）。旧口径下
#: rc=0 ⇒ 既不是 green 也不是 gap ⇒ 落进「失败 N 项」分支且 N=0 ⇒ 镜面渲成
#: 「最近一次跑测：失败 0 项」——**假绿**（目标压根没跑，却读成「跑了没败」）。
#:
#: 治法＝**如实分类**（不加阈值、不改判卷零 LLM）：目标 deselected／not_found／
#: 未收集／未执行 ⇒ **gap（无有效证据，F 无定义）**，与「有执行且零失败
#: （F=∅，真全绿）」严格分开。判据面在**这一件**求值，镜面／F 轨迹／best／gate
#: 四者同读它 ⇒ 四者同口径。
#:
#: 键名（结构键，ASCII）：读数面上的目标证据。
TARGET_EVIDENCE_KEY = "target_evidence"
TARGET_COVERED = "covered"        # 目标有执行证据（跑了，且读得出结论）
TARGET_MISSING = "missing"        # 目标没执行／没结论（deselected／not_found…）
TARGET_DESELECTED = "deselected"  # 目标被 deselect（pytest 计数行）

#: pytest 摘要行里的「N deselected」计数（机械文本判据——零题目知识）：
#: 形如 ``2 passed, 5 deselected in 0.42s``。
_DESELECTED_RE = None


def _deselected_count(text) -> int:
    """跑测输出里「deselected」计数（机械求值；取不到＝0）。

    口径：pytest 摘要行 ``N passed, M deselected in Xs`` 里的 M；也认
    ``M deselected`` 单独形。**只认数字＋deselected 这个词**（零题目知识）。
    """
    import re
    global _DESELECTED_RE
    if _DESELECTED_RE is None:
        _DESELECTED_RE = re.compile(r"(\d+)\s+deselected")
    total = 0
    for line in str(text or "").splitlines():
        for m in _DESELECTED_RE.finditer(line):
            total += int(m.group(1))
    return total


def _observed_nodes(result) -> list[str]:
    """这次跑测里**出现过结论**的测试身份（机械求值；零 LLM、零猜）。

    两源并集：
      * 读数面显式的结论表（`target_results`／`targets` 表：每项带 `id` 与
        `status`）——**只收有结论的**（passed／failed／error／skipped）；
        `not_found`／缺项＝**没有结论**（不算覆盖）；
      * 输出文本里逐行解析出的节点行（`PASSED <nodeid>`／`FAILED <nodeid>`
        等 pytest 摘要行）——形制通用，零题目知识。
    """
    if not isinstance(result, dict):
        return []
    out: list[str] = []
    rows = result.get("target_results")
    if not isinstance(rows, (list, tuple)):
        rows = result.get("targets")
    for row in (rows or []):
        if not isinstance(row, dict):
            continue
        tid = str(row.get("id") or row.get("node") or "").strip()
        if not tid:
            continue
        status = str(row.get("status") or row.get("outcome") or "").strip()
        if not status or status == "not_found":
            continue                       # 没结论＝没覆盖（不猜）
        out.append(tid)
    out += _parsed_nodes(_result_text(result))
    return out


def _parsed_nodes(text) -> list[str]:
    """输出文本 → 出现过结论的节点身份（pytest 摘要行形制；零题目知识）。

    认 ``PASSED``／``FAILED``／``ERROR``／``SKIPPED``／``XFAIL``／``XPASS``
    状态词后跟的 nodeid（形如 ``PASSED tests/test_x.py::test_y[param]``）。
    """
    import re
    if not text:
        return []
    pat = re.compile(r"^(?:PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\s+(\S+)")
    out: list[str] = []
    for line in str(text).splitlines():
        m = pat.match(line.strip())
        if m:
            out.append(m.group(1))
    return out


def _node_statuses(result) -> dict:
    """输出文本 → 节点身份 → 状态（passed／failed／error／skipped；机械、零猜）。

    口径：pytest 摘要行 ``PASSED <nodeid>``／``FAILED <nodeid>`` 等（形制通用，
    零题目知识）。**只有带状态词的节点行才进表**——没有状态＝没有结论。
    """
    import re
    text = _result_text(result)
    if not text:
        return {}
    pat = re.compile(
        r"^(?P<status>PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\s+(?P<node>\S+)")
    out: dict = {}
    for line in text.splitlines():
        m = pat.match(line.strip())
        if not m:
            continue
        status = m.group("status").lower()
        status = {"xpass": "passed", "xfail": "skipped"}.get(status, status)
        out.setdefault(m.group("node"), status)
    return out


def _result_text(result) -> str:
    """跑测回执里的可读文本（summary／failure_excerpt／output 并集）。"""
    if not isinstance(result, dict):
        return ""
    parts: list[str] = []
    for key in ("summary", "failure_excerpt", "output"):
        val = result.get(key)
        if isinstance(val, (list, tuple)):
            parts += [str(x) for x in val if x]
        elif val:
            parts.append(str(val))
    return "\n".join(parts)


def _not_found_ids(result) -> list[str]:
    """读数面显式报的「目标没找到」身份（not_found ⇒ 无有效证据）。"""
    if not isinstance(result, dict):
        return []
    out: list[str] = []
    rows = result.get("not_found")
    if isinstance(rows, (list, tuple)):
        for row in rows:
            if isinstance(row, dict):
                tid = str(row.get("id") or row.get("node") or "").strip()
                if tid:
                    out.append(tid)
            elif isinstance(row, str) and row.strip():
                out.append(row.strip())
    return out


def _declared_targets(result) -> list[str]:
    """这次跑测**声明要跑**的目标身份（机械求值；取不到＝空表＝不判缺证）。"""
    if not isinstance(result, dict):
        return []
    rows = result.get("targets")
    out: list[str] = []
    for row in (rows or []):
        if isinstance(row, dict):
            tid = str(row.get("id") or row.get("node") or "").strip()
            if tid:
                out.append(tid)
        elif isinstance(row, str) and row.strip():
            out.append(row.strip())
    return out


def target_evidence(result, targets=None) -> dict:
    """目标**有效证据**的机械求值（批87）。

    返回 ``{"covered": bool, "missing": [...], "deselected": int}``：

      * **covered** ＝ 登记目标**有执行证据**（跑了，且读得出结论）——
        真的全绿与「没跑」据此分得开；
      * **missing** ＝ 登记目标**没证据**的那些（deselected／not_found／
        未收集／未执行）；
      * **deselected** ＝ 输出里 deselect 的计数（pytest 计数行，只作留痕）。

    **判据面在这一件求值**（镜面／F 轨迹／best／gate 四者同读它 ⇒ 同口径）。

    口径（零题目知识、零阈值）：
      * `targets` 入参给了 ⇒ 以它为准（注册判据面给的验收目标）；没给 ⇒
        读数面自带 `targets`；仍没有 ⇒ **没有注册目标就没有「缺证」这回事**
        （照旧行为逐字节不变）。
      * 目标**有结论**（出现在节点行／结论表里）⇒ 覆盖；
        `not_found` 显式报出 ⇒ **缺证**（判卷器明说没这节点）。
      * 声明了目标、目标**没结论** ⇒ 缺证。deselect 计数**不单独定罪**——
        目标真跑过并 PASSED 时，同一次跑测里别的测试被 deselect 是常事
        （smoke8 1252 真工件：「4 passed, 34 deselected」而目标 PASSED ⇒
        那是真全绿，不是缺证）。
    """
    declared = [str(t).strip() for t in (targets or []) if str(t).strip()]
    if not declared:
        declared = _declared_targets(result)
    text = _result_text(result)
    deselected = 0
    if isinstance(result, dict):
        deselected = int(result.get("deselected") or 0)
    if not deselected:
        deselected = _deselected_count(text)
    observed = _observed_nodes(result)
    not_found = _not_found_ids(result)
    if not declared:
        # 没有注册目标 ⇒ 不判缺证（照旧）。但显式 not_found 仍是缺证。
        return {"covered": not not_found, "missing": list(not_found),
                "deselected": deselected}
    missing = [t for t in declared
               if t in not_found or not _target_observed(t, observed)]
    covered = not missing
    return {"covered": covered, "missing": missing, "deselected": deselected}


def _target_observed(target: str, observed) -> bool:
    """注册目标**有结论**吗（机械判据；参数化同族算命中）。

    命中口径：逐字相同；或目标是观测节点的前缀且分界在 ``::``／``[`` 处
    （参数化实例与其函数同族——``test_x`` ↔ ``test_x[param]``）。**不猜**：
    形不近（``test__api__fix_string`` vs ``test__api__fix_string_specific``
    这类**不同**节点）不算命中——那正是 smoke8 905 的病根（目标被 deselect，
    跑的却是**别的**同名族节点）。
    """
    tid = str(target or "").strip()
    if not tid:
        return False
    for node in observed or []:
        node = str(node)
        if node == tid:
            return True
        if node.startswith(tid + "[") or node.startswith(tid + "::"):
            return True
        if tid.startswith(node + "[") or tid.startswith(node + "::"):
            return True
    return False


def face_of(result, targets=None) -> str:
    """run_tests 结果 → 观测面（green／fail／gap；零题目知识）。

    批87：**目标没执行 ＝ gap**（无有效证据）——`deselected`／`not_found`／
    未收集／未执行时，F 无定义，**不得**与「有执行且零失败（F=∅）」混淆
    （smoke8 905 实证：目标被 deselect，旧口径落进「失败 0 项」＝假绿）。

    批87补一：**有注册目标且目标有结论时，按目标自己的结论判 green/fail**——
    不再被与目标无关的 `acceptance_green`／`narrowed` 标志卡住（smoke9 实测：
    1252 工件 `target_evidence` 读数 covered=True／missing=[]／deselected=34
    ——目标**真跑过且 PASSED**，但容器侧因工人给了 `-k` 选择器而标
    `acceptance_green=False`（narrowed），旧口径下 `face_of` 仍返回 **fail** ⇒
    会话永远收不了口，最后靠 529 后的 best 快照侥幸 pass，终态是 task.failed
    而非 task.completed）。
    口径（机械、零阈值）：
      * 有注册目标 ⇒ 目标**缺证**仍判 gap（无有效证据）；
      * 有注册目标且目标**有结论** ⇒ 按**目标结论**判：目标全过 ⇒ green；
        目标真败 ⇒ fail；
      * 有注册目标但目标**没有明确的 passed 结论**（skipped／xfail／状态不明）
        ⇒ 判 **gap**（批87补二）——**不得落回可见套件绿**
        （`acceptance_green=True`／`passed=True` 只说明**别的**测试绿了，
        目标压根没过 ⇒ 不许冒充全绿）；
      * **无注册目标** ⇒ 照旧口径逐字节不变（`result_green` → rc 判据）。
    """
    if not isinstance(result, dict):
        return "gap"
    # 批87：登记目标缺证 ⇒ 先判 gap（**先于** green／fail——目标没跑，
    # 无论可见套件多绿都不构成目标的有效证据）。
    ev = target_evidence(result, targets)
    declared = [str(t).strip() for t in (targets or []) if str(t).strip()]
    if not declared:
        declared = _declared_targets(result)
    if declared:
        if not ev["covered"]:
            return "gap"                # 目标缺证 ⇒ 无有效证据（F 无定义）
        # 目标有结论 ⇒ 按目标结论判（不被无关的 acceptance_green／narrowed 卡住）。
        tgt = target_outcome(result, declared)
        if tgt["failed"]:
            return "fail"
        if tgt["unknown"]:
            # 批87补二：目标**没有明确的 passed 结论**（skipped／xfail／
            # 状态不明）⇒ gap。**不落回可见套件绿**——目标没过就没有
            # 「验收全绿」这回事（`acceptance_green=True`／`passed=True`
            # 只说明别的测试绿了）。
            return "gap"
        if tgt["passed"]:
            return "green"
        # 目标有结论但三档皆空（理论上不可达）⇒ 照旧口径兜底。
    if liveness.result_green(result):
        return "green"
    rc = result.get("returncode")
    try:
        rc_i = int(rc)
    except (TypeError, ValueError):
        rc_i = -1
    if rc_i in (4, 5):
        return "gap"                    # 收集崩＝没跑到任何测试——F 无定义
    return "fail"


def target_outcome(result, targets) -> dict:
    """注册目标的**结论**（批87补一；机械求值、零 LLM、零猜）。

    返回 ``{"passed": [...], "failed": [...], "unknown": [...]}``——按目标身份
    归三档：
      * **passed** —— 目标行带 `PASSED`（或显式结论表 status=passed）；
      * **failed** —— 目标行带 `FAILED`／`ERROR`（或显式结论表 status∈{failed,
        error}）——**真败**（批87补一：目标真败仍判 fail，不许被绿色标志掩盖）；
      * **unknown** —— 有身份但状态不明（skipped 等）／取不到行。

    命中口径同 `target_observed`（逐字相同或参数化同族）。
    """
    declared = [str(t).strip() for t in (targets or []) if str(t).strip()]
    passed: list[str] = []
    failed: list[str] = []
    unknown: list[str] = []
    if not declared or not isinstance(result, dict):
        return {"passed": passed, "failed": failed, "unknown": unknown}
    statuses = _node_statuses(result)
    # 显式结论表（target_results／targets 带 status）优先——它比文本行更权威。
    explicit: dict = {}
    rows = result.get("target_results")
    if not isinstance(rows, (list, tuple)):
        rows = result.get("targets")
    for row in (rows or []):
        if not isinstance(row, dict):
            continue
        tid = str(row.get("id") or row.get("node") or "").strip()
        status = str(row.get("status") or row.get("outcome") or "").strip().lower()
        if tid and status:
            explicit[tid] = status
    for tid in declared:
        status = explicit.get(tid)
        if not status:
            for node, st in statuses.items():
                if _same_target(tid, node):
                    status = st
                    break
        if not status:
            unknown.append(tid)
        elif status in ("passed", "pass", "ok"):
            passed.append(tid)
        elif status in ("failed", "fail", "error"):
            failed.append(tid)
        else:
            unknown.append(tid)
    return {"passed": passed, "failed": failed, "unknown": unknown}


def _same_target(target: str, node: str) -> bool:
    """目标身份与观测节点是**同一个**吗（参数化同族算同一；形不近不算）。

    `test__api__fix_string` vs `test__api__fix_string_specific` —— **不同**
    （smoke8 905 的病根：跑的是别的同名族节点，目标压根没跑）。
    """
    tid = str(target or "").strip()
    node = str(node or "").strip()
    if not tid or not node:
        return False
    if node == tid:
        return True
    if node.startswith(tid + "[") or node.startswith(tid + "::"):
        return True
    if tid.startswith(node + "[") or tid.startswith(node + "::"):
        return True
    return False


def f_of(result, fs_mod=None) -> frozenset | None:
    """run_tests 结果 → 失败测试集 F（无数据＝None——gap 面不造集）。

    两源：①账本 summary.failure_targets（设备面已抽——规范路径）；
    ②回落＝summary∪failure_excerpt 文本提取（批72 抽取纪律——旧工件回放）。
    """
    if not isinstance(result, dict):
        return None
    rows = result.get("failure_targets")
    if isinstance(rows, (list, tuple)):
        return frozenset(str(x) for x in rows if str(x))
    mod = fs_mod or _failure_set_mod()
    if mod is None:
        return None
    parts: list[str] = []
    for part in (result.get("summary"), result.get("failure_excerpt")):
        if isinstance(part, (list, tuple)):
            parts += [str(x) for x in part if x]
        elif part:
            parts.append(str(part))
    text = "\n".join(parts)
    if not text.strip():
        return None
    try:
        return mod.failure_set_console(text)
    except mod.FailureSetError:
        return None                     # 抽不出唯一判定＝无数据（不造集）


def observe(result, fs_mod=None, targets=None) -> dict:
    """一次跑测结果 → 一条观测（face＋F＋n＋指纹；gap 面带原因另账）。

    批87：观测里带**目标有效证据**读数（`target_evidence`）——镜面／F 轨迹／
    best／gate 四者同读它 ⇒ 四者同口径（目标缺证不得任一处显示 F=∅／绿）。
    """
    face = face_of(result, targets)
    f = f_of(result, fs_mod) if face != "gap" else None
    ev = target_evidence(result, targets)
    return {
        "face": face,
        "f": f if face == "fail" else (f if face == "green" else None),
        "n": (len(f) if (face == "fail" and f is not None) else
              (0 if face == "green" else None)),
        "digest": ("" if f is None else _f_digest(f)),
        # 批87：目标证据（同口径读数；旧账无此键时是空读数——载荷不新增字段，
        # 这里只是观测字典的内部读数，调用方按需取）。
        "target_evidence": ev,
    }


#: 批87：best 快照的**基准语义**闭集（base-relative／incremental）。
#:
#: 病根（smoke8 1252 真工件）：第二局的 best 快照判卷报
#: 「patch does not apply」——快照的基准不唯一／不干净（增量快照相对上一版，
#: 不是相对基底 ⇒ 拿到干净副本上打不上）。故基准语义**写死**：best 快照一律
#: **base-relative**（相对会话基底）；增量基准的快照**不得**进 best。
BASE_RELATIVE = "base-relative"
INCREMENTAL = "incremental"


def replayable_base(blob) -> bool:
    """best 快照**可重放**吗（批87）——机械判据。

    可重放 ＝ 基准是 **base-relative**（相对会话基底）——拿到**干净副本**
    上能直接 apply（增量快照相对上一版，打不上干净副本 ⇒ 不可重放）。
    缺基准标识的旧快照按 base-relative 判（照旧语义逐字节不变）。
    """
    if not isinstance(blob, dict):
        return False
    kind = str(blob.get("base_kind") or BASE_RELATIVE)
    return kind == BASE_RELATIVE


def _f_digest(f: frozenset) -> str:
    """失败集指纹（F 字典序串的 sha 前 16——窗口锚与轨迹序列化共用）。"""
    import hashlib
    canon = "\x1f".join(sorted(f))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


# ────────────────────────────────────────────────────────────────────────
# F 轨迹与 CONV-03 窗口（纯函数——单测直调，账本面现算不设内存状态）
# ────────────────────────────────────────────────────────────────────────

def trajectory(history_rows, fs_mod=None, targets=None) -> dict:
    """工具历史（fold 的 history 行）→ F 轨迹（有效观测逐条＋gap/green 另账）。

    返回 {"rows": [...], "greens": int, "gaps": int}——rows 逐观测
    {face, n, digest, f}（face ∈ {fail, green}，时间序；gap 不入序只计数）。
    """
    tools = set(liveness.nc_tools()) if liveness.nc_tools() else set()
    conv_tools = set(liveness.convergence().get("tools") or []) or tools
    rows: list[dict] = []
    greens = gaps = 0
    for item in (history_rows or []):
        if not isinstance(item, dict):
            continue
        if str(item.get("tool") or "") not in conv_tools:
            continue
        obs = observe(item.get("result"), fs_mod, targets)
        if obs["face"] == "gap":
            gaps += 1
            continue
        if obs["face"] == "green":
            greens += 1
            rows.append({"face": "green", "n": 0, "digest": "", "f": []})
        else:
            f = obs["f"] if obs["f"] is not None else frozenset()
            rows.append({"face": "fail", "n": len(f), "digest": obs["digest"],
                         "f": sorted(f)})
    return {"rows": rows, "greens": greens, "gaps": gaps}


def stall_window(traj) -> tuple[int, str, int]:
    """（窗口, 本段锚, 失败面观测总数）——CONV-03 判据输入（纯函数）。

    窗口＝**自上次 progress 以来的失败面观测数**（从尾往前走，时间倒序）：
      * 相邻两观测（旧 rᵢ → 新 rᵢ₊₁）的 progress（CONV-02）＝
        F(rᵢ₊₁) ⊊ F(rᵢ)——倒序走到 rᵢ 时即查 `prev_f ⊊ F(rᵢ)`
        （prev_f＝刚处理过的新观测的 F；green 面 F=∅）；
      * 查到 progress 点即停——窗口保持已计的数（那正是 progress 之后的
        观测数）；全程无 progress＝窗口＝全部失败面观测；
      * 失败面观测计次；green 不计次也不归零（全绿面归 LIV-04——两闸各管
        各面；978 型：3 发红面＋19 发绿面 → 倒序遇红面即查到 progress，
        窗口＝0，永不误伤）。
    锚＝本段**最早**那枚失败面的 F 指纹（换段＝换局面，不占旧额度）。
    """
    rows = [r for r in (traj or {}).get("rows", [])
            if isinstance(r, dict) and r.get("face")]
    window = 0
    anchor = ""
    prev_face: str | None = None
    prev_f: frozenset = frozenset()
    for row in reversed(rows):
        face = str(row.get("face"))
        f_now = frozenset(row.get("f") or []) if face == "fail" else frozenset()
        if prev_face is not None and prev_f < f_now:
            break                      # progress 点（F 严格下降）——窗口即其后观测数
        if face == "fail":
            window += 1
            if not anchor:
                anchor = str(row.get("digest") or "")
        prev_face, prev_f = face, f_now
    total_fail = sum(1 for r in rows if r.get("face") == "fail")
    return window, anchor, total_fail


def probation_level(window: int, w_min: int) -> str:
    """当前窗口所处的级位（""＝未命中；"probation"＝缓刑；"force"＝强制收卷）。

    判据（CONV-03；mult 住册子 [convergence].close_window_mult）：
      * window ≥ w_min×mult ＝ 缓刑投出后再涨 w_min → 强制收卷；
      * window ≥ w_min ＝ 缓刑（投提醒，不判死）。
    w_min ≤ 0 ＝ 闸休眠（永不命中——照 LIV-05 先例）。
    """
    if w_min <= 0:
        return ""
    mult = liveness.conv_close_window_mult()
    if window >= w_min * mult:
        return "force"
    if window >= w_min:
        return "probation"
    return ""


# ────────────────────────────────────────────────────────────────────────
# best 快照（护栏：候选必须有 run_tests 证据；分层选优判据）
# ────────────────────────────────────────────────────────────────────────

def best_rank_key(cand: dict):
    """分层选优判据（工单件4）：通过数 desc → 失败数 asc → F 字典序。

    返回排序键（越小越优）：(-通过数, 失败数, F 串)。
    """
    n_pass = int(cand.get("n_pass") or 0)
    n_fail = int(cand.get("n_fail") or 0)
    f_sorted = sorted(str(x) for x in (cand.get("f") or []))
    return (-n_pass, n_fail, "\x1e".join(f_sorted))


def better_candidate(a: dict | None, b: dict) -> bool:
    """b 是否比 a 更该当 best（a 为 None＝b 入围）。判据＝best_rank_key 全序。"""
    if not isinstance(a, dict):
        return True
    return best_rank_key(b) < best_rank_key(a)


def select_best(candidates) -> dict | None:
    """候选清单 → best（分层判据；空表／无证据候选＝None——护栏 fail-closed）。

    批78 假绿护栏：候选若带 `guarded_test_touched` 标记（本次会话 diff 触碰过
    验证目标对应的测试文件），其 run_tests 证据**不作参选依据**——改过的测试
    跑出来的绿不是证据（marshmallow-1252 型假绿）。形与批61 的
    `has_run_tests_evidence` 同款：候选带标记，参选时过滤。
    """
    eligible = [c for c in (candidates or [])
                if isinstance(c, dict) and c.get("has_run_tests_evidence")
                and not c.get("guarded_test_touched")
                # 批87：**不可重放的快照不得进 best**——基准语义不是 base-relative
                # （增量快照相对上一版）的候选，拿到干净副本上打不上
                # （smoke8 1252 真工件：best 补丁判卷报「patch does not apply」）。
                and c.get("base_kind", BASE_RELATIVE) == BASE_RELATIVE]
    if not eligible:
        return None
    return min(eligible, key=best_rank_key)


def touched_files(diff_text: str) -> set[str]:
    """补丁文本 → 本次会话 diff **触碰过的文件集**（机械解析；零 LLM）。

    两形都认：`diff --git a/<p> b/<p>` 行（取 b/ 侧）与 `+++ b/<p>` 行；
    `/dev/null`（新增／删除侧）跳过。路径一律去前导 `b/`。
    """
    out: set[str] = set()
    for raw in str(diff_text or "").splitlines():
        line = raw.strip()
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                path = parts[3]
                if path.startswith("b/"):
                    out.add(path[2:])
        elif line.startswith("+++ "):
            path = line[4:].strip()
            if path.startswith("b/"):
                out.add(path[2:])
            elif path and path != "/dev/null":
                out.add(path)
    return out


def target_files(target_ids) -> set[str]:
    """验证目标 id 清单 → 对应**测试文件集**（机械映射；零 LLM、零猜）。

    id 形制 `tests/test_utils.py::test_x` → 文件 `tests/test_utils.py`；
    纯路径 id（无 `::` 但含 `/`）→ 自身；裸函数名（定位不出文件）→ **不映射**
    （映射不出就不算触碰——不猜）。
    """
    out: set[str] = set()
    for tid in (target_ids or []):
        raw = str(tid).strip()
        if not raw:
            continue
        head = raw.split("::", 1)[0].strip()
        if not head:
            continue
        if "::" not in raw and "/" not in head:
            continue                      # 裸名：定位不出文件（不猜）
        out.add(head.lstrip("/"))
    return out


def archive_on_new_low(candidates, obs: dict, diff_text: str,
                       n_pass: int, n_fail: int,
                       guarded_files=None) -> tuple[list, dict | None]:
    """|F| 新低 → 存档候选（护栏：diff 必须带 run_tests 证据才许入围）。

    obs face ∈ {fail, green}（green＝F=∅——978 型的 best 正是全绿那轮）；
    gap 面（F 无定义）不存档。返回 (新候选清单, 本轮存档的候选或 None)。

    批78 **假绿护栏**：本次会话 diff 触碰过**验证目标对应的测试文件**者，
    其 run_tests 证据不作参选依据——改过的测试跑出来的绿不算证据
    （marshmallow-1252 型：改测试后自跑绿入 best 存档）。机械判定：diff 文本
    解析出的触碰文件 ∩ 验证目标文件集 非空 ⇒ 候选带 `guarded_test_touched`
    标记（形与批61 的 `has_run_tests_evidence` 同款：候选留档可查，参选时过滤），
    且**不占新低标杆**（不合格的证据不设门槛）。
    """
    face = str(obs.get("face") or "")
    if face not in ("fail", "green"):
        return (candidates or []), None
    guarded = {str(x) for x in (guarded_files or []) if str(x)}
    guarded_hit = sorted(touched_files(diff_text) & guarded) if guarded else []
    f = obs.get("f")
    f_set = set(f or frozenset())
    if face == "green":
        f_set = set()                       # 绿面 F=∅（不认调用方给的集）
    if face == "fail" and not f_set:
        return (candidates or []), None     # 失败面必须带集（空集＝绿面的事）
    n = len(f_set)
    lows = [c for c in (candidates or []) if isinstance(c, dict)]
    # |F| 新低＝比现有**合格**候选的最小失败数更小（首个候选无条件入围）。
    # 假绿候选（guarded_test_touched）不设标杆——不合格的证据不设门槛。
    best_n = min((int(c.get("n_fail") or 0) for c in lows
                  if not c.get("guarded_test_touched")), default=None)
    if best_n is None or n < best_n:
        cand = {
            "f": sorted(f_set), "n_fail": n,
            "n_pass": int(n_pass or 0),
            "diff": str(diff_text or ""),
            "has_run_tests_evidence": True,
            # 批87：候选的基准语义（**base-relative**——相对会话基底；相对上一版
            # 的增量快照不可重放，不得进 best，见 select_best）。
            "base_kind": BASE_RELATIVE,
            # 批78 假绿护栏的标记（参选时过滤——见 select_best）。
            "guarded_test_touched": bool(guarded_hit),
            "guarded_files": guarded_hit,
            "digest": _f_digest(frozenset(f_set)),
        }
        return lows + [cand], cand
    return lows, None


def workspace_diff(work: Path, base_commit: str = "") -> tuple[str, str]:
    """会话工作区 → 当前补丁文本（与 runner._session_patch 同基线口径）。

    返回 (diff 文本, 错误原因)；抽不出＝("", 原因)——存档跳过（不造空 diff）。
    """
    work = Path(work)
    if not (work / ".git").is_dir():
        return "", "会话工作区不是 git 仓（抽不出补丁）"
    git = ["git", "-C", str(work)]
    try:
        subprocess.run(git + ["add", "-A", "-N"], capture_output=True,
                       text=True, timeout=120)
        argv = git + ["diff", base_commit] if base_commit else git + ["diff", "HEAD"]
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return "", f"抽补丁失败：{exc}"
    if proc.returncode != 0:
        detail = ((proc.stdout or "") + (proc.stderr or "")).strip()[-300:]
        return "", f"抽补丁失败：{detail}"
    return proc.stdout, ""


# ══════════════════════════════════════════════════════════════════════
# park 判定（批61 件5；三路径收卷的激活面——零人为常数，全部引用 CONV 判据）
# ══════════════════════════════════════════════════════════════════════

def park_verdict(traj, w_min: int | None = None) -> dict:
    """F 轨迹 → park 三态判定（终结判据唯一：CONV-03 缠斗，或 F(S)=∅ 收敛达成）。

    三态（工单件5）：
      * "converged" —— 收敛达成：末枚有效观测是绿面（F=∅）——路径 A 终结（会话
        的题已做完，park 无意义）；
      * "stall"     —— CONV-03 判缠斗（窗口 ≥ W_min）——路径 A 终结（真缠斗，
        不 park——park 是给「还在进步却被墙钟切断」的会话续命，不是给缠斗续命）；
      * "healthy"   —— 其余（在进步／窗口未满）——路径 B：park 进待续队列。
    W_min 缺省现读探活册（0＝闸休眠 → stall 永不成立——休眠代 park 判据退化为
    「未收敛即 healthy」，照 LIV-05 先例由跑批配置面给数值）。
    """
    if w_min is None:
        w_min = liveness.conv_w_min()
    rows = [r for r in (traj or {}).get("rows", []) if isinstance(r, dict)]
    last = rows[-1] if rows else None
    if last is not None and str(last.get("face")) == "green":
        return {"state": "converged", "window": 0}
    window, _anchor, _total = stall_window(traj)
    if w_min > 0 and window >= w_min:
        return {"state": "stall", "window": window}
    return {"state": "healthy", "window": window}
