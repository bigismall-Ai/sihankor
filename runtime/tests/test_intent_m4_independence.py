"""M4：独立交付验证——本仓意图管线不许碰 `sia-harness/` 与 `experiments/`。

用户裁定（M4）：预研件全部拆解重编排后，`sih` 必须能**独立交付**。本件把「独立」
落成两条可复算的证据：

  一 运行时拦截（在进程内跑一单）
     用 monkeypatch＋`sys.addaudithook` 拦住 `open`／`Path.read_text`／
     `os.scandir`／`subprocess.*`／`os.system` 等入口：任何指向
     `<工作区>/sia-harness` 或 `<工作区>/experiments` 的访问即记违例并抛错；
     `subprocess` 一律拒绝（本单必须零子进程）。在此护栏内真跑
     `pipeline.decompose`（脚本 provider）＋`fold`＋`metrics`＋`readings`＋
     `compress`，跑完断言违例为空。

  二 静态扫描（源码面）
     `intentpipe/**` 里出现 `sia-harness`／`experiments/`／`/Users/` 即红；
     出现 `subprocess` 即红——两处例外写死在下面并各有理由：
       * `assets/ASSETS-PROVENANCE.md`：出处文本，记录的正是源件路径（不是代码路径）；
       * `adapter.py`：B4 保留的**兼容／回退面**（显式设 `SIH_INTENTPIPE_CMD` 才走），
         默认链路不 import 它。测试同时钉住「其余模块模块级不得 import adapter」。

护栏本身先做负例自证（打开禁域／读禁域／起子进程都必须被抓），免得「全绿」
只是护栏没生效。
"""
from __future__ import annotations

import ast
import builtins
import json
import os
import pathlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime.intentpipe import (compress, fold, metrics, pipeline,  # noqa: E402
                                   readings as readings_mod)
from sihruntime.intentpipe import cards  # noqa: E402
from sihruntime.intentpipe import fill as fill_mod  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

PACKAGE = PATHS.get("runtime_sihruntime") / "intentpipe"
ASSETS = PACKAGE / "assets"
SILVER = ASSETS / "silver"

# 工作区根＝runtime/ 的上一级（worktree 也在其下；禁域只是它的两个子目录）。
WORKSPACE = RUNTIME.parents[1]
FORBIDDEN_ROOTS = tuple(os.path.realpath(str(WORKSPACE / name))
                        for name in ("sia-harness", "experiments"))

TEXT_EXEMPT = {"assets/ASSETS-PROVENANCE.md"}
SUBPROCESS_EXEMPT = {"adapter.py"}
FORBIDDEN_TEXT = ("/Users/", "sia-harness", "experiments/")


# ── 路径判定 ────────────────────────────────────────────────────────────────
def _real_path(value):
    """把入口参数归一成绝对 realpath；不是路径（如文件描述符）→ None。"""
    if isinstance(value, int):
        return None
    try:
        raw = os.fspath(value)
    except TypeError:
        return None
    if isinstance(raw, bytes):
        raw = os.fsdecode(raw)
    if not raw:
        return None
    if not os.path.isabs(raw):
        raw = os.path.join(os.getcwd(), raw)
    return os.path.realpath(raw)


def _forbidden_root(value):
    path = _real_path(value)
    if path is None:
        return None
    for root in FORBIDDEN_ROOTS:
        if path == root or path.startswith(root + os.sep):
            return root
    return None


# ── 护栏：monkeypatch 各入口＋一条审计钩子（钩子只能注册一次） ────────────────
_GUARD = None


def _audit(event, args):
    guard = _GUARD
    if guard is None or not guard.active:
        return
    if event == "open":
        guard.check("audit.open", args[0] if args else "")
    elif event in ("subprocess.Popen", "os.system", "os.posix_spawn",
                   "os.exec", "os.spawn"):
        guard.subprocess_calls += 1
        raise guard.violation("audit." + event, repr(args[:1]))


sys.addaudithook(_audit)


