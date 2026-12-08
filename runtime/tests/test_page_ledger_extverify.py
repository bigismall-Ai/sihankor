#!/usr/bin/env python3
"""活页账外部独立验证器考题（test_page_ledger_extverify）——裸跑验真面（spec v2 §7，C 席）。

七型（spec-page-ledger-v2 §7＋验收总口径「外部验证器裸跑绿；篡改/截尾/缺清单/引用指空红」）：
  一、正例全绿：完整账（genesis→gate×2→lease→taskbook→清单→检查点）导出后
      verify_export 全绿；报告带页数/清单数/检查点数/外部引用计数/快照指纹；
  二、篡改一页必红：改 public 面（canonical 重写）→ page_id/sid/dh 重算不符；
  三、删尾必红：截掉最后一行 → 红不绿；
  四、缺清单必红：抽掉清单页 → 「缺清单」；未覆盖必红：抽掉检查点页 →
      「未被检查点覆盖」（--no-require-checkpoint 可放行，旗面另验）；
  五、refs 指空必红：commit: 空值／page 引用不在账本——仓内 validate_page
      放行（前缀闭集内），外验补上机械指空红；
  六、政策版本不符必红：快照 version 改成不认的版本 → 拒验（PageLedgerError）；
      快照键闭集红：抽屉面/敏感面塞回快照 → 拒验；
  七、裸跑复算一致：导出物整目录拷到仓外临时目录，子进程 PYTHONPATH 只指仓 py
      （cwd 在仓外、无仓内政策件路径）→ 退出 0 全绿；同一环境篡改副本 → 退出 1 红；
      CLI 退出码三态（0 绿／1 红／2 用法）＋末行单行 JSON。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_extverify
全部落 tempfile 临时根；不碰 ~/.sih、不碰生产库、不读抽屉、不要求任何钥。
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.checkpoint import build_checkpoint  # noqa: E402
from page_ledger.dag import heads as dag_heads  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.export import export_ext  # noqa: E402
from page_ledger.extverify import (  # noqa: E402
    SNAPSHOT_FILENAME,
    load_snapshot,
    main,
    parse_refs,
    verify_export,
)
from page_ledger.manifest import build_manifest  # noqa: E402
from page_ledger.page import build_page  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = load_policy()
BATCH = "batch:ext-1"
PAGES_NAME = "pages.jsonl"


def _ts(minute: int) -> str:
    return f"2026-12-03T00:{minute:02d}:00Z"


def build_ledger(*, gate2_refs=None) -> list[dict]:
    """造一本完整合规小账：genesis→gate×2→lease→taskbook→清单→检查点（7 页）。"""
    ar = "ar:" + "7" * 64
    genesis = build_page(
        kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        public={"archive_root": ar, "archive_page_count": 0,
                "ledger_version": "page-v1", "created_at": _ts(0)},
        commitment=None, content_ref=None,
        refs=(f"archive:{ar}",), parents=(),
        by="moc", via="extverify tests", ts=_ts(0),
        batch_id="batch:control", policy=POLICY)
    gate1 = build_page(
        kind="gate_run", entity_key="c1",
        semantic_key={"commit": "c1", "gates_sha": "gs-c1"},
        decision={"dirty": False, "gates": ["unit:ok"]},
        public={"commit": "c1", "dirty": False,
                "gates": ["unit:ok"], "gates_sha": "gs-c1"},
        commitment=None, content_ref=None,
        refs=("commit:c1", "gates_sha:gs-c1"),
        parents=(genesis["page_id"],),
        by="gate", via="gates.py", ts=_ts(1),
        batch_id=BATCH, policy=POLICY)
    gate2 = build_page(
        kind="gate_run", entity_key="c2",
        semantic_key={"commit": "c2", "gates_sha": "gs-c2"},
        decision={"dirty": False, "gates": ["unit:ok"]},
        public={"commit": "c2", "dirty": False,
                "gates": ["unit:ok"], "gates_sha": "gs-c2"},
        commitment=None, content_ref=None,
        refs=(("commit:c2", "gates_sha:gs-c2") if gate2_refs is None
              else tuple(gate2_refs)),
        parents=(gate1["page_id"],),
        by="gate", via="gates.py", ts=_ts(2),
        batch_id=BATCH, policy=POLICY)
    lease = build_page(
        kind="lease_event", entity_key="ls-1",
        semantic_key={"lease_id": "ls-1", "event": "returned"},
        decision={"lease_id": "ls-1", "event": "returned",
                  "branch": "law/ext", "base_commit": "c2"},
        public={"lease_id": "ls-1", "event": "returned", "branch": "law/ext",
                "base_commit": "c2", "holder": "ZCode", "run_id": "run-1"},
        commitment=None, content_ref=None,
        refs=("lease:ls-1",), parents=(gate2["page_id"],),
        by="lease", via="lease.py", ts=_ts(3),
        batch_id=BATCH, policy=POLICY)
    taskbook = build_page(
        kind="taskbook_run", entity_key="run-1",
        semantic_key={"run_id": "run-1", "event": "collected"},
        decision={"run_id": "run-1", "event": "collected"},
        public={"run_id": "run-1", "event": "collected", "branch": "law/ext",
                "spec_sha256": "e" * 64, "backend": "local", "seat": "G"},
        commitment=None, content_ref=None,
        refs=("run:run-1", f"spec:{'e' * 64}"), parents=(lease["page_id"],),
        by="taskbook", via="taskbook.py", ts=_ts(4),
        batch_id=BATCH, policy=POLICY)
    manifest = build_manifest(
        batch_id=BATCH, pages_in_batch=[gate1, gate2, lease, taskbook],
        parents=[taskbook["page_id"]], by="integrator",
        via="extverify tests", ts=_ts(5), policy=POLICY)
    staged = [genesis, gate1, gate2, lease, taskbook, manifest]
    checkpoint = build_checkpoint(
        pages=staged, heads=dag_heads(staged), by="integrator",
        via="extverify tests", ts=_ts(6), policy=POLICY)
    return staged + [checkpoint]


def read_records(out: Path) -> list[dict]:
    return [json.loads(line)
            for line in (out / PAGES_NAME).read_text(encoding="utf-8").splitlines()]


def write_records(out: Path, records: list[dict]) -> None:
    (out / PAGES_NAME).write_text(
        "".join(canonical_json(record) + "\n" for record in records),
        encoding="utf-8")


def rewrite_snapshot(out: Path, mutate) -> None:
    """按 mutate 改快照后以规范形写回。"""
    snap_path = out / SNAPSHOT_FILENAME
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    mutate(snap)
    snap_path.write_text(canonical_json(snap) + "\n", encoding="utf-8")


def run_extverify_cli(argv: list[str]) -> tuple[int, dict]:
    """跑 main(argv)，捕获 stdout，返回（退出码, 末行 JSON）。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1])


