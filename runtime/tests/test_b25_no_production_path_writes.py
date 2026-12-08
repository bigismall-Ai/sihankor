#!/usr/bin/env python3
"""B25 生产 .sih 路径写入护栏。

只读扫描 runtime/tests 与仓内 schema-bundle 的 tests：把真实写调用落到
/Users/moc/.sih 或 ~/.sih 的情况报红。注释、文档字符串、普通字符串常量和
显式临时夹具不算写路径；确需豁免的单个负例可在同一行注明理由。
"""
from __future__ import annotations

import ast
import io
import os
import posixpath
import re
import tokenize
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

REPO = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(REPO / "py"))
import sys
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
RUNTIME_TESTS = PATHS.path("tests")
ALLOW_MARKER = re.compile(r"^#\s*b25-allow-production-write:\s*(\S.*)$")
PRODUCTION_ABSOLUTE = re.compile(r"^/Users/moc/\.sih(?:/|$)")
PRODUCTION_TILDE = re.compile(r"^~/\.sih(?:/|$)")
UNKNOWN = "*"


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    reason: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.reason}"


class _Scope:
    def __init__(self, name: str, parent: "_Scope | None") -> None:
        self.name = name
        self.parent = parent
        self.params: set[str] = set()


class _Bindings(ast.NodeVisitor):
    """收集每个词法作用域的简单字符串别名，供写调用路径反查。"""

    def __init__(self) -> None:
        self.module = _Scope("<module>", None)
        self.current = self.module
        self.by_scope: dict[_Scope, dict[str, list[ast.expr]]] = {
            self.module: {}
        }
        self.scope_of: dict[ast.AST, _Scope] = {}

    def _bind(self, name: str, value: ast.expr) -> None:
        self.by_scope.setdefault(self.current, {}).setdefault(name, []).append(value)

    def _target(self, target: ast.AST, value: ast.expr) -> None:
        if isinstance(target, ast.Name):
            self._bind(target.id, value)
        elif isinstance(target, (ast.Tuple, ast.List)) and isinstance(
            value, (ast.Tuple, ast.List)
        ) and len(target.elts) == len(value.elts):
            for left, right in zip(target.elts, value.elts):
                self._target(left, right)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                self._target(item, value)

    def _visit_scope(self, node: ast.AST, body: list[ast.stmt]) -> None:
        outer = self.current
        self.scope_of[node] = outer
        inner = _Scope(getattr(node, "name", "<lambda>"), outer)
        self.current = inner
        self.by_scope.setdefault(inner, {})
        for statement in body:
            self.visit(statement)
        self.current = outer

    def visit_Module(self, node: ast.Module) -> None:  # noqa: N802
        self.scope_of[node] = self.module
        for statement in node.body:
            self.visit(statement)

    def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self.scope_of[node] = self.current
        for decorator in node.decorator_list:
            self.visit(decorator)
        for default in [*node.args.defaults, *node.args.kw_defaults]:
            if default is not None:
                self.visit(default)
        outer = self.current
        inner = _Scope(node.name, outer)
        args = node.args
        inner.params = {
            arg.arg
            for arg in [
                *args.posonlyargs,
                *args.args,
                *args.kwonlyargs,
                *([args.vararg] if args.vararg else []),
                *([args.kwarg] if args.kwarg else []),
            ]
        }
        self.current = inner
        self.by_scope.setdefault(inner, {})
        for statement in node.body:
            self.visit(statement)
        self.current = outer

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        self._function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
        self._function(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
        self.scope_of[node] = self.current
        for expr in [*node.decorator_list, *node.bases, *node.keywords]:
            self.visit(expr)
        self._visit_scope(node, node.body)

    def visit_Lambda(self, node: ast.Lambda) -> None:  # noqa: N802
        self.scope_of[node] = self.current
        for default in [*node.args.defaults, *node.args.kw_defaults]:
            if default is not None:
                self.visit(default)
        outer = self.current
        inner = _Scope("<lambda>", outer)
        inner.params = {
            arg.arg
            for arg in [
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
                *([node.args.vararg] if node.args.vararg else []),
                *([node.args.kwarg] if node.args.kwarg else []),
            ]
        }
        self.current = inner
        self.by_scope.setdefault(inner, {})
        self.visit(node.body)
        self.current = outer

    def visit_Assign(self, node: ast.Assign) -> None:  # noqa: N802
        self.scope_of[node] = self.current
        self.visit(node.value)
        for target in node.targets:
            self.visit(target)
            self._target(target, node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:  # noqa: N802
        self.scope_of[node] = self.current
        if node.value is not None:
            self.visit(node.value)
            self._target(node.target, node.value)
        self.visit(node.target)

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:  # noqa: N802
        self.scope_of[node] = self.current
        self.visit(node.value)
        self._target(node.target, node.value)

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        self.scope_of[node] = self.current
        self.generic_visit(node)


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _literal(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _lookup(name: str, scope: _Scope, bindings: _Bindings) -> list[ast.expr]:
    current: _Scope | None = scope
    while current is not None:
        if name in current.params:
            return []
        values = bindings.by_scope.get(current, {}).get(name)
        if values:
            return values
        current = current.parent
    return []


def _strings(
    node: ast.AST | None,
    scope: _Scope,
    bindings: _Bindings,
    seen: set[str] | None = None,
) -> set[str]:
    """尽力求值为字符串；未知片段用 * 保留，供前缀命中判断。"""
    if node is None:
        return set()
    seen = set() if seen is None else seen
    if isinstance(node, ast.Constant):
        return {node.value} if isinstance(node.value, str) else set()
    if isinstance(node, ast.Name):
        if node.id in seen:
            return set()
        found: set[str] = set()
        for value in _lookup(node.id, scope, bindings):
            found.update(_strings(value, scope, bindings, seen | {node.id}))
        return found
    if isinstance(node, ast.Attribute):
        if node.attr == "home" and _call_name(node.value) in {"Path", "PurePath", "PosixPath"}:
            return {"~"}
        base = _strings(node.value, scope, bindings, seen)
        if node.attr == "parent":
            return {posixpath.dirname(value) or "." for value in base}
        if node.attr == "name":
            return {posixpath.basename(value) for value in base}
        return set()
    if isinstance(node, ast.Subscript):
        if _call_name(node.value) == "os.environ" and _literal(node.slice) == "HOME":
            return {"~"}
        return set()
    if isinstance(node, ast.BinOp):
        left = _strings(node.left, scope, bindings, seen)
        right = _strings(node.right, scope, bindings, seen)
        if isinstance(node.op, ast.Div):
            return _join(left, right)
        if isinstance(node.op, ast.Add):
            return _concat(left, right)
        if isinstance(node.op, ast.Mod) and left:
            return {value + UNKNOWN for value in left}
        return set()
    if isinstance(node, ast.JoinedStr):
        pieces: set[str] = set()
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts = {value.value}
            elif isinstance(value, ast.FormattedValue):
                parts = _strings(value.value, scope, bindings, seen) or {UNKNOWN}
            else:
                parts = {UNKNOWN}
            pieces = _concat(pieces, parts) if pieces else parts
        return pieces
    if isinstance(node, ast.IfExp):
        return _strings(node.body, scope, bindings, seen) | _strings(
            node.orelse, scope, bindings, seen
        )
    if isinstance(node, ast.Call):
        name = _call_name(node.func)
        args = [_strings(arg, scope, bindings, seen) for arg in node.args]
        if name in {"Path", "PurePath", "PosixPath", "pathlib.Path"}:
            return _join_all(args)
        if name in {"os.path.join", "posixpath.join"}:
            return _join_all(args)
        if name in {"str", "os.fspath", "os.fsdecode"} and args:
            return args[0]
        if name in {"Path.home", "PurePath.home", "pathlib.Path.home"}:
            return {"~"}
        if (
            name in {"os.getenv", "os.environ.get"}
            and node.args
            and _literal(node.args[0]) == "HOME"
        ):
            return {"~"}
        if name in {"os.path.expanduser", "posixpath.expanduser"} and args:
            return args[0]
        if isinstance(node.func, ast.Attribute):
            if node.func.attr == "expanduser":
                return _strings(node.func.value, scope, bindings, seen)
            if node.func.attr == "joinpath":
                return _join_all(
                    [_strings(node.func.value, scope, bindings, seen), *args]
                )
            if node.func.attr == "resolve":
                return _strings(node.func.value, scope, bindings, seen)
            if node.func.attr in {"with_name", "with_suffix"} and args:
                base = _strings(node.func.value, scope, bindings, seen)
                return {
                    posixpath.join(posixpath.dirname(value), suffix)
                    for value in base
                    for suffix in args[0]
                }
        return set()
    return set()


def _join(left: set[str], right: set[str]) -> set[str]:
    return {
        posixpath.join(a, b) if not b.startswith(("/", "~/")) else b
        for a in left or {UNKNOWN}
        for b in right or {UNKNOWN}
    }


def _concat(left: set[str], right: set[str]) -> set[str]:
    return {a + b for a in left or {UNKNOWN} for b in right or {UNKNOWN}}


def _join_all(parts: list[set[str]]) -> set[str]:
    result = {""}
    for part in parts:
        result = _join(result, part or {UNKNOWN})
    return result


def _arg(call: ast.Call, index: int, *names: str) -> ast.AST | None:
    if len(call.args) > index:
        return call.args[index]
    for keyword in call.keywords:
        if keyword.arg in names:
            return keyword.value
    return None


def _open_writes(call: ast.Call, index: int, scope: _Scope, bindings: _Bindings) -> bool:
    mode_node = _arg(call, index, "mode")
    if mode_node is None:
        return False
    modes = _strings(mode_node, scope, bindings)
    if not modes:
        return True  # 未知模式 fail-closed，避免动态写模式漏报。
    return any(any(flag in mode for flag in "wax+") for mode in modes)


def _write_paths(
    call: ast.Call, scope: _Scope, bindings: _Bindings
) -> tuple[list[ast.AST], str]:
    name = _call_name(call.func)
    if isinstance(call.func, ast.Attribute):
        method = call.func.attr
        receiver = call.func.value
        if method in {"mkdir", "write_text", "write_bytes", "touch", "unlink", "rmdir"}:
            return [receiver], f"Path.{method}"
        if method in {"rename", "replace"}:
            return [receiver, _arg(call, 0, "target")], f"Path.{method}"
        if method in {"symlink_to", "hardlink_to"}:
            return [receiver], f"Path.{method}"
        if method == "open" and _open_writes(call, 0, scope, bindings):
            return [receiver], "Path.open"
    if name in {"open", "io.open"}:
        if _open_writes(call, 1, scope, bindings):
            return [_arg(call, 0, "file")], name
        return [], name
    single = {
        "os.mkdir", "os.makedirs", "os.remove", "os.unlink", "os.rmdir",
        "os.chmod", "os.chown", "os.truncate", "os.utime", "shutil.rmtree",
    }
    if name in single:
        return [_arg(call, 0, "path")], name
    if name in {"os.rename", "os.replace", "shutil.move"}:
        return [_arg(call, 0, "src"), _arg(call, 1, "dst")], name
    if name in {"os.link", "os.symlink"}:
        return [_arg(call, 1, "dst")], name
    if name in {
        "shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copymode",
        "shutil.copystat", "shutil.copytree", "shutil.unpack_archive",
    }:
        return [_arg(call, 1, "dst")], name
    if name == "shutil.make_archive":
        return [_arg(call, 0, "base_name")], name
    if name in {"tempfile.TemporaryDirectory", "tempfile.mkdtemp", "tempfile.mkstemp"}:
        return [_arg(call, 2, "dir")], name
    return [], name


def _unquoted(command: str) -> str:
    result: list[str] = []
    quote: str | None = None
    escaped = False
    for char in command:
        if escaped:
            result.append(" ")
            escaped = False
            continue
        if char == "\\" and quote != "'":
            result.append(" ")
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = None
            result.append(" ")
            continue
        if char in {"'", '"'}:
            quote = char
            result.append(" ")
            continue
        result.append(char)
    return "".join(result)


def _shell_writes(command: str, home_isolated: bool) -> bool:
    home_hit = re.search(r"(?:\$HOME|\$\{HOME\}|~)/\.sih(?:/|\b)", command)
    absolute_hit = re.search(r"/Users/moc/\.sih(?:/|\b)", command)
    if not absolute_hit and not (home_hit and not home_isolated):
        return False
    plain = _unquoted(command)
    if ">" in plain:
        return True
    return bool(
        re.search(
            r"(?:^|[;&|]\s*)(?:sudo\s+)?(?:touch|mkdir|cp|mv|rm|install|tee|dd)\b",
            plain,
        )
    )


def _shell_commands(
    call: ast.Call, scope: _Scope, bindings: _Bindings
) -> tuple[set[str], str]:
    name = _call_name(call.func)
    if name == "os.system":
        return _strings(_arg(call, 0, "command"), scope, bindings), name
    if not name.startswith("subprocess."):
        return set(), name
    command = _arg(call, 0, "args")
    shell_value: ast.AST | None = None
    for keyword in call.keywords:
        if keyword.arg == "shell" and isinstance(keyword.value, ast.Constant):
            shell_value = keyword.value
    if shell_value is not None and getattr(shell_value, "value", None) is True:
        return _strings(command, scope, bindings), name
    if isinstance(command, (ast.List, ast.Tuple)) and command.elts:
        executable = _literal(command.elts[0])
        if executable and posixpath.basename(executable) in {"sh", "bash", "zsh", "dash", "ksh"}:
            for index, item in enumerate(command.elts[:-1]):
                if _literal(item) == "-c":
                    return _strings(command.elts[index + 1], scope, bindings), name
    return set(), name


def _allow_lines(source: str) -> set[int]:
    allowed: set[int] = set()
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT and ALLOW_MARKER.match(token.string):
            allowed.add(token.start[0])
    return allowed


def _isolated_home_value(node: ast.AST) -> bool:
    literal = _literal(node)
    if literal is not None:
        return literal.startswith(("/tmp/", "/private/tmp/", "/var/folders/"))
    name = _call_name(node).lower()
    if "tmp" in name or "temp" in name:
        return True
    if isinstance(node, ast.Call):
        called = _call_name(node.func)
        if called.startswith("tempfile."):
            return True
        if called in {"str", "os.fspath", "os.fsdecode"} and node.args:
            return _isolated_home_value(node.args[0])
    return False


def _is_home_patch(item: ast.withitem) -> bool:
    call = item.context_expr
    if not isinstance(call, ast.Call):
        return False
    name = _call_name(call.func)
    if name.endswith("patch.dict") and len(call.args) >= 2:
        if _call_name(call.args[0]) != "os.environ" or not isinstance(call.args[1], ast.Dict):
            return False
        for key, value in zip(call.args[1].keys, call.args[1].values):
            if _literal(key) == "HOME":
                return _isolated_home_value(value)
    if name.endswith("patch") and call.args:
        if _literal(call.args[0]) not in {"Path.home", "pathlib.Path.home"}:
            return False
        for keyword in call.keywords:
            if keyword.arg == "return_value":
                return _isolated_home_value(keyword.value)
        return True
    if name.endswith("patch.object") and len(call.args) >= 2:
        if not (
            _call_name(call.args[0]) in {"Path", "pathlib.Path"}
            and _literal(call.args[1]) == "home"
        ):
            return False
        for keyword in call.keywords:
            if keyword.arg == "return_value":
                return _isolated_home_value(keyword.value)
        return True
    return False


def _is_home_assignment(target: ast.AST) -> bool:
    return (
        isinstance(target, ast.Subscript)
        and _call_name(target.value) == "os.environ"
        and _literal(target.slice) == "HOME"
    )


def _home_isolation_ranges(tree: ast.AST) -> list[tuple[int, int]]:
    parents = {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }

    def enclosing_end(node: ast.AST) -> int:
        current = node
        while current in parents:
            current = parents[current]
            if isinstance(current, ast.Module):
                return max((getattr(item, "lineno", 0) for item in ast.walk(tree)), default=node.lineno)
            if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                return getattr(current, "end_lineno", None) or node.lineno
        return node.lineno

    ranges: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.With, ast.AsyncWith)) and any(
            _is_home_patch(item) for item in node.items
        ):
            ranges.append((node.body[0].lineno, node.end_lineno or node.body[-1].lineno))
            continue
        if isinstance(node, ast.Assign) and node.value is not None:
            if any(_is_home_assignment(target) for target in node.targets) and _isolated_home_value(
                node.value
            ):
                ranges.append((node.lineno, enclosing_end(node)))
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            if _is_home_assignment(node.target) and _isolated_home_value(node.value):
                ranges.append((node.lineno, enclosing_end(node)))
        elif isinstance(node, ast.Call):
            name = _call_name(node.func)
            if (
                name.endswith("monkeypatch.setenv")
                and len(node.args) >= 2
                and _literal(node.args[0]) == "HOME"
                and _isolated_home_value(node.args[1])
            ):
                ranges.append((node.lineno, enclosing_end(node)))
    return ranges


def _isolated(line: int, ranges: Iterable[tuple[int, int]]) -> bool:
    return any(start <= line <= end for start, end in ranges)


def _production(value: str, home_isolated: bool) -> bool:
    normalized = posixpath.normpath(value)
    if PRODUCTION_ABSOLUTE.match(normalized):
        return True
    return bool(PRODUCTION_TILDE.match(normalized) and not home_isolated)


def _scan_source(source: str, path: str = "<fixture>") -> list[Violation]:
    tree = ast.parse(source, filename=path)
    bindings = _Bindings()
    bindings.visit(tree)
    allowed = _allow_lines(source)
    home_ranges = _home_isolation_ranges(tree)
    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or node.lineno in allowed:
            continue
        scope = bindings.scope_of.get(node, bindings.module)
        paths, reason = _write_paths(node, scope, bindings)
        bad = [
            value
            for expression in paths
            for value in _strings(expression, scope, bindings)
            if _production(value, _isolated(node.lineno, home_ranges))
        ]
        if bad:
            violations.append(Violation(path, node.lineno, f"{reason} -> {sorted(bad)[0]}"))
            continue
        commands, shell_reason = _shell_commands(node, scope, bindings)
        bad_shell = [
            command
            for command in commands
            if _shell_writes(command, _isolated(node.lineno, home_ranges))
        ]
        if bad_shell:
            violations.append(
                Violation(path, node.lineno, f"{shell_reason} shell write -> {bad_shell[0]}")
            )
    return sorted(violations, key=lambda item: (item.line, item.reason))


def _schema_bundle_test_roots() -> list[Path]:
    roots: list[Path] = []
    direct = REPO / "schema-bundle" / "tests"
    if direct.is_dir():
        roots.append(direct)
    evidence = REPO / "evidence"
    if evidence.is_dir():
        for bundle in evidence.rglob("schema-bundle"):
            if bundle.is_dir():
                roots.extend(path for path in bundle.rglob("tests") if path.is_dir())
    return sorted(set(roots))


def _test_files() -> tuple[list[Path], list[Path]]:
    runtime = sorted(RUNTIME_TESTS.rglob("*.py")) if RUNTIME_TESTS.is_dir() else []
    schema: list[Path] = []
    for root in _schema_bundle_test_roots():
        schema.extend(root.rglob("*.py"))
    unique = {path for path in runtime + schema if "__pycache__" not in path.parts}
    return sorted(unique & set(runtime)), sorted(unique & set(schema))


class B25NoProductionPathWrites(unittest.TestCase):
    def test_repository_tests_do_not_write_production_sih(self) -> None:
        runtime_files, schema_files = _test_files()
        self.assertTrue(runtime_files, "runtime/tests 未被发现")
        self.assertTrue(schema_files, "schema-bundle/tests 未被发现")
        violations: list[str] = []
        for path in sorted(set(runtime_files + schema_files)):
            source = path.read_text(encoding="utf-8")
            violations.extend(
                str(item)
                for item in _scan_source(source, str(path.relative_to(REPO)))
            )
        self.assertEqual(violations, [], "\n".join(violations))

    def test_detector_rejects_real_write_call_shapes(self) -> None:
        source = '''\
from pathlib import Path
import os
p = Path("/Users/moc/.sih")
p.mkdir(parents=True)
Path("~/.sih/log").expanduser().write_text("x")
open("/Users/moc/.sih/db", "w").close()
os.makedirs(os.path.join("/Users/moc/.sih", "nested"))
'''
        violations = _scan_source(source)
        self.assertEqual([item.line for item in violations], [4, 5, 6, 7])

    def test_detector_allows_strings_comments_and_reads(self) -> None:
        source = '''\
"""/Users/moc/.sih 与 ~/.sih 只是说明文字。"""
# Path("/Users/moc/.sih").write_text("x")
PRODUCTION = "/Users/moc/.sih"
print(PRODUCTION)
Path(PRODUCTION).exists()
Path(PRODUCTION).read_text()
open(PRODUCTION)
'''
        self.assertEqual(_scan_source(source), [])

    def test_detector_allows_explicit_isolated_fixtures(self) -> None:
        source = '''\
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import os
import subprocess
with TemporaryDirectory() as tmp:
    (Path(tmp) / ".sih").mkdir()
with mock.patch.dict(os.environ, {"HOME": "/tmp/b25-home"}):
    (Path.home() / ".sih" / "x").write_text("ok")
    Path("~/.sih/y").expanduser().write_text("ok")
    subprocess.run("echo ok > ~/.sih/x", shell=True)
with TemporaryDirectory() as tmp:
    os.environ["HOME"] = str(tmp)
    (Path.home() / ".sih" / "z").write_text("ok")
'''
        self.assertEqual(_scan_source(source), [])

    def test_detector_rejects_unisolated_home_and_shell_writes(self) -> None:
        source = '''\
from pathlib import Path
import os
import subprocess
(Path.home() / ".sih" / "x").write_text("bad")
os.path.expanduser("~/.sih/db")
subprocess.run("echo bad > /Users/moc/.sih/x", shell=True)
subprocess.run(["echo", "bad > /Users/moc/.sih/x"])
'''
        violations = _scan_source(source)
        self.assertEqual([item.line for item in violations], [4, 6])

    def test_detector_tracks_alias_and_fstring(self) -> None:
        source = '''\
from pathlib import Path
root = "/Users/moc/.sih"
name = "db"
Path(root, name).write_text("bad")
Path(f"{root}/{name}").write_text("bad")
(Path(root) / name).write_text("bad")
'''
        self.assertEqual([item.line for item in _scan_source(source)], [4, 5, 6])

    def test_explicit_allowlist_is_comment_only_and_line_local(self) -> None:
        source = '''\
from pathlib import Path
Path("/Users/moc/.sih/a").write_text("x")  # b25-allow-production-write: mocked negative fixture
Path("/Users/moc/.sih/b").write_text("x")
marker = "# b25-allow-production-write: not a comment"
Path("/Users/moc/.sih/c").write_text("x")
'''
        self.assertEqual([item.line for item in _scan_source(source)], [3, 5])


if __name__ == "__main__":
    unittest.main()