class IndependenceGuard:
    """把「碰禁域／起子进程」变成当场报错＋一笔违例记录。"""

    def __init__(self):
        self.violations: list[str] = []
        self.subprocess_calls = 0
        self.active = False
        self._undo: list[tuple[object, str, object]] = []

    # -- 记账 ---------------------------------------------------------------
    def violation(self, kind: str, target: str) -> RuntimeError:
        message = f"独立性违例（{kind}）：{target}"
        self.violations.append(message)
        return RuntimeError(message)

    def check(self, kind: str, value) -> None:
        root = _forbidden_root(value)
        if root is not None:
            raise self.violation(kind, f"{value}（禁域 {root}）")

    # -- patch 工具 ---------------------------------------------------------
    def _patch(self, owner, name: str, replacement) -> None:
        self._undo.append((owner, name, getattr(owner, name)))
        setattr(owner, name, replacement)

    def _block_subprocess(self, name: str):
        def blocked(*args, **kwargs):
            self.subprocess_calls += 1
            raise self.violation("subprocess", f"{name}{args[:1]!r}")
        return blocked

    def __enter__(self):
        global _GUARD
        _GUARD = self
        self.active = True

        real_open = builtins.open
        real_path_open = pathlib.Path.open
        real_scandir = os.scandir

        def guarded_open(file, *args, **kwargs):
            self.check("open", file)
            return real_open(file, *args, **kwargs)

        def guarded_path_open(path, *args, **kwargs):
            self.check("Path.open", path)
            return real_path_open(path, *args, **kwargs)

        def guarded_scandir(path="."):
            self.check("os.scandir", path)
            return real_scandir(path)

        self._patch(builtins, "open", guarded_open)
        self._patch(pathlib.Path, "open", guarded_path_open)
        self._patch(os, "scandir", guarded_scandir)
        for name in ("run", "Popen", "call", "check_call", "check_output"):
            self._patch(subprocess, name, self._block_subprocess(name))
        for name in ("system", "popen", "fork", "posix_spawn", "spawnv"):
            if hasattr(os, name):
                self._patch(os, name, self._block_subprocess("os." + name))
        return self

    def __exit__(self, *exc_info):
        for owner, name, original in reversed(self._undo):
            setattr(owner, name, original)
        self._undo.clear()
        self.active = False
        return False


# ── 夹具：脚本 provider（零网络，与 M1/M3 同口径） ──────────────────────────
class ScriptedProvider:
    def __init__(self, answers, tokens=100):
        self.answers = list(answers)
        self.tokens = tokens
        self.requests: list[dict] = []

    def complete(self, request: dict) -> dict:
        self.requests.append(request)
        if not self.answers:
            raise AssertionError("脚本答案用尽（管线问得比预期多）")
        return {"action": "final", "text": self.answers.pop(0),
                "usage": {"tokens": self.tokens}, "stop_reason": "stop"}


def _root_answer(children):
    return json.dumps({
        "title": "修一个登录超时的回退路径",
        "covers": list(cards.ROOT_POINTS),
        "faces": [f"f{i + 1}" for i in range(len(children))],
        "children": [{"title": title, "face": f"f{i + 1}"}
                     for i, title in enumerate(children)],
        "leaf": False,
    }, ensure_ascii=False)


def _child_answer(title):
    return json.dumps({
        "title": title,
        "covers": list(cards.CHILD_POINTS),
        "faces": [], "children": [], "leaf": True,
    }, ensure_ascii=False)


def _scripted_fill(titles=("定位超时分支", "改回退逻辑", "补一条回归测试")):
    provider = ScriptedProvider([_root_answer(list(titles))]
                                + [_child_answer(t) for t in titles])
    return provider, fill_mod.from_provider(provider)


def _new_modules_under_forbidden(before: set[str]) -> list[str]:
    bad = []
    for name in sorted(set(sys.modules) - before):
        module = sys.modules.get(name)
        location = getattr(module, "__file__", "") or ""
        if location and _forbidden_root(location):
            bad.append(f"{name} <- {location}")
    return bad


class GuardIsNotANoOp(unittest.TestCase):
    """零：护栏自己先过负例——防「全绿」其实是没拦住。"""

    def test_blocks_open_and_path_read(self):
        guard = IndependenceGuard()
        target = FORBIDDEN_ROOTS[0] + os.sep + "workshop" + os.sep + "probe.txt"
        with guard:
            with self.assertRaises(RuntimeError):
                open(target, "r", encoding="utf-8")          # noqa: SIM115
            with self.assertRaises(RuntimeError):
                Path(target).read_text(encoding="utf-8")
            with self.assertRaises(RuntimeError):
                os.scandir(FORBIDDEN_ROOTS[1])
        self.assertEqual(len(guard.violations), 3, guard.violations)
        self.assertTrue(all("独立性违例" in row for row in guard.violations))

    def test_blocks_subprocess(self):
        guard = IndependenceGuard()
        with guard:
            with self.assertRaises(RuntimeError):
                subprocess.run(["true"], check=False)
            with self.assertRaises(RuntimeError):
                subprocess.check_output(["true"])
        self.assertEqual(guard.subprocess_calls, 2)
        self.assertEqual(len(guard.violations), 2, guard.violations)

    def test_allows_this_repo(self):
        guard = IndependenceGuard()
        with guard:
            text = (PACKAGE / "pipeline.py").read_text(encoding="utf-8")
        self.assertIn("def decompose", text)
        self.assertEqual(guard.violations, [])


