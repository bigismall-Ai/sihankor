#!/usr/bin/env python3
"""接门核验（gate-wiring）——法条↔门表接线覆盖面机核＋留红纪律（门「接门」）。

用法：
    python3 py/gate_wiring.py          # 门面：装载即验＋覆盖面机核＋留红码纪律（负例自证同跑）
    python3 py/gate_wiring.py --stats  # 读数（JSON 门面同款）
退出码：0＝绿；1＝有红／拒载；2＝用法错。

判据住 core/law/gate-wiring.toml（钉面／执法面／留红码闭集），代码只求值。
一条法条被门接住，须同时过三关——
  ①钉面在位：法条 ID 真身出现在该门「钉面」（门真跑的那份源码/考题面）里；
  ②执法面在位：该法条的执法点落在该门「执法面」（门真执行的那份代码）里；
  ③留红有码：接不上的法条 note 带闭集留红码（不消失、不硬绿）。
机核钉的形：登记册 tests[].ref 取「<钉面路径>::<见证说明>」——路径须在该门 pin 面内，
法条 ID 须真身在该文件里，执法点须落在该门 runs 面内；非此形＝叙述钉（未过机核，面上点名）。
"""
from __future__ import annotations

import copy
import json
import re
import sys
import tomllib
from pathlib import Path

# 引导（登记形·R129.1 第二步）：本件自己的目录进 sys.path（现布局＝py 面；目标布局＝本设备
# src 面），根与逻辑键一律经引导件取——**不数父目录、不猜布局**。
sys.path.insert(0, str(Path(__file__).resolve().parent))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
ROOT = boot.repo_root(Path(__file__))
LAW_PATH = ROOT / "core" / "law" / "gate-wiring.toml"
REGISTRY_PATH = ROOT / "core" / "law" / "enforcement-registry.toml"
sys.path.insert(0, str(ROOT / "py"))
import cli_registry as cr  # noqa: E402 三方共用同一读法（sih／gates／guide），防漂成两本账


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "gate-wiring", "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def gate_names() -> list[str]:
    """门名真身＝py/gates.py GATES 表（机械抽，与执法登记册同源）。"""
    import gates
    return [g for g, _, _ in gates.GATES]


