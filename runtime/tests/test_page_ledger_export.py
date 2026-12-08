#!/usr/bin/env python3
"""活页账外部导出考题（test_page_ledger_export）——整页体外发、可验真与拒导扫描（spec §10／§13）。

七型（D 席验收口径）：
  一、整页体：每行＝合规页全文（v/kind/entity_key/semantic_id/decision_hash/public/refs/
      parents/by/via/ts/origin/batch_id/page_id 及可选 commitment/边/on_behalf_of），
      不写抽屉明文；
  二、可验真：读导出行→重算 page_id 与 semantic_id 必须一致；用行上 commitment 对
      drawer.disclose 的 payload＋salt_hex 复算承诺必须通过；
  三、每行一条 canonical_json＋换行，按 page_id 排序，重导同字节（确定性）；
  四、逐条扫描红：秘密（sk-/password/secret/PEM）、绝对路径（/Users/、/home/）、
      抽屉痕迹（.sih）、字典键命中——任一命中即整批拒导，且一条不写、旧导出物不动；
  五、源页不合规红：页体篡改（dh 不符）／未知 kind／非对象／page_id 重复；
  六、不读抽屉：导出不要求抽屉钥，SIH_DRAWER_ROOT 指向不存在处也照常导出；
  七、空集合导出空文件、嵌套导出目录自建、返回路径恰为 <out>/pages.jsonl。

v2 增量（spec-page-ledger-v2 §7，C 席）：export_ext 同写 policy-snapshot.json
  （[page] 段去敏感/抽屉配置）——快照面四型见 ExportSnapshotTest；验真面在
  tests.test_page_ledger_extverify。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_export
全部落 tempfile 临时根；不碰 ~/.sih、不碰生产库。
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger.canon import canonical_json, tagged_hash  # noqa: E402
from page_ledger.drawer import Drawer, verify_commitment  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.export import export_ext, policy_snapshot  # noqa: E402
from page_ledger.page import build_page, compute_page_id, validate_page  # noqa: E402
from page_ledger.policy import load_policy, semantic_fields  # noqa: E402
from page_ledger.public import scan_export  # noqa: E402

POLICY = load_policy()
PARENT = "pg:" + "0" * 64
PG_EDGE = "pg:" + "1" * 64


def gate_page(*, commit="abc", gates=None, refs=None, **overrides) -> dict:
    """造一张合法 gate_run 页（observation：语义字段不含结果）。"""
    kwargs = dict(
        kind="gate_run",
        entity_key=f"commit:{commit}",
        semantic_key={"commit": commit, "gates_sha": "gsha-1"},
        decision={"dirty": False, "gates": gates if gates is not None else {"suite": "ok"}},
        public={
            "commit": commit,
            "dirty": False,
            "gates": gates if gates is not None else {"suite": "ok"},
            "gates_sha": "gsha-1",
        },
        commitment=None,
        content_ref=None,
        refs=refs if refs is not None else ("commit:" + commit, "gates_sha:gsha-1"),
        parents=(PARENT,),
        by="gate",
        via="gates.py",
        batch_id="batch:b1",
        policy=POLICY,
    )
    kwargs.update(overrides)
    return build_page(**kwargs)


def lease_page(**overrides) -> dict:
    """造一张合法 lease_event 页（decision：语义字段只含 lease_id/event）。"""
    kwargs = dict(
        kind="lease_event",
        entity_key="lease:L1",
        semantic_key={"lease_id": "L1", "event": "returned"},
        decision={
            "lease_id": "L1", "event": "returned",
            "branch": "main", "base_commit": "abc",
        },
        public={
            "lease_id": "L1", "event": "returned", "branch": "main",
            "base_commit": "abc", "holder": "ZCode", "run_id": "run:1",
        },
        commitment=None,
        content_ref=None,
        refs=("lease:L1",),
        parents=(PARENT,),
        by="lease",
        via="lease.py",
        batch_id="batch:b1",
        policy=POLICY,
    )
    kwargs.update(overrides)
    return build_page(**kwargs)


class ExportProjectionTest(unittest.TestCase):
    """一、二、三、七：整页体、可验真、确定性、空集合与路径。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="pl-export-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_whole_page_body_and_jsonl(self):
        gate = gate_page()
        lease = lease_page()
        out = self.tmp / "out"
        path = export_ext([gate, lease], out, POLICY)
        self.assertEqual(path, out / "pages.jsonl")
        self.assertTrue(path.exists())
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        records = [json.loads(line) for line in lines]
        self.assertEqual([r["page_id"] for r in records],
                         sorted([gate["page_id"], lease["page_id"]]))
        for line, record in zip(lines, records):
            self.assertEqual(canonical_json(record), line)
        gate_rec = next(r for r in records if r["page_id"] == gate["page_id"])
        lease_rec = next(r for r in records if r["page_id"] == lease["page_id"])
        # 整页体：导出行与页逐字段相等（不缺也不多）。
        self.assertEqual(gate_rec, gate)
        self.assertEqual(lease_rec, lease)
        for key in ("v", "kind", "entity_key", "semantic_id", "decision_hash",
                    "public", "refs", "parents", "by", "via", "ts", "origin",
                    "batch_id", "page_id"):
            self.assertIn(key, gate_rec)

    def test_export_line_recomputes_page_id_and_semantic_id(self):
        path = export_ext([gate_page(), lease_page()], self.tmp / "ids", POLICY)
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            self.assertEqual(validate_page(record, POLICY), [])
            body = {key: value for key, value in record.items() if key != "page_id"}
            self.assertEqual(compute_page_id(body), record["page_id"])
            semantic = {
                field: record["public"][field]
                for field in semantic_fields(POLICY, record["kind"])
            }
            recomputed = tagged_hash(
                "sid",
                {"kind": record["kind"], "entity_key": record["entity_key"],
                 **semantic},
            )
            self.assertEqual(recomputed, record["semantic_id"])

    def test_export_line_commitment_verifies_against_disclosure(self):
        """导出行带 commitment/content_ref；用抽屉披露的 payload＋salt 可复算承诺。"""
        drawer = Drawer(self.tmp / "drawer", bytes(range(32)))
        sensitive = {
            "worktree": "/Users/moc/private/worktree",
            "note": "password=hunter2",
        }
        cm, dr = drawer.put(sensitive)
        page = lease_page(commitment=cm, content_ref=dr)
        path = export_ext([page], self.tmp / "disclose", POLICY)
        text = path.read_text(encoding="utf-8")
        record = json.loads(text.strip())
        self.assertEqual(record["commitment"], cm)
        self.assertEqual(record["content_ref"], dr)
        self.assertEqual(record["commitment"][3:], record["content_ref"][3:])
        disclosed = drawer.disclose(record["content_ref"])
        self.assertEqual(disclosed["payload"], sensitive)
        self.assertTrue(verify_commitment(
            record["commitment"], disclosed["payload"], disclosed["salt_hex"]))
        # 抽屉明文（绝对路径／口令）不在导出文件里。
        for secret in ("/Users/moc/private/worktree", "hunter2"):
            self.assertNotIn(secret, text)

    def test_edges_are_exported(self):
        page = lease_page(
            derived_from=PG_EDGE,
            attests=[PG_EDGE],
            supersedes=PG_EDGE,
            resolves=[PG_EDGE],
            rerun_of=PG_EDGE,
        )
        path = export_ext([page], self.tmp / "edges", POLICY)
        record = json.loads(path.read_text(encoding="utf-8").strip())
        self.assertEqual(record, page)
        for key in ("derived_from", "attests", "supersedes", "resolves", "rerun_of"):
            self.assertEqual(record[key], page[key])

    def test_deterministic_across_input_order(self):
        pages = [gate_page(commit="aaa"), lease_page()]
        out_a = self.tmp / "a"
        out_b = self.tmp / "b"
        export_ext(pages, out_a, POLICY)
        export_ext(list(reversed(pages)), out_b, POLICY)
        self.assertEqual((out_a / "pages.jsonl").read_bytes(),
                         (out_b / "pages.jsonl").read_bytes())

    def test_empty_pages_writes_empty_file(self):
        out = self.tmp / "empty"
        path = export_ext([], out, POLICY)
        self.assertTrue(path.exists())
        self.assertEqual(path.read_bytes(), b"")

    def test_nested_out_dir_created(self):
        out = self.tmp / "x" / "y" / "z"
        path = export_ext([gate_page()], out, POLICY)
        self.assertTrue(out.is_dir())
        self.assertEqual(path.parent, out)

    def test_export_does_not_require_drawer(self):
        out = self.tmp / "no-drawer"
        with patch.dict(os.environ, {"SIH_DRAWER_ROOT": str(self.tmp / "absent")}):
            path = export_ext([gate_page()], out, POLICY)
        self.assertTrue(path.exists())


