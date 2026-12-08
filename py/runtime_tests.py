#!/usr/bin/env python3
"""真机运行时（runtime-tests）——runtime 侧考题真跑（门「真机运行时」）。

用法：
    runtime-tests          # 门面：照覆盖面册钉面逐件真跑（每件独立进程）
    runtime-tests --stats  # 读数（钉面清单，不跑）
    runtime-tests --gate-delta <行1> <行2>   # 门禁台账任意两行现算
退出码：0＝全绿；1＝有红；2＝用法错。

门禁台账现算模式（--gate-delta，行1＝上版／行2＝本次）：
    逐门算三清单——Δ_hurt（上版能过这次改坏）／Δ_gap（两版都不行）／已愈（上版红本次绿）。
    行选择器＝台账行号（1 起）或 commit 前缀。纯报告：只读台账，不改任何状态。
    手册（py/known-reds.toml）与现算的优先级注记住手册件注释面：
    现算为主（台账里有的红一律现算点名），手册只补账外红（环境类、台账里没有的）。
    现算连续 N 批覆盖同名红 → 该手册条目列「可删候选」（N 住册，不写死在代码里）。

判据住法源侧门接线册（键 core_law／gate-wiring.toml）（[[gate]] name="真机运行时" 的 pin 面＝钉面清单），
代码只求值：一件钉面＝一件 runtime 考题件，门跑的时候就在跑它。
每件独立进程跑（跨件状态不串：runtime 考题多有全局态打桩，串跑会互相污染）。
跑法与测试面既有约定同款：cwd＝运行时树（键 tests 的父级），PYTHONPATH 指向仓根。
测试解释器需 zstd 后端：第三方 zstandard 或 Python 3.14 标准库 compression.zstd
（无后端时 blobstore／memory 钉面红＝环境红，门 JSON detail 的 python／zstd 两格供分辨）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path, PurePosixPath

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（法源登记串按键解析）
RUNTIME_CODE = PATHS.get("runtime_sihruntime").parent  # 包所在目录＝导入位（按归属推）
LAW_PATH = PATHS.join("core_law", "gate-wiring.toml")
REGISTRY_PATH = PATHS.join("core_law", "enforcement-registry.toml")
POLICY_PATH = PATHS.join("core_law", "taskbook-policy.toml")
CLI_NAME = "runtime-tests"


def ledger_path() -> Path:
    """门禁台账路径（判据住法源侧政策件 [close].ledger_path，不写死）。"""
    try:
        doc = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
        rel = str((doc.get("close") or {}).get("ledger_path") or "").strip()
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        rel = ""
    return PATHS.path("gate_ledger") if not rel else PATHS.resolve_declared(rel)


def load_ledger_rows(path: Path) -> list[dict]:
    """读台账行（只读；坏行跳过不猜——行序即批次序）。"""
    rows: list[dict] = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return rows
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            rows.append(data)
    return rows


def select_row(rows: list[dict], selector: str) -> int:
    """行选择器＝行号（1 起）或 commit 前缀；命中多行即拒（不猜）。"""
    sel = str(selector).strip()
    if sel.isdigit():
        idx = int(sel) - 1
        if 0 <= idx < len(rows):
            return idx
        raise ValueError(f"台账行号越界：{sel}（台账共 {len(rows)} 行）")
    hits = [i for i, r in enumerate(rows) if str(r.get("commit", "")).startswith(sel)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(f"台账里没有匹配 {sel} 的行")
    raise ValueError(f"匹配 {sel} 的行有多条（{len(hits)} 条）——请给更长的 commit 前缀或行号")


def red_set(row: dict) -> set[str]:
    """一行台账里的红门名（状态非 ok 即红）。"""
    gates = row.get("gates")
    if not isinstance(gates, dict):
        return set()
    return {str(k) for k, v in gates.items() if v != "ok"}


def gate_delta(rows: list[dict], i1: int, i2: int) -> dict:
    """逐门差分三清单（零参数：无锚定假设、不看手册、不看法面——纯台账两行相减）。

    Δ_hurt＝上版能过这次改坏（行1 绿、行2 红）；Δ_gap＝两版都不行；
    已愈＝上版红本次绿。
    """
    r1 = red_set(rows[i1])
    r2 = red_set(rows[i2])
    return {"hurt": sorted(r2 - r1), "gap": sorted(r1 & r2), "healed": sorted(r1 - r2)}


def retire_candidates(rows: list[dict], i2: int, known: dict[str, dict],
                      n_batches: int) -> list[str]:
    """手册可删候选：现算连续 N 批覆盖同名红 → 手册条目即可删（人删，工具只点名）。

    「覆盖」＝该红在连续 N 批的两两相邻批里都在册（即持续在册红）。
    """
    out: list[str] = []
    if n_batches < 1 or i2 < n_batches:
        return out
    for name in sorted(known):
        if not name.startswith("gate:"):
            continue
        gate = name[len("gate:"):]
        covered = True
        for k in range(i2 - n_batches, i2 + 1):
            if gate not in red_set(rows[k]):
                covered = False
                break
        if covered:
            out.append(gate)
    return out


def load_pin(path: Path = LAW_PATH) -> tuple[list[str], list[str]]:
    """装载覆盖面册取本门钉面（失败关闭）：段缺／名单缺／件不在盘即红。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return [], [f"覆盖面册读不了（fail-closed）：{exc}"]
    for g in doc.get("gate") or []:
        if not isinstance(g, dict) or g.get("cli") != CLI_NAME:
            continue
        pin = g.get("pin")
        if not isinstance(pin, list) or not pin:
            return [], [f"覆盖面册门 {g.get('name')!r} 缺 pin（钉面清单空＝门跑不了任何东西）"]
        for p in pin:
            if not PATHS.resolve_declared(p).is_file():
                problems.append(f"钉面件不在盘：{p}")
        return [str(p) for p in pin], problems
    return [], [f"覆盖面册无 cli={CLI_NAME} 的门段（本门判据缺位）"]


