"""模糊回退接线考题（写饥饿家族批）——edit_file 设备逐字失败 → 模糊回退命中。"""
from __future__ import annotations

import os
import tempfile
import unittest

from sihruntime.devices import DeviceError, apply_patch, edit_file
from pathlib import Path

from sihruntime.devices import DeviceError, apply_patch, edit_file


class TestFuzzyWire(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "pkg").mkdir(parents=True)
        (self.root / "pkg" / "mod.py").write_text(
            "def handler(request):\n"
            "    if request.bad:\n"
            "        return None\n"
            "    return handle(request)\n",
            encoding="utf-8")

    def test_edit_file_whitespace_drift_hits_fuzzy(self):
        """old 缩进漂移（逐字不匹配）→ 模糊回退命中替换。"""
        old = "if request.bad:\n  return None"          # 缩进与实文不同
        result = edit_file(self.root, "pkg/mod.py", old,
                           "if request.bad:\n    log(request)\n    return None")
        self.assertTrue(result["replaced"])
        text = (self.root / "pkg" / "mod.py").read_text(encoding="utf-8")
        self.assertIn("log(request)", text)

    def test_exact_match_still_first(self):
        """逐字能匹配 → 走精确路径（模糊回退不夺权）。"""
        edit_file(self.root, "pkg/mod.py", "    return None", "    return sentinel()")
        text = (self.root / "pkg" / "mod.py").read_text(encoding="utf-8")
        self.assertIn("return sentinel()", text)

    def test_apply_patch_fuzzy_fallback(self):
        """apply_patch 的 old/new 形也走模糊回退（bench 交卷形）。"""
        old = "  return handle(request)"
        new = "  return handle(request)  # wired"
        import hashlib
        text = (self.root / "pkg" / "mod.py").read_text(encoding="utf-8")
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        result = apply_patch(self.root, "pkg/mod.py", sha, old=old, new=new)
        self.assertTrue(result["applied"])
        self.assertIn("wired", (self.root / "pkg" / "mod.py").read_text(encoding="utf-8"))

    def test_no_match_still_rejects(self):
        """模糊回退也未命中 → 照旧拒（不猜不半改）。"""
        with self.assertRaises(DeviceError):
            edit_file(self.root, "pkg/mod.py", "完全不存在的行", "x")


if __name__ == "__main__":
    unittest.main()
