"""声明检查登记处（claim-checks）——头注里每条承重声明对应一段可执行判据。

被防漂门 py/header_claims.py 消费：core/law/header-claims.toml 里每条 [[claim]] 的
`check` 必须在这里登记，门每次跑都真执行一遍（不跑＝假门）。

约定：
  - 每个检查返回 `(ok: bool, detail: str)`；detail 在失败时写清「哪条断言没兑现」；
  - 坏料全住 tempfile／内存夹具，不碰盘上法册（跑门不改法）；
  - 检查 id 连字符小写、全局唯一；登记即须被 claim 引用（门查「无人引用即红」）。
"""
from __future__ import annotations
import desk_wake as _wake
import ast
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable
import context_assembler as ca
import boot
import desk_gateway  # noqa: E402 总台：起器件子进程一律经它（唤醒上下文由它现建）
TOOL = 'claim-checks'
ROOT = _wake.project_dir(Path(__file__))
RUNTIME_SRC = _wake.path('runtime_sihruntime')
REASON_CODE_LITERAL_RE = 'reason_code["\']?\\s*[:=]\\s*["\']([^"\']+)["\']'
REJECT_RULE_RE = 'raise Reject\\(["\']([A-Z0-9-]+)["\']'
CHECKS: dict[str, tuple[str, Callable[[], tuple[bool, str]]]] = {}

def machine_check(check_id: str, desc: str):
    """登记一个机器检查（重复 id 直接炸——撞名会让两条 claim 悄悄共用一段判据）。"""

    def deco(fn):
        if check_id in CHECKS:
            raise RuntimeError(f'检查 id 重复：{check_id}')
        CHECKS[check_id] = (desc, fn)
        return fn
    return deco

def _load_fixture(mutate=None) -> dict:
    doc = ca._fixture_registry()
    if mutate is not None:
        mutate(doc)
    with tempfile.TemporaryDirectory() as tds:
        return ca.load_registry(ca._write_registry(doc, Path(tds)))

def _load_reject(mutate, needle: str) -> tuple[bool, str]:
    try:
        _load_fixture(mutate)
    except ca.AssembleError as e:
        return (needle in str(e), str(e))
    return (False, '没有拒载（声明无实现＝假门）')

def _assemble(extra=None, mutate_reg=None, share_overrides=None, budget: int=100) -> dict:
    doc = ca._fixture_registry()
    if mutate_reg is not None:
        mutate_reg(doc)
    with tempfile.TemporaryDirectory() as tds:
        td = Path(tds)
        art = td / 'artifacts'
        art.mkdir()
        (art / 'big.txt').write_text('\n'.join((f'line {i}' for i in range(1, 41))), encoding='utf-8')
        reg = ca.load_registry(ca._write_registry(doc, td))
        plan = ca._fixture_plan(budget=budget, extra=extra)
        ca.declare_slots(plan, reg)
        return ca.assemble(plan, reg, art, allow_foreign=True, share_overrides=share_overrides)

def _assemble_reject(extra, needle: str, share_overrides=None) -> tuple[bool, str]:
    try:
        _assemble(extra=extra, share_overrides=share_overrides)
    except ca.AssembleError as e:
        return (needle in str(e), str(e))
    return (False, '没有拒装（声明无实现＝假门）')

@machine_check('locator_derived_at_load', 'id==locator 而 loading≠derived 即整册拒载；保持 derived 则放行')
def locator_derived_at_load() -> tuple[bool, str]:

    def mut(doc):
        next((r for r in doc['kind'] if r['id'] == 'locator'))['loading'] = 'resident'
    ok_neg, detail = _load_reject(mut, 'derived')
    try:
        good = _load_fixture()
        ok_pos = good['kinds']['locator']['loading'] == 'derived'
    except ca.AssembleError as e:
        return (False, f'正例也被拒：{e}')
    return (ok_neg and ok_pos, f'负例＝{detail}；正例 locator=derived')

@machine_check('registry_full_file_hash', '指纹随整份文件字节变：只改注释也换指纹；同文件同文同指纹')
def registry_full_file_hash() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tds:
        path = ca._write_registry(ca._fixture_registry(), Path(tds))
        before = ca.load_registry(path)['version']
        same = ca.load_registry(path)['version']
        path.write_text(path.read_text(encoding='utf-8') + '# 只改注释一个字\n', encoding='utf-8')
        after = ca.load_registry(path)['version']
    ok = before.startswith('ck:') and before == same and (after != before)
    return (ok, f'{before} / 同文 {same} / 只改注释 {after}')

