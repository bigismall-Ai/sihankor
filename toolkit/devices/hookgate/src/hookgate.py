"""提交门（第十六道）：GRA-14 执法面的在位检查。
查三件：hooksPath 已配指 py/hooks；pre-commit 钩子在位且可执行；钩子对当前状态实跑通过。
无 ts 无随机。退出码 0/1/2 照仓规。"""
from __future__ import annotations
import desk_wake as _wake
import json, os, subprocess, sys
from pathlib import Path
from boot import repo_root as _repo_root
ROOT = _repo_root(Path(__file__))
HOOK_KEY = 'file_py_hooks_pre_commit'

def main() -> int:
    problems = []
    hooks = subprocess.run(['git', '-C', str(ROOT), 'config', 'core.hooksPath'], capture_output=True, text=True).stdout.strip()
    hook = _wake.path(HOOK_KEY)
    expected = str(hook.parent.relative_to(ROOT))
    if hooks != expected:
        problems.append(f'core.hooksPath 未配（现值 {hooks!r}，期望 {expected!r}）——迁移工序统一重指（现布局：git config core.hooksPath {expected}）')
    if not (hook.exists() and os.access(hook, os.X_OK)):
        problems.append(f'{HOOK_KEY} 指向的钩子件不在位或不可执行（{hook}）')
    if not problems:
        r = subprocess.run([str(hook)], capture_output=True, text=True, cwd=str(ROOT))
        if r.returncode != 0:
            problems.append('钩子实跑红：' + r.stdout.strip()[-200:])
    print(json.dumps({'tool': 'hookgate', 'status': 'ok' if not problems else 'reject', 'detail': problems, 'forms_pending': []}, ensure_ascii=False))
    return 0 if not problems else 1
if __name__ == '__main__':
    sys.exit(main())