class ExportScanTest(unittest.TestCase):
    """四：秘密／绝对路径／抽屉痕迹／字典键命中即拒导，且不部分落盘。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="pl-export-scan-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _assert_rejected(self, page, out_dir):
        with self.assertRaises(PageLedgerError):
            export_ext([page], out_dir, POLICY)
        # 全验后落盘：失败时导出目录与旧文件都不动。
        self.assertFalse((Path(out_dir) / "pages.jsonl").exists())

    def test_secret_patterns_rejected(self):
        cases = {
            "sk-": gate_page(commit="sk-live-abcdef"),
            "password": gate_page(commit="password=hunter2"),
            "secret": gate_page(commit="secret-token-value"),
            "-----BEGIN": gate_page(
                gates={"pem": "-----BEGIN OPENSSH PRIVATE KEY-----"}),
            "/Users/": gate_page(commit="/Users/moc/private/file"),
            "/home/": gate_page(commit="/home/user/private/file"),
            "C:\\": gate_page(commit="C:\\Users\\moc\\x"),
            ".sih": gate_page(commit="~/.sih/sihankor/drawer/dr-abc"),
        }
        for index, (label, page) in enumerate(cases.items()):
            with self.subTest(label), self.assertRaises(PageLedgerError) as caught:
                export_ext([page], self.tmp / f"scan-{index}", POLICY)
            # 红单报禁词与路径，不回显命中原文（导出页里的秘密不二次落日志）。
            message = str(caught.exception)
            self.assertIn("命中禁词", message)
            self.assertIn(label, message)

    def test_dict_key_hit_rejected(self):
        page = gate_page(gates={"sk-key": "value"})
        self._assert_rejected(page, self.tmp / "key-hit")

    def test_scan_failure_keeps_old_export(self):
        out = self.tmp / "old"
        out.mkdir()
        old = out / "pages.jsonl"
        old.write_text("previous export\n", encoding="utf-8")
        with self.assertRaises(PageLedgerError):
            export_ext([gate_page(), gate_page(commit="sk-leak")], out, POLICY)
        self.assertEqual(old.read_text(encoding="utf-8"), "previous export\n")
        self.assertEqual([p.name for p in out.iterdir()], ["pages.jsonl"])

    def test_scan_error_message_does_not_echo_secret(self):
        page = gate_page(commit="sk-live-abcdef")
        with self.assertRaises(PageLedgerError) as caught:
            export_ext([page], self.tmp / "msg", POLICY)
        self.assertIn("sk-", str(caught.exception))
        self.assertNotIn("sk-live-abcdef", str(caught.exception))


class ExportRejectTest(unittest.TestCase):
    """五：源页不合规／未知 kind／非对象／重复 page_id 一律拒导。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="pl-export-reject-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_tampered_page_rejected(self):
        page = gate_page()
        tampered = copy.deepcopy(page)
        tampered["public"]["dirty"] = True  # 改了公开面但没重算 decision_hash
        with self.assertRaises(PageLedgerError) as caught:
            export_ext([tampered], self.tmp / "tampered", POLICY)
        self.assertIn("decision_hash", str(caught.exception))
        self.assertFalse((self.tmp / "tampered" / "pages.jsonl").exists())

    def test_page_with_drawer_plaintext_field_rejected(self):
        """抽屉明文若被塞进页体（闭集外字段），整页导出也必须拒（不写抽屉原文）。"""
        page = gate_page()
        smuggled = copy.deepcopy(page)
        smuggled["worktree"] = "/Users/moc/private/worktree"
        with self.assertRaises(PageLedgerError) as caught:
            export_ext([smuggled], self.tmp / "smuggled", POLICY)
        self.assertIn("字段越闭集", str(caught.exception))
        self.assertFalse((self.tmp / "smuggled" / "pages.jsonl").exists())

    def test_unknown_kind_rejected(self):
        with self.assertRaises(PageLedgerError):
            export_ext([{"kind": "no_such_kind"}], self.tmp / "kind", POLICY)

    def test_non_object_rejected(self):
        for bad in (None, "page", 42, [gate_page()]):
            with self.subTest(bad=type(bad).__name__), \
                    self.assertRaises(PageLedgerError):
                export_ext([bad], self.tmp / ("bad-" + type(bad).__name__), POLICY)

    def test_duplicate_page_id_rejected(self):
        page = gate_page()
        with self.assertRaises(PageLedgerError) as caught:
            export_ext([page, copy.deepcopy(page)], self.tmp / "dup", POLICY)
        self.assertIn("重复", str(caught.exception))

    def test_pages_argument_shape_rejected(self):
        for bad in ("not-a-list-of-pages", 42, {"page_id": "x"}):
            with self.subTest(bad=type(bad).__name__), \
                    self.assertRaises(PageLedgerError):
                export_ext(bad, self.tmp / "arg", POLICY)


