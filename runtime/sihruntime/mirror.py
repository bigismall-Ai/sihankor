"""进步镜面（progress mirror）——诚实的镜子：如实记账 ＋ 冷热对转。

授权链：工单批78（用户 2026-11-29 两针：「每步是否有进步的正途＝上下文装配当
诚实的镜子」＋「冷热按相反转」）→ 法册 core/law/context-kinds.toml [progress_mirror]
段（相判定 CONV-07 ＋ 冷热对转判据）→ 本件（纯函数现算）→ runtime/sihruntime/
context.py 进步镜段（装配投递）。

判卷零 LLM：本件全部是账本面集合运算与机械折叠，零模型调用。

**判官路径撤除**（用户 2026-11-29）：一切预测式停机判据（轮数阈值／学习权重／拟合
分布）对某模型×任务×时代分布过拟合；978 与缠斗在 F 恒定观测面上不可分。引擎的正途
＝上下文装配当**诚实的镜子**：如实记账 ＋ 冷热装配，判断交回模型。故本件只做两件事：

  ① **相判定**（CONV-07）：相不是物的属性，是相的属性——走**既有语义**现算，
     **零新阈值常数**（不发明任何数字）：
       phase(s) = construct ⟺ (step(s) ∈ phase_fix_steps) ∨ (landed_edits(s) ≠ ∅)
       phase(s) = explore   ⟺ ¬construct
     step(s)＝本轮所在步的 id（既有计划步 id 闭集，判据住法册）；landed_edits(s)＝
     本会话**已落地**的编辑集（账本事实：落地编辑的工具名闭集住法册
     `[progress_mirror].land_tools`——write_file／edit_file／apply_patch 落地，
     落地与否由账上结果判，不由模型自述；本件不认工具名，工具名由引擎折时间线
     时从法册现读）。
  ② **冷热对转**：同一物证两相身份相反——
       探查相：探查轨迹与发现常驻**热面**；施工史与失败尝试**细节**进**冷面**；
       施工相：**当前补丁态**＋**F 目标**＋探查结论**浓缩版**＋失败尝试的**结论级
               一句话**进热面；**原始轨迹**与失败细节进冷面。
     即：轨迹与尝试清单两物在两相里身份相反（探查相轨迹热／尝试冷；施工相轨迹冷
     （浓缩版留热面）／尝试热（结论级一句话留热面））。重复证据与预算镜像两相皆热
     （重复证据＝**本轮**提议对历史提议的标记；预算＝机械事实）。

本件的输入是**账本面时间线**（行序即事实序），输出是镜面载荷（热块＋冷块）。
调用方（引擎）负责把会话账折成时间线；折法与本件无关（各自只求值）。
"""
from __future__ import annotations

from .canon import canonical_json, sha16

#: 相的两值（闭集；判据住法册 [progress_mirror] 段，代码零私设步名）。
PHASE_EXPLORE = "explore"
PHASE_CONSTRUCT = "construct"

#: 时间线行的三种型（账本面折出来的机械分类，代码零私设事件型）。
ROW_RUN = "run"          # 一次跑测观测（face/f/n/digest）
ROW_EDIT = "edit"        # 一次**已落地**的编辑（path/sha）
ROW_PROPOSE = "propose"  # 一次提案（path/sha）——未必落地
ROW_PROBE = "probe"      # 一次**探针**读数（outcome/n_failed/f）——批81

#: 镜面的六块（工单件1：批78 五块 ＋ 批81 探针现状块）；块名闭集住本件。
BLOCKS = ("f_now", "traj", "attempts", "repeats", "budget", "probe")

#: 批82：另加两块（指令块／断粮块）——**空则不进载荷**（无指令无断粮的会话，
#: 载荷逐字节不变，见 fold_mirror 的零回归纪律）。
BLOCK_DIRECTIVE = "directive"
BLOCK_STARVE = "starve"

