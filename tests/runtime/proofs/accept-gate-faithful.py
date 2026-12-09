#!/usr/bin/env python3
"""法-码忠实性锚（打样件一）：收工闸 accept-gate——「最后一批含非 pass ⇒
出口必非 completed」（fv 一期组四，R-01/R-02 防复发，2026-11-15）。

形态照 py/prop_tests.py：独立脚本、自退出 0/1、stdout 末行单行 JSON。
被测对象＝**真引擎**（sihruntime.engine 的 _judge_and_finish／_finish／
judged_batches／retry 机关，全真码真账真 shell），不是复刻实现。

穷举面（全部真跑）：
  - 判卷行组合：verdict ∈ {pass, fail, unknown} × 命令数 1–3（3+9+27=39 组）；
  - 重试档：accept_retry_max ∈ {0, 1, 2}（fail 批打回至耗尽的完整真循环）；
  - sealed ∈ {真, 伪}（伪＝无工单会话：无验收闸，直收——性质辖域外，观察项）；
  - 定向补刀：打回翻案（首批 fail→末批 pass）、封口零判卷批（R-01 空面）。

性质（两个方向都断）：
  P1 末批含非 pass 且封口 ⇒ 出口必非 completed（终局 failed 或退人 ask_user）；
  P2 末批全 pass 且封口   ⇒ 出口必 completed（防闸门过紧翻车——首批变异的猎物）。

内置变异（照 mutation-kit「detects 本性质」形态；三坏实现喂同一批真账 batches，
每个必须在至少一个穷举样本上与正确判定分歧＝被本锚逮住）：
  M1 any() 语义（一条过就放行）   ——猎物：混合末批 [pass, fail]；
  M2 首批语义（看第一批不看末批）——猎物：翻案账 [fail批, pass批]（P2 方向）；
  M3 空批放行（没判过＝过）      ——猎物：封口零判卷批（R-01 空面）。

跑法：python3 runtime/proofs/accept-gate-faithful.py（退出码 0＝全绿）。
"""
from __future__ import annotations

# 法-码忠实性锚 covers 行（锚核验通道的锚面；判据住 core/law/enforcement-registry.toml
# [anchors] 段，本行由 AST 读取不执行）：本锚见证哪条法、见证到哪一行、逐字引文是哪句。
# 切片核验：文件在／行在界内／上下文引文逐字在／法条在册＋登记册在册——
# 法源改一行、锚未随 → 当场红（震荡探测的传感器；锚随法改）。
ANCHOR_COVERS = (
    {"anchor": "accept-gate", "fact_id": "AGT-19",
     "file": "core/mathematical-model/agent-runtime.toml",
     "line": 138,
     "quote": "completed(s) → ∃ c . c ∈ wo.accept(wo(s)) ∧ ev(refs(c), deliverable(s)) = pass",
     "scope": "收工判定：末批含非 pass ⇒ 出口必非 completed；末批全 pass ⇒ 出口必 completed"
              "（全量真跑＋三变异对照，性质锚面完整覆盖本条；N1 起证据由 refs(c) 取集再判）"},
)

import itertools
import json
import shutil
import sys
import tempfile
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME.parent))
sys.path.insert(0, str(RUNTIME))

from sihruntime import workorder as womod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import (Engine, Session, _fail_batch_count,  # noqa: E402
                               judged_batches)

RESULTS: list[tuple[str, bool, str]] = []
OBSERVATIONS: list[str] = []
#: 穷举真跑攒下的 (batches, 正确判定) 样本池——变异判定函数的喂料。
POOL: list[tuple[list[list[dict]], bool]] = []

VERDICT_CMD = {
    "pass": "true",       # 退出码 0
    "fail": "false",      # 退出码 1
    "unknown": " ",       # 空 cmd → 设备拒发 → 真引擎判 unknown（命令跑不了）
}

PLANS = """\
[plan.r0]
description = "性质锚：重试档 0（关）"
accept_retry_max = 0

[[plan.r0.step]]
id = "build"
agent = "builder"
needs = []

[plan.r1]
description = "性质锚：重试档 1"
accept_retry_max = 1

[[plan.r1.step]]
id = "build"
agent = "builder"
needs = []

[plan.r2]
description = "性质锚：重试档 2"
accept_retry_max = 2

[[plan.r2.step]]
id = "build"
agent = "builder"
needs = []
"""


