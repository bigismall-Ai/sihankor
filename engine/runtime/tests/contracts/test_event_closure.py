#!/usr/bin/env python3
"""L1 事件闭集扫描器（只读）：可达事件型 − 活跑白名单 == 0。

为什么放在 `runtime/tests/`（而不是 `py/`）：
  - 被扫对象和闭集常量 `exec_audit.EXEC2_EVENT_TYPES` 都属 runtime 包；
  - `unittest discover -s tests` 自动收本件，不新增门禁装配面（不碰 py/gates.py
    的 CLI 注册表——那是法源／命令子系统），符合「只登记＋扫描＋测试」的边界；
  - 本件同时是可直跑的只读盘点脚本：末行一行 JSON，退出码 0＝绿、1＝红。

扫描面（R3-FINAL 待签 #4）：
  一 **字面量**：全仓 `ledger.append("...")`（大小写敏感；`py/tide_poc.py` 的
     `LEDGER` 是另一套普通列表账本，自带 `EVENT_TYPES` 闭集，不归本扫描器管）；
  二 **动态追加**：`ledger.append(<变量>, …)` 这类点必须先在
     `exec_audit.DYNAMIC_LEDGER_SITES` 登记（键＝`<相对路径>::<函数>`），
     未登记即红；登记了但代码里找不到该点也红（防表烂掉）。
  三 断言：`reachable − EXEC2_EVENT_TYPES == 0`；白名单里「预留无产出」的
     三型（RESERVED_EVENT_TYPES）单列点名，不当作漏登。

用法：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

已知边界（写清不扩）：只认直接 `…ledger.append` 调用；若将来出现
`lg = s.ledger; lg.append(…)` 这类别名转发，扫描器看不见——落码时按动态点登记，
或在评审中单列（本轮代码无此形态）。
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import devices as dev  # noqa: E402
from sihruntime.exec_audit import (  # noqa: E402
    DYNAMIC_LEDGER_SITES, EXEC2_EVENT_TYPES, RESERVED_EVENT_TYPES,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 目录级排除：构建产物与依赖，不是源码。
#: `generated` 在列：生成物面（题库批的下载缓存与靶场落在 generated/bench/）不入
#: git、不是本仓源码——扫它等于把几十个上游仓的源码也扫进来（慢且不是本仓责任）。
#: 结构识别不了时的极小兜底：Ledger 由组合根注入，文件顶部没有
#: `governance_ledger` import，无法用 import 结构证明它是治理账本。
GOVERNANCE_LEDGER_FALLBACK_FILES = {
    "py/governance_integration/ledger_appender.py":
        "Ledger is injected by the composition root; no top-level import",
}

SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", "target",
             "dist", "build", ".mypy_cache", ".pytest_cache", ".oqc",
             "generated",
             # 考场会话工作树（sih 验尸批 2026-11-17）：会话克隆是运行时数据的
             # 整份拷贝不是执法面本体——扫进去＝把每局考试的 worktree 都当
             # 「未登记动态点」误报（Mac 场会话住 runtime/.sessions 实证）。
             ".sessions",
             # 施工前副本（rig 批㊷ 的「有牙床」跑法 .b42-teeth.py）：它是**本仓
             # 源码的一份拷贝**（拿来跑新考题看施工前该红），不是本仓源码——
             # 扫进去等于把同一批文件扫两遍，落点路径全带 `.b42-pre/` 前缀，
             # 于是每个动态 append 点都变成「未登记动态点」误报。与 `generated`
             # 同类：副本不是源。
             ".b42-pre"}

#: 本批（B2）应登记进白名单的 14 型——测试逐型钉住，删一型即红。
BATCH_TYPES = {
    # intent.* 5
    "intent.compiled", "intent.degraded", "intent.skipped", "intent.reused",
    "intent.budget.exceeded",
    # external.* 2
    "external.requested", "external.called",
    # worktree.* 3（动态 append）
    "worktree.created", "worktree.removed", "worktree.force_removed",
    # 漂移补登 4
    "memory.changed", "memory.compacted", "model.answered", "unknown.rejected",
}


def _receiver_is_ledger(node: ast.AST, text: str) -> bool:
    """接收者名里含小写 `ledger`（`ledger`／`self.ledger`／`s._ledger`）。

    大小写敏感是刻意的：`py/tide_poc.py` 的 `LEDGER` 是普通 list，不在此面。
    """
    seg = ast.get_source_segment(text, node) or ""
    return "ledger" in seg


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
                symbols.add(f"{node.module}.{alias.name}" if node.module else alias.name)
    return modules, symbols


def _is_governance_only(tree: ast.AST) -> bool:
    """Skip only files proven to use I1 governance Ledger and no runtime ledger.

    Deliberately fail closed: mixed governance/runtime files are scanned in full.
    """
    modules, symbols = _imports(tree)
    governance = any(module == "governance_ledger" or module.startswith("governance_ledger.")
                     for module in modules)
    governance_ledger = any(symbol == "Ledger" or symbol.endswith(".Ledger")
                            for symbol in symbols)
    runtime_ledger = any(
        name in {"sihruntime.exec_audit", "sihruntime.ledger"}
        or name.startswith("sihruntime.exec_audit.")
        or name.startswith("sihruntime.ledger.")
        for name in modules | symbols
    )
    return governance and governance_ledger and not runtime_ledger


class _AppendVisitor(ast.NodeVisitor):
    def __init__(self, rel: str, text: str, literals: dict, dynamic: list):
        self.rel = rel
        self.text = text
        self.literals = literals
        self.dynamic = dynamic
        self.fns: list[str] = []

    def _fn(self) -> str:
        return self.fns[-1] if self.fns else "<module>"

    def visit_FunctionDef(self, node):
        self.fns.append(node.name)
        self.generic_visit(node)
        self.fns.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        func = node.func
        if (isinstance(func, ast.Attribute) and func.attr == "append"
                and _receiver_is_ledger(func.value, self.text) and node.args):
            site = f"{self.rel}::{self._fn()}"
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                self.literals.setdefault(arg.value, []).append(site)
            else:
                self.dynamic.append({
                    "site": site,
                    "file": self.rel,
                    "lineno": node.lineno,
                    "expr": ast.get_source_segment(self.text, arg) or "",
                })
        self.generic_visit(node)


def scan_repository(root: Path | str = REPO) -> dict:
    """只读扫全仓：返回字面量（按型→落点）与动态 append 点。"""
    root = Path(root).resolve()
    literals: dict[str, list[str]] = {}
    dynamic: list[dict] = []
    files = 0
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if any(part in SKIP_DIRS for part in Path(rel).parts):
            continue
        # I1 governance_ledger.Ledger.append 接收 AppendRequest/字典，不是
        # runtime 事件账本的 append(event_type, payload)；同名 receiver 不该
        # 被误报成未登记动态事件点。优先按 import 结构证明；结构认不出时
        # 只走上面写清原因的极小兜底名单。
        if rel in GOVERNANCE_LEDGER_FALLBACK_FILES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        if _is_governance_only(tree):
            continue
        files += 1
        _AppendVisitor(rel, text, literals, dynamic).visit(tree)
    return {"files": files, "literals": literals, "dynamic": dynamic}


def check(root: Path | str = REPO, whitelist=None, dynamic_sites=None) -> dict:
    """L1 判决：可达事件型 − 白名单 ＝ 空，且动态点全部登记。"""
    whitelist = set(EXEC2_EVENT_TYPES if whitelist is None else whitelist)
    dynamic_sites = dict(DYNAMIC_LEDGER_SITES if dynamic_sites is None
                         else dynamic_sites)
    scan = scan_repository(root)
    problems: list[str] = []

    reachable = set(scan["literals"])
    sites = sorted({row["site"] for row in scan["dynamic"]})
    for site in sites:
        if site not in dynamic_sites:
            rows = [r for r in scan["dynamic"] if r["site"] == site]
            where = ", ".join(f"{r['file']}:{r['lineno']}（{r['expr']}）"
                              for r in rows)
            problems.append(
                f"未登记动态 append 点：{site} @ {where}"
                "——先登记 DYNAMIC_LEDGER_SITES 再落码")
        else:
            reachable |= set(dynamic_sites[site])
    for site in sorted(dynamic_sites):
        if site not in sites:
            problems.append(f"DYNAMIC_LEDGER_SITES 登记了不存在的点：{site}（表已烂）")

    missing = sorted(reachable - whitelist)
    if missing:
        producers = []
        for type_ in missing:
            where = sorted(set(scan["literals"].get(type_, [])))
            if not where:
                where = [s for s, types in dynamic_sites.items() if type_ in types]
            producers.append(f"{type_} ← {', '.join(where) or '动态表'}")
        problems.append(f"可达事件型未登记（{len(missing)} 型）："
                        + "；".join(producers))

    # 预留型：白名单里先占位、账上暂无生产者；任一型被删或突然有生产者，都要改表。
    reserved_all = sorted(whitelist - reachable)
    lost_reserved = sorted(RESERVED_EVENT_TYPES - whitelist)
    if lost_reserved:
        problems.append(f"预留事件型被删出白名单：{lost_reserved}")
    produced_reserved = sorted(RESERVED_EVENT_TYPES & reachable)
    if produced_reserved:
        problems.append("预留事件型已有生产者，请从 RESERVED_EVENT_TYPES 移除："
                        f"{produced_reserved}")

    return {
        "ok": not problems,
        "root": str(Path(root).resolve()),
        "files_scanned": scan["files"],
        "reachable_n": len(reachable),
        "whitelist_n": len(whitelist),
        "missing": missing,
        "dynamic_sites": sites,
        "reserved": reserved_all,
        "reserved_known": sorted(RESERVED_EVENT_TYPES & whitelist),
        "declared_not_produced": sorted(set(reserved_all)
                                        - set(RESERVED_EVENT_TYPES)),
        "problems": problems,
    }


def _constant_from_text(text: str, name: str) -> set[str]:
    """从源码文本里读一个 set-of-str 常量（夹具用来做「删登记副本」）。"""
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    value = ast.literal_eval(node.value)
                    return set(value)
    raise AssertionError(f"源码里找不到常量 {name}")


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / "base.py").write_text("def base():\n    return 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


class _CaptureLedger:
    def __init__(self):
        self.types: list[str] = []

    def append(self, type_: str, payload: dict) -> dict:
        self.types.append(type_)
        return {"type": type_, "payload": payload}


class EventClosureL1(unittest.TestCase):
    """L1 正反双向：真白名单绿；副本删 3 型即红并指名。"""

    def test_repository_is_green(self):
        result = check()
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["missing"], [])
        # 可达面 = 40 个字面量 + worktree 3 个动态名 = 43；
        # B3 落产 external.requested／external.called／intent.budget.exceeded → 46；
        # B3 报表夹具（test_intent_b3_metering.py）落 intent.compiled／degraded／
        # skipped 三型 → 49（扫描器扫全仓 *.py，测试夹具也算可达面，如实计数）；
        # 工单批（AGT-17~20）动态点三处落 workorder.sealed／voided＋batch.judged
        # → 52。
        # B6（2026-11-10）：engine 落 intent.compiled／degraded／reused（回执记账），
        # 最后一型 `intent.reused` 也有生产者 → 53；白名单里只剩三型 reserved
        # 无产出（approval.denied／approval.expired／plan.started）。
        # 守卫批一（2026-11-11，RUL guard-law）：+2 型——`approval.batch_granted`
        # （批签回执，gateway.grant_batch 字面量落账）＋`guard.blocked`（绊线细节
        # 事件，gateway._guard_blocked 动态落账）→ 55。盖章批（2026-11-15，
        # law/construction-render）：+1 型——`render.mechanical`（验收执行面机械
        # 重渲，engine::_judge_and_finish 动态落账，用户裁定「盖章不给 LLM」）→ 56。
        # 批㊷（G2 在途可见性，2026-11-25）：+3 型——`model.request_started`／
        # `model.request_finished`／`model.request_backoff`（gateway.model_call 的
        # 旁路回调；事件名**字面量**落账→静态扫得到，不进动态表）→ 59。
        self.assertEqual(result["reachable_n"], 59)

    def test_whitelist_is_63_after_g2_batch(self):
        # 承 B2 的 53 钉与工单批 +3＝56；守卫批一 +2＝58；盖章批 +1
        # （render.mechanical，law/construction-render）＝59；批㊷（G2 在途可见性
        # ＋R7 补丁锁，2026-11-25）＋4＝63——在途三型＋`patch.testfile_blocked`。
        self.assertEqual(len(EXEC2_EVENT_TYPES), 63)
        self.assertTrue(BATCH_TYPES <= EXEC2_EVENT_TYPES,
                        sorted(BATCH_TYPES - EXEC2_EVENT_TYPES))
        # 工单批三型逐型钉住，删一型即红。
        self.assertTrue({"workorder.sealed", "workorder.voided",
                         "batch.judged"} <= EXEC2_EVENT_TYPES)
        # 守卫批一两型逐型钉住，删一型即红。
        self.assertTrue({"guard.blocked", "approval.batch_granted"}
                        <= EXEC2_EVENT_TYPES)
        # 批㊷ 四型逐型钉住，删一型即红（G2 在途三型 ＋ R7 补丁锁一型）。
        self.assertTrue({"model.request_started", "model.request_finished",
                         "model.request_backoff", "patch.testfile_blocked"}
                        <= EXEC2_EVENT_TYPES)

    def test_reserved_three_named(self):
        result = check()
        # 「差 3 型 reserved 且列名」——预留型必须仍在白名单、且仍无生产者。
        self.assertEqual(result["reserved_known"],
                         sorted({"approval.denied", "approval.expired",
                                 "plan.started"}))
        # B6 起 `intent.reused` 也有生产者（同题缓存命中）——白名单里除三型
        # reserved 外，其余全部可达。
        # 批㊷（2026-11-25）起有一型例外：`patch.testfile_blocked`（R7 补丁锁）
        # **已登记、生产者后到**——落点在 runtime/bench/runner.py，由 R7 批落账；
        # 白名单先落名＝fail-closed 的老规矩（「先登记后落产」），L1 不算它漏登。
        # R7 批落完那一行后，本断言改回 []。
        self.assertEqual(result["declared_not_produced"],
                         ["patch.testfile_blocked"])
        self.assertFalse({"external.requested", "external.called",
                          "intent.budget.exceeded", "intent.compiled",
                          "intent.degraded", "intent.reused"}
                         & set(result["declared_not_produced"]))

    def test_dynamic_site_must_be_registered(self):
        result = check(dynamic_sites={})
        self.assertFalse(result["ok"])
        joined = " ".join(result["problems"])
        self.assertIn("runtime/sihruntime/devices.py::_worktree_log", joined)
        self.assertIn("devices.py:", joined)
        self.assertIn("（event）", joined)
        self.assertIn("DYNAMIC_LEDGER_SITES", joined)

    def test_copy_without_three_worktree_types_is_red(self):
        """夹具：把真文件抄成副本，删掉 3 型 worktree 登记 → 必红并指名。"""
        source = (PATHS.get("runtime_sihruntime") / "exec_audit.py").read_text(encoding="utf-8")
        removed = ('    # `worktree.*` 3 型：devices 的 worktree_create／worktree_remove 动态落账。\n'
                   '    "worktree.created", "worktree.removed", "worktree.force_removed",\n')
        self.assertIn(removed, source)
        copy = source.replace(removed, "")
        mutated = _constant_from_text(copy, "EXEC2_EVENT_TYPES")
        self.assertEqual(len(mutated), 60)  # 63 − 3（批㊷ +4 后）
        result = check(whitelist=mutated)
        self.assertFalse(result["ok"])
        self.assertEqual(result["missing"],
                         ["worktree.created", "worktree.force_removed",
                          "worktree.removed"])
        joined = " ".join(result["problems"])
        for type_ in ("worktree.created", "worktree.removed",
                      "worktree.force_removed"):
            self.assertIn(type_, joined)
            self.assertIn("devices.py::_worktree_log", joined)

    def test_real_whitelist_text_extracts_same_set(self):
        """同一夹具的另一半：不删 → 从真文本读出的白名单与导入常量同 → 绿。"""
        source = (PATHS.get("runtime_sihruntime") / "exec_audit.py").read_text(encoding="utf-8")
        parsed = _constant_from_text(source, "EXEC2_EVENT_TYPES")
        self.assertEqual(parsed, set(EXEC2_EVENT_TYPES))
        self.assertTrue(check(whitelist=parsed)["ok"])

    def test_governance_structure_skip_but_mixed_scan_stays_red(self):
        """I1-only files skip structurally; mixed I1/runtime files still scan."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "governance_only.py").write_text(
                "from governance_ledger import Ledger\n"
                "def f(ledger, request):\n"
                "    ledger.append(request)\n",
                encoding="utf-8",
            )
            self.assertEqual(scan_repository(root)["dynamic"], [])
            self.assertTrue(check(root, dynamic_sites={})["ok"])

            (root / "mixed.py").write_text(
                "from governance_ledger import Ledger\n"
                "from sihruntime import exec_audit\n"
                "def f(ledger, request, event):\n"
                "    ledger.append(request)\n"
                "    ledger.append(event)\n",
                encoding="utf-8",
            )
            result = check(root, dynamic_sites={})
            self.assertFalse(result["ok"])
            self.assertIn("mixed.py::f", " ".join(result["problems"]))

    def test_worktree_fixture_captures_three_dynamic_names(self):
        """真调 worktree 三件，捕获 3 名，且 3 名都在动态允许表内。"""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            repo = _make_repo(tmp)
            cap = _CaptureLedger()
            created = dev.worktree_create(repo, "cap1", ledger=cap)
            dev.worktree_remove(repo, created["path"], ledger=cap)
            dirty = dev.worktree_create(repo, "cap2", ledger=cap)
            (Path(dirty["path"]) / "dirty.txt").write_text("x", encoding="utf-8")
            dev.worktree_remove(repo, dirty["path"], force=True, ledger=cap)
            for path in sorted(tmp.glob("sih-wt-*")):
                subprocess.run(["git", "worktree", "remove", "--force",
                                str(path)], cwd=repo, capture_output=True,
                               text=True)
        self.assertEqual(set(cap.types),
                         {"worktree.created", "worktree.removed",
                          "worktree.force_removed"})
        allowed = DYNAMIC_LEDGER_SITES["runtime/sihruntime/devices.py::_worktree_log"]
        self.assertTrue(set(cap.types) <= allowed)


def main() -> int:
    result = check()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
