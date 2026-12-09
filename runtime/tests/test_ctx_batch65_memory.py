"""批 65：memory 读侧注入＋写侧有界压缩归档（zstd＋字典，不用 gzip）。

覆盖：
  一 注入：6 条记忆只取相关前 5 条，每条 ≤40 字且带 id／scope／age／source；
  二 无命中不出节（不塞空节、不占位）；
  三 超长正文截断并补 `…`；
  四 排序＝BM25×score，条数上限 5；
  五 份额超限按 lowest 丢并留痕；
  六 1 万行 WAL → compact：快照留活跃集、WAL 清空、归档可 verify；
  七 篡改归档 1 字节 → verify 失败关闭；
  八 memory.compacted 字段齐全；
  九 retired_ids 与墓碑一致；
  十 compact 前后 read 结果一致；
  十一 归档是 zstd（非 gzip）且字典指纹文件在位；
  十二 配置件覆盖阈值、行数阈值可自动触发 compact；
  十三 verify 未知 sha16 失败关闭；
  十四 `<scope>.wal.jsonl` 兼容别名在位。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


from sihruntime import context as ctxmod  # noqa: E402
from sihruntime import devices  # noqa: E402
from sihruntime.devices import DeviceError, memory  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
AGENT = {"id": "writer", "charter": "写手：先看再改。", "tools": []}
RELEVANT = [
    "pytest fixture discovery uses conftest.py",
    "pytest fixture scope session shares state",
    "pytest fixture teardown order is reversed",
    "pytest fixture autouse runs everywhere",
    "pytest fixture params create cartesian product",
]
UNRELATED = "cargo release profile opt-level three"


class _FakeLedger:
    def __init__(self):
        self.events = []

    def append(self, type_: str, payload: dict) -> dict:
        self.events.append({"type": type_, "payload": payload})
        return self.events[-1]


class _Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "workspace"
        self.root.mkdir()
        self.memory_dir = self.tmp / "memory"
        self.config = self.tmp / "memory.toml"
        self._old = {name: os.environ.get(name) for name in
                     ("SIH_MEMORY_DIR", "SIH_MEMORY_CONFIG",
                      "SIH_MEMORY_WAL_MAX_BYTES", "SIH_MEMORY_WAL_MAX_LINES")}
        os.environ["SIH_MEMORY_DIR"] = str(self.memory_dir)
        os.environ["SIH_MEMORY_CONFIG"] = str(self.config)
        for name in ("SIH_MEMORY_WAL_MAX_BYTES", "SIH_MEMORY_WAL_MAX_LINES"):
            os.environ.pop(name, None)
        self._old_now = devices._memory_now
        self._old_capacity = devices.MEMORY_CAPACITY
        self.now = T0
        devices._memory_now = lambda: self.now
        devices.MEMORY_CAPACITY = 200

    def tearDown(self):
        devices._memory_now = self._old_now
        devices.MEMORY_CAPACITY = self._old_capacity
        for name, value in self._old.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self._tmp.cleanup()

    # ---- 夹具 ----
    def wal(self) -> Path:
        return self.root / ".sih" / "memory.jsonl"

    def snapshot(self) -> Path:
        return self.root / ".sih" / "memory.snapshot.jsonl"

    def archive_dir(self) -> Path:
        return self.root / ".sih" / "archive"

    def append(self, text: str, **kw) -> dict:
        return memory(self.root, "append", "project", text=text, **kw)

    def seed_relevant(self) -> None:
        for text in RELEVANT:
            self.append(text, kind="pref", confidence=0.9)
        self.append(UNRELATED, kind="fact", confidence=0.9)

    def build(self, query: str, budget: int = 32000) -> dict:
        return ctxmod.assemble_for_turn(
            agent=AGENT, task=query, history=[], session="s", turn=0,
            step="investigate", artifacts_dir=self.tmp / "artifacts",
            budget=budget, memory_root=self.root, memory_query=query)

    def memory_cards(self, built: dict) -> list[dict]:
        return [c for c in built["blob"]["sections"] if c["kind"] == "memory"]

    def write_wal(self, count: int) -> None:
        path = self.wal()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as handle:
            for i in range(count):
                row = {
                    "id": f"{i:016x}", "scope": "project",
                    "text": f"memory row number {i} with a little padding",
                    "kind": "fact", "source": "batch65",
                    "confidence": 0.7,
                    "created_at": T0.isoformat(), "updated_at": T0.isoformat(),
                    "revision": 1, "deleted": False,
                }
                handle.write(json.dumps(row, ensure_ascii=False,
                                        sort_keys=True) + "\n")


class Injection(_Base):
    def test_relevant_five_enter_section_with_fields(self):
        self.seed_relevant()
        built = self.build("fix pytest fixture discovery")
        cards = self.memory_cards(built)
        self.assertEqual(len(cards), 1)
        card = cards[0]
        self.assertTrue(card["id"].startswith("memory:"))
        ids = card["id"][len("memory:"):].split(".")
        self.assertEqual(len(ids), 5)
        self.assertEqual(built["blob"]["memory_ids"], ids)
        self.assertEqual(built["request"]["memory"]["ids"], ids)
        text = built["request"]["memory"]["text"]
        lines = [line for line in text.splitlines() if line.strip()]
        self.assertEqual(len(lines), 5)
        for line, mem_id in zip(lines, ids):
            self.assertTrue(line.startswith(f"- {mem_id} [project/0d "))
            self.assertIn("] ", line)
        self.assertNotIn("cargo release", text)
        self.assertEqual([c["id"] for c in self.memory_cards(built)],
                         [card["id"]])

    def test_no_hit_emits_no_section_and_no_placeholder(self):
        self.seed_relevant()
        built = self.build("kubernetes helm chart")
        self.assertEqual(self.memory_cards(built), [])
        self.assertNotIn("memory", built["request"])
        self.assertNotIn("memory_ids", built["blob"])
        raw = ctxmod.build_sections(AGENT, "kubernetes helm",
                                    [], memory_root=self.root,
                                    memory_query="kubernetes helm")
        self.assertFalse([s for s in raw if s["kind"] == "memory"])

    def test_long_text_is_clipped_to_40_with_ellipsis(self):
        self.append("pytest " + "x" * 120, kind="pref", confidence=0.9)
        rows = devices.memory_retrieve(self.root, "pytest")
        self.assertEqual(len(rows), 1)
        self.assertLessEqual(len(rows[0]["text"]), 40)
        self.assertTrue(rows[0]["text"].endswith("…"))

    def test_rank_and_limit_five(self):
        # 六条都相关、彼此不近重复：BM25 全 >0，但只取前 5 条。
        for i in range(6):
            self.append(f"pytest fixture angle{i} unique{i} detail{i}",
                        kind="pref", confidence=0.9)
        rows = devices.memory_retrieve(self.root, "pytest fixture", limit=5)
        self.assertEqual(len(rows), 5)
        ranks = [row["rank"] for row in rows]
        self.assertEqual(ranks, sorted(ranks, reverse=True))
        self.assertTrue(all(row["bm25"] > 0 for row in rows))

    def test_share_overflow_drops_with_lowest_policy(self):
        """该类合计超 cap → 按 drop 策略逐出并留痕（回归；装配器层）。

        批⑳甲：单元闸的生效上限＝min(单元 2000, 份额×本轮预算)。这里两节 memory 各
        10 token：各 ≤ 生效上限（cap＝.01×1000＝10，单份不触发单元闸），合计 20 > cap 10
        → 后一节按 drop=lowest 逐出并留痕（why=over-share）——份额闸逐字不动。
        （单份超生效上限时走的是单元闸：转指针，无 ref 即拒装——见下一题。）
        """
        mod = ctxmod._assembler()
        reg = ctxmod.registry()
        plan = {"task": {"budget": 1000, "agent": "writer"},
                "section": [
                    {"id": "memory:m1", "kind": "memory", "tokens": 10,
                     "content": "a", "source": "memory", "match": "hit",
                     "query": "pytest", "version": "v1"},
                    {"id": "memory:m2", "kind": "memory", "tokens": 10,
                     "content": "b", "source": "memory", "match": "hit",
                     "query": "pytest", "version": "v1"}]}
        mod.declare_slots(plan, reg)
        with tempfile.TemporaryDirectory() as tds:
            res = mod.assemble(plan, reg, Path(tds), allow_foreign=True)
        dropped = [row for row in res["dropped"] if row["kind"] == "memory"]
        self.assertEqual(len(dropped), 1, res["dropped"])
        self.assertEqual(dropped[0]["why"], "over-share")
        self.assertEqual(dropped[0]["policy"], "lowest")
        self.assertEqual([c["id"] for c in res["sections"]
                          if c["kind"] == "memory"], ["memory:m1"])

    def test_single_memory_over_effective_limit_refuses(self):
        """批⑳甲：单份 memory 卡超生效上限且无 ref → 拒装（指针指空；fail-closed）。

        生效上限＝min(单元 2000, 份额 .01×本轮预算 100＝1)＝1；注入卡 93 token 超限，
        无 ref 可转指针 → 拒装（真异常照旧 fail-closed，不静默内联）。
        """
        self.seed_relevant()
        with self.assertRaises(ctxmod.ContextError) as cm:
            self.build("pytest fixture", budget=100)
        self.assertIn("指针指空", str(cm.exception))


class Archive(_Base):
    def test_ten_thousand_rows_compact_and_verify(self):
        self.write_wal(10000)
        ledger = _FakeLedger()
        out = memory(self.root, "compact", "project", ledger=ledger)
        self.assertEqual(out["before"], 10000)
        self.assertEqual(out["after"], 200)
        self.assertEqual(out["count"], 9800)
        self.assertTrue(out["archive_sha16"])
        self.assertEqual(self.wal().read_bytes(), b"")
        snapshot = [json.loads(line) for line in
                    self.snapshot().read_text(encoding="utf-8").splitlines()
                    if line.strip()]
        self.assertEqual(len(snapshot), 200)
        archive = self.archive_dir() / out["archive_path"]
        self.assertTrue(archive.is_file())
        dict_file = self.archive_dir() / (archive.name[: -len(".jsonl.zst")]
                                          + ".dict.sha16")
        self.assertTrue(dict_file.is_file())
        self.assertTrue(dict_file.read_text(encoding="utf-8").strip())
        self.assertEqual(archive.read_bytes()[:4], bytes.fromhex("28b52ffd"))
        self.assertNotEqual(archive.read_bytes()[:2], b"\x1f\x8b")
        report = memory(self.root, "verify", archive=out["archive_sha16"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["raw_sha256"], out["raw_sha256"])
        self.assertEqual(report["codec"], "zstd+dict")
        self.assertEqual(ledger.events[-1]["type"], "memory.compacted")
        payload = ledger.events[-1]["payload"]
        for key in ("scope", "before_sha", "after_sha", "retired_ids",
                    "retired_count", "archive_sha16", "compressed_sha16",
                    "raw_sha256"):
            self.assertIn(key, payload)
        self.assertEqual(payload["archive_sha16"], out["archive_sha16"])

    def test_tamper_one_byte_fails_closed(self):
        self.write_wal(20)
        out = memory(self.root, "compact", "project")
        path = self.archive_dir() / out["archive_path"]
        blob = bytearray(path.read_bytes())
        blob[10] ^= 0x01
        path.write_bytes(bytes(blob))
        with self.assertRaises(DeviceError):
            memory(self.root, "verify", archive=out["archive_sha16"])

    def test_avoid_gzip_by_construction(self):
        self.write_wal(20)
        out = memory(self.root, "compact", "project")
        path = self.archive_dir() / out["archive_path"]
        self.assertEqual(out["archive_sha16"],
                         hashlib.sha256(path.read_bytes()).hexdigest()[:16])
        self.assertTrue(out["dict_sha16"])

    def test_retired_ids_match_tombstones(self):
        receipts = [self.append(f"retire candidate {i} unique{i}",
                                kind="fact") for i in range(4)]
        tombstones = {receipts[0]["id"], receipts[2]["id"]}
        for rid in tombstones:
            memory(self.root, "forget", "project", id=rid, reason="gone")
        out = memory(self.root, "compact", "project")
        self.assertEqual(set(out["retired_ids"]), tombstones)
        self.assertEqual(out["retired_count"], 2)

    def test_read_identical_before_and_after_compact(self):
        for i in range(12):
            self.append(f"stable memory row {i} unique{i}", kind="fact",
                        confidence=0.8)
        before = memory(self.root, "read", "project", k=100)
        out = memory(self.root, "compact", "project")
        after = memory(self.root, "read", "project", k=100)
        self.assertEqual(before["count"], after["count"])
        self.assertEqual(
            [(row["id"], row["text"], row["score"]) for row in before["results"]],
            [(row["id"], row["text"], row["score"]) for row in after["results"]])
        self.assertEqual(out["before"], out["after"])

    def test_verify_unknown_archive_fails_closed(self):
        self.write_wal(5)
        memory(self.root, "compact", "project")
        with self.assertRaises(DeviceError):
            memory(self.root, "verify", archive="deadbeefdeadbeef")


class ConfigAndAlias(_Base):
    def test_config_overrides_thresholds(self):
        self.config.write_text(
            "[memory]\nwal_max_bytes = 4096\nwal_max_lines = 7\n",
            encoding="utf-8")
        limits = devices._memory_limits()
        self.assertEqual(limits["wal_max_bytes"], 4096)
        self.assertEqual(limits["wal_max_lines"], 7)
        stats = memory(self.root, "stats", "")
        self.assertEqual(stats["scopes"]["project"]["wal_max_bytes"], 4096)
        self.assertEqual(stats["scopes"]["project"]["wal_max_lines"], 7)

    def test_line_threshold_auto_compacts(self):
        self.config.write_text("[memory]\nwal_max_lines = 5\n",
                               encoding="utf-8")
        for i in range(6):
            self.append(f"auto compact row {i} unique{i}", kind="fact")
        self.assertEqual(self.wal().read_bytes(), b"")
        self.assertTrue(list(self.archive_dir().glob("*.jsonl.zst")))
        stats = memory(self.root, "stats", "")
        self.assertEqual(stats["scopes"]["project"]["wal_lines"], 0)
        self.assertEqual(stats["scopes"]["project"]["archives"], 1)

    def test_wal_alias_points_at_same_log(self):
        self.append("alias memory row", kind="fact")
        alias = self.root / ".sih" / "memory.wal.jsonl"
        self.assertTrue(alias.exists())
        self.assertEqual(alias.read_text(encoding="utf-8"),
                         self.wal().read_text(encoding="utf-8"))

    def test_stats_reports_snapshot_and_wal_paths(self):
        self.append("stats memory row", kind="fact")
        row = memory(self.root, "stats", "")["scopes"]["project"]
        self.assertEqual(Path(row["path"]).resolve(), self.wal().resolve())
        self.assertEqual(Path(row["snapshot_path"]).resolve(),
                         self.snapshot().resolve())
        self.assertEqual(row["entries"], 1)
        self.assertGreater(row["wal_bytes"], 0)


if __name__ == "__main__":
    unittest.main()
