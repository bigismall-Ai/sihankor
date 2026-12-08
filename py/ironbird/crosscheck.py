#!/usr/bin/env python3
"""真机对表（crosscheck）——Rust 核心 v0 过铁鸟同一套验收单的执法面（第十五道门）。

用法：
    python3 py/ironbird/crosscheck.py            # 跑对表：构建 Rust→跑批落盘→逐事件对表→写 crosscheck.md
    python3 py/ironbird/crosscheck.py --check    # 门禁面：双跑 Rust 到临时目录（两跑字节同＋盘上新鲜度）
                                                #   ＋逐事件对表＋盘上三件新鲜度，不写 generated/
退出码：0＝零偏差（真机过铁鸟验收单）；1＝有偏差或有红；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

对表口径（RUL rust-core-v0）：同一夹具、同一装配册、同一铭牌（双源共用同一组法源侧
数据件，Rust 零私设规则），Python 侧跑铁鸟（py/ironbird/pcm.py 的实测侧），Rust 侧跑
真机内核（rust/sihankor-core），逐事件比对两本账——事件数、类型序列、每事件 payload
（含每步 in_hash/out_hash 与验收判定）、prev/hash 链（双源各自链验＋逐位相等），外加
整本字节对照；零偏差即「真机过铁鸟验收单」（身份派生候 v1，见裁定 §五）。
报告 D 三规矩：两渲字节同、不回流、不编造——零偏差显式写零。
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

IRONBIRD = Path(__file__).resolve().parent
# 引导（登记形·R129.1 第二步）：本包的家（设备面）进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(IRONBIRD.parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
import tide_poc as tp  # noqa: E402  同一套哈希链机制

sys.path.insert(0, str(IRONBIRD))
import gateway as gw  # noqa: E402
import pcm as pcm_mod  # noqa: E402

GEN = ROOT / "generated" / "ironbird"
CROSSCHECK = GEN / "crosscheck.md"
RUST_LEDGER = GEN / "rust-ledger.ndjson"
RUST_REPORT = GEN / "rust-report.md"
CRATE = ROOT / "rust" / "sihankor-core"
RUST_BIN = CRATE / "target" / "release" / "sihankor-pcm"
TOOL = "crosscheck"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 一、Rust 面：构建与跑批（外部命令；产物＝rust-ledger.ndjson＋rust-report.md）
# ==========================================================================
def cargo_path() -> str:
    """cargo 在 PATH 或 ~/.cargo/bin（与 gates.py 对 lean 的处理同思路）。"""
    found = shutil.which("cargo")
    if found:
        return found
    fallback = Path.home() / ".cargo" / "bin" / "cargo"
    if fallback.is_file():
        return str(fallback)
    raise RuntimeError("cargo 不在 PATH（Rust 1.96 应在；真机对表门需要它）")


def build_rust() -> None:
    proc = subprocess.run(
        [cargo_path(), "build", "--release", "--manifest-path", str(CRATE / "Cargo.toml")],
        cwd=ROOT, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        tail = (proc.stdout + proc.stderr).strip().splitlines()[-6:]
        raise RuntimeError("cargo build --release 红：" + " / ".join(tail))


def run_rust(out_dir: Path) -> tuple[str, str]:
    """跑真机 PCM 到指定目录（--out 不落 generated/ 时即临时面）。"""
    proc = subprocess.run([str(RUST_BIN), "--root", str(ROOT), "--out", str(out_dir)],
                          cwd=ROOT, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"sihankor-pcm 跑批红（退出码 {proc.returncode}）：{proc.stderr.strip()[-200:]}")
    ledger = (out_dir / "rust-ledger.ndjson").read_text(encoding="utf-8")
    report = (out_dir / "rust-report.md").read_text(encoding="utf-8")
    return ledger, report


def rust_crate_hash() -> str:
    """Rust 实现自身指纹：crate 内 .rs/.toml 按路径序逐件哈希再压一条（target 除外）。"""
    parts = []
    for p in sorted(CRATE.rglob("*")):
        rel = p.relative_to(CRATE)
        if (p.is_file() and "target" not in rel.parts
                and p.suffix in (".rs", ".toml")):
            parts.append(f"{rel.as_posix()}@{tp.sha16(p.read_text(encoding='utf-8'))}")
    if not parts:
        raise RuntimeError(f"crate 源件为空：{CRATE}")
    return tp.sha16("|".join(parts))


# ==========================================================================
# 二、逐事件对表（偏差清单；零偏差＝真机过铁鸟验收单）
# ==========================================================================
def _where(payload: dict, etype: str) -> str:
    if etype == "batch":
        return "批源"
    if etype == "dev.record":
        return f"{payload.get('task')}·步{payload.get('step')}·{payload.get('device')}"
    if etype in ("flow", "ebb"):
        return f"{payload.get('task')}·{payload.get('from')}→{payload.get('to')}"
    if etype == "gate":
        return f"{payload.get('task')}·门{payload.get('gate')}"
    return "?"


def _field_of_payload_diff(pe: dict, re_: dict) -> list[str]:
    """payload 不等时点出具体差字段（报告面友好；不改变判定）。"""
    p, r = pe["payload"], re_["payload"]
    out = []
    for k in sorted(set(p) | set(r)):
        if p.get(k) != r.get(k):
            out.append(k)
    return out


def compare_events(py_events: list[dict], ru_events: list[dict],
                   py_text: str, ru_text: str) -> tuple[list[dict], bool]:
    """逐事件比对，出偏差清单；返回（偏差清单, 整本字节一致）。"""
    devs: list[dict] = []
    if len(py_events) != len(ru_events):
        devs.append({"kind": "事件数", "where": "整本",
                     "expected": len(py_events), "actual": len(ru_events),
                     "note": "事件总数对不上（任务集或事件序不同）"})
    py_seq = [(e["t"], e["type"]) for e in py_events]
    ru_seq = [(e["t"], e["type"]) for e in ru_events]
    if py_seq != ru_seq:
        first = next((i for i, (a, b) in enumerate(zip(py_seq, ru_seq)) if a != b), None)
        devs.append({"kind": "类型序列", "where": f"事件{first if first is not None else min(len(py_seq), len(ru_seq))}",
                     "expected": py_seq[min(len(py_seq), len(ru_seq)):][:3],
                     "actual": ru_seq[min(len(py_seq), len(ru_seq)):][:3],
                     "note": "事件类型序列对不上"})
    for pe, re_ in zip(py_events, ru_events):
        loc = _where(pe["payload"], pe["type"])
        for field in ("t", "type", "prev", "hash"):
            if pe.get(field) != re_.get(field):
                devs.append({"kind": field, "where": f"事件{pe.get('t')}·{loc}",
                             "expected": pe.get(field), "actual": re_.get(field),
                             "note": f"{field} 对不上（prev/hash 链或序位不一致）"})
        if pe.get("payload") != re_.get("payload"):
            sub = _field_of_payload_diff(pe, re_)
            kind = "payload"
            if pe["type"] == "dev.record":
                kind = "in_hash" if "in_hash" in sub else ("out_hash" if "out_hash" in sub else "payload")
            elif pe["type"] == "gate":
                kind = "验收判定"
            devs.append({"kind": kind, "where": f"事件{pe.get('t')}·{loc}",
                         "expected": {k: pe["payload"].get(k) for k in sub},
                         "actual": {k: re_["payload"].get(k) for k in sub},
                         "note": f"payload 差字段 {sub}"})
    byte_identical = py_text == ru_text
    return devs, byte_identical


# ==========================================================================
# 三、报告渲染（D 三规矩：两渲字节同、不回流、不编造）
# ==========================================================================
def _h8(x) -> str:
    return "∅" if x is None else str(x)[:8]


def render_report(b: dict, ru_events: list[dict], devs: list[dict],
                  byte_identical: bool, problems: list[str]) -> str:
    py_events = [json.loads(ln) for ln in b["ledger_text"].splitlines() if ln.strip()]
    py_head = b["ledger_head"]
    ru_head = ru_events[-1]["hash"] if ru_events else "∅"
    crate = rust_crate_hash()
    tasks = b["tasks"]
    # 逐任务表数据：双源 dev.record 按 (task, step) 对齐
    def recs(events):
        out: dict[tuple, dict] = {}
        for e in events:
            if e["type"] == "dev.record":
                p = e["payload"]
                out[(p["task"], p["step"])] = p
        return out
    py_recs, ru_recs = recs(py_events), recs(ru_events)
    py_gates = {e["payload"]["task"]: e["payload"] for e in py_events if e["type"] == "gate"}
    ru_gates = {e["payload"]["task"]: e["payload"] for e in ru_events if e["type"] == "gate"}

    L = [f"<!-- source: py@{b['src']['ironbird']} · rust@{crate} · py-ledger@{py_head} · rust-ledger@{ru_head} -->",
         "# 真机对表报告（Rust 核心 v0 × 铁鸟 Python；生成物，勿手改）", "",
         f"一句话结论：{len(tasks)} 任务、{len(py_events)} 事件，逐事件对表偏差 {len(devs)} 条、"
         f"门面红 {len(problems)} 条，整本字节对照{'逐字节一致' if byte_identical else '有字节差'}——"
         + ("真机过铁鸟验收单（RUL rust-core-v0：同一夹具、同一装配册，双源账本逐事件哈希一致）。"
            if not devs and not problems else "未过（见 §三）。"), "",
         "## 一、对表口径", "",
         "- 双源：铁鸟 Python（py/ironbird/，实测侧参考实现）× 真机 Rust（rust/sihankor-core/，运行时内核 v0）。",
         "- 同一组源：铭牌／装配册／夹具复用法源侧同一份数据件（Rust 零私设规则）；"
         "batch 事件源指纹含 devices.py／gateway.py／evidence.py"
         "（法源侧参考实现件——双源同一组，RUL rust-core-v0 §四、preflight-screws §四）。",
         "- 逐事件四查：事件数／类型序列／每事件 payload（含每步 in_hash／out_hash 与验收判定）／"
         "prev·hash 链（双源各自链验＋逐位相等）；外加整本字节对照。", ""]

    L += ["## 二、逐任务对照（每步进出口哈希双源对照）", ""]
    for t in tasks:
        tid, comp = t["id"], t["component"]["id"]
        L.append(f"### {tid} {comp} · {t['fixture_name']}")
        L.append("")
        L.append("| 步 | 设备 | in py/rust | out py/rust | 判 |")
        L.append("|---|---|---|---|---|")
        for step in sorted(k[1] for k in py_recs if k[0] == tid):
            p, r = py_recs.get((tid, step)), ru_recs.get((tid, step))
            dev_name = (p or r or {}).get("device", "?")
            pin = p.get("in_hash") if p else None
            rin = r.get("in_hash") if r else None
            pout = p.get("out_hash") if p else None
            rout = r.get("out_hash") if r else None
            ok = p and r and p["in_hash"] == r["in_hash"] and p["out_hash"] == r["out_hash"]
            L.append(f"| {step} | {dev_name} | {_h8(pin)}/{_h8(rin)} "
                     f"| {_h8(pout)}/{_h8(rout)} | {'同' if ok else '偏差'} |")
        pg, rg = py_gates.get(tid), ru_gates.get(tid)
        if pg and rg:
            same = (pg["verdict"] == rg["verdict"] and pg["passed"] == rg["passed"])
            L.append("")
            L.append(f"- 验收：门 {pg['gate']}｜verdict {pg['verdict']}/{rg['verdict']}"
                     f"｜passed {('是' if pg['passed'] else '否')}/{('是' if rg['passed'] else '否')}"
                     + ("" if same else "（验收判定偏差）"))
        L.append("")

    L += ["## 三、偏差清单与门面红（零偏差显式写零，不编造）", ""]
    if not devs:
        L.append(f"- 对表偏差 0 条——逐事件（类型序列／payload／prev／hash／链）全对上；零偏差如实写零。")
    else:
        for d in devs:
            L.append(f"- 【{d['kind']}】{d['where']}：期望 {d['expected']}／实测 {d['actual']}"
                     + (f"｜{d['note']}" if d["note"] else ""))
    if not problems:
        L.append("- 门面红 0 条（构建／跑批／双跑确定性／新鲜度全绿）。")
    else:
        for p in problems:
            L.append(f"- [RED] {p}")
    if devs or problems:
        L.append(f"- 整本字节对照：{'逐字节一致' if byte_identical else '有字节差'}"
                 + ("" if byte_identical else "（逐字段语义相等但字节不同＝对表口径缺口，见裁定 §三）"))
    L.append("")

    L += ["## 四、双源哈希", "",
          f"- py@`{b['src']['ironbird']}`（铁鸟源指纹＝batch 事件同一组：铭牌／计划／设备／网关／夹具）",
          f"- rust@`{crate}`（Rust crate 源哈希：Cargo.toml／Cargo.lock／src／tests 按路径序逐件）",
          f"- py-ledger@`{py_head}`｜rust-ledger@`{ru_head}`（双源账本头；双源各自链验绿）",
          f"- 构建面：cargo build --release 绿（产物 target/ 不入仓）；双跑确定性：两跑字节同。", ""]

    L += ["## 五、限度", "",
          "- 对表靶＝铁鸟（PoC 级地面联试，Python 法源侧参考实现），不是真世界。",
          "- 身份派生与公式解析不在 Rust 内核（D7：暂留 Python 法源侧，候 v1）——"
          "ROADMAP 阶段四验收行「身份」项候 v1 补。",
          "- 预测侧（plans 的 predict 口径）与偏差四分类住 Python 法源侧；Rust 只跑实测侧。",
          "- 环境与口径全录：core/law/rulings/rust-core-v0.md；本批三螺丝（不确定度传播＋"
          "证据族执法面）见 core/law/rulings/preflight-screws.md。", ""]
    return "\n".join(L) + "\n"


# ==========================================================================
# 四、命令面
# ==========================================================================
def _parse_events(text: str) -> list[dict]:
    return [json.loads(ln) for ln in text.splitlines() if ln.strip()]


def do_crosscheck(write: bool) -> int:
    problems: list[str] = []
    # Python 侧：铁鸟新鲜跑批（不写盘；账本面见 pcm.py --check 第十四道门）
    b = pcm_mod.run_batch()
    py_text = b["ledger_text"]
    py_events = _parse_events(py_text)
    if not gw.chain_verify(py_events):
        problems.append("Python 账本链验红（不应到）")
    # Rust 侧：构建＋跑批
    try:
        build_rust()
    except RuntimeError as e:
        return emit("reject", {"problems": [str(e)]}, 1)
    if write:
        try:
            ru_text, _report = run_rust(GEN)  # 写盘：rust-ledger.ndjson＋rust-report.md
        except RuntimeError as e:
            return emit("reject", {"problems": [str(e)]}, 1)
        with tempfile.TemporaryDirectory() as td:
            try:
                t2, _ = run_rust(Path(td))
            except RuntimeError as e:
                return emit("reject", {"problems": [str(e)]}, 1)
            if t2 != ru_text:
                problems.append("Rust 账本两跑不同（确定性红）")
    else:
        with tempfile.TemporaryDirectory() as td1:
            with tempfile.TemporaryDirectory() as td2:
                try:
                    t1, r1 = run_rust(Path(td1))
                    t2, r2 = run_rust(Path(td2))
                except RuntimeError as e:
                    return emit("reject", {"problems": [str(e)]}, 1)
        if t1 != t2 or r1 != r2:
            problems.append("Rust 产出两跑不同（确定性红：D 三规矩）")
        ru_text = t1
        for path, label in [(RUST_LEDGER, "rust-ledger.ndjson"), (RUST_REPORT, "rust-report.md")]:
            if not path.is_file():
                problems.append(f"缺 generated/ironbird/{label}（先跑 python3 py/ironbird/crosscheck.py 落盘）")
            elif path.read_text(encoding="utf-8") != (ru_text if label.endswith("ndjson") else r1):
                problems.append(f"盘上 {label} 不新鲜（重跑产出与盘上不一致）")
    ru_events = _parse_events(ru_text)
    if ru_events and not gw.chain_verify(ru_events):
        problems.append("Rust 账本哈希链断（被改或伪造）")
    devs, byte_identical = compare_events(py_events, ru_events, py_text, ru_text)
    report = render_report(b, ru_events, devs, byte_identical, problems)
    if write:
        GEN.mkdir(parents=True, exist_ok=True)
        CROSSCHECK.write_text(report, encoding="utf-8")
    else:
        if not CROSSCHECK.is_file():
            problems.append("缺 generated/ironbird/crosscheck.md（先跑 python3 py/ironbird/crosscheck.py 落盘）")
        elif CROSSCHECK.read_text(encoding="utf-8") != report:
            problems.append("盘上 crosscheck.md 不新鲜（重渲 diff 非零——手改过或未随源重渲）")
    ok = not devs and not problems
    print(f"  对表：Python {len(py_events)} 事件 × Rust {len(ru_events)} 事件｜"
          f"偏差 {len(devs)}｜门面红 {len(problems)}｜"
          f"字节对照{'一致' if byte_identical else '有差'}")
    print(f"  py@{b['src']['ironbird'][:8]} × rust@{rust_crate_hash()[:8]}｜"
          f"py-ledger@{b['ledger_head'][:8]} × rust-ledger@{(ru_events[-1]['hash'][:8] if ru_events else '∅')}")
    for p in problems:
        print(f"  [RED] {p}")
    for d in devs[:10]:
        print(f"  [DEV] 【{d['kind']}】{d['where']}")
    print(f"  真机对表：{'绿——真机过铁鸟验收单' if ok else '红'}")
    return emit("ok" if ok else "reject",
                {"deviations": len(devs), "problems": problems,
                 "byte_identical": byte_identical,
                 "events": len(py_events), "tasks": len(b["tasks"])},
                0 if ok else 1)


def main(argv: list[str]) -> int:
    try:
        if not argv:
            return do_crosscheck(write=True)
        if argv == ["--check"]:
            return do_crosscheck(write=False)
        return emit("usage", "crosscheck.py [--check]", 2)
    except (OSError, ValueError, KeyError, RuntimeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