@machine_check('unknown_kind_at_entry', '未声明 kind 在装配入口第一条拒（先于份额覆盖等别的校验）')
def unknown_kind_at_entry() -> tuple[bool, str]:
    ok_neg, detail = _assemble_reject(extra=[{'id': 'mystery', 'kind': 'unknown-kind', 'tokens': 5, 'match': 'hit'}], needle='未在注册表声明', share_overrides={'charter': 2.0})
    return (ok_neg, detail)

@machine_check('verify_structural_only', 'verify 只验闭集与 untrusted≠none；按值执行的复核确实不存在')
def verify_structural_only() -> tuple[bool, str]:

    def bad_verify(doc):
        doc['kind'][0]['verify'] = 'bogus'

    def none_untrusted(doc):
        next((r for r in doc['kind'] if r['id'] == 'tool-result'))['verify'] = 'none'
    ok_a, d_a = _load_reject(bad_verify, 'verify')
    ok_b, d_b = _load_reject(none_untrusted, 'untrusted')
    try:
        res = _assemble()
        ok_c = any((c['kind'] == 'charter' for c in res['sections']))
    except ca.AssembleError as e:
        return (False, f'正例被拒：{e}')
    return (ok_a and ok_b and ok_c, f'坏 verify＝{d_a}；untrusted+none＝{d_b}；正例装入＝{ok_c}')

@machine_check('drop_summarize_is_plain_drop', 'drop=summarize 超份额时直接丢（留 policy=summarize），不生成摘要')
def drop_summarize_is_plain_drop() -> tuple[bool, str]:

    def mut(doc):
        next((r for r in doc['kind'] if r['id'] == 'snippet'))['drop'] = 'summarize'
    res = _assemble(mutate_reg=mut, extra=[{'id': 'b.py#1-3', 'kind': 'snippet', 'tokens': 35, 'match': 'hit', 'source': 'b.py', 'content': 'y', 'version': 'v1'}])
    drop = next((d for d in res['dropped'] if d['id'] == 'b.py#1-3'), None)
    ok = drop is not None and drop['policy'] == 'summarize' and (not any((c['id'] == 'b.py#1-3' for c in res['sections'])))
    return (ok, str(drop))

@machine_check('derived_derivation_shape_only', 'derived 只验 derivation 形；条目内容不校验是否命中 evidence_req')
def derived_derivation_shape_only() -> tuple[bool, str]:
    base = {'id': 'loc-bad', 'kind': 'locator', 'tokens': 10, 'source': 'stack', 'content': 'a.py:sym:1 [1-1] 堆栈命中'}
    ok_a, d_a = _assemble_reject(extra=[dict(base)], needle='CTX-20')
    ok_b, d_b = _assemble_reject(extra=[dict(base, derivation='artifact:xyz.json')], needle='形不合')
    try:
        res = _assemble(budget=2000, extra=[dict(base, id='loc-bogus', content='made/up.py:sym:1 [1-1] 胡说', derivation='ev:round-25')])
        card = next((c for c in res['sections'] if c['id'] == 'loc-bogus'), None)
        ok_c = card is not None and card.get('derivation') == 'ev:round-25'
    except ca.AssembleError as e:
        return (False, f'形合凭据反被拒：{e}')
    return (ok_a and ok_b and ok_c, f'缺凭据＝{d_a}；形不合＝{d_b}；条目未校验仍装入＝{ok_c}')

def _grep(pattern: str) -> list[str]:
    """subprocess 跑 grep 读运行时源码（不 import runtime——零 import 家规）。"""
    proc = subprocess.run(['grep', '-rnoE', pattern, str(RUNTIME_SRC)], capture_output=True, text=True, check=False)
    if proc.returncode not in (0, 1):
        raise RuntimeError(f'grep 跑不了（rc={proc.returncode}）：{proc.stderr[:200]}')
    return [line for line in proc.stdout.splitlines() if line]

def _codes_outside(text: str, closed: set[str]) -> list[str]:
    """给定一段源码，抽出越出闭集的 reason_code 字面量（检测器本体，可单测）。"""
    out = []
    for m in re.finditer(REASON_CODE_LITERAL_RE, text):
        code = m.group(1)
        if code not in closed:
            out.append(code)
    return out

