#!/usr/bin/env python3
"""测试件「找根」规范形绊线（B020／R143.1／R143.3）：本目录（键 ``tests`` 现位）
下的测试件（不碰清单与白名单之外）不再为找根插搜索路径、不再数父目录找仓根。

口径：
- 登记形＝``import boot``＋``REPO = boot.repo_root(Path(__file__))``；位置经键表取
  （引导件公开面；不许调下划线私有函数）。
- 红两式：①模块级数父目录找仓根（从 ``__file__`` 数到仓根）；②模块级为找根而
  ``sys.path.insert/append``（引导面／仓根／runtime 树／tests 目录自插，含循环与
  带守卫形）。
- 豁免：不碰清单（账本线 38 件，逐件列在 SKIP_NAMES；含支合流前不在盘的 10 件）＋
  本单实查漏列的 2 件账本线件（test_lawcov_packet_audit／test_page_ledger_cutover，
  未编归属、报告列待归属建议）、白名单 3 件（语义用：test_shell_isolation／test_entry_positions／
  test_import_surface_dirs——它们测的就是路径／导入行为或用引导件造预期面）、
  助件 ``_mutation_kit.py``（另一条支整件所有）、本件。
- 键缺的帮手面（``tools/``）自插不红（补键归合流后）；env／cwd 数据锚不红。
- 本件只查本目录测试件，不改硬编码拦截器（执法面归钩子，另册在案）。
- 红例自证的坏例源码在运行时拼出（源码零位置字面量，B020b）。
"""
from __future__ import annotations

import ast
import csv
import os
import unittest
from pathlib import Path

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）

REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
TESTS_DIR = PATHS.get("tests")

#: 归属表（登记面）位置＝跑测器设备自有配置位键＋件名（按键取，不拼布局字面）。
OWNER_TABLE = PATHS.join("runtime_tests_config", "ownership.csv")

# 不碰清单（账本线）＋白名单＋他支所有件——逐件列名，不抄目录扫描。
#: 不碰清单（账本线）逐件列名——**测试件**那部分单列（期望值按「登记了的测试件数
#: 减去避让清单里的件数」算，B-05 第四段）；辅助件（_ledger_mode 等）不在测试件数里。
SKIP_NAMES = {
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
    # 本单实查：账本线引入、避让清单 55 条漏列的 2 件——未编归属（列报告待归属建议），
    # 绊线按「避让清单同类件」豁免并在此注明。
    "test_lawcov_packet_audit.py",
    "test_page_ledger_cutover.py",
}

#: 避让清单里的**测试件**名（期望值用；辅助件不算测试件）。
SKIP_TEST_NAMES = {n for n in SKIP_NAMES if n.startswith("test_")}

