"""产品／预研边界考题（RUL product-lab-boundary，防漂门 H-9）——先红后绿。

本批开工前的实况（先红）：py/、rust/ 里没有跨仓依赖形，但**也没有任何机器在盯**——
谁写一句 `import briefing` 或调一次预研仓命令，门照绿。本批把边界落成检查
`claim_checks.foreign_dependency_free` 并挂上防漂门 H-9 后，下列各问必须转绿：

一 真树干净：真仓 py/、rust/ 扫描零命中（本批不许自己踩线——本轨就是示范）；
二 负例红（三型坏料，临时目录）：import 预研模块／调预研仓命令路径／use 预研仓，
   每型都必须被抓；漏一型即假门；
三 正例绿：普通 import 不误伤；
四 锚点在位：header-claims.toml 的 H-9 指本条裁定，锚句逐字在裁定正文里；
五 门真跑：`py/header_claims.py --check` 绿（H-9 随门每次执行）。

坏料全住 tempfile（照 claim_checks 先例：跑考题不改盘上法册）。
跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -k product_lab_boundary`
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
sys.path.insert(0, str(ROOT / "py"))

import claim_checks as cc  # noqa: E402

CLAIMS = ROOT / "core" / "law" / "header-claims.toml"
RULING = ROOT / "core" / "law" / "rulings" / "product-lab-boundary.md"


def _tree(files: dict[str, str]) -> list[str]:
    """把 {相对路径: 内容} 落进临时仓根（py/、rust/ 分根），返回扫描命中。"""
    with tempfile.TemporaryDirectory() as tds:
        td = Path(tds)
        for rel, text in files.items():
            p = td / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        return cc._scan_product_roots(td)


class ProductLabBoundaryTest(unittest.TestCase):
    def test_real_tree_clean(self):
        """一 真树：产品仓自己的代码件零跨仓依赖形。"""
        self.assertEqual(cc._scan_product_roots(cc.ROOT), [],
                         "产品仓 py/、rust/ 出现跨仓依赖形——本裁定边界被踩")

    def test_negative_import_red(self):
        """二型一：`import briefing`（预研模块）必须被抓。"""
        hits = _tree({"py/fake.py": "import briefing\n"})
        self.assertEqual(len(hits), 1, f"漏抓 import 预研模块：{hits}")
        self.assertIn("import briefing", hits[0])

    def test_negative_call_red(self):
        """二型二：调预研仓命令路径必须被抓（字符串常量形）。"""
        hits = _tree({"py/fake.py": 'run(["bin/' + 'sia", "run"])\n'})
        self.assertEqual(len(hits), 1, f"漏抓预研仓命令路径：{hits}")

    def test_negative_rust_use_red(self):
        """二型三：Rust 侧 use 预研仓必须被抓。"""
        hits = _tree({"rust/lib.rs": "use sia_" + "harness::terms;\n"})
        self.assertEqual(len(hits), 1, f"漏抓 Rust 侧 use：{hits}")

    def test_negative_path_dependency_red(self):
        """二型四：`path =` 指向预研仓的依赖声明必须被抓。"""
        hits = _tree({"rust/Cargo.toml": 'dep = { path = "../sia-' + 'harness" }\n'})
        self.assertEqual(len(hits), 1, f"漏抓 path 依赖：{hits}")

    def test_normal_file_green(self):
        """三 正例：普通 import 与数据件分类标签不误伤。"""
        self.assertEqual(
            _tree({"py/fine.py": "import json\nprint(json.dumps({}))\n",
                   "py/domains.toml": 'refs_prefix = ["docs/", "sia-' + 'harness/"]\n'}),
            [], "正例被误抓（分类标签不是依赖）")

    def test_claim_anchor_verbatim(self):
        """四 H-9 在册、指本裁定、锚句逐字在正文里。"""
        doc = tomllib.loads(CLAIMS.read_text(encoding="utf-8"))
        row = next((r for r in doc.get("claim", []) if r.get("id") == "H-9"), None)
        self.assertIsNotNone(row, "防漂门没有 H-9（边界无人盯）")
        self.assertEqual(row["where"], "core/law/rulings/product-lab-boundary.md")
        self.assertEqual(row["check"], "foreign_dependency_free")
        text = RULING.read_text(encoding="utf-8")
        self.assertIn(row["anchor"], text, "锚句不在裁定正文——声明与检查脱钩")

    def test_gate_runs_green(self):
        """五 门真跑：防漂门整门绿（H-9 每次真执行）。"""
        proc = subprocess.run([sys.executable, str(ROOT / "py" / "header_claims.py"),
                               "--check"], cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout[-800:] + proc.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
