"""模糊回退接线考题（写饥饿家族批）——edit_file 设备逐字失败 → 模糊回退命中。

含批③（2026-11-18）拒收回灌考题：拒收文案按命中数分形追加**机械引导**——只
回显引擎既已发布的选笔规则与 diff 常识，零任务知识（防过拟合）。
出处：sphinx-8474 会话 s34226727b1——两次 propose_patch 被拒（old 片段出现 0 次，
模糊回退也未命中唯一窗口）后没有下一步指引，工人改到版数到顶机械收口零补丁。
"""
from __future__ import annotations

import os
import tempfile
import unittest

from sihruntime.devices import DeviceError, apply_patch, edit_file
from pathlib import Path

from sihruntime.canon import sha16
from sihruntime.devices import DeviceError, apply_patch, edit_file, propose_patch

#: 批③ 引导短语的判据（逐字规格，见工单「修笔 A：提案拒收回灌机械引导」）。
#: 0 命中＝引用与文件对不上 → 换 write_file 整文件落笔／先重读目标段。
MISS_HINT = "write_file"
#: 多命中＝片段不唯一 → 加长 old 片段使其在文件中唯一。
UNIQUE_HINT = "请加长 old 片段使其在文件中唯一"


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


class TestRejectGuidance(unittest.TestCase):
    """拒收回灌机械引导（批③，2026-11-18）——拒收文案按命中数分形追加引导。

    病根＝sphinx-8474 会话 s34226727b1：两次 propose_patch 被拒后工人没有下一步
    指引，改到版数到顶机械收口零补丁。引导只回显引擎既已发布的选笔规则与
    diff 常识（0 命中→换 write_file 整文件／先重读；多命中→加长 old），零任务
    知识。成功路径与判据一字不动。
    """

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
        (self.root / "pkg" / "dup.py").write_text(
            "x = 1\nx = 1\n", encoding="utf-8")

    # ---- 改动点 2：edit_file 的拒收 ----
    def test_edit_file_zero_hit_carries_write_file_hint(self):
        """0 命中拒收 → 文案带 write_file 整文件落笔的机械引导。"""
        with self.assertRaises(DeviceError) as ctx:
            edit_file(self.root, "pkg/mod.py", "完全不存在的行", "x")
        msg = str(ctx.exception)
        self.assertIn("出现 0 次", msg)
        self.assertIn(MISS_HINT, msg)
        self.assertIn("整文件落笔", msg)
        self.assertIn("先重读目标文件段再引用", msg)

    def test_edit_file_multi_hit_keeps_uniqueness_hint(self):
        """多命中拒收 → 唯一性引导照旧（「请换一段更具体的 old」），不加 write_file
        引导（多命中是片段不唯一，不是引用与文件对不上）。"""
        with self.assertRaises(DeviceError) as ctx:
            edit_file(self.root, "pkg/dup.py", "x = 1", "x = 2")
        msg = str(ctx.exception)
        self.assertIn("出现 2 次", msg)
        self.assertIn("请换一段更具体的 old", msg)
        self.assertNotIn(MISS_HINT, msg)

    # ---- 改动点 1：apply_patch／propose_patch 共用的替换解析 ----
    def test_patch_zero_hit_carries_write_file_hint(self):
        """0 命中拒收 → 同一引导（两个设备共用同一处解析，文案同款）。"""
        sha = sha16((self.root / "pkg" / "mod.py").read_text(encoding="utf-8"))
        with self.assertRaises(DeviceError) as ctx:
            apply_patch(self.root, "pkg/mod.py", sha,
                        old="完全不存在的行", new="x")
        msg = str(ctx.exception)
        self.assertIn("old 片段出现 0 次", msg)
        self.assertIn(MISS_HINT, msg)
        self.assertIn("先重读目标文件段再引用", msg)

    def test_patch_multi_hit_carries_uniqueness_hint(self):
        """多命中拒收 → 追加唯一性引导（「请加长 old 片段使其在文件中唯一」）。"""
        sha = sha16((self.root / "pkg" / "dup.py").read_text(encoding="utf-8"))
        with self.assertRaises(DeviceError) as ctx:
            apply_patch(self.root, "pkg/dup.py", sha, old="x = 1", new="x = 2")
        msg = str(ctx.exception)
        self.assertIn("old 片段出现 2 次", msg)
        self.assertIn(UNIQUE_HINT, msg)

    def test_propose_patch_zero_hit_carries_write_file_hint(self):
        """propose_patch 同一处解析：0 命中拒收带引导（bench 交卷形同款）。"""
        with self.assertRaises(DeviceError) as ctx:
            propose_patch(self.root, "pkg/mod.py",
                          old="完全不存在的行", new="x")
        msg = str(ctx.exception)
        self.assertIn("old 片段出现 0 次", msg)
        self.assertIn(MISS_HINT, msg)

    # ---- 成功路径：行为不变、零引导 ----
    def test_fuzzy_hit_path_unchanged(self):
        """模糊命中成功路径：行为逐字不变（照旧命中替换，回执零引导）。"""
        old = "if request.bad:\n  return None"        # 缩进漂移 → 逐字不匹配
        result = edit_file(self.root, "pkg/mod.py", old,
                           "if request.bad:\n    return sentinel()")
        self.assertEqual(result["replaced"], 1)
        self.assertTrue(result["fuzzy"])
        text = (self.root / "pkg" / "mod.py").read_text(encoding="utf-8")
        self.assertIn("return sentinel()", text)
        self.assertNotIn(MISS_HINT, text)

    def test_exact_hit_path_unchanged(self):
        """逐字命中成功路径：零引导、零拒收（成功路径一字不动）。"""
        result = edit_file(self.root, "pkg/mod.py", "    return None",
                           "    return sentinel()")
        self.assertEqual(result["replaced"], 1)
        self.assertNotIn("fuzzy", result)
        text = (self.root / "pkg" / "mod.py").read_text(encoding="utf-8")
        self.assertIn("return sentinel()", text)
        self.assertNotIn(MISS_HINT, text)

    def test_propose_patch_fuzzy_success_path_unchanged(self):
        """propose_patch 模糊命中成功路径：kind=fuzzy、diff 照旧（零引导）。"""
        old = "if request.bad:\n  return None"        # 缩进漂移 → 逐字 0 命中
        prop = propose_patch(self.root, "pkg/mod.py", old=old,
                             new="if request.bad:\n    return sentinel()")
        self.assertEqual(prop["kind"], "fuzzy")
        self.assertTrue(prop["changed"])
        self.assertIn("sentinel()", prop["diff"])
        self.assertNotIn(MISS_HINT, prop["diff"])
        self.assertNotIn(UNIQUE_HINT, prop["diff"])


if __name__ == "__main__":
    unittest.main()