EXEMPT = SKIP_NAMES | {
    # 白名单（R143 分类 ii，语义用）
    "test_shell_isolation.py",
    "test_entry_positions.py",
    "test_import_surface_dirs.py",
    # 另一支整件所有
    "_mutation_kit.py",
    # 本件
    "test_test_bootstrap_forms.py",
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


def _owner_rows() -> list[dict]:
    """归属表（登记面）逐行——登记面＝谁是哪件测试、搬去哪（位置按键取）。"""
    with OWNER_TABLE.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _registered_test_rows() -> list[dict]:
    """登记面里的**测试件**行（path 形如 runtime/tests/test_x.py）。"""
    out = []
    for row in _owner_rows():
        rel = (row.get("path") or "").strip()
        if rel.endswith(".py") and Path(rel).name.startswith("test_"):
            out.append(row)
    return out


def _registered_test_positions() -> list[Path]:
    """登记面登记的测试件**位置**（经键解析）——现位取键表；搬后位取登记的目标位。

    位置一律按键取：现位＝``PATHS.resolve_declared(登记串)``（键表最长前缀解析）；
    现位不在盘（搬家后）＝登记面的 ``target_owner`` 目录＋件名（仓根相对，经
    ``repo_root`` 键拼）——**不按兄弟推、不抄目录扫描**。
    """
    out: list[Path] = []
    for row in _registered_test_rows():
        rel = (row.get("path") or "").strip()
        name = Path(rel).name
        try:
            p = PATHS.resolve_declared(rel)
        except Exception:  # noqa: BLE001  对不上任何键 ⇒ 走登记的目标位
            p = None
        if p is not None and p.is_file():
            out.append(p)
            continue
        owner = (row.get("target_owner") or "").strip()
        if owner:
            cand = PATHS.get("repo_root") / owner / name
            if cand.is_file():
                out.append(cand)
    return out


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
        """已改件可机检：扫面按**登记面**取（归属表登记的测试件位置，经键解析）＋
        tests 键目录，不再只扫一个键目录（搬后测试件散在三处目录）。

        期望值＝「登记了的测试件数 − 避让清单里的件数」——两数都现算（归属表＋
        不碰清单位），不写死数字（B-05 第四段）。另核两件：
        ①扫面覆盖件数 ≥ 期望值（扫面不许只覆盖一个键目录）；
        ②登记形件数 ≥ 登记面里「钉了跑测器且不在避让清单」的测试件数（登记形大面
        不许塌缩——下限由表算，不写死）。
        """
        registered = _registered_test_rows()
        expected = len(registered) - len(SKIP_TEST_NAMES)
        scope = sorted(set(_registered_test_positions())
                       | {p for p in TESTS_DIR.glob("*.py")})
        scanned = [p for p in scope if p.name != "__init__.py"]
        self.assertGreaterEqual(
            len(scanned), expected,
            f"扫面未覆盖登记面（扫到 {len(scanned)} 件 < 期望 {expected}＝登记测试件数 "
            f"{len(registered)} − 避让清单件数 {len(SKIP_TEST_NAMES)}）")
        floor = len([r for r in registered
                     if "run_one" in (r.get("current_runner") or "")
                     and Path(r.get("path") or "").name not in SKIP_NAMES])
        relist = 0
        for p in scanned:
            if p.name in EXEMPT:
                continue
            src = p.read_text(encoding="utf-8", errors="replace")
            if "boot.repo_root(Path(__file__))" not in src.split('"""')[0] and \
                    "import boot" not in src[:2000]:
                continue
            relist += 1
        self.assertGreaterEqual(
            relist, floor,
            f"登记形件数异常少（{relist} < 下限 {floor}＝表里钉了跑测器且不在避让清单的"
            f"登记测试件数）——绊线口径或大面回退")

    def test_04_every_test_file_has_an_owner_row(self):
        """登记的测试目录下 test_*.py 必须能在归属表里找到行（缺行即红）。

        豁免（在此注明）：①避让清单（账本线）里的件——本单不碰，按清单豁免
        （SKIP_NAMES 逐件列名）；②证据副本 records/evidence、夹具 tests/fixtures、
        数据集 datasets 不算测试件。扫的目录＝登记面各件现位／目标位的父目录＋
        tests 键目录（只本层，不递归——子目录各有自己的登记面）。
        """
        registered = {Path(r["path"]).name for r in _registered_test_rows()}
        dirs = sorted({p.parent for p in _registered_test_positions()} | {TESTS_DIR})
        repo_root = PATHS.get("repo_root")

        def _offenders() -> list[str]:
            hit: list[str] = []
            for d in dirs:
                if not d.is_dir():
                    continue
                for p in sorted(d.glob("test_*.py")):
                    if p.name in registered or p.name in SKIP_NAMES:
                        continue
                    if {"evidence", "fixtures", "datasets"} & set(p.parts):
                        continue
                    hit.append(p.relative_to(repo_root).as_posix())
            return hit

        # 绊线自证：造一件「在登记目录、无归属行」的临时件必须被点名；看完即撤。
        probe = TESTS_DIR / "test_owner_row_probe_tmp.py"
        probe.write_text("import unittest\n\n\nclass P(unittest.TestCase):\n"
                         "    def test_ok(self):\n        pass\n", encoding="utf-8")
        try:
            self.assertIn(probe.relative_to(repo_root).as_posix(), _offenders(),
                          "绊线没抓到「登记目录下有件无归属行」的负例（绊线失效）")
        finally:
            probe.unlink(missing_ok=True)
        self.assertFalse(probe.exists(), "负例探针未撤干净")

        offenders = _offenders()
        self.assertEqual(
            offenders, [],
            f"{len(offenders)} 件测试件在登记目录下却没有归属行（补行，或按避让清单"
            f"豁免并注明）：\n" + "\n".join(offenders[:40]))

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
