"""装载对表闸（layer-loading）——册↔码机器对表（ONT-03「总台独拼」组合声明）。

用法：
    python3 sih layer-loading             # 门面：符号面＋结构面＋见证面
    python3 sih layer-loading --selftest  # 负例自证（内存坏料：册改／码改／见证缺臂必红）
    python3 sih layer-loading --stats     # 读数
退出码：0＝绿；1＝有红；2＝用法错。

判据住 core/law/layer-boundary-loading.toml（符号期望集／AST 锚点／见证两臂），
代码只求值：AST 存在性／形态／计数／先后（结构断言），**判卷零 LLM**。
本闸**只验不改**：不改网关运行时行为，不写任何码面文件。

三面：
  ①符号面——从模型书 layer-boundary.toml 的 ONT-03 expression 机械抽符号集，
    与覆盖面册声明的期望符号集对表（册改了没跟上＝红）。
  ②结构面——每个符号在码侧 runtime/sihruntime/tools.py 有 AST 锚点
    （网关是唯一拼装面、计划元素先过设备域 PLATES 才准拼）。
  ③见证面——同义副本 py/witness/layer-boundary.toml 里 ONT-03 有正反两臂。
"""
from __future__ import annotations
import desk_wake as _wake
import ast
import json
import re
import sys
import tomllib
from pathlib import Path
ROOT = _wake.project_dir(Path(__file__))
LAW_PATH = _wake.path_join('core_law', 'layer-boundary-loading.toml')
CHECK_KEYS: dict[str, set[str]] = {'class': {'kind', 'name'}, 'method': {'kind', 'class', 'name'}, 'param': {'kind', 'class', 'method', 'name'}, 'import': {'kind', 'name'}, 'use': {'kind', 'name', 'in_class', 'in_method', 'min', 'max', 'outside_max'}, 'attr_use': {'kind', 'name', 'in_class', 'in_method', 'min', 'max', 'outside_max'}, 'subscript': {'kind', 'name', 'in_class', 'in_method', 'min', 'max', 'outside_max'}, 'before': {'kind', 'first', 'second', 'in_class', 'in_method'}}
SYMBOL_RE = re.compile('[A-Za-z_][A-Za-z0-9_]*(?:\\.[A-Za-z_][A-Za-z0-9_]*)*')

def emit(status: str, detail, code: int) -> int:
    print(json.dumps({'tool': 'layer-loading', 'status': status, 'detail': detail, 'forms_pending': []}, ensure_ascii=False))
    return code

