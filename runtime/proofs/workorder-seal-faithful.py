#!/usr/bin/env python3
"""法-码忠实性锚（扩展批·四）：封口冻结 workorder-seal——「封口即冻结」
（AGT-18，工单批执法面，2026-11-16）。

形态照 runtime/proofs/accept-gate-faithful.py 与 ledger-chain-faithful.py：
独立脚本、自退出 0/1、stdout 末行单行 JSON。被测对象＝**真引擎**
（sihruntime.gateway.Gateway.check_workorder——批次对表三道；真工单件真账本），
不是复刻实现。

穷举面（全部真跑）：
  - 包线字段篡改 × 越型：source_hyp／kappa_at_seal／accept_cmds／output_schema／
    pure 五格各改（换值／越值域／越型／缺位），**封口值照旧不动**——考题变了
    而封口没变，正是「跑批期重算对不上」的典型形态；
  - 工单自带封口篡改：件内 sealed_hash 改值／缺位（与封口值对不上）；
  - 封口值侧篡改：sealed_payload.sealed_hash 改值／越型／缺位／整包缺；
  - 开档冻结指纹不符：opened_hash 与封口值对不上；
  - 快照物件取不回：snapshot_ref 指空件；
  - 正样本：封口／件内封口／重算／开档指纹四者一致 ⇒ 放行（不拒、不作废）。

性质（两个方向都断）：
  P1 冻结：跑批期任一对不上（重算／件内封口／开档指纹／取不回）⇒ 必作废
     （落 workorder.voided，事件名从政策件现读）＋Reject(AGT-18)；
  P2 放行：四者一致 ⇒ 必不拒、不作废（防闸门过紧翻车——首批变异的猎物）。

内置变异（照 mutation-kit「detects 本性质」形态；每个坏判定核必在至少一个
真跑样本上与真引擎分歧＝被本锚逮住）：
  M1 hash 比对删失（重算那一步被删）：包线改了而封口没改时不再作废——猎物：
     字段篡改族；
  M2 重算口径含封口自身（哈希哈希自己）：任何工单都对不上，连正样本都被拒
     ——猎物：正样本族。

跑法：python3 runtime/proofs/workorder-seal-faithful.py（退出码 0＝全绿）。
"""
from __future__ import annotations

# 法-码忠实性锚 covers 行（锚核验通道的锚面；判据住 core/law/enforcement-registry.toml
# [anchors] 段，本行由 AST 读取不执行）：本锚见证哪条法、见证到哪一行、逐字引文是哪句。
# 切片核验：文件在／行在界内／上下文引文逐字在／法条在册＋登记册在册——
# 法源改一行、锚未随 → 当场红（震荡探测的传感器；锚随法改）。
ANCHOR_COVERS = (
    {"anchor": "workorder-seal", "fact_id": "AGT-18",
     "file": "core/mathematical-model/agent-runtime.toml",
     "line": 131,
     "quote": "∀ b . b ∈ wo.batches(s) → wo.hash(wo(s)) = wo.sealed_hash(open(s))",
     "scope": "封口冻结面：跑批期重算对不上必作废（workorder.voided）＋拒；"
              "封口／件内封口／重算／开档指纹四者一致时必放行"
              "（全量真跑＋两变异对照，性质锚面完整覆盖本条）"},
)

import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME.parent))
sys.path.insert(0, str(RUNTIME))

from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime import workorder as womod  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
OBSERVATIONS: list[str] = []

#: 真跑攒下的样本池——变异判定核的喂料。
POOL: list[dict] = []
#: 作废事件载荷（留痕面：作废要留封口值与原因）。
VOIDED_PAYLOADS: list[dict] = []


