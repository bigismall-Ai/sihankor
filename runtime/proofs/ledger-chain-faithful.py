#!/usr/bin/env python3
"""法-码忠实性锚（打样件二）：账本链 ledger-chain——「任意交错后链良构且 t
严格递增；残缺尾行拒写」（fv 一期组四，R-02 防复发，2026-11-15）。

形态照 py/prop_tests.py：独立脚本、自退出 0/1、stdout 末行单行 JSON。
被测对象＝**真账本**（sihruntime.ledger.Ledger 的 flock＋锁内现读尾行 append）。

面（全部真跑）：
  1. 交错穷举：两 actor 的写序枚举至 N=6（保序交错的全排列）——每个交错
     逐一真 append，任意交错后加载零错、链良构、t＝行位严格递增；
  2. 双进程真并发：两进程 × 各 10 条 × 3 轮（barrier 对齐起跑）——加载零错、
     20 行链完整、t 唯一；
  3. 撕裂负例：盘尾残缺（末行无换行）→ append 拒写点名「尾行残缺」且盘上
     一字不动；加载面照旧报坏；
  4. 篡改负例：中行 payload 篡改 → 加载红；只篡 t（prev/hash 不动）→ 加载红
     （R-08 五本对齐同款样本）。

内置变异（照 mutation-kit「detects 本性质」形态）：
  M0 锁外算链（旧 bug 形复刻，红队 R-02 病根）：链头/t 从**内存**算、锁内只写
  ——两进程真并发跑之，产出必坏（重复 t／断链，加载即 LedgerError）＝被逮。

跑法：python3 runtime/proofs/ledger-chain-faithful.py（退出码 0＝全绿）。
"""
from __future__ import annotations

# 法-码忠实性锚 covers 行（锚核验通道的锚面；判据住 core/law/enforcement-registry.toml
# [anchors] 段，本行由 AST 读取不执行）：本锚见证哪条法、见证到哪一行、逐字引文是哪句。
# 切片核验：文件在／行在界内／上下文引文逐字在／法条在册＋登记册在册——
# 法源改一行、锚未随 → 当场红（震荡探测的传感器；锚随法改）。
ANCHOR_COVERS = (
    {"anchor": "ledger-chain", "fact_id": "AGT-16",
     "file": "core/mathematical-model/agent-runtime.toml",
     "line": 116,
     "quote": "epoch(s) = hash(canon(plate_table(s))) ∧ hash(canon(lock(epoch(s)))) = epoch(s) "
              "∧ (epoch(s1) ≠ epoch(s2) → ¬summed(report(s1), report(s2)))",
     "scope": "账本链的不可合并面：链良构且 t 严格递增 ⇒ 旧账新账不会合成一个数"
              "（纪元锁表自证的账本侧；锁表哈希自证那半面不在本锚射程——如实标注）"},
)

import itertools
import json
import shutil
import sys
import tempfile
from multiprocessing import get_context
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME.parent))
sys.path.insert(0, str(RUNTIME))

from sihruntime.canon import GENESIS, canonical_json, chain_hash  # noqa: E402
from sihruntime.ledger import Ledger, LedgerError  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []
OBSERVATIONS: list[str] = []


def check(name: str, ok, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), str(detail)))


# ---------------------------------------------------------------------------
# 双进程工人（spawn 可拾取：模块顶层定义）
# ---------------------------------------------------------------------------
def _ledger_worker(path: str, barrier, tag: str, n: int) -> None:
    led = Ledger(Path(path))
    barrier.wait(timeout=60)
    for i in range(n):
        led.append("probe.append", {"worker": tag, "i": i})