@machine_check('reason_code_literals_in_closed_set', '各发射点的 reason_code 字面量 ∈ 数据件七值闭集；越闭集即红')
def reason_code_literals_in_closed_set() -> tuple[bool, str]:
    """grep 全部发射点 → 逐条对表闭集；另核拒点的 rule 都在数据件对照表里。

    闭集住 core/law/context-kinds.toml [reason_codes]——本检查不自建闭集。
    负例自证：造一个越闭集的字面量，检测器必须抓得到（否则这条检是假门）。
    """
    reg = ca.load_registry(ca.REGISTRY)
    spec = reg['reason_codes']
    closed = set(spec['closed'])
    if not closed:
        return (False, '数据件闭集为空——判据面没了，这条检无从对表')
    hits = _grep(REASON_CODE_LITERAL_RE)
    if not hits:
        return (False, '一个发射点都没扫到——grep 口径失效（防漂门自己瞎了）')
    codes = []
    for line in hits:
        m = re.search(REASON_CODE_LITERAL_RE, line)
        if m:
            codes.append((line, m.group(1)))
    bad = [(where, code) for where, code in codes if code not in closed]
    rules = set()
    for line in _grep(REJECT_RULE_RE):
        m = re.search(REJECT_RULE_RE, line)
        if m:
            rules.add(m.group(1))
    unmapped = sorted((r for r in rules if r not in spec['rule_map']))
    probe = 'x = {"reason_code": "bogus"}'
    probe_cn = 'x = {"reason_code": "胡说八道"}'
    caught = _codes_outside(probe, closed) + _codes_outside(probe_cn, closed)
    ok_probe = caught == ['bogus', '胡说八道']
    ok = not bad and (not unmapped) and ok_probe
    detail = f'发射点字面量 {len(codes)} 处（{len(hits)} 行命中）；越闭集＝{bad[:3]}；拒点 rule {len(rules)} 个、未映射＝{unmapped}；负例自证＝{ok_probe}'
    return (ok, detail)
_SPEND_CHILD = "import json, sys\nfrom types import SimpleNamespace\nsys.path.insert(0, {boot_home!r})\nsys.path.insert(0, {runtime!r})\nfrom sihruntime.tools import Tools\nevents = json.loads(sys.argv[1])\ngw = object.__new__(Tools)\ngw.ledger = SimpleNamespace(events=events)\nprint(gw._spent_tokens('a'))\n"

@machine_check('spent_tokens_sums_ledger', 'AGT-14：花费＝账面实付逐条相加、无自报、无重复计——合成 mini 账本经 subprocess 调 runtime 网关同口径复算（py 不 import runtime——零 import 家规照第 7 检先例）')
def spent_tokens_sums_ledger() -> tuple[bool, str]:
    """合成账本正例绿＋自报篡改负例被钉（执法登记批考题⑥）。

    实付口径照 gateway._spent_tokens（实付制批 2026-11-15 升级）：只认
    model.responded(tokens)／external.called(tokens) 两实付型——model.requested 的
    input_tokens 是估算，出判死面只进预警；spend.total 自报面**不入账**——
    若网关哪天把自报总数当账，本检立即红（这就是「出生绿」的牙）。
    """
    import enforcement_registry as ereg
    events = [{'type': 'model.requested', 'payload': {'actor': 'a', 'input_tokens': 30}}, {'type': 'model.responded', 'payload': {'actor': 'a', 'tokens': 12}}, {'type': 'model.requested', 'payload': {'actor': 'a', 'input_tokens': 8}}, {'type': 'model.responded', 'payload': {'actor': 'a', 'tokens': 5}}, {'type': 'external.called', 'payload': {'actor': 'a', 'tokens': 7}}, {'type': 'model.requested', 'payload': {'actor': 'b', 'input_tokens': 999}}, {'type': 'spend.total', 'payload': {'actor': 'a', 'tokens': 99999}}]
    expected = ereg.sum_events_like_gateway(events, actor='a')
    counterfeit = sum((int(e['payload'].get('tokens', e['payload'].get('input_tokens', 0))) for e in events if e['payload'].get('actor') == 'a'))
    if expected == counterfeit:
        return (False, 'py 侧口径镜与自报面不可分辨（负例失效＝假门）')
    # 子进程**经总台起**（唤醒上下文是进程内状态、不随环境继承——测试件／设备自己
    # 起子进程必然 not_woken：runtime 件在 import 期就要仓根）；总台在子进程里
    # 现建唤醒上下文并给导入面（runtime 树位按键取，不写字面位置）。
    res = desk_gateway.spawn({
        'code': _SPEND_CHILD.format(root=str(ereg.ROOT), runtime=str(_wake.path('engine_runtime')), boot_home=str(Path(boot.__file__).resolve().parent)),
        'argv': [json.dumps(events)],
        'cwd': str(ereg.ROOT),
    })
    code = int(res.get('device_exit_code') or 0)
    stdout = (res.get('streams') or {}).get('stdout', '') or ''
    stderr = (res.get('streams') or {}).get('stderr', '') or ''
    if code != 0:
        return (False, f'网关复算跑不了（rc={code}）：{stderr[-200:]}')
    try:
        got = int(stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return (False, f'网关复算输出读不了：{stdout[-120:]!r}')
    ok = got == expected
    detail = f"合成账本逐条相加＝{expected}；网关 _spent_tokens＝{got}；自报面（99999 当账）＝{counterfeit}——{('一致' if ok else '不一致')}"
    return (ok, detail)
FOREIGN_PY_MODULES = frozenset({'briefing', 'nomenclator', 'voyage'})
FOREIGN_REF_RE = re.compile('sia[-_]harness|bin/(?:sia|components)')
FOREIGN_DEP_RE = re.compile('\\bpath\\s*=')

def _docstring_nodes(tree: ast.AST) -> set[int]:
    """本棵树里**所有 docstring 节点**的 id 集（模块／类／函数的文档串）。

    H-9 声明：「叙述性提及与数据件分类标签不算依赖」（core/law/header-claims.toml
    的 H-9 条；同口径见本检 docstring）。**docstring 是叙述**（散文），不是调用
    ——产品件在文档串里提一句预研仓的先例，不构成依赖。

    判法照 Python 语义：模块／类／函数体的第一条字符串常量语句即 docstring
    （不是「所有字符串常量」——真调用里的字符串常量照旧判红）。
    """
    ids: set[int] = set()

    def mark(body):
        if not body:
            return
        first = body[0]
        if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)):
            ids.add(id(first.value))

    mark(getattr(tree, 'body', []))
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            mark(node.body)
    return ids

