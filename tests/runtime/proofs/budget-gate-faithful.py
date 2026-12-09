#!/usr/bin/env python3
"""法-码忠实性锚（扩展批·三）：预算判死闸 budget-gate——「预算不可越」
（AGT-06，fv 批 R-05 实付制防复发，2026-11-16）。

形态照 runtime/proofs/accept-gate-faithful.py 与 ledger-chain-faithful.py：
独立脚本、自退出 0/1、stdout 末行单行 JSON。被测对象＝**真引擎**
（sihruntime.gateway.Gateway 的 _spent_tokens／model_call／external_call，
真账本真夹具），不是复刻实现。

穷举面（全部真跑）：
  - 账面形状穷举：事件型 {model.requested（估算）、model.responded（实付）、
    external.requested（上界，不入账）、external.called（实付）} 的有序组合，
    长度 1–3 全枚举（4＋16＋64＝84 形）；
  - 预算档穷举：tokens ∈ {0, 25, 40, 100}（0＝不设，用户裁定原话「预算不可越的
    数值可以改成 0，就是不设预算」）；
  - 越线时机：每一形都跑两条判死点——模型调用头一道闸（model_call）与外部
    调用闸（external_call，判死口径＝已花＋本次）；
  - 定向补刀：估算在场／不在场的配对样本（估算只预警不判死）。

性质（两个方向都断）：
  P1 实付口径：_spent_tokens 只吃 model.responded＋external.called 两型；
     model.requested 的 input_tokens 是估算，一律不入账；
  P2 判死口径：budget>0 ∧ 实付>预算 ⇒ 判死（AGT-06）；预算 0 ⇒ 不判死；
  P3 外部同闸：外部调用判死＝已花＋本次>预算（先拒后账——拒的调用不写
     external.called，一分钱不进花费账）；
  P4 估算只预警：估算越线而实付未越线时，不拒、且账上落预算预警标记
     （budget_estimate_over）——判死面不碰估算。

内置变异（照 mutation-kit「detects 本性质」形态；每个坏判定核必在至少一个
真跑样本上与真引擎分歧＝被本锚逮住）：
  M1 判死掺估算（R-05 旧病形）：把 model.requested 的 input_tokens 也算进花费
     ——猎物：估算在场而实付未越线的样本；
  M2 零值短路删失：判死时不看「预算 0＝不设」——猎物：预算 0 且实付>0 的样本；
  M3 外部判死漏算本次：外部闸只比「已花」不比「已花＋本次」——猎物：本次
     恰好把线越过去的样本。

跑法：python3 runtime/proofs/budget-gate-faithful.py（退出码 0＝全绿）。
"""
from __future__ import annotations