def _old_bug_worker(path: str, barrier, tag: str, n: int) -> None:
    """变异 M0：锁外算链复刻（R-02 修前形态）——prev/t 从内存 events 算，
    锁内只写。两进程各算各的链：先写的行被后写者「看不见」，重复 t 必现。"""
    import fcntl

    events: list[dict] = []
    barrier.wait(timeout=60)
    for i in range(n):
        prev = events[-1]["hash"] if events else GENESIS
        ev = {"type": "probe.oldbug", "payload": {"worker": tag, "i": i},
              "t": len(events), "prev": prev,
              "hash": chain_hash(prev, "probe.oldbug", {"worker": tag, "i": i})}
        with open(path, "a", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                fh.write(canonical_json(ev) + "\n")
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
        events.append(ev)


def _interleavings(na: int, nb: int):
    """A/B 两序保序交错的全枚举（C(na+nb, na) 个）。"""
    total = na + nb
    for picks in itertools.combinations(range(total), na):
        seq = ["B"] * total
        for p in picks:
            seq[p] = "A"
        yield seq


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="fv1-chain-"))
    try:
        # ---- 1. 交错穷举（N ≤ 6）----
        pairs = [(1, 1), (2, 1), (1, 2), (2, 2), (3, 1), (1, 3), (3, 2), (2, 3), (3, 3)]
        total_runs = 0
        bad = 0
        for na, nb in pairs:
            for seq in _interleavings(na, nb):
                total_runs += 1
                p = root / f"il-{na}-{nb}-{total_runs}.ndjson"
                led = Ledger(p)
                ai = bi = 0
                for actor in seq:
                    if actor == "A":
                        led.append("probe.a", {"i": ai})
                        ai += 1
                    else:
                        led.append("probe.b", {"i": bi})
                        bi += 1
                again = Ledger(p)                # 加载面零错
                ts = [e["t"] for e in again.events]
                ok = (len(again.events) == na + nb and again.verify()
                      and ts == list(range(na + nb)))
                if not ok:
                    bad += 1
        check(f"交错穷举（两 actor 保序交错全枚举，N≤6）：{total_runs} 个交错"
              f"全部链良构且 t 严格递增", bad == 0, f"{bad} 个交错坏")

        # ---- 1b. 内存与盘上同源（内存末行＝盘上末行；链头＝末行 hash）----
        p = root / "same.ndjson"
        led = Ledger(p)
        for k in range(3):
            led.append("probe.row", {"i": k})
        again = Ledger(p)
        disk_last = json.loads(p.read_text(encoding="utf-8").splitlines()[-1])
        check("内存与盘上同源：重载后末行与内存末行逐字节一致、链头＝末行 hash",
              again.events[-1] == led.events[-1] == disk_last
              and again.head == disk_last["hash"],
              f"内存 {led.events[-1]}／盘上 {disk_last}")

        # ---- 2. 双进程真并发 ×3 轮 ----
        ctx = get_context("spawn")
        rounds_ok = 0
        for r in range(3):
            p = root / f"race-{r}.ndjson"
            barrier = ctx.Barrier(2)
            procs = [ctx.Process(target=_ledger_worker,
                                 args=(str(p), barrier, tag, 10))
                     for tag in ("A", "B")]
            for proc in procs:
                proc.start()
            for proc in procs:
                proc.join(60)
            codes = [proc.exitcode for proc in procs]
            led = Ledger(p)
            ts = [e["t"] for e in led.events]
            if codes == [0, 0] and len(led.events) == 20 and led.verify() \
                    and sorted(ts) == list(range(20)):
                rounds_ok += 1
        check("双进程真并发（barrier 对齐，各 10 条 ×3 轮）：加载零错、链完整、"
              "t 唯一", rounds_ok == 3, f"{rounds_ok}/3 轮绿")

        # ---- 3. 撕裂负例 ----
        p = root / "torn.ndjson"
        led = Ledger(p)
        led.append("session.opened", {"task": "t"})
        led.append("model.requested", {"actor": "b"})
        raw = p.read_bytes()
        p.write_bytes(raw[:-8])                  # 崩溃写一半
        torn = p.read_bytes()
        try:
            led.append("task.completed", {})
            refused, why = False, "append 竟放行（修前形态：照写不拒）"
        except LedgerError as exc:
            refused, why = "尾行残缺" in str(exc), str(exc)[:80]
        check("撕裂尾行 append 拒写（点名「尾行残缺」）且盘上一字不动",
              refused and p.read_bytes() == torn, why)
        try:
            Ledger(p)
            load_red = False
        except LedgerError:
            load_red = True
        check("撕裂账本加载照旧报坏（fail-closed 双面）", load_red)

        # ---- 4. 篡改负例 ----
        p = root / "tamper.ndjson"
        led = Ledger(p)
        for k in range(5):
            led.append("probe.row", {"i": k})
        lines = p.read_text(encoding="utf-8").splitlines()
        mid = json.loads(lines[2])
        mid["payload"]["i"] = 99                  # 篡 payload（hash 不重算）
        lines[2] = canonical_json(mid)
        p2 = root / "tamper-payload.ndjson"
        p2.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            Ledger(p2)
            payload_red = False
        except LedgerError:
            payload_red = True
        check("中行 payload 篡改 → 加载红（哈希链截住）", payload_red)

        lines = p.read_text(encoding="utf-8").splitlines()
        tail = json.loads(lines[-1])
        tail["t"] = 99                            # 只篡 t：prev/hash 全不动
        lines[-1] = canonical_json(tail)
        p3 = root / "tamper-t.ndjson"
        p3.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            Ledger(p3)
            t_red = False
        except LedgerError:
            t_red = True
        check("只篡 t（prev/hash 不动）→ 加载红（t＝行位单查，R-08 五本对齐）",
              t_red)

        # ---- 变异 M0：锁外算链（旧 bug 形）真并发必坏 ----
        detected = 0
        for r in range(3):
            p4 = root / f"oldbug-{r}.ndjson"
            Path(p4).touch()
            barrier = ctx.Barrier(2)
            procs = [ctx.Process(target=_old_bug_worker,
                                 args=(str(p4), barrier, tag, 20))
                     for tag in ("A", "B")]
            for proc in procs:
                proc.start()
            for proc in procs:
                proc.join(60)
            try:
                mut = Ledger(p4)
                clean = mut.verify() and \
                    [e["t"] for e in mut.events] == list(range(len(mut.events)))
            except LedgerError:
                clean = False
            if not clean:
                detected += 1
        check("变异 M0·锁外算链（旧 bug 形）双进程并发产出必坏（加载红/t 重复）"
              "——被本锚逮住", detected >= 1,
              f"3 轮里 {detected} 轮检出（旧形态下重复 t 必现）")
        OBSERVATIONS.append(
            f"交错 {total_runs} 个＋并发 3 轮＋撕裂 1＋篡改 2＋变异 3 轮；"
            "窗口读（尾 4KB 起步扩窗）不改变字节面（千条 oracle 见考题件）")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print("—— 法-码忠实性锚二：账本链 ledger-chain（真账本穷举） ——")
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
    # 穷举面计数＝真跑样本数（交错 total_runs＋并发 3＋撕裂 2＋篡改 2＋变异 3＋同源 1）。
    cases = total_runs + 12
    print()
    print(f"  性质锚 {len(RESULTS)} 条：{passed} 过 / {failed} 败")
    summary = {"tool": "ledger-chain-faithful",
               "status": "ok" if failed == 0 else "fail",
               "total": len(RESULTS), "passed": passed, "failed": failed,
               "cases": cases,
               "mutations": ["M0·锁外算链（旧 bug 形）"],
               "observed": len(OBSERVATIONS)}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
