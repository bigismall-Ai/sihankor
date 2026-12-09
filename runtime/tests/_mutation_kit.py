"""变异自证工具箱（_mutation_kit）——政策件装载即验＋变异文件解析＋变异对照 runner＋盘点表生成。

抄三样接入批（experiments/exp-borrow-three-SPEC.md，2026-11-15）的机械面，判据住数据件
core/law/mutation-policy.toml（装载失败关闭：缺段即拒载），本件只求值：

  ① 存在性断言（A1/A2）：验证面闭集 V ＝ GATES 门名真身（py/gates.py 机械抽）∪ {判卷, 词典守卫}；
     每面 ≥1 变异自证——builtin（门内自带负例，指针＝文件＋在场标记）或 mutations（本批新形态）。
  ② mutations 轻量文件形态（A3/A4）：core/law/mutations/*.mutations，照 pstack 范本——
     一行说明＋detects 面名＋target 靶件＋（可省）only 布景＋最小 diff（`- ` 块恰一次，`+ ` 块替换）。
  ③ 变异对照 runner：拷仓布景→先跑基线（须绿）→应用变异→跑 detects 的闸→断言必红。

面集从 gates.py 现抽（单一事实源），政策面册与它双向对表：多＝走私面、少＝缺面，双向都红。
本件是 runtime/tests 的共用夹具（下划线前缀＝unittest 不发现）；一切盘上读写只进 tempfile，
真仓零写入（cargo 布景的 target 软链指向真仓构建缓存，只读写构建产物、不碰源）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# 树锚前言（R143.1）：自本件位置上行找引导件 py/boot.py（唯一名锚），把总台的搜索路径喂上；找不到即停。
import sys as _sys
from pathlib import Path as _Path

for _cand in _Path(__file__).resolve().parents:
    if (_cand / "py" / "boot.py").is_file():
        if str(_cand / "py") not in _sys.path:
            _sys.path.insert(0, str(_cand / "py"))
        break
else:
    raise SystemExit("boot_not_found：上行找不到 py/boot.py")

import boot  # 唯一引导件（R143.1 树锚形＋登记形）：根与逻辑路径的唯一通道。  # noqa: E402

_PATHS = boot.paths()
RUNTIME = _PATHS.get("engine_runtime")
ROOT = boot.repo_root(Path(__file__))
for _d in boot.import_surface_dirs():
    if _d not in sys.path:
        sys.path.insert(0, _d)

import gates as gates_mod  # noqa: E402  GATES 门名真身（单一事实源＝py/gates.py）

POLICY = ROOT / "core" / "law" / "mutation-policy.toml"
MUTATIONS_DIR = ROOT / "core" / "law" / "mutations"
REGISTRY = ROOT / "core" / "law" / "enforcement-registry.toml"

#: 非门禁验证面（政策面集的固定成员；判据住政策件 [registry] 段的断言句）。
EXTRA_FACES = ("判卷", "词典守卫")

#: 变异对照的布景闭集（与政策件 [format].only_closed_set 同源；runner 按词布景）。
SETUPS = ("plain", "cargo", "git-clone")

RUN_TIMEOUT = 900


class PolicyLoadError(Exception):
    """政策件装载失败关闭（缺段即拒载——考题②的红面）。"""


# ══════════════════════════════════════════════════════════════════════
# 一、政策件装载（失败关闭）与面集对表
# ══════════════════════════════════════════════════════════════════════
def expected_faces() -> list[str]:
    """验证面闭集 V：GATES 门名真身 ∪ {判卷, 词典守卫}（GATES 表现抽，禁手抄）。"""
    return [name for name, _, _ in gates_mod.GATES] + list(EXTRA_FACES)


def load_policy(path: Path = POLICY) -> dict:
    """装载政策件；缺 [registry]／[format]／[[face]] 段即拒载（fail-closed，考题②）。"""
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise PolicyLoadError(f"政策件读不了（fail-closed）：{exc}") from exc
    for sec in ("registry", "format", "face"):
        if not doc.get(sec):
            raise PolicyLoadError(f"政策件缺 [{sec}] 段（缺段拒载——判据面没了）")
    if doc["registry"].get("schema") != "mutation-policy@1":
        raise PolicyLoadError("政策件 [registry].schema 不是 mutation-policy@1")
    if doc["format"].get("schema") != "mutations@1":
        raise PolicyLoadError("政策件 [format].schema 不是 mutations@1")
    return doc


def _face_rows(policy: dict) -> dict[str, dict]:
    return {row["name"]: row for row in policy.get("face", [])
            if isinstance(row, dict) and row.get("name")}


# ══════════════════════════════════════════════════════════════════════
# 二、mutations 文件解析（形态标准 A4 的执法面）
# ══════════════════════════════════════════════════════════════════════
@dataclass
class Mutation:
    file: str                 # 来源 .mutations 文件名
    desc: str = ""
    detects: str = ""
    target: str = ""
    only: str = "plain"
    minus: list[str] = field(default_factory=list)
    plus: list[str] = field(default_factory=list)


def parse_mutations(text: str, filename: str = "<text>") -> tuple[list[Mutation], list[str]]:
    """解析一件 .mutations：返回 (变异列表, 违例清单)。形态＝政策件 [format] 段。"""
    problems: list[str] = []
    out: list[Mutation] = []
    block: list[str] = []
    blocks: list[list[str]] = []

    def flush() -> None:
        nonlocal block
        if block:
            blocks.append(block)
            block = []

    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            flush()
            continue
        block.append(line)
    flush()

    for lines in blocks:
        mut = Mutation(file=filename)
        seen_keys: set[str] = set()
        minus: list[str] = []
        plus: list[str] = []
        ok = True
        for ln in lines:
            if ln.startswith("- "):
                minus.append(ln[2:])
                continue
            if ln.startswith("+ "):
                plus.append(ln[2:])
                continue
            key, sep, val = ln.partition(" ")
            if not sep or key not in ("mutation", "detects", "target", "only"):
                problems.append(f"{filename}: 不认识的行（既非头键也非 diff）：{ln[:80]!r}")
                ok = False
                continue
            if key in seen_keys:
                problems.append(f"{filename}: 头键 {key} 重复")
                ok = False
            seen_keys.add(key)
            if not val.strip():
                problems.append(f"{filename}: 头键 {key} 空值")
                ok = False
            setattr(mut, "desc" if key == "mutation" else key, val.strip())
        if minus and plus and minus == plus:
            problems.append(f"{filename}: 变异「{mut.desc[:40]}」diff 前后相同（没改东西）")
            ok = False
        mut.minus, mut.plus = minus, plus
        for req in ("mutation", "detects", "target"):
            if req not in seen_keys:
                problems.append(f"{filename}: 变异缺必填头键 {req}")
                ok = False
        if not minus:
            problems.append(f"{filename}: 变异「{mut.desc[:40]}」缺 `- ` 块")
            ok = False
        if not plus:
            problems.append(f"{filename}: 变异「{mut.desc[:40]}」缺 `+ ` 块")
            ok = False
        if ok:
            out.append(mut)
    return out, problems


def load_mutations(mutations_dir: Path = MUTATIONS_DIR) -> tuple[list[Mutation], list[str]]:
    problems: list[str] = []
    out: list[Mutation] = []
    if not mutations_dir.is_dir():
        return out, [f"变异目录不在场：{mutations_dir}"]
    for path in sorted(mutations_dir.glob("*.mutations")):
        muts, probs = parse_mutations(path.read_text(encoding="utf-8"), path.name)
        out.extend(muts)
        problems.extend(probs)
    return out, problems


def count_block(text: str, block: list[str]) -> int:
    """`- ` 块在靶件文本里以整行形态出现的次数（口径＝[format].uniqueness）。"""
    lines = text.splitlines()
    n, first = 0, 0
    while True:
        try:
            i = lines.index(block[0], first)
        except ValueError:
            return n
        if lines[i:i + len(block)] == block:
            n += 1
        first = i + 1


# ══════════════════════════════════════════════════════════════════════
# 三、存在性断言（A1–A4）与盘点
# ══════════════════════════════════════════════════════════════════════
def policy_problems(mutations_dir: Path = MUTATIONS_DIR) -> list[str]:
    """政策件全判读：面集双向对表＋逐面证据在场＋变异文件逐条合法（靶在场＋锚唯一）。"""
    policy = load_policy()
    problems: list[str] = []
    faces = _face_rows(policy)

    expected = expected_faces()
    missing = [f for f in expected if f not in faces]
    if missing:
        problems.append(f"缺面（A1 败）：{len(missing)} 个验证面无证据行：{'、'.join(missing)}")
    smuggled = [f for f in faces if f not in expected]
    if smuggled:
        problems.append(f"走私面（A2 败）：面册声明了不在闭集的面：{'、'.join(smuggled)}")

    muts, parse_problems = load_mutations(mutations_dir)
    problems.extend(parse_problems)
    by_detects: dict[str, list[Mutation]] = {}
    for m in muts:
        if m.detects not in expected:
            problems.append(f"{m.file}: detects 越面集（A4 败）：{m.detects!r}")
            continue
        if m.only not in SETUPS:
            problems.append(f"{m.file}: only 越布景闭集：{m.only!r}")
            continue
        target = ROOT / m.target
        if not target.is_file():
            problems.append(f"{m.file}: 靶件不在场：{m.target}")
            continue
        n = count_block(target.read_text(encoding="utf-8"), m.minus)
        if n != 1:
            problems.append(f"{m.file}: `- ` 块在靶件内出现 {n} 次（须恰 1 次——锚漂了或不唯一）")
            continue
        by_detects.setdefault(m.detects, []).append(m)

    for name, row in sorted(faces.items()):
        kind = row.get("kind")
        evidence = str(row.get("evidence") or "")
        if kind == "builtin":
            path_s, sep, marker = evidence.rpartition(":")
            if not sep or not path_s or not marker:
                problems.append(f"面「{name}」builtin 证据形不合（须 文件:标记）：{evidence!r}")
                continue
            p = ROOT / path_s
            if not p.is_file():
                problems.append(f"面「{name}」builtin 证据文件不在场：{path_s}")
            elif marker not in p.read_text(encoding="utf-8"):
                problems.append(f"面「{name}」builtin 标记不在文件内：{marker!r} ∉ {path_s}")
        elif kind == "mutations":
            if not by_detects.get(name):
                problems.append(f"面「{name}」声明 mutations 证据但无一条变异 detects 它（A1 败）")
        else:
            problems.append(f"面「{name}」kind 越闭集 {{builtin, mutations}}：{kind!r}")
    return problems


def missing_faces(mutations_dir: Path = MUTATIONS_DIR) -> list[str]:
    """「缺」清单：有证据行但证据不落地的面（mutations 形无文件可用即缺）。

    考题①的机械面：补缺前（指向空目录）非空；补齐后（真目录）复扫为零。"""
    policy = load_policy()
    muts, _ = load_mutations(mutations_dir)
    have = {m.detects for m in muts if ROOT.joinpath(m.target).is_file()}
    out: list[str] = []
    for row in policy.get("face", []):
        if row.get("kind") == "mutations" and row.get("name") not in have:
            out.append(row["name"])
    return out


def inventory_rows() -> list[dict]:
    """盘点表（A 表）：登记册 enforced 条目 → 面与自证（先红后绿的生成面，禁手抄）。

    每行＝{fact_id, book, faces: [门名], kinds: {门名: 证据形}, added_this_batch: bool}。"""
    policy = load_policy()
    faces = _face_rows(policy)
    doc = tomllib.loads(REGISTRY.read_text(encoding="utf-8"))
    rows: list[dict] = []
    for entry in doc.get("entry", []):
        if entry.get("status") != "enforced":
            continue
        gates = []
        for t in entry.get("tests") or []:
            rb = t.get("runned_by")
            if isinstance(rb, str) and rb not in gates:
                gates.append(rb)
        kinds = {g: faces.get(g, {}).get("kind", "缺") for g in gates}
        rows.append({
            "fact_id": entry["fact_id"],
            "book": entry.get("book", ""),
            "faces": gates,
            "kinds": kinds,
            "added_this_batch": any(k == "mutations" for k in kinds.values()),
        })
    return rows


# ══════════════════════════════════════════════════════════════════════
# 四、变异对照 runner（考题③：detects 的闸真红）
# ══════════════════════════════════════════════════════════════════════
def _gate_command(face: str) -> tuple[str, list[str]]:
    """面名 → (CLI 相对路径, 固定参数)：GATES 表＋CLI 注册表现抽（单一事实源）。"""
    for name, cli_name, args in gates_mod.GATES:
        if name == face:
            import cli_registry as cr  # noqa: PLC0415  py 家族同包 import
            rows, problems = cr.load()
            if problems:
                raise RuntimeError(f"CLI 注册表装载失败：{problems[:2]}")
            for row in rows:
                if row["name"] == cli_name:
                    return row["path"], list(args)
            raise RuntimeError(f"注册表无 {cli_name} 行")
    raise RuntimeError(f"面「{face}」不在 GATES 表（runner 只跑门禁面）")


def _augmented_env() -> dict[str, str]:
    env = dict(os.environ)
    for tool_dir in (Path.home() / ".elan" / "bin", Path.home() / ".cargo" / "bin"):
        if tool_dir.is_dir():
            env["PATH"] = str(tool_dir) + os.pathsep + env.get("PATH", "")
    return env


def _stage(only: str, td: Path) -> Path:
    """布景：拷仓到临时根（plain／cargo 共享构建缓存；git-clone 配 hooksPath）。"""
    tmp = td / ("repo" if only == "git-clone" else "work")
    if only == "git-clone":
        proc = subprocess.run(["git", "clone", "--quiet", str(ROOT), str(tmp)],
                              capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(f"克隆失败：{proc.stderr.strip()[:120]}")
        subprocess.run(["git", "-C", str(tmp), "config", "core.hooksPath", "py/hooks"],
                       check=True, capture_output=True, text=True)
        return tmp
    # 布景目录含根设备与标记组（R143.2：凡总台造的沙箱，里面也要找得到总台）——
    # 门 CLI 多已改引导形（import boot→root 设备），沙箱里缺 toolkit/（root 设备
    # 入口）或 lean-toolchain（标记组一件）＝boot 起不来或根解析落空；runtime 树
    # 也须在场（符号表的 code_ref 判存在，指向 runtime/sihruntime/…）。布景目录
    # 名即键表 current 首段（搬日随迁移工序翻位），bench 大数据面不进布景。
    dirs = ("py", "core", "generated", "toolkit", "runtime") + (
        ("rust",) if only == "cargo" else ())
    for d in dirs:
        shutil.copytree(ROOT / d, tmp / d,
                        ignore=shutil.ignore_patterns(
                            "target", "__pycache__", "questions", "gold",
                            "materials", ".playground", ".sessions",
                            "swebench_verified.parquet"),
                        dirs_exist_ok=True)
    # 标记组与根设备入口按 root 设备的 canonical 组合补拷（单一事实源＝root 设备，
    # R143.2①：lean-toolchain 等 marker 件是单件文件，copytree 面盖不住的从这里补）。
    for _rels in boot.markers().values():
        for _rel in _rels:
            if (ROOT / _rel).is_file():
                _dst = tmp / _rel
                if not _dst.exists():
                    _dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ROOT / _rel, _dst)
    if only == "cargo":
        real_target = ROOT / "rust" / "sihankor-core" / "target"
        (tmp / "rust/sihankor-core/target").symlink_to(real_target)
    return tmp


def _run_gate(tmp: Path, face: str) -> int:
    path_s, args = _gate_command(face)
    proc = subprocess.run([sys.executable, str(tmp / path_s), *args], cwd=str(tmp),
                          capture_output=True, text=True, timeout=RUN_TIMEOUT,
                          env=_augmented_env())
    return proc.returncode


def _apply(tmp: Path, mut: Mutation) -> None:
    p = tmp / mut.target
    text = p.read_text(encoding="utf-8")
    n = count_block(text, mut.minus)
    if n != 1:
        raise RuntimeError(f"{mut.file}: `- ` 块在靶件内出现 {n} 次（须恰 1 次）")
    lines = text.splitlines(keepends=True)
    flat = [l.rstrip("\n").rstrip("\r") for l in lines]
    i = flat.index(mut.minus[0])
    assert flat[i:i + len(mut.minus)] == mut.minus
    newline = "\r\n" if lines[0].endswith("\r\n") else "\n"
    p.write_text(newline.join(flat[:i] + mut.plus + flat[i + len(mut.minus):]) + newline,
                 encoding="utf-8")


def run_mutation(mut: Mutation) -> dict:
    """变异对照一发：布景→基线（须绿）→应用→复跑（须红）。"""
    with tempfile.TemporaryDirectory(prefix="sih-mutation-") as td:
        tmp = _stage(mut.only, Path(td))
        baseline = _run_gate(tmp, mut.detects)
        _apply(tmp, mut)
        mutated = _run_gate(tmp, mut.detects)
    return {"mutation": mut.desc, "detects": mut.detects, "file": mut.file,
            "baseline_rc": baseline, "mutated_rc": mutated,
            "killed": baseline == 0 and mutated != 0}


def mutations_by_name(mutations_dir: Path = MUTATIONS_DIR) -> dict[str, Mutation]:
    muts, _ = load_mutations(mutations_dir)
    return {Path(m.file).stem: m for m in muts}


# ══════════════════════════════════════════════════════════════════════
# 五、旧变异面零迁移对照（考题⑤）
# ══════════════════════════════════════════════════════════════════════
def old_surface_selftest(script: str, args: list[str]) -> int:
    """旧变异面（builtin 形、不迁移）行为对照：在真仓原样跑其自检，退出码原样返回。"""
    proc = subprocess.run([sys.executable, str(ROOT / script), *args], cwd=str(ROOT),
                          capture_output=True, text=True, timeout=RUN_TIMEOUT,
                          env=_augmented_env())
    return proc.returncode


if __name__ == "__main__":  # 手跑面：python3 runtime/tests/_mutation_kit.py [扫|跑 <名>...]
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["scan", "run"])
    ap.add_argument("names", nargs="*")
    ns = ap.parse_args()
    if ns.mode == "scan":
        for p in policy_problems():
            print("[RED]", p)
        miss = missing_faces()
        print(f"缺清单：{miss if miss else '空（补齐）'}")
        print(f"盘点：enforced 条目 {len(inventory_rows())} 行")
        sys.exit(0 if not (policy_problems() or miss) else 1)
    by_name = mutations_by_name()
    bad = 0
    for name in (ns.names or sorted(by_name)):
        result = run_mutation(by_name[name])
        bad += 0 if result["killed"] else 1
        print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if not bad else 1)
