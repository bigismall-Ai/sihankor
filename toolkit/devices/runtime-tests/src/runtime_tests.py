#!/usr/bin/env python3
"""真机运行时（runtime-tests）——runtime 侧考题真跑（门「真机运行时」）。

用法：
    runtime-tests          # 门面：照覆盖面册钉面逐件真跑（每件独立进程）
    runtime-tests --stats  # 读数（钉面清单，不跑）
    runtime-tests --gate-delta <行1> <行2>   # 门禁台账任意两行现算
    runtime-tests --gen-manifest [清单件]    # 从归属表生成显式文件清单（无通配）
    runtime-tests --run-manifest <清单件>    # 照清单逐件一进程，输出「测试全名→结果」
退出码：0＝全绿；1＝有红；2＝用法错。

门禁台账现算模式（--gate-delta，行1＝上版／行2＝本次）：
    逐门算三清单——Δ_hurt（上版能过这次改坏）／Δ_gap（两版都不行）／已愈（上版红本次绿）。
    行选择器＝台账行号（1 起）或 commit 前缀。纯报告：只读台账，不改任何状态。
    手册（known-reds.toml）与现算的优先级注记住手册件注释面：
    现算为主（台账里有的红一律现算点名），手册只补账外红（环境类、台账里没有的）。
    现算连续 N 批覆盖同名红 → 该手册条目列「可删候选」（N 住册，不写死在代码里）。

判据住法源侧门接线册（键 core_law／gate-wiring.toml）（[[gate]] name="真机运行时" 的 pin 面＝钉面清单），
代码只求值：一件钉面＝一件 runtime 考题件，门跑的时候就在跑它。
每件独立进程跑（跨件状态不串：runtime 考题多有全局态打桩，串跑会互相污染）。
跑法与测试面既有约定同款：cwd＝运行时树（按归属：键 engine_runtime 的现行位），
PYTHONPATH 指向仓根＋共享库导入面＋清单行 import_keys 指到的目录。
测试解释器需 zstd 后端：第三方 zstandard 或 Python 3.14 标准库 compression.zstd
（无后端时 blobstore／memory 钉面红＝环境红，门 JSON detail 的 python／zstd 两格供分辨）。
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from boot import import_surface_dirs, repo_root, paths as _paths  # noqa: E402 唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)  # 构造时把共享库 pathreg 放入导入面
import pathreg  # noqa: E402  共享解析库（失败关闭异常类型）
LAW_PATH = PATHS.join("core_law", "gate-wiring.toml")
REGISTRY_PATH = PATHS.join("core_law", "enforcement-registry.toml")
POLICY_PATH = PATHS.join("core_law", "taskbook-policy.toml")
CLI_NAME = "runtime-tests"

# 归属表与清单件：归属表是 runtime-tests 设备的**配置位**数据（非判据法源、非生成物），
# 随设备落 toolkit/devices/runtime-tests/config/（R76.1 新件落 toolkit/；设备目录仅落配置位、
# 未建卡/铭牌/点名册登记，属后续批次）。读取位置按键给：键 ``runtime_tests_config``
# （键已在册；缺省走键，--owner-table 显式路径仍可覆盖——离线对表用）。
OWNER_TABLE_KEY = "runtime_tests_config"
OWNER_TABLE_NAME = "ownership.csv"
MANIFEST = PATHS.join("generated", "test-manifest.json")
MANIFEST_SCHEMA = "sihankor-test-manifest@1"


def owner_table_path() -> Path:
    """归属表位置：设备配置位键＋件名（不拼布局字面）。"""
    return PATHS.join(OWNER_TABLE_KEY, OWNER_TABLE_NAME)

# 测试进程导入环境的固定通道目录（更正六①）：
#   仓根＋py 面（toolkit_devices 键）：boot 单锚与共享引导所在；
#   desk／pathreg／root 的导入位**按键取**（desk_src／pathreg_src／root_src），
#   逐件由归属表 import_keys 给——不许按兄弟推（不再有 _SHARED_ROOT / "desk" / "src"）。
#   （这三个键名由归属表逐行给出，本件不另存常量——常量在册即两份事实。）


def _runtime_tree() -> Path:
    """runtime 树＝键 ``engine_runtime`` 的现行位（按键取，不按相邻推目录）。

    该键本批解封、**仅限取位**（导入位／cwd 锚）：runtime 作用域未代裁，
    本键不许当搬迁依据——搬 runtime 下的件仍以 path-map 逐行为准。
    """
    return PATHS.get("engine_runtime")


def _test_import_path(import_keys: list[str], start_dir: Path | None = None) -> str:
    """测试进程 PYTHONPATH：仓根＋**导入面目录集**＋固定通道＋按键补目录。

    导入面目录集＝装配面（按登记面取）装好的那些目录——设备 ``src/`` 目录与共享夹具
    的家都在里面（R114.2／R125.3）；**不逐键拼、不写死键名**。现布局下它＝``py/``，
    与改前逐字节相同。

    ``start_dir``＝本次 discover 的起点目录（测试件自己的目录；不给＝不做下面这一步）。
    给了才按两个键位补目录（位置一律按键取，B-05 第一段）：

      * ``tests``——测试件自己所在的目录（现布局＝runtime/tests）；
      * ``runtime_tests_fixtures``——跑测器设备自有的测试目录（测试辅助件的家：
        ``_control_env``／``_face``／``_mutation_kit``／``_tb_cli`` 等按搬家表搬去
        那里后，测试件靠**同目录裸导入**找它们；不喂＝搬后 50 余件报
        ``No module named '_control_env'``）。

    **两条不加**（保住现布局子进程 PYTHONPATH 逐字节不变，R129.1／R134.1）：
      ① 不在盘上的不加（现布局夹具目录还没搬、不存在）；
      ② 就是本次 discover 起点目录的不加（unittest discover 本就把起点目录放进
         子进程搜索路径——再加一遍是重复，且会把现布局读数字节改样）。
    """
    parts = [str(ROOT), *import_surface_dirs(ROOT), str(_runtime_tree())]
    if start_dir is not None:
        start = Path(start_dir).resolve()
        for key in ("tests", "runtime_tests_fixtures"):
            try:
                extra = PATHS.path(key)
            except Exception:  # noqa: BLE001  键不在册／blocked ⇒ 这条不补，不猜位置
                continue
            if not extra.is_dir() or extra.resolve() == start:
                continue
            parts.append(str(extra))
    for key in import_keys:
        parts.append(str(PATHS.get(key)))
    return os.pathsep.join(parts)


def _known_red_file(rel_in_runtime: str) -> Path:
    """红名单条目的件路径：``tests/…`` 形经 ``tests`` 键组合（目标布局同样对）。"""
    head, _, tail = rel_in_runtime.partition("/")
    if head == "tests" and tail:
        return PATHS.join("tests", *tail.split("/"))
    return PATHS.get("tests") / rel_in_runtime


def ledger_path() -> Path:
    """门禁台账路径（判据住法源侧政策件 [close].ledger_path，不写死）。

    注册表登记的是仓根相对串：按 ``PATHS.resolve_declared`` 归到键解析（路 A 更正 API）。
    """
    try:
        doc = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
        rel = str((doc.get("close") or {}).get("ledger_path") or "").strip()
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        rel = ""
    if not rel:
        return PATHS.path("gate_ledger")
    return PATHS.resolve_declared(rel)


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
            target = PATHS.resolve_declared(p)
            if not Path(target).is_file():
                problems.append(f"钉面件不在盘：{p}")
        return [str(p) for p in pin], problems
    return [], [f"覆盖面册无 cli={CLI_NAME} 的门段（本门判据缺位）"]


def run_one(rel: str) -> tuple[bool, str]:
    """一件钉面＝一个独立进程的真跑（cwd＝运行时树，导入环境与 runner 同一套）。"""
    name = Path(rel).name
    env = dict(os.environ)
    env["PYTHONPATH"] = _test_import_path([], start_dir=PATHS.get("tests"))
    # 子测试里可能有裸 `python3`（如 test_health 的确认命令跑登记命令 lesion）：PATH
    # 首段钉成门自己的解释器目录，别让外部 shell 的 python3（可能是 3.9，无 tomllib）漂进来。
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(PATHS.get("tests")), "-p", name],
        cwd=str(_runtime_tree()), env=env, capture_output=True, text=True, timeout=600)
    tail = [ln for ln in (proc.stdout + proc.stderr).strip().splitlines() if ln.strip()]
    return proc.returncode == 0, (tail[-1][:160] if tail else "")


def env_readings() -> dict:
    """门 JSON 的环境两格：解释器版本＋zstd 后端在不在。

    子进程统一用 sys.executable 起，同一门换解释器跑读数不同：门读数必须
    能分辨「代码红」还是「环境红」（无 zstd 后端时 blobstore／memory 钉面红）。
    blobstore 导入失败（路径不通／库坏）＝zstd false，门本身不因此崩。
    """
    out = {"python": sys.version.split()[0], "zstd": False}
    runtime_dir = str(_runtime_tree())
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
    """钉面名→红名单册条形（更正二：经 resolve_declared 解析成 tests 键下的件）。

    钉面 relpath 是仓根形，红名单条目是测试面键内形。经 ``resolve_declared`` 把
    钉面名落到 ``tests`` 键下，再取该键内相对名拼回册条形——不剥前缀、不数层级。
    解析不了则原样返回（不猜）。
    """
    tests_dir = PATHS.get("tests")
    try:
        resolved = PATHS.resolve_declared(rel)
        inner = resolved.relative_to(tests_dir)
    except (pathreg.PathregError, ValueError):
        return rel
    return "tests/" + inner.as_posix()


def load_known_reds(path: Path) -> tuple[dict[str, dict], list[str]]:
    """已知红名单装载（批61 件7；判据住数据件 known-reds.toml，件位由调用方给）。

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
        if not _known_red_file(rel).is_file():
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


