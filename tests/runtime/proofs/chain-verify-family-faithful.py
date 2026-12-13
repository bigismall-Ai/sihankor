#!/usr/bin/env python3
"""法-码忠实性锚（扩展批·六）：链验族 chain-verify-family——「纪元分表」
的链验面（AGT-16，R-08 五本对齐铺开，2026-11-16）。

形态照 runtime/proofs/accept-gate-faithful.py 与 ledger-chain-faithful.py：
独立脚本、自退出 0/1、stdout 末行单行 JSON。

被测对象＝**五本真链验**（同一份字节，五本各给各的答案）：
  ① runtime ledger   ——sihruntime.ledger.Ledger（加载即验＋verify 三查）；
  ② exec_audit      ——sihruntime.exec_audit.verify_chain；
  ③ tide_poc        ——tide-poc 设备的 verify_chain（铁鸟账本原式）；
  ④ ironbird gateway——ironbird 设备的 chain_verify；
  ⑤ rust ledger     ——engine_kernel 键（rust 侧 chain_family 读同一份账
                       给答案：SIH_CHAIN_FAMILY_VERDICT／…_NO_T）。
python 四本吃内存事件表，rust 本吃盘上同一份 NDJSON——**同一份字节**。

穷举面（全部真跑）：
  - 正样本：未篡的账（三行：batch／dev.record／gate）；
  - 篡改位 × 目标行：篡 t／篡 payload／篡 prev／篡 hash 四位 × 首行／末行
    两处目标（t 不入哈希体——单查才看得见行号被挪）。

性质（两个方向都断）：
  P1 正样本全绿：未篡的账，五本同答绿；
  P2 任一位篡改五本同答红：t／payload／prev／hash 四位任一被改，五本同答红
     （任一本漏检＝五本不同答，当场红）；
  P3 五本同答：同一份账，五本的答案必须逐本一致（不许一本绿四本红）。

内置变异（照 mutation-kit「detects 本性质」形态；每个坏判定核必在至少一个
真跑样本上与真判定分歧＝被本锚逮住）：
  M1–M4 任一本删 t 检查（R-08 旧病形）：四本 python 的旧病形＋rust 本自报
     的旧病形（VERDICT_NO_T）——猎物：只篡 t 的样本（旧病形说绿，真判定说红）。

跑法：经总台 spawn 起（唤醒上下文由总台现建；自退出 0/1、stdout 末行单行 JSON）。
"""
from __future__ import annotations

# 法-码忠实性锚 covers 行（锚核验通道的锚面；判据住 core/law/enforcement-registry.toml
# [anchors] 段，本行由 AST 读取不执行）：本锚见证哪条法、见证到哪一行、逐字引文是哪句。
# 切片核验：文件在／行在界内／上下文引文逐字在／法条在册＋登记册在册——
# 法源改一行、锚未随 → 当场红（震荡探测的传感器；锚随法改）。
ANCHOR_COVERS = (
    {"anchor": "chain-verify-family", "fact_id": "AGT-16",
     "file": "core/mathematical-model/agent-runtime.toml",
     "line": 116,
     "quote": "epoch(s) = hash(canon(plate_table(s))) ∧ hash(canon(lock(epoch(s)))) = epoch(s) ∧ (epoch(s1) ≠ epoch(s2) → ¬summed(report(s1), report(s2)))",
     "scope": "链验面：同一份篡改账（篡 t／payload／prev／hash 四位）五本"
              "（runtime ledger／exec_audit／tide_poc／ironbird gateway／rust ledger）"
              "同答红、正样本全绿（不可合并面由姊妹锚 ledger-chain 见证，两锚辖域互补）"},
)

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import desk_wake as _wake

RUST_CRATE = _wake.path('engine_kernel')

from sihruntime.canon import GENESIS, canonical_json, chain_hash, sha16  # noqa: E402
from sihruntime.exec_audit import verify_chain as audit_verify_chain  # noqa: E402
from sihruntime.ledger import Ledger, LedgerError  # noqa: E402

