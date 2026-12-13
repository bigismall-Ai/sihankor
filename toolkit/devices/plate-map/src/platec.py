"""铭牌索引（platec）——把 device-plates.toml 映射成只读索引，机器维护；`--cards` 设备判重门：新设备必有卡、卡对得上代码、身份不重；`--draft`／`--draft-all` 从代码起草设备卡

用法：
    python3 sih plate-map --write             # 重生成 generated/model/plate-map.tsv
    python3 sih plate-map --check             # 新鲜度＋落点＋裁定＋impl＋改牌门（门禁用）
    python3 sih plate-map --staged            # 只判暂存面：改牌必挂同笔已签裁定＋索引新鲜（pre-commit 用）
    python3 sih plate-map --cards             # 设备判重门：设备卡必在、必读、必不重（全量）
    python3 sih plate-map --cards --staged    # 设备判重门只判本笔索引树（pre-commit 第八道用）
    python3 sih plate-map --cards --family <设备名>  # 列同口家族（造件前查重；只列不判）
    python3 sih plate-map --cards --draft <设备名>   # 从代码＋登记册起草该设备的设备卡草稿（stdout）
    python3 sih plate-map --cards --draft-all <输出目录>  # 给基线 [cardless] 每台各出一份草稿（输出目录在仓外）
    python3 sih plate-map --selftest          # 负例自检（坏 impl／未签裁定／缺字段／锚点空／改牌无裁定／陈旧＋设备判重十二型＋起草器四型）
退出码：0＝绿/已写；1＝有红；2＝用法错。

判据：
  · 声明面＝core/law/plates/<id>.toml（一设备一卡，人写）；聚合面 device-plates.toml 由本件生成，
    与卡不一致即红（RUL plate-cards）；
  · 每张牌必有 id／sig／spec／prov／ruling／impl／spec_sections；
  · impl 形如 `<仓内相对路径>:<符号>`，文件存在、符号在该文件里真实存在（Python 走 AST）；
  · ruling 指向 core/law/rulings/<slug>.md 且已签发；prov 指向的裁定同样已签；
  · spec_sections 的每个锚点必须是所挂裁定里真实存在的 `## <锚点>、…` 章节；
  · 索引＝机器生成，手改即红（新鲜度）；
  · 改铭牌表必挂裁定（判据住 core/law/plate-policy.toml，RUL plate-change-guard）：
    同笔提交里须有新增/修改且已签发的裁定，且该裁定是登记门治理裁定或被某张牌引用。
"""
from __future__ import annotations
import desk_wake as _wake
import ast
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
sys.path.insert(0, str(_wake.path_join('toolkit_devices', 'plate-map', 'src')))
ROOT = _wake.project_dir(Path(__file__))
PLATES = _wake.path_join('core_law', 'device-plates.toml')
PLATES_DIR = _wake.path_join('core_law', 'plates')
KEY_ORDER = ('id', 'impl', 'spec_sections', 'watch', 'sig', 'spec', 'prov', 'ruling')
RULINGS = _wake.path_join('core_law', 'rulings')
MAP = _wake.path_join('generated', 'model', 'plate-map.tsv')
POLICY = _wake.path_join('core_law', 'plate-policy.toml')
TOOL = 'plate-map'
REQUIRED = ('id', 'sig', 'spec', 'prov', 'ruling', 'impl', 'spec_sections')
SLUG = re.compile('^[a-z0-9][a-z0-9-]*$')
HEADER = 'id\timpl\truling\tprov\tsig_sha16\tspec_sha16\tspec_sections\twatch'

def emit(status: str, detail, code: int) -> int:
    print(json.dumps({'tool': TOOL, 'status': status, 'detail': detail, 'forms_pending': []}, ensure_ascii=False))
    return code

def sha16(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]

def signed(p: Path) -> bool:
    if not p.is_file():
        return False
    text = p.read_text(encoding='utf-8')
    head = text.splitlines()[0] if text else ''
    return not head.rstrip().endswith('（待签）')

def symbols_in(path: Path) -> set[str] | None:
    if path.suffix != '.py':
        return None
    tree = ast.parse(path.read_text(encoding='utf-8'))
    out: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    out.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
    return out

def headings(text: str) -> list[str]:
    return [ln[3:].strip() for ln in text.splitlines() if ln.startswith('## ')]

def anchor_hits(anchor: str, heads: list[str]) -> bool:
    pat = re.compile(f'^{re.escape(anchor)}([、．.:：\\s]|$)')
    return any((pat.match(h) for h in heads))

