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

#: 镜面的五块（工单件1）：块名闭集住本件，判据住法册。
BLOCKS = ("f_now", "traj", "attempts", "repeats", "budget")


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


def _f_now_block(runs) -> dict:
    """F 现状（当前失败测试集）——**0 次跑测如实标「0 次跑测」**。

    病根面（pydicom-1031）：200 轮 0 次跑测的会话，若上下文不端「0 次跑测」，
    模型就会把「没跑」当成「全绿」——镜子不诚实，模型就瞎。
    """
    if not runs:
        return {"runs": 0, "face": "none", "n": None, "f": [],
                "headline": "0 次跑测（**没跑过**——没有失败面读数可端；"
                            "没跑不等于全绿，别拿没跑过的当过了）"}
    last = runs[-1]
    face = str(last.get("face") or "")
    if face == "green":
        head = f"最近一次跑测：全绿（F=∅，n=0）"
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


def fold_mirror(rows, step_id: str, budget: dict | None = None,
                policy: dict | None = None) -> dict:
    """账本面时间线 → 镜面载荷（五块 ＋ 相 ＋ 冷热分派）。

    返回：
      {"phase": …, "step": …, "hot": {块: [行]}, "cold": {块: [行]},
       "blocks": {块: 结构化数据}, "version": "pm:<sha16>"}

    **热冷分派＝冷热对转**（同一物证两相身份相反）：
      探查相：f_now／traj(全)／repeats／budget 热；attempts(全) 冷；
      施工相：f_now／attempts(一句话)／traj(浓缩版)／repeats／budget 热；
              traj(全)／attempts(细节) 冷。
    """
    policy = policy or {}
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    runs = _runs(rows)
    tail_n = int(policy.get("traj_tail") or 8)
    attempt_cap = int(policy.get("attempt_cap") or 8)
    repeat_cap = int(policy.get("repeat_cap") or 8)
    traj = runs[-tail_n:]
    attempts = _attempt_rows(rows)[-attempt_cap:]
    repeats = _repeat_rows(rows)[-repeat_cap:]
    # 相判定的「落地」只认真落地（ROW_EDIT）——提案未落地**不算**已施工。
    landed = any(bool(a.get("landed")) for a in attempts)
    phase = phase_of(step_id, landed, policy)
    f_now = _f_now_block(runs)

    blocks = {
        "f_now": f_now,
        "traj": {"full": traj, "brief": _traj_brief(traj)},
        "attempts": {"full": attempts, "brief": _attempt_brief(attempts)},
        "repeats": {"full": repeats},
        "budget": {"full": dict(budget or {})},
    }
    hot: dict[str, list] = {}
    cold: dict[str, list] = {}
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
    payload = {"phase": phase, "step": str(step_id or ""),
               "hot": hot, "cold": cold, "blocks": blocks}
    payload["version"] = "pm:" + sha16(canonical_json(payload))
    return payload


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
HOT_ORDER = ("f_now", "attempts", "traj", "repeats", "budget")

#: 块标题（人读；判据不承重，只是标签）。
BLOCK_TITLES = {
    "f_now": "F 现状",
    "attempts": "独立尝试清单",
    "traj": "|F| 轨迹尾",
    "repeats": "重复证据",
    "budget": "预算镜像",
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
