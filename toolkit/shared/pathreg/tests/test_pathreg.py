"""pathreg 补例：沙箱注册表由夹具自声明，不找真仓根、不数层级。

夹具用假名（``alpha/beta``、``gamma.txt``）作键 current，证明「键表 → 路径」语义；
真仓键表可读性属 root 设备自测（那边有仓根），本件不碰真盘。
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

import pathreg  # noqa: E402


FIXTURE_TOML = """
schema = "test/minimal-paths@1"

[[paths]]
id = "alpha_dir"
kind = "directory"
current = "alpha/beta"
env = "SIH_ALPHA_DIR"
on_missing = "fail"

[[paths]]
id = "gamma"
kind = "file"
current = "alpha/beta/gamma.txt"
env = "SIH_GAMMA"
on_missing = "fail"

[[paths]]
id = "absent"
kind = "directory"
current = "missing/leaf"
env = "SIH_ABSENT"
on_missing = "fail"
"""


class SandboxRegistryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        registry = self.root / "paths.toml"
        registry.write_text(FIXTURE_TOML, encoding="utf-8")
        (self.root / "alpha" / "beta").mkdir(parents=True)
        (self.root / "alpha" / "beta" / "gamma.txt").write_text("x\n", encoding="utf-8")
        self.reg = pathreg.Registry(self.root, registry_path=registry)

    def tearDown(self):
        self._tmp.cleanup()

    def test_key_path_equals_fixture_declared_value(self):
        # 夹具自己声明 current="alpha/beta"；沙箱根下解析＝根＋声明值
        self.assertEqual(self.reg.path("alpha_dir"), self.reg.root / "alpha" / "beta")

    def test_file_key_and_join_rel(self):
        gamma = self.reg.join("alpha_dir", "gamma.txt")
        self.assertEqual(gamma, self.reg.path("gamma"))
        self.assertEqual(self.reg.rel("alpha_dir", "gamma.txt"), "alpha/beta/gamma.txt")

    def test_path_does_not_require_existence_but_get_does(self):
        self.assertFalse(self.reg.path("absent").exists())
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.get("absent")
        self.assertEqual(ctx.exception.code, "missing_path")

    def test_env_override_applies(self):
        os.environ["SIH_ALPHA_DIR"] = "other/place"
        try:
            self.assertEqual(self.reg.path("alpha_dir"), self.reg.root / "other" / "place")
        finally:
            os.environ.pop("SIH_ALPHA_DIR", None)

    def test_resolve_declared_hits_file_and_dir_and_fails_unknown(self):
        self.assertEqual(self.reg.resolve_declared("alpha/beta/gamma.txt"), self.reg.path("gamma"))
        self.assertEqual(self.reg.resolve_declared("alpha/beta/extra.toml"),
                         self.reg.path("alpha_dir") / "extra.toml")
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.resolve_declared("unknown/place.txt")
        self.assertEqual(ctx.exception.code, "declared_unregistered")

    def test_unknown_key_fails_closed(self):
        with self.assertRaises(pathreg.PathregError) as ctx:
            self.reg.path("no_such_key")
        self.assertEqual(ctx.exception.code, "unknown_key")


if __name__ == "__main__":
    unittest.main()