def section_problems(pid: str, secs, ruling_path: Path) -> list[str]:
    if not isinstance(secs, list) or not secs or (not all((isinstance(s, str) and s.strip() for s in secs))):
        return [f'铭牌 {pid} 的 spec_sections 须为非空字符串列表，收到 {secs!r}']
    heads = headings(ruling_path.read_text(encoding='utf-8')) if ruling_path.is_file() else []
    if not heads:
        return [f'铭牌 {pid} 的 spec_sections 无处可锚：裁定 {ruling_path.name} 无章节']
    return [f'铭牌 {pid} 的 spec_sections 锚点 {s.strip()!r} 不在裁定 {ruling_path.name} 的章节里' for s in secs if not anchor_hits(s.strip(), heads)]

def row_problems(row: dict, root: Path=ROOT, rulings: Path=RULINGS) -> list[str]:
    pid = row.get('id', '?')
    problems = []
    missing = [f for f in REQUIRED if not str(row.get(f, '')).strip()]
    if missing:
        return [f'铭牌 {pid} 缺字段 {missing}']
    impl = str(row['impl'])
    path_s, sep, sym = impl.rpartition(':')
    if not sep or not path_s or (not sym):
        return [f'铭牌 {pid} 的 impl 须为 <路径>:<符号>，收到 {impl!r}']
    p = root / path_s
    if not p.is_file():
        return [f'铭牌 {pid} 的 impl 文件不存在：{path_s}']
    names = symbols_in(p)
    if names is not None and sym not in names:
        return [f'铭牌 {pid} 的 impl 符号 {sym} 不在 {path_s} 顶层']
    if not SLUG.fullmatch(str(row['ruling'])):
        problems.append(f"铭牌 {pid} 的 ruling 不是合法 slug：{row['ruling']!r}")
    rp = rulings / f"{row['ruling']}.md"
    if not rp.is_file():
        problems.append(f'铭牌 {pid} 的 ruling 不在场：{rp.name}')
    elif not signed(rp):
        problems.append(f'铭牌 {pid} 的 ruling 未签发：{rp.name}')
    else:
        problems += section_problems(pid, row.get('spec_sections'), rp)
    prov = Path(str(row['prov']))
    if not prov.is_absolute():
        prov = root / prov
    if not prov.is_file():
        problems.append(f"铭牌 {pid} 的 prov 不在场：{row['prov']}")
    elif prov.is_relative_to(rulings) and (not signed(prov)):
        problems.append(f'铭牌 {pid} 的 prov 未签发：{prov.name}')
    return problems

def render(rows: list[dict], root: Path=ROOT, rulings: Path=RULINGS) -> tuple[str, list[str]]:
    problems: list[str] = []
    lines = [HEADER]
    seen: set[str] = set()
    for row in sorted(rows, key=lambda r: str(r.get('id', ''))):
        pid = str(row.get('id', ''))
        if pid in seen:
            problems.append(f'铭牌 id 重复：{pid}')
        seen.add(pid)
        problems += row_problems(row, root=root, rulings=rulings)
        secs = row.get('spec_sections')
        secs_s = ','.join(secs) if isinstance(secs, list) else str(secs or '')
        lines.append('\t'.join([pid, str(row.get('impl', '')), str(row.get('ruling', '')), str(row.get('prov', '')), sha16(str(row.get('sig', ''))), sha16(str(row.get('spec', ''))), secs_s, str(row.get('watch', ''))]))
    return ('\n'.join(lines) + '\n', problems)

def tval(v) -> str:
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return '[' + ', '.join((tval(x) for x in v)) + ']'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return repr(v)
    raise TypeError(f'铭牌卡字段类型不支持：{type(v).__name__}')

def render_aggregate(rows: list[dict], head: str) -> str:
    """卡（声明面）→ 聚合面（生成物）：按 id 排序、键序固定，同料同字节。"""
    out = [head.rstrip('\n'), '']
    for row in sorted(rows, key=lambda r: str(r.get('id', ''))):
        out.append('[[plate]]')
        keys = [k for k in KEY_ORDER if k in row] + [k for k in row if k not in KEY_ORDER]
        out += [f'{k} = {tval(row[k])}' for k in keys]
        out.append('')
    return '\n'.join(out)

def load_card_rows(root: Path=ROOT) -> list[dict]:
    """读声明面：core/law/plates/*.toml（一设备一卡）。"""
    rows: list[dict] = []
    for f in sorted(root.joinpath(_wake.rel('core_law', 'plates')).glob('*.toml')):
        rows += tomllib.loads(f.read_text(encoding='utf-8')).get('plate', [])
    return rows