#: 探针三值（判据住法册 [probe_channel].outcomes；码里零私设闭集值）。
PROBE_GREEN = "green"
PROBE_FAIL = "fail"
PROBE_GAP = "gap"


# ────────────────────────────────────────────────────────────────────────
# 一、相判定（CONV-07）
# ────────────────────────────────────────────────────────────────────────

def phase_of(step_id: str, landed: bool, policy: dict) -> str:
    """相判定（CONV-07）：步语义（既有步 id 闭集）＋ apply/edit 是否落地。

    两条**既有语义**，零新阈值常数：
      ① 本轮所在步 id ∈ policy["phase_fix_steps"]（apply／verify／commit 族）；
      ② 本会话已有**落地**的编辑（账本事实，不采信模型自述）。
    任一成立＝施工相；否则＝探查相。
    """
    fix = {str(x) for x in ((policy or {}).get("phase_fix_steps") or [])}
    if str(step_id or "") in fix:
        return PHASE_CONSTRUCT
    if landed:
        return PHASE_CONSTRUCT
    return PHASE_EXPLORE


# ────────────────────────────────────────────────────────────────────────
# 二、账本面时间线 → 镜面五块（纯函数；同输入同输出逐字节同）
# ────────────────────────────────────────────────────────────────────────

def _runs(rows) -> list[dict]:
    return [r for r in (rows or []) if isinstance(r, dict) and r.get("kind") == ROW_RUN]


def _fset(row) -> frozenset:
    return frozenset(str(x) for x in ((row or {}).get("f") or []))


def _effect(before, after) -> tuple[str, str]:
    """一次编辑对 F 的影响（机械比较；不猜、不评）。

    返回 (短标签, 一句话)：``不变``／``缩小``／``变大``／``变了``／``未验``。
    """
    if after is None:
        return ("未验", "其后无跑测——这处改动还没对过证")
    fb, fa = _fset(before), _fset(after)
    if fb == fa:
        return ("不变", "动了它，F 不变")
    if fa < fb:
        return ("缩小", "动了它，F 缩小")
    if fb < fa:
        return ("变大", "动了它，F 变大")
    return ("变了", "动了它，F 变了（有进有出）")


def repeat_evidence(rows) -> list[dict]:
    """重复证据块（**公开面**）——状态条件指令件用同一份机械判定。

    与镜面热/冷两相用的是**同一份**证据（零第二事实面）：完全重复／同文件
    重复的提案 ＋ 同一失败面重复跑测。
    """
    return _repeat_rows(rows)


def _attempt_rows(rows) -> list[dict]:
    """独立尝试清单：**尝试**逐条（落地与未落地都记，各自带落地标记）。

    两类尝试都进清单（镜子要诚实——propose 了却没落地也是事实）：
      * 已落地（write_file／edit_file／apply_patch 落地）→ 行带 landed=True，
        效果＝「动了它，F 不变／缩小／变大／变了」（前后跑测面机械比较）；
      * 未落地（提案未应用）→ 行带 landed=False，效果＝「未落地（提案未应用）」。
    按 path＋新内容指纹去重（distinct edit：同一处改动不重复记）。
    """
    runs = _runs(rows)
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    all_rows = [r for r in (rows or []) if isinstance(r, dict)]
    for i, row in enumerate(all_rows):
        kind = row.get("kind")
        if kind not in (ROW_EDIT, ROW_PROPOSE):
            continue
        path = str(row.get("path") or "")
        sha = str(row.get("sha") or "")
        key = (path, sha)
        if not path or key in seen:
            continue                      # 同一次尝试不重复记（distinct）
        seen.add(key)
        if kind == ROW_PROPOSE:
            out.append({"path": path, "sha": sha, "landed": False,
                        "effect": "未落地",
                        "effect_note": "未落地（提案未应用）",
                        "n_before": None, "n_after": None})
            continue
        before = None
        after = None
        for r in runs:
            if _row_pos(all_rows, r) < i:
                before = r
            elif after is None:
                after = r
        effect, note = _effect(before, after)
        out.append({
            "path": path, "sha": sha, "landed": True,
            "effect": effect, "effect_note": note,
            "n_before": (before or {}).get("n") if before is not None else None,
            "n_after": (after or {}).get("n") if after is not None else None,
        })
    return out