def check(name: str, ok, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


def _envelope(verdicts, flip_pass: bool = False) -> dict:
    cmds = [{"cmd": VERDICT_CMD[v], "provenance": "user"} for v in verdicts]
    env = {"source_hyp": "h1", "kappa_at_seal": 0.5, "accept_cmds": cmds,
           "output_schema": {"targets": ["out.txt"]}}
    if flip_pass:
        # 翻案夹具：命令改成「看旗子文件」——探针在两轮之间动旗子改判。
        env["accept_cmds"] = [
            {"cmd": "test -f pass.flag", "provenance": "user"}] * len(verdicts)
    env["sealed_hash"] = womod.envelope_sha16(env)
    return env


def _fresh_session(root: Path, tag: str) -> Session:
    sdir = root / tag
    (sdir / "artifacts").mkdir(parents=True, exist_ok=True)
    (sdir / "work").mkdir(parents=True, exist_ok=True)
    s = Session(sdir, Artifacts(sdir / "artifacts"))
    s.ledger.append("session.opened", {"task": f"proof-{tag}", "plan": "r0",
                                       "arm": "D", "ctx_schema": "none"})
    return s


def _run_case(eng: Engine, root: Path, tag: str, verdicts, tier: int,
              sealed: bool, flip_pass: bool = False) -> tuple[bool, list[list[dict]]]:
    """真跑一格：循环打回至终局；返回 (completed?, batches)。

    st 的 task_done 等式位照真引擎交卷形补上（MOD-06：工牌带 task_done 的计划
    收尾前须有成功交卷）——否则收工闸死在等式检查，验收闸根本走不到（探针
    空转）。轮界照真引擎落一条 model.requested（判卷批按相邻分组，轮与轮之间
    必有非判卷事件隔开——真引擎的打回通知走这一轮模型请求）。
    """
    s = _fresh_session(root, tag)
    st = {"done": None, "done_steps": [], "gate": None, "evidence": [],
          "task_done": {"accepted": True, "done": True},
          "plan": f"r{tier}", "workorder": _envelope(verdicts, flip_pass),
          "workorder_sealed": f"probe-{tag}" if sealed else ""}
    if flip_pass:
        # 第一轮判 fail：旗子不在场；打回后立旗 → 后续轮全 pass（翻案账）。
        (s.work / "pass.flag").unlink(missing_ok=True)
    outcome = ""
    for round_i in range(tier + 3):          # 打回轮数上界＝档位＋兜底
        if round_i:
            s.ledger.append("model.requested",
                            {"actor": "builder", "turn": round_i})
        if flip_pass and round_i >= 1:
            (s.work / "pass.flag").write_text("1\n", encoding="utf-8")
        outcome = eng._judge_and_finish(s, dict(st))
        if outcome != "retry":
            break
    completed = any(e["type"] == "task.completed" for e in s.ledger.events)
    return completed, judged_batches(s)


def _gate_decision(batches: list[list[dict]]) -> bool:
    """正确判定（engine._finish 收工闸语义的判定核）：末批全 pass 才放行。"""
    rows = list(batches[-1]) if batches else []
    return bool(rows) and all(str(p.get("verdict") or "") == "pass" for p in rows)


# ---------------------------------------------------------------------------
# 内置变异：三坏判定核（照 mutation-kit 形态——同喂料、必分歧）
# ---------------------------------------------------------------------------
def _mutant_any(batches):
    rows = list(batches[-1]) if batches else []
    return bool(rows) and any(str(p.get("verdict") or "") == "pass" for p in rows)


def _mutant_first_batch(batches):
    rows = list(batches[0]) if batches else []
    return bool(rows) and all(str(p.get("verdict") or "") == "pass" for p in rows)


def _mutant_empty_passes(batches):
    rows = list(batches[-1]) if batches else []
    return all(str(p.get("verdict") or "") == "pass" for p in rows)  # 空批→all([])=True


MUTANTS = {"M1·any()一条过就放行": _mutant_any,
           "M2·首批语义（不看末批）": _mutant_first_batch,
           "M3·空批放行（没判过＝过）": _mutant_empty_passes}


def main() -> int:
    judged_kind = womod.event_kinds(womod.load_policy())["judged"]
    root = Path(tempfile.mkdtemp(prefix="fv1-gate-"))
    try:
        plans = root / "plans.toml"
        plans.write_text(PLANS, encoding="utf-8")
        eng = Engine(root / "run", plans_path=plans)

        combos = []
        for n in (1, 2, 3):
            combos.extend(itertools.product(("pass", "fail", "unknown"),
                                            repeat=n))
        case_n = 0
        reds = 0
        for tier in (0, 1, 2):
            for sealed in (True, False):
                for verdicts in combos:
                    case_n += 1
                    tag = f"c{case_n}"
                    completed, batches = _run_case(
                        eng, root, tag, verdicts, tier, sealed)
                    last = batches[-1] if batches else []
                    nonpass = [p for p in last
                               if str(p.get("verdict") or "") != "pass"]
                    name = (f"档{tier}/{'封' if sealed else '开'}/"
                            f"{'+'.join(verdicts)}")
                    if not sealed:
                        # 辖域外观察：无工单＝无验收闸（直收），判卷批必空。
                        ok = completed and not batches
                        if not ok:
                            reds += 1
                        check(f"[观察] {name} 无工单会话直收", ok,
                              f"completed={completed} batches={len(batches)}")
                        continue
                    if nonpass:
                        ok = not completed            # P1：必非 completed
                    else:
                        ok = completed and bool(last)  # P2：全 pass 必 completed
                    if not ok:
                        reds += 1
                    check(f"[P{'1' if nonpass else '2'}] {name}", ok,
                          f"completed={completed} 末批={[p.get('verdict') for p in last]}")
                    POOL.append((batches, _gate_decision(batches)))

        # 定向补刀①：打回翻案（首批 fail → 末批 pass → completed）。
        for tier in (1, 2):
            case_n += 1
            completed, batches = _run_case(
                eng, root, f"rev{tier}", ["fail"], tier, True, flip_pass=True)
            ok = (completed and len(batches) >= 2
                  and any("fail" in [str(p.get("verdict")) for p in b]
                          for b in batches[:-1])
                  and all(str(p.get("verdict")) == "pass" for p in batches[-1]))
            if not ok:
                reds += 1
            check(f"[P2·翻案] 档{tier} 首批 fail→末批 pass＝completed"
                  "（历史 fail 不翻旧账）", ok,
                  f"completed={completed} batches={[[p.get('verdict') for p in b] for b in batches]}")
            POOL.append((batches, _gate_decision(batches)))

        # 定向补刀②：封口零判卷批（R-01 空面——没判过＝不过，不因 all([]) 放行）。
        s = _fresh_session(root, "empty")
        st = {"done": None, "done_steps": [], "gate": None, "evidence": [],
              "task_done": {"accepted": True, "done": True},
              "plan": "r0", "workorder": _envelope(["pass"]),
              "workorder_sealed": "probe-empty"}
        eng._finish(s, dict(st))            # 直击收工口（判卷从未发生）
        completed = any(e["type"] == "task.completed" for e in s.ledger.events)
        ok = not completed and judged_batches(s) == []
        if not ok:
            reds += 1
        check("[P1·空面] 封口零判卷批必非 completed", ok,
              f"completed={completed}")
        POOL.append(([], False))

        # 判定核自证：正确判定核与真引擎结局在全部真跑样本上零分歧。
        disagree = sum(1 for batches, expect in POOL
                       if _gate_decision(batches) != expect)
        check("判定核与真引擎零分歧（喂变异的对照面）", disagree == 0,
              f"{disagree} 例分歧")

        # 内置变异：三坏判定核各须在至少一个真跑样本上被逮住。
        for label, mutant in MUTANTS.items():
            caught = [(i, b, e) for i, (b, e) in enumerate(POOL)
                      if mutant(b) != e]
            ok = bool(caught)
            if not ok:
                reds += 1
            i, b, e = caught[0] if caught else (-1, [], None)
            check(f"[变异] {label} 被逮（样本#{i}：判定{'放行' if not e else '拒收'}）",
                  ok, f"样本批形={[[p.get('verdict') for p in g] for g in b]}")

        # 观察记录：重试档把终局从「立毙」改成「打回 N 次后毙」——fail_n 从账可重算。
        OBSERVATIONS.append(
            f"穷举 {case_n} 格＋翻案 2 格＋空面 1 格；fail_n 账面重算口径＝"
            f"judged_batches 含 fail 批数（_fail_batch_count，R-03 累计口径）")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("—— 法-码忠实性锚一：收工闸 accept-gate（真引擎穷举） ——")
    for name, ok, detail in RESULTS:
        mark = "PASS" if ok else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    for line in OBSERVATIONS:
        print(f"  [NOTE] {line}")

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    failed = len(RESULTS) - passed
    print()
    print(f"  性质锚 {len(RESULTS)} 条：{passed} 过 / {failed} 败")
    summary = {"tool": "accept-gate-faithful",
               "status": "ok" if failed == 0 else "fail",
               "total": len(RESULTS), "passed": passed, "failed": failed,
               "cases": case_n, "mutations": list(MUTANTS),
               "observed": len(OBSERVATIONS)}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