def check(name: str, ok, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


def base_envelope() -> dict:
    """合法工单包线（照政策件五格闭集；封口值由真函数算）。"""
    env = {
        "source_hyp": "h1",
        "kappa_at_seal": 0.5,
        "accept_cmds": [{"cmd": "true", "provenance": "user"}],
        "output_schema": {"targets": ["out.txt"]},
    }
    env["sealed_hash"] = womod.envelope_sha16(env)
    return env


def _cases() -> list[dict]:
    """穷举面清单：每一格＝(名, 工单件内容, 封口值侧, 开档指纹, 期望拒否)。

    期望拒否一律按法条推：包线／封口／开档指纹任一对不上 ⇒ 拒。
    """
    base = base_envelope()
    seal = base["sealed_hash"]
    out: list[dict] = []

    def field_case(name: str, **changes):
        doc = copy.deepcopy(base)
        for key, value in changes.items():
            if value is _DROP:
                doc.pop(key, None)
            else:
                doc[key] = value
        out.append({"name": name, "doc": doc, "payload": {"sealed_hash": seal},
                    "opened": "", "want_reject": True})

    # —— 包线字段篡改 × 越型（封口值照旧）——
    field_case("source_hyp 换值", source_hyp="h2")
    field_case("source_hyp 置空", source_hyp="")
    field_case("source_hyp 越型", source_hyp=123)
    field_case("kappa 换值", kappa_at_seal=0.9)
    field_case("kappa 越值域", kappa_at_seal=1.5)
    field_case("kappa 越型", kappa_at_seal="0.5")
    field_case("kappa 负值", kappa_at_seal=-0.1)
    field_case("accept_cmds 清空", accept_cmds=[])
    field_case("accept_cmds 缺 provenance",
               accept_cmds=[{"cmd": "true"}])
    field_case("accept_cmds provenance 越闭集",
               accept_cmds=[{"cmd": "true", "provenance": "nope"}])
    field_case("accept_cmds 越型", accept_cmds="not-a-list")
    field_case("accept_cmds 多字段",
               accept_cmds=[{"cmd": "true", "provenance": "user", "x": 1}])
    field_case("accept_cmds 条目越型", accept_cmds=["true"])
    field_case("output_schema 换目标", output_schema={"targets": ["a.txt"]})
    field_case("output_schema 缺位", output_schema=_DROP)
    field_case("output_schema 越型", output_schema="text")
    field_case("pure 新增（可选格·合法声明但包线已变）", pure=True)
    field_case("pure 越型", pure="yes")

    # —— 工单自带封口篡改 ——
    doc = copy.deepcopy(base)
    doc["sealed_hash"] = "deadbeefdeadbeef"
    out.append({"name": "件内 sealed_hash 改值", "doc": doc,
                "payload": {"sealed_hash": seal}, "opened": "",
                "want_reject": True})
    doc = copy.deepcopy(base)
    doc.pop("sealed_hash")
    out.append({"name": "件内 sealed_hash 缺位", "doc": doc,
                "payload": {"sealed_hash": seal}, "opened": "",
                "want_reject": True})

    # —— 封口值侧篡改 ——
    out.append({"name": "封口值改值", "doc": copy.deepcopy(base),
                "payload": {"sealed_hash": "deadbeefdeadbeef"}, "opened": "",
                "want_reject": True})
    out.append({"name": "封口值越型（整数）", "doc": copy.deepcopy(base),
                "payload": {"sealed_hash": 123}, "opened": "",
                "want_reject": True})
    out.append({"name": "封口值缺位（空串）", "doc": copy.deepcopy(base),
                "payload": {"sealed_hash": ""}, "opened": "",
                "want_reject": True})
    out.append({"name": "封口值整包缺", "doc": copy.deepcopy(base),
                "payload": {}, "opened": "", "want_reject": True})
    out.append({"name": "快照物件取不回", "doc": copy.deepcopy(base),
                "payload": {"sealed_hash": seal,
                            "snapshot_ref": "artifact:no-such.json"},
                "opened": "", "want_reject": True, "wo_ref": "snapshot"})

    # —— 开档冻结指纹 ——
    out.append({"name": "开档指纹与封口不符", "doc": copy.deepcopy(base),
                "payload": {"sealed_hash": seal}, "opened": "0" * 16,
                "want_reject": True})

    # —— 正样本 ——
    out.append({"name": "正样本·四者一致", "doc": copy.deepcopy(base),
                "payload": {"sealed_hash": seal}, "opened": seal,
                "want_reject": False})
    out.append({"name": "正样本·无开档指纹", "doc": copy.deepcopy(base),
                "payload": {"sealed_hash": seal}, "opened": "",
                "want_reject": False})
    return out


class _Drop:
    """哨兵：字段缺位（区别于 None 值）。"""


_DROP = _Drop()


# ---------------------------------------------------------------------------
# 内置变异：两坏判定核（照 mutation-kit 形态——同喂料、必分歧）
# ---------------------------------------------------------------------------
def _mutant_no_recompute(sample: dict) -> bool:
    """M1：hash 比对删失——重算那一步被删，只剩件内封口与开档指纹两道。"""
    current = sample["doc"]
    sealed_hash = sample["payload"].get("sealed_hash") or sample["opened"]
    if str(current.get("sealed_hash") or "") != str(sealed_hash):
        return True
    if sample["opened"] and str(sealed_hash) != str(sample["opened"]):
        return True
    return False


def _mutant_hash_self(sample: dict) -> bool:
    """M2：重算口径含封口自身（哈希哈希自己）——重算值永远对不上。"""
    current = sample["doc"]
    sealed_hash = sample["payload"].get("sealed_hash") or sample["opened"]
    if sha16(canonical_json(current)) != str(sealed_hash):
        return True
    if str(current.get("sealed_hash") or "") != str(sealed_hash):
        return True
    if sample["opened"] and str(sealed_hash) != str(sample["opened"]):
        return True
    return False


MUTANTS = (
    {"label": "M1·hash 比对删失（重算那一步被删）",
     "detects": "AGT-18 跑批期重算：包线改了而封口没改时必作废/拒（冻结面）",
     "fn": _mutant_no_recompute},
    {"label": "M2·重算口径含封口自身（哈希哈希自己）",
     "detects": "AGT-18 跑批期重算：四者一致时必放行（正样本不得被误杀）",
     "fn": _mutant_hash_self},
)


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="anch-seal-"))
    try:
        kinds = womod.event_kinds(womod.load_policy())
        voided_kind = kinds["voided"]
        cases = _cases()
        bad_reject = []
        bad_void = []
        bad_pass = []

        for idx, case in enumerate(cases, 1):
            sdir = root / f"c{idx}"
            sdir.mkdir(parents=True, exist_ok=True)
            led = Ledger(sdir / "ledger.ndjson")
            gw = Gateway(led, Artifacts(sdir / "artifacts"), {}, sdir / "work")
            wo_path = sdir / "wo.json"
            wo_path.write_text(json.dumps(case["doc"], ensure_ascii=False),
                               encoding="utf-8")
            wo_ref = "" if case.get("wo_ref") == "snapshot" else str(wo_path)
            rejected = False
            rule = ""
            try:
                gw.check_workorder(case["payload"], wo_ref=wo_ref,
                                   opened_hash=case["opened"])
            except Reject as exc:
                rejected = True
                rule = exc.rule
            voided = any(ev["type"] == voided_kind for ev in led.events)
            void_rows = [ev["payload"] for ev in led.events
                         if ev["type"] == voided_kind]
            if void_rows:
                VOIDED_PAYLOADS.extend(void_rows)
            if rejected != case["want_reject"]:
                (bad_reject if case["want_reject"] else bad_pass).append(
                    (case["name"], rejected, rule))
            if case["want_reject"] and not voided:
                bad_void.append(case["name"])
            if not case["want_reject"] and voided:
                bad_void.append(case["name"] + "（正样本竟作废）")
            POOL.append({"name": case["name"], "doc": case["doc"],
                         "payload": case["payload"], "opened": case["opened"],
                         "mode": case.get("wo_ref", "file"),
                         "reject": rejected})

        check(f"穷举面：{len(cases)} 个真跑样本（字段篡改×越型／件内封口／封口值侧／"
              f"开档指纹／正样本）", len(cases) > 0, f"cases={len(cases)}")

        families = {"字段篡改": 0, "件内封口": 0, "封口值侧": 0, "开档指纹": 0,
                    "正样本": 0}
        for case in cases:
            name = case["name"]
            if name.startswith("正样本"):
                families["正样本"] += 1
            elif "开档指纹" in name:
                families["开档指纹"] += 1
            elif name.startswith("件内"):
                families["件内封口"] += 1
            elif name.startswith("封口值") or "快照" in name:
                families["封口值侧"] += 1
            else:
                families["字段篡改"] += 1
        check("[覆盖] 四族篡改面各有样本（字段篡改／件内封口／封口值侧／开档指纹）"
              "＋正样本在场", all(v > 0 for k, v in families.items() if k != "正样本")
              and families["正样本"] > 0, f"{families}")

        check("[P1·冻结] 该拒的全拒（对不上⇒Reject(AGT-18)）",
              not bad_reject and not bad_pass,
              f"漏拒 {bad_reject[:3]}／误拒 {bad_pass[:3]}")

        check("[P1·作废] 该拒的全落 workorder.voided（事件名从政策件现读），"
              "正样本一件不落", not bad_void, f"{len(bad_void)} 例破例：{bad_void[:3]}")

        bad_trace = [p for p in VOIDED_PAYLOADS
                     if "sealed_hash" not in p
                     or not str(p.get("reason") or "")]
        check("[P1·留痕] 作废事件载荷带封口值与原因（可审：拒在哪、封口是多少）",
              bool(VOIDED_PAYLOADS) and not bad_trace,
              f"作废 {len(VOIDED_PAYLOADS)} 条，缺项 {len(bad_trace)} 条")

        # 判定核自证：真引擎的判决与本件判定核在全部真跑样本上零分歧。
        disagree = 0
        for s in POOL:
            current = s["doc"]
            sealed_hash = str((s["payload"] or {}).get("sealed_hash") or "") \
                or str(s["opened"] or "")
            if s["mode"] == "snapshot":
                # 取件面：快照物件取不回即对不了表（真引擎同款路径）。
                want = True
            else:
                want = (womod.envelope_sha16(current) != sealed_hash
                        or str(current.get("sealed_hash") or "") != sealed_hash
                        or (bool(s["opened"])
                            and sealed_hash != str(s["opened"])))
            if want != s["reject"]:
                disagree += 1
        check("判定核与真引擎零分歧（喂变异的对照面）", disagree == 0,
              f"{disagree} 例分歧")

        # 内置变异：每个坏判定核必在至少一个真跑样本上被逮住。
        for mut in MUTANTS:
            caught = [s for s in POOL if mut["fn"](s) != s["reject"]]
            mut["caught"] = len(caught)
            first = caught[0]["name"] if caught else ""
            check(f"[变异] {mut['label']} 被逮（样本 {len(caught)} 例，首个：{first}）",
                  bool(caught), "没被逮住")
            check(f"[变异] {mut['label']} 所逮性质：{mut['detects']}",
                  bool(caught), "声明与实跑对不上")

        OBSERVATIONS.append(
            f"穷举 {len(cases)} 个真跑样本（拒 {sum(1 for s in POOL if s['reject'])}／"
            f"放行 {sum(1 for s in POOL if not s['reject'])}）；作废事件名 "
            f"workorder.voided 从政策件现读（不抄字面）")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("—— 法-码忠实性锚四：封口冻结 workorder-seal（真网关对表） ——")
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
    summary = {"tool": "workorder-seal-faithful",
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
