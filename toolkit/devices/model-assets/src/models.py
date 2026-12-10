"""模型资产对表（models）——指纹清单总览与全量对表（list／verify）；判据住 core/law/model-assets.toml。"""
import desk_wake as _wake
import argparse
import json
import subprocess
import sys
from pathlib import Path
ROOT = _wake.project_dir(Path(__file__))
sys.path.insert(0, str(_wake.path('toolkit_devices')))
import model_assets as ma
TOOL = 'models'

def _emit(out, status: str, detail) -> None:
    out(json.dumps({'tool': TOOL, 'status': status, 'detail': detail, 'forms_pending': []}, ensure_ascii=False))

def _human_bytes(n) -> str:
    if n is None:
        return '—'
    size = float(n)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{int(size)}{unit}' if unit == 'B' else f'{size:.1f}{unit}'
        size /= 1024
    return f'{size:.1f}GB'

#: 模型库位的**逻辑键**（R222：按键取现位，不数父目录）——git 在册面按这个前缀列。
#: 搬家把 models/ 搬去了 engine/models/，写死老前缀＝在册面恒空。
MODELS_DIR_KEY = 'engine_models'

def _git_ls_files() -> set[str] | None:
    """git 在册面（模型库前缀＝键 ``engine_models`` 的现位）；git 不可用＝None（如实报，不冒充）。"""
    prefix = _wake.rel(MODELS_DIR_KEY)
    try:
        proc = subprocess.run(['git', 'ls-files', prefix + '/'], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return {line.strip() for line in proc.stdout.splitlines() if line.strip()}

def _overview(law, root) -> list[dict]:
    return ma.verify_all(law, root=root)

def _cmd_list(args, out) -> int:
    law = ma.load_law(args.law)
    rows = _overview(law, args.root)
    out(f"模型资产总览（清单 {law['path'].name}｜根 {args.root}）：{len(rows)} 件")
    bad = 0
    for row in rows:
        mark = row['status']
        if mark != law['outcomes']['ok']:
            bad += 1
        git = '进git' if any((a['role'] == row['role'] and a['in_git'] for a in law['assets'])) else '大件'
        out(f"  {row['role']:<20} {mark:<6} {git:<4} {_human_bytes(row['bytes']):>10}  {row['path']}")
    out(f"对表：{len(rows) - bad}/{len(rows)} 件 {law['outcomes']['ok']}（红 {bad}——{law['outcomes']['missing']}/{law['outcomes']['mismatch']}点名见 verify）")
    _emit(out, 'ok' if bad == 0 else 'reject', {'total': len(rows), 'bad': bad, 'statuses': {s: sum((1 for r in rows if r['status'] == s)) for s in law['statuses']}})
    return 0

def _cmd_verify(args, out) -> int:
    law = ma.load_law(args.law)
    rows = _overview(law, args.root)
    ok_value = law['outcomes']['ok']
    bad_rows = [r for r in rows if r['status'] != ok_value]
    out(f"模型资产全量对表（清单 {law['path'].name}｜根 {args.root}）：")
    for row in bad_rows:
        detail = f"——{row['detail']}" if row['detail'] else ''
        out(f"  红 {row['role']}：{row['status']}{detail}（{row['path']}）")
    git_face = None
    git_problems: list[str] = []
    if Path(args.law).resolve() == ma.DEFAULT_LAW.resolve():
        git_face = _git_ls_files()
    if Path(args.law).resolve() != ma.DEFAULT_LAW.resolve():
        out('  git 面跳过（非仓内清单——夹具/外根面）')
    elif git_face is None:
        out('  git 面不可用（git ls-files 不可跑——如实记，不算绿不算红）')
    else:
        expected = {a['path'] for a in law['assets'] if a['in_git']}
        extra = sorted(git_face - expected)
        missing = sorted(expected - git_face)
        for rel in extra:
            git_problems.append(f'git 在册但清单白名单外：{rel}')
        for rel in missing:
            git_problems.append(f'清单白名单件不在 git：{rel}')
        for line in git_problems:
            out(f'  红 {line}')
    out(f"对表：{len(rows) - len(bad_rows)}/{len(rows)} 件 {ok_value}｜git 面 {('绿' if git_face is not None and (not git_problems) else '红' if git_face is not None else '—')}")
    red = len(bad_rows) + len(git_problems)
    _emit(out, 'ok' if red == 0 else 'reject', {'total': len(rows), 'bad': len(bad_rows), 'git_face': None if git_face is None else {'listed': len(git_face), 'problems': len(git_problems)}, 'red_roles': [r['role'] for r in bad_rows]})
    return 0 if red == 0 else 1

def main(argv: list[str] | None=None, out=None) -> int:
    """CLI 入口（out 可注入——测试与脚本都能接住输出）。"""
    writer = out if out is not None else lambda line: print(line)
    parser = argparse.ArgumentParser(prog='sih models', description='模型资产对表：指纹清单总览与全量对表')
    sub = parser.add_subparsers(dest='op', required=True)
    for name, help_text in (('list', '清单总览：角色/在位/大小/指纹符不符合'), ('verify', '全量对表，红点名缺件与指纹不符件')):
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument('--law', default=str(ma.DEFAULT_LAW), help='指纹清单路径（缺省 core/law/model-assets.toml）')
        sp.add_argument('--root', default=None, help='models 根（缺省＝SIH_MODELS_ROOT env＞仓根）')
    args = parser.parse_args(argv)
    try:
        law = ma.load_law(args.law)
    except ma.ModelAssetError as exc:
        writer(f'清单拒载（fail-closed）：{exc}')
        _emit(writer, 'reject', {'error': str(exc)})
        return 2
    args.root = Path(args.root) if args.root else ma.models_root(law)
    handler = {'list': _cmd_list, 'verify': _cmd_verify}.get(args.op)
    if handler is None:
        parser.print_help(writer)
        return 2
    try:
        return handler(args, writer)
    except ma.ModelAssetError as exc:
        writer(f'对表红（fail-closed）：{exc}')
        _emit(writer, 'reject', {'error': str(exc)})
        return 2
if __name__ == '__main__':
    sys.exit(main())
