#!/usr/bin/env python3
"""真机运行时（runtime-tests）——runtime 侧考题真跑（门「真机运行时」）。

用法：
    python3 py/runtime_tests.py          # 门面：照覆盖面册钉面逐件真跑（每件独立进程）
    python3 py/runtime_tests.py --stats  # 读数（钉面清单，不跑）
退出码：0＝全绿；1＝有红；2＝用法错。

判据住 core/law/gate-wiring.toml（[[gate]] name="真机运行时" 的 pin 面＝钉面清单），
代码只求值：一件钉面＝一件 runtime 考题件，门跑的时候就在跑它。
每件独立进程跑（跨件状态不串：runtime 考题多有全局态打桩，串跑会互相污染）。
跑法与 runtime/tests 既有约定同款：cwd=runtime，PYTHONPATH 指向仓根。
测试解释器需 zstd 后端：第三方 zstandard 或 Python 3.14 标准库 compression.zstd
（无后端时 blobstore／memory 钉面红＝环境红，门 JSON detail 的 python／zstd 两格供分辨）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAW_PATH = ROOT / "core" / "law" / "gate-wiring.toml"
REGISTRY_PATH = ROOT / "core" / "law" / "enforcement-registry.toml"
CLI_NAME = "runtime-tests"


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
            if not (ROOT / p).is_file():
                problems.append(f"钉面件不在盘：{p}")
        return [str(p) for p in pin], problems
    return [], [f"覆盖面册无 cli={CLI_NAME} 的门段（本门判据缺位）"]


def run_one(rel: str) -> tuple[bool, str]:
    """一件钉面＝一个独立进程的真跑（cwd=runtime，PYTHONPATH=仓根，PATH 钉门解释器）。"""
    name = Path(rel).name
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    # 子测试里可能有裸 `python3`（如 test_health 的确认命令跑 py/lesion.py）：PATH
    # 首段钉成门自己的解释器目录，别让外部 shell 的 python3（可能是 3.9，无 tomllib）漂进来。
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", name],
        cwd=str(ROOT / "runtime"), env=env, capture_output=True, text=True, timeout=600)
    tail = [ln for ln in (proc.stdout + proc.stderr).strip().splitlines() if ln.strip()]
    return proc.returncode == 0, (tail[-1][:160] if tail else "")


def env_readings() -> dict:
    """门 JSON 的环境两格：解释器版本＋zstd 后端在不在。

    子进程统一用 sys.executable 起，同一门换解释器跑读数不同：门读数必须
    能分辨「代码红」还是「环境红」（无 zstd 后端时 blobstore／memory 钉面红）。
    blobstore 导入失败（路径不通／库坏）＝zstd false，门本身不因此崩。
    """
    out = {"python": sys.version.split()[0], "zstd": False}
    runtime_dir = str(ROOT / "runtime")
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

    钉面 relpath 是仓根形 `runtime/tests/…`（照 gate-wiring 钉面口径），红名单
    条目是 runtime 形 `tests/…`（照 load_known_reds 验盘口径）——文件粒度点名
    前先归一，否则两形永不相交、钉面红一律误报「新增红」
    （ACCEPT-B61-FINAL 项8 实锤：batch82 在册红被报新增红）。
    """
    return rel[len("runtime/"):] if rel.startswith("runtime/") else rel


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
        if not (ROOT / "runtime" / rel).is_file():
            problems.append(f"红名单条目腐烂（考题件不在盘）：{test}")
            continue
        known[test] = dict(row)
    return known, problems


def main(argv: list[str]) -> int:
    known_path = ""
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
    if argv not in ([], ["--stats"]):
        print(json.dumps({"tool": "runtime-tests", "status": "usage",
                          "detail": "runtime_tests.py [--stats] "
                                    "[--known-reds py/known-reds.toml]",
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
