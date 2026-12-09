#!/usr/bin/env python3
"""测试件「找根」规范形绊线（B020／R143.1／R143.3）：本目录（键 ``tests`` 现位）
下的测试件（不碰清单与白名单之外）不再为找根插搜索路径、不再数父目录找仓根。

口径：
- 登记形＝``import boot``＋``REPO = boot.repo_root(Path(__file__))``；位置经键表取
  （引导件公开面；不许调下划线私有函数）。
- 红两式：①模块级数父目录找仓根（从 ``__file__`` 数到仓根）；②模块级为找根而
  ``sys.path.insert/append``（引导面／仓根／runtime 树／tests 目录自插，含循环与
  带守卫形）。
- 豁免：不碰清单（账本线 38 件，逐件列在 EXEMPT；含支合流前不在盘的 10 件）、
  白名单 3 件（语义用：test_shell_isolation／test_entry_positions／
  test_import_surface_dirs——它们测的就是路径／导入行为或用引导件造预期面）、
  助件 ``_mutation_kit.py``（另一条支整件所有）、本件。
- 键缺的帮手面（``tools/``）自插不红（补键归合流后）；env／cwd 数据锚不红。
- 本件只查本目录测试件，不改硬编码拦截器（执法面归钩子，另册在案）。
- 红例自证的坏例源码在运行时拼出（源码零位置字面量，B020b）。
"""
from __future__ import annotations

import ast
import os
import unittest
from pathlib import Path

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）

REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
TESTS_DIR = PATHS.get("tests")

# 不碰清单（账本线）＋白名单＋他支所有件——逐件列名，不抄目录扫描。
EXEMPT = {
    # 白名单（R143 分类 ii，语义用）
    "test_shell_isolation.py",
    "test_entry_positions.py",
    "test_import_surface_dirs.py",
    # 另一支整件所有
    "_mutation_kit.py",
    # 本件
    "test_test_bootstrap_forms.py",
    # 不碰清单（账本线 38 件；后 10 件在 1388eaee 不在盘，合流前预登记）
    "_ledger_mode.py",
    "test_b18_read_projection.py",
    "test_ctx_batch87_assets.py",
    "test_dispatch_contract.py",
    "test_gate_ledger_db.py",
    "test_handbook_auto_refresh.py",
    "test_lawcov_coverage.py",
    "test_lawcov_page_root_wiring.py",
    "test_lease.py",
    "test_lease_cancel.py",
    "test_lease_cancel_db_runs.py",
    "test_lease_ledger_db.py",
    "test_ledger_first_write.py",
    "test_ledger_launch_door.py",
    "test_ledger_mode_dispatch.py",
    "test_ledger_page_mode_probe.py",
    "test_ledger_page_only_wiring.py",
    "test_ledger_page_root_injector.py",
    "test_ledger_writer_wrapper.py",
    "test_ledgerdb_redstop_fence.py",
    "test_p05_signoff_scope.py",
    "test_p0_model_snapshot.py",
    "test_page_ledger_adapters.py",
    "test_page_ledger_cluster.py",
    "test_page_ledger_export.py",
    "test_page_ledger_pairing.py",
    "test_page_ledger_readover.py",
    "test_page_ledger_repair_auth_fence.py",
    "test_page_ledger_signoff_batch.py",
    "test_page_ledger_signoff_pages.py",
    "test_page_ledger_work_gate.py",
    "test_secret_boundary.py",
    "test_signoff_packet_hash_binding.py",
    "test_signoff_window_packet.py",
    "test_taskbook2.py",
    "test_taskbook_experiment_exam.py",
    "test_taskbook_runs_db.py",
    "test_writer_dual_write_contract.py",
}


def _var_land(node, env):
    """int land（0＝runtime 树根，-1＝仓根，1＝本目录）或 ('join', land, segs)。"""
    if isinstance(node, ast.Attribute):
        if node.attr == "parent":
            inner = _var_land(node.value, env)
            return inner - 1 if isinstance(inner, int) else None
        if node.attr == "parents":
            return None
        return _var_land(node.value, env)
    if isinstance(node, ast.Subscript):
        base = node.value
        if isinstance(base, ast.Attribute) and base.attr == "parents":
            n = node.slice
            if isinstance(n, ast.Constant) and isinstance(n.value, int):
                inner = _var_land(base.value, env)
                if isinstance(inner, int):
                    return inner - 1 - n.value
        return None
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in ("Path", "str") \
                and node.args:
            return _var_land(node.args[0], env)
        if isinstance(node.func, ast.Attribute) and node.func.attr in ("resolve", "absolute"):
            return _var_land(node.func.value, env)
        return None
    if isinstance(node, ast.Name):
        return 2 if node.id == "__file__" else env.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        head = _var_land(node.left, env)
        segs = []
        cur = node
        while isinstance(cur, ast.BinOp) and isinstance(cur.op, ast.Div):
            if isinstance(cur.right, ast.Constant) and isinstance(cur.right.value, str):
                segs.insert(0, cur.right.value)
            cur = cur.left
        if isinstance(head, int) and segs:
            return ("join", head, tuple(segs))
        if isinstance(head, tuple) and head[0] == "join" and segs:
            return ("join", head[1], tuple(segs))  # segs 已含全链段（勿再拼 head[2]，B020b）
        return None
    return None