class IndependentDecompose(unittest.TestCase):
    """一：护栏内真跑 decompose＋fold＋metrics＋readings＋compress，零违例。"""

    def test_one_shot_never_touches_forbidden_roots(self):
        provider, fill_fn = _scripted_fill()
        before = set(sys.modules)
        guard = IndependenceGuard()
        with guard:
            out = pipeline.decompose("修一个登录超时的回退路径", fill=fill_fn)
            self.assertTrue(out["ok"], out)
            tree = out["tree"]
            folded = fold.fold(tree)
            info = metrics.tree_metrics(folded["tree"])
            readings = readings_mod.assemble(
                folded["tree"], calls=out["readings"]["calls"],
                tokens=out["readings"]["tokens"],
                elapsed_ms=out["readings"]["elapsed_ms"])
            case = json.loads((SILVER / "K-207.json").read_text(encoding="utf-8"))
            matched = readings_mod.assemble(folded["tree"], silver=case)
            packed = compress.compress_tree(tree, budget=600)
        self.assertEqual(guard.violations, [])
        self.assertEqual(guard.subprocess_calls, 0)
        self.assertEqual(_new_modules_under_forbidden(before), [])

        # 管线自己的读数仍然成立（不是靠护栏把活跳过）。
        self.assertEqual(out["readings"]["calls"], 4)
        self.assertEqual(out["readings"]["tokens"], 400)
        self.assertEqual(out["readings"]["nodes"], len(tree["nodes"]))
        self.assertGreaterEqual(info["nodes"], 3)
        self.assertEqual(readings["nodes"], info["nodes"])
        self.assertEqual(readings["edges"], info["edges"])
        self.assertEqual(out["readings"]["edges"], len(tree["edges"]))
        self.assertEqual(matched["silver_id"], "K-207")
        self.assertIsInstance(matched["edge_f1"]["F1"], float)
        self.assertTrue(packed["ok"], packed)
        self.assertLessEqual(packed["tokens"], 600)
        self.assertIn("intent-tree:", packed["text"])

    def test_no_port_configured_fails_closed_without_touching_disk(self):
        before = set(sys.modules)
        guard = IndependenceGuard()
        with mock.patch.dict(os.environ, {"SIH_BASE_URL": "",
                                          "SIH_INTENTPIPE_CMD": ""}, clear=False):
            with guard:
                out = pipeline.decompose("修一个登录超时的回退路径", fill=None)
        self.assertFalse(out["ok"], out)
        self.assertEqual(out["reason"], "upstream_unavailable")
        self.assertEqual(guard.violations, [])
        self.assertEqual(guard.subprocess_calls, 0)
        self.assertEqual(_new_modules_under_forbidden(before), [])


class StaticSurface(unittest.TestCase):
    """二：源码面静态扫描（例外写死且各带理由）。"""

    def _files(self):
        for path in sorted(PACKAGE.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            yield path, path.relative_to(PACKAGE).as_posix()

    def test_no_forbidden_paths_in_source(self):
        bad = []
        for path, rel in self._files():
            if rel in TEXT_EXEMPT:
                continue
            text = path.read_text(encoding="utf-8")
            for needle in FORBIDDEN_TEXT:
                if needle in text:
                    bad.append(f"{rel}: {needle}")
        self.assertEqual(bad, [])

    def test_subprocess_only_in_documented_compat_adapter(self):
        bad = []
        for path, rel in self._files():
            if path.suffix != ".py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                roots: list[str] = []
                if isinstance(node, ast.Import):
                    roots = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    roots = [(node.module or "").split(".")[0]]
                if "subprocess" in roots and rel not in SUBPROCESS_EXEMPT:
                    bad.append(f"{rel}: import subprocess")
        self.assertEqual(bad, [])

    def test_adapter_is_the_opt_in_bridge_only(self):
        text = (PACKAGE / "adapter.py").read_text(encoding="utf-8")
        # 例外不是白名单擦屁股：它必须自证是「显式开才走」的兼容面。
        self.assertIn("SIH_INTENTPIPE_CMD", text)
        self.assertIn("兼容", text)
        bad = []
        for path in sorted(PACKAGE.glob("*.py")):
            if path.name == "adapter.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                names = [alias.name for alias in node.names]
                module = node.module or ""
                if "adapter" in names or module.endswith("adapter"):
                    if node.col_offset == 0:      # 模块级 import＝默认链路被拖上桥
                        bad.append(f"{path.name}:{node.lineno}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
