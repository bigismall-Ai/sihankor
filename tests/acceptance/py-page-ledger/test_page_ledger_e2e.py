#!/usr/bin/env python3
"""活页账 v1 端到端考题面（test_page_ledger_e2e）——F 席集成验收口径。

四型（spec-page-ledger-v1.md §11／§12／§13 的 F 行；v2 §2 脱敏面并入）：
  一、全链绿：旧库迁移 genesis → gate／lease／taskbook → work_dispatch／work_result
      → 批清单 → 检查点 → verify／reconcile ／ work-status／export-ext 全绿；
      v2 脱敏后页面零承诺、导出物零原文（worktree/spec_path/note 留原系统）；
  二、两库离线并集：同点（同 semantic_id）异决定 ⇒ 冲突必红；conflict_resolved
      汇合（裁决页为双方后代）⇒ 冲突解；合并清单＋合并检查点 ⇒ verify 全绿；
  三、writer 失败关闭负例：空账非 genesis 拒、敏感无抽屉拒（休眠机制用本地政策件
      夹具续考——仓内政策件 v2 起九 kind 敏感面恒空）、多头自动父拒、
      batch:control 误用拒、多头显式 parents 合并可行；
  四、红面接线：删检查点页后 verify --require-checkpoint 红（未覆盖）、
      reconcile 红（索引多页）；verify 不带旗仍绿（清单面完好）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

坏料全住 tempfile——不写 ~/.sih、不碰生产 ledger.sqlite、不动旧账文件。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11–§13（F 席）→ 本件。
"""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import hashlib
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


import ledgerdb  # noqa: E402
# 待开口：ledgerdb 的函数级读面（load_policy／connect／init_db／append_event／
# count_events／iter_events／verify_chain）无命令口——CLI 注册表「ledgerdb」行
# 只有 init／import／verify 三口（且账路只认本仓默认库）；待设备开口
# 「可指定账路的读写命令口」。
from page_ledger import cli, conflict, dag, writer  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.checkpoint import (  # noqa: E402
    build_checkpoint,
    uncovered,
    verify_monotonic,
)
from page_ledger.drawer import Drawer, verify_commitment  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.index import PageIndex  # noqa: E402
from page_ledger.manifest import build_manifest  # noqa: E402
from page_ledger.migrate import migrate as migrate_old_ledger  # noqa: E402
from page_ledger.writer import close_batch  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
from page_ledger.work import work_key as compute_work_key  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))

POLICY = load_policy()
# 测试时钟：以当前 UTC 为基准并留 10 分钟余量，页时间全部落在过去，
# 避免固定夹具日期随真实时间推移触发 48h pending 过期规则。
TEST_NOW = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=10)


