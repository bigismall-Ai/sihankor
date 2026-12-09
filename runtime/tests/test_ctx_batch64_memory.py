"""批 64：memory 工具——薄接口，留存模型在设备背后。

全部离线：
  一 append → read 能读到；
  二 edit 追加新 revision，旧版仍在（append-only）；
  三 forget 后 read 不返回，raw 里仍有墓碑；
  四 Jaccard ≥0.8 的近重复被合并（不新增条数）；
  五 时效衰减：老的 score 更低；
  六 compact 超 K 淘汰最低分并返回淘汰清单；
  七 校验失败关闭：scope／action／空 text／confidence 越界／id 不存在；
  八 stats 条数／均分／最近更新；
  九 账本 memory.changed 字段齐全；
  十 接线：PLATES／IMPL／TOOL_SCHEMAS 在册，只挂 builder 工牌。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import tomllib
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


from sihruntime import devices  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.devices import (  # noqa: E402
    IMPL, PLATES, DeviceError, memory,
)
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import TOOL_SCHEMAS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


class _FakeLedger:
    def __init__(self):
        self.events = []

    def append(self, type_: str, payload: dict) -> dict:
        self.events.append({"type": type_, "payload": payload})
        return self.events[-1]


class _MemoryCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "workspace"
        self.root.mkdir()
        self.memory_dir = self.tmp / "memory"
        self._old_env = os.environ.get("SIH_MEMORY_DIR")
        os.environ["SIH_MEMORY_DIR"] = str(self.memory_dir)
        self._old_now = devices._memory_now
        self._old_capacity = devices.MEMORY_CAPACITY
        self.now = T0
        devices._memory_now = lambda: self.now
        devices.MEMORY_CAPACITY = 200

    def tearDown(self):
        devices._memory_now = self._old_now
        devices.MEMORY_CAPACITY = self._old_capacity
        if self._old_env is None:
            os.environ.pop("SIH_MEMORY_DIR", None)
        else:
            os.environ["SIH_MEMORY_DIR"] = self._old_env
        self._tmp.cleanup()

    def _project_file(self) -> Path:
        return self.root / ".sih" / "memory.jsonl"

    def _raw(self, scope: str = "project") -> list[dict]:
        path = (self._project_file() if scope == "project"
                else self.memory_dir / f"{scope}.jsonl")
        if not path.exists():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]


class AppendRead(_MemoryCase):
    def test_append_then_read(self):
        receipt = memory(self.root, "append", "project",
                         text="prefer small focused patches", kind="pref",
                         confidence=0.9)
        self.assertEqual(receipt["action"], "append")
        self.assertEqual(receipt["revision"], 1)
        self.assertAlmostEqual(receipt["V"], 0.95, places=6)  # 0.5*0.9+0.3*1+0.2*1
        out = memory(self.root, "read", "project")
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["results"][0]["id"], receipt["id"])
        self.assertEqual(out["results"][0]["text"], "prefer small focused patches")

    def test_defaults_kind_and_confidence(self):
        receipt = memory(self.root, "append", "project", text="one small fact")
        self.assertEqual(receipt["kind"], "lesson")
        self.assertEqual(receipt["confidence"], 0.6)

    def test_project_scope_lands_in_workspace(self):
        memory(self.root, "append", "project", text="project note")
        self.assertTrue(self._project_file().exists())
        self.assertFalse((self.memory_dir / "project.jsonl").exists())

    def test_agent_scope_lands_in_memory_dir(self):
        memory(self.root, "append", "agent", text="agent note")
        self.assertTrue((self.memory_dir / "agent.jsonl").exists())


class AppendOnly(_MemoryCase):
    def test_edit_adds_revision_and_keeps_old_version(self):
        first = memory(self.root, "append", "project", text="old wording here")
        second = memory(self.root, "edit", "project", id=first["id"],
                        text="new wording here")
        self.assertEqual(second["revision"], 2)
        self.assertEqual(second["id"], first["id"])
        raw = self._raw()
        self.assertEqual(len(raw), 2)  # 两行：旧版 + 新版，没有原地改
        self.assertEqual(raw[0]["text"], "old wording here")
        self.assertEqual(raw[1]["text"], "new wording here")
        out = memory(self.root, "read", "project")
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["results"][0]["text"], "new wording here")

    def test_forget_hides_but_keeps_tombstone(self):
        first = memory(self.root, "append", "project", text="temporary secret")
        receipt = memory(self.root, "forget", "project", id=first["id"],
                         reason="no longer true")
        self.assertTrue(receipt["deleted"])
        self.assertEqual(memory(self.root, "read", "project")["count"], 0)
        raw = self._raw()
        self.assertEqual(len(raw), 2)
        self.assertTrue(raw[-1]["deleted"])
        self.assertEqual(raw[-1]["reason"], "no longer true")


class Dedup(_MemoryCase):
    def test_near_duplicate_merges_instead_of_adding(self):
        first = memory(self.root, "append", "project",
                       text="always use pytest before commit")
        second = memory(self.root, "append", "project",
                        text="always use pytest before commit please")
        self.assertEqual(second["action"], "edit")
        self.assertTrue(second["merged"])
        self.assertGreaterEqual(second["jaccard"], 0.8)
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(second["revision"], 2)
        out = memory(self.root, "read", "project")
        self.assertEqual(out["count"], 1)  # 条数没有增加
        self.assertEqual(len(self._raw()), 2)  # 只是旧条目的新 revision

    def test_distinct_text_is_not_merged(self):
        memory(self.root, "append", "project", text="alpha beta gamma")
        memory(self.root, "append", "project", text="one two three")
        self.assertEqual(memory(self.root, "read", "project")["count"], 2)


class Decay(_MemoryCase):
    def test_older_entry_has_lower_score(self):
        # 记忆立法批（MEM-01／MEM-05，2026-11-19）：衰减只作用于**校准类**用途；
        # kind=fact＝时效事实＝校准类（kind=lesson＝教训＝审计类，τ=∞ 恒值不衰减——
        # 该面由 runtime/tests/test_memory_law.py 断言）。
        memory(self.root, "append", "project", text="alpha beta gamma delta",
               kind="fact", confidence=0.6)
        self.now = T0 + timedelta(days=60)
        memory(self.root, "append", "project", text="one two three four",
               kind="fact", confidence=0.6)
        self.now = T0 + timedelta(days=120)
        out = memory(self.root, "read", "project")
        self.assertEqual(out["count"], 2)
        scores = {row["text"]: row["score"] for row in out["results"]}
        self.assertGreater(scores["one two three four"],
                           scores["alpha beta gamma delta"])
        # 首条结果应是较新的那条（同 V 下衰减更少）。
        self.assertEqual(out["results"][0]["text"], "one two three four")

    def test_read_with_query_uses_bm25_times_score(self):
        memory(self.root, "append", "project", text="pytest fixture discovery")
        memory(self.root, "append", "project", text="cargo release profile")
        out = memory(self.root, "read", "project", text="pytest", k=5)
        self.assertEqual(out["count"], 1)
        self.assertEqual(out["results"][0]["text"], "pytest fixture discovery")
        self.assertGreater(out["results"][0]["bm25"], 0)


class Compact(_MemoryCase):
    def test_compact_evicts_lowest_and_returns_list(self):
        devices.MEMORY_CAPACITY = 3
        for index in range(5):
            self.now = T0 + timedelta(days=index)
            # 记忆立法批（MEM-02，2026-11-19）：容量淘汰作用域收窄为**校准类**用途，
            # 审计类（kind=lesson）豁免淘汰——本用例用 kind=fact（校准类）考淘汰序。
            memory(self.root, "append", "project",
                   text=f"unique memory token number {index}",
                   kind="fact", confidence=0.6)
        # 把最早的一条压到最低分：再等一段时间，让所有条目一起衰减但老的最狠。
        self.now = T0 + timedelta(days=400)
        out = memory(self.root, "compact", "project")
        self.assertEqual(out["action"], "compact")
        self.assertEqual(out["before"], 5)
        self.assertEqual(out["after"], 3)
        self.assertEqual(out["count"], 2)
        self.assertEqual(len(out["evicted"]), 2)
        remaining = memory(self.root, "read", "project", k=10)
        self.assertEqual(remaining["count"], 3)
        evicted_ids = {row["id"] for row in out["evicted"]}
        self.assertTrue(evicted_ids.isdisjoint(
            {row["id"] for row in remaining["results"]}))

    def test_compact_under_capacity_is_noop(self):
        memory(self.root, "append", "project", text="only one")
        out = memory(self.root, "compact", "project")
        self.assertEqual(out["evicted"], [])
        self.assertEqual(out["after"], 1)


class Validation(_MemoryCase):
    def test_invalid_scope_rejected(self):
        with self.assertRaises(DeviceError):
            memory(self.root, "read", "global")
        with self.assertRaises(DeviceError):
            memory(self.root, "stats", "global")

    def test_invalid_action_rejected(self):
        with self.assertRaises(DeviceError):
            memory(self.root, "purge", "project")

    def test_empty_text_rejected(self):
        with self.assertRaises(DeviceError):
            memory(self.root, "append", "project", text="   ")

    def test_confidence_out_of_range_rejected(self):
        for bad in (-0.01, 1.01):
            with self.assertRaises(DeviceError):
                memory(self.root, "append", "project", text="x", confidence=bad)

    def test_edit_missing_id_rejected(self):
        with self.assertRaises(DeviceError):
            memory(self.root, "edit", "project", id="deadbeefdeadbeef",
                   text="new")

    def test_forget_missing_id_rejected(self):
        with self.assertRaises(DeviceError):
            memory(self.root, "forget", "project", id="deadbeefdeadbeef",
                   reason="gone")

    def test_invalid_kind_rejected(self):
        with self.assertRaises(DeviceError):
            memory(self.root, "append", "project", text="x", kind="gospel")


class StatsAndLedger(_MemoryCase):
    def test_stats_reports_counts_average_and_last_update(self):
        memory(self.root, "append", "project", text="one fact", kind="fact")
        memory(self.root, "append", "project", text="two fact", kind="fact")
        out = memory(self.root, "stats", "project")
        self.assertEqual(set(out["scopes"]), {"agent", "project", "user"})
        row = out["scopes"]["project"]
        self.assertEqual(row["entries"], 2)
        self.assertGreater(row["avg_score"], 0)
        self.assertTrue(row["last_updated"].startswith("2026-01-01"))

    def test_memory_changed_fields_are_complete(self):
        ledger = _FakeLedger()
        receipt = memory(self.root, "append", "project", text="auditable",
                         confidence=0.8, ledger=ledger, actor="builder",
                         step="investigate")
        event = ledger.events[-1]
        self.assertEqual(event["type"], "memory.changed")
        payload = event["payload"]
        for key in ("id", "scope", "action", "V", "score", "jaccard"):
            self.assertIn(key, payload)
        self.assertEqual(payload["id"], receipt["id"])
        self.assertEqual(payload["action"], "quarantine")
        self.assertEqual(payload["scope"], "project")
        self.assertEqual(payload["actor"], "builder")

    def test_merge_logs_jaccard(self):
        ledger = _FakeLedger()
        memory(self.root, "append", "project", text="always use pytest before commit")
        memory(self.root, "append", "project",
               text="always use pytest before commit please", ledger=ledger)
        payload = ledger.events[-1]["payload"]
        self.assertEqual(payload["action"], "edit")
        self.assertTrue(payload["merged"])
        self.assertGreaterEqual(payload["jaccard"], 0.8)


class GatewayWiring(_MemoryCase):
    def test_gateway_injects_ledger_and_logs_memory_changed(self):
        ledger = Ledger(self.tmp / "ledger.ndjson")
        agents = {"builder": {
            "id": "builder", "charter": "构建工", "provider": "scripted-writer",
            "model": "demo", "tools": ["memory"],
            "budget": {"calls": 5, "tokens": 1000, "context_tokens": 100},
            "max_turns": 2,
        }}
        gate = Gateway(ledger, Artifacts(self.tmp / "art"), agents, self.root)
        out = gate.invoke("builder", "memory", {
            "action": "append", "scope": "project", "text": "gateway note",
        })
        self.assertEqual(out["action"], "quarantine")
        changed = [ev for ev in ledger.events if ev["type"] == "memory.changed"]
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0]["payload"]["scope"], "project")
        self.assertEqual(changed[0]["payload"]["actor"], "builder")
        # session 注入面不许由模型自带。
        with self.assertRaises(Reject):
            gate.invoke("builder", "memory", {
                "action": "append", "scope": "project", "text": "x",
                "ledger": "forged",
            })


class Wiring(unittest.TestCase):
    def test_memory_registered_and_builder_only(self):
        self.assertIn("memory", PLATES)
        self.assertIs(IMPL["memory"], memory)
        self.assertIn("memory", TOOL_SCHEMAS)
        agents = tomllib.loads(
            (RUNTIME / "agents" / "agents.toml").read_text(encoding="utf-8"))
        tables = agents["agent"]
        self.assertIn("memory", tables["builder"]["tools"])
        for name, table in tables.items():
            if name == "builder":
                continue
            self.assertNotIn("memory", table.get("tools", []))


if __name__ == "__main__":
    unittest.main()
