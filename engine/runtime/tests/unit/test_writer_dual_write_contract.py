#!/usr/bin/env python3
"""A28 旧账本写入方契约回归（test_writer_dual_write_contract）。

本件固化 A22《OLD-LEDGER-WRITER-INVENTORY》的当前接线，而不是冒充生产写测试：
  - gate／lease／taskbook-runs／signoffs 的实时写径保留“条件双写”；
  - import_legacy／init_db／ledgerdb 通用 append／三流显式旧 NDJSON 回退径不得扩写页账。

做法分两层：
  1. AST 机械检查调用归属与开关位置，防止接线被删、挪出默认分支或加进排除径；
  2. 运行时哨兵探针只验证真实函数的调用顺序／分支，旧库写与页发射均用 mock 隔离。
因此本件不证明生产数据库、页文件、并发或故障恢复语义，也不跑 gates／signoff。

跑法（仓根 runtime）：
  env PYTHONPATH=.:../py PYTHONDONTWRITEBYTECODE=1 \
      SIH_LEDGER_DB=<A28>/ledger.sqlite SIH_LEDGER_HOME=<A28>/pages \
      HOME=<A28>/home TMPDIR=<A28>/tmp \
      python3 -m unittest tests.test_writer_dual_write_contract -v
"""
from __future__ import annotations

import ast
import contextlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import enforcement_registry as er  # noqa: E402
import lease  # noqa: E402
import ledgerdb  # noqa: E402
import signoff  # noqa: E402
import taskbook  # noqa: E402
from page_ledger import writer  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
from tests._ledger_mode import ModeSwitch  # noqa: E402

LEASE_POLICY_PATH = PATHS.get("core_law") / "lease-policy.toml"
TASKBOOK_POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"
DEFAULT_LEASE = PATHS.get("lease")
DEFAULT_RUNS = PATHS.get("taskbook_runs")