def load_law(path: Path=LAW_PATH) -> tuple[dict, list[str]]:
    """读覆盖面册（判据面）；段/键闭集缺一即红。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return ({}, [f'装载对表册读不了（fail-closed）：{exc}'])
    schema = doc.get('schema') or {}
    if not isinstance(schema, dict) or not schema.get('version'):
        problems.append('缺 [schema] 段（版本指针）——判据面没了')
    kinds = set(schema.get('check_kinds') or [])
    if not kinds:
        problems.append('[schema].check_kinds 缺（检查型闭集）')
    elif kinds != set(CHECK_KEYS):
        problems.append(f'[schema].check_kinds 与工具实现不闭合：册 {sorted(kinds)}／工具 {sorted(CHECK_KEYS)}')
    for sec in ('book', 'witness_book'):
        block = doc.get(sec)
        if not isinstance(block, dict) or not block.get('path') or (not block.get('fact_id')):
            problems.append(f'缺 [{sec}] 段（册路径＋fact_id）')
    rules = doc.get('rule')
    if not isinstance(rules, list) or not rules:
        problems.append('无 [[rule]] 段（对表规则缺位）')
        return (doc, problems)
    for i, rule in enumerate(rules, start=1):
        tag = f"[[rule]] 第 {i} 条 {rule.get('fact_id', '?')}"
        if not isinstance(rule, dict):
            problems.append(f'{tag} 不是表')
            continue
        extra = set(rule) - {'fact_id', 'semantic_label', 'symbols', 'code', 'mode', 'note', 'checks'}
        if extra:
            problems.append(f'{tag} 多键 {sorted(extra)}')
        if not (isinstance(rule.get('fact_id'), str) and rule['fact_id'].strip()):
            problems.append(f'{tag} 缺 fact_id')
        syms = rule.get('symbols')
        if not (isinstance(syms, list) and syms and all((isinstance(s, str) and s.strip() for s in syms))):
            problems.append(f'{tag} symbols 须是非空字符串数组')
        checks = rule.get('checks')
        if checks is not None and (not isinstance(checks, list)):
            problems.append(f'{tag} checks 须为列表')
            continue
        for j, chk in enumerate(checks or [], start=1):
            ctag = f'{tag} checks[{j}]'
            if not isinstance(chk, dict):
                problems.append(f'{ctag} 不是表')
                continue
            kind = str(chk.get('kind') or '')
            if kind not in CHECK_KEYS:
                problems.append(f'{ctag} kind 越闭集：{kind!r}')
                continue
            extra = set(chk) - CHECK_KEYS[kind]
            if extra:
                problems.append(f'{ctag} 多键 {sorted(extra)}（型 {kind} 键闭集）')
    problems += validate_predicates(doc)
    return (doc, problems)

def extract_symbols(expression: str) -> list[str]:
    """公式 expression 的符号集（机械抽：标识符含点链，去重排序）。"""
    return sorted(set(SYMBOL_RE.findall(str(expression or ''))))

def book_expression(book_text: str, fact_id: str) -> str | None:
    """从模型书正文取某条的 expression（取不到＝None）。"""
    try:
        doc = tomllib.loads(book_text)
    except tomllib.TOMLDecodeError:
        return None
    for rec in doc.get('formula', []) or []:
        if isinstance(rec, dict) and rec.get('fact_id') == fact_id:
            return str(rec.get('expression') or '')
    return None

def _scope_nodes(tree: ast.AST, in_class: str | None, in_method: str | None):
    """作用域内的节点：全文件／class 体／class 内某方法体。"""
    if not in_class and (not in_method):
        yield from ast.walk(tree)
        return
    cls = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == in_class:
            cls = node
            break
    if cls is None:
        return
    if not in_method:
        yield from ast.walk(cls)
        return
    for item in cls.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == in_method:
            yield from ast.walk(item)
            return

def _name_loads(nodes, name: str) -> list[int]:
    """作用域内该名被当作名字引用的行号（Name/Load）。"""
    return sorted((n.lineno for n in nodes if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load)))

def _attr_loads(nodes, name: str) -> list[int]:
    """作用域内该属性名被引用的行号（self.x）。"""
    return sorted((n.lineno for n in nodes if isinstance(n, ast.Attribute) and n.attr == name))

def _subscript_loads(nodes, name: str) -> list[int]:
    """作用域内该名被当下标取的行号（名[键]）。"""
    return sorted((n.lineno for n in nodes if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and (n.value.id == name)))

def _imported_names(tree: ast.AST) -> set[str]:
    """模块层 import 进来的名字。"""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.asname or alias.name.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                out.add(alias.asname or alias.name)
    return out

def _method_node(tree: ast.AST, cls_name: str, method_name: str):
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == method_name:
                    return item
    return None

def check_structure(source: str, checks: list[dict], tag: str) -> list[str]:
    """对一文件源码跑结构断言（返回红项清单）。"""
    problems: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f'{tag}：码侧解析不了（fail-closed）：{exc}']
    all_nodes = list(ast.walk(tree))
    for chk in checks:
        kind = str(chk.get('kind') or '')
        cls = chk.get('in_class')
        meth = chk.get('in_method')
        scope = list(_scope_nodes(tree, cls, meth))
        if kind == 'class':
            names = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
            if chk.get('name') not in names:
                problems.append(f"{tag}：顶层无 class {chk.get('name')!r}")
        elif kind == 'method':
            if _method_node(tree, str(chk.get('class')), str(chk.get('name'))) is None:
                problems.append(f"{tag}：class {chk.get('class')!r} 内无方法 {chk.get('name')!r}")
        elif kind == 'param':
            node = _method_node(tree, str(chk.get('class')), str(chk.get('method')))
            if node is None:
                problems.append(f"{tag}：class {chk.get('class')!r} 内无方法 {chk.get('method')!r}")
            else:
                args = node.args
                names = [a.arg for a in args.posonlyargs] + [a.arg for a in args.args] + [a.arg for a in args.kwonlyargs]
                if chk.get('name') not in names:
                    problems.append(f"{tag}：方法 {chk.get('method')!r} 签名无形参 {chk.get('name')!r}")
        elif kind == 'import':
            if chk.get('name') not in _imported_names(tree):
                problems.append(f"{tag}：模块层未 import {chk.get('name')!r}")
        elif kind in ('use', 'attr_use', 'subscript'):
            name = str(chk.get('name'))
            if kind == 'use':
                inside = _name_loads(scope, name)
            elif kind == 'attr_use':
                inside = _attr_loads(scope, name)
            else:
                inside = _subscript_loads(scope, name)
            lo = chk.get('min')
            hi = chk.get('max')
            if lo is not None and len(inside) < int(lo):
                problems.append(f'{tag}：{kind} {name!r} 在作用域内出现 {len(inside)} 次（至少 {lo}）')
            if hi is not None and len(inside) > int(hi):
                problems.append(f'{tag}：{kind} {name!r} 在作用域内出现 {len(inside)} 次（至多 {hi}）')
            out_max = chk.get('outside_max')
            if out_max is not None:
                outside = len(_name_loads(all_nodes, name)) - len(_name_loads(scope, name))
                if outside > int(out_max):
                    problems.append(f'{tag}：{name!r} 在作用域外还有 {outside} 处引用（至多 {out_max}）——唯一性破')
        elif kind == 'before':
            first = _name_loads(scope, str(chk.get('first')))
            second = _name_loads(scope, str(chk.get('second')))
            if not first or not second:
                problems.append(f"{tag}：先后断言定不了位（{chk.get('first')}／{chk.get('second')} 在作用域内没出现）")
            elif first[0] >= second[0]:
                problems.append(f"{tag}：先后错位——{chk.get('first')} 首现行 {first[0]} 不早于 {chk.get('second')} 首现行 {second[0]}")
    return problems

def check_loading(root: Path=ROOT, law: dict | None=None, law_path: Path=LAW_PATH, book_text: str | None=None, code_text: str | None=None, witness_text: str | None=None, code_texts: dict | None=None) -> list[str]:
    """装载对表全判读：符号面＋结构面＋见证面。"""
    problems: list[str] = []
    if law is None:
        law, law_problems = load_law(law_path)
        if law_problems:
            return law_problems
    book = law.get('book') or {}
    book_path = root / str(book.get('path') or '')
    try:
        text = book_text if book_text is not None else book_path.read_text(encoding='utf-8')
    except OSError as exc:
        return [f'模型书读不了（fail-closed）：{exc}']
    for rule in law.get('rule') or []:
        if not isinstance(rule, dict):
            continue
        fid = str(rule.get('fact_id') or '')
        tag = f'{fid}'
        expression = book_expression(text, fid)
        if expression is None:
            problems.append(f"{tag}：模型书 {book.get('path')} 里没有这一条")
            continue
        got = extract_symbols(expression)
        want = sorted(set(rule.get('symbols') or []))
        if got != want:
            problems.append(f'{tag}：符号面偏离——册抽出 {got}，册声明 {want}（法源改了而对表册没跟上，或反之）')
        if str(rule.get('mode') or '') == 'symbols-only':
            continue
        code_rel = str(rule.get('code') or '')
        if not code_rel:
            problems.append(f'{tag}：缺 code 路径（结构面无对表对象）')
            continue
        source = code_text
        if source is None:
            try:
                source = (root / code_rel).read_text(encoding='utf-8')
            except OSError as exc:
                problems.append(f'{tag}：码侧读不了（fail-closed）：{exc}')
                continue
        problems += check_structure(source, list(rule.get('checks') or []), f'{tag}@{code_rel}')
    witness = law.get('witness_book') or {}
    try:
        wtext = witness_text if witness_text is not None else (root / str(witness.get('path') or '')).read_text(encoding='utf-8')
    except OSError as exc:
        return problems + [f'见证册读不了（fail-closed）：{exc}']
    try:
        wdoc = tomllib.loads(wtext)
    except tomllib.TOMLDecodeError as exc:
        return problems + [f'见证册读不了（fail-closed）：{exc}']
    arms = {bool(c['expected']) for c in wdoc.get('case') or [] if isinstance(c, dict) and c.get('fact') == witness.get('fact_id') and ('expected' in c)}
    want_arms = {bool(a) for a in witness.get('require_arms') or []}
    if not arms:
        problems.append(f"见证面：{witness.get('path')} 里没有 {witness.get('fact_id')} 的夹具")
    elif not want_arms.issubset(arms):
        problems.append(f"见证面：{witness.get('fact_id')} 缺臂——有 {sorted(arms)}，须含 {sorted(want_arms)}（负臂＝夹具有牙）")
    problems += check_predicates(root, law=law, law_path=law_path, code_texts=code_texts)
    return problems

def _line_starts(text: str) -> list[int]:
    """每行起始**字节**偏移（0 起），供 ast 的行列 → 源码字节位置换算。

    ast 的 col_offset／end_col_offset 是 UTF-8 字节偏移、行首也是按字节计的，
    所以行首表必须按字节累计；按字符累计会在「同一行前面出现非 ASCII 字符」时错位。
    """
    starts = [0]
    for line in text.splitlines(keepends=True):
        starts.append(starts[-1] + len(line.encode('utf-8')))
    return starts


def _byte_pos(starts: list[int], lineno: int, col: int) -> int:
    """ast 的 (lineno, col_offset) → 源码 UTF-8 字节偏移（col 本身就是字节偏移，直接相加）。"""
    return starts[lineno - 1] + col


def _impl_dict_node(dev_text: str) -> ast.Dict:
    """ast 定位模块级 `IMPL = {...}` 的字典字面量；定位不到即抛 LookupError（不静默）。"""
    try:
        tree = ast.parse(dev_text)
    except SyntaxError as exc:
        raise LookupError(f'码侧解析不了，实现表定不了位：{exc}') from exc
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = (node.targets, node.value)
        elif isinstance(node, ast.AnnAssign):
            targets, value = ([node.target], node.value)
        else:
            continue
        if not any(isinstance(t, ast.Name) and t.id == 'IMPL' for t in targets):
            continue
        if isinstance(value, ast.Dict):
            return value
        raise LookupError('IMPL 不是字典字面量（dict(...) 调用／多表合并式本函数不支持），负例造不成')
    raise LookupError('码里找不到模块级 IMPL = {...} 的字典字面量（ast 定位失败），负例造不成')


def mutate_device_table(dev_text: str, kind: str, drop_key: str='dump') -> str:
    """一处真身地造实现表负例（ast 定位，不认引号种类与换行排版）。

    kind='ghost_key'：在字典字面量开括号后插一条无铭牌的条目，值沿用首条的值表达式；
    kind='drop_entry'：按键名（缺省 dump）定位，删掉键＋值＋其后逗号。
    定位不到一律抛 LookupError，绝不静默返回原文（否则负例自证会假绿）。
    位置换算与增删一律在 UTF-8 字节串上做（ast 偏移是字节偏移），最后再 decode。
    """
    table = _impl_dict_node(dev_text)
    if not table.keys or not table.values:
        raise LookupError('IMPL 是空字典，造不出负例')
    starts = _line_starts(dev_text)
    data = dev_text.encode('utf-8')
    if kind == 'ghost_key':
        if any(isinstance(k, ast.Constant) and k.value == 'ghost_device' for k in table.keys):
            raise LookupError('IMPL 里已经有 ghost_device，幽灵键负例造不成')
        value_src = ast.get_source_segment(dev_text, table.values[0])
        if not value_src:
            raise LookupError('取不到 IMPL 首条的值表达式，幽灵键插不进去')
        at = _byte_pos(starts, table.lineno, table.col_offset) + 1  # 跳过开括号 '{'（ASCII，字节＝字符）
        inserted = f"'ghost_device': {value_src}, ".encode('utf-8')
        return (data[:at] + inserted + data[at:]).decode('utf-8')
    if kind == 'drop_entry':
        for key, value in zip(table.keys, table.values):
            if isinstance(key, ast.Constant) and key.value == drop_key:
                head = _byte_pos(starts, key.lineno, key.col_offset)
                tail = _byte_pos(starts, value.end_lineno, value.end_col_offset)
                while tail < len(data) and data[tail] in b' \t\r\n':
                    tail += 1
                if tail < len(data) and data[tail] == ord(','):
                    tail += 1
                    while tail < len(data) and data[tail] in b' \t':
                        tail += 1
                return (data[:head] + data[tail:]).decode('utf-8')
        raise LookupError(f'IMPL 里没有键 {drop_key!r}，删条目负例造不成')
    raise LookupError(f'未知的负例型 {kind!r}（只支持 ghost_key／drop_entry）')


def selftest(root: Path=ROOT, law_path: Path=LAW_PATH) -> list[str]:
    """负例自证（内存坏料，不落盘）：册改／码改／见证缺臂，三型必红。"""
    problems: list[str] = []
    law, law_problems = load_law(law_path)
    if law_problems:
        return [f'负例无法构造：装载对表册本身有红 {law_problems[:2]}']
    base = check_loading(root, law=law, law_path=law_path)
    if base:
        return [f'负例无法构造：基线本应无红，却有 {base[:3]}']
    book_path = root / str((law.get('book') or {}).get('path'))
    book_text = book_path.read_text(encoding='utf-8')
    witness_path = root / str((law.get('witness_book') or {}).get('path'))
    witness_text = witness_path.read_text(encoding='utf-8')
    code_rel = next((str(r.get('code')) for r in law.get('rule') or [] if isinstance(r, dict) and r.get('code')), '')
    code_text = (root / code_rel).read_text(encoding='utf-8')
    mutated_book = book_text.replace('⊆ D', '⊆ E', 1)
    if mutated_book == book_text:
        problems.append('负例型一未抓到：册里找不到可改的组合声明文本')
    elif not check_loading(root, law=law, law_path=law_path, book_text=mutated_book):
        problems.append('负例型一未抓到：册改而闸不红')
    mutated_code = code_text.replace('IMPL[tool]', 'RUN[tool]')
    if mutated_code == code_text:
        problems.append('负例型二未抓到：码里找不到可改的拼装调用')
    elif not check_loading(root, law=law, law_path=law_path, code_text=mutated_code):
        problems.append('负例型二未抓到：码改而闸不红')
    mutated_witness = '\n'.join((line for line in witness_text.splitlines() if not line.strip().startswith('expected = false')))
    if mutated_witness == witness_text:
        problems.append('负例型三未抓到：见证册里找不到负臂可去')
    elif not check_loading(root, law=law, law_path=law_path, witness_text=mutated_witness):
        problems.append('负例型三未抓到：见证缺负臂而闸不红')
    import copy
    preds = law.get('predicate') or []
    if not preds:
        problems.append('负例型四未抓到：册里没有谓词声明可改')
    else:
        mutated_law = copy.deepcopy(law)
        mutated_law['predicate'][0]['deny'] = True
        if not check_loading(root, law=mutated_law, law_path=law_path):
            problems.append('负例型四未抓到：册侧谓词声明改了而闸不红')
    dev_rel = next((str(pred.get('code')) for pred in preds if isinstance(pred, dict) and pred.get('code')), '')
    if not dev_rel:
        problems.append('负例型五未抓到：册里没有谓词声明指码侧文件')
    else:
        dev_text = (root / dev_rel).read_text(encoding='utf-8')
        try:
            mutated_dev = mutate_device_table(dev_text, 'ghost_key')
        except LookupError as exc:
            problems.append(f'负例型五未抓到：{exc}')
        else:
            if not check_loading(root, law=law, law_path=law_path, code_texts={dev_rel: mutated_dev}):
                problems.append('负例型五未抓到：码侧结构偏离而闸不红')
    return problems

def main(argv: list[str]) -> int:
    if argv not in ([], ['--stats'], ['--selftest']):
        return emit('usage', 'layer_loading.py [--stats|--selftest]', 2)
    law, law_problems = load_law()
    if law_problems:
        for p in law_problems:
            print(f'    - {p}')
        return emit('reject', {'law': law_problems}, 1)
    if argv == ['--selftest']:
        problems = selftest()
        if problems:
            for p in problems:
                print(f'    - {p}')
            return emit('reject', {'selftest': problems}, 1)
        print('装载对表负例自证绿：册改／码改／见证缺臂／谓词声明改／实现漂移，五型都红。')
        return emit('ok', {'selftest': '五型可杀'}, 0)
    problems = check_loading()
    rules = [r for r in law.get('rule') or [] if isinstance(r, dict)]
    anchored = [r for r in rules if r.get('code')]
    stats = {'rules': len(rules), 'anchored': len(anchored), 'symbols_only': len(rules) - len(anchored), 'predicates': len(law.get('predicate') or [])}
    if problems:
        for p in problems:
            print(f'    - {p}')
        return emit('reject', {'problems': problems, 'stats': stats}, 1)
    print(f"装载对表绿：规则 {len(rules)} 条（结构面对表 {len(anchored)} 条／只对符号面 {len(rules) - len(anchored)} 条）；册驱动谓词 {len(law.get('predicate') or [])} 条；符号面＋结构面＋见证面＋谓词面全过。")
    return emit('ok', stats, 0)
PREDICATE_KEYS = frozenset({'fact_id', 'semantic_label', 'code', 'kind', 'src', 'dst', 'deny', 'note'})
EDGE_KINDS = ('calls', 'imports', 'same_member')
SET_KEYS = frozenset({'names', 'table', 'module', 'file', 'members'})

def _module_id(code_rel: str) -> str:
    """文件路径 → 模块点号（runtime/sihruntime/devices.py → runtime.sihruntime.devices）。"""
    p = str(code_rel or '').replace('\\', '/').strip('/')
    if p.endswith('.py'):
        p = p[:-3]
    return p.replace('/', '.')

def _resolve_module(code_rel: str, module: str | None, level: int) -> str:
    """import 目标模块点号（level>0 ＝ 相对当前包）。"""
    if level and level > 0:
        pkg = _module_id(code_rel).rsplit('.', 1)[0]
        base = pkg.split('.') if pkg else []
        if level > 1:
            base = base[:len(base) - (level - 1)]
        if module:
            base = base + module.split('.')
        return '.'.join(base)
    return str(module or '').replace('/', '.')

def build_impl_graph(source: str, code_rel: str) -> dict:
    """实现图：节点＝顶层函数／表成员／模块；活边＝calls／imports／same_member。"""
    tree = ast.parse(source)
    fns: dict[str, str] = {}
    tables: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fns[node.name] = 'fn:' + node.name
        targets, value = ([], None)
        if isinstance(node, ast.Assign):
            targets = [t for t in node.targets if isinstance(t, ast.Name)]
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target] if isinstance(node.target, ast.Name) else []
            value = node.value
        if targets and isinstance(value, ast.Dict):
            for t in targets:
                tables[t.id] = [k.value for k in value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
    edges: list[tuple[str, str, str]] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and (sub.func.id in fns) and (sub.func.id != node.name):
                edges.append(('calls', 'fn:' + node.name, 'fn:' + sub.func.id))
    self_mod = 'mod:' + _module_id(code_rel)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            target = _resolve_module(code_rel, node.module, node.level)
            if target:
                edges.append(('imports', self_mod, 'mod:' + target))
            for alias in node.names:
                edges.append(('imports', self_mod, 'name:' + (alias.asname or alias.name)))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                edges.append(('imports', self_mod, 'mod:' + alias.name))
    names = sorted(tables)
    for i, t1 in enumerate(names):
        for t2 in names[i + 1:]:
            for k in tables[t1]:
                if k in tables[t2]:
                    edges.append(('same_member', f'member:{t1}.{k}', f'member:{t2}.{k}'))
                    edges.append(('same_member', f'member:{t2}.{k}', f'member:{t1}.{k}'))
    return {'module': _module_id(code_rel), 'functions': fns, 'tables': tables, 'edges': edges}

def expand_name_set(desc, graph: dict, code_rel: str) -> tuple[set[str], list[str]]:
    """名集合描述符 → 实现图节点集合（恰选一个选择器；空集＝声明没落地＝红）。"""
    problems: list[str] = []
    if not isinstance(desc, dict):
        return (set(), ['名集合描述符不是表'])
    extra = set(desc) - SET_KEYS
    if extra:
        return (set(), [f'名集合描述符多键 {sorted(extra)}（描述符键闭集）'])
    if 'file' in desc:
        if len(desc) > 1:
            return (set(), ['名集合描述符多选（file 与其他选择器并存）'])
        return ({'mod:' + _module_id(code_rel)}, [])
    sel = sorted(desc)
    if len(sel) != 1:
        return (set(), [f'名集合描述符须恰选一个选择器（得 {sel}）'])
    key = sel[0]
    val = desc[key]
    out: set[str] = set()
    if key == 'names':
        if not isinstance(val, list) or not val:
            return (set(), ['names 须为非空数组'])
        for n in val:
            out.add('fn:' + str(n))
            out.add('name:' + str(n))
    elif key == 'table':
        tname = str(val)
        if tname not in graph['tables']:
            return (set(), [f'表 {tname!r} 不在码侧（表名拼错？）'])
        for k in graph['tables'][tname]:
            out.add(f'member:{tname}.{k}')
    elif key == 'module':
        out.add('mod:' + _module_id(str(val)))
    elif key == 'members':
        if not isinstance(val, list) or not val:
            return (set(), ['members 须为非空数组'])
        for m in val:
            out.add('member:' + str(m))
    return (out, problems)

def validate_predicates(doc: dict) -> list[str]:
    """谓词声明面闭集校验（声明缺项／越闭集／形状不对即红，fail-closed）。"""
    problems: list[str] = []
    preds = doc.get('predicate')
    if preds is None:
        return problems
    if not isinstance(preds, list) or not preds:
        return ['[[predicate]] 段非法（须为非空数组）']
    for i, pred in enumerate(preds, start=1):
        fid = pred.get('fact_id', '?') if isinstance(pred, dict) else '?'
        tag = f'[[predicate]] 第 {i} 条 {fid}'
        if not isinstance(pred, dict):
            problems.append(f'{tag} 不是表')
            continue
        extra = set(pred) - PREDICATE_KEYS
        if extra:
            problems.append(f'{tag} 多键 {sorted(extra)}（谓词键闭集）')
        if not (isinstance(pred.get('fact_id'), str) and pred['fact_id'].strip()):
            problems.append(f'{tag} 缺 fact_id')
        if not (isinstance(pred.get('code'), str) and pred['code'].strip()):
            problems.append(f'{tag} 缺 code 路径（检查面无对表对象）')
        if pred.get('kind') not in EDGE_KINDS:
            problems.append(f"{tag} kind 越闭集：{pred.get('kind')!r}（闭集 {list(EDGE_KINDS)}）")
        if not isinstance(pred.get('deny'), bool):
            problems.append(f'{tag} deny 须为布尔')
        for side in ('src', 'dst'):
            desc = pred.get(side)
            if not isinstance(desc, dict):
                problems.append(f'{tag} {side} 须为名集合描述符表')
                continue
            extra = set(desc) - SET_KEYS
            if extra:
                problems.append(f'{tag} {side} 多键 {sorted(extra)}（描述符键闭集）')
    return problems

def generate_predicate_checks(law: dict, root: Path=ROOT, code_texts: dict | None=None) -> tuple[list[dict], list[str]]:
    """通用装载器：册里每条谓词声明 → 一条机械生成的检查（一一对应，漏一条即红）。"""
    problems: list[str] = []
    checks: list[dict] = []
    preds = law.get('predicate') or []
    declared = [p for p in preds if isinstance(p, dict)]
    for i, pred in enumerate(declared, start=1):
        fid = str(pred.get('fact_id') or f'#{i}')
        tag = f'谓词 {fid}'
        code_rel = str(pred.get('code') or '')
        if not code_rel:
            problems.append(f'{tag}：缺 code 路径（检查面无对表对象）')
            continue
        source = (code_texts or {}).get(code_rel)
        if source is None:
            try:
                source = (root / code_rel).read_text(encoding='utf-8')
            except OSError as exc:
                problems.append(f'{tag}：码侧读不了（fail-closed）：{exc}')
                continue
        try:
            graph = build_impl_graph(source, code_rel)
        except SyntaxError as exc:
            problems.append(f'{tag}：码侧解析不了（fail-closed）：{exc}')
            continue
        srcs, sp = expand_name_set(pred.get('src'), graph, code_rel)
        dsts, dp = expand_name_set(pred.get('dst'), graph, code_rel)
        problems += [f'{tag}：{x}' for x in sp + dp]
        if not srcs or not dsts:
            problems.append(f'{tag}：名集合展开后为空（声明面没落地＝漏一条）')
            continue
        checks.append({'decl_id': f'P{i}:{fid}', 'fact_id': fid, 'kind': str(pred.get('kind')), 'code': code_rel, 'deny': bool(pred.get('deny')), 'src': sorted(srcs), 'dst': sorted(dsts), 'graph': graph})
    if len(checks) != len(declared):
        problems.append(f'通用装载器自对表红：册里声明 {len(declared)} 条，机械生成 {len(checks)} 条（漏一条即红）')
    return (checks, problems)

def check_predicates(root: Path=ROOT, law: dict | None=None, law_path: Path=LAW_PATH, code_texts: dict | None=None) -> list[str]:
    """册驱动谓词面：声明 → 机械生成 AST 结构检查 → 逐条求值（判卷零 LLM）。"""
    if law is None:
        law, law_problems = load_law(law_path)
        if law_problems:
            return law_problems
    checks, problems = generate_predicate_checks(law, root, code_texts)
    for chk in checks:
        kind = chk['kind']
        srcs, dsts = (set(chk['src']), set(chk['dst']))
        live = [(s, d) for k, s, d in chk['graph']['edges'] if k == kind]
        if chk['deny']:
            bad = [(s, d) for s, d in live if s in srcs and d in dsts]
            if bad:
                problems.append(f"谓词 {chk['fact_id']}：活边违规——{kind} 边 {bad[:3]}（src∈声明 ∧ dst∈声明，禁对规则破了）")
        else:
            missing = [s for s in sorted(srcs) if not any((x == s and y in dsts for x, y in live))]
            if missing:
                problems.append(f"谓词 {chk['fact_id']}：缺活边——{kind} 边缺 {missing[:3]}（每个 src 都得在 dst 里有着落）")
    return problems
if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