def _row_pos(all_rows, target) -> int:
    for i, r in enumerate(all_rows):
        if r is target:
            return i
    return len(all_rows)


def _repeat_rows(rows) -> list[dict]:
    """重复证据：本轮提议 vs 历史提议的重复标记 ＋ 跑测面的同面重复。

    两类都是机械判定（零 LLM、零阈值）：
      ① 提案重复：同一 path＋同一新内容指纹＝**完全重复**；同 path 不同内容＝
         **同文件重复**（换了写法，动的还是那个地方）。
      ② 跑测重复：连续同失败面指纹的跑测＝**同一失败面重复跑测**（缠斗的直接
         证据面——|F| 恒定）。
    """
    all_rows = [r for r in (rows or []) if isinstance(r, dict)]
    proposes = [r for r in all_rows if r.get("kind") == ROW_PROPOSE]
    out: list[dict] = []
    for i, row in enumerate(proposes):
        path = str(row.get("path") or "")
        sha = str(row.get("sha") or "")
        same = [j for j, prev in enumerate(proposes[:i])
                if str(prev.get("path") or "") == path
                and str(prev.get("sha") or "") == sha]
        samefile = [j for j, prev in enumerate(proposes[:i])
                    if str(prev.get("path") or "") == path and path]
        if same:
            out.append({"kind": "propose", "level": "完全重复", "path": path,
                        "against": [j + 1 for j in same],
                        "note": f"与第 {'、'.join(str(j + 1) for j in same)} 版"
                                f"完全重复（同一目标、同一结果）"})
        elif samefile:
            out.append({"kind": "propose", "level": "同文件重复", "path": path,
                        "against": [j + 1 for j in samefile],
                        "note": f"与第 {'、'.join(str(j + 1) for j in samefile)} 版"
                                f"同文件重复（写法不同，动的还是同一个地方）"})
    # 跑测面的同面重复：相邻同 digest 的跑测（|F| 恒定）
    runs = _runs(all_rows)
    streak = 0
    last_digest = ""
    for r in runs:
        digest = str(r.get("digest") or "")
        if digest and digest == last_digest:
            streak += 1
        else:
            streak = 0
            last_digest = digest
    if streak >= 1 and len(runs) >= 2:
        out.append({"kind": "run", "level": "同一失败面重复跑测", "path": "",
                    "against": [], "streak": streak + 1,
                    "digest": last_digest,
                    "note": f"最近 {streak + 1} 次跑测失败面一模一样"
                            f"（d={last_digest[:12]}）——没缩小"})
    return out


def _traj_brief(traj) -> list[str]:
    """探查结论浓缩版（brief 化，非原始轨迹）——一行说完跑测史。"""
    if not traj:
        return []
    faces = []
    for row in traj:
        if row.get("face") == "green":
            faces.append("绿")
        else:
            faces.append(f"红(n={row.get('n')})")
    head = " → ".join(faces[-4:])
    return [f"跑测史（浓缩）：{len(traj)} 次观测｜{head}"]


def _probe_rows(rows) -> list[dict]:
    """探针观测行（批81）——探针**读数**不是跑测，故独立成行型。"""
    return [r for r in (rows or [])
            if isinstance(r, dict) and r.get("kind") == ROW_PROBE]


