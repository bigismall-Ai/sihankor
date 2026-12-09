#!/usr/bin/env python3
"""验证目标注册表迁移（verify_targets migrate）——批61 件1：截断 id 卷面迁注册表形制。

来历（批63 前缀匹配成果 → 批61 注册表迁移）：13 道 sqlfluff 卷面的
fail_to_pass/pass_to_pass 带着官方 harness 截断的测试 id（截断规则＝真实
pytest id 经 ascii 转义后在**第一个真空白字符处切断**——被切断的 id 方括号
永不闭合）。批63 给判卷器装了**前缀回退**（`match = "prefix"` 声明制、
唯一函数组 fail-closed）；本批把它迁移为**正确的 target_id 登记**：

  * 截断 id 的正确身份＝它指向的**函数组** `module::function`（批63 口径：
    参数化括号不计入组；65/65 截断 id 的 `module::function[` 完整——函数名
    未被截断，前缀必落同一函数组）；
  * 迁移＝卷面 `[question.judge]` 写入 `match = "prefix"` ＋ `verify_targets`
    （每道题的验证目标清单：{id=函数组, kind="pytest-json"}，id 排序去重）；
  * **判读一致**：截断 id 的前缀命中组＝登记的函数组——迁移前后对同一份
    测试输出判读同判（考题面见 runtime/tests/test_b61_verify_targets.py）。

用法：
    python3 -m bench.verify_targets_migrate --bank <题册目录或卷面件…> [--dry-run]
退出码：0＝全迁妥（或无可迁）；1＝有卷面迁不动；2＝用法错。

幂等：卷面已有 verify_targets 声明＝跳过不改（重复跑零变化）。
检测判据（机械）：节点 id 的方括号计数不闭合（`[` 多于 `]`）＝截断 id——
完整 id 的括号必成对（截断只可能发生在闭合括号之前）。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TOOL = "verify-targets-migrate"
DEFAULT_KIND = "pytest-json"
DEFAULT_MATCH = "prefix"

#: [question.judge] 段定位（写回面：节内追加两键——match／verify_targets）。
_JUDGE_HEAD = re.compile(r"(?m)^\[question\.judge\]\s*$")


def is_truncated_id(nodeid: str) -> bool:
    """截断 id 判据（机械）：方括号不闭合（`[` 多于 `]`）＝被切断的 id。

    完整 pytest id 的参数化括号必成对；官方 harness 的截断发生在第一个真
    空白字符处——必在闭合括号之前（括号在 id 尾部收口），故不闭合 ⇔ 截断。
    """
    tid = str(nodeid or "")
    return tid.count("[") > tid.count("]")


def function_group_of(nodeid: str) -> str:
    """节点 id → 函数组 id `module::function`（批63 口径：参数化括号不计入组）。"""
    tid = str(nodeid or "")
    if "::" not in tid:
        return tid
    module, _, rest = tid.partition("::")
    cut = len(rest)
    for i, ch in enumerate(rest):
        if ch in "([":
            cut = i
            break
    return f"{module}::{rest[:cut]}"


def truncated_ids(question: dict) -> dict[str, list[str]]:
    """卷面判据四清单里的截断 id（按清单分组——F2P/P2P 面留着判读一致考题用）。"""
    judge = (question.get("question") or {}).get("judge") or {}
    out: dict[str, list[str]] = {}
    for key in ("fail_to_pass", "pass_to_pass", "fail_to_fail", "pass_to_fail"):
        rows = judge.get(key) or []
        bad = [str(x) for x in rows if isinstance(x, str) and is_truncated_id(x)]
        if bad:
            out[key] = bad
    return out


def derive_verify_targets(question: dict, kind: str = DEFAULT_KIND) -> list[dict]:
    """截断 id → verify_targets 清单（函数组 id 排序去重；kind 由调用方给）。"""
    groups: set[str] = set()
    for rows in truncated_ids(question).values():
        for tid in rows:
            groups.add(function_group_of(tid))
    return [{"id": g, "kind": kind} for g in sorted(groups)]


def migrate_text(text: str, kind: str = DEFAULT_KIND,
                 match: str = DEFAULT_MATCH) -> tuple[str, list[dict]] | None:
    """卷面文本 → 迁移后文本（幂等；无可迁/已迁＝None）。

    写回面：[question.judge] 节内追加 `match` 与 `verify_targets` 两键（TOML
    行编辑不重排原文——注释与键序一字不动）。
    """
    import tomllib
    doc = tomllib.loads(text)
    if doc.get("question", {}).get("judge", {}).get("verify_targets"):
        return None                              # 已迁＝幂等跳过
    targets = derive_verify_targets(doc, kind)
    if not targets:
        return None                              # 无截断 id＝无可迁
    m = _JUDGE_HEAD.search(text)
    if not m:
        raise ValueError("卷面缺 [question.judge] 段（迁移面只在判据段落笔）")
    insert_at = m.end()
    block = [f"match = \"{match}\"", "verify_targets = ["]
    block += [f"  {{ id = \"{t['id']}\", kind = \"{t['kind']}\" }},"
              for t in targets[:-1]]
    block.append(f"  {{ id = \"{targets[-1]['id']}\", kind = \"{targets[-1]['kind']}\" }},")
    block.append("]")
    return text[:insert_at] + "\n" + "\n".join(block) + text[insert_at:], targets


def migrate_file(path: Path, *, dry_run: bool = False,
                 kind: str = DEFAULT_KIND) -> dict:
    """迁一件卷面；返回读数（migrated/targets/already/skip）。"""
    text = path.read_text(encoding="utf-8")
    out = migrate_text(text, kind)
    if out is None:
        import tomllib
        doc = tomllib.loads(text)
        why = ("already" if doc.get("question", {}).get("judge", {}).get("verify_targets")
               else "nothing")
        return {"file": str(path), "action": why, "targets": []}
    new_text, targets = out
    if not dry_run:
        path.write_text(new_text, encoding="utf-8")
    return {"file": str(path), "action": "migrated",
            "targets": [t["id"] for t in targets]}


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog=TOOL)
    ap.add_argument("--bank", nargs="+", required=True,
                    help="题册目录或卷面件（目录＝递归扫 *.toml）")
    ap.add_argument("--dry-run", action="store_true", help="只报不写")
    ap.add_argument("--kind", default=DEFAULT_KIND, help=f"适配器 kind（缺省 {DEFAULT_KIND}）")
    args = ap.parse_args(argv)
    files: list[Path] = []
    for raw in args.bank:
        p = Path(raw)
        if p.is_dir():
            files += sorted(p.rglob("*.toml"))
        else:
            files.append(p)
    rows = []
    reds = 0
    for f in files:
        try:
            rows.append(migrate_file(f, dry_run=args.dry_run, kind=args.kind))
        except Exception as exc:              # noqa: BLE001——逐件如实报，不吞
            rows.append({"file": str(f), "action": "error", "error": str(exc)})
            reds += 1
    migrated = [r for r in rows if r.get("action") == "migrated"]
    print(json.dumps({"tool": TOOL, "status": "ok" if not reds else "reject",
                      "scanned": len(files), "migrated": len(migrated),
                      "rows": rows, "dry_run": bool(args.dry_run)},
                     ensure_ascii=False))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
