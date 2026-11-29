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
_PY = Path(__file__).resolve().parents[2] / "py"


def _failure_set_mod():
    """lazy import py/failure_set（部署缺 py/ 面＝返回 None——F 无数据，闸休眠）。"""
    if str(_PY) not in sys.path:
        sys.path.insert(0, str(_PY))
    try:
        import failure_set  # noqa: PLC0415
    except ImportError:
        return None
    return failure_set


# ────────────────────────────────────────────────────────────────────────
# 观测三值（批72 公式 2）：green／fail／gap
# ────────────────────────────────────────────────────────────────────────

def face_of(result) -> str:
    """run_tests 结果 → 观测面（green／fail／gap；零题目知识）。"""
    if not isinstance(result, dict):
        return "gap"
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


def observe(result, fs_mod=None) -> dict:
    """一次跑测结果 → 一条观测（face＋F＋n＋指纹；gap 面带原因另账）。"""
    face = face_of(result)
    f = f_of(result, fs_mod) if face != "gap" else None
    return {
        "face": face,
        "f": f if face == "fail" else (f if face == "green" else None),
        "n": (len(f) if (face == "fail" and f is not None) else
              (0 if face == "green" else None)),
        "digest": ("" if f is None else _f_digest(f)),
    }


def _f_digest(f: frozenset) -> str:
    """失败集指纹（F 字典序串的 sha 前 16——窗口锚与轨迹序列化共用）。"""
    import hashlib
    canon = "\x1f".join(sorted(f))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


# ────────────────────────────────────────────────────────────────────────
# F 轨迹与 CONV-03 窗口（纯函数——单测直调，账本面现算不设内存状态）
# ────────────────────────────────────────────────────────────────────────

def trajectory(history_rows, fs_mod=None) -> dict:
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
        obs = observe(item.get("result"), fs_mod)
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
                and not c.get("guarded_test_touched")]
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