def _probe_block(probes) -> dict:
    """探针现状块（批81）——「模型对 bug 的理解第一次有了可跑的检验读数」。

    三值（判据住法册 [probe_channel].outcomes，闭集＝green／fail／gap）：
      * **green**：探针全过——**真信号**（模型的理解被自己的探针检验过且通过）；
      * **fail** ：探针有挂——**真信号**（探针证伪了模型当前的理解）；
      * **gap**  ：收集崩／跑不起来——**无读数**（既不是过也不是挂，如实标 gap）。

    探针**不是**验收面：探针的 F 是「探针自己的失败集」，不进 F（验收面的失败集）。
    """
    probes = _probe_rows(probes)
    if not probes:
        return {"runs": 0, "outcome": "", "n_failed": 0, "f": [],
                "headline": "", "rows": []}
    last = probes[-1]
    outcome = str(last.get("outcome") or "")
    n_failed = int(last.get("n_failed") or 0)
    failed = [str(x) for x in (last.get("f") or [])]
    if outcome == PROBE_GREEN:
        head = (f"最近一次探针：全过（{last.get('n_total') or 0} 个探针全绿）"
                f"——**真信号**：你的理解被自己的探针检验过且通过")
    elif outcome == PROBE_FAIL:
        shown = "、".join(failed[:3])
        more = f" …+{len(failed) - 3}" if len(failed) > 3 else ""
        head = (f"最近一次探针：**挂 {n_failed} 项**｜{shown}{more}"
                f"——**探针证伪了你的当前理解**（这不是验收面的失败，是你自己"
                f"写的检验挂的）")
    elif outcome == PROBE_GAP:
        head = ("最近一次探针：收集崩／跑不起来——**无读数**"
                "（既不是过也不是挂；探针本身要先能跑起来）")
    else:
        head = f"最近一次探针：读数不明（outcome={outcome!r}）——如实标缺"
    return {"runs": len(probes), "outcome": outcome, "n_failed": n_failed,
            "n_total": int(last.get("n_total") or 0), "f": failed,
            "headline": head, "rows": probes}


def _f_now_block(runs, probe_block=None) -> dict:
    """F 现状（当前失败测试集）——**0 次跑测如实标「0 次跑测」**。

    病根面（pydicom-1031）：200 轮 0 次跑测的会话，若上下文不端「0 次跑测」，
    模型就会把「没跑」当成「全绿」——镜子不诚实，模型就瞎。

    **批81 两态化**（工单件2：verify_targets 空/非空两态化＋从零面 F 锚点）：
      * **F 非空** ＝ 现状（照旧：有失败面就是有失败面）；
      * **F 空 ∧ 有探针** ＝ 「探针全绿」（**真信号**：可见套件全绿不是证据，
        自己的探针全绿才是）；
      * **F 空 ∧ 无探针** ＝ 「**无观测面**」（如实：可见套件全绿**不等于任务
        完成**——真验收在扣发面；没有探针就没有任何检验面，模型无从判断自己
        的理解对错）。

    **零回归纪律（两条）**：
      ① headline 正文**在没有探针时逐字节不变**（照批80 教训：新语义不许改旧
         臂的请求字节——「镜面 v2 只住装配面」同款：零新增红比新增措辞贵）；
      ② 本块**不新增返回键**——`state` 另由 `f_now_state()` 单独求值（不进载荷
         ⇒ 载荷 version 逐字节不变 ⇒ 现网装配字节零漂移）。两态的**装配读数**
         差异靠「有探针时 headline 变 ＋ 镜面多出「探针现状」段」承载。
    """
    probe_block = probe_block or {}
    has_probe = bool(probe_block.get("runs"))
    if not runs:
        if has_probe:
            head = ("0 次跑测（**没跑过**——可见套件没有失败面读数）；"
                    "但探针有读数：**探针面才是你的检验面**"
                    "（见「探针现状」段）")
        else:
            head = ("0 次跑测（**没跑过**——没有失败面读数可端；"
                    "没跑不等于全绿，别拿没跑过的当过了）")
        return {"runs": 0, "face": "none", "n": None, "f": [], "headline": head}
    last = runs[-1]
    face = str(last.get("face") or "")
    if face == "green":
        if has_probe:
            extra = ("可见套件全绿**不是**完成证据——**探针全绿**才是"
                     "（见「探针现状」段）"
                     if probe_block.get("outcome") == PROBE_GREEN else
                     "可见套件全绿，但**探针有挂**——探针证伪了你的当前理解"
                     "（见「探针现状」段）")
            head = f"最近一次跑测：全绿（F=∅，n=0）——{extra}"
        else:
            head = "最近一次跑测：全绿（F=∅，n=0）"
    elif face == "gap":
        head = ("最近一次跑测：收集崩（rc∈{4,5}）——**F 无定义**，"
                "这一轮没有失败面读数（别当全绿）")
    else:
        ids = [str(x) for x in (last.get("f") or [])]
        shown = "、".join(ids[:3])
        more = f" …+{len(ids) - 3}" if len(ids) > 3 else ""
        head = (f"最近一次跑测：失败 {last.get('n')} 项｜{shown}{more}")
    return {"runs": len(runs), "face": face, "n": last.get("n"),
            "f": [str(x) for x in (last.get("f") or [])], "headline": head}