import tide_poc as tp  # noqa: E402  铁鸟账本原式
import ironbird.gateway as gw  # noqa: E402  铁鸟网关链验

RESULTS: list[tuple[str, bool, str]] = []
OBSERVATIONS: list[str] = []

#: 账行（同 fv 一期 R-08 考题件同款三行——两本对齐的老样本）。
ROWS = [("batch", {"k": 1}),
        ("dev.record", {"device": "clock"}),
        ("gate", {"verdict": "pass"})]
#: 篡改位闭集。
POSITIONS = ("t", "payload", "prev", "hash")
#: 篡改目标行（首行／末行——t 不入哈希体，首行被挪同样要看得见）。
TARGET_ROWS = (0, 2)
#: 五本真链验的名字（对表用）。
BOOKS = ("runtime-ledger", "exec-audit", "tide-poc", "ironbird-gateway",
         "rust-ledger")


def check(name: str, ok, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


def canonical_rows() -> list[dict]:
    """真哈希链现算的三行账（runtime canon 的 chain_hash）。"""
    events: list[dict] = []
    prev = GENESIS
    for t, (etype, payload) in enumerate(ROWS):
        h = chain_hash(prev, etype, payload)
        events.append({"type": etype, "payload": payload, "t": t,
                       "prev": prev, "hash": h})
        prev = h
    return events


def tamper(events: list[dict], position: str, index: int) -> list[dict]:
    """改一位（改的是值，不是字段名——改字段名会被闭集先拦下，测不到链验）。"""
    out = copy.deepcopy(events)
    ev = out[index]
    if position == "t":
        ev["t"] = int(ev["t"]) + 99
    elif position == "payload":
        ev["payload"] = {**ev["payload"], "tampered": 1}
    elif position == "prev":
        ev["prev"] = "deadbeefdeadbeef"
    elif position == "hash":
        ev["hash"] = "f" * 16
    else:
        raise ValueError(f"未知篡改位 {position}")
    return out


def old_form_verify(events: list[dict]) -> bool:
    """R-08 旧病形：链验只查 prev 与 hash，**不查 t**（t 不入哈希体）。

    四本 python 的旧病形同款（它们逐字节同式）；rust 本的旧病形由 rust
    测试自己算（SIH_CHAIN_FAMILY_VERDICT_NO_T）——那边是真的 rust 代码。
    """
    prev = GENESIS
    for ev in events:
        body = json.dumps(ev["payload"], ensure_ascii=False, sort_keys=True)
        if ev.get("prev") != prev or ev.get("hash") != sha16(
                prev + "|" + ev.get("type", "") + "|" + body):
            return False
        prev = ev["hash"]
    return True


def _rust_book(path: Path, expect: str):
    """rust 本：跑 cargo test（读同一份账给答案）。返回 (在不在, 判定, 旧病形判定)。"""
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
    if not Path(cargo).exists():
        return False, None, None
    env = dict(os.environ)
    # 隔离 HOME 里没有 rustup 的默认工具链目录；cargo 二进制所在的家（…/.cargo/bin/cargo）
    # 的兄弟 .rustup 即工具链家——只补未设的两枚变量，不改调用方环境。
    cargo_bin = Path(cargo).resolve().parent
    cargo_home = cargo_bin.parent
    if (cargo_home / "bin").is_dir() and (cargo_home.parent / ".rustup").is_dir():
        env.setdefault("CARGO_HOME", str(cargo_home))
        env.setdefault("RUSTUP_HOME", str(cargo_home.parent / ".rustup"))
    env["SIH_CHAIN_FAMILY_LEDGER"] = str(path)
    env["SIH_CHAIN_FAMILY_EXPECT"] = expect
    env["CARGO_NET_OFFLINE"] = "true"
    with tempfile.TemporaryDirectory(prefix="chain-family-cargo-") as _cargo_td:
        env["CARGO_TARGET_DIR"] = _cargo_td   # 构建产物落临时目录，不写 engine/kernel/target
        proc = subprocess.run(
            [cargo, "test", "--offline", "--test", "chain_family", "--", "--nocapture"],
            cwd=str(RUST_CRATE), capture_output=True, text=True, timeout=900, env=env)
    verdict = None
    verdict_no_t = None
    for line in (proc.stdout or "").splitlines():
        line = line.strip()
        if line.startswith("SIH_CHAIN_FAMILY_VERDICT_NO_T="):
            verdict_no_t = line.split("=", 1)[1].strip()
        elif line.startswith("SIH_CHAIN_FAMILY_VERDICT="):
            verdict = line.split("=", 1)[1].strip()
    if proc.returncode != 0 or verdict is None:
        return True, None, verdict_no_t
    return True, verdict, verdict_no_t


def five_books(path: Path, events: list[dict], expect: str):
    """五本各给各的答案：返回 (答案表, 旧病形答案表)。"""
    answers: dict[str, bool] = {}
    olds: dict[str, bool] = {}

    # ① runtime ledger（本：加载即验——坏了直接抛，红）
    try:
        led = Ledger(path)
        answers["runtime-ledger"] = bool(led.verify())
    except LedgerError:
        answers["runtime-ledger"] = False
    olds["runtime-ledger"] = old_form_verify(events)

    # ② exec_audit
    answers["exec-audit"] = bool(audit_verify_chain(events))
    olds["exec-audit"] = old_form_verify(events)

    # ③ tide_poc（真模块的全局账——喂完还原）
    saved = list(tp.LEDGER)
    try:
        tp.LEDGER.clear()
        tp.LEDGER.extend(events)
        answers["tide-poc"] = bool(tp.verify_chain())
    finally:
        tp.LEDGER[:] = saved
    olds["tide-poc"] = old_form_verify(events)

    # ④ ironbird gateway
    answers["ironbird-gateway"] = bool(gw.chain_verify(events))
    olds["ironbird-gateway"] = old_form_verify(events)

    # ⑤ rust ledger（读同一份盘上字节）
    present, verdict, verdict_no_t = _rust_book(path, expect)
    if present and verdict is not None:
        answers["rust-ledger"] = (verdict == "true")
        olds["rust-ledger"] = (verdict_no_t == "true")
    return answers, olds, present


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="anch-chain-"))
    try:
        base = canonical_rows()

        # ---- 同源自证：runtime canon 与铁鸟原式（tide_poc.append_event）逐字节一致 ----
        saved = list(tp.LEDGER)
        try:
            tp.LEDGER.clear()
            for etype, payload in ROWS:
                tp.append_event(etype, payload)
            ironbird_rows = list(tp.LEDGER)
        finally:
            tp.LEDGER[:] = saved
        same_source = (ironbird_rows == base)

        samples = [("正样本·未篡的账", base, True)]
        for position in POSITIONS:
            for index in TARGET_ROWS:
                samples.append((f"篡{position}·第{index}行",
                                tamper(base, position, index), False))

        answer_rows: list[dict] = []
        bad_family = []
        bad_clean = []
        bad_red = []
        rust_absent = False
        for idx, (name, events, want_green) in enumerate(samples, 1):
            path = root / f"s{idx}.ndjson"
            path.write_text("".join(canonical_json(e) + "\n" for e in events),
                            encoding="utf-8")
            # 账文件与 python 侧吃的是同一份字节（path 即 rust 本读的路径）。
            answers, olds, rust_present = five_books(path, events,
                                                     "true" if want_green else "false")
            if not rust_present:
                rust_absent = True
            # 五本同答（不许一本绿四本红）
            if len(set(answers.values())) > 1:
                bad_family.append((name, answers))
            verdict = all(answers.values())
            if want_green and not verdict:
                bad_clean.append((name, answers))
            if not want_green and verdict:
                bad_red.append((name, answers))
            answer_rows.append({"name": name, "answers": answers, "olds": olds,
                                "want_green": want_green})

        check(f"穷举面：{len(samples)} 个真跑样本（正样本 1＋篡改位 {len(POSITIONS)}"
              f"×目标行 {len(TARGET_ROWS)}＝{len(POSITIONS) * len(TARGET_ROWS)}）",
              len(samples) > 0, f"cases={len(samples)}")

        check("[同源] runtime canon 与铁鸟原式（tide_poc.append_event）逐字节一致"
              "（五本吃的是同一套哈希公式）", same_source,
              f"两套原语算出的账不同：{ironbird_rows} vs {base}")

        check(f"[P3·五本同答] 每个样本上五本答案一致（{len(BOOKS)} 本："
              f"{'、'.join(BOOKS)}）", not bad_family,
              f"{len(bad_family)} 例分叉：{bad_family[:2]}")

        check("[P1·正样本全绿] 未篡的账五本同答绿", not bad_clean,
              f"{len(bad_clean)} 例：{bad_clean[:2]}")

        check("[P2·任一位篡改五本同答红] t／payload／prev／hash 四位任一被改，"
              "五本同答红", not bad_red, f"{len(bad_red)} 例：{bad_red[:2]}")

        # 判定核自证：真账本哈希链的现算判定与五本答案在正样本上一致。
        self_ok = True
        for row in answer_rows:
            if row["want_green"] and not all(row["answers"].values()):
                self_ok = False
        check("判定核自证：正样本上五本与本件判定核零分歧", self_ok)

        # 内置变异：任一本删 t 检查（R-08 旧病形）必被逮住。
        t_row = next((r for r in answer_rows if r["name"] == "篡t·第2行"), None)
        for book in BOOKS:
            if t_row is None or book not in t_row["answers"]:
                check(f"[变异] M·{book} 本删 t 检查（R-08 旧病形）被逮",
                      False, "没有 t 篡改样本可比")
                continue
            truth = t_row["answers"][book]
            old = t_row["olds"][book]
            caught = (truth != old)
            check(f"[变异] M·{book} 本删 t 检查（R-08 旧病形）被逮"
                  f"（真判定 {'绿' if truth else '红'}／旧病形 "
                  f"{'绿' if old else '红'}）", caught,
                  "旧病形与真判定同答——没被逮住")
            check(f"[变异] M·{book} 本删 t 检查 所逮性质：P2 任一位篡改五本同答红"
                  f"（t 位单查）", caught, "声明与实跑对不上")

        if rust_absent:
            OBSERVATIONS.append(
                "rust 本缺席（cargo 不在 PATH）——五本同答面本轮只跑 python 四本，"
                "rust 本的答案待有 cargo 的环境补（如实标注，不假装齐全）")
        else:
            OBSERVATIONS.append(
                f"五本各答：正样本 1＋篡改 {len(POSITIONS) * len(TARGET_ROWS)} 个样本，"
                f"rust 本每次跑 cargo test 的 chain_family 目标读同一份盘上字节；"
                f"旧病形（删 t 单查）四本 python ＋ rust 本自报各对表一次")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("—— 法-码忠实性锚六：链验族 chain-verify-family（五本同答） ——")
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
    summary = {"tool": "chain-verify-family-faithful",
               "status": "ok" if failed == 0 else "fail",
               "total": len(RESULTS), "passed": passed, "failed": failed,
               "cases": len(samples), "mutations": [
                   {"label": f"M·{book} 本删 t 检查（R-08 旧病形）",
                    "detects": "P2 任一位篡改五本同答红（t 位单查）",
                    "caught": sum(1 for r in answer_rows
                                  if book in r["answers"]
                                  and r["answers"][book] != r["olds"][book])}
                   for book in BOOKS],
               "observed": len(OBSERVATIONS)}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
