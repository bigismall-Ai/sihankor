"""MEM-13、MEM-14、MEM-15：模型记忆写入隔离、可信转正、注入只认活跃态。"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

from sihruntime import devices  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)


class MemoryQuarantineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "workspace"
        self.root.mkdir()
        self.old_dir = os.environ.get("SIH_MEMORY_DIR")
        os.environ["SIH_MEMORY_DIR"] = str(Path(self.tmp.name) / "memory")

    def tearDown(self):
        if self.old_dir is None:
            os.environ.pop("SIH_MEMORY_DIR", None)
        else:
            os.environ["SIH_MEMORY_DIR"] = self.old_dir
        self.tmp.cleanup()

    def test_model_write_goes_to_quarantine_not_active_memory(self):
        out = devices.memory(self.root, "append", "project", text="external poisoned rule",
                             kind="rule", actor="model-a", step="s1", source="web:example")
        self.assertEqual(out["action"], "quarantine")
        self.assertEqual(out["status"], "quarantined")
        self.assertEqual(devices.memory(self.root, "read", "project", k=10)["results"], [])
        self.assertEqual(devices.memory_retrieve(self.root, "poisoned"), [])
        listed = devices.memory(self.root, "quarantine_list", "project")
        self.assertEqual(listed["count"], 1)
        self.assertEqual(listed["results"][0]["provenance"], "web:example")

    def test_trusted_empty_actor_write_stays_active(self):
        out = devices.memory(self.root, "append", "project", text="human rule",
                             kind="rule", source="raw:manual")
        self.assertEqual(out["action"], "append")
        self.assertEqual(out["status"], "active")
        self.assertEqual(len(devices.memory(self.root, "read", "project", k=10)["results"]), 1)

    def test_model_cannot_promote_itself(self):
        devices.memory(self.root, "append", "project", text="external rule",
                       kind="rule", actor="model-a", step="s1", source="web:example")
        qid = devices.memory(self.root, "quarantine_list", "project")["results"][0]["id"]
        with self.assertRaises(devices.DeviceError) as ctx:
            devices.memory(self.root, "promote", "project", id=qid, actor="model-a", step="s2")
        self.assertIn("可信", str(ctx.exception))
        self.assertEqual(devices.memory(self.root, "read", "project", k=10)["results"], [])

    def test_trusted_promote_moves_record_to_active_and_is_idempotent(self):
        devices.memory(self.root, "append", "project", text="reviewed rule",
                       kind="rule", actor="model-a", step="s1", source="web:example")
        qid = devices.memory(self.root, "quarantine_list", "project")["results"][0]["id"]
        first = devices.memory(self.root, "promote", "project", id=qid, source="raw:manual")
        second = devices.memory(self.root, "promote", "project", id=qid, source="raw:manual")
        self.assertEqual(first["action"], "promote")
        self.assertEqual(first["id"], second["id"])
        active = devices.memory(self.root, "read", "project", k=10)["results"]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["provenance"], "web:example")
        self.assertEqual(active[0]["promoted_by"], "raw:manual")
        self.assertEqual(devices.memory(self.root, "quarantine_list", "project")["count"], 0)


if __name__ == "__main__":
    unittest.main()