#: F 段两态语义的状态闭集（批81；判据由 f_now_state 求值，**不进载荷**）。
F_STATE_CURRENT = "current"              # F 非空＝现状
F_STATE_NO_OBSERVATION = "no_observation"  # F 空 ∧ 无探针＝无观测面
F_STATE_PROBE_GREEN = "probe_green"        # F 空 ∧ 有探针 ∧ 全绿＝真信号
F_STATE_PROBE_FAIL = "probe_fail"          # F 空 ∧ 有探针 ∧ 有挂＝证伪


def f_now_state(runs, probes=None) -> str:
    """F 段两态语义（批81）——**结构化读数**，不进镜面载荷（载荷字节零漂移）。

    判据（机械、零 LLM）：
      * F 非空（最后一次跑测有失败面）＝ `current`（现状）；
      * F 空 ∧ 有探针且探针全绿 ＝ `probe_green`（**真信号**：可见套件全绿不是
        证据，自己的探针全绿才是）；
      * F 空 ∧ 有探针但探针挂／无读数 ＝ `probe_fail`（探针证伪了当前理解）；
      * F 空 ∧ 无探针 ＝ `no_observation`（**无观测面**：可见套件全绿**不等于
        任务完成**——真验收在扣发面；没有探针就没有检验面）。

    入参口径：`runs`＝**跑测行**（探针行不参与 F 判定——探针不是验收面）；
    `probes`＝探针行（可与 runs 同一份时间线，本件按行型自取）。
    """
    runs = [r for r in (runs or [])
            if isinstance(r, dict) and r.get("kind") == ROW_RUN]
    probe = _probe_block(probes or [])
    f_empty = True
    if runs:
        f_empty = str(runs[-1].get("face") or "") == "green"
    if not f_empty:
        return F_STATE_CURRENT
    if not probe.get("runs"):
        return F_STATE_NO_OBSERVATION
    return (F_STATE_PROBE_GREEN if probe.get("outcome") == PROBE_GREEN
            else F_STATE_PROBE_FAIL)