def plate_head(root: Path=ROOT) -> str:
    p = root.joinpath(_wake.rel('core_law', 'plates', '_head.txt'))
    return p.read_text(encoding='utf-8') if p.is_file() else ''

def load_rows(path: Path | None=None) -> list[dict]:
    """读聚合面（生成物）——消费方与新鲜度对照用；源始终是 plates/ 卡。"""
    p = path or PLATES
    doc = tomllib.loads(p.read_text(encoding='utf-8'))
    return doc.get('plate', [])

def load_policy(root: Path=ROOT) -> dict:
    p = root.joinpath(_wake.rel('core_law', 'plate-policy.toml'))
    if not p.is_file():
        return {}
    return tomllib.loads(p.read_text(encoding='utf-8')).get('plate', {})

def changed_files(cwd: Path, rev: str | None) -> list[str] | None:
    """rev=None → 暂存面；rev='HEAD' → 该提交的改动。非 git 面或 git 失败 → None（跳过）。"""
    args = ['git', '-C', str(cwd)]
    if rev is None:
        args += ['diff', '--cached', '--name-only', '--diff-filter=ACMR']
    else:
        args += ['show', '--pretty=format:', '--name-only', '--diff-filter=ACMR', rev]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        return None
    return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]

def authority_findings(cwd: Path=ROOT, rev: str | None=None) -> list[str]:
    """改牌必挂裁定：改登记表的那一笔，须同笔带已签发裁定（治理裁定或某张牌引用者）。"""
    policy = load_policy(cwd)
    if not policy.get('change_requires_ruling', True):
        return []
    register = str(policy.get('register', _wake.rel('core_law', 'plates')))
    names = changed_files(cwd, rev)
    if names is None:
        return []
    reg_dir = register.rstrip('/')
    hit = any((n.startswith(reg_dir + '/') for n in names)) if (cwd / reg_dir).is_dir() else register in names
    if not hit:
        return []
    where = '暂存面' if rev is None else f'{rev} 提交'
    changed_rulings = [n for n in names if n.startswith(_wake.rel('core_law', 'rulings') + '/') and n.endswith('.md')]
    signed_changed = [n for n in changed_rulings if signed(cwd / n)]
    if not signed_changed:
        return [f'{where}改了 {register} 却没带同笔已签发裁定（RUL plate-authority §四：改牌必挂裁定）']
    refs = {str(r.get('ruling')) for r in load_card_rows(cwd)}
    allowed = set(map(str, policy.get('governing_rulings', []))) | refs
    slugs = [Path(n).stem for n in signed_changed]
    if not any((s in allowed for s in slugs)):
        return [f'{where}改了 {register}，但同笔裁定 {slugs} 既不是登记门治理裁定、也不被任何铭牌引用（RUL plate-change-guard）']
    return []

def map_path_for(root: Path=ROOT) -> Path:
    return root / str(load_policy(root).get('map', _wake.rel('generated', 'model', 'plate-map.tsv')))

def parts(root: Path=ROOT, map_path: Path | None=None, rev: str | None='HEAD') -> tuple[list[str], bool, bool, str]:
    """（语义红单，索引新鲜，聚合面新鲜，索引正文）——语义与新鲜度分开，--write 只认语义。"""
    map_path = map_path or map_path_for(root)
    rows = load_card_rows(root)
    text, problems = render(rows, root=root, rulings=root.joinpath(_wake.rel('core_law', 'rulings')))
    problems += authority_findings(cwd=root, rev=rev)
    fresh = map_path.is_file() and map_path.read_text(encoding='utf-8') == text
    agg = root.joinpath(_wake.rel('core_law', 'device-plates.toml'))
    agg_ok = agg.is_file() and agg.read_text(encoding='utf-8') == render_aggregate(rows, plate_head(root))
    return (problems, fresh, agg_ok, text)

def check(path: Path | None=None, map_path: Path | None=None, root: Path=ROOT, rev: str | None='HEAD') -> tuple[list[str], bool, str]:
    problems, fresh, agg_ok, text = parts(root=root, map_path=map_path, rev=rev)
    if not agg_ok:
        problems.append('聚合面 core/law/device-plates.toml 与铭牌卡不一致（重跑 platec --write）')
    return (problems, fresh, text)

