"""pathreg 补例：registry_path 复用真注册表＋path() 只解析不查件。"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import pathreg  # noqa: E402


# 本仓注册表（库自测夹具：只用来证明「沙箱根复用真键表」这条语义）
REPO = Path(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))))
REAL_REGISTRY = REPO / "core" / "paths.toml"


class RegistryPathTest(unittest.TestCase):
    def test_sandbox_root_with_explicit_registry(self):
        with tempfile.TemporaryDirectory() as tds:
            root = Path(tds)
            reg = pathreg.Registry(root, registry_path=REAL_REGISTRY)
            self.assertEqual(reg.root, root.resolve())
            self.assertEqual(reg.registry_path, REAL_REGISTRY.resolve())
            # 键的 current 是仓根相对串；沙箱根下解析＝沙箱根＋current
            key_dir = reg.path("core_law")
            self.assertEqual(Path(os.path.dirname(str(key_dir))).name, "core")
            self.assertEqual(key_dir.name, "law")

    def test_path_does_not_require_existence_but_get_does(self):
        with tempfile.TemporaryDirectory() as tds:
            root = Path(tds)
            reg = pathreg.Registry(root, registry_path=REAL_REGISTRY)
            resolved = reg.path("core_law")  # 只解析：不查件
            self.assertEqual(Path(os.path.dirname(str(resolved))).name, "core")
            with self.assertRaises(pathreg.PathregError) as ctx:
                reg.get("core_law")  # 取件：on_missing=fail 缺件即红
            self.assertEqual(ctx.exception.code, "missing_path")

    def test_unknown_key_fails_closed(self):
        with tempfile.TemporaryDirectory() as tds:
            reg = pathreg.Registry(Path(tds), registry_path=REAL_REGISTRY)
            with self.assertRaises(pathreg.PathregError) as ctx:
                reg.path("no_such_key")
            self.assertEqual(ctx.exception.code, "unknown_key")


if __name__ == "__main__":
    unittest.main()