def fold_mirror(rows, step_id: str, budget: dict | None = None,
                policy: dict | None = None, directives=None,
                starve: dict | None = None) -> dict:
    """账本面时间线 → 镜面载荷（五块 ＋ 相 ＋ 冷热分派）。

    返回：
      {"phase": …, "step": …, "hot": {块: [行]}, "cold": {块: [行]},
       "blocks": {块: 结构化数据}, "version": "pm:<sha16>"}

    **热冷分派＝冷热对转**（同一物证两相身份相反）：
      探查相：f_now／traj(全)／repeats／budget 热；attempts(全) 冷；
      施工相：f_now／attempts(一句话)／traj(浓缩版)／repeats／budget 热；
              traj(全)／attempts(细节) 冷。

    **批82 两块新面**（指令块／断粮块）：条件为真期间**每轮在场**的指令行
    （带未遵循计数）与装配面断粮的冷面摘要。两块**只在有内容时进载荷**——
    无指令无断粮的会话，载荷与 `version` 逐字节不变（零回归纪律，同探针块）。
    """
    policy = policy or {}
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    runs = _runs(rows)
    tail_n = int(policy.get("traj_tail") or 8)
    attempt_cap = int(policy.get("attempt_cap") or 8)
    repeat_cap = int(policy.get("repeat_cap") or 8)
    probe_cap = int(policy.get("probe_cap") or 3)
    traj = runs[-tail_n:]
    attempts = _attempt_rows(rows)[-attempt_cap:]
    repeats = _repeat_rows(rows)[-repeat_cap:]
    # 相判定的「落地」只认真落地（ROW_EDIT）——提案未落地**不算**已施工。
    landed = any(bool(a.get("landed")) for a in attempts)
    phase = phase_of(step_id, landed, policy)
    # 探针块（批81）——探针读数**先算**，F 段的两态语义要用它（有无探针）。
    probe = _probe_block(rows)
    f_now = _f_now_block(runs, probe)

    blocks = {
        "f_now": f_now,
        "traj": {"full": traj, "brief": _traj_brief(traj)},
        "attempts": {"full": attempts, "brief": _attempt_brief(attempts)},
        "repeats": {"full": repeats},
        "budget": {"full": dict(budget or {})},
    }
    # 批81：探针块**只在有探针读数时进载荷**——无探针会话的载荷结构与 version
    # 逐字节不变（零回归：现网装配字节零漂移）。
    if probe.get("runs"):
        blocks["probe"] = {"full": probe, "rows": probe.get("rows") or []}
    # 批82：指令块／断粮块**只在有内容时进载荷**——无指令无断粮的会话载荷逐字节
    # 不变（同探针块的零回归纪律）。
    directive_block = _directive_block(directives)
    starve_block = _starve_block(starve)
    if directive_block.get("rows"):
        blocks[BLOCK_DIRECTIVE] = directive_block
    if starve_block.get("rows"):
        blocks[BLOCK_STARVE] = starve_block
    hot: dict[str, list] = {}
    cold: dict[str, list] = {}
    probe_lines = _probe_lines(probe, probe_cap)
    if phase == PHASE_EXPLORE:
        hot["f_now"] = [f_now["headline"]]
        hot["traj"] = _traj_lines(traj)
        hot["repeats"] = _repeat_lines(repeats)
        hot["budget"] = _budget_lines(budget or {})
        cold["attempts"] = _attempt_lines(attempts)
    else:
        hot["f_now"] = [f"F 目标（当前失败集）：{f_now['headline']}"]
        hot["attempts"] = _attempt_lines(attempts, brief=True)
        hot["traj"] = list(blocks["traj"]["brief"])
        hot["repeats"] = _repeat_lines(repeats)
        hot["budget"] = _budget_lines(budget or {})
        cold["traj"] = _traj_lines(traj)
        cold["attempts"] = _attempt_lines(attempts)
    # 探针现状块（批81）：**两相皆热**——探针是检验面，与相无关（照批78
    # 「重复证据与预算镜像两相皆热」先例：机械事实，不随相翻转）。
    if probe_lines:
        hot["probe"] = probe_lines
    # 批82：指令块与断粮块**两相皆热**——指令是当前状态（机械事实），断粮是
    # 装配层政策（当轮事实）；都不随相翻转（同「重复证据与预算镜像」先例）。
    if directive_block.get("rows"):
        hot[BLOCK_DIRECTIVE] = list(directive_block["rows"])
    if starve_block.get("rows"):
        hot[BLOCK_STARVE] = list(starve_block["rows"])
    payload = {"phase": phase, "step": str(step_id or ""),
               "hot": hot, "cold": cold, "blocks": blocks}
    payload["version"] = "pm:" + sha16(canonical_json(payload))
    return payload