def main(argv: list[str]) -> int:
    args = set(argv)
    if '--draft' in args or '--draft-all' in args:
        import card_draft
        return card_draft.main(argv)
    if '--cards' in args or '--family' in args:
        import device_cards
        return device_cards.main(argv)
    if '--selftest' in args:
        return selftest()
    if '--write' in args:
        problems, _fresh, _agg_ok, text = parts()
        if problems:
            for p in problems:
                print(f'  [RED] {p}')
            return emit('reject', problems, 1)
        out = map_path_for(ROOT)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding='utf-8')
        agg = ROOT.joinpath(_wake.rel('core_law', 'device-plates.toml'))
        agg.write_text(render_aggregate(load_card_rows(ROOT), plate_head(ROOT)), encoding='utf-8')
        print(f'  已生成 {out.relative_to(ROOT)}＋{agg.relative_to(ROOT)}（{len(text.splitlines()) - 1} 张牌）')
        return emit('ok', {'map': str(out.relative_to(ROOT))}, 0)
    if '--check' in args:
        problems, fresh, _text = check()
        for p in problems:
            print(f'  [RED] {p}')
        if not fresh:
            problems.append('铭牌索引不新鲜（重跑 platec --write）')
            print('  [RED] 铭牌索引不新鲜（重跑 platec --write）')
        if problems:
            return emit('reject', problems, 1)
        n = len(load_card_rows())
        print(f'  铭牌索引与聚合面新鲜｜{n} 张牌｜impl／裁定／出处／锚点全可解')
        return emit('ok', {'rows': n}, 0)
    if '--staged' in args:
        problems, fresh, _text = check(rev=None)
        names = changed_files(ROOT, None) or []
        if any((n.startswith(_wake.rel('core_law', 'plates') + '/') for n in names)) and (not fresh):
            problems.append('改了铭牌表但索引没重生成（重跑 platec --write 并一同暂存）')
        for p in problems:
            print(f'  [RED] {p}')
        if problems:
            return emit('reject', problems, 1)
        print('  暂存面铭牌门绿（改牌则须同笔已签裁定＋索引新鲜）')
        return emit('ok', {'staged': 'plate-authority'}, 0)
    print('用法：platec.py --write | --check | --staged | --cards [--staged] [--family <设备名>] [--draft <设备名>] [--draft-all <输出目录>] | --selftest')
    return emit('usage', 'platec.py --write | --check | --staged | --cards [--staged] [--family <设备名>] [--draft <设备名>] [--draft-all <输出目录>] | --selftest', 2)

