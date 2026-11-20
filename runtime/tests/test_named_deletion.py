"""点名删除律（MEM-07）· 考题面（2026-11-20 删除立法批）。

法条面：core/mathematical-model/memory.toml MEM-07「点名删除」——删除只能来自显式点名
  事件；清单重写后条目消失而无对应点名删除事件＝红（复述缺位≠删除、沉默≠删除）；
  MEM-05 承重条优先——恒值类（audit／control）永记，点名删除亦不得越过 not_evictable。
参数面：core/law/memory-policy.toml [named_deletion]（法条号／墓碑标记）＋ [usage]（豁免面）
执法面：runtime/sihruntime/named_deletion.py（对账断言）＋runtime/sihruntime/devices.py
  （记忆机关快照重写）＋py/chat_entry.py（chat-memory 全量重渲）

五型（先红后绿）：
  ① 复述缺位：重写清单漏一条、无点名事件 → 断言红并点名该条。
  ② 点名删除：带 named(Δ) → 绿且墓碑对得上。
  ③ 结构性禁删优先：not_evictable 类即使点名也拒（MEM-05 优先于 MEM-07）。
  ④ 装载校验：MEM-07 缺 derived_from 锚 → 拒载。
  ⑤ 豁免面：memory-policy 既定豁免如实报（不误伤既有豁免路径）。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "py"))

from sihruntime import devices  # noqa: E402
from sihruntime import named_deletion as memlaw07  # noqa: E402
from sihruntime.devices import DeviceError, memory  # noqa: E402

T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


class RecitationGap(unittest.TestCase):
    """① 复述缺位：重写清单漏一条、无点名事件 → 断言红并点名该条。"""

    def test_silent_disappearance_is_red_and_names_entry(self):
        problems = memlaw07.reconcile(before_ids=["h1", "h2"], after_ids=["h1"],
                                      tombstoned_ids=[])
        self.assertEqual(len(problems), 1)
        self.assertIn("h2", problems[0])          # 违例点名具体条目
        self.assertIn("复述缺位", problems[0])
        with self.assertRaises(memlaw07.NamedDeletionError):
            memlaw07.assert_reconcile(before_ids=["h1", "h2"], after_ids=["h1"],
                                       tombstoned_ids=[])

    def test_chat_memory_rewrite_gap_is_red(self):
        import chat_entry
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "chat-memory.toml"
            path.write_text(
                '[[history]]\nid = "h1"\ntext = "锚点一"\n'
                '[[history]]\nid = "h2"\ntext = "锚点二"\n', encoding="utf-8")
            mem = chat_entry.ChatMemory(path, writable=True)
            # 复述缺位：条目从清单里消失，却没点名删除事件（沉默≠删除）
            mem.history = [e for e in mem.history if str(e.get("id")) != "h2"]
            with self.assertRaises(memlaw07.NamedDeletionError) as ctx:
                mem._flush()
            self.assertIn("h2", str(ctx.exception))


class NamedDeletion(unittest.TestCase):
    """② 点名删除：带 named(Δ) → 绿且墓碑对得上。"""

    def test_named_deletion_is_green(self):
        problems = memlaw07.reconcile(before_ids=["h1", "h2"], after_ids=["h1"],
                                      tombstoned_ids=["h2"])
        self.assertEqual(problems, [])
        memlaw07.assert_reconcile(before_ids=["h1", "h2"], after_ids=["h1"],
                                   tombstoned_ids=["h2"])

    def test_chat_memory_named_deletion_is_green(self):
        import chat_entry
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "chat-memory.toml"
            path.write_text(
                '[[history]]\nid = "h1"\ntext = "锚点一"\n', encoding="utf-8")
            mem = chat_entry.ChatMemory(path, writable=True)
            mem.remember_history(text="锚点二")
            target = [e for e in mem.history
                      if str(e.get("text")) == "锚点二"][0]
            self.assertTrue(mem.forget_history(str(target["id"])))
            mem._flush()                                   # 绿：点名删除对得上
            again = chat_entry.ChatMemory(path, writable=True)
            ids = {str(e.get("id")) for e in again.history}
            self.assertNotIn(str(target["id"]), ids)      # 条目已退场
            self.assertTrue(again.tombstones)               # 墓碑（点名事件）留痕

    def test_forget_then_compact_is_green(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "workspace"
            root.mkdir()
            old_dir = os.environ.get("SIH_MEMORY_DIR")
            os.environ["SIH_MEMORY_DIR"] = str(Path(td) / "memory")
            try:
                rec = memory(root, "append", "project",
                             text="本次构建标签 v1 unique1", kind="fact")
                memory(root, "forget", "project", id=rec["id"])
                out = memory(root, "compact", "project")   # 绿：墓碑对得上
                self.assertIn(rec["id"], out["retired_ids"])
            finally:
                if old_dir is None:
                    os.environ.pop("SIH_MEMORY_DIR", None)
                else:
                    os.environ["SIH_MEMORY_DIR"] = old_dir


class StructuralProtection(unittest.TestCase):
    """③ 结构性禁删优先：not_evictable 类即使点名也拒（MEM-05 优先于 MEM-07）。"""

    def test_permanent_entry_rejected_even_when_named(self):
        problems = memlaw07.reconcile(before_ids=["a1"], after_ids=[],
                                      tombstoned_ids=["a1"], protected_ids=["a1"])
        self.assertEqual(len(problems), 1)
        self.assertIn("结构性禁删", problems[0])
        self.assertIn("a1", problems[0])
        with self.assertRaises(memlaw07.NamedDeletionError):
            memlaw07.assert_reconcile(before_ids=["a1"], after_ids=[],
                                       tombstoned_ids=["a1"], protected_ids=["a1"])

    def test_protected_classes_come_from_policy(self):
        self.assertEqual(sorted(memlaw07.permanent_classes()),
                         ["audit", "control"])


class LoadReject(unittest.TestCase):
    """④ 装载校验：MEM-07 缺 derived_from 锚 → 拒载。"""

    def _book(self, td: str, derived: str) -> Path:
        path = Path(td) / "memory.toml"
        path.write_text(
            "[[formula]]\n"
            'fact_id = "MEM-07"\n'
            'semantic_label = "点名删除"\n'
            'expression = "named(x) → named(x)"\n'
            'gloss = "变体册"\n'
            f"derived_from = {derived}\n"
            'axiom_context = ["AX-ALPHA"]\n', encoding="utf-8")
        return path

    def test_dangling_anchor_rejects_load(self):
        with tempfile.TemporaryDirectory() as td:
            book = self._book(td, '["MEM-NOT-THERE"]')
            with self.assertRaises(memlaw07.NamedDeletionError) as ctx:
                memlaw07.load_law(root=REPO, book_path=book)
            self.assertIn("MEM-NOT-THERE", str(ctx.exception))

    def test_missing_anchor_list_rejects_load(self):
        with tempfile.TemporaryDirectory() as td:
            book = self._book(td, "[]")
            with self.assertRaises(memlaw07.NamedDeletionError):
                memlaw07.load_law(root=REPO, book_path=book)

    def test_real_book_loads(self):
        law = memlaw07.load_law(root=REPO)
        self.assertEqual(str(law.get("fact_id")), "MEM-07")
        self.assertIn("MEM-05", [str(d) for d in law.get("derived_from", [])])


class ExemptionSurface(unittest.TestCase):
    """⑤ 豁免面：memory-policy 既定豁免如实报（不误伤既有豁免路径）。"""

    def test_policy_exemption_face_present(self):
        doc = memlaw07.load_policy_doc(REPO)
        self.assertEqual(doc["usage"]["over_capacity"], "report")
        self.assertEqual(sorted(doc["usage"]["permanent_classes"]),
                         ["audit", "control"])

    def test_exempt_records_retained_and_reported(self):
        old_dir = os.environ.get("SIH_MEMORY_DIR")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "workspace"
            root.mkdir()
            os.environ["SIH_MEMORY_DIR"] = str(Path(td) / "memory")
            old_capacity = devices.MEMORY_CAPACITY
            devices.MEMORY_CAPACITY = 1
            try:
                audits = [memory(root, "append", "project",
                                 text=f"教训：失败要留证 {i} unique{i}", kind="lesson")
                          for i in range(2)]
                memory(root, "append", "project",
                       text="本次构建标签 v1 unique1", kind="fact")
                out = memory(root, "compact", "project")   # 绿：豁免路径不误伤
                self.assertTrue(out["over_capacity"])
                self.assertEqual(out["exempt_retained"], len(audits))
                alive = {row["id"] for row in
                         memory(root, "read", "project", k=100)["results"]}
                for rec in audits:
                    self.assertIn(rec["id"], alive)         # 恒值类一条都没退
            finally:
                devices.MEMORY_CAPACITY = old_capacity
                if old_dir is None:
                    os.environ.pop("SIH_MEMORY_DIR", None)
                else:
                    os.environ["SIH_MEMORY_DIR"] = old_dir


if __name__ == "__main__":
    unittest.main()