def _dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted_name(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _test_call_name(node: ast.AST) -> str:
    while isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        node = node.operand
    return _dotted_name(node.func) if isinstance(node, ast.Call) else ""


def _function(path: Path, name: str) -> ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = [node for node in tree.body
             if isinstance(node, ast.FunctionDef) and node.name == name]
    if len(found) != 1:
        raise AssertionError(f"{path}: 顶层函数 {name!r} 应恰一个，实得 {len(found)}")
    return found[0]


def _calls(node: ast.AST, name: str) -> list[ast.Call]:
    return [item for item in ast.walk(node)
            if isinstance(item, ast.Call) and _dotted_name(item.func) == name]


def _branch_if(fn: ast.FunctionDef, predicate: str) -> ast.If:
    found = [node for node in ast.walk(fn)
             if isinstance(node, ast.If) and _test_call_name(node.test) == predicate]
    if len(found) != 1:
        raise AssertionError(f"{fn.name}: 条件 {predicate!r} 应恰一个，实得 {len(found)}")
    return found[0]


def _is_page_effect_name(name: str) -> bool:
    lower = name.lower()
    return (name.startswith("_page_") or "dual_write" in lower
            or lower in {"writer.emit", "writer.close_batch"}
            or lower.startswith("page_ledger."))


def _page_effect_calls(node: ast.AST) -> list[ast.Call]:
    return [item for item in ast.walk(node)
            if isinstance(item, ast.Call) and _is_page_effect_name(_dotted_name(item.func))]


def _page_imports(node: ast.AST) -> list[ast.AST]:
    found: list[ast.AST] = []
    for item in ast.walk(node):
        if isinstance(item, ast.ImportFrom) and (item.module or "").startswith("page_ledger"):
            found.append(item)
        elif isinstance(item, ast.Import) and any(
                alias.name.startswith("page_ledger") for alias in item.names):
            found.append(item)
    return found


def _page_strings(node: ast.AST) -> list[ast.Constant]:
    return [item for item in ast.walk(node)
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
            and "page_ledger" in item.value]


def _ids(nodes: list[ast.AST]) -> set[int]:
    return {id(node) for node in nodes}


class WriterDualWriteContract(unittest.TestCase):
    """A28：静态接线契约＋隔离哨兵探针；不写生产库、不写真页。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="a28-writer-contract-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        keys = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
                "SIH_SIGNOFF_PAGE_LEDGER", "HOME", "TMPDIR")
        self._saved_env = {key: os.environ.get(key) for key in keys}
        self.addCleanup(self._restore_env)
        for name in ("home", "tmp", "pages"):
            (self.root / name).mkdir()
        os.environ["SIH_LEDGER_DB"] = str(self.root / "ledger.sqlite")
        os.environ["SIH_LEDGER_HOME"] = str(self.root / "pages")
        # 模式：双写开着——走**沙箱政策件**的 [page.mode] 段（旧旗已作废，R97.1／R97.2）。
        self._mode_switch = ModeSwitch()
        self.addCleanup(self._mode_switch.close)
        self._mode_switch.on()
        os.environ["HOME"] = str(self.root / "home")
        os.environ["TMPDIR"] = str(self.root / "tmp")
        self.lease_policy = lease.load_policy(LEASE_POLICY_PATH)
        self.taskbook_policy = taskbook.load_policy(TASKBOOK_POLICY_PATH)

    def _restore_env(self) -> None:
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _lease_draft(self, lease_id: str) -> dict:
        return {
            "lease_id": lease_id, "event": "sealed", "ts": "2026-12-06T00:00:00Z",
            "branch": "law/a28-contract", "base_commit": "0" * 40,
            "worktree": "", "holder": "test", "sealed_at": "2026-12-06T00:00:00Z",
            "run_id": "run-a28-contract", "note": "A28 契约探针",
        }

    def _run_draft(self, run_id: str) -> dict:
        row = {field: "" for field in self.taskbook_policy["runs"]["fields"]}
        row.update({
            "run_id": run_id, "event": "dispatched", "ts": "2026-12-06T00:01:00Z",
            "spec_path": "spec.md", "spec_sha256": "f" * 64,
            "branch": "law/a28-contract", "worktree": "", "backend": "local",
            "seat": "G", "session_pid": 0, "output_file": "", "note": "A28 契约探针",
            "steps": [],
        })
        return row

    def _assert_no_page_effects(self, node: ast.AST | list[ast.stmt], label: str) -> None:
        if isinstance(node, list):
            node = ast.Module(body=node, type_ignores=[])
        self.assertEqual(_page_effect_calls(node), [], f"{label} 不得调用页账写面")
        self.assertEqual(_page_imports(node), [], f"{label} 不得导入页账写面")
        self.assertEqual(_page_strings(node), [], f"{label} 不得动态寻址页账写面")

    def _assert_page_calls_only_in(self, fn: ast.FunctionDef,
                                   branches: list[ast.If] | ast.If, label: str) -> None:
        if isinstance(branches, ast.If):
            branches = [branches]
        allowed = _ids([call for branch in branches
                        for stmt in branch.body for call in _page_effect_calls(stmt)])
        unexpected = [call for call in _page_effect_calls(fn) if id(call) not in allowed]
        self.assertEqual(unexpected, [], f"{label} 的页账调用只能位于实时写分支")

    # ── 静态接线契约（R98.5 只写页接线后的形状：三态各就各位） ────────────
    def test_gate_default_branch_owns_page_emit(self) -> None:
        fn = _function(PATHS.get("enforcement_registry_src"), "append_ledger_row")
        branch = _branch_if(fn, "_is_default_ledger")
        only = _branch_if(fn, "_writer.page_only_write_enabled")
        old = _calls(branch, "ledgerdb.append_event")
        page = _calls(branch, "_page_ledger_emit_gate")
        self.assertEqual(len(old), 1, "gate 默认分支仍须保留旧 SQLite 写（legacy/dual）")
        self.assertEqual(len(page), 2, "gate 默认分支＝只写页一发＋双写径一发")
        self.assertTrue(any(isinstance(stmt, ast.Return) for stmt in only.body),
                        "gate 只写页分支必须早退（不落到旧库写）")
        self.assertLess(only.lineno, old[0].lineno,
                        "只写页的分流必须在开旧库之前判（不开旧库）")
        only_emits = _calls(only, "_page_ledger_emit_gate")
        self.assertEqual(len(only_emits), 1, "只写页分支必须接页账发射器")
        dual_emit = [call for call in page if id(call) not in _ids(only_emits)]
        self.assertEqual(len(dual_emit), 1, "双写径应恰余一发")
        self.assertLess(old[0].lineno, dual_emit[0].lineno,
                        "双写形态必须先落旧账再发页（影子期口径不变）")
        self._assert_no_page_effects(branch.orelse, "gate 显式 NDJSON 回退分支")
        self._assert_page_calls_only_in(fn, [branch, only], "gate")

    def test_lease_default_helper_owns_page_emit_and_file_branch_has_none(self) -> None:
        append_fn = _function(PATHS.get("file_py_lease_py"), "append_event")
        route = _branch_if(append_fn, "_is_db_ledger")
        only = _branch_if(append_fn, "_writer.page_only_write_enabled")
        db_call = _calls(route, "_append_event_db")
        self.assertEqual(len(db_call), 1,
                         "lease 默认分支必须走 DB 写helper（legacy/dual）")
        self.assertTrue(any(isinstance(stmt, ast.Return) for stmt in only.body),
                        "lease 只写页分支必须早退（不开旧库）")
        self.assertLess(only.lineno, db_call[0].lineno,
                        "只写页的分流必须在 DB 写 helper 之前判（不开旧库）")
        self.assertEqual(len(_calls(only, "_page_ledger_emit_lease")), 1,
                         "lease 只写页分支必须接页账发射器")
        self.assertEqual(len(_calls(only, "_page_ledger_close_lease_if_terminal")), 1,
                         "lease 只写页分支必须接终局收口（replay=None 形）")
        self._assert_no_page_effects(route.orelse, "lease 显式 NDJSON 回退分支")
        self._assert_page_calls_only_in(append_fn, [route, only], "lease 路由")

        helper = _function(PATHS.get("file_py_lease_py"), "_append_event_db")
        old = _calls(helper, "ldb.append_event")
        page = _calls(helper, "_page_ledger_emit_lease")
        self.assertEqual(len(old), 1, "lease DB helper 必须写旧 SQLite 流")
        self.assertEqual(len(page), 1, "lease DB helper 必须接页账发射器")
        self.assertLess(old[0].lineno, page[0].lineno, "lease 必须先落旧账再发页")

    def test_taskbook_default_branch_owns_page_emit(self) -> None:
        fn = _function(PATHS.get("taskbook_src"), "append_run_event")
        branch = _branch_if(fn, "_is_default_runs_path")
        only = _branch_if(fn, "_writer.page_only_write_enabled")
        old = _calls(branch, "ld.append_event")
        page = _calls(branch, "_page_ledger_emit_taskbook")
        self.assertEqual(len(old), 1, "taskbook 默认分支仍须保留旧 SQLite 写（legacy/dual）")
        self.assertEqual(len(page), 2, "taskbook 默认分支＝只写页一发＋双写径一发")
        self.assertTrue(any(isinstance(stmt, ast.Return) for stmt in only.body),
                        "taskbook 只写页分支必须早退（不开旧库）")
        self.assertLess(only.lineno, _calls(branch, "_runs_db")[0].lineno,
                        "只写页的分流必须在开旧库之前判（不开旧库）")
        only_emits = _calls(only, "_page_ledger_emit_taskbook")
        self.assertEqual(len(only_emits), 1, "只写页分支必须接页账发射器")
        dual_emit = [call for call in page if id(call) not in _ids(only_emits)]
        self.assertEqual(len(dual_emit), 1, "双写径应恰余一发")
        self.assertLess(old[0].lineno, dual_emit[0].lineno,
                        "双写形态必须先落旧账再发页（影子期口径不变）")
        self._assert_no_page_effects(branch.orelse, "taskbook 显式 NDJSON 回退分支")
        self._assert_page_calls_only_in(fn, [branch, only], "taskbook")

    def test_signoff_page_emit_is_conditional_and_after_file_append(self) -> None:
        fn = _function(PATHS.get("file_py_signoff_py"), "_append_event")
        only = _branch_if(fn, "signoff_page_only_enabled")
        dual = _branch_if(fn, "signoff_page_enabled")
        page_only_calls = _calls(only, "_page_dual_write")
        dual_calls = _calls(dual, "_page_dual_write")
        self.assertEqual(len(page_only_calls), 1, "signoff 只写页分支必须接页账双写")
        self.assertEqual(len(dual_calls), 1, "signoff 双写开关体内必须接页账双写")
        self.assertTrue(any(isinstance(stmt, ast.Return) for stmt in only.body),
                        "signoff 只写页分支必须早退（不开旧台账）")
        old_open = _calls(fn, "open")
        self.assertEqual(len(old_open), 1,
                         "signoff 应保留旧 NDJSON 追加入口（legacy/dual）")
        self.assertLess(only.lineno, old_open[0].lineno,
                        "signoff 只写页的分流必须在开旧台账之前判（不开旧台账）")
        self.assertLess(old_open[0].lineno, dual.lineno,
                        "signoff 双写必须先落旧账再条件发页")
        self._assert_page_calls_only_in(fn, [only, dual], "signoff")

    def test_sign_d0_page_only_branch_skips_legacy_chain(self) -> None:
        """sign_d0（D0 自动签第二写入口）只写页形态：不发旧台账、不读旧账链（prev 不取）。"""
        fn = _function(REPO / "py" / "signoff.py", "sign_d0")
        only = _branch_if(fn, "signoff_page_only_enabled")
        self.assertTrue(any(isinstance(stmt, ast.Return) for stmt in only.body),
                        "sign_d0 只写页分支必须早退")
        self.assertEqual(len(_calls(only, "_page_dual_write")), 1,
                         "sign_d0 只写页分支必须接页账双写")
        self.assertEqual(len(_calls(only, "load_events")), 0,
                         "sign_d0 只写页分支不得读旧台账链（取号不读旧库）")
        self.assertEqual(len(_calls(fn, "open")), 1,
                         "sign_d0 保留旧 NDJSON 追加入口（legacy/dual）")

    def test_legacy_import_init_and_generic_append_have_no_page_effects(self) -> None:
        for name in ("import_legacy", "init_db", "append_event"):
            with self.subTest(function=name):
                fn = _function(PATHS.get("file_py_ledgerdb_py"), name)
                self._assert_no_page_effects(fn, f"ledgerdb.{name}")

    def test_three_page_emitters_are_flag_guarded(self) -> None:
        cases = (
            (PATHS.get("enforcement_registry_src"), "_page_ledger_emit_gate"),
            (PATHS.get("file_py_lease_py"), "_page_ledger_emit_lease"),
            (PATHS.get("taskbook_src"), "_page_ledger_emit_taskbook"),
        )
        for path, name in cases:
            with self.subTest(function=name):
                fn = _function(path, name)
                guard = _branch_if(fn, "writer.page_write_enabled")
                self.assertTrue(any(isinstance(stmt, ast.Return) for stmt in guard.body),
                                f"{name} 页写关闭时必须直接返回")
                emits = _calls(fn, "writer.emit")
                self.assertEqual(len(emits), 1, f"{name} 应恰有一个页发射点")
                self.assertLess(guard.lineno, emits[0].lineno,
                                f"{name} 必须先判页写再发页")

    # ── 运行时哨兵探针（mock 隔离，不冒充生产写测试）────────────────────
    def test_gate_default_path_appends_old_then_page(self) -> None:
        order: list[str] = []

        def old_side(*_args, **_kwargs):
            order.append("old")
            return {"payload": {}}

        def page_side(*_args, **_kwargs):
            order.append("page")

        with mock.patch.object(er, "git_head", return_value="a" * 40), \
                mock.patch.object(er, "git_dirty", return_value=False), \
                mock.patch.object(er, "gates_sha", return_value="b" * 16), \
                mock.patch.object(er, "_gate_conn") as gate_conn, \
                mock.patch.object(er.ledgerdb, "append_event", side_effect=old_side) as old, \
                mock.patch.object(er, "_page_ledger_emit_gate", side_effect=page_side) as page:
            row = er.append_ledger_row({"自检": "ok"})
        self.assertEqual(row["commit"], "a" * 40)
        self.assertEqual(order, ["old", "page"], "gate 实时径顺序变为旧账→页账")
        old.assert_called_once()
        page.assert_called_once_with(row)
        gate_conn.return_value.close.assert_called_once()

    def test_gate_explicit_ndjson_path_has_no_page_effect(self) -> None:
        path = self.root / "gate-explicit.ndjson"
        with mock.patch.object(er, "git_head", return_value="a" * 40), \
                mock.patch.object(er, "git_dirty", return_value=False), \
                mock.patch.object(er, "gates_sha", return_value="b" * 16), \
                mock.patch.object(er, "_gate_conn") as gate_conn, \
                mock.patch.object(er, "_page_ledger_emit_gate") as page, \
                mock.patch.object(writer, "emit", side_effect=AssertionError("显式旧径不得发页")):
            er.append_ledger_row({"自检": "ok"}, ledger_path=path)
        self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)
        page.assert_not_called()
        gate_conn.assert_not_called()

    def test_lease_default_path_appends_old_then_page(self) -> None:
        order: list[str] = []
        conn = mock.MagicMock()
        ldb = mock.MagicMock()

        def old_side(*_args, **_kwargs):
            order.append("old")
            return {"payload": dict(self._lease_draft("ls-a28-default")),
                    "prev_hash": "prev", "hash": "hash"}

        def page_side(*_args, **_kwargs):
            order.append("page")

        @contextlib.contextmanager
        def fake_db_conn(_path):
            yield conn, {}

        ldb.append_event.side_effect = old_side
        with mock.patch.object(lease, "_db_conn", fake_db_conn), \
                mock.patch.object(lease, "_db_module", return_value=ldb), \
                mock.patch.object(lease, "_page_ledger_emit_lease", side_effect=page_side) as page, \
                mock.patch.object(lease, "_page_ledger_close_lease_if_terminal"):
            row = lease.append_event(self._lease_draft("ls-a28-default"),
                                     DEFAULT_LEASE, self.lease_policy)
        self.assertEqual(row["lease_id"], "ls-a28-default")
        self.assertEqual(order, ["old", "page"], "lease 实时径顺序变为旧账→页账")
        ldb.append_event.assert_called_once()
        page.assert_called_once()

    def test_lease_explicit_ndjson_path_has_no_page_effect(self) -> None:
        path = self.root / "lease-explicit.ndjson"
        with mock.patch.object(lease, "_append_event_db") as db_write, \
                mock.patch.object(lease, "_page_ledger_emit_lease") as page, \
                mock.patch.object(writer, "emit", side_effect=AssertionError("显式旧径不得发页")):
            lease.append_event(self._lease_draft("ls-a28-file"), path, self.lease_policy)
        self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)
        db_write.assert_not_called()
        page.assert_not_called()

    def test_taskbook_default_path_appends_old_then_page(self) -> None:
        order: list[str] = []
        conn = mock.MagicMock()
        ld = mock.MagicMock()

        def old_side(*_args, **_kwargs):
            order.append("old")
            return {"payload": {}}

        def page_side(*_args, **_kwargs):
            order.append("page")

        ld.append_event.side_effect = old_side
        with mock.patch.object(taskbook, "_runs_db", return_value=(conn, ld, {})), \
                mock.patch.object(taskbook, "_ensure_legacy_imported"), \
                mock.patch.object(taskbook, "_page_ledger_emit_taskbook",
                                  side_effect=page_side) as page:
            row = taskbook.append_run_event(self._run_draft("run-a28-default"),
                                            DEFAULT_RUNS, self.taskbook_policy)
        self.assertEqual(row["run_id"], "run-a28-default")
        self.assertEqual(order, ["old", "page"], "taskbook 实时径顺序变为旧账→页账")
        ld.append_event.assert_called_once()
        page.assert_called_once_with(row)
        conn.close.assert_called_once()

    def test_taskbook_explicit_ndjson_path_has_no_page_effect(self) -> None:
        path = self.root / "runs-explicit.ndjson"
        with mock.patch.object(taskbook, "_runs_db") as runs_db, \
                mock.patch.object(taskbook, "_page_ledger_emit_taskbook") as page, \
                mock.patch.object(writer, "emit", side_effect=AssertionError("显式旧径不得发页")):
            taskbook.append_run_event(self._run_draft("run-a28-file"),
                                      path, self.taskbook_policy)
        self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)
        runs_db.assert_not_called()
        page.assert_not_called()

    def test_signoff_dual_write_follows_flag(self) -> None:
        event = {"kind": "evidence_signed", "packet_hash": "c" * 64}
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                path = self.root / f"signoff-{enabled}.ndjson"
                with mock.patch.object(signoff, "signoff_page_enabled", return_value=enabled), \
                        mock.patch.object(signoff, "_page_dual_write") as page:
                    returned = signoff._append_event(path, event)
                self.assertIs(returned, event)
                self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 1)
                if enabled:
                    page.assert_called_once_with(event, path)
                else:
                    page.assert_not_called()

    def test_import_legacy_has_no_page_effect(self) -> None:
        src = self.root / "legacy-gate.ndjson"
        src.write_text(json.dumps({
            "ts": "2026-12-06T00:00:00Z", "commit": "d" * 40, "dirty": False,
            "gates": {"自检": "ok"}, "gates_sha": "e" * 16,
        }, ensure_ascii=False) + "\n", encoding="utf-8")
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        ledgerdb.init_db(conn)
        with mock.patch.object(writer, "page_ledger_enabled", return_value=True), \
                mock.patch.object(writer, "emit",
                                  side_effect=AssertionError("import_legacy 不得发页")):
            result = ledgerdb.import_legacy(conn, "gate", src, ledgerdb.load_policy())
        self.assertEqual(result["imported"], 1)
        rows = list(ledgerdb.iter_events(conn, "gate"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["origin"], "legacy")

    def test_init_db_has_no_page_effect(self) -> None:
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        with mock.patch.object(writer, "page_ledger_enabled", return_value=True), \
                mock.patch.object(writer, "emit",
                                  side_effect=AssertionError("init_db 不得发页")):
            ledgerdb.init_db(conn)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='events'"
        ).fetchone()[0], 1)

    def test_generic_append_event_has_no_page_effect(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        ledgerdb.init_db(conn)
        with mock.patch.object(writer, "page_ledger_enabled", return_value=True), \
                mock.patch.object(writer, "emit",
                                  side_effect=AssertionError("ledgerdb.append_event 不得发页")):
            ledgerdb.append_event(conn, "gate", "gate_run", "f" * 40,
                                  {"commit": "f" * 40}, ts="2026-12-06T00:00:00Z")
        self.assertEqual(ledgerdb.count_events(conn, "gate"), 1)


if __name__ == "__main__":
    unittest.main()