class ExportSnapshotTest(unittest.TestCase):
    """v2 §7（C 席）：export_ext 同写 policy-snapshot.json——公开面最小快照。

    一、同目录同写且内容＝[page] 段去敏感/抽屉面（drawer/export/sensitive_fields 不出门）；
    二、快照可复算（与政策件 [page] 逐键对表，kinds 逐 kind 对表）；
    三、确定性：同输入重导同字节、传入顺序无关；
    四、拒导（扫描命中/源页不合规）时快照同样一条不写。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="pl-export-snap-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _snapshot_of(self, pages) -> tuple[Path, dict]:
        out = self.tmp / f"out-{len(list(self.tmp.iterdir()))}"
        export_ext(pages, out, POLICY)
        snap_path = out / "policy-snapshot.json"
        self.assertTrue(snap_path.is_file(), snap_path)
        return snap_path, json.loads(snap_path.read_text(encoding="utf-8"))

    def test_snapshot_written_alongside_pages_and_minimized(self):
        snap_path, snap = self._snapshot_of([gate_page(), lease_page()])
        # 版本在（外验认版本的锚点），抽屉与导出扫描面禁入。
        self.assertEqual(snap["version"], POLICY["page"]["version"])
        self.assertNotIn("drawer", snap)
        self.assertNotIn("export", snap)
        # 2c 批（配对护栏）：[page.production] 也不外出——它是本机拓扑且带绝对路径
        # （撞导出禁词 "/Users/"、".sih"），外验只需判据面、不需要知道本机生产在哪。
        self.assertNotIn("production", snap)
        # 键面恰为 [page] 段去 drawer/export/production/**mode**（mode＝运行时读面／写面
        # 模式面，判据住法源政策件，不随导出物流转）。
        expected_keys = set(POLICY["page"]) - {"drawer", "export", "production", "mode"}
        self.assertEqual(set(snap), expected_keys)
        # 每 kind 规则去 sensitive_fields，其余逐键相等。
        self.assertEqual(set(snap["kinds"]), set(POLICY["page"]["kinds"]))
        for kind, rule in snap["kinds"].items():
            self.assertNotIn("sensitive_fields", rule)
            expected_rule = {key: value for key, value
                             in POLICY["page"]["kinds"][kind].items()
                             if key != "sensitive_fields"}
            self.assertEqual(rule, expected_rule, kind)
        # 快照自体也过导出禁词扫描（公开面承诺：快照本身不带秘密形字样）。
        self.assertEqual(scan_export(POLICY, snap), [])
        self.assertTrue(snap_path.name == "policy-snapshot.json")

    def test_snapshot_non_object_policy_rejected(self):
        with self.assertRaises(PageLedgerError):
            policy_snapshot({"no": "page section"})

    def test_snapshot_deterministic_and_order_free(self):
        pages = [gate_page(commit="aaa"), lease_page()]
        first, _ = self._snapshot_of(pages)
        second, _ = self._snapshot_of(list(reversed(pages)))
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_failed_export_writes_no_snapshot(self):
        out = self.tmp / "rejected"
        with self.assertRaises(PageLedgerError):
            export_ext([gate_page(commit="sk-leak")], out, POLICY)
        # 拒导即一条不写（含快照）：全验在前，目录都不落。
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
