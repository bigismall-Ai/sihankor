"""共享夹具 `_event_closure`——事件闭包 L1 扫描面（一家当夹具用）。

为什么有这一份：事件闭包的 L1 扫描面（只读扫全仓、找字面量与动态 append 点）
被 chat-entry 的一件当夹具用——搬后跨家 import 落空。规矩（R204／R209）：**测试件
不许 import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import ast
from pathlib import Path
import desk_wake as _wake

REPO = _wake.project_dir(Path(__file__))

RUNTIME = _wake.path('engine_runtime')

GOVERNANCE_LEDGER_FALLBACK_FILES = {_wake.rel('governance_integration_src', 'governance_integration', 'ledger_appender.py'): 'Ledger is injected by the composition root; no top-level import'}

SKIP_DIRS = {'.git', '__pycache__', '.venv', 'node_modules', 'target', 'dist', 'build', '.mypy_cache', '.pytest_cache', '.oqc', 'generated', '.sessions', '.b42-pre'}

BATCH_TYPES = {'intent.compiled', 'intent.degraded', 'intent.skipped', 'intent.reused', 'intent.budget.exceeded', 'external.requested', 'external.called', 'worktree.created', 'worktree.removed', 'worktree.force_removed', 'memory.changed', 'memory.compacted', 'model.answered', 'unknown.rejected'}

def _receiver_is_ledger(node: ast.AST, text: str) -> bool:
    """接收者名里含小写 `ledger`（`ledger`／`self.ledger`／`s._ledger`）。

    大小写敏感是刻意的：`py/tide_poc.py` 的 `LEDGER` 是普通 list，不在此面。
    """
    seg = ast.get_source_segment(text, node) or ''
    return 'ledger' in seg

def _imports(tree: ast.AST) -> tuple[set[str], set[str]]:
    """Return imported modules and imported symbols for structural classification."""
    modules: set[str] = set()
    symbols: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
                symbols.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                modules.add(node.module)
            for alias in node.names:
                symbols.add(f'{node.module}.{alias.name}' if node.module else alias.name)
    return (modules, symbols)

def _is_governance_only(tree: ast.AST) -> bool:
    """Skip only files proven to use I1 governance Ledger and no runtime ledger.

    Deliberately fail closed: mixed governance/runtime files are scanned in full.
    """
    modules, symbols = _imports(tree)
    governance = any((module == 'governance_ledger' or module.startswith('governance_ledger.') for module in modules))
    governance_ledger = any((symbol == 'Ledger' or symbol.endswith('.Ledger') for symbol in symbols))
    runtime_ledger = any((name in {'sihruntime.exec_audit', 'sihruntime.ledger'} or name.startswith('sihruntime.exec_audit.') or name.startswith('sihruntime.ledger.') for name in modules | symbols))
    return governance and governance_ledger and (not runtime_ledger)

class _AppendVisitor(ast.NodeVisitor):

    def __init__(self, rel: str, text: str, literals: dict, dynamic: list):
        self.rel = rel
        self.text = text
        self.literals = literals
        self.dynamic = dynamic
        self.fns: list[str] = []

    def _fn(self) -> str:
        return self.fns[-1] if self.fns else '<module>'

    def visit_FunctionDef(self, node):
        self.fns.append(node.name)
        self.generic_visit(node)
        self.fns.pop()
    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == 'append' and _receiver_is_ledger(func.value, self.text) and node.args:
            site = f'{self.rel}::{self._fn()}'
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                self.literals.setdefault(arg.value, []).append(site)
            else:
                self.dynamic.append({'site': site, 'file': self.rel, 'lineno': node.lineno, 'expr': ast.get_source_segment(self.text, arg) or ''})
        self.generic_visit(node)

def scan_repository(root: Path | str=REPO) -> dict:
    """只读扫全仓：返回字面量（按型→落点）与动态 append 点。"""
    root = Path(root).resolve()
    literals: dict[str, list[str]] = {}
    dynamic: list[dict] = []
    files = 0
    for path in sorted(root.rglob('*.py')):
        rel = path.relative_to(root).as_posix()
        if any((part in SKIP_DIRS for part in Path(rel).parts)):
            continue
        if rel in GOVERNANCE_LEDGER_FALLBACK_FILES:
            continue
        try:
            text = path.read_text(encoding='utf-8')
            tree = ast.parse(text)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        if _is_governance_only(tree):
            continue
        files += 1
        _AppendVisitor(rel, text, literals, dynamic).visit(tree)
    return {'files': files, 'literals': literals, 'dynamic': dynamic}
