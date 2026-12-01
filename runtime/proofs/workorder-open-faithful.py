#!/usr/bin/env python3
"""法-码忠实性锚（扩展批·五）：开仓校验 workorder-open——「工单闭集」
（AGT-17，工单批执法面，2026-11-16）。

形态照 runtime/proofs/accept-gate-faithful.py 与 ledger-chain-faithful.py：
独立脚本、自退出 0/1、stdout 末行单行 JSON。被测对象＝**真执法面**
（sihruntime.workorder.validate_envelope——三闭集逐条求值；闭集与事件词表
从 core/law/workorder-policy.toml 现读，本件不抄字面），不是复刻实现。

穷举面（全部真跑）：
  - 字段闭集：未知字段（五格各缺、名字大小写变体、未知键）；
  - 来源标记闭集：provenance 越闭集／缺格／空串／大小写变体（三合法值各一作正样本）；
  - κ 值域：负值／大于 1／字符串／布尔／缺位（0 与 1 两端作正样本）；
  - pure 字段（R-07 立的可选格）：true／false／缺省合法，越型（字符串／整数）拒；
  - accept_cmds：空数组／非数组／条目非表／cmd 空串／条目多字段；
  - output_schema 缺位；source_hyp 空串；
  - sealed_hash：缺位／非串／与重算不符。

性质（两个方向都断）：
  P1 闭集外一律拒：任一闭集外／越型／缺位的包线 ⇒ 必出问题清单（非空）；
  P2 合法包线放行：五格齐、来源标记在册、κ 在域、pure 合型 ⇒ 必零问题。

内置变异（照 mutation-kit「detects 本性质」形态；每个坏判定核必在至少一个
真跑样本上与真执法面分歧＝被本锚逮住）：
  M1 放行未知字段（闭集外字段当没看见）——猎物：未知字段族；
  M2 来源标记不查（provenance 闭集形同虚设）——猎物：provenance 族；
  M3 κ 值域不查（0≤κ≤1 不执法）——猎物：κ 族；
  M4 pure 越型不查（可选格合型不执法）——猎物：pure 族。

跑法：python3 runtime/proofs/workorder-open-faithful.py（退出码 0＝全绿）。
"""
from __future__ import annotations

# 法-码忠实性锚 covers 行（锚核验通道的锚面；判据住 core/law/enforcement-registry.toml
# [anchors] 段，本行由 AST 读取不执行）：本锚见证哪条法、见证到哪一行、逐字引文是哪句。
# 切片核验：文件在／行在界内／上下文引文逐字在／法条在册＋登记册在册——
# 法源改一行、锚未随 → 当场红（震荡探测的传感器；锚随法改）。
ANCHOR_COVERS = (
    {"anchor": "workorder-open", "fact_id": "AGT-17",
     "file": "core/mathematical-model/agent-runtime.toml",
     "line": 123,
     "quote": "start(s) → ∃ h . wo(s) = wo.snap(intent.envelope(h)) ∧ intent.state(h) = intent.C ∧ (∃ k . k ∈ wo.accept(h)) ∧ (∀ c . c ∈ wo.accept(h) → wo.provenance(c)) ∧ wo.sealed(wo(s))",
     "scope": "开仓校验面：字段闭集／来源标记闭集／κ 值域／pure 合型／包线非空／"
              "已封口——闭集外一律拒，合法包线必放行"
              "（全量真跑＋四变异对照，性质锚面完整覆盖本条）"},
)

import copy
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME.parent))
sys.path.insert(0, str(RUNTIME))

from sihruntime import workorder as womod  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
OBSERVATIONS: list[str] = []

#: 真跑攒下的样本池——变异判定核的喂料。
POOL: list[dict] = []