def run_one(rel: str) -> tuple[bool, str]:
    """一件钉面＝一个独立进程的真跑（cwd=runtime，PYTHONPATH=仓根，PATH 钉门解释器）。"""
    name = Path(rel).name
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    # 子测试里可能有裸 `python3`（如 test_health 的确认命令跑登记命令 lesion）：PATH
    # 首段钉成门自己的解释器目录，别让外部 shell 的 python3（可能是 3.9，无 tomllib）漂进来。
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", name],
        cwd=str(RUNTIME_CODE), env=env, capture_output=True, text=True, timeout=600)
    tail = [ln for ln in (proc.stdout + proc.stderr).strip().splitlines() if ln.strip()]
    return proc.returncode == 0, (tail[-1][:160] if tail else "")


def env_readings() -> dict:
    """门 JSON 的环境两格：解释器版本＋zstd 后端在不在。

    子进程统一用 sys.executable 起，同一门换解释器跑读数不同：门读数必须
    能分辨「代码红」还是「环境红」（无 zstd 后端时 blobstore／memory 钉面红）。
    blobstore 导入失败（路径不通／库坏）＝zstd false，门本身不因此崩。
    """
    out = {"python": sys.version.split()[0], "zstd": False}
    runtime_dir = str(RUNTIME_CODE)
    inserted = runtime_dir not in sys.path
    if inserted:
        sys.path.insert(0, runtime_dir)
    try:
        from sihruntime import blobstore
        out["zstd"] = bool(blobstore.zstd_available())
    except Exception:
        pass
    finally:
        if inserted:
            try:
                sys.path.remove(runtime_dir)
            except ValueError:
                pass
    return out


def witnessed(rel: str) -> list[str]:
    """一件钉面见证哪些法条（读登记册机核钉面——门读数里带法条 ID＝这条真被执行）。"""
    try:
        doc = tomllib.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    out: list[str] = []
    for row in doc.get("entry") or []:
        if not isinstance(row, dict) or row.get("status") != "enforced":
            continue
        for t in row.get("tests") or []:
            if not isinstance(t, dict):
                continue
            ref = str(t.get("ref") or "")
            if ref.startswith(rel + "::"):
                out.append(str(row.get("fact_id")))
                break
    return sorted(out)


def _canon(rel: str) -> str:
    """钉面形与册条形归一到册条形（批61 归并 F1 修）。

    钉面 relpath 是仓根形（运行时树前缀＋tests/…；照门接线册钉面口径），红名单
    条目是运行时树形 `tests/…`（照 load_known_reds 验盘口径）——文件粒度点名
    前先归一，否则两形永不相交、钉面红一律误报「新增红」
    （ACCEPT-B61-FINAL 项8 实锤：batch82 在册红被报新增红）。

    归一口径（更正二）：先把仓根相对串经键解析成件，再相对 `tests` 键取余段
    （两种布局都成立；不按现行目录剥前缀）。
    """
    try:
        return PATHS.resolve_declared(rel).relative_to(PATHS.get("tests")).as_posix()
    except (pathreg.PathregError, ValueError, OSError):
        return rel


