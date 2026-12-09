#!/usr/bin/env python3
"""同步对表器（sync-manifest）——同步清单与 git 实况机械对表；散文清单退役（止血件）。

用法：
    python3 py/sync_manifest.py <仓根> --baseline <基线ref> --manifest <清单件>
                                [--dest-root <目标根>] [--emit <出清单件>]
退出码：0＝对表绿（并出 scp 清单＋逐件 md5 校验清单）；1＝对表红（缺件／多件／
路径拼错／工作区≠HEAD，逐项点名）；2＝用法错或内部异常。stdout 末行单行 JSON。

输入两面（缺一即红，不猜不默认）：
  · 实况面：git -C <仓根> diff --name-only <基线>..HEAD —— 本批真实改动全集；
  · 声明面：清单件（纯文本，一行一项；# 起始行与空行忽略）——工单/报告声明的
    同步清单。项形二种：`相对路径` 或 `相对路径 -> 显式目标路径`（显式目标仅供
    对表，见下）。

对表四查（全部机械，零 LLM）：
  一、缺件（清单少一件）：实况面有而声明面无 → 红，逐件点名——散文清单漏项
      （批50 漏 4 件钉面考题的病根）从此开跑即暴露；删除件也在实况面（清单
      漏报删除同样是清单不完整），但不产 scp 行；
  二、多件（清单多一件）：声明面有而实况面无 → 红——报告清单抄了 HEAD 里没有
      的件即红；
  三、路径机械推导：目标路径一律＝<dest-root>/<相对路径>（posix 规范形），
      **禁手拼目录前缀**（节律·九③实锤：拼成 runtime/runtime/… 而 12 件一个没
      传上）；项带显式目标而与推导不合 → 红；相对路径形不合（绝对路径／含 ..
      ／含反斜杠／非规范形）→ 红；
  四、工作区＝HEAD：在场件逐件比对工作区文件 md5 与 HEAD blob md5（git show
      HEAD:<路径>）——工作区与 HEAD 不符即红（b50 先例「自 HEAD 取件、逐件 md5
      对证一致后才传」的机械化）；已删件在工作区复现 → 红。

输出（对表绿才有，确定性、无时间戳无随机）：
  · scp 清单：每件一行 `scp "<仓根>/<相对路径>" "<目标路径>"`；
  · md5 校验清单：每件一行 `<md5>  <相对路径>`（传后远端 md5 对表用）；
  · --emit 落盘一份（缺省不落盘），stdout 照出。

来历（FB-003）：批50 漏 4 件钉面考题＋批㊿/b51 两例清单与实况不合停机——三实锤
同根＝同步面声明住散文无机械对表。本件＝「同步面声明数据化」的工程先行（先码后
法挂黄牌，公式候选候后续批按 intake 入册）；证据档 experiments/exp-sync-manifest-
EVIDENCE.md，反馈项 core/law/feedback-queue.ndjson FB-003。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import subprocess
import sys
from pathlib import Path

TOOL = "sync-manifest"
ARROW = "->"


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def run_git(root: Path, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args],
                          capture_output=True, text=True)


def run_git_bytes(root: Path, args: list[str]) -> subprocess.CompletedProcess:
    """二进制面（git show 出 blob 原字节——文本面会折损 CRLF／二进制件）。"""
    return subprocess.run(["git", "-C", str(root), *args],
                          capture_output=True)


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def parse_manifest(text: str) -> tuple[dict[str, str | None], list[str]]:
    """清单件 → ({相对路径: 显式目标或 None}, 形不合问题表)。"""
    declared: dict[str, str | None] = {}
    problems: list[str] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        rel, arrow, explicit = line.partition(ARROW)
        rel = rel.strip()
        explicit = explicit.strip() if arrow else None
        bad = relpath_problems(rel)
        if bad:
            problems.append(f"清单第 {lineno} 行相对路径形不合：{bad}（{rel!r}）")
            continue
        if rel in declared:
            problems.append(f"清单第 {lineno} 行重复声明 {rel!r}")
            continue
        declared[rel] = explicit
    return declared, problems


def relpath_problems(rel: str) -> str:
    if not rel:
        return "空路径"
    if rel.startswith("/"):
        return "绝对路径（须仓内相对路径）"
    if "\\" in rel:
        return "含反斜杠（须正斜杠相对路径）"
    if ".." in rel.split("/"):
        return "含 ..（禁越出仓根）"
    if posixpath.normpath(rel) != rel:
        return f"非规范形（应为 {posixpath.normpath(rel)!r}）"
    return ""


def derive_target(dest_root: str, rel: str) -> str:
    """目标路径机械推导：dest_root/rel 的 posix 规范形——禁手拼前缀。"""
    return posixpath.normpath(posixpath.join(dest_root, rel))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=TOOL, add_help=False)
    ap.add_argument("root")
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--dest-root", default="/srv/siagent/sync")
    ap.add_argument("--emit")
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return emit("usage", f"{TOOL}.py <仓根> --baseline <ref> --manifest <清单件>"
                             " [--dest-root <目标根>] [--emit <出清单件>]", 2)

    root = Path(args.root).resolve()
    if not root.is_dir():
        return emit("usage", f"仓根不在场：{root}", 2)
    mpath = Path(args.manifest)
    if not mpath.is_file():
        return emit("usage", f"清单件不在场：{args.manifest}", 2)

    # 实况面：git diff --name-only baseline..HEAD（失败关闭，不猜）
    head_proc = run_git(root, ["rev-parse", "HEAD"])
    if head_proc.returncode != 0:
        return emit("refused", f"git rev-parse HEAD 失败：{head_proc.stderr.strip()}", 2)
    head = head_proc.stdout.strip()
    base_proc = run_git(root, ["cat-file", "-e", f"{args.baseline}^{{commit}}"])
    if base_proc.returncode != 0:
        return emit("refused", f"基线 {args.baseline!r} 不是仓内提交（失败关闭）", 2)
    diff_proc = run_git(root, ["diff", "--name-only", f"{args.baseline}..HEAD"])
    if diff_proc.returncode != 0:
        return emit("refused", f"git diff 失败：{diff_proc.stderr.strip()}", 2)
    actual = sorted({ln.strip() for ln in diff_proc.stdout.splitlines() if ln.strip()})
    # 实况面二分：HEAD 树里在场的（要传）与被删的（不产 scp，但清单必须照报——
    # 报告漏报删除同样是清单不完整）。
    present: list[str] = []
    deleted: list[str] = []
    for rel in actual:
        exists = run_git(root, ["cat-file", "-e", f"HEAD:{rel}"]).returncode == 0
        (present if exists else deleted).append(rel)

    declared, problems = parse_manifest(mpath.read_text(encoding="utf-8"))

    missing = [p for p in actual if p not in declared]          # 查一：缺件
    extra = sorted(p for p in declared if p not in actual)      # 查二：多件
    for p in missing:
        problems.append(f"清单少一件：HEAD diff 有而清单无——{p}")
    for p in extra:
        problems.append(f"清单多一件：清单有而 HEAD diff 无——{p}")

    # 查三：目标路径机械推导（显式目标仅供对表，与推导不合即红）
    targets: dict[str, str] = {}
    for rel in sorted(declared):
        derived = derive_target(args.dest_root, rel)
        targets[rel] = derived
        explicit = declared[rel]
        if explicit is not None and posixpath.normpath(explicit) != derived:
            problems.append(f"目标路径拼接错：显式目标 {explicit!r} ≠ 机械推导 "
                            f"{derived!r}（目标一律＝<dest-root>/<相对路径>，禁手拼前缀）")

    # 查四：工作区＝HEAD（绿面才查得出 md5；逐件点名；删件复现＝红）
    md5s: dict[str, str] = {}
    if not problems:
        for rel in present:
            blob = run_git_bytes(root, ["show", f"HEAD:{rel}"])
            work = root / rel
            if blob.returncode != 0 or not work.is_file():
                problems.append(f"工作区≠HEAD：{rel}（HEAD blob 或工作区文件缺席）")
                continue
            m_work = md5_bytes(work.read_bytes())
            if m_work != md5_bytes(blob.stdout):
                problems.append(f"工作区≠HEAD：{rel}（工作区 md5 与 HEAD blob 不符——"
                                f"先提交或还原再传）")
            else:
                md5s[rel] = m_work
        for rel in deleted:
            if (root / rel).exists():
                problems.append(f"工作区≠HEAD：{rel}（HEAD 已删而工作区复现——"
                                f"先清理再传）")

    detail: dict = {"repo": str(root), "head": head[:12], "baseline": args.baseline,
                    "dest_root": args.dest_root, "declared": len(declared),
                    "actual": len(actual), "present": len(present),
                    "deleted": deleted, "missing": missing, "extra": extra,
                    "problems": problems}
    if problems:
        for p in problems:
            print(f"  [RED] {p}")
        return emit("reject", detail, 1)

    scp_lines = [f'scp "{root / rel}" "{targets[rel]}"' for rel in present]
    md5_lines = [f"{md5s[rel]}  {rel}" for rel in present]
    print(f"  对表绿：声明面与实况面一致（缺件 0／多件 0／路径全推导／工作区=HEAD；"
          f"在场 {len(present)}／删除 {len(deleted)}——删件不产 scp，清单照报）")
    print("  —— scp 清单 ——")
    for ln in scp_lines:
        print(f"  {ln}")
    print("  —— md5 校验清单（传后远端对表） ——")
    for ln in md5_lines:
        print(f"  {ln}")
    if args.emit:
        out = Path(args.emit)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(scp_lines + ["", "# md5"] + md5_lines) + "\n",
                       encoding="utf-8")
        detail["emit"] = str(out)
    detail["scp"] = scp_lines
    detail["md5"] = md5_lines
    return emit("ok", detail, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
