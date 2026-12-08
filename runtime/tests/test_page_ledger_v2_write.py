#!/usr/bin/env python3
"""活页账 v2 写径地基考题面（test_page_ledger_v2_write）——A1 席验收口径。

覆盖（spec-page-ledger-v2.md §3 写径地基；任务单 A1 七项）：
  一、init：幂等；.gitattributes（pages/** -text；仓内子路径追加仓根段）；
      .gitignore（index.sqlite、index.sqlite-*、.emit-lock、临时件）；CLI init；
      独立目录（仓外）不追加仓根段；页根被文件占用拒；
  二、ops 本机工作台：emit 落 ops／read_ops 读；ops=None 不动、{}＝清空；
      rebuild（派生面重建）不清 ops；WAL＋busy_timeout 在位；
  三、批键 helper：run/lease/gate 三形；坏形拒（空 id／坏 ts／短 sha）；
  四、close_batch：集合相等（清单根/条数=批内实有页）；空批无清单；
      缺页 replay 补（列表与可调用两形）；收口重跑同清单幂等；
      控制批拒；他批 sid 撞批拒；checkpoint_every_batches 每 N 批检查点；
  五、性能快路径：索引在场走快路径、删索引回退全扫同字节；盘外补页（数不符）
      回退全扫；显式 parents 快验（store.read）；双进程并发 emit 无分叉；
  六、emit_many：批内链式接父、索引单事务、空 drafts 返回空表；
  七、10k 页基准：单发 <10ms、连写 <2min（可用 SIH_V2A_BENCH_N 缩样调试）。

全部测试用临时目录；不写 ~/.sih、不碰生产 ledger.sqlite、不动政策件与适配器。

授权链：用户裁定 2026-12-03「只脱敏，不锁」（活页账 v2）
→ experiments/rigs/spec-page-ledger-v2.md §3 → 本件（考题面）。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import hashlib  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from page_ledger import cli, writer  # noqa: E402
from page_ledger.dag import ancestors, heads  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.manifest import verify_manifest  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = load_policy()
TS = "2026-12-03T00:00:00Z"
PY_DIR = PATHS.get("toolkit_devices")


def run_cli(argv: list[str]) -> tuple[int, dict]:
    """跑 cli.main(argv)，捕获输出，返回（退出码, 末行 JSON）。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1]) if lines else {}


def genesis(root: Path, *, ts: str = TS) -> dict:
    """建 genesis 锚页（唯一写路径经 writer.emit）。"""
    ar = "ar:" + "a" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        payload={"archive_root": ar, "archive_page_count": 0,
                 "ledger_version": "page-v1", "created_at": ts},
        parents=[], by="moc", via="v2-write-test", batch_id="batch:control",
        ts=ts, policy=POLICY,
    )


def gate_draft(commit: str, *, batch: str, ts: str = TS) -> dict:
    """gate_run 草稿（无敏感面；键面恰为 public_fields 闭集）。"""
    return {
        "kind": "gate_run", "entity_key": commit,
        "semantic_key": {"commit": commit, "gates_sha": f"gs-{commit}"},
        "decision": {"dirty": False, "gates": ["unit:ok"]},
        "payload": {"commit": commit, "dirty": False,
                    "gates": ["unit:ok"], "gates_sha": f"gs-{commit}"},
        "refs": [f"commit:{commit}", f"gates_sha:gs-{commit}"],
        "by": "gate", "via": "v2-write-test", "batch_id": batch, "ts": ts,
    }


def gate_emit(root: Path, commit: str, *, batch: str, ts: str = TS,
              parents=None, ops=None) -> dict:
    """gate_run 单发（走 writer.emit 全流程）。"""
    draft = gate_draft(commit, batch=batch, ts=ts)
    return writer.emit(
        root=root, kind=draft["kind"], entity_key=draft["entity_key"],
        semantic_key=draft["semantic_key"], decision=draft["decision"],
        payload=draft["payload"], refs=draft["refs"], by=draft["by"],
        via=draft["via"], batch_id=batch, ts=ts, parents=parents, ops=ops,
        policy=POLICY,
    )