def _directive_block(directives) -> dict:
    """指令块（批82）——条件为真期间**每轮在场**的指令行（带未遵循计数）。

    入参＝引擎算好的候选（每条带 id／text／counter）。文案**逐字**来自法册；
    计数行也是法册模板（引擎填两个数字）。**空表 ⇒ 空块**（不进载荷）。
    """
    rows: list[str] = []
    items: list[dict] = []
    for row in directives or []:
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        counter = str(row.get("counter") or "").strip()
        line = f"{text}（{counter}）" if counter else text
        rows.append(line)
        items.append({"id": str(row.get("id") or ""), "text": text,
                      "counter": counter})
    return {"rows": rows, "items": items}


def _starve_block(starve) -> dict:
    """断粮块（批82）——装配面断粮的冷面摘要（工具＋入参＋可取回的 ref）。

    入参＝引擎算好的断粮事实 {"note": 文案, "lines": [一行摘要…]}。**空 ⇒ 空块**
    （不进载荷）。
    """
    starve = starve if isinstance(starve, dict) else {}
    note = str(starve.get("note") or "").strip()
    lines = [str(x) for x in (starve.get("lines") or []) if str(x).strip()]
    rows: list[str] = []
    if note:
        rows.append(note)
    rows.extend(lines)
    return {"rows": rows, "note": note, "lines": lines}


def _probe_lines(probe: dict, cap: int = 3) -> list[str]:
    """探针现状块的正文行（人话；探针**不是**验收面——明说它在哪儿）。"""
    if not probe or not probe.get("runs"):
        return []
    head = str(probe.get("headline") or "")
    lines = [head] if head else []
    failed = [str(x) for x in (probe.get("f") or [])]
    if failed:
        lines.append("  挂的探针：" + "、".join(failed[:cap]))
    lines.append("  （探针是你自己的检验面——**不进交卷补丁、不进判卷**；"
                 "可见套件全绿不等于任务完成，真验收在扣发面）")
    return lines


def _attempt_brief(attempts) -> list[str]:
    """失败尝试的**结论级一句话**（brief 化；细节留冷面）。"""
    if not attempts:
        return []
    return [f"{a.get('path') or '?'}｜{a.get('effect_note') or ''}".strip()
            for a in attempts]


def _attempt_lines(attempts, brief: bool = False) -> list[str]:
    if not attempts:
        return []
    if brief:
        return [f"· {a.get('path') or '?'}｜{a.get('effect_note') or ''}"
                for a in attempts]
    lines = []
    for a in attempts:
        nb, na = a.get("n_before"), a.get("n_after")
        seg = "（无跑测读数）" if nb is None and na is None else \
            f"（红 n={nb} → 红 n={na}）"
        lines.append(f"· {a.get('path') or '?'}｜{a.get('effect_note') or ''}{seg}")
    return lines


def _traj_lines(traj) -> list[str]:
    if not traj:
        return ["（无跑测观测——**0 次跑测**，没有 |F| 轨迹可端）"]
    lines = []
    for row in traj:
        face = "绿" if row.get("face") == "green" else \
            ("跳(收集崩)" if row.get("face") == "gap" else f"红(n={row.get('n')})")
        ids = [str(x) for x in (row.get("f") or [])]
        shown = ""
        if ids:
            head = "、".join(ids[:2])
            more = f" …+{len(ids) - 2}" if len(ids) > 2 else ""
            shown = f"｜{head}{more}"
        lines.append(f"· {face} d={str(row.get('digest') or '-')[:12]}{shown}")
    return lines


def _repeat_lines(repeats) -> list[str]:
    if not repeats:
        return []
    return [f"· {r.get('level') or ''}｜{r.get('note') or ''}".rstrip("｜")
            for r in repeats]


