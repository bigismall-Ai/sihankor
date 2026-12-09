#!/usr/bin/env python3
"""提交门（第十六道）：GRA-14 执法面的在位检查。
查三件：hooksPath 已配指 py/hooks；pre-commit 钩子在位且可执行；钩子对当前状态实跑通过。
无 ts 无随机。退出码 0/1/2 照仓规。"""
from __future__ import annotations
import json, os, subprocess, sys
from pathlib import Path

from boot import paths as _paths, repo_root as _repo_root  # noqa: E402 唯一 bootstrap（根与逻辑键）

ROOT = _repo_root(Path(__file__))
PATHS = _paths(ROOT)

#: 钩子件的登记键——**期望位按键取**（R114.3）：现位＝py/hooks/pre-commit；
#: 目标位＝toolkit/devices/hookgate/hooks/pre-commit。两种布局下都由键表说。
HOOK_KEY = "file_py_hooks_pre_commit"


def main() -> int:
    problems = []
    hooks = subprocess.run(["git", "-C", str(ROOT), "config", "core.hooksPath"],
                           capture_output=True, text=True).stdout.strip()
    hook = PATHS.get(HOOK_KEY)
    # 期望的 hooksPath 值＝钩子件登记位相对仓根的那一段（现布局＝py/hooks）。
    expected = str(hook.parent.relative_to(ROOT))
    if hooks != expected:
        problems.append(f"core.hooksPath 未配（现值 {hooks!r}，期望 {expected!r}）——"
                        f"迁移工序统一重指（现布局：git config core.hooksPath {expected}）")
    if not (hook.exists() and os.access(hook, os.X_OK)):
        problems.append(f"{HOOK_KEY} 指向的钩子件不在位或不可执行（{hook}）")
    if not problems:
        r = subprocess.run([str(hook)], capture_output=True, text=True, cwd=str(ROOT))
        if r.returncode != 0:
            problems.append("钩子实跑红：" + r.stdout.strip()[-200:])
    print(json.dumps({"tool": "hookgate", "status": "ok" if not problems else "reject",
                      "detail": problems, "forms_pending": []}, ensure_ascii=False))
    return 0 if not problems else 1
if __name__ == "__main__":
    sys.exit(main())