def cutover_unclosed(root: Path, genesis_page: dict, *,
                     ts: str | None = None,
                     name: str = "epoch-cutover.ndjson") -> dict:
    """诚实门（W3）前置：落一张**未收口**的 cutover 冻结水位线页＋在盘档案。

    与 migrate.freeze 同形（水位三流、档案内容寻址、refs 记 `page:<genesis>`），
    但**不** close_batch／不贴检查点——本批考题数的是 close_batch 自己的清单与
    检查点，夹具不许先塞封条；该批因此留在途（pending 列名不红）。
    ts 取现时，免得撞 [pending].max_age_hours 过期红。
    """
    directory = root.parent / "archive"
    directory.mkdir(parents=True, exist_ok=True)
    archive_path = directory / name
    body = b'{"stream":"gate","seq":1}\n'
    archive_path.write_bytes(body)
    archive_root = "ar:" + hashlib.sha256(body).hexdigest()
    rows = len(body.splitlines())
    ts = ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    watermarks = [{"stream": stream, "rows": rows, "legacy_rows": rows,
                   "max_seq": rows, "last_hash": "GENESIS-LEDGER"}
                  for stream in ("gate", "lease", "taskbook-runs")]
    public = {"archive_root": archive_root, "archive_page_count": rows,
              "frozen_at": ts, "watermarks": watermarks}
    refs = [f"archive:{archive_root}", f"page:{genesis_page['page_id']}"]
    batch_id = f"batch:cutover:{ts}:{archive_root[3:15]}"
    page = writer.emit(
        root=root, kind="cutover", entity_key=archive_root,
        semantic_key={"archive_root": archive_root},
        decision=dict(public), payload=dict(public),
        parents=heads(list(PageStore(root, policy=POLICY).iter_pages())),
        refs=refs, by="moc", via="v2-write-test",
        batch_id=batch_id, ts=ts, policy=POLICY,
    )
    return {"cutover": page, "archive": archive_path, "archive_root": archive_root}