def load_known_reds(path: Path) -> tuple[dict[str, dict], list[str]]:
    """已知红名单装载（批61 件7；判据住数据件 py/known-reds.toml）。

    门级条目（gate:前缀）留档不验盘；家族条目验考题件在盘（查无此件＝条目
    腐烂，点名器拒载 fail-closed）。
    """
    import tomllib
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, [f"红名单读不了（fail-closed）：{path}：{exc}"]
    if not isinstance(doc.get("registry"), dict):
        return {}, [f"红名单缺 [registry] 段（fail-closed）：{path}"]
    known: dict[str, dict] = {}
    for row in doc.get("red") or []:
        test = str((row or {}).get("test") or "").strip()
        if not test:
            problems.append(f"红名单条目缺 test：{row!r}")
            continue
        if test.startswith("gate:"):
            known[test] = dict(row)
            continue
        rel = test.split("::", 1)[0]
        if not (RUNTIME_CODE / rel).is_file():
            problems.append(f"红名单条目腐烂（考题件不在盘）：{test}")
            continue
        known[test] = dict(row)
    return known, problems


def known_reds_registry(path: Path) -> dict:
    """读手册件的 [registry] 段（N＝手册退役批数住册，不写死在代码里）。"""
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        return {}
    reg = doc.get("registry")
    return dict(reg) if isinstance(reg, dict) else {}


def gate_delta_mode(sel1: str, sel2: str, known_path: str,
                    ledger_override: str = "") -> int:
    """门禁台账现算模式（纯报告：不跑考题、不改任何状态）。

    三清单逐门对表：Δ_hurt（上版能过这次改坏）／Δ_gap（两版都不行）／已愈。
    带手册时另给「手册可删候选」（现算连续 N 批覆盖同名红；N 住册）。
    """
    path = Path(ledger_override) if ledger_override else ledger_path()
    rows = load_ledger_rows(path)
    if not rows:
        print(json.dumps({"tool": "runtime-tests", "status": "reject",
                          "detail": {"gate_delta": f"台账读不到行（{path}）"},
                          "forms_pending": []}, ensure_ascii=False))
        return 1
    try:
        i1 = select_row(rows, sel1)
        i2 = select_row(rows, sel2)
    except ValueError as exc:
        print(json.dumps({"tool": "runtime-tests", "status": "usage",
                          "detail": {"gate_delta": str(exc)},
                          "forms_pending": []}, ensure_ascii=False))
        return 2
    d = gate_delta(rows, i1, i2)
    print(f"  台账行1（{sel1}→#{i1 + 1}）commit={str(rows[i1].get('commit', ''))[:8]} "
          f"红 {len(red_set(rows[i1]))} 道；"
          f"行2（{sel2}→#{i2 + 1}）commit={str(rows[i2].get('commit', ''))[:8]} "
          f"红 {len(red_set(rows[i2]))} 道")
    print(f"  Δ_hurt（上版能过这次改坏）{len(d['hurt'])} 道：{'、'.join(d['hurt']) or '无'}")
    print(f"  Δ_gap（两版都不行）{len(d['gap'])} 道：{'、'.join(d['gap']) or '无'}")
    print(f"  已愈（上版红本次绿）{len(d['healed'])} 道：{'、'.join(d['healed']) or '无'}")
    detail: dict = {"row1": i1 + 1, "row2": i2 + 1,
                    "commit1": str(rows[i1].get("commit", ""))[:8],
                    "commit2": str(rows[i2].get("commit", ""))[:8],
                    "hurt": d["hurt"], "gap": d["gap"], "healed": d["healed"]}
    if known_path:
        known, problems = load_known_reds(Path(known_path))
        if problems:
            print(json.dumps({"tool": "runtime-tests", "status": "reject",
                              "detail": {"known_reds": problems},
                              "forms_pending": []}, ensure_ascii=False))
            return 1
        reg = known_reds_registry(Path(known_path))
        try:
            n_batches = int(reg.get("retire_after_batches", 0))
        except (TypeError, ValueError):
            n_batches = 0
        if n_batches < 1:
            print("  手册退役批数：册里没写 retire_after_batches（fail-closed——不猜）")
            detail["retire_candidates"] = []
        else:
            cands = retire_candidates(rows, i2, known, n_batches)
            detail["retire_candidates"] = cands
            detail["retire_after_batches"] = n_batches
            print(f"  手册可删候选（现算连续 {n_batches} 批覆盖同名红）："
                  f"{'、'.join(cands) or '无'}")
        outside = [n[len("gate:"):] for n in sorted(known) if n.startswith("gate:")
                   and n[len("gate:"):] not in red_set(rows[i2])]
        detail["manual_offledger"] = outside
        print(f"  手册账外红（台账里没有、手册在册——环境类）：{'、'.join(outside) or '无'}")
    print(json.dumps({"tool": "runtime-tests", "status": "ok",
                      "detail": {"gate_delta": detail}, "forms_pending": []},
                     ensure_ascii=False))
    return 0