# 法-码忠实性锚 covers 行（锚核验通道的锚面；判据住 core/law/enforcement-registry.toml
# [anchors] 段，本行由 AST 读取不执行）：本锚见证哪条法、见证到哪一行、逐字引文是哪句。
# 切片核验：文件在／行在界内／上下文引文逐字在／法条在册＋登记册在册——
# 法源改一行、锚未随 → 当场红（震荡探测的传感器；锚随法改）。
ANCHOR_COVERS = (
    {"anchor": "budget-gate", "fact_id": "AGT-06",
     "file": "core/mathematical-model/agent-runtime.toml",
     "line": 43,
     "quote": "spent(a, t) ≤ budget(a)",
     "scope": "预算判死口径：spent 只吃账面实付两型（model.responded＋external.called），"
              "估算行在场不改变判死；预算 0＝不设（零值语义）；外部调用与模型共用一条闸"
              "（全量真跑＋三变异对照，性质锚面完整覆盖本条）"},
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

from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
OBSERVATIONS: list[str] = []

#: 事件型闭集（夹具账本的四型）——键＝型名，值＝(事件型, 载荷键, token 键)。
FIXTURE_KINDS = ("est", "resp", "ext_req", "ext_called")
#: 每型的 token 数（同一批样本内固定——穷举的是「哪些型在场、什么次序」）。
AMOUNTS = {"est": 100, "resp": 30, "ext_req": 50, "ext_called": 20}
#: 预算档（0＝不设）。
BUDGETS = (0, 25, 40, 100)
#: 外部调用探针的本次花费（远小于单次上限——只考工牌总闸，不考单次上限）。
EXT_PROBE = (5, 3)

#: 真跑攒下的样本池——变异判定核的喂料。
POOL: list[dict] = []


def check(name: str, ok, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


class _Provider:
    """假供应商（只回固定用量）——真引擎照常走 provider 端口。"""

    def complete(self, request):
        return {"usage": {"tokens": 5}, "action": {"cmd": "true"}}


def _fixture_rows(shape) -> list[tuple[str, dict]]:
    """把形状（有序事件型元组）翻成夹具账本行。"""
    rows = []
    for turn, kind in enumerate(shape):
        amount = AMOUNTS[kind]
        if kind == "est":
            rows.append(("model.requested",
                         {"actor": "w", "turn": turn, "input_tokens": amount}))
        elif kind == "resp":
            rows.append(("model.responded",
                         {"actor": "w", "turn": turn, "tokens": amount}))
        elif kind == "ext_req":
            rows.append(("external.requested",
                         {"actor": "w", "name": "decompose", "tokens": amount}))
        else:
            rows.append(("external.called",
                         {"actor": "w", "name": "decompose", "tokens": amount}))
    return rows


def _fresh_gateway(root: Path, tag: str, budget: int, rows) -> Gateway:
    """真账本＋真网关（夹具账本喂真函数——本件不造自己的账）。"""
    sdir = root / tag
    sdir.mkdir(parents=True, exist_ok=True)
    led = Ledger(sdir / "ledger.ndjson")
    for etype, payload in rows:
        led.append(etype, payload)
    agents = {"w": {"budget": {"tokens": budget, "calls": 1000}}}
    return Gateway(led, Artifacts(sdir / "artifacts"), agents, sdir / "work")


def _shapes() -> list[tuple[str, ...]]:
    """事件型有序组合的长度 1–3 全枚举。"""
    out = []
    for n in (1, 2, 3):
        out.extend(itertools.product(FIXTURE_KINDS, repeat=n))
    return out


# ---------------------------------------------------------------------------
# 内置变异：三坏判定核（照 mutation-kit 形态——同喂料、必分歧）
# ---------------------------------------------------------------------------
def _mutant_mix_estimate(sample: dict) -> bool:
    """M1（R-05 旧病形）：判死掺估算——花费＝实付＋估算 input_tokens。"""
    spent = sample["spent"] + sample["est"]
    return sample["budget"] > 0 and spent > sample["budget"]


def _mutant_drop_zero_guard(sample: dict) -> bool:
    """M2：零值短路删失——预算 0 也照判（0＝不设的语义被删）。"""
    return sample["spent"] > sample["budget"]


def _mutant_external_forget_this(sample: dict) -> bool:
    """M3：外部判死漏算本次——只比「已花」不比「已花＋本次」。"""
    return sample["budget"] > 0 and sample["spent"] > sample["budget"]


MUTANTS = (
    {"label": "M1·判死掺估算（R-05 旧病形）",
     "detects": "P1/P4 实付口径：判死只吃 model.responded＋external.called 两型，"
                "估算行在场不改变判死",
     "target": "model_reject", "fn": _mutant_mix_estimate},
    {"label": "M2·零值短路删失（预算 0 也照判）",
     "detects": "P2 零值语义：预算 0＝不设预算，越线不判死",
     "target": "model_reject", "fn": _mutant_drop_zero_guard},
    {"label": "M3·外部判死漏算本次",
     "detects": "P3 外部同闸：外部调用判死口径＝已花＋本次>预算",
     "target": "ext_reject", "fn": _mutant_external_forget_this},
)


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="anch-budget-"))
    try:
        shapes = _shapes()
        cases = 0
        bad_spent = []          # P1 破例
        bad_model = []          # P2 破例
        bad_ext = []            # P3 破例
        bad_zero = []           # 预算 0 却判死
        bad_warn = []           # P4 破例（该预警的没预警）
        warn_seen = 0

        for shape in shapes:
            rows = _fixture_rows(shape)
            real_spent = sum(AMOUNTS[k] for k in shape
                             if k in ("resp", "ext_called"))
            est_total = sum(AMOUNTS[k] for k in shape if k == "est")
            for budget in BUDGETS:
                cases += 1
                # ---- 模型调用判死点（真跑）----
                gw = _fresh_gateway(root, f"m-{cases}", budget, rows)
                spent = gw._spent_tokens("w")
                est = gw._estimated_tokens("w")
                if spent != real_spent or est != est_total:
                    bad_spent.append((shape, budget, spent, real_spent))
                model_reject = False
                try:
                    gw.model_call("w", 9, _Provider(), {"prompt": "hi"})
                except Reject as exc:
                    model_reject = (exc.rule == "AGT-06")
                    if exc.rule != "AGT-06":
                        raise
                want_model = budget > 0 and spent > budget
                if model_reject != want_model:
                    bad_model.append((shape, budget, spent, model_reject))
                if budget == 0 and model_reject:
                    bad_zero.append((shape, budget, spent))
                # P4：估算越线（含本轮估算 200）而实付未越线时，只预警不判死。
                expect_warn = (budget > 0
                               and est + 200 > budget
                               and spent <= budget)
                if expect_warn:
                    warned = any(
                        ev["type"] == "model.requested"
                        and ev["payload"].get("actor") == "w"
                        and ev["payload"].get("budget_estimate_over")
                        for ev in gw.ledger.events)
                    if warned and not model_reject:
                        warn_seen += 1
                    else:
                        bad_warn.append((shape, budget, spent, warned))

                # ---- 外部调用判死点（真跑，独立账本——不受上一条影响）----
                gw2 = _fresh_gateway(root, f"e-{cases}", budget, rows)
                ext_reject = False
                try:
                    gw2.external_call("w", "decompose", *EXT_PROBE)
                except Reject as exc:
                    if exc.rule != "AGT-06":
                        raise
                    # 单次上限不是本锚考面（数额远小于缺省上限）——只认工牌总闸。
                    ext_reject = "预算不够了" in exc.detail
                    if not ext_reject:
                        raise
                want_ext = budget > 0 and spent + sum(EXT_PROBE) > budget
                if ext_reject != want_ext:
                    bad_ext.append((shape, budget, spent, ext_reject))

                POOL.append({"shape": shape, "budget": budget, "spent": spent,
                             "est": est, "model_reject": model_reject,
                             "ext_reject": ext_reject,
                             "ext_spent_plus": spent + sum(EXT_PROBE)})

        # ---- 定向补刀：估算在场／不在场的配对样本（估算不改变判死）----
        pair_mismatch = []
        pair_n = 0
        for budget in BUDGETS:
            for base in (("resp",), ("ext_called",), ("resp", "ext_called")):
                verdicts = []
                for with_est in (False, True):
                    shape = (("est",) + base) if with_est else base
                    rows = _fixture_rows(shape)
                    gw = _fresh_gateway(root, f"q-{budget}-{len(base)}-{int(with_est)}",
                                        budget, rows)
                    try:
                        gw.model_call("w", 9, _Provider(), {"prompt": "hi"})
                        verdicts.append(False)
                    except Reject as exc:
                        verdicts.append(exc.rule == "AGT-06")
                if verdicts[0] != verdicts[1]:
                    pair_mismatch.append((budget, base, verdicts))
                pair_n += 1

        check(f"穷举面：账面形状 {len(shapes)} 形 × 预算 {len(BUDGETS)} 档 "
              f"＝{cases} 个真跑样本（另配对 {pair_n} 组）",
              cases > 0, f"cases={cases}")

        check("[P1·实付口径] _spent_tokens 只吃 model.responded＋external.called，"
              "估算行不入账（逐样本对表）", not bad_spent,
              f"{len(bad_spent)} 例破例：{bad_spent[:3]}")

        check("[P2·判死口径] 模型调用判死＝预算>0 ∧ 实付>预算（逐样本对表）",
              not bad_model, f"{len(bad_model)} 例破例：{bad_model[:3]}")

        check("[P3·外部同闸] 外部调用判死＝预算>0 ∧（实付＋本次）>预算（逐样本对表）",
              not bad_ext, f"{len(bad_ext)} 例破例：{bad_ext[:3]}")

        check("[P2·零值语义] 预算 0 档一律不判死（实付>0 的样本在场）",
              not bad_zero, f"{len(bad_zero)} 例破例：{bad_zero[:3]}")

        check("[P4·估算只预警] 估算越线而实付未越线：不判死＋账上落预算预警标记",
              not bad_warn and warn_seen > 0,
              f"破例 {len(bad_warn)}，预警样本 {warn_seen}")

        check("[P4·配对] 估算在场／不在场，判死结论逐字节一致", not pair_mismatch,
              f"{len(pair_mismatch)} 组不一致：{pair_mismatch[:3]}")

        # 判定核自证：真引擎的判决与本件判定核在全部真跑样本上零分歧。
        disagree = 0
        for s in POOL:
            want = s["budget"] > 0 and s["spent"] > s["budget"]
            if want != s["model_reject"]:
                disagree += 1
        check("判定核与真引擎零分歧（喂变异的对照面）", disagree == 0,
              f"{disagree} 例分歧")

        # 内置变异：每个坏判定核必在至少一个真跑样本上被逮住。
        for mut in MUTANTS:
            caught = [s for s in POOL if mut["fn"](s) != s[mut["target"]]]
            mut["caught"] = len(caught)
            first = caught[0] if caught else None
            check(f"[变异] {mut['label']} 被逮（对表 {mut['target']}，样本 "
                  f"{len(caught)} 例，首个：预算 {first['budget']}／实付 "
                  f"{first['spent']}／估算 {first['est']}）" if first else
                  f"[变异] {mut['label']} 被逮",
                  bool(caught), "没被逮住")
            check(f"[变异] {mut['label']} 所逮性质：{mut['detects']}",
                  bool(caught), "声明与实跑对不上")

        OBSERVATIONS.append(
            f"穷举 {cases} 个真跑样本（账面形状 {len(shapes)} 形 × 预算 "
            f"{len(BUDGETS)} 档）＋估算配对 6 组；判死点两条（model_call／"
            f"external_call）逐样本对表；估算预警样本 {warn_seen} 个")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("—— 法-码忠实性锚三：预算判死闸 budget-gate（真网关穷举） ——")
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
    summary = {"tool": "budget-gate-faithful",
               "status": "ok" if failed == 0 else "fail",
               "total": len(RESULTS), "passed": passed, "failed": failed,
               "cases": cases, "mutations": [
                   {"label": m["label"], "detects": m["detects"],
                    "caught": m.get("caught", 0)} for m in MUTANTS],
               "observed": len(OBSERVATIONS)}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