def fixture_ts(offset_seconds: int = 0) -> str:
    return (TEST_NOW + timedelta(seconds=offset_seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


TS = fixture_ts()
BATCH = "batch:e2e-1"
KEY = bytes.fromhex("ab" * 32)


def run_cli(argv: list[str]) -> tuple[int, dict]:
    """跑 cli.main(argv)，捕获输出，返回（退出码, 末行 JSON）。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


def write_page(root: Path, page: dict) -> Path:
    """测试用落页小件（store.write＋index.upsert，与 writer.emit 同序）。"""
    store = PageStore(root, policy=POLICY)
    path = store.write(page)
    index = PageIndex(root / "index.sqlite")
    try:
        index.upsert(page, str(path))
    finally:
        index.close()
    return path


def emit_cutover(root: Path, genesis_page: dict, *,
                 parents=None, ts: str = TS,
                 name: str = "epoch-e2e.ndjson",
                 close: bool = True) -> dict:
    """诚实门（W3）前置：落一张 cutover 冻结水位线页＋在盘档案（显式 opt-in 才摊平）。

    与 migrate.freeze 同形：档案内容寻址、水位三流齐、refs 记 `page:<genesis>`。
    close=True 时立即收口（清单＋检查点，让该页被覆盖）；close=False 只发页。
    """
    directory = root.parent / "archive"
    directory.mkdir(parents=True, exist_ok=True)
    archive_path = directory / name
    body = b'{"stream":"gate","seq":1}\n'
    archive_path.write_bytes(body)
    archive_root = "ar:" + hashlib.sha256(body).hexdigest()
    rows = len(body.splitlines())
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
        parents=(parents if parents is not None
                 else dag.heads(list(PageStore(root, policy=POLICY).iter_pages()))),
        refs=refs, by="moc", via="page_ledger e2e",
        batch_id=batch_id, ts=ts, policy=POLICY,
    )
    if close:
        close_batch(root=root, batch_id=batch_id, by="moc",
                    via="page_ledger e2e", ts=ts, policy=POLICY)
    return {"cutover": page, "archive": archive_path, "archive_root": archive_root}


class E2eBase(unittest.TestCase):
    """共用夹具：一个临时根＋一只临时抽屉（钥与根都显式给，不碰家目录）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-e2e-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.drawer = Drawer(self.tmp / "drawer", KEY)

    # ── 页发射小件（真政策件，build_page 全量校验过才落盘） ────────────────
    def genesis(self, root: Path, tag: str = "a", *, ts: str = TS) -> dict:
        ar = "ar:" + tag * 64
        return writer.emit(
            root=root, kind="genesis", entity_key=ar,
            semantic_key={"archive_root": ar},
            decision={"archive_root": ar, "archive_page_count": 0},
            payload={"archive_root": ar, "archive_page_count": 0,
                     "ledger_version": "page-v1", "created_at": ts},
            parents=[], refs=[f"archive:{ar}"], by="moc",
            via="page_ledger migrate", batch_id="batch:control", ts=ts,
            policy=POLICY,
        )

    def gate(self, root: Path, commit: str, *, gates=("unit:ok",),
             dirty: bool = False, batch: str = BATCH, ts: str = TS,
             parents=None) -> dict:
        payload = {"commit": commit, "dirty": dirty, "gates": list(gates),
                   "gates_sha": f"gs-{commit}"}
        return writer.emit(
            root=root, kind="gate_run", entity_key=commit,
            semantic_key={"commit": commit, "gates_sha": f"gs-{commit}"},
            decision={"dirty": dirty, "gates": list(gates)},
            payload=payload,
            refs=(f"commit:{commit}", f"gates_sha:gs-{commit}"),
            by="gate", via="gates.py", batch_id=batch, ts=ts, parents=parents,
            policy=POLICY,
        )

    def lease(self, root: Path, lease_id: str, *, event: str = "sealed",
              ts: str = TS) -> dict:
        # v2 脱敏（spec-page-ledger-v2 §2）：payload 恰公开六键；worktree/sealed_at
        # 归本机工作台 ops、note 原文留租约账——页与考题都不再有它们的位。
        payload = {"lease_id": lease_id, "event": event, "branch": "law/e2e",
                   "base_commit": "0" * 40, "holder": "ZCode", "run_id": "run-e2e"}
        return writer.emit(
            root=root, kind="lease_event", entity_key=lease_id,
            semantic_key={"lease_id": lease_id, "event": event},
            decision={"lease_id": lease_id, "event": event, "branch": "law/e2e",
                      "base_commit": "0" * 40},
            payload=payload, refs=(f"lease:{lease_id}",),
            by="lease", via="lease.py", batch_id=BATCH, ts=ts,
            policy=POLICY,
        )

    def taskbook(self, root: Path, run_id: str, *, event: str = "dispatched",
                 ts: str = TS) -> dict:
        payload = {"run_id": run_id, "event": event, "branch": "law/e2e",
                   "spec_sha256": "f" * 64, "backend": "local", "seat": "G"}
        return writer.emit(
            root=root, kind="taskbook_run", entity_key=run_id,
            semantic_key={"run_id": run_id, "event": event},
            decision={"run_id": run_id, "event": event},
            payload=payload, refs=(f"run:{run_id}", f"spec:{'f' * 64}"),
            by="taskbook", via="taskbook.py", batch_id=BATCH, ts=ts,
            policy=POLICY,
        )

    def work_pages(self, root: Path, *, ts1: str, ts2: str) -> tuple[dict, dict]:
        wk = compute_work_key("intent-e2e", "把台账修好", "跑门禁")
        dispatch = writer.emit(
            root=root, kind="work_dispatch", entity_key=wk,
            semantic_key={"work_key": wk},
            decision={"work_key": wk, "lease_id": "run-e2e", "fence": "f-1",
                      "status": "active"},
            payload={"work_key": wk, "intent_id": "intent-e2e",
                     "lease_id": "run-e2e", "fence": "f-1", "status": "active"},
            refs=(f"lease:run-e2e", f"work:{wk}"),
            by="queue", via="e2e.py", batch_id=BATCH, ts=ts1,
            policy=POLICY,
        )
        result = writer.emit(
            root=root, kind="work_result", entity_key=wk,
            semantic_key={"work_key": wk},
            decision={"work_key": wk, "outcome": "ok", "result_ref": "dr:" + "e" * 64},
            payload={"work_key": wk, "outcome": "ok", "result_ref": "dr:" + "e" * 64,
                     "commit": "c-e2e"},
            refs=(f"work:{wk}", "commit:c-e2e"),
            by="worker", via="e2e.py", batch_id=BATCH, ts=ts2,
            policy=POLICY,
        )
        return dispatch, result


class FullFlow(E2eBase):
    """型一：genesis → 业务页 → 清单 → 检查点 → 判定/折叠/导出全绿。"""

    def test_10_full_flow_green(self) -> None:
        root = self.tmp / "ledger"
        # ① 旧库三流 → 迁移出 genesis（旧库本身另在 migrate 考题面细验）。
        old_db = self.tmp / "old.sqlite"
        conn = ledgerdb.connect(old_db, ledgerdb.load_policy())
        ledgerdb.init_db(conn)
        ledgerdb.append_event(conn, "gate", "gate_run", "c0",
                              {"ts": TS, "commit": "c0", "dirty": False,
                               "gates": {"自检": "ok"}, "gates_sha": "gs0"}, ts=TS)
        conn.close()
        result = migrate_old_ledger(db_path=old_db, root=root,
                                    archive_path=self.tmp / "archive.ndjson")
        genesis = result["genesis"]
        self.assertEqual(genesis["kind"], "genesis")
        # ①b 诚实门（W3）：无 cutover 即红——先落冻结水位线页（不 close，避免预置封条；
        #    该批留作在途，末张检查点会一并覆盖它）。
        anchor = emit_cutover(root, genesis, parents=[genesis["page_id"]],
                              close=False, ts=fixture_ts(30))

        # ② 业务页五张（gate／lease／taskbook／work_dispatch／work_result），
        #    parents=None 自动链到唯一头（cutover 页）；v2 脱敏后页面零承诺
        #    （原文留原系统）。
        gate_page = self.gate(root, "c-e2e", ts=fixture_ts(60))
        self.assertEqual(gate_page["parents"], [anchor["cutover"]["page_id"]])
        lease_page = self.lease(root, "ls-e2e", ts=fixture_ts(120))
        self.assertEqual(lease_page["parents"], [gate_page["page_id"]])
        taskbook_page = self.taskbook(root, "run-e2e", ts=fixture_ts(180))
        dispatch, result_page = self.work_pages(
            root, ts1=fixture_ts(240), ts2=fixture_ts(300))
        self.assertEqual(dispatch["parents"], [taskbook_page["page_id"]])
        self.assertEqual(result_page["parents"], [dispatch["page_id"]])
        for page in (gate_page, lease_page, taskbook_page, dispatch, result_page):
            self.assertNotIn("commitment", page,
                             f"v2 live 页零承诺（{page['kind']}）")
            self.assertNotIn("content_ref", page)

        # ③ 批清单（覆盖批内恰五页）＋ CLI 检查点。
        store = PageStore(root, policy=POLICY)
        pages = list(store.iter_pages())
        batch_pages = [p for p in pages if p.get("batch_id") == BATCH]
        self.assertEqual(len(batch_pages), 5)
        manifest = build_manifest(
            batch_id=BATCH, pages_in_batch=batch_pages,
            parents=[dag.heads(pages)[0]], by="integrator",
            via="page_ledger e2e", ts=fixture_ts(360), policy=POLICY)
        write_page(root, manifest)

        code, detail = run_cli(["checkpoint", "--root", str(root),
                                "--by", "integrator", "--via", "page_ledger-e2e"])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["status"], "ok")

        # ④ verify／reconcile 全绿（含 require-checkpoint）。
        for argv in (["verify", "--root", str(root), "--require-checkpoint"],
                     ["reconcile", "--root", str(root), "--require-checkpoint"]):
            code, detail = run_cli(argv)
            self.assertEqual(code, 0, (argv, detail))
            self.assertEqual(detail["detail"]["problems"], [])

        # ⑤ work-status 折叠＝done；export-ext 出 pages.jsonl（九页：genesis＋cutover
        #    ＋五业务页＋清单＋检查点）。
        wk = compute_work_key("intent-e2e", "把台账修好", "跑门禁")
        code, detail = run_cli(["work-status", "--root", str(root), "--key", wk])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["status"], "done")
        out_dir = self.tmp / "export"
        code, detail = run_cli(["export-ext", "--root", str(root), "--out", str(out_dir)])
        self.assertEqual(code, 0, detail)
        lines = (out_dir / "pages.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 9)
        exported_ids = sorted(json.loads(line)["page_id"] for line in lines)
        on_disk_ids = sorted(p["page_id"] for p in store.iter_pages())
        self.assertEqual(exported_ids, on_disk_ids)

        # ⑥ 脱敏面复查（v2 §2）：整本导出物不含操作字段与原文——worktree/spec_path/
        #    output_file/note 留在原系统（本机工作台/旧账/任务书），页与导出只有公开面＋refs。
        exported_text = (out_dir / "pages.jsonl").read_text(encoding="utf-8")
        for banned in ("wt-e2e", "spec-e2e", "out-e2e", "租约", "派工"):
            self.assertNotIn(banned, exported_text)


class TwoLedgerUnion(E2eBase):
    """型二：两库离线并集 → 冲突 → 裁决 → 合并清单＋合并检查点。"""

    def _side(self, name: str, tag: str, gates_value: tuple[str, ...]) -> tuple[Path, dict, dict]:
        root = self.tmp / f"side-{name}"
        genesis = self.genesis(root, tag=tag)
        # 诚实门（W3）：先落 cutover 冻结水位线页（不 close；合并检查点会覆盖两侧）。
        emit_cutover(root, genesis, parents=[genesis["page_id"]], close=False,
                     name=f"epoch-side-{name}.ndjson",
                     ts=fixture_ts(30))
        gate_page = self.gate(root, "c-shared", gates=gates_value,
                              batch=f"batch:side-{name}")
        store = PageStore(root, policy=POLICY)
        pages = list(store.iter_pages())
        manifest = build_manifest(
            batch_id=f"batch:side-{name}", pages_in_batch=[gate_page],
            parents=[gate_page["page_id"]], by="integrator",
            via="page_ledger e2e", ts=fixture_ts(60), policy=POLICY)
        write_page(root, manifest)
        pages = list(store.iter_pages())
        checkpoint = build_checkpoint(
            pages=pages, heads=dag.heads(pages), by="integrator",
            via="page_ledger e2e", ts=fixture_ts(120), policy=POLICY)
        write_page(root, checkpoint)
        return root, gate_page, list(PageStore(root, policy=POLICY).iter_pages())

    def test_20_union_conflict_resolution_merge_checkpoint(self) -> None:
        root_a, gate_a, pages_a = self._side("a", "1", ("unit:ok",))
        root_b, gate_b, pages_b = self._side("b", "2", ("unit:reject",))
        self.assertEqual(gate_a["semantic_id"], gate_b["semantic_id"],
                         "同点：同 commit 同 gates_sha（观察类 sid 不含结果）")
        self.assertNotEqual(gate_a["decision_hash"], gate_b["decision_hash"])

        union = dag.union(pages_a, pages_b)
        entries = conflict.conflicts(union, POLICY)
        self.assertTrue(entries, "同 sid 并发异决定必红")
        self.assertEqual(entries[0]["pages"], sorted([gate_a["page_id"],
                                                      gate_b["page_id"]]))
        reds = conflict.unresolved(union, POLICY)
        self.assertTrue(any("未裁冲突" in red for red in reds), reds)

        # 裁决页：parents＝两侧检查点（汇合点），resolves 覆盖冲突双方。
        cp_a = next(p for p in pages_a if p["kind"] == "checkpoint")
        cp_b = next(p for p in pages_b if p["kind"] == "checkpoint")
        resolution = conflict.build_resolution(
            conflict_key=entries[0]["key"],
            resolved_pages=[gate_a["page_id"], gate_b["page_id"]],
            chosen=gate_a["page_id"], by="moc", via="page_ledger e2e",
            ts=fixture_ts(180), batch_id="batch:merge",
            parents=[cp_a["page_id"], cp_b["page_id"]], policy=POLICY)
        self.assertEqual(conflict.unresolved(union + [resolution], POLICY), [])

        # 合并批清单＋合并检查点（多父盖住两侧后归一头）。
        manifest_merge = build_manifest(
            batch_id="batch:merge", pages_in_batch=[resolution],
            parents=[resolution["page_id"]], by="integrator",
            via="page_ledger e2e", ts=fixture_ts(240), policy=POLICY)
        staged = union + [resolution, manifest_merge]
        self.assertTrue(verify_monotonic(staged, POLICY),
                        "合并检查点之前仍是分叉检查点（红）")
        merge_cp = build_checkpoint(pages=staged, heads=dag.heads(staged),
                                    by="integrator", via="page_ledger e2e",
                                    ts=fixture_ts(300), policy=POLICY)
        final = staged + [merge_cp]
        self.assertEqual(verify_monotonic(final, POLICY), [])
        self.assertEqual(uncovered(final, POLICY), [])
        self.assertEqual(dag.validate(final), [])

        root_m = self.tmp / "merged"
        # union 按 page_id 字典序返回，不等于父先子后的落盘序；store.write 现在
        # 要求父页先在位，因此这里显式按拓扑序写，避免把合法并集误落成悬空父图。
        pending = list(final)
        written: set[str] = set()
        while pending:
            for index, page in enumerate(pending):
                if all(parent in written for parent in page["parents"]):
                    write_page(root_m, page)
                    written.add(page["page_id"])
                    pending.pop(index)
                    break
            else:
                self.fail("合并页图不是可按父先子后写入的 DAG")
        code, detail = run_cli(["verify", "--root", str(root_m),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["reconcile", "--root", str(root_m)])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["index"]["state"], "ok")


class WriterFailClosed(E2eBase):
    """型三：writer 失败关闭负例。"""

    def test_30_empty_ledger_rejects_non_genesis(self) -> None:
        root = self.tmp / "ledger"
        with self.assertRaises(PageLedgerError) as caught:
            self.gate(root, "c1")
        self.assertIn("空账只允许 genesis", str(caught.exception))

    def test_31_sensitive_without_drawer_rejected(self) -> None:
        """v2 脱敏后仓内政策件已无敏感字段（九 kind 敏感面恒空）——writer 的抽屉
        义务转为「政策件声明了 sensitive_fields 才触发」的休眠机制，用本地政策件
        夹具续考（未来某 kind 重新声明敏感字段时，缺抽屉仍必须 fail-closed）。"""
        import copy
        root = self.tmp / "ledger"
        anchor = self.genesis(root)
        legacy_policy = copy.deepcopy(POLICY)
        kinds = legacy_policy["page"]["kinds"]
        kinds["lease_event"]["sensitive_fields"] = ["note"]
        payload = {"lease_id": "ls-x", "event": "sealed", "branch": "b",
                   "base_commit": "0" * 40, "holder": "ZCode", "run_id": "r",
                   "note": "n"}
        with self.assertRaises(PageLedgerError) as caught:
            writer.emit(
                root=root, kind="lease_event", entity_key="ls-x",
                semantic_key={"lease_id": "ls-x", "event": "sealed"},
                decision={"lease_id": "ls-x", "event": "sealed", "branch": "b",
                          "base_commit": "0" * 40},
                payload=payload, by="lease", via="lease.py", batch_id=BATCH,
                policy=legacy_policy)  # 敏感非空而未给 drawer
        self.assertIn("drawer", str(caught.exception))
        remaining = len(list(PageStore(root, policy=POLICY).iter_pages()))
        self.assertEqual(remaining, 1, "拒写不落盘（账上仍只有 genesis）")
        # 对照：同一夹具给了抽屉 ⇒ 承诺照落（机制在，只是 v2 仓内面不再用它）。
        page = writer.emit(
            root=root, kind="lease_event", entity_key="ls-x",
            semantic_key={"lease_id": "ls-x", "event": "sealed"},
            decision={"lease_id": "ls-x", "event": "sealed", "branch": "b",
                      "base_commit": "0" * 40},
            payload=payload, refs=("lease:ls-x",), by="lease", via="lease.py",
            batch_id=BATCH, ts=TS, drawer=self.drawer, policy=legacy_policy,
            parents=[anchor["page_id"]])
        self.assertIn("commitment", page)
        self.assertIn("content_ref", page)

    def test_32_multi_head_auto_parent_rejected_and_explicit_parents_merges(self) -> None:
        root = self.tmp / "ledger"
        genesis = self.genesis(root)
        left = self.gate(root, "c-left", parents=[genesis["page_id"]])
        right = self.gate(root, "c-right", parents=[genesis["page_id"]])
        with self.assertRaises(PageLedgerError) as caught:
            self.gate(root, "c-third")
        self.assertIn("多头", str(caught.exception))
        merged = self.gate(root, "c-merged",
                           parents=[left["page_id"], right["page_id"]])
        self.assertEqual(sorted(merged["parents"]),
                         sorted([left["page_id"], right["page_id"]]))

    def test_33_control_batch_misuse_rejected(self) -> None:
        root = self.tmp / "ledger"
        genesis = self.genesis(root)
        with self.assertRaises(PageLedgerError):
            self.gate(root, "c-ctl", batch="batch:control",
                      parents=[genesis["page_id"]])


class VerifyRedWiring(E2eBase):
    """型四：删检查点页后 require-checkpoint／reconcile 的红面接线。"""

    def test_40_uncovered_and_index_stale_red(self) -> None:
        root = self.tmp / "ledger"
        genesis = self.genesis(root)
        # 诚实门（W3）：先落并收口 cutover（基线绿的前提；本考验证的是删检查点后的红面）。
        emit_cutover(root, genesis, parents=[genesis["page_id"]],
                     ts=fixture_ts(30))
        gate_page = self.gate(root, "c-red")
        manifest = build_manifest(
            batch_id=BATCH, pages_in_batch=[gate_page],
            parents=[gate_page["page_id"]], by="integrator",
            via="page_ledger e2e", ts=fixture_ts(60), policy=POLICY)
        write_page(root, manifest)
        code, detail = run_cli(["checkpoint", "--root", str(root),
                                "--by", "integrator", "--via", "page_ledger-e2e"])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["verify", "--root", str(root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)

        # 删掉检查点页文件：verify（不带旗）仍绿（清单面完好），
        # require-checkpoint 红（非控制页失去覆盖），reconcile 红（索引多页）。
        pages = list(PageStore(root, policy=POLICY).iter_pages())
        # 删最后一张业务检查点，保留 cutover 自己的封条；否则会先制造「检查点祖先被删」
        # 的红，遮蔽本用例要钉的「业务页失去覆盖／索引多页」两条红面。
        cp = max((p for p in pages if p["kind"] == "checkpoint"),
                 key=lambda p: p["ts"])
        store = PageStore(root, policy=POLICY)
        cp_file = store.path_for(cp["page_id"])
        cp_file.unlink()
        code, detail = run_cli(["verify", "--root", str(root)])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(["verify", "--root", str(root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("未被检查点覆盖" in p
                            for p in detail["detail"]["problems"]))
        code, detail = run_cli(["reconcile", "--root", str(root)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("索引" in p for p in detail["detail"]["problems"]))


if __name__ == "__main__":
    unittest.main()