def main(argv: list[str]) -> int:
    known_path = ""
    ledger_override = ""
    if "--ledger" in argv:
        i = argv.index("--ledger")
        try:
            ledger_override = argv[i + 1]
        except IndexError:
            print(json.dumps({"tool": "runtime-tests", "status": "usage",
                              "detail": "--ledger 需要文件路径",
                              "forms_pending": []}, ensure_ascii=False))
            return 2
        argv = argv[:i] + argv[i + 2:]
    if "--known-reds" in argv:
        i = argv.index("--known-reds")
        try:
            known_path = argv[i + 1]
        except IndexError:
            print(json.dumps({"tool": "runtime-tests", "status": "usage",
                              "detail": "--known-reds 需要文件路径",
                              "forms_pending": []}, ensure_ascii=False))
            return 2
        argv = argv[:i] + argv[i + 2:]
    if "--gate-delta" in argv:
        i = argv.index("--gate-delta")
        try:
            sel1, sel2 = argv[i + 1], argv[i + 2]
        except IndexError:
            print(json.dumps({"tool": "runtime-tests", "status": "usage",
                              "detail": "--gate-delta 需要两个行选择器（行号或 commit 前缀）",
                              "forms_pending": []}, ensure_ascii=False))
            return 2
        return gate_delta_mode(sel1, sel2, known_path, ledger_override)
    if argv not in ([], ["--stats"]):
        print(json.dumps({"tool": "runtime-tests", "status": "usage",
                          "detail": "runtime_tests.py [--stats] "
                                    "[--known-reds py/known-reds.toml] "
                                    "[--gate-delta <行1> <行2>] [--ledger <件>]",
                          "forms_pending": []}, ensure_ascii=False))
        return 2

    pin, problems = load_pin()
    if problems:
        for p in problems:
            print(f"    - {p}")
        print(json.dumps({"tool": "runtime-tests", "status": "reject",
                          "detail": {"gate_wiring": problems}, "forms_pending": []},
                         ensure_ascii=False))
        return 1

    if argv == ["--stats"]:
        print(json.dumps({"tool": "runtime-tests", "status": "ok",
                          "detail": {"pin": pin, "count": len(pin)},
                          "forms_pending": []}, ensure_ascii=False))
        return 0

    known, known_problems = ({}, [])
    if known_path:
        known, known_problems = load_known_reds(Path(known_path))
        if known_problems:
            for p in known_problems:
                print(f"    - {p}")
            print(json.dumps({"tool": "runtime-tests", "status": "reject",
                              "detail": {"known_reds": known_problems},
                              "forms_pending": []}, ensure_ascii=False))
            return 1

    failed: list[str] = []
    new_red: list[str] = []
    known_files = {_canon(name.split("::", 1)[0]) for name in known
                   if not name.startswith("gate:")}
    for rel in pin:
        ok, tail = run_one(rel)
        ids = witnessed(rel)
        tag = f"  ← 见证 {'、'.join(ids)}" if ids else ""
        print(f"  [{'PASS' if ok else 'FAIL'}] {rel}{tag}" + (f"  ← {tail}" if not ok else ""))
        if not ok:
            failed.append(rel)
    if known_path and failed:
        # 批61 件7：机械点名「已知红 vs 新增红」——本表是点名器不是赦免器
        #（退出码语义不变：有失败仍 1）。钉面是文件粒度；文件下任一条目在册
        # ＝已知红，全文件无在册条目＝新增红（点名逐件，人再钻文件看用例）。
        for item in failed:
            norm = _canon(item)
            if norm in known_files:
                hits = sorted(n for n in known if _canon(n.split("::", 1)[0]) == norm)
                print(f"    = 已知红（在册：{'；'.join(h[:64] for h in hits[:2])}…）"
                      f"{item}")
            else:
                new_red.append(item)
                print(f"    ! 新增红（不在册）：{item}")
    print(f"  {len(pin)} 件钉面：{len(pin) - len(failed)}/{len(pin)} 绿"
          + (f"（失败 {len(failed)}＝已知 {len(failed) - len(new_red)}／新增 {len(new_red)}）"
             if known_path and failed else ""))
    print(json.dumps({"tool": "runtime-tests",
                      "status": "ok" if not failed else "reject",
                      "detail": {"pin": len(pin), "failed": failed,
                                 **env_readings(),
                                 **({"known_reds_new": new_red}
                                    if known_path else {})},
                      "forms_pending": []}, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