def _emit_status(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": "runtime-tests", "status": status,
                      "detail": detail, "forms_pending": []}, ensure_ascii=False))
    return code


def gen_manifest(owner_table: Path | None = None, out: Path | None = None) -> int:
    """从归属表生成显式文件清单（无通配；按归属表行序；重跑幂等）。"""
    if owner_table:
        table = Path(owner_table)
    else:
        try:
            table = owner_table_path()
        except pathreg.PathregError as exc:
            return _emit_status("reject", {"manifest": f"归属表位置未登记：{exc}"}, 1)
    target = Path(out) if out else MANIFEST
    try:
        table.resolve().relative_to(ROOT)
        table_rel = table.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        table_rel = str(table)
    try:
        text = table.read_text(encoding="utf-8")
    except OSError as exc:
        return _emit_status("reject", {"manifest": f"归属表读不了：{exc}"}, 1)
    # 装表硬校验：行字段数 ≠ 表头字段数即红——不许悄悄读错列
    # （未加引号的逗号值会让整行右移一格，列与列一一错位：R96.1②）。
    try:
        raw_rows = list(csv.reader(text.splitlines()))
    except csv.Error as exc:
        return _emit_status("reject", {"manifest": f"归属表解析失败：{exc}"}, 1)
    if not raw_rows:
        return _emit_status("reject", {"manifest": "归属表空——表头都没有"}, 1)
    header = raw_rows[0]
    width = len(header)
    for lineno, raw in enumerate(raw_rows[1:], start=2):
        if len(raw) != width:
            return _emit_status("reject", {"manifest": (
                f"归属表第 {lineno} 行字段数 {len(raw)} ≠ 表头字段数 {width}"
                f"（第 {lineno} 行：{raw[0] if raw else ''}）——列与列错位即红")}, 1)
    rows = csv.DictReader(text.splitlines())
    files: list[str] = []
    entries: dict[str, dict] = {}
    fixtures: list[str] = []
    for row in rows:
        rel = str((row or {}).get("path") or "").strip()
        if not rel:
            continue
        kind = str((row or {}).get("kind") or "").strip()
        keys = [k.strip() for k in str((row or {}).get("import_keys") or "").split(",") if k.strip()]
        rec = {"owner": str((row or {}).get("owner") or ""), "kind": kind,
               "import_keys": keys, "dispatch": str((row or {}).get("dispatch") or "")}
        if kind == "fixture":
            fixtures.append(rel)
        else:
            files.append(rel)
            entries[rel] = rec
    doc = {
        "schema": MANIFEST_SCHEMA,
        "generated_by": "runtime-tests --gen-manifest",
        "owner_table": table_rel,
        "owner_table_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "count": len(files),
        "files": files,
        "entries": entries,
        "fixtures": fixtures,
    }
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"  清单生成：{target}（件 {len(files)}＋夹具 {len(fixtures)}）")
    return _emit_status("ok", {"manifest": str(target), "count": len(files),
                               "fixtures": len(fixtures)}, 0)