def _py_foreign_hits(text: str) -> list[tuple[int, str]]:
    """一段 Python 源码的越界依赖（AST 判 import；字符串常量判仓名／命令路径）。

    **docstring 里的叙述性提及不算**（H-9 声明）：docstring 节点跳过；其余
    字符串常量照旧判（真调用里的命令路径常量仍红）。
    """
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return [(e.lineno or 0, f'解析失败（{e.msg}）——没法证明干净')]
    docstrings = _docstring_nodes(tree)
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split('.')[0] in FOREIGN_PY_MODULES:
                    hits.append((node.lineno, f'import {alias.name}'))
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            root = (node.module or '').split('.')[0]
            if root in FOREIGN_PY_MODULES:
                hits.append((node.lineno, f'from {node.module} import …'))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings:
                continue          # docstring＝叙述性提及（H-9 声明：不连坐）
            m = FOREIGN_REF_RE.search(node.value)
            if m:
                hits.append((node.lineno, f'引用 {m.group(0)}'))
    return hits

def _line_comment_at(code: str) -> int | None:
    """行内 `//` 注释的起点（引号里的 `//` 不算）；没有则 None。"""
    quote = ''
    i = 0
    while i < len(code):
        ch = code[i]
        if quote:
            if ch == '\\':
                i += 2
                continue
            if ch == quote:
                quote = ''
        else:
            if ch in ('"', "'"):
                quote = ch
            elif ch == '/' and code[i + 1:i + 2] == '/':
                return i
        i += 1
    return None

def _code_lines(text: str) -> list[tuple[int, str]]:
    """只给**代码行**（叙述性注释剥掉）：行号＋行文。

    H-9 声明：「叙述性提及…不算依赖」——注释里提一句预研仓的命令路径不是调用。
    Rust 的 `//` 行注释与 `/* … */` 块注释是叙述；引号里的 `//` 不算注释
    （`"http://…"` 照旧是代码）。
    """
    out: list[tuple[int, str]] = []
    in_block = False
    for lineno, raw in enumerate(text.splitlines(), 1):
        code = raw
        if in_block:
            end = code.find('*/')
            if end < 0:
                continue
            code = code[end + 2:]
            in_block = False
        start = code.find('/*')
        if start >= 0:
            end = code.find('*/', start + 2)
            if end < 0:
                code = code[:start]
                in_block = True
            else:
                code = code[:start] + code[end + 2:]
        cut = _line_comment_at(code)
        if cut is not None:
            code = code[:cut]
        if code.strip():
            out.append((lineno, code))
    return out

def _text_foreign_hits(text: str) -> list[tuple[int, str]]:
    """非 Python 源码（.rs／钩子脚本）按**代码行**判仓名与命令路径。

    注释里的叙述性提及不算依赖（H-9 声明）；代码行里的照旧判红。
    """
    hits: list[tuple[int, str]] = []
    for lineno, line in _code_lines(text):
        m = FOREIGN_REF_RE.search(line)
        if m:
            hits.append((lineno, f'引用 {m.group(0)}'))
    return hits

