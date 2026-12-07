#!/usr/bin/env python3
"""B-02 根因考题面（test_page_ledger_archive_candidates）——读投影的档案候选面补全。

B-02（2c 批）：`archive_read._candidate_directories` 从前只扫两处——「旧库同目录
archive/」与「页根**上一级** archive/」。生产真实摆法是：

    旧库位       <root>/home/.sih/sihankor/ledger.sqlite
                  └ archive/epoch-…ndjson          ← 只有**旧**档案
    页根         <root>/workspaces/SiAgent/sihankor/ledger
                  └ archive/genesis.ndjson + frozen.ndjson   ← **现行**档案住这里
    库与页根不同父（库在 home/，页根在 workspaces/）

从前两条候选既不是库父、也不是页根父，现行档案必然找不着 ⇒ 读投影整条流报
「档案缺席」。本考题按这个真实摆法铺夹具：库位只放旧档案、现行档案放页根里、
库与页根不同父。

**双向留证**：本件在旧代码（`git show d5f30c89:py/page_ledger/archive_read.py`）上
必红、在新代码上必绿——读数两次都留（见 line-a/DONE.md 的 F3 段）。所以本件不做
「新代码自己跟自己比」的自证，而是钉「按真实摆法能不能读通」。

跑法（从 runtime 目录）：
    env PYTHONPATH=.:../py python3 -m unittest tests.test_page_ledger_archive_candidates -v
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger import archive_read, writer  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402

TS = "2026-12-07T00:00:00Z"
VIA = "test_page_ledger_archive_candidates"
STREAMS = ("gate", "lease", "taskbook-runs")
KINDS = {"gate": "gate_run", "lease": "lease_event",
         "taskbook-runs": "taskbook_run"}


def _payload(stream: str, seq: int) -> dict:
    tag = f"{stream}-{seq}"
    if stream == "gate":
        return {"commit": f"c-{tag}", "dirty": False, "gates": {"自检": "ok"},
                "gates_sha": f"gs-{tag}", "ts": TS}
    if stream == "lease":
        return {"lease_id": f"ls-{tag}", "event": "renewed", "branch": "law/b02",
                "base_commit": f"b-{tag}", "holder": "moc", "run_id": f"r-{tag}",
                "ts": TS, "worktree": f"wt-{tag}", "sealed_at": TS}
    return {"run_id": f"r-{tag}", "event": "dispatched", "branch": "law/b02",
            "spec_sha256": f"s-{tag}", "backend": "b", "seat": "B02", "ts": TS,
            "spec_path": f"spec/{tag}.md", "worktree": f"wt-{tag}",
            "output_file": f"out/{tag}.md", "session_pid": 4000 + seq}


def _record(stream: str, seq: int, origin: str) -> dict:
    return {"stream": stream, "seq": seq, "kind": KINDS[stream],
            "entity_key": f"e-{stream}-{seq}", "payload": _payload(stream, seq),
            "ts": TS, "origin": origin,
            "hash": hashlib.sha256(f"{stream}:{seq}".encode()).hexdigest()}


class ProductionLayoutBase(unittest.TestCase):
    """按生产真实摆法铺夹具：库位只放旧档案、现行档案在页根里、库与页根不同父。"""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="b02-layout-")
        self.addCleanup(self.tmpdir.cleanup)
        self.tmp = Path(self.tmpdir.name).resolve()
        # 旧库位（home/ 下的 .sih 摆法）——只放**旧**档案
        self.db = self.tmp / "home" / ".sih" / "sihankor" / "ledger.sqlite"
        self.old_archive_dir = self.db.parent / "archive"
        self.old_archive = self.old_archive_dir / "epoch-20261205T000014Z.ndjson"
        # 页根（workspaces/ 摆法）——**现行**档案住在这里
        self.root = self.tmp / "workspaces" / "SiAgent" / "sihankor" / "ledger"
        self.current_archive_dir = self.root / "archive"
        for directory in (self.old_archive_dir, self.current_archive_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self._saved = {key: os.environ.get(key) for key in
                       ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
                        "SIH_LEDGER_WRITE_AUTHORIZED")}
        self.addCleanup(self._restore_env)
        os.environ["SIH_LEDGER_DB"] = str(self.db)
        os.environ.pop("SIH_PAGE_LEDGER", None)
        self.policy = copy.deepcopy(load_policy())
        # 显式旧库路径（政策缺省库换成它）——杀「写生产库授权」的歧义。
        self.policy["db"]["default_path"] = str(self.tmp / "policy-default" / "x.sqlite")

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _assert_layout_is_production_shaped(self, *, seeded: bool = False) -> None:
        """夹具自检：库位只有旧档案、现行档案在页根里、两者不同父。

        ``seeded=False``（未种档案时）只判摆法；``seeded=True`` 另判两本档案真在盘。
        """
        if seeded:
            self.assertTrue(self.old_archive.is_file(), "旧档案必须在库位 archive/")
            self.assertFalse((self.old_archive_dir / "current.ndjson").exists(),
                             "库位只许有**旧**档案")
        self.assertNotEqual(self.old_archive_dir.parent, self.root,
                            "库与页根必须不同父（生产摆法）")
        self.assertNotEqual(self.root.parent, self.root,
                             "页根不能是根")
        self.assertFalse((self.root.parent / "archive").exists(),
                         "页根上一级不放 archive/（生产就是这样）")

    def _seed(self) -> dict:
        """旧档案放库位（冻结前 2 行／流），现行档案放页根（冻结时那 1 行）。"""
        legacy_records = [_record(stream, 1, "legacy") for stream in STREAMS]
        frozen_records = [_record(stream, 2, "legacy") for stream in STREAMS]
        self.old_archive.write_bytes(
            "".join(canonical_json(row) + "\n" for row in legacy_records).encode("utf-8"))
        # 现行档案（在页根 archive/ 里）＝冻结那一刻的完整快照（含两条力）
        current_body = "".join(canonical_json(row) + "\n" for row in
                               sorted(legacy_records + frozen_records,
                                      key=lambda r: (r["stream"], r["seq"]))).encode("utf-8")
        current_path = self.current_archive_dir / "frozen.ndjson"
        current_path.write_bytes(current_body)
        archive_root = "ar:" + hashlib.sha256(current_body).hexdigest()
        count = len(current_body.splitlines())

        genesis = writer.emit(
            root=self.root, kind="genesis", entity_key=archive_root,
            semantic_key={"archive_root": archive_root},
            decision={"archive_root": archive_root, "archive_page_count": count},
            payload={"archive_root": archive_root, "archive_page_count": count,
                     "ledger_version": "page-v1", "created_at": TS},
            parents=[], refs=[f"archive:{archive_root}"], by="moc", via=VIA,
            batch_id="batch:control", ts=TS, policy=self.policy)
        marks = []
        for stream in STREAMS:
            selected = sorted((row for row in legacy_records + frozen_records
                               if row["stream"] == stream), key=lambda r: r["seq"])
            marks.append({"stream": stream, "rows": len(selected),
                          "legacy_rows": sum(r["origin"] == "legacy" for r in selected),
                          "max_seq": selected[-1]["seq"],
                          "last_hash": selected[-1]["hash"]})
        public = {"archive_root": archive_root, "archive_page_count": count,
                  "frozen_at": TS, "watermarks": marks}
        writer.emit(
            root=self.root, kind="cutover", entity_key=archive_root,
            semantic_key={"archive_root": archive_root},
            decision=dict(public), payload=public, parents=[genesis["page_id"]],
            refs=[f"archive:{archive_root}"], by="moc", via=VIA,
            batch_id="batch:cutover:b02", ts=TS, policy=self.policy)
        return {"archive_root": archive_root, "count": count,
                "legacy_body": legacy_body_bytes(legacy_records),
                "current_path": current_path}


def legacy_body_bytes(records: list[dict]) -> bytes:
    return "".join(canonical_json(row) + "\n" for row in
                   sorted(records, key=lambda r: (r["stream"], r["seq"]))).encode("utf-8")


class CandidateDirectoriesTest(ProductionLayoutBase):
    """一：候选目录顺序与去重（旧库同目录 → 页根自己的 → 页根上一级）。"""

    def test_order_is_legacy_then_page_own_then_parent(self):
        self._assert_layout_is_production_shaped()
        dirs = archive_read._candidate_directories(self.root, self.db)
        self.assertEqual(dirs, [
            self.old_archive_dir,
            self.current_archive_dir,
            self.root.parent / "archive",
        ], "候选顺序＝旧库同目录 → 页根自己的 archive/ → 页根上一级")

    def test_duplicates_collapse_first_wins(self):
        """旧库与页根同父时两端算出的目录是同一个串——去重保先到。"""
        dirs = archive_read._candidate_directories(self.root, self.root / "ledger.sqlite")
        self.assertEqual(len(dirs), len({str(item) for item in dirs}))
        self.assertEqual(dirs[0], self.root / "archive")

    def test_page_root_own_archive_is_in_the_candidate_face(self):
        """B-02 本体：**页根自己的 archive/** 必须在候选面里（从前不在）。"""
        dirs = archive_read._candidate_directories(self.root, self.db)
        self.assertIn(self.root.expanduser() / "archive", dirs,
                      "页根自己的 archive/ 缺席＝生产现行档案必被漏")


class ReadThroughProductionLayoutTest(ProductionLayoutBase):
    """二：按生产真实摆法读通（旧代码上必红、新代码上必绿）。"""

    def test_archive_rows_readable_in_production_layout(self):
        self._seed()
        self._assert_layout_is_production_shaped(seeded=True)
        for stream in STREAMS:
            with self.subTest(stream=stream):
                rows = archive_read.archive_rows_for_stream(
                    self.root, stream, policy=self.policy)
                self.assertEqual(len(rows), 2, f"{stream} 应有 2 条冻结前档案行")

    def test_old_archive_alone_does_not_satisfy_the_anchor(self):
        """旧档案（库位那本）**不等于**现行档案（页根那本）——哈希不同，不能冒充。"""
        fixture = self._seed()
        self.assertEqual(
            fixture["archive_root"],
            "ar:" + hashlib.sha256(fixture["current_path"].read_bytes()).hexdigest(),
            "锚必须对的是页根里那本现行档案")
        old_body = self.old_archive.read_bytes()
        self.assertNotEqual(
            "ar:" + hashlib.sha256(old_body).hexdigest(), fixture["archive_root"],
            "旧档案与现行档案字节不同（夹具自检：两本确实不是同一份）")
        self.assertNotEqual(
            "ar:" + hashlib.sha256(fixture["legacy_body"]).hexdigest(),
            fixture["archive_root"],
            "旧档案只含冻结前两行，现行档案含冻结时三行——不可互换")

    def test_reading_uses_current_archive_path(self):
        """读数落地：命中的候选就是页根里那本（不是库位那本）。"""
        fixture = self._seed()
        rows = archive_read.archive_rows_for_stream(self.root, "gate",
                                                    policy=self.policy)
        self.assertEqual(len(rows), 2)
        candidates = archive_read._candidate_paths(self.root, self.policy)
        self.assertIn(str(fixture["current_path"]), candidates,
                      "页根里的现行档案必须在候选面里被看到")


class OldCodeRedProofTest(ProductionLayoutBase):
    """三：双向留证用的机件——直接拿旧版 `_candidate_directories` 跑同一夹具。

    旧版函数从 `git show d5f30c89:py/page_ledger/archive_read.py` 里**原样**截出
    （不手抄：本件在模块加载时从该提交取源码、编译、取函数）。旧版在��夹具上必须
    找不到页根现行档案（候选面缺第 2 条）⇒ 读投影报「档案缺席」。
    """

    @staticmethod
    def _old_function():
        import subprocess
        source = subprocess.run(
            ["git", "-C", str(REPO), "show", "d5f30c89:py/page_ledger/archive_read.py"],
            capture_output=True, text=True)
        if source.returncode != 0:
            raise unittest.SkipTest(f"取不到旧版源码（{source.stderr.strip()[:120]}）")
        # 只执行候选目录函数的定义段（模块级常量不参与），不 import 旧模块。
        start = source.stdout.index("def _candidate_directories(")
        end = source.stdout.index("\ndef _scan_candidate_directory(", start)
        namespace: dict = {"Path": Path}
        exec(compile(source.stdout[start:end], "<old-archive-read>", "exec"), namespace)
        return namespace["_candidate_directories"]

    def test_old_function_misses_page_own_archive_new_function_sees_it(self):
        old_fn = self._old_function()
        old_dirs = old_fn(self.root, self.db)
        self.assertEqual(old_dirs, [self.old_archive_dir, self.root.parent / "archive"],
                         "旧版候选面只有两处（本考题的钉面）")
        self.assertNotIn(self.root.expanduser() / "archive", old_dirs,
                         "旧版看不见页根自己的 archive/ ＝ B-02 的根因")
        new_dirs = archive_read._candidate_directories(self.root, self.db)
        self.assertIn(self.root.expanduser() / "archive", new_dirs,
                      "新版必须看见页根自己的 archive/")


class ArchiveReadPropertyRegression(ProductionLayoutBase):
    """四：既有口径不被反向改坏——缺档案仍要红、上一级档案仍可用。"""

    def test_missing_current_archive_still_red(self):
        fixture = self._seed()
        fixture["current_path"].unlink()
        with self.assertRaises(PageLedgerError) as ctx:
            archive_read.archive_rows_for_stream(self.root, "gate", policy=self.policy)
        self.assertIn("档案", str(ctx.exception))

    def test_parent_level_archive_is_still_a_candidate(self):
        """第 3 条不许删：把现行档案挪到页根上一级，仍须读得通。"""
        fixture = self._seed()
        parent_dir = self.root.parent / "archive"
        parent_dir.mkdir(parents=True, exist_ok=True)
        target = parent_dir / "frozen.ndjson"
        shutil.move(str(fixture["current_path"]), str(target))
        rows = archive_read.archive_rows_for_stream(self.root, "gate",
                                                    policy=self.policy)
        self.assertEqual(len(rows), 2)


if __name__ == "__main__":
    unittest.main()
