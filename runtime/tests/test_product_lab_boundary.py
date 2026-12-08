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

import contextlib
import io
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
sys.path.insert(0, str(ROOT / "py"))

import claim_checks as cc  # noqa: E402
import header_claims as hc  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

CLAIMS = PATHS.get("core_law") / "header-claims.toml"
RULING = PATHS.get("core_law") / "rulings" / "product-lab-boundary.md"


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

    def test_rust_target_is_build_output(self):
        """Rust target 里的依赖字样是产物，不参与源码判定。"""
        self.assertEqual(_tree({
            "rust/sihankor-core/target/debug/build/evil.rs":
                "use sia_" + "harness::terms;\n",
            "rust/sihankor-core/target/release/deps/evil.py": "import briefing\n",
            "rust/nested/target/evil.toml":
                'dep = { path = "../sia-' + 'harness" }\n',
            "rust/sihankor-core/src/lib.rs": "pub fn clean() {}\n",
        }), [], "Rust 构建产物被误当源码")

    def test_target_does_not_hide_source_hit(self):
        """剪枝不能误排源码：target 旁的 src 坏料仍须红。"""
        hits = _tree({
            "rust/sihankor-core/target/debug/evil.rs":
                "use sia_" + "harness::terms;\n",
            "rust/sihankor-core/src/lib.rs": "use sia_" + "harness::terms;\n",
        })
        self.assertEqual(len(hits), 1, f"源码负例被 target 剪枝连带吞掉：{hits}")
        self.assertIn("rust/sihankor-core/src/lib.rs", hits[0])
        self.assertNotIn("/target/", hits[0])

    def test_selftest_negative_cases_still_run(self):
        """负例五型仍逐型真判读，不能因为复用扫描而跳过自证。"""
        doc, problems = hc.load()
        self.assertEqual(problems, [])
        checks = {name: ("轻量夹具", lambda: (True, "ok")) for name in cc.CHECKS}
        with mock.patch.object(hc, "evaluate", wraps=hc.evaluate) as evaluated:
            self.assertEqual(hc.selftest(doc, checks=checks), [])
        self.assertEqual(evaluated.call_count, 5, "负例五型没有逐型真跑")

    def test_check_reuses_one_product_scan(self):
        """一次 --check 内产品根只扫一次，evaluate 与 selftest 共用快照。"""
        real_scan = cc._scan_product_roots
        product_scans = []

        def counted(root):
            if root == cc.ROOT:
                product_scans.append(root)
            return real_scan(root)

        with mock.patch.object(cc, "_scan_product_roots", side_effect=counted):
            with contextlib.redirect_stdout(io.StringIO()):
                code = hc.main(["--check"])
        self.assertEqual(code, 0, "防漂门应保持绿")
        self.assertEqual(len(product_scans), 1, "产品根扫描没有在本次门禁内复用")

    def test_foreign_check_rescans_between_calls(self):
        """直接两次调用检查必须重新扫描，不跨调用缓存旧事实。"""
        with tempfile.TemporaryDirectory() as tds:
            td = Path(tds)
            (td / "py").mkdir()
            (td / "py" / "good.py").write_text("import json\n", encoding="utf-8")
            with mock.patch.object(cc, "ROOT", td):
                first = cc.foreign_dependency_free()
                (td / "py" / "bad.py").write_text("import briefing\n", encoding="utf-8")
                second = cc.foreign_dependency_free()
        self.assertTrue(first[0], first)
        self.assertFalse(second[0], second)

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
        proc = subprocess.run([sys.executable, str(PATHS.get("file_py_header_claims_py")),
                               "--check"], cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout[-800:] + proc.stderr[-400:])


class ClaimChecksRegistryTest(unittest.TestCase):
    """声明检查登记处自证面（claim_checks 自己的契约——owner＝py/claim_checks.py）。

    「某检在不在册＋该检真跑是绿」是**登记处自己的**契约（登记即须被 claim 引用、
    门每次真执行），由登记处自己的自测面自证——不寄在别的设备的考题面里
    （原在 runtime/tests/test_enforcement_registry.py 的 ClaimCheck8 面，
    按设计件 device-openings-design.md §3.3 栏三第二对移入本面）。
    """

    def test_spent_tokens_check_registered_and_green(self):
        """AGT-14 第 8 检：检在册＋真跑绿（现行网关确为实付逐条相加——估算出判死面）。"""
        self.assertIn("spent_tokens_sums_ledger", cc.CHECKS,
                      "第 8 检必须在 claim_checks 登记（无人引用即假门）")
        ok, detail = cc.CHECKS["spent_tokens_sums_ledger"][1]()
        self.assertTrue(ok, f"第 8 检预期绿（现行网关确为实付逐条相加——估算出判死面）：{detail}")


if __name__ == "__main__":
    unittest.main()