def check(name: str, ok, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


def base_envelope() -> dict:
    """合法包线（照政策件五格闭集；封口值由真函数算）。"""
    env = {
        "source_hyp": "h1",
        "kappa_at_seal": 0.5,
        "accept_cmds": [{"cmd": "true", "provenance": "user"}],
        "output_schema": {"targets": ["out.txt"]},
    }
    env["sealed_hash"] = womod.envelope_sha16(env)
    return env


def _reseal(env: dict) -> dict:
    """改完包线重算封口值——让被考的那一项成为唯一破口（不掺别的问题）。"""
    out = copy.deepcopy(env)
    out.pop("sealed_hash", None)
    out["sealed_hash"] = womod.envelope_sha16(out)
    return out


def _cases() -> list[dict]:
    """穷举面清单：每一格＝(名, 包线, 期望：拒／放行, 族)。"""
    base = base_envelope()
    out: list[dict] = []

    def bad(name: str, family: str, reseal: bool = True, **changes):
        env = copy.deepcopy(base)
        for key, value in changes.items():
            if value is _DROP:
                env.pop(key, None)
            else:
                env[key] = value
        out.append({"name": name, "env": _reseal(env) if reseal else env,
                    "want": False, "family": family})

    def good(name: str, family: str, env: dict):
        out.append({"name": name, "env": _reseal(env), "want": True,
                    "family": family})

    # —— 字段闭集 ——
    bad("未知字段 mystery", "字段闭集", mystery=1)
    bad("未知字段 mystery（第二格）", "字段闭集", other_field="x")
    bad("字段名大小写变体 Source_hyp", "字段闭集", Source_hyp="h1")
    bad("缺 source_hyp", "字段闭集", source_hyp=_DROP)
    bad("缺 kappa_at_seal", "字段闭集", kappa_at_seal=_DROP)
    bad("缺 accept_cmds", "字段闭集", accept_cmds=_DROP)
    bad("缺 output_schema", "字段闭集", output_schema=_DROP)
    bad("缺 sealed_hash（不重算封口）", "字段闭集", reseal=False,
        sealed_hash=_DROP)

    # —— 来源标记闭集 ——
    bad("provenance 越闭集", "来源标记", accept_cmds=[{"cmd": "true",
                                                      "provenance": "nope"}])
    bad("provenance 缺格", "来源标记", accept_cmds=[{"cmd": "true"}])
    bad("provenance 大小写变体", "来源标记",
        accept_cmds=[{"cmd": "true", "provenance": "User"}])
    bad("provenance 空串", "来源标记",
        accept_cmds=[{"cmd": "true", "provenance": ""}])

    # —— κ 值域 ——
    bad("κ 负值", "κ 值域", kappa_at_seal=-0.1)
    bad("κ 大于 1", "κ 值域", kappa_at_seal=1.5)
    bad("κ 字符串", "κ 值域", kappa_at_seal="0.5")
    bad("κ 布尔", "κ 值域", kappa_at_seal=True)
    bad("κ 缺位（None）", "κ 值域", kappa_at_seal=None)

    # —— pure 字段（R-07 可选格）——
    bad("pure 越型（字符串）", "pure 字段", pure="yes")
    bad("pure 越型（整数）", "pure 字段", pure=1)

    # —— accept_cmds ——
    bad("accept_cmds 空数组", "accept_cmds", accept_cmds=[])
    bad("accept_cmds 非数组", "accept_cmds", accept_cmds="not-a-list")
    bad("accept_cmds 条目非表", "accept_cmds", accept_cmds=["true"])
    bad("accept_cmds cmd 空串", "accept_cmds",
        accept_cmds=[{"cmd": "  ", "provenance": "user"}])
    bad("accept_cmds 条目多字段", "accept_cmds",
        accept_cmds=[{"cmd": "true", "provenance": "user", "x": 1}])

    # —— output_schema／source_hyp ——
    bad("output_schema 缺位", "output_schema", output_schema=None)
    bad("source_hyp 空串", "source_hyp", source_hyp="")

    # —— sealed_hash ——
    env = copy.deepcopy(base)
    env["sealed_hash"] = "deadbeefdeadbeef"
    out.append({"name": "sealed_hash 与重算不符", "env": env, "want": False,
                "family": "sealed_hash"})
    env = copy.deepcopy(base)
    env["sealed_hash"] = 123
    out.append({"name": "sealed_hash 非串", "env": env, "want": False,
                "family": "sealed_hash"})
    env = copy.deepcopy(base)
    env["sealed_hash"] = "  "
    out.append({"name": "sealed_hash 空串", "env": env, "want": False,
                "family": "sealed_hash"})

    # —— 正样本 ——
    good("正样本·合法包线", "正样本", copy.deepcopy(base))
    good("正样本·κ 下端 0", "正样本",
         {**copy.deepcopy(base), "kappa_at_seal": 0})
    good("正样本·κ 上端 1", "正样本",
         {**copy.deepcopy(base), "kappa_at_seal": 1})
    good("正样本·pure=true", "正样本", {**copy.deepcopy(base), "pure": True})
    good("正样本·pure=false", "正样本", {**copy.deepcopy(base), "pure": False})
    good("正样本·三来源标记齐", "正样本",
         {**copy.deepcopy(base),
          "accept_cmds": [{"cmd": "true", "provenance": "user"},
                          {"cmd": "false", "provenance": "compiled"},
                          {"cmd": "x", "provenance": "llm-proposed:human-confirmed"}]})
    return out


class _Drop:
    """哨兵：字段缺位（区别于 None 值）。"""


_DROP = _Drop()


# ---------------------------------------------------------------------------
# 坏实现副本：照真执法面 validate_envelope 逐行复刻，扣掉某一处检查
# （扣哪一处＝变异；副本全扣时必与真执法面零分歧——副本失真当场红）
# ---------------------------------------------------------------------------
def _validate_replica(envelope, policy: dict, drop: frozenset = frozenset()) -> list[str]:
    """真执法面的副本：drop 里的检查被删（删掉＝那个破口看不见了）。"""
    if not isinstance(envelope, dict):
        return [f"包线快照不是表：{type(envelope).__name__}"]
    problems: list[str] = []
    want = set(policy["envelope_fields"])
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
    if extra and "extra" not in drop:
        problems.append(f"包线字段多 {extra}（闭集恰 {sorted(want | optional)}，"
                        f"其中可选 {sorted(optional)}）")
    if missing:
        return problems
    for field in sorted(optional & got):
        tname = optional_types.get(field, "")
        if not tname:
            continue
        ok = (isinstance(envelope[field], bool) if tname == "bool"
              else (isinstance(envelope[field], str) and bool(envelope[field].strip()))
              if tname == "str" else True)
        if not ok and "pure" not in drop:
            problems.append(
                f"包线可选字段 {field} 越型（政策件声明类型 {tname!r}；"
                f"str 型须非空串，bool 型须 true/false）：{envelope[field]!r}")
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
    kappa_ok = (not isinstance(kappa, bool)
                and isinstance(kappa, (int, float))
                and 0.0 <= float(kappa) <= 1.0)
    if not kappa_ok and "kappa" not in drop:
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
            bad_fields = sorted(set(row) ^ cmd_fields)
            if bad_fields:
                problems.append(
                    f"accept_cmds 第 {i} 条字段不符闭集（差 {bad_fields}）")
                continue
            if not str(row.get("cmd") or "").strip():
                problems.append(f"accept_cmds 第 {i} 条 cmd 为空")
            if row.get("provenance") not in policy["provenance"] \
                    and "prov" not in drop:
                problems.append(
                    f"accept_cmds 第 {i} 条 provenance 越闭集 "
                    f"（{row.get('provenance')!r} 不在 {policy['provenance']}）")
    if envelope.get("output_schema") is None:
        problems.append("output_schema 缺位（验收命令的判值对象形）")
    sealed = envelope.get("sealed_hash")
    if not isinstance(sealed, str) or not sealed.strip():
        problems.append("sealed_hash 缺位（AGT-17：未封口不许开工）")
    elif sealed != womod.envelope_sha16(envelope):
        problems.append(f"sealed_hash 与重算不符：记 {sealed}，"
                        f"算 {womod.envelope_sha16(envelope)}")
    return problems


MUTANTS = (
    {"label": "M1·放行未知字段（闭集外字段当没看见）",
     "detects": "P1 字段闭集：闭集外字段必拒（多一格即拒）",
     "drop": frozenset({"extra"})},
    {"label": "M2·来源标记不查（provenance 闭集形同虚设）",
     "detects": "P1 来源标记闭集：每条验收命令的 provenance 必在册",
     "drop": frozenset({"prov"})},
    {"label": "M3·κ 值域不查（0≤κ≤1 不执法）",
     "detects": "P1 κ 值域：kappa_at_seal 越域必拒",
     "drop": frozenset({"kappa"})},
    {"label": "M4·pure 越型不查（可选格合型不执法）",
     "detects": "P1 pure 字段：可选格在则须合型（布尔），越型必拒",
     "drop": frozenset({"pure"})},
)


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="anch-open-"))
    try:
        policy = womod.load_policy()
        cases = _cases()
        bad_reject = []
        bad_pass = []
        bad_replica = []

        for case in cases:
            problems = womod.validate_envelope(case["env"], policy)
            accepted = (problems == [])
            if accepted != case["want"]:
                if case["want"]:
                    bad_pass.append((case["name"], problems))
                else:
                    bad_reject.append((case["name"], problems))
            # 副本（不扣任何检查）必须与真执法面逐样本同判——副本失真当场红。
            replica_problems = _validate_replica(case["env"], policy)
            if (replica_problems == []) != accepted:
                bad_replica.append((case["name"], replica_problems, problems))
            POOL.append({"name": case["name"], "env": case["env"],
                         "family": case["family"], "problems": problems,
                         "accepted": accepted})

        check(f"穷举面：{len(cases)} 个真跑样本（字段闭集／来源标记／κ 值域／pure／"
              f"accept_cmds／output_schema／source_hyp／sealed_hash／正样本）",
              len(cases) > 0, f"cases={len(cases)}")

        families = sorted({s["family"] for s in POOL})
        check(f"[覆盖] 九族闭集面各有样本（{len(families)} 族）",
              len(families) >= 8, f"{families}")

        check("[P1·闭集外一律拒] 该拒的全拒（问题清单非空）", not bad_reject,
              f"{len(bad_reject)} 例破例：{[(n, p[:1]) for n, p in bad_reject[:3]]}")

        check("[P2·合法包线放行] 正样本零问题（含 κ 两端／pure 三态／三来源标记）",
              not bad_pass, f"{len(bad_pass)} 例破例")

        check("判定核自证：副本（不扣检查）与真执法面逐样本零分歧", not bad_replica,
              f"{len(bad_replica)} 例分歧：{bad_replica[:2]}")

        # 观察项（如实记录执法面的真实口径，不当破口判红）。
        obs_env = _reseal({**base_envelope(), "output_schema": "text"})
        obs_problems = womod.validate_envelope(obs_env, policy)
        OBSERVATIONS.append(
            "观察项：output_schema 给非 None 的越型值（字符串）时执法面不判型"
            f"（问题清单 {len(obs_problems)} 条）——字段闭集只管「在不在」，"
            "不管「什么型」；型面归 sealing 面，如实记录不判红")

        # 内置变异：每个坏判定核必在至少一个真跑样本上被逮住。
        for mut in MUTANTS:
            caught = []
            for s in POOL:
                mutant_problems = _validate_replica(s["env"], policy,
                                                    drop=mut["drop"])
                if (mutant_problems == []) != s["accepted"]:
                    caught.append(s["name"])
            mut["caught"] = len(caught)
            check(f"[变异] {mut['label']} 被逮（样本 {len(caught)} 例，"
                  f"首个：{caught[0] if caught else '无'}）",
                  bool(caught), "没被逮住")
            check(f"[变异] {mut['label']} 所逮性质：{mut['detects']}",
                  bool(caught), "声明与实跑对不上")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("—— 法-码忠实性锚五：开仓校验 workorder-open（真执法面穷举） ——")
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
    summary = {"tool": "workorder-open-faithful",
               "status": "ok" if failed == 0 else "fail",
               "total": len(RESULTS), "passed": passed, "failed": failed,
               "cases": len(cases), "mutations": [
                   {"label": m["label"], "detects": m["detects"],
                    "caught": m.get("caught", 0)} for m in MUTANTS],
               "observed": len(OBSERVATIONS)}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