class ExtverifyBase(unittest.TestCase):
    """共用夹具：临时目录＋一本完整小账的导出物（pages.jsonl＋policy-snapshot.json）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-extverify-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.out = self.tmp / "export"
        export_ext(build_ledger(), self.out, POLICY)
        self.pages_path = self.out / PAGES_NAME

    def verify_red(self, *, needle: str | None = None, **kwargs) -> dict:
        report = verify_export(self.pages_path, **kwargs)
        self.assertFalse(report["ok"], report)
        self.assertTrue(report["problems"], report)
        if needle is not None:
            self.assertTrue(
                any(needle in problem for problem in report["problems"]),
                (needle, report["problems"]))
        return report


class ExtverifyGreenTest(ExtverifyBase):
    """型一：正例全绿＋报告读数；空账导出、无检查点账（关覆盖旗）也各有口径。"""

    def test_full_ledger_green(self):
        report = verify_export(self.pages_path)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["pages"], 7)
        self.assertEqual(report["manifests"], 1)
        self.assertEqual(report["checkpoints"], 1)
        self.assertEqual(report["policy_version"], "page-v1")
        self.assertTrue(report["require_checkpoint"])
        self.assertEqual(
            report["external_refs"],
            {"archive": 1, "commit": 2, "gates_sha": 2, "lease": 1,
             "run": 1, "spec": 1})
        # 快照指纹＝文件字节 sha256（审计对表用）。
        self.assertEqual(
            report["snapshot"]["sha256"],
            hashlib.sha256((self.out / SNAPSHOT_FILENAME).read_bytes()).hexdigest())

    def test_explicit_snapshot_path_green(self):
        report = verify_export(
            self.pages_path, self.out / SNAPSHOT_FILENAME)
        self.assertTrue(report["ok"], report)

    def test_empty_ledger_export_green(self):
        empty = self.tmp / "empty-export"
        export_ext([], empty, POLICY)
        report = verify_export(empty / PAGES_NAME)
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["pages"], 0)

    def test_ledger_without_checkpoint_red_unless_flag_off(self):
        # 没有检查点的账：缺省（查覆盖）红；--no-require-checkpoint 对应形绿。
        no_checkpoint_out = self.tmp / "no-cp"
        export_ext(build_ledger()[:-1], no_checkpoint_out, POLICY)
        report = verify_export(no_checkpoint_out / PAGES_NAME)
        self.assertFalse(report["ok"])
        self.assertTrue(any("未被检查点覆盖" in p for p in report["problems"]))
        off = verify_export(no_checkpoint_out / PAGES_NAME,
                            require_checkpoint=False)
        self.assertTrue(off["ok"], off)


class ExtverifyRedTest(ExtverifyBase):
    """型二～六：篡改／删尾／缺清单／未覆盖／refs 指空／政策版本不符逐型红。"""

    def test_tampered_page_red(self):
        records = read_records(self.out)
        for record in records:
            if record["kind"] == "gate_run" and record["public"]["commit"] == "c2":
                record["public"]["commit"] = "c2-tampered"  # 改公开面不重算 ID
        write_records(self.out, records)
        report = self.verify_red(needle="page_id 与页体重算不符")
        self.assertTrue(any("semantic_id" in p or "decision_hash" in p
                            for p in report["problems"]), report)

    def test_truncated_tail_red(self):
        records = read_records(self.out)
        write_records(self.out, records[:-1])  # 删最后一行（页序＝page_id 字典序）
        self.verify_red()

    def test_missing_manifest_red(self):
        records = [r for r in read_records(self.out) if r["kind"] != "batch_manifest"]
        write_records(self.out, records)
        self.verify_red(needle="缺清单")

    def test_uncovered_red_without_checkpoint(self):
        records = [r for r in read_records(self.out) if r["kind"] != "checkpoint"]
        write_records(self.out, records)
        self.verify_red(needle="未被检查点覆盖")

    def test_dangling_refs_red(self):
        """refs 指空两形：commit: 空值、page 引用不在账本（仓内校验放行，外验补红）。"""
        dangling = self.tmp / "dangling"
        export_ext(build_ledger(gate2_refs=("commit:", f"page:{'9' * 64}")),
                   dangling, POLICY)
        report = verify_export(dangling / PAGES_NAME)
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("commit: 后无值" in p for p in report["problems"]), report)
        self.assertTrue(any("page 引用不在账本" in p for p in report["problems"]),
                        report)

    def test_page_ref_to_missing_page_red(self):
        dangling = self.tmp / "page-ref"
        export_ext(build_ledger(gate2_refs=("commit:c2", "gates_sha:gs-c2")),
                   dangling, POLICY)
        records = read_records(dangling)
        for record in records:
            if record["kind"] == "gate_run" and record["public"]["commit"] == "c2":
                record["refs"] = sorted(record["refs"] + [f"page:{'9' * 64}"])
                record["page_id"] = "pg:" + "0" * 64  # page_id 同步失效：篡改形
        write_records(dangling, records)
        report = verify_export(dangling / PAGES_NAME)
        self.assertFalse(report["ok"], report)
        self.assertTrue(any("page 引用不在账本" in p for p in report["problems"]),
                        report)

    def test_unknown_policy_version_rejects(self):
        rewrite_snapshot(self.out, lambda snap: snap.update(version="page-v99"))
        with self.assertRaises(PageLedgerError) as caught:
            verify_export(self.pages_path)
        self.assertIn("政策版本不认", str(caught.exception))

    def test_snapshot_drawer_or_sensitive_keys_reject(self):
        # 抽屉面塞回快照 → 键闭集拒验（公开面最小快照是承诺，不是建议）。
        rewrite_snapshot(self.out, lambda snap: snap.update(
            drawer={"root_env": "SIH_DRAWER_ROOT"}))
        with self.assertRaises(PageLedgerError) as caught:
            verify_export(self.pages_path)
        self.assertIn("多键", str(caught.exception))
        rewrite_snapshot(self.out, lambda snap: snap.pop("drawer"))
        # 敏感面塞回某 kind → 快照 kind 键闭集拒验。
        rewrite_snapshot(self.out, lambda snap: snap["kinds"]["gate_run"].update(
            sensitive_fields=[]))
        with self.assertRaises(PageLedgerError) as caught:
            verify_export(self.pages_path)
        self.assertIn("sensitive_fields", str(caught.exception))

    def test_snapshot_version_missing_rejects(self):
        rewrite_snapshot(self.out, lambda snap: snap.pop("version"))
        with self.assertRaises(PageLedgerError) as caught:
            verify_export(self.pages_path)
        self.assertIn("政策版本不认", str(caught.exception))

    def test_non_canonical_line_red(self):
        records = read_records(self.out)
        line = json.dumps(records[0], ensure_ascii=False)  # 键序不排、带空白
        (self.out / PAGES_NAME).write_text(line + "\n", encoding="utf-8")
        report = self.verify_red(needle="不是规范形")

    def test_duplicate_page_line_red(self):
        records = read_records(self.out)
        write_records(self.out, records + [records[0]])
        report = self.verify_red(needle="page_id 重复")
        self.assertTrue(any("账本级判定跳过" in p for p in report["problems"]), report)

    def test_bad_json_line_red(self):
        text = (self.out / PAGES_NAME).read_text(encoding="utf-8")
        (self.out / PAGES_NAME).write_text(text + "not-json\n", encoding="utf-8")
        self.verify_red(needle="不是合法 JSON")

    def test_missing_inputs_raise(self):
        with self.assertRaises(PageLedgerError):
            verify_export(self.tmp / "absent.jsonl")
        with self.assertRaises(PageLedgerError):
            verify_export(self.pages_path, self.tmp / "absent-snapshot.json")


class ExtverifyCliTest(ExtverifyBase):
    """型七：CLI 三态退出码＋末行 JSON；仓外裸跑复算一致（篡改副本红）。"""

    def test_cli_ok_red_usage(self):
        code, payload = run_extverify_cli([str(self.out)])
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["tool"], "page-ledger-extverify")
        self.assertEqual(payload["detail"]["problems"], [])
        self.assertEqual(payload["detail"]["pages"], 7)

        rewrite_snapshot(self.out, lambda snap: snap.update(version="page-v99"))
        code, payload = run_extverify_cli([str(self.out)])
        self.assertEqual(code, 1, payload)
        self.assertEqual(payload["status"], "red")
        self.assertTrue(any("政策版本不认" in p for p in payload["detail"]["problems"]))
        rewrite_snapshot(self.out, lambda snap: snap.update(version="page-v1"))

        code, payload = run_extverify_cli([str(self.tmp / "absent-dir")])
        self.assertEqual(code, 2, payload)
        self.assertEqual(payload["status"], "usage")

        (self.out / SNAPSHOT_FILENAME).unlink()
        code, payload = run_extverify_cli([str(self.out)])
        self.assertEqual(code, 2, payload)
        self.assertEqual(payload["status"], "usage")

    def test_cli_no_require_checkpoint_flag(self):
        no_cp = self.tmp / "no-cp-cli"
        export_ext(build_ledger()[:-1], no_cp, POLICY)
        code, payload = run_extverify_cli([str(no_cp)])
        self.assertEqual(code, 1, payload)
        code, payload = run_extverify_cli(
            [str(no_cp), "--no-require-checkpoint"])
        self.assertEqual(code, 0, payload)
        self.assertFalse(payload["detail"]["require_checkpoint"])

    def test_bare_run_in_copied_dir_outside_repo(self):
        """导出物整目录拷走，cwd 与 PYTHONPATH 都不沾仓内政策件——裸跑复算一致。"""
        bare = self.tmp / "bare"
        bare.mkdir()
        copied = bare / "export-copy"
        shutil.copytree(self.out, copied)
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PATHS.get("toolkit_devices"))  # 发行时随包：只给发行包路径
        command = [sys.executable, "-m", "page_ledger.extverify", str(copied)]

        proc = subprocess.run(command, capture_output=True, text=True,
                              env=env, cwd=str(bare), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["detail"]["problems"], [])
        self.assertEqual(payload["detail"]["pages"], 7)
        self.assertEqual(payload["detail"]["policy_version"], "page-v1")

        # 同一裸环境，篡改副本一页 → 退出 1 红（复算在同环境可复现）。
        records = read_records(copied)
        for record in records:
            if record["kind"] == "gate_run" and record["public"]["commit"] == "c1":
                record["public"]["dirty"] = True
        write_records(copied, records)
        proc = subprocess.run(command, capture_output=True, text=True,
                              env=env, cwd=str(bare), timeout=120)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["status"], "red")
        self.assertTrue(any("page_id 与页体重算不符" in p
                            for p in payload["detail"]["problems"]))


class ParseRefsTest(unittest.TestCase):
    """refs 解析小件直验：三形指空红＋外部引用计数确定性。"""

    def test_parse_refs_shapes(self):
        pages = [
            {"page_id": "pg:" + "a" * 64,
             "refs": ["commit:abc", "run:run-1", "page:pg:" + "b" * 64]},
            {"page_id": "pg:" + "b" * 64, "refs": []},
            {"page_id": "pg:" + "c" * 64,
             "refs": ["commit:", "novalue", "page:pg:" + "9" * 64]},
        ]
        problems, counts = parse_refs(pages)
        self.assertEqual(counts, {"commit": 1, "run": 1})
        self.assertTrue(any("commit: 后无值" in p for p in problems), problems)
        self.assertTrue(any("引用无形" in p for p in problems), problems)
        self.assertTrue(any("page 引用不在账本" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