class V2WriteBase(unittest.TestCase):
    """共用夹具：一个临时页根（先 init）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-v2a-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "ledger"
        init_root(self.root)


# ── 一、init ──────────────────────────────────────────────────────────────
class InitRoot(V2WriteBase):
    def test_00_init_creates_and_is_idempotent(self) -> None:
        self.assertTrue((self.root / "pages").is_dir())
        self.assertTrue((self.root / "index.sqlite").is_file())
        # 重跑幂等：行不重复、目录不动、返回同构读数。
        again = init_root(self.root)
        self.assertEqual(again["root"], str(self.root))
        attrs = (self.root / ".gitattributes").read_text().splitlines()
        self.assertEqual(attrs, ["pages/** -text"])
        ignore = (self.root / ".gitignore").read_text().splitlines()
        self.assertEqual(ignore, ["index.sqlite", "index.sqlite-*", ".emit-lock", "*.tmp"])
        # 幂等再验：mtime 不变（无 added 行不重写）。
        mtime = (self.root / ".gitattributes").stat().st_mtime_ns
        init_root(self.root)
        self.assertEqual((self.root / ".gitattributes").stat().st_mtime_ns, mtime)

    def test_01_init_in_repo_subpath_appends_repo_attributes(self) -> None:
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        sub = repo / "ledger"
        summary = init_root(sub)
        self.assertEqual(summary["repo_root"], str(repo.resolve()))
        self.assertEqual(summary["repo_attributes_line"], "ledger/**/pages/** -text")
        self.assertEqual(
            (repo / ".gitattributes").read_text().splitlines(),
            ["ledger/**/pages/** -text"])
        # 子页根本身仍有 pages/** -text。
        self.assertEqual((sub / ".gitattributes").read_text().splitlines(),
                         ["pages/** -text"])
        # 幂等：重跑不重复行。
        init_root(sub)
        self.assertEqual((repo / ".gitattributes").read_text().splitlines(),
                         ["ledger/**/pages/** -text"])

    def test_02_init_outside_repo_no_repo_line(self) -> None:
        lone = self.tmp / "lone-root"
        summary = init_root(lone)
        self.assertIsNone(summary["repo_root"])
        self.assertIsNone(summary["repo_attributes_line"])
        self.assertFalse((self.tmp / ".gitattributes").exists())

    def test_03_init_cli_creates_root(self) -> None:
        target = self.tmp / "cli-root"
        code, detail = run_cli(["init", "--root", str(target)])
        self.assertEqual(code, 0)
        self.assertEqual(detail["status"], "ok")
        self.assertTrue((target / "pages").is_dir())
        self.assertTrue((target / "index.sqlite").is_file())
        # 幂等：重跑仍 ok。
        code2, _ = run_cli(["init", "--root", str(target)])
        self.assertEqual(code2, 0)
        # 用法错：页根被文件占用 → 2。
        occupied = self.tmp / "occupied"
        occupied.write_text("not a dir")
        code3, detail3 = run_cli(["init", "--root", str(occupied)])
        self.assertEqual(code3, 2)
        self.assertEqual(detail3["status"], "usage")

    def test_04_init_index_has_wal_and_ops_schema(self) -> None:
        index = PageIndex(self.root / "index.sqlite")
        try:
            conn = index._db()
            self.assertEqual(
                conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            busy = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            self.assertEqual(busy, 5000)
            names = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertIn("ops", names)
        finally:
            index.close()


# ── 二、ops 本机工作台 ────────────────────────────────────────────────────
class OpsWorkbench(V2WriteBase):
    def test_10_emit_ops_roundtrip(self) -> None:
        genesis(self.root)
        page = gate_emit(self.root, "c-ops", batch="batch:run:ops",
                         ops={"session_pid": 42, "worktree": "/wt/x",
                              "ratio": 0.5, "flag": True})
        self.assertEqual(
            writer.read_ops(self.root, page["page_id"]),
            {"session_pid": 42, "worktree": "/wt/x", "ratio": 0.5, "flag": True})
        index = PageIndex(self.root / "index.sqlite")
        try:
            self.assertEqual(index.read_ops(page["page_id"])["session_pid"], 42)
        finally:
            index.close()

    def test_11_emit_ops_none_keeps_and_empty_clears(self) -> None:
        anchor = genesis(self.root)
        page = gate_emit(self.root, "c-ops2", batch="batch:run:ops2",
                         ops={"keep": "me"})
        self.assertEqual(page["parents"], [anchor["page_id"]])
        # ops=None（同父重放＝同页幂等）不动既有工作台字段。
        gate_emit(self.root, "c-ops2", batch="batch:run:ops2",
                  parents=[anchor["page_id"]], ops=None)
        self.assertEqual(writer.read_ops(self.root, page["page_id"]), {"keep": "me"})
        # ops={}（同页幂等重放）显式清空。
        gate_emit(self.root, "c-ops2", batch="batch:run:ops2",
                  parents=[anchor["page_id"]], ops={})
        self.assertEqual(writer.read_ops(self.root, page["page_id"]), {})

    def test_12_rebuild_preserves_ops(self) -> None:
        genesis(self.root)
        page = gate_emit(self.root, "c-ops3", batch="batch:run:ops3",
                         ops={"sealed_at": TS})
        index = PageIndex(self.root / "index.sqlite")
        try:
            summary = index.rebuild(PageStore(self.root, policy=POLICY))
            self.assertEqual(summary["pages"], 2)
            self.assertEqual(index.read_ops(page["page_id"]), {"sealed_at": TS})
        finally:
            index.close()

    def test_13_read_ops_missing_is_empty(self) -> None:
        self.assertEqual(writer.read_ops(self.root, "pg:" + "0" * 64), {})
        lone = self.tmp / "no-index"
        lone.mkdir()
        self.assertEqual(writer.read_ops(lone, "pg:" + "0" * 64), {})


# ── 三、批键 helper ───────────────────────────────────────────────────────
class BatchKeys(unittest.TestCase):
    def test_20_batch_keys_shapes(self) -> None:
        self.assertEqual(writer.batch_key_run("r-1"), "batch:run:r-1")
        self.assertEqual(writer.batch_key_lease("L-9"), "batch:lease:L-9")
        self.assertEqual(writer.batch_key_gate(TS, "abcd1234ef99"),
                         f"batch:gate:{TS}-abcd1234")
        # 容忍 gs:/sha256: 前缀，取前 8 位。
        self.assertEqual(writer.batch_key_gate(TS, "gs:abcd1234ef99"),
                         f"batch:gate:{TS}-abcd1234")

    def test_21_batch_keys_reject_bad_shapes(self) -> None:
        for call in (
            lambda: writer.batch_key_run(""),
            lambda: writer.batch_key_run(" r"),
            lambda: writer.batch_key_lease(None),
            lambda: writer.batch_key_gate("2026-12-03", "abcd1234"),
            lambda: writer.batch_key_gate(TS, "short"),
            lambda: writer.batch_key_gate(TS, ""),
        ):
            with self.assertRaises(PageLedgerError):
                call()


# ── 四、close_batch ───────────────────────────────────────────────────────
class CloseBatch(V2WriteBase):
    def setUp(self) -> None:
        super().setUp()
        anchor = genesis(self.root)
        # 诚实门（W3）：无 cutover 即红（字面判据，不分严格面）。本类只验 close_batch
        # 自身的清单／检查点，故补一张**未收口** cutover 作前置（不预置封条；
        # 该批留作在途＝pending 列名不红）。
        cutover_unclosed(self.root, anchor)

    def test_30_manifest_covers_exactly_batch_pages(self) -> None:
        for i in range(3):
            gate_emit(self.root, f"c{i}", batch="batch:run:b1")
        # 他批页不进本批清单。
        gate_emit(self.root, "other", batch="batch:run:other")
        result = writer.close_batch(root=self.root, batch_id="batch:run:b1",
                                    by="gate", via="v2-write-test", policy=POLICY)
        self.assertIsNotNone(result["manifest"])
        self.assertEqual(result["pages_in_batch"], 3)
        self.assertEqual(result["emitted"], [])
        index = PageIndex(self.root / "index.sqlite")
        try:
            manifest = index.get(result["manifest"])
        finally:
            index.close()
        self.assertEqual(manifest["public"]["page_count"], 3)
        # 本批清单面零红（全账普查会点「other 批缺清单」——那归 cli verify 全画面）。
        store = PageStore(self.root, policy=POLICY)
        pages = list(store.iter_pages())
        problems = verify_manifest(manifest, pages, POLICY)
        self.assertEqual(
            [p for p in problems if "batch:run:b1" in p], [])

    def test_31_empty_batch_no_manifest(self) -> None:
        result = writer.close_batch(root=self.root, batch_id="batch:lease:none",
                                    by="lease", via="v2-write-test", policy=POLICY)
        self.assertIsNone(result["manifest"])
        self.assertEqual(result["pages_in_batch"], 0)
        # 账里无清单页时 verify 对空批不点名（无批即无缺清单）。
        code, _ = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 0)

    def test_32_replay_emits_missing_pages_list_and_callable(self) -> None:
        gate_emit(self.root, "c0", batch="batch:run:b2")  # 只发了 1/3
        drafts = [gate_draft(f"c{i}", batch="batch:run:b2") for i in range(3)]
        result = writer.close_batch(root=self.root, batch_id="batch:run:b2",
                                    by="gate", via="v2-write-test",
                                    replay=drafts, policy=POLICY)
        self.assertEqual(len(result["emitted"]), 2)
        self.assertEqual(result["pages_in_batch"], 3)
        # 可调用形同效。
        gate_emit(self.root, "x0", batch="batch:run:b3")
        result2 = writer.close_batch(
            root=self.root, batch_id="batch:run:b3", by="gate",
            via="v2-write-test",
            replay=lambda: [gate_draft("x0", batch="batch:run:b3"),
                            gate_draft("x1", batch="batch:run:b3")],
            policy=POLICY)
        self.assertEqual(len(result2["emitted"]), 1)

    def test_33_close_rerun_is_idempotent_same_manifest(self) -> None:
        drafts = [gate_draft(f"k{i}", batch="batch:run:b4") for i in range(2)]
        result = writer.close_batch(root=self.root, batch_id="batch:run:b4",
                                    by="gate", via="v2-write-test",
                                    replay=drafts, policy=POLICY)
        again = writer.close_batch(root=self.root, batch_id="batch:run:b4",
                                   by="gate", via="v2-write-test",
                                   replay=drafts, policy=POLICY)
        self.assertEqual(again["manifest"], result["manifest"])
        self.assertEqual(again["emitted"], [])
        # 重跑后 verify 仍绿（恰一份清单）。
        code, _ = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 0)

    def test_34_close_without_ts_replay_rejected(self) -> None:
        draft = gate_draft("nots", batch="batch:run:b5")
        draft.pop("ts")
        with self.assertRaises(PageLedgerError):
            writer.close_batch(root=self.root, batch_id="batch:run:b5",
                               by="gate", via="v2-write-test",
                               replay=[draft], policy=POLICY)

    def test_35_control_batch_rejected(self) -> None:
        with self.assertRaises(PageLedgerError):
            writer.close_batch(root=self.root, batch_id="batch:control",
                               by="moc", via="v2-write-test", policy=POLICY)

    def test_36_foreign_batch_sid_rejected(self) -> None:
        # 同 sid 页已以他批在账：收口拒（批口径分歧 fail-closed）。
        gate_emit(self.root, "dup", batch="batch:shadow:pid")
        draft = gate_draft("dup", batch="batch:run:dup")
        with self.assertRaises(PageLedgerError):
            writer.close_batch(root=self.root, batch_id="batch:run:dup",
                               by="gate", via="v2-write-test",
                               replay=[draft], policy=POLICY)

    def test_37_interleaved_batch_pages_close_ok(self) -> None:
        # 批内页与他批页在时间上交错（批内不自成一条链）也收得拢。
        gate_emit(self.root, "i0", batch="batch:run:il")
        gate_emit(self.root, "mid", batch="batch:run:other-il")
        gate_emit(self.root, "i1", batch="batch:run:il")
        result = writer.close_batch(root=self.root, batch_id="batch:run:il",
                                    by="gate", via="v2-write-test", policy=POLICY)
        self.assertEqual(result["pages_in_batch"], 2)
        # 清单是批内每页后代（parents 汇合）。
        store = PageStore(self.root, policy=POLICY)
        pages = list(store.iter_pages())
        cov = ancestors(pages, result["manifest"])
        batch_ids = {p["page_id"] for p in pages
                     if p.get("batch_id") == "batch:run:il"
                     and p["kind"] != "batch_manifest"}
        self.assertTrue(batch_ids <= cov)

    def test_38_checkpoint_every_batches(self) -> None:
        gate_emit(self.root, "p0", batch="batch:run:cp1")
        writer.close_batch(root=self.root, batch_id="batch:run:cp1",
                           by="gate", via="v2-write-test",
                           checkpoint_every_batches=2, policy=POLICY)
        store = PageStore(self.root, policy=POLICY)
        self.assertEqual(
            sum(1 for p in store.iter_pages() if p["kind"] == "checkpoint"), 0)
        gate_emit(self.root, "p1", batch="batch:run:cp2")
        writer.close_batch(root=self.root, batch_id="batch:run:cp2",
                           by="gate", via="v2-write-test",
                           checkpoint_every_batches=2, policy=POLICY)
        checkpoints = [p for p in store.iter_pages()
                       if p["kind"] == "checkpoint"]
        self.assertEqual(len(checkpoints), 1)
        # 第三份清单（3 % 2 ≠ 0）不再建。
        gate_emit(self.root, "p2", batch="batch:run:cp3")
        writer.close_batch(root=self.root, batch_id="batch:run:cp3",
                           by="gate", via="v2-write-test",
                           checkpoint_every_batches=2, policy=POLICY)
        checkpoints = [p for p in store.iter_pages()
                       if p["kind"] == "checkpoint"]
        self.assertEqual(len(checkpoints), 1)
        # 重跑同批（清单幂等不新增）→ 清单计数仍 3 → 3 % 2 ≠ 0 → 不再建检查点。
        writer.close_batch(root=self.root, batch_id="batch:run:cp2",
                           by="gate", via="v2-write-test",
                           checkpoint_every_batches=2, policy=POLICY)
        checkpoints = [p for p in store.iter_pages()
                       if p["kind"] == "checkpoint"]
        self.assertEqual(len(checkpoints), 1)
        code, _ = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 0)


# ── 五、性能快路径与并发 ──────────────────────────────────────────────────
class FastPathAndConcurrency(V2WriteBase):
    def test_40_fallback_without_index_same_bytes(self) -> None:
        # 有索引路 vs 删索引回扫路：同页同字节（快路径只换慢活，不换账面）。
        root_fast = self.tmp / "fast"
        root_slow = self.tmp / "slow"
        init_root(root_fast)
        init_root(root_slow)
        genesis(root_fast)
        genesis(root_slow)
        ids_fast = []
        for i in range(3):
            page = gate_emit(root_fast, f"f{i}", batch="batch:run:fb")
            ids_fast.append(page["page_id"])
            (root_fast / "index.sqlite").unlink()  # 下一发走回扫
        for i in range(3):
            page = gate_emit(root_slow, f"f{i}", batch="batch:run:fb")
            self.assertEqual(page["page_id"], ids_fast[i])
        store_fast = PageStore(root_fast, policy=POLICY)
        store_slow = PageStore(root_slow, policy=POLICY)
        for i in range(3):
            pid = ids_fast[i]
            self.assertEqual(
                store_fast.read(pid).get("page_id"), store_slow.read(pid).get("page_id"))
        # 两账页集逐字节一致。
        fast_pages = [store_fast.read(pid) for pid in ids_fast]
        slow_pages = [store_slow.read(pid) for pid in ids_fast]
        self.assertEqual(fast_pages, slow_pages)

    def test_41_out_of_band_page_triggers_fallback(self) -> None:
        genesis(self.root)
        gate_emit(self.root, "o0", batch="batch:run:ob")
        # 盘外补一张页（不经 emit→索引不更新）→ 数不符 → 回退全扫认它为头。
        stray = gate_emit(self.root, "o1", batch="batch:run:ob")
        (self.root / "index.sqlite").unlink()
        PageIndex(self.root / "index.sqlite").close()  # 空索引（0 页）
        page = gate_emit(self.root, "o2", batch="batch:run:ob")
        self.assertEqual(page["parents"], [stray["page_id"]])
        code, _ = run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0)

    def test_42_explicit_parents_validated_without_scan(self) -> None:
        genesis(self.root)
        base = gate_emit(self.root, "e0", batch="batch:run:ep")
        page = gate_emit(self.root, "e1", batch="batch:run:ep",
                         parents=[base["page_id"]])
        self.assertEqual(page["parents"], [base["page_id"]])
        with self.assertRaises(PageLedgerError):
            gate_emit(self.root, "e2", batch="batch:run:ep",
                      parents=["pg:" + "d" * 64])

    def test_43_two_process_concurrent_emit_no_fork(self) -> None:
        workers = 4
        per_worker = 25
        worker_src = (
            "import sys, time;sys.path.insert(0, %r);\n"
            "from pathlib import Path\n"
            "from page_ledger import writer\n"
            "from page_ledger.init import init_root\n"
            "from page_ledger.policy import load_policy\n"
            "from page_ledger.store import PageStore\n"
            "root = Path(sys.argv[1]); tag = sys.argv[2]; n = int(sys.argv[3])\n"
            "init_root(root)\n"
            "POLICY = load_policy()\n"
            "TS = '2026-12-03T00:00:00Z'\n"
            "ar = 'ar:' + 'a'*64\n"
            "try:  # 各 worker 都试建 genesis；同字节幂等，谁先落都一样\n"
            "    writer.emit(root=root, kind='genesis', entity_key=ar,\n"
            "        semantic_key={'archive_root': ar},\n"
            "        decision={'archive_root': ar, 'archive_page_count': 0},\n"
            "        payload={'archive_root': ar, 'archive_page_count': 0,\n"
            "                 'ledger_version': 'page-v1', 'created_at': TS},\n"
            "        parents=[], by='moc', via='v2-concurrent',\n"
            "        batch_id='batch:control', ts=TS, policy=POLICY)\n"
            "except Exception:\n"
            "    pass  # genesis 已在账（带父重验即拒）——等它落地再开写\n"
            "for _ in range(300):  # 等 genesis 在盘（30s 上限），免空账拒 gate\n"
            "    if list(PageStore(root, policy=POLICY).iter_pages()):\n"
            "        break\n"
            "    time.sleep(0.1)\n"
            "for i in range(n):\n"
            "    c = f'{tag}-{i}'\n"
            "    writer.emit(root=root, kind='gate_run', entity_key=c,\n"
            "        semantic_key={'commit': c, 'gates_sha': 'gs-' + c},\n"
            "        decision={'dirty': False, 'gates': ['unit:ok']},\n"
            "        payload={'commit': c, 'dirty': False, 'gates': ['unit:ok'],\n"
            "                 'gates_sha': 'gs-' + c},\n"
            "        by='gate', via='v2-concurrent', batch_id='batch:shadow:' + tag,\n"
            "        ts=TS, policy=POLICY)\n"
            "print('DONE', tag)\n"
        ) % str(PY_DIR)
        env = dict(os.environ)
        procs = []
        for w in range(workers):
            procs.append(subprocess.Popen(
                [sys.executable, "-c", worker_src, str(self.root), f"w{w}",
                 str(per_worker)],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
        for proc in procs:
            out, _ = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, f"worker 红：{out[-800:]}")
            self.assertIn("DONE", out)
        # 全账无分叉：页数恰 1＋workers×per_worker；verify-pages 绿；单头。
        store = PageStore(self.root, policy=POLICY)
        pages = list(store.iter_pages())
        self.assertEqual(len(pages), 1 + workers * per_worker)
        self.assertEqual(len(heads(pages)), 1)
        code, _ = run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0)

    def test_44_emit_many_chains_and_single_txn(self) -> None:
        genesis(self.root)
        drafts = [gate_draft(f"m{i}", batch="batch:run:many") for i in range(5)]
        pages = writer.emit_many(root=self.root, drafts=drafts, policy=POLICY)
        self.assertEqual(len(pages), 5)
        for prev, cur in zip(pages, pages[1:]):
            self.assertEqual(cur["parents"], [prev["page_id"]])
        code, _ = run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0)
        self.assertEqual(writer.emit_many(root=self.root, drafts=[], policy=POLICY), [])
        # 陌生键拒。
        bad = gate_draft("mbad", batch="batch:run:many")
        bad["mystery"] = 1
        with self.assertRaises(PageLedgerError):
            writer.emit_many(root=self.root, drafts=[bad], policy=POLICY)


# ── 六、10k 页基准 ────────────────────────────────────────────────────────
class Benchmark10k(V2WriteBase):
    def test_90_benchmark_10k(self) -> None:
        n = int(os.environ.get("SIH_V2A_BENCH_N", "10000"))
        genesis(self.root)
        batch = "batch:run:bench"
        # 预热 200 张（索引与页数对表稳定后再计量）。
        warm = min(200, max(1, n // 10))
        for i in range(warm):
            gate_emit(self.root, f"warm-{i}", batch=batch)
        started = time.perf_counter()
        total_ms = 0.0
        slowest_ms = 0.0
        measured = 0
        for i in range(warm, n):
            t0 = time.perf_counter()
            gate_emit(self.root, f"b-{i}", batch=batch)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            total_ms += dt_ms
            slowest_ms = max(slowest_ms, dt_ms)
            measured += 1
        elapsed_s = time.perf_counter() - started
        avg_ms = total_ms / max(1, measured)
        print(f"\n[bench] n={n} 平均单发={avg_ms:.2f}ms 最慢={slowest_ms:.2f}ms "
              f"连写总耗时={elapsed_s:.1f}s")
        self.assertLess(avg_ms, 10.0, f"平均单发 {avg_ms:.2f}ms 超 10ms 预算")
        self.assertLess(elapsed_s, 120.0, f"连写 {n} 页耗时 {elapsed_s:.1f}s 超 2min")
        # 收口：10k 批恰一份清单，verify-pages 全绿。
        result = writer.close_batch(root=self.root, batch_id=batch,
                                    by="gate", via="v2-bench", policy=POLICY)
        self.assertIsNotNone(result["manifest"])
        self.assertEqual(result["pages_in_batch"], n)
        code, detail = run_cli(["verify-pages", "--root", str(self.root)])
        self.assertEqual(code, 0)
        # 100→1 后每批收口多一张合并检查点（原 100 时第 1～99 批不贴，故原为 n+2）。
        self.assertEqual(detail["detail"]["pages"], n + 3)


if __name__ == "__main__":
    unittest.main()