_START_RE = re.compile(r"^\S+ \((?P<fid>[^)]+)\)")
_RESULT_RE = re.compile(r"\.\.\. (ok|FAIL|ERROR|skipped|expected failure|unexpected success)")


def _parse_verbose(stdout: str) -> list[tuple[str, str]]:
    """解析 unittest -v 输出为「测试全名→ok/FAIL/SKIP」表（不 import 测试件）。"""
    out: list[tuple[str, str]] = []
    pending = ""
    for line in stdout.splitlines():
        m = _START_RE.match(line.strip())
        if m:
            pending = m.group("fid")
        r = _RESULT_RE.search(line)
        if r and pending:
            word = r.group(1)
            verdict = "ok" if word in ("ok", "expected failure") else (
                "SKIP" if word == "skipped" else "FAIL")
            out.append((pending, verdict))
            pending = ""
    return out


def _run_file_verbose(rel: str, import_keys: list[str]) -> tuple[bool, list[tuple[str, str]], str]:
    """一件测试文件＝一个独立进程（cwd＝仓根，解释器固定，导入环境按键给）。"""
    try:
        target = PATHS.resolve_declared(rel)
    except pathreg.PathregError as exc:
        return False, [], str(exc)
    name = target.name
    env = dict(os.environ)
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
    # discover 起点＝该件自己的目录（按件一进程；测试面之外的门/库自测件也能经 runner 跑，
    # 不再假定所有件都住在 tests 键目录下）。件不在盘（例如测试用 SIH_TESTS_ROOT 指到
    # 临时测试目录）时退回 tests 键目录——仍由 discover 按件名找件，找不到即 0 例失败。
    # **顶层目录同指该件自己的目录**（-t）：目录是包结构时（带 __init__.py）discover 会
    # 按包路径导入（模块名带包前缀）→ 例 ID 变样、且包导入不成时**收不到例**；-t 把顶层
    # 钉成该件自己的目录后，模块名＝件名去扩展名（不带包前缀），例 ID 与改前逐字相同
    # （B-05 第一段）。
    start = target.parent if target.is_file() else PATHS.get("tests")
    env["PYTHONPATH"] = _test_import_path(import_keys, start_dir=start)
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(start),
         "-t", str(start), "-p", name, "-v"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=600)
    pairs = _parse_verbose(proc.stdout + "\n" + proc.stderr)
    return proc.returncode == 0, pairs, (proc.stderr or "").strip()


