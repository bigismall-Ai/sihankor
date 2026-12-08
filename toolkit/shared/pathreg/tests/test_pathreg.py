"""pathreg 补例：registry_path 复用真注册表＋path() 只解析不查件。"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pathreg  # noqa: E402


REAL_REGISTRY = Path(__file__).resolve().parents[4] / "core" / "paths.toml"


class RegistryPathTest(unittest.TestCase):
    def test_sandbox_root_with_explicit_registry(self):
        with tempfile.TemporaryDirectory() as tds:
            root = Path(tds)
            reg = pathreg.Registry(root, registry_path=REAL_REGISTRY)
            self.assertEqual(reg.root, root.resolve())
            self.assertEqual(reg.registry_path, REAL_REGISTRY.resolve())
            # 键的 current 是仓根相对串；沙箱根下解析＝沙箱根＋current
            self.assertEqual(reg.path("core_law"), (root / "core" / "law").resolve())

    def test_path_does_not_require_existence_but_get_does(self):
        with tempfile.TemporaryDirectory() as tds:
            root = Path(tds)
            reg = pathreg.Registry(root, registry_path=REAL_REGISTRY)
            missing = reg.path("feedback_queue")  # 只解析：不查件
            self.assertEqual(missing, (root / "core" / "law" / "feedback-queue.ndjson").resolve())
            with self.assertRaises(pathreg.PathregError) as ctx:
                reg.get("feedback_queue")  # 取件：on_missing=fail 缺件即红
            self.assertEqual(ctx.exception.code, "missing_path")

    def test_unknown_key_fails_closed(self):
        with tempfile.TemporaryDirectory() as tds:
            reg = pathreg.Registry(Path(tds), registry_path=REAL_REGISTRY)
            with self.assertRaises(pathreg.PathregError) as ctx:
                reg.path("no_such_key")
            self.assertEqual(ctx.exception.code, "unknown_key")


if __name__ == "__main__":
    unittest.main()