def selftest() -> int:
    ok = True

    def rec(name, cond, detail=''):
        nonlocal ok
        ok = ok and bool(cond)
        print(f"  [{('PASS' if cond else 'FAIL')}] {name}" + (f'   ← {detail}' if not cond else ''))
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / 'rulings').mkdir()
        (td / 'mod.py').write_text('def foo():\n    pass\n', encoding='utf-8')
        (td / 'rulings' / 'good.md').write_text('# good\n\n本件已签发。\n\n## 一、判定\n\n- 立。\n\n## 二、设备契约\n\n- 铭牌 x。\n\n来源：自检夹具。\n', encoding='utf-8')
        (td / 'rulings' / 'draft.md').write_text('# draft（待签）\n\n## 一、判定\n\n来源：自检夹具。\n', encoding='utf-8')
        good = {'id': 'x', 'sig': '口：a → b', 'spec': '规格', 'prov': str(td / 'rulings' / 'good.md'), 'ruling': 'good', 'impl': str(td / 'mod.py') + ':foo', 'spec_sections': ['二']}
        rec('正例·impl 符号、已签裁定、锚点在册', not row_problems(dict(good), root=td, rulings=td / 'rulings'))
        bad = dict(good, impl=str(td / 'mod.py') + ':missing')
        rec('负例·impl 符号不存在即红', any(('符号' in x for x in row_problems(bad, root=td, rulings=td / 'rulings'))))
        bad = dict(good, ruling='draft')
        rec('负例·裁定未签发即红', any(('未签发' in x for x in row_problems(bad, root=td, rulings=td / 'rulings'))))
        bad = dict(good)
        bad.pop('impl')
        rec('负例·缺字段即红', any(('缺字段' in x for x in row_problems(bad, root=td, rulings=td / 'rulings'))))
        bad = dict(good, spec_sections=['九'])
        rec('负例·锚点不在裁定章节里即红', any(('锚点' in x for x in row_problems(bad, root=td, rulings=td / 'rulings'))))
        bad = dict(good, spec_sections=[])
        rec('负例·锚点空单即红', any(('spec_sections' in x for x in row_problems(bad, root=td, rulings=td / 'rulings'))))
        text, problems = render([good], root=td, rulings=td / 'rulings')
        rec('正例·索引渲染确定（同料两次同字节）', render([good], root=td, rulings=td / 'rulings')[0] == text and (not problems))
        bad = dict(good, impl=str(td / 'mod.py') + ':missing')
        rec('负例·坏牌进红单', bool(render([bad], root=td, rulings=td / 'rulings')[1]))
        repo = td / 'repo'
        (repo.joinpath(_wake.rel('core_law', 'rulings'))).mkdir(parents=True)
        (repo.joinpath(_wake.rel('core_law', 'plates'))).mkdir(parents=True)
        (repo.joinpath(_wake.rel('dir_core', 'mod.py'))).write_text('def foo():\n    pass\n', encoding='utf-8')
        reg = repo.joinpath(_wake.rel('core_law', 'plates', 'x.toml'))
        agg = repo.joinpath(_wake.rel('core_law', 'device-plates.toml'))
        (repo.joinpath(_wake.rel('core_law', 'plates', '_head.txt'))).write_text('# 夹具头注\n', encoding='utf-8')
        rul = repo.joinpath(_wake.rel('core_law', 'rulings', 'good.md'))
        rul.write_text('# good\n\n本件已签发。\n\n## 一、判定\n\n- 立。\n\n## 二、设备契约\n\n- 铭牌 x。\n\n来源：自检夹具。\n', encoding='utf-8')

        def write_plate(spec: str) -> None:
            reg.write_text(f'[[plate]]\nid = "x"\nimpl = "core/mod.py:foo"\nruling = "good"\nprov = "core/law/rulings/good.md"\nsig = "口：a → b"\nspec = "{spec}"\nspec_sections = ["二"]\n', encoding='utf-8')
            agg.write_text(render_aggregate(load_card_rows(repo), plate_head(repo)), encoding='utf-8')

        def git(*a: str) -> None:
            subprocess.run(['git', '-C', str(repo), '-c', 'commit.gpgsign=false', *a], check=True, capture_output=True, text=True)
        git('init', '-q')
        git('config', 'user.email', 'selftest@example.invalid')
        git('config', 'user.name', 'selftest')
        write_plate('规格一')
        git('add', '-A')
        git('commit', '-qm', 'base')
        rec('正例·基线提交本身不改牌（无裁定要求）', not authority_findings(cwd=repo, rev='HEAD'))
        write_plate('规格二')
        git('add', '-A')
        rec('负例·暂存面改牌无裁定即红', any(('改牌' in x or '裁定' in x for x in authority_findings(cwd=repo, rev=None))))
        git('commit', '-qm', 'plate change without ruling')
        rec('负例·全量面（HEAD 提交）改牌无裁定即红', any(('裁定' in x for x in authority_findings(cwd=repo, rev='HEAD'))))
        write_plate('规格三')
        (repo.joinpath(_wake.rel('core_law', 'rulings', 'other.md'))).write_text('# other\n\n本件已签发。\n\n## 一、判定\n\n- 无关。\n\n来源：自检夹具。\n', encoding='utf-8')
        git('add', '-A')
        rec('负例·同笔裁定不被任何牌引用、也非治理裁定即红', any(('引用' in x for x in authority_findings(cwd=repo, rev=None))))
        (repo.joinpath(_wake.rel('core_law', 'rulings', 'other.md'))).unlink()
        write_plate('规格四')
        rul.write_text(rul.read_text(encoding='utf-8') + '- 改牌附注（同笔裁定）。\n', encoding='utf-8')
        git('add', '-A')
        rec('正例·改牌同笔带该牌所挂已签裁定即绿', not authority_findings(cwd=repo, rev=None))
        git('commit', '-qm', 'plate change with ruling')
        rec('正例·全量面同一笔提交复核也绿', not authority_findings(cwd=repo, rev='HEAD'))
        agg.write_text(agg.read_text(encoding='utf-8').replace('规格四', '规格四·手改'), encoding='utf-8')
        rec('负例·聚合面被手改即红', parts(root=repo)[2] is False)
        write_plate('规格四')
        rec('正例·重渲后聚合面回绿', parts(root=repo)[2] is True)
    import card_draft
    import device_cards
    ok = device_cards.selftest() and ok
    ok = card_draft.selftest() and ok
    print(f"  {('全绿' if ok else '有红')}｜platec 自检")
    return 0 if ok else 1
if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