def run_manifest(path: str) -> int:
    """照清单逐件一进程跑，stdout 输出「测试全名→ok/FAIL」表；末行单行 JSON。"""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _emit_status("usage", {"manifest": f"清单读不了：{exc}"}, 2)
    files = doc.get("files")
    if not isinstance(files, list) or not files:
        return _emit_status("usage", {"manifest": "清单无 files[]（显式文件表）"}, 2)
    entries = doc.get("entries") or {}
    rows = 0
    failed: list[str] = []
    for rel in files:
        rec = entries.get(rel) or {}
        keys = rec.get("import_keys") or []
        ok, pairs, err = _run_file_verbose(str(rel), list(keys))
        if not pairs:
            print(f"  {rel} → FAIL")
            failed.append(str(rel))
            continue
        for fid, verdict in pairs:
            rows += 1
            print(f"  {fid} → {verdict}")
            if verdict != "ok" and verdict != "SKIP":
                failed.append(fid)
    print(f"  {len(files)} 件清单：{rows} 条用例，失败 {len(failed)}")
    status = "ok" if not failed else "reject"
    _emit_status(status, {"manifest": path, "files": len(files), "cases": rows,
                          "failed": failed}, 0 if not failed else 1)
    return 0 if not failed else 1


def main(argv: list[str]) -> int:
    known_path = ""
    ledger_override = ""
    owner_table_override = ""
    if "--owner-table" in argv:
        i = argv.index("--owner-table")
        try:
            owner_table_override = argv[i + 1]
        except IndexError:
            print(json.dumps({"tool": "runtime-tests", "status": "usage",
                              "detail": "--owner-table 需要文件路径",
                              "forms_pending": []}, ensure_ascii=False))
            return 2
        argv = argv[:i] + argv[i + 2:]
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
    if "--gen-manifest" in argv:
        i = argv.index("--gen-manifest")
        out = argv[i + 1] if i + 1 < len(argv) else ""
        return gen_manifest(owner_table=Path(owner_table_override) if owner_table_override else None,
                            out=Path(out) if out else None)
    if "--run-manifest" in argv:
        i = argv.index("--run-manifest")
        try:
            manifest_path = argv[i + 1]
        except IndexError:
            print(json.dumps({"tool": "runtime-tests", "status": "usage",
                              "detail": "--run-manifest 需要清单件路径",
                              "forms_pending": []}, ensure_ascii=False))
            return 2
        return run_manifest(manifest_path)
    if argv not in ([], ["--stats"]):
        print(json.dumps({"tool": "runtime-tests", "status": "usage",
                          "detail": "runtime_tests.py [--stats] "
                                    "[--known-reds <件>] "
                                    "[--gate-delta <行1> <行2>] [--ledger <件>] "
                                    "[--gen-manifest [清单件]] [--owner-table <件>] "
                                    "[--run-manifest <清单件>]",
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
