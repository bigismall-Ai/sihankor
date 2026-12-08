"""归属表的 dispatch 列与 AST 现算逐行一致（常设对表测试；第十一批更正十二第 4 条）。

为什么有这道：叠链会把某一路的归属改动冲掉（本批就发生过一次：两行 dispatch 被叠回
旧值），而归属表是「测试走总台」的账——账与现算不一致＝分类口径漂了，当场红。

判法：逐行取表里的测试件与 owner，按 R84.3 的三类口径用 AST 现算（只 import owner
这一个设备＝selftest；除 owner 外还 import 别的设备＝cross；不 import 任何设备＝
integration；共享／底座四件 boot／pathreg／desk／root_resolver／cli_registry 不算
「别的设备」），与表里的 dispatch 列比；**任一行不一致即红**。

跑法：经 runtime-tests 设备的 runner（逐件一进程、导入环境按键给）。
"""

from __future__ import annotations

import ast
import csv
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根／路径句柄）

PATHS = boot.paths()

#: 底座四件（ZCode 裁：算 owner、不算「别的设备」；出现在别的设备的测试里不构成 cross）。
SHARED = {"boot", "pathreg", "desk", "root_resolver"}
#: 底座四件（只 import 它们的件算 owner 侧，不落 integration）。
BASE_OWNER = {"boot", "pathreg", "desk", "root_resolver"}

OWNER_TABLE_KEY = "runtime_tests_config"
OWNER_TABLE_NAME = "ownership.csv"

#: owner 列族属判据——按键的**整串现位**对号（不取第一段猜布局：键搬了这里跟着走，
#: 例如 engine_runtime 搬后第一段会从 runtime 变 engine，取第一段即错位）。
DEVICE_ROOT = PATHS.rel("toolkit_devices")
RUNTIME_ROOT = PATHS.rel("engine_runtime")
SHARED_ROOT = PATHS.rel("toolkit_shared")


def _seg_prefix(prefix: str, value: str) -> bool:
    """整键对号：相等或以「前缀/」起头（比较整键现位，不按名字第一段猜布局）。"""
    return value == prefix or value.startswith(prefix + "/")


def _device_modules() -> set[str]:
    """仓内可被按名 import 的设备模块名（py 顶层 .py＋子包＋runtime 两包－共享件）。

    py 面位置按键取（``toolkit_devices`` 键），不写目录字面。
    """
    names: set[str] = set()
    py_dir = PATHS.get("toolkit_devices")
    for p in py_dir.glob("*.py"):
        if p.stem != "__init__":
            names.add(p.stem)
    for p in py_dir.iterdir():
        if p.is_dir():
            names.add(p.name)
    names |= {"sihruntime", "bench"}
    return names - SHARED


def _import_roots(path: Path) -> set[str]:
    """件里 AST 的顶层 import 根名（相对 import 不计；解析失败即抛红）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".", 1)[0])
    return out


def _owner_devices(owner: str) -> set[str]:
    """owner 列 → owner 设备名集合（空集＝该件无设备 owner）。

    族属按**整键现位**对号（SHARED_ROOT／DEVICE_ROOT／RUNTIME_ROOT 全串前缀，
    复用 pathreg 的 ``rel`` 取位面），不按 owner 串第一段猜布局。
    """
    text = owner.strip()
    if not text:
        return set()
    if text.startswith("cross-context:"):
        return {("sihruntime" if n.strip() == "runtime" else n.strip())
                for n in text.split(":", 1)[1].split("+")}
    if _seg_prefix(SHARED_ROOT, text):
        # toolkit 共享库族无「单一 owner 设备」；由 _owner_shared_modules 管。
        return set()
    if _seg_prefix(DEVICE_ROOT, text):
        rest = text[len(DEVICE_ROOT):].strip("/")
        return {rest.split("/", 1)[0].split(".", 1)[0]} if rest else set()
    if _seg_prefix(RUNTIME_ROOT, text):
        # 只有 runtime 两包是设备；tests 之类是夹具目录（无设备 owner）。
        head = text[len(RUNTIME_ROOT):].strip("/").split("/", 1)[0]
        return {head} if head in ("sihruntime", "bench") else set()
    return set()


def _owner_shared_modules(owner: str) -> set[str]:
    """owner 列 → owner 侧共享库模块名（共享库自测件的 owner 模块）。"""
    text = owner.strip()
    if _seg_prefix(SHARED_ROOT, text):
        rest = text[len(SHARED_ROOT):].strip("/")
        return {rest.rsplit("/", 1)[-1]} if rest else set()
    if _seg_prefix(text, PATHS.rel("root_src")) or _seg_prefix(text, PATHS.rel("root_tests")):
        # owner 目录盖住登记的 root 设备源码面／自测面 → owner 侧模块＝root_resolver。
        return {"root_resolver"}
    return set()


def _classify(owner: str, roots: set[str], devices: set[str]) -> str:
    """按 R84.3 现算 dispatch（三类口径，与生成器同语义）。"""
    imported = (roots & devices) - SHARED
    own = _owner_devices(owner)
    own_shared = _owner_shared_modules(owner)
    if not imported:
        if own_shared and (roots & own_shared):
            return "selftest"
        if roots & BASE_OWNER:
            return "selftest"
        return "integration"
    if imported - own:
        return "cross"
    if len(own) != 1:
        return "cross"
    return "selftest"


class OwnershipDispatchConsistencyTest(unittest.TestCase):
    """归属表 dispatch 列 vs AST 现算：逐行一致。"""

    def test_table_dispatch_matches_ast(self):
        table = PATHS.join(OWNER_TABLE_KEY, OWNER_TABLE_NAME)
        self.assertTrue(table.is_file(), f"归属表不在盘：{table}")
        devices = _device_modules()
        rows = list(csv.DictReader(table.read_text(encoding="utf-8").splitlines()))
        self.assertGreater(len(rows), 0, "归属表读不出行")
        mismatches: list[str] = []
        checked = 0
        for row in rows:
            rel = (row.get("path") or "").strip()
            owner = (row.get("owner") or "").strip()
            declared = (row.get("dispatch") or "").strip()
            if not rel or not declared:
                continue
            target = PATHS.resolve_declared(rel)
            if not target.is_file():
                continue
            checked += 1
            expected = _classify(owner, _import_roots(target), devices)
            if expected != declared:
                mismatches.append(f"{rel}：表写 {declared}／现算 {expected}（owner={owner}）")
        self.assertGreater(checked, 0, "一行都没核（表与件路径对不上？）")
        self.assertEqual(mismatches, [], "归属表 dispatch 与 AST 现算不一致：\n  "
                         + "\n  ".join(mismatches))


if __name__ == "__main__":
    unittest.main()