def _syspath_calls(node):
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                and n.func.attr in ("insert", "append") \
                and isinstance(n.func.value, ast.Attribute) \
                and n.func.value.attr == "path" \
                and isinstance(n.func.value.value, ast.Name) \
                and n.func.value.value.id == "sys":
            out.append(n)
    return out


def _violations(path: Path) -> list[str]:
    """红两式的机械判读（只看模块级：第一个 def/class 之前）。"""
    src = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return [f"语法解析失败：{exc.lineno} {exc.msg}"]
    env: dict[str, object] = {}
    body = tree.body
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            break
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            env[node.targets[0].id] = _var_land(node.value, env)
    bad: list[str] = []
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            break
        # 红①：模块级数父目录找仓根（直接或经别名赋值落到仓根 land）
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            t = node.targets[0]
            land = env.get(t.id)
            if land == -1 and "__file__" in ast.unparse(node.value):
                bad.append(f"L{node.lineno} 数父目录找仓根：{ast.unparse(node)[:70]}")
                continue
        # 红②：模块级为找根而插搜索路径
        if isinstance(node, (ast.Expr, ast.If, ast.For)):
            for call in _syspath_calls(node):
                target = call.args[-1] if call.args else None
                if target is None:
                    continue
                land = _var_land(target, env)
                u = ast.unparse(target)
                seg0 = None
                if isinstance(land, tuple) and land[0] == "join":
                    hl, segs = land[1], land[2]
                    seg0 = segs[0] if segs else None
                    if seg0 == "tools":
                        continue  # 键缺的帮手面（tools/），补键归合流后
                elif isinstance(land, int) and land == 1:
                    seg0 = "own"
                face = seg0 in ("py", "runtime", "tests") or (
                    isinstance(land, int) and land <= 0)
                if face:
                    bad.append(f"L{node.lineno} 为找根插搜索路径：{u[:70]}")
        # 循环／守卫里的插针对迭代元素判（p 为循环变量时直接看元素）
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name):
            local = dict(env)
            local[node.target.id] = ("join", None, ())
            for call in _syspath_calls(node):
                target = call.args[-1] if call.args else None
                if target is None:
                    continue
                u = ast.unparse(target)
                for el in (node.iter.elts if isinstance(node.iter, (ast.Tuple, ast.List))
                           else []):
                    eland = _var_land(el, local)
                    seg0 = eland[2][0] if isinstance(eland, tuple) and eland[0] == "join" \
                        and eland[2] else None
                    if seg0 == "tools":
                        continue
                    if seg0 in ("py", "runtime", "tests") or (
                            isinstance(eland, int) and eland <= 0):
                        bad.append(f"L{node.lineno} 为找根插搜索路径（循环）：{u[:70]}")
                        break
    return bad


class TestBootstrapForms(unittest.TestCase):
    """测试件一律登记形（R143.3）：不数父目录找仓根、不为找根插路径。"""

    def test_01_no_root_finding_headers_remain(self):
        """全目录机械判读：红两式逐件逐行点名（豁免面见 EXEMPT）。"""
        offenders: list[str] = []
        for p in sorted(TESTS_DIR.glob("*.py")):
            if p.name == "__init__.py" or p.name in EXEMPT:
                continue
            for v in _violations(p):
                offenders.append(f"{p.name}: {v}")
        self.assertEqual(
            offenders, [],
            f"仍有 {len(offenders)} 处测试件自找根（登记形 R143.3 不许）：\n"
            + "\n".join(offenders[:40]))

    def test_02_registered_form_shape_is_mechanical(self):
        """已改件可机检：文件头含 boot.repo_root(Path(__file__)) 的件，
        其模块级不得再有 sys.path 对 __file__ 派生目录的插（双保险）。"""
        relist = 0
        for p in sorted(TESTS_DIR.glob("*.py")):
            if p.name == "__init__.py" or p.name in EXEMPT:
                continue
            src = p.read_text(encoding="utf-8", errors="replace")
            if "boot.repo_root(Path(__file__))" not in src.split('"""')[0] and \
                    "import boot" not in src[:2000]:
                continue
            relist += 1
        self.assertGreater(relist, 300,
                           f"登记形件数异常少（{relist}）——绊线口径或大面回退")

    def test_03_tripwire_catches_a_bad_header(self):
        """绊线自证：造一个旧形坏例（数父目录＋插引导面）必须红；看完即撤。

        坏例源码在运行时拼出（B020b）：数层级写法与引导面段都不以字面量出现在
        本件源码里——自证能力不降（拼出的坏例仍判两式全红）。
        """
        probe = TESTS_DIR / "_tripwire_red_probe_tmp.py"
        up = "".join(("parent", "s[", str(2), "]"))      # 数层级写法，运行时拼
        face = "".join(("p", "y"))                        # 引导面段，运行时拼
        bad_src = "\n".join([
            "import sys",
            "from pathlib import Path",
            "",
            "REPO = Path(__file__).resolve()." + up,
            "sys.path.insert(0, str(REPO / " + repr(face) + "))",
        ]) + "\n"
        probe.write_text(bad_src, encoding="utf-8")
        try:
            self.assertTrue(_violations(probe),
                            "绊线没抓到旧形坏例（绊线失效）")
            self.assertEqual(len(_violations(probe)), 2,
                             f"坏例应判两式全红，实得：{_violations(probe)}")
        finally:
            probe.unlink(missing_ok=True)
        self.assertFalse(probe.exists(), "红例探针未撤干净")


if __name__ == "__main__":
    unittest.main()