def _toml_foreign_hits(text: str) -> list[tuple[int, str]]:
    """数据件只判 `path = ...` 依赖声明；分类标签不是依赖，不连坐。"""
    hits: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if FOREIGN_DEP_RE.search(line):
            m = FOREIGN_REF_RE.search(line)
            if m:
                hits.append((lineno, f'path 依赖 {m.group(0)}'))
    return hits

def _scan_product_roots(root: Path) -> list[str]:
    """扫产品仓 py/、rust/：返回「文件:行:命中」，空＝干净（二进制件跳过）。

    Rust 的 target／Python 的 __pycache__ 是构建产物；遍历时整棵剪枝，
    既不读产物里的依赖字样，也不把成千上万个产物文件纳入排序面。
    """
    hits: list[str] = []
    for base in ('py', 'rust'):
        paths: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root / base):
            dirnames[:] = sorted((name for name in dirnames if name != '__pycache__' and (not (base == 'rust' and name == 'target'))))
            here = Path(dirpath)
            paths.extend((here / name for name in filenames if (here / name).is_file()))
        for path in sorted(paths):
            try:
                text = path.read_text(encoding='utf-8')
            except (OSError, UnicodeDecodeError):
                continue
            if path.suffix == '.py':
                found = _py_foreign_hits(text)
            elif path.suffix == '.toml':
                found = _toml_foreign_hits(text)
            else:
                found = _text_foreign_hits(text)
            rel = path.relative_to(root)
            hits += [f'{rel}:{line}:{what}' for line, what in found]
    return hits

@machine_check('foreign_dependency_free', '产品边界：py/、rust/ 下代码件不许 import／调用预研件——三个预研模块名、预研仓命令路径、path 依赖声明，出现即红（负例三型自证）')
def foreign_dependency_free(product_hits: list[str] | None=None) -> tuple[bool, str]:
    """RUL product-lab-boundary：产品不 import／不调用／不把预研件当运行时依赖。

    判红口径＝依赖形与调用形（import 语句／仓名或命令路径常量／path 依赖声明）；
    叙述性提及与数据件分类标签不是依赖，不连坐。
    product_hits 由单次门禁调用预扫后注入，供 evaluate／selftest 复用；直接调用本检时
    仍重新扫描，不跨调用缓存。
    负例自证（临时目录三型坏料＋一型正常件，全内存，不碰盘上法源）：三型都必须被抓、
    正常件必须放行——漏抓一型即本检自红。
    """
    hits = _scan_product_roots(ROOT) if product_hits is None else product_hits
    bad_call = 'run(["bin/' + 's' + 'ia"])\n'
    bad_use = 'use sia_' + 'harness::terms;\n'
    with tempfile.TemporaryDirectory() as tds:
        td = Path(tds)
        (td / 'py').mkdir()
        (td / 'rust').mkdir()
        (td / 'py' / 'bad_import.py').write_text('import briefing\n', encoding='utf-8')
        (td / 'py' / 'bad_call.py').write_text(bad_call, encoding='utf-8')
        (td / 'rust' / 'bad_use.rs').write_text(bad_use, encoding='utf-8')
        (td / 'py' / 'good.py').write_text('import json\njson.dumps({})\n', encoding='utf-8')
        # 叙述型坏料：docstring 里提一句预研仓命令路径——**不是依赖**，不得被抓
        (td / 'py' / 'narrative.py').write_text('"""与预研件一致的三条：入口自定位（``bin/sia:9`` 先例）。"""\n', encoding='utf-8')
        probes = _scan_product_roots(td)
    caught_import = any(('import briefing' in p for p in probes))
    caught_call = any(('bin/' in p for p in probes))
    caught_use = any(('sia_' in p for p in probes))
    caught_narrative = any(('narrative.py' in p for p in probes))
    ok_neg = caught_import and caught_call and caught_use and (len(probes) == 3)
    ok_pos = _py_foreign_hits('import json\njson.dumps({})\n') == []
    ok_narrative = (not caught_narrative) and _py_foreign_hits(
        '"""与预研件一致的三条：入口自定位（``bin/sia:9`` 先例）。"""\n') == []
    ok = not hits and ok_neg and ok_pos and ok_narrative
    detail = (f"产品仓 py/、rust/ 代码件命中 {len(hits)} 处"
              f"{('：' + str(hits[:3]) if hits else '')}；负例三型（import／命令路径／use）＝{ok_neg}"
              f"（抓到 {len(probes)} 处）；正常件放行＝{ok_pos}；"
              f"叙述性提及（docstring／注释）不算依赖＝{ok_narrative}")
    return (ok, detail)
