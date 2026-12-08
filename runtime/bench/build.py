"""题库建设器（build）——取数据集 → 按主规则选题 → 落题目册＋金标面。

零模型调用；网络只许 hf-mirror.com 与 github（git clone）。

选题主规则（规则值住册子 `runtime/bench/bank.toml [selection]`，代码零字面量）：

  R1 节点数闸：FAIL_TO_PASS 节点数 ∈ [1, max_fail_to_pass]
  R2 判据形态闸：每个节点须 pytest 可寻址（含 "::"）——django 的节点是
     django-test-runner 形（`test_x (module.Class)`）、sympy 是裸函数名，
     pytest 寻址不到 → 剔除并换替补（记 judge_form_mismatch）
  R3 装得起来闸：仓属「纯 pip 可装」层（无系统依赖、无源码编译）——astropy 等
     系统依赖重的降权
  R4 年代窗：created_at ≥ min_created_at——2013–2015 的老仓在本机现代 Python 上
     语义漂移，判卷不可复现（批 18 实测：requests-2317/1766 补丁前就已绿）
  R5 确定性抽样：按仓优先序轮转、每仓至多 per_repo_cap 题、仓内按固定种子洗牌

产物（题库面，判据住数据件）：
  runtime/bench/questions/swe-lite/<id>.toml      题目册（每题一件）
  runtime/bench/gold/swe-lite/<id>.patch           金标补丁（判卷自验用；绝不喂引擎）
  runtime/bench/materials/swe-lite/<id>.test.patch 测试补丁（进靶场，不进引擎材料）
  runtime/bench/bank.toml                           题库册（重写 SWE 段落的索引行）

用法（在 runtime/ 下）：python3 -m bench.build [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib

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
import json
import os
import random
import shutil
import sys
import urllib.request
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent
import boot  # 唯一引导件（R143.1 树锚形＋登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
RUNTIME = _PATHS.get("engine_runtime")
REPO = boot.repo_root(Path(__file__))
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from bench import bank as bankmod  # noqa: E402

DEFAULT_BANK = BENCH_DIR / "bank.toml"
MARK_BEGIN = "# ── SWE-BATCH-BEGIN ──（本段由 build.py 机械重渲，勿手改）"
MARK_END = "# ── SWE-BATCH-END ──"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fetch_dataset(rules: dict, cache_dir: Path) -> tuple[Path, str]:
    """取数据集快照（hf-mirror；命中缓存就不重下）。"""
    dataset = str(rules.get("dataset") or "")
    mirror = str(rules.get("mirror") or "").rstrip("/")
    parquet = str(rules.get("parquet") or "")
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / f"{dataset.replace('/', '__')}-{Path(parquet).name}"
    if target.is_file():
        return target, sha256_bytes(target.read_bytes())
    url = f"{mirror}/datasets/{dataset}/resolve/main/{parquet}"
    print(f"下载数据集快照：{url}")
    with urllib.request.urlopen(url, timeout=600) as resp, target.open("wb") as fh:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
    return target, sha256_bytes(target.read_bytes())


def _lst(value) -> list:
    if isinstance(value, list):
        return list(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return list(parsed) if isinstance(parsed, list) else []
    return []


def select(rows: list[dict], rules: dict) -> tuple[list[dict], dict]:
    """按主规则选题（确定性）。返回（选中题, 统计）。"""
    max_f2p = int(rules.get("max_fail_to_pass") or 10)
    count = int(rules.get("count") or 20)
    per_repo_cap = int(rules.get("per_repo_cap") or 3)
    min_created = str(rules.get("min_created_at") or "2020-01-01")
    seed = int(rules.get("seed") or 0)
    priority = [str(r) for r in (rules.get("repo_priority") or [])]
    downweighted = [str(r) for r in (rules.get("downweighted_repos") or [])]
    build_excluded = [str(r) for r in (rules.get("build_excluded_repos") or [])]
    env_missing = [str(r) for r in (rules.get("env_missing_excluded_repos") or [])]

    stats = {"total": len(rows), "dropped": {}, "pools": {}, "by_repo": {}}
    pools: dict[str, list[dict]] = {}
    for row in rows:
        repo = str(row.get("repo") or "")
        iid = str(row.get("instance_id") or "")
        f2p = _lst(row.get("FAIL_TO_PASS"))
        reason = ""
        if repo in downweighted:
            reason = "downweighted_repo"
        elif repo in build_excluded:
            reason = "build_excluded"
        elif repo in env_missing:
            reason = "env_missing_excluded"
        elif repo not in priority:
            reason = "not_in_tier"
        elif not (1 <= len(f2p) <= max_f2p):
            reason = "f2p_out_of_range"
        elif not all("::" in n for n in f2p):
            reason = "judge_form_mismatch"
        elif str(row.get("created_at") or "") < min_created:
            reason = "era_out_of_window"
        entry = stats["by_repo"].setdefault(repo, {"kept": 0, "dropped": {}})
        if reason:
            stats["dropped"][reason] = stats["dropped"].get(reason, 0) + 1
            entry["dropped"][reason] = entry["dropped"].get(reason, 0) + 1
            continue
        entry["kept"] += 1
        pools.setdefault(repo, []).append(row)

    # 仓内洗牌（固定种子）→ 每仓取前 per_repo_cap 题
    shuffled: dict[str, list[dict]] = {}
    for index, repo in enumerate(priority):
        items = sorted(pools.get(repo, []), key=lambda r: str(r["instance_id"]))
        if not items:
            continue
        rng = random.Random(f"{seed}:{repo}")
        rng.shuffle(items)
        shuffled[repo] = items[:per_repo_cap]
        stats["pools"][repo] = len(shuffled[repo])

    # 轮转取题（覆盖面优先）
    picked: list[dict] = []
    round_index = 0
    while len(picked) < count:
        progressed = False
        for repo in priority:
            items = shuffled.get(repo) or []
            if round_index < len(items):
                picked.append(items[round_index])
                progressed = True
                if len(picked) >= count:
                    break
        if not progressed:
            break
        round_index += 1
    return picked, stats


def _toml_escape(text: str) -> str:
    return json.dumps(str(text), ensure_ascii=False)


def write_question(path: Path, record: dict) -> None:
    """写一件题目册（TOML；多行字符串用三引号）。"""
    lines = ["[question]",
             f"id = {_toml_escape(record['id'])}",
             "source = { origin = %s, license = %s, fingerprint = %s }" % (
                 _toml_escape(record["source"]["origin"]),
                 _toml_escape(record["source"]["license"]),
                 _toml_escape(record["source"]["fingerprint"])),
             f"category = {_toml_escape(record['category'])}",
             f"enabled = {'true' if record['enabled'] else 'false'}",
             "",
             "[question.judge]",
             f"gate = {_toml_escape(record['judge']['gate'])}"]
    nodes = record["judge"].get("fail_to_pass") or []
    if nodes:
        lines.append("fail_to_pass = [")
        for node in nodes:
            lines.append(f"  {_toml_escape(node)},")
        lines.append("]")
    else:
        lines.append("accept_cmds = [")
        for cmd in record["judge"].get("accept_cmds") or []:
            lines.append(f"  {_toml_escape(cmd)},")
        lines.append("]")
    lines.append("")
    lines.append("[question.env]")
    for key, value in record["env"].items():
        lines.append(f"{key} = {_toml_escape(value)}")
    lines.append("")
    lines.append("[task]")
    lines.append('text = """')
    # 基本字符串里反斜杠与三引号都要转义（题面原文一字不改，只是 TOML 编码）。
    body = (str(record["task_text"])
            .replace("\\", "\\\\")
            .replace('"""', '\\"\\"\\"'))
    lines.append(body)
    lines.append('"""')
    lines.append("")
    lines.append("[material]")
    for key, value in record.get("material", {}).items():
        lines.append(f"{key} = {_toml_escape(value)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build(bank_path: Path = DEFAULT_BANK, *, dry_run: bool = False) -> dict:
    """建 SWE-bench Lite 首批（选题 → 落题目册 → 落金标 → 重渲册子索引段）。

    建设器**不走装载器的失败关闭**：它要能在册子半成品（甚至旧批坏件）上重建；
    装载即验是 `bank.py` 的执法面，不是建设器的。
    """
    import tomllib
    doc = tomllib.loads(Path(bank_path).read_text(encoding="utf-8"))
    rules = dict(doc.get("selection") or {})
    cache = Path(os.environ.get("SIH_BENCH_ROOT") or _PATHS.get("bench_generated_compat")) / "cache"
    parquet, dataset_sha = fetch_dataset(rules, cache)
    import pyarrow.parquet as pq
    rows = pq.read_table(parquet).to_pylist()
    picked, stats = select(rows, rules)
    print(f"数据集 {parquet.name}｜sha256 {dataset_sha}")
    print(f"候选池：{stats['pools']}")
    print(f"剔除统计：{stats['dropped']}")
    print("逐仓留痕：")
    for repo in sorted(stats["by_repo"]):
        info = stats["by_repo"][repo]
        print(f"    {repo}: 入池 {info['kept']}｜剔除 {info['dropped']}")
    print(f"选中 {len(picked)} 题：{[r['instance_id'] for r in picked]}")

    env_spec = dict(rules.get("env_spec") or {})
    python_by_year = dict(env_spec.get("python_by_year") or {})
    install_by_repo = dict(env_spec.get("install_by_repo") or {})
    install_by_version = dict(env_spec.get("install_by_repo_version") or {})
    install_by_year = dict(env_spec.get("install_by_repo_year") or {})
    gold_dir = BENCH_DIR / "gold" / "swe-lite"
    mat_dir = BENCH_DIR / "materials" / "swe-lite"
    questions_dir = BENCH_DIR / "questions" / "swe-lite"

    records = []
    for row in picked:
        iid = str(row["instance_id"])
        repo = str(row["repo"])
        version = str(row.get("version") or "")
        year = str(row.get("created_at") or "")[:4]
        install = install_by_repo.get(repo) or ""
        by_year = install_by_year.get(repo) or {}
        if year in by_year:
            install = by_year[year]
        by_version = install_by_version.get(repo) or {}
        if version in by_version:
            install = by_version[version]
        python = python_by_year.get(year) or "3.11"
        f2p = _lst(row.get("FAIL_TO_PASS"))
        record = {
            "id": f"swe-lite/{iid}",
            "source": {"origin": f"swe-bench-lite:{iid}",
                       "license": str(rules.get("license") or "MIT"),
                       "fingerprint": f"sha256:{dataset_sha}"},
            "category": "bugfix_nodes",
            "enabled": True,
            "judge": {"gate": "nodes_pass", "fail_to_pass": f2p},
            "env": {"form": "local-venv",
                    "repo_url": f"https://github.com/{repo}.git",
                    "base_commit": str(row["base_commit"]),
                    "install_cmd": install,
                    "python": python,
                    "repo": repo,
                    "version": version},
            "task_text": str(row.get("problem_statement") or "").strip(),
            "material": {"gold": f"gold/swe-lite/{iid}.patch",
                         "test_patch": f"materials/swe-lite/{iid}.test.patch"},
        }
        records.append(record)
        if dry_run:
            continue
        gold_dir.mkdir(parents=True, exist_ok=True)
        mat_dir.mkdir(parents=True, exist_ok=True)
        (gold_dir / f"{iid}.patch").write_text(str(row.get("patch") or ""), encoding="utf-8")
        (mat_dir / f"{iid}.test.patch").write_text(str(row.get("test_patch") or ""),
                                                   encoding="utf-8")
        write_question(questions_dir / f"{iid}.toml", record)

    if not dry_run:
        _rewrite_bank_index(bank_path, records)
    return {"dataset_sha256": dataset_sha, "selected": [r["id"] for r in records],
            "stats": stats}


def _rewrite_bank_index(bank_path: Path, records: list[dict]) -> None:
    """重渲册子里的 SWE 索引段（标记之间的内容整段替换；其余一字不动）。"""
    text = bank_path.read_text(encoding="utf-8")
    if MARK_BEGIN not in text or MARK_END not in text:
        raise SystemExit("册子缺 SWE 段落标记（build 不改标记外的任何内容）")
    head, rest = text.split(MARK_BEGIN, 1)
    _, tail = rest.split(MARK_END, 1)
    rows = [MARK_BEGIN,
            f"# 本段由 `python3 -m bench.build` 机械重渲（{len(records)} 题）——勿手改。"]
    for record in records:
        rows.append("")
        rows.append("[[question]]")
        rows.append(f"id = {_toml_escape(record['id'])}")
        rows.append(f"book = {_toml_escape('questions/swe-lite/' + record['id'].split('/', 1)[1] + '.toml')}")
    rows.append("")
    rows.append(MARK_END)
    bank_path.write_text("\n".join(head.splitlines() + rows + tail.splitlines()) + "\n",
                         encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    import os
    parser = argparse.ArgumentParser(description="题库建设器")
    parser.add_argument("--bank", default=str(DEFAULT_BANK))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    result = build(Path(args.bank), dry_run=bool(args.dry_run))
    print(json.dumps({"tool": "bench-build", "status": "ok",
                      "detail": {"selected": len(result["selected"]),
                                 "dataset_sha256": result["dataset_sha256"]}},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
