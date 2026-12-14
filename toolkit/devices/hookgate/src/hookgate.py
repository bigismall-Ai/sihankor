"""提交门（第十八道）：GRA-14 执法面的在位检查。

查四件：core.hooksPath 已配指钩子目录；pre-commit 钩子在位且可执行；钩子对当前状态实跑通过；
回执钩子（prepare-commit-msg、pre-push、pre-merge-commit）与两壳共用的八道判据段
gate-checks.sh 同目录在位且可执行（2026-12-12 R476 批／2026-12-13 合并过闸批）。
位置一律经路径源取（`import desk_wake as _wake`、`_wake.path(...)`），不写死位置。
页根注入（R126.1 口径）住本件：页账形态下把法源页根放进钩子进程环境（唯一实现
py/ledger_page_root.py；随附 sh 壳已删，不复活）；环境里已有 SIH_LEDGER_HOME 即照用
（位置旗照既有登记读，R97.4）。无 ts 无随机。退出码 0/1/2 照仓规（末行单行 JSON）。
"""
from __future__ import annotations
import desk_wake as _wake
import json, os, subprocess, sys
from pathlib import Path
ROOT = _wake.project_dir(Path(__file__))
HOOK_KEY = 'file_py_hooks_pre_commit'
PAGE_ROOT_ENV = 'SIH_LEDGER_HOME'


def _page_root_env() -> tuple[dict, list[str]]:
    """页根注入：页账形态取法源页根；旧路形态静默；取不到＝红单（不退旧面）。"""
    problems: list[str] = []
    if str(os.environ.get(PAGE_ROOT_ENV, '') or '').strip():
        return ({}, problems)                      # 调用方已给页根（位置旗照既有登记读）
    # 导入面不自拼布局段：py 面由总台装配后进本进程 sys.path（本件开头 `import desk_wake`
    # 能成即是据），取位一律经路径源／总台装配面（硬编码守门员段拼接不涨）。
    try:
        import ledger_page_root as lpr
        from page_ledger import policy as page_policy
        doc = lpr.load_law_doc()
        mode = page_policy.resolve_mode(policy=doc)
        if not lpr.mode_touches_pages(mode):
            return ({}, problems)                  # 旧路形态：不注入、不报错
        root = lpr.resolve_page_root(doc=doc)
    except Exception as exc:                       # 页账形态下取不到＝红（失败关闭）
        problems.append(f'页根取不到（页账形态）：{exc}')
        return ({}, problems)
    return ({PAGE_ROOT_ENV: str(root)}, problems)


def main(argv: list[str] | None = None) -> int:
    # 问用法（--help／-h，唯一一个参数）只回用法文本、不起在位检查、不写任何文件。
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (['--help'], ['-h']):
        print(json.dumps({'tool': 'hookgate', 'status': 'usage', 'detail': '用法：python3 sih hookgate —— 提交门在位检查（无参数；--help 只显用法）', 'forms_pending': []}, ensure_ascii=False))
        return 2
    problems: list[str] = []
    hooks = subprocess.run(['git', '-C', str(ROOT), 'config', 'core.hooksPath'], capture_output=True, text=True).stdout.strip()
    hook = _wake.path(HOOK_KEY)
    expected = str(hook.parent.relative_to(ROOT))
    if hooks != expected:
        problems.append(f'core.hooksPath 未配（现值 {hooks!r}，期望 {expected!r}）——迁移工序统一重指（现布局：git config core.hooksPath {expected}）')
    if not (hook.exists() and os.access(hook, os.X_OK)):
        problems.append(f'{HOOK_KEY} 指向的钩子件不在位或不可执行（{hook}）')
    # 回执面（2026-12-12 R476 批）：贴回执的 prepare-commit-msg 与验回执的 pre-push
    # 必须与 pre-commit 同目录在位且可执行（Git 按 core.hooksPath 目录找，不需新键）。
    # 合并提交过闸（2026-12-13 批）：pre-merge-commit 与两壳共用的八道判据段 gate-checks.sh
    # 同目录在位（前者须可执行；后者由钩子以 `sh` 调，只须读得到）。
    for name in ('prepare-commit-msg', 'pre-push', 'pre-merge-commit'):
        mate = hook.parent / name
        if not (mate.exists() and os.access(mate, os.X_OK)):
            problems.append(f'回执钩子件 {name} 不在位或不可执行（{mate}）')
    shared = hook.parent / 'gate-checks.sh'
    if not (shared.exists() and os.access(shared, os.R_OK)):
        problems.append(f'八道判据共用段不在位或不可读（{shared}）')
    if not problems:
        extra, page_problems = _page_root_env()
        problems.extend(page_problems)
        if not problems:
            env = dict(os.environ)
            env.update(extra)
            r = subprocess.run([str(hook)], capture_output=True, text=True, cwd=str(ROOT), env=env)
            if r.returncode != 0:
                problems.append('钩子实跑红：' + (r.stdout.strip() or r.stderr.strip())[-200:])
    print(json.dumps({'tool': 'hookgate', 'status': 'ok' if not problems else 'reject', 'detail': problems, 'forms_pending': []}, ensure_ascii=False))
    return 0 if not problems else 1


if __name__ == '__main__':
    sys.exit(main())