def load_law(path: Path = LAW_PATH) -> tuple[dict, list[str]]:
    """装载即验（失败关闭）：段/键闭集＋钉面执法面形状。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return {}, [f"覆盖面册读不了（fail-closed）：{exc}"]
    schema = doc.get("schema") or {}
    if not isinstance(schema, dict) or not schema.get("version"):
        problems.append("缺 [schema] 段（版本指针）——判据面没了")
    red = doc.get("red") or {}
    codes = red.get("codes")
    if not isinstance(codes, list) or not codes or \
            not all(isinstance(c, str) and c.strip() for c in codes):
        problems.append("[red].codes 须是非空字符串数组（留红码闭集）")
    gates = doc.get("gate")
    if not isinstance(gates, list) or not gates:
        problems.append("覆盖面册无 [[gate]] 段（门↔钉面/执法面表缺位）")
        return doc, problems
    for i, g in enumerate(gates, start=1):
        tag = f"[[gate]] 第 {i} 条 {g.get('name', '?')}"
        if not isinstance(g, dict):
            problems.append(f"{tag} 不是表")
            continue
        extra = set(g) - {"name", "cli", "pin", "runs", "note"}
        if extra:
            problems.append(f"{tag} 多键 {sorted(extra)}（键闭集，防拼写走私）")
        if not (isinstance(g.get("name"), str) and g["name"].strip()):
            problems.append(f"{tag} 缺 name")
        if not (isinstance(g.get("cli"), str) and g["cli"].strip()):
            problems.append(f"{tag} 缺 cli")
        for key in ("pin", "runs"):
            val = g.get(key)
            if not isinstance(val, list) or not val or \
                    not all(isinstance(x, str) and x.strip() for x in val):
                problems.append(f"{tag} {key} 须是非空字符串数组")
    return doc, problems


def _under(path: str, roots: list[str]) -> bool:
    """path 是否落在 roots 面内（前缀目录条以 "/" 结尾，其余逐字相等）。"""
    for r in roots:
        if r.endswith("/"):
            if path.startswith(r):
                return True
        elif path == r:
            return True
    return False


def machine_nail_path(ref: str) -> str | None:
    """机核钉的路径件：ref 形如「<钉面路径>::<见证说明>」且路径真在盘。"""
    if not isinstance(ref, str) or "::" not in ref:
        return None
    path = ref.split("::", 1)[0].strip()
    if not path or path.startswith("/"):
        return None
    return path if (ROOT / path).is_file() else None


def coverage_problems(wiring: dict, registry: dict, gates: list[str],
                      cli_rows: list[dict], root: Path = ROOT) -> list[str]:
    """覆盖面机核（三关）：装载即验＋钉面在位＋执法面在位＋留红码纪律。"""
    problems: list[str] = []
    sections = {g.get("name"): g for g in (wiring.get("gate") or []) if isinstance(g, dict)}
    by_cli = {r["name"]: r for r in cli_rows}

    # ①门表自身：门名真身在册＋cli 真身在册＋钉面件在盘＋cli 本体落在执法面内
    for name, sec in sections.items():
        if name not in gates:
            problems.append(f"覆盖面册门 {name!r} 不在 GATES 门名（真身住 py/gates.py）")
        cli = sec.get("cli")
        if cli not in by_cli:
            problems.append(f"覆盖面册门 {name!r} 的 cli {cli!r} 不在 CLI 注册表")
            continue
        cli_path = by_cli[cli].get("path")
        if not _under(str(cli_path), list(sec.get("runs") or [])):
            problems.append(f"覆盖面册门 {name!r}：cli 本体 {cli_path} 不在该门执法面 runs 内"
                            f"（门跑的不是它自己＝接线话虚）")
        for p in sec.get("pin") or []:
            if not (root / p).is_file():
                problems.append(f"覆盖面册门 {name!r}：钉面件不在盘 {p}")

    red_codes = set((wiring.get("red") or {}).get("codes") or [])

    for row in registry.get("entry") or []:
        if not isinstance(row, dict):
            continue
        fid = row.get("fact_id", "?")
        status = row.get("status")
        nails = [t for t in (row.get("tests") or []) if isinstance(t, dict)]

        # ③留红纪律：断链行必带闭集留红码（不消失、不硬绿）
        if status == "broken":
            note = str(row.get("note") or "")
            codes = re.findall(r"留红码=([A-Za-z0-9_-]+)", note)
            if not codes:
                problems.append(f"{fid} 断链行缺留红码（note 必带「留红码=<码>」——"
                                f"接不上的诚实态不许悄悄消失）")
            for code in codes:
                if code not in red_codes:
                    problems.append(f"{fid} 留红码越闭集：{code!r} ∉ {sorted(red_codes)}")
            continue

        if status != "enforced":
            continue

        # ①机核钉：ref 形如「<钉面路径>::<说明>」者逐项对表
        machine = [t for t in nails if machine_nail_path(t.get("ref", ""))]
        for t in machine:
            path = machine_nail_path(t.get("ref", "")) or ""
            gname = t.get("runned_by")
            sec = sections.get(gname)
            if sec is None:
                problems.append(f"{fid} 机核钉指向门 {gname!r}：覆盖面册无该门段"
                                f"（接门必先在本册立面）")
                continue
            if not _under(path, list(sec.get("pin") or [])):
                problems.append(f"{fid} 机核钉 {path} 不在门 {gname!r} 的钉面 pin 内"
                                f"（门跑的时候没在跑它）")
                continue
            try:
                text = (root / path).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                problems.append(f"{fid} 钉面件读不了：{path}")
                continue
            if not re.search(rf"(?<![A-Za-z0-9-]){re.escape(fid)}(?![0-9])", text):
                problems.append(f"{fid} 法 ID 不在钉面件 {path} 里（门跑时没在跑该条）")
            for ref in row.get("enforcers") or []:
                if not isinstance(ref, str) or ref.startswith("plate:"):
                    continue
                epath = str(ref).rpartition(":")[0] or str(ref)
                if not _under(epath, list(sec.get("runs") or [])):
                    problems.append(f"{fid} 执法点 {epath} 不在门 {gname!r} 的执法面 runs 内"
                                    f"（门跑的不是它）")

        # 本批接门的行必过机核（watchers 带新门名者＝接门批接线）
        watchers = set(row.get("watchers") or [])
        if watchers & {"真机运行时", "接门"} and not machine:
            problems.append(f"{fid} watchers 挂着接门新门但无机核钉（ref 须取"
                            f"「<钉面路径>::<见证说明>」形——叙述钉不算接门）")
    return problems


def selftest(wiring: dict, registry: dict, gates: list[str],
             cli_rows: list[dict]) -> list[str]:
    """负例自证（内存坏料，不落盘）：四型坏样本，逐型必被抓到（闸可杀不是自证）。"""
    problems: list[str] = []
    rows = registry.get("entry") or []
    wired = [r for r in rows if isinstance(r, dict) and r.get("status") == "enforced"
             and any(machine_nail_path(t.get("ref", "")) for t in (r.get("tests") or [])
                     if isinstance(t, dict))]
    if not wired:
        return ["负例无法构造：登记册无机核钉行"]

    def probe(mutate_reg=None, mutate_wiring=None) -> list[str]:
        reg = copy.deepcopy(registry)
        wir = copy.deepcopy(wiring)
        if mutate_reg:
            mutate_reg(reg)
        if mutate_wiring:
            mutate_wiring(wir)
        return coverage_problems(wir, reg, gates, cli_rows)

    base = probe()
    if base:
        problems.append(f"负例无法构造：基线覆盖面本应无红，却有 {base[:2]}")

    # 型一：机核钉指向钉面外的文件 → 必红
    def m1(reg):
        reg["entry"] = [r for r in reg["entry"] if r is not wired[0]]
        tgt = [r for r in reg["entry"] if r.get("status") == "enforced"
               and any(machine_nail_path(t.get("ref", "")) for t in (r.get("tests") or [])
                       if isinstance(t, dict))]
        if tgt:
            tgt[0]["tests"][0]["ref"] = "core/law/agents-template.toml::假钉面"
    if not probe(mutate_reg=m1):
        problems.append("负例型一未抓到：钉面外的机核钉不红")

    # 型二：法 ID 不在钉面件里（换一条盘上没有的 ID）→ 必红
    def m2(reg):
        reg["entry"] = [r for r in reg["entry"] if r is not wired[0]]
        tgt = [r for r in reg["entry"] if r.get("status") == "enforced"
               and any(machine_nail_path(t.get("ref", "")) for t in (r.get("tests") or [])
                       if isinstance(t, dict))]
        if tgt:
            tgt[0]["fact_id"] = "ZZZ-99"
            tgt[0]["tests"][0]["ref"] = tgt[0]["tests"][0]["ref"].split("::")[0] + "::假见证"
    if not probe(mutate_reg=m2):
        problems.append("负例型二未抓到：法 ID 不在钉面件里不红")

    # 型三：执法点落在该门执法面之外 → 必红
    def m3(reg):
        reg["entry"] = [r for r in reg["entry"] if r is not wired[0]]
        tgt = [r for r in reg["entry"] if r.get("status") == "enforced"
               and any(machine_nail_path(t.get("ref", "")) for t in (r.get("tests") or [])
                       if isinstance(t, dict))]
        if tgt:
            tgt[0]["enforcers"] = ["py/guide.py:render_agents"]
    if not probe(mutate_reg=m3):
        problems.append("负例型三未抓到：执法点落在执法面外不红")

    # 型四：断链行留红码越闭集 → 必红
    def m4(reg):
        for r in reg["entry"]:
            if isinstance(r, dict) and r.get("status") == "broken":
                r["note"] = str(r.get("note") or "") + " 留红码=not-a-code"
                break
    if not probe(mutate_reg=m4):
        problems.append("负例型四未抓到：留红码越闭集不红")
    return problems


def main(argv: list[str]) -> int:
    if argv not in ([], ["--stats"]):
        return emit("usage", "gate_wiring.py [--stats]", 2)

    wiring, law_problems = load_law()
    if law_problems:
        for p in law_problems:
            print(f"    - {p}")
        return emit("reject", {"gate_wiring": law_problems}, 1)

    try:
        registry = tomllib.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return emit("reject", {"registry": f"登记册读不了（fail-closed）：{exc}"}, 1)

    cli_rows, cli_problems = cr.load()
    if cli_problems:
        return emit("reject", {"registry": cli_problems}, 1)
    gates = gate_names()

    problems = coverage_problems(wiring, registry, gates, cli_rows)
    problems += selftest(wiring, registry, gates, cli_rows)

    entries = registry.get("entry") or []
    machine = [r for r in entries if isinstance(r, dict)
               and any(machine_nail_path(t.get("ref", ""))
                       for t in (r.get("tests") or []) if isinstance(t, dict))]
    red_coded = [r for r in entries if isinstance(r, dict) and r.get("status") == "broken"
                 and re.search(r"留红码=", str(r.get("note") or ""))]
    stats = {"entries": len(entries), "machine_nails": len(machine),
             "red_coded": len(red_coded),
             "gates_declared": len(wiring.get("gate") or [])}
    if problems:
        for p in problems:
            print(f"    - {p}")
        return emit("reject", {"problems": problems, "stats": stats}, 1)
    print(f"接门核验绿：覆盖面机核 {len(machine)} 条机核钉／留红码 {len(red_coded)} 行／"
          f"门表 {len(wiring.get('gate') or [])} 道；负例四型自证可杀。")
    return emit("ok", stats, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