def _budget_lines(budget: dict) -> list[str]:
    """预算镜像：墙钟/token 已耗（机械事实照实端上；缺项就不端）。"""
    lines = []
    calls = budget.get("calls")
    if calls is not None:
        cap = budget.get("calls_cap")
        tail = f"／上限 {cap}" if cap else ""
        lines.append(f"· 模型调用 {calls} 次{tail}")
    tin, tout = budget.get("tokens_in"), budget.get("tokens_out")
    if tin is not None or tout is not None:
        cap = budget.get("tokens_cap")
        tail = f"／上限 {cap}" if cap else ""
        lines.append(f"· token 入 {tin or 0}／出 {tout or 0}{tail}")
    wall = budget.get("wall_s")
    if wall is not None:
        lines.append(f"· 墙钟已耗 {wall} 秒")
    idle = budget.get("since_last_event_s")
    if idle is not None:
        lines.append(f"· 距上次落账 {idle} 秒")
    return lines


# ────────────────────────────────────────────────────────────────────────
# 三、人话折叠（热面正文；冷面块只进载荷不进正文）
# ────────────────────────────────────────────────────────────────────────

#: 冷热对转的块分派表（判据住法册 [progress_mirror] 段注；代码零私设相名）。
#: 批81：探针块接在预算块之后——**两相皆热**（机械事实，不随相翻转）。
#: 批82：指令块／断粮块接在探针块之后——同样**两相皆热**（当前状态与当轮政策）。
#:
#: **批86：指令块／断粮块提到最前**（排序这一道登记位）。为什么：
#: 镜面小节的**单元预算**（法册 context-kinds 册 unit_budget_tokens）与**份额**
#: 两道闸都可能在长会话里把镜面**转成指针卡**——转了以后渲染面只给
#: `ref＋preview`（前 pointer_preview_tokens 个 token 的正文）。preview 是
#: **开头**，块序在尾部 ⇒ 尾部两块（指令行／断粮摘要）**被截掉**——模型在
#: 生产装配路径上就看不见那条持久化指令了（smoke7：镜面渲染丢失）。
#: 把「当下可执行的那部分」放最前 ⇒ 无论镜面是内联还是指针，**指令行必在场**。
#: （零回归：载荷的 hot/cold 分派与块内容一字未动，动的只是**正文的块序**。）
HOT_ORDER = (BLOCK_DIRECTIVE, BLOCK_STARVE, "f_now", "attempts", "traj",
             "repeats", "budget", "probe")

#: 块标题（人读；判据不承重，只是标签）。
BLOCK_TITLES = {
    "f_now": "F 现状",
    "attempts": "独立尝试清单",
    "traj": "|F| 轨迹尾",
    "repeats": "重复证据",
    "budget": "预算镜像",
    "probe": "探针现状",
    BLOCK_DIRECTIVE: "当前指令（条件为真期间每轮在场）",
    BLOCK_STARVE: "断粮现状（装配面政策）",
}


def fold_text(payload: dict) -> str:
    """镜面载荷 → 热面正文（人话；**只装热块**，冷块不进正文）。

    冷块（与本相相反的那一面）留在载荷里——落会话物件库，卡带 ref 可取回
    （零新增事件型；冷面不占热面预算）。
    """
    if not isinstance(payload, dict):
        return ""
    phase = str(payload.get("phase") or "")
    phase_cn = "施工相" if phase == PHASE_CONSTRUCT else "探查相"
    hot = payload.get("hot") or {}
    lines = [f"【进步镜·本相＝{phase_cn}】"]
    if phase == PHASE_EXPLORE:
        lines.append("这是诚实的镜子：如实记账，判断交回你。"
                     "没跑过就是没跑过，失败集不动就是不动——别把这两件事说成好的。")
    else:
        lines.append("这是诚实的镜子：如实记账，判断交回你。"
                     "当前补丁态与失败目标在场，原始轨迹压成结论——细节在冷面（可取回）。")
    for block in HOT_ORDER:
        rows = hot.get(block) or []
        if not rows:
            continue
        lines.append(f"{BLOCK_TITLES.get(block, block)}：")
        lines.extend("  " + str(x) for x in rows)
    return "\n".join(lines)
