#!/usr/bin/env python3
"""repair-batch 写盘护栏考题（2d 批 B-02）——旧码必红、新码必绿的三条负例。

事故由来：repair-batch 原只核 --root 是目录、--db 是文件，随后直接 close_batch 写页；
不过配对、不要授权旗、缺省就是写盘。于是 `repair-batch --root <生产页根> --db <副本库>`
会把副本库的行补成页写进生产页账——与 2026-12-07T10:22Z 事故同形，只是换了入口。

三条负例（全部在临时目录，零真实生产路径字面量；生产对用哨兵政策件注入）：
  一、副本库 ＋ 哨兵生产页根（--execute 带授权旗）⇒ 配对拒绝，点名两条路径；
  二、缺省（不带 --execute）⇒ 只报告、零写盘（页数／库字节／index.sqlite 哈希都不变）；
  三、--execute 但目标为哨兵生产对而缺授权旗 ⇒ 授权围栏拒绝。
另附：报告模式不被配对拒（否则演练做不了）。

跑法（从 runtime 目录）：
    env PYTHONPATH=.:../py python3 -m unittest tests.test_page_ledger_repair_auth_fence -v
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledgerdb  # noqa: E402
import enforcement_registry as er  # noqa: E402
from page_ledger import repair, writer  # noqa: E402
from page_ledger.cli import main as cli_main  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.fence import AUTH_ENV  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "ledger-policy.toml"
POLICY_TEXT = POLICY_PATH.read_text(encoding="utf-8")


def _mutate(text: str, old: str, new: str) -> str:
    if old not in text:
        raise AssertionError(f"夹具锚点不在政策件里：{old!r}")
    return text.replace(old, new, 1)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed_genesis(root: Path, policy: dict) -> dict:
    ar = "ar:" + "a" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        payload={"archive_root": ar, "archive_page_count": 0,
                 "ledger_version": "page-v1", "created_at": "2026-12-03T00:00:00Z"},
        parents=[], by="moc", via="repair-test", batch_id="batch:control",
        ts="2026-12-03T00:00:00Z", policy=policy)


def append_db_row(db: Path) -> dict:
    pol = ledgerdb.load_policy()
    conn = ledgerdb.connect(db, pol)
    try:
        ledgerdb.init_db(conn)
        row = {"ts": "2026-12-03T00:00:10Z", "commit": "a" * 40, "dirty": False,
               "gates": {"probe": "ok"}, "gates_sha": "b9fb7896deadbeef"}
        ledgerdb.append_event(conn, "gate", "gate_run", row["commit"], row,
                              ts=row["ts"], origin="live")
    finally:
        conn.close()
    return row


class RepairBatchAuthFence(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="repair-fence-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # 哨兵生产对（政策件注入）：生产对全部落在本临时目录内。
        self.sentinel_home = self.tmp / "sentinel-home"
        self.sentinel_home.mkdir()
        self.sentinel_root = self.sentinel_home / "prod-pages"
        self.sentinel_db = self.sentinel_home / "prod.sqlite"
        # R115.3 授权关下沉：发射面（含 seed_genesis）写生产页根须带旗——本件考题
        # 考的是 CUTOVER 围栏（repair.py _write_guards），WRITE 旗须在场越过发射关。
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        self.addCleanup(os.environ.pop, "SIH_LEDGER_WRITE_AUTHORIZED", None)
        text = POLICY_TEXT
        for old, new in (
                ('home      = "/Users/moc"', f'home      = "{self.sentinel_home}"'),
                ('page_root = "/Users/moc/workspaces/SiAgent/sihankor/ledger"',
                 f'page_root = "{self.sentinel_root}"'),
                ('db_path   = "~/.sih/sihankor/ledger.sqlite"',
                 f'db_path   = "{self.sentinel_db}"'),
                ('default_path = "~/.sih/sihankor/ledger.sqlite"',
                 f'default_path = "{self.sentinel_db}"')):
            text = _mutate(text, old, new)
        self.policy_file = self.tmp / "sentinel-policy.toml"
        self.policy_file.write_text(text, encoding="utf-8")
        self.policy = load_policy(self.policy_file)

        # 演练用的副本页根与副本库（都在临时目录）。
        self.root = self.tmp / "copy-pages"
        init_root(self.root)
        seed_genesis(self.root, self.policy)
        self.db = self.tmp / "copy.sqlite"
        self.row = append_db_row(self.db)
        self.batch = er.gate_batch_key(self.row)

    # ── 夹具小件 ──────────────────────────────────────────────────────────
    def pages(self) -> list[dict]:
        return list(PageStore(self.root, policy=self.policy).iter_pages())

    def snapshot(self) -> dict:
        return {"pages": len(self.pages()),
                "db_sha": sha256(self.db),
                "index_sha": sha256(self.root / "index.sqlite")
                if (self.root / "index.sqlite").is_file() else None}

    def _no_flag(self):
        return mock.patch.dict(os.environ, {}, clear=False), AUTH_ENV

    # ── 负例 1：副本库 ＋ 哨兵生产页根 → 配对拒绝 ───────────────────────────
    def test_01_copy_db_with_sentinel_root_rejected(self) -> None:
        before = self.snapshot()
        with mock.patch.dict(os.environ, {AUTH_ENV: "1"}):
            with self.assertRaises(PageLedgerError) as caught:
                repair.repair_batch(root=self.sentinel_root, db_path=self.db,
                                    batch_id=self.batch, stream="gate",
                                    policy=self.policy, execute=True)
        reason = str(caught.exception)
        self.assertIn("配对拒绝", reason)
        self.assertIn("副本库（非生产）", reason)
        self.assertIn("生产页根", reason)
        self.assertEqual(self.snapshot(), before, "错配拒必须发生在任何写盘之前")

    # ── 负例 2：缺省只报告、零写盘 ─────────────────────────────────────────
    def test_02_default_is_report_only_zero_writes(self) -> None:
        before = self.snapshot()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(AUTH_ENV, None)
            result = repair.repair_batch(root=self.root, db_path=self.db,
                                         batch_id=self.batch, stream="gate",
                                         policy=self.policy)
        self.assertFalse(result["execute"])
        self.assertEqual(result["action"], "plan")
        self.assertEqual(result["plan"]["emit_pages"], 1)
        self.assertEqual(result["plan"]["writes"], 0)
        self.assertEqual(result["state_after"], result["state_before"],
                         "报告模式不改批态")
        self.assertEqual(self.snapshot(), before,
                         "报告模式零写盘：页数／库字节／index.sqlite 哈希全不变")

    # ── 负例 3：--execute 到生产对但缺授权旗 → 围栏拒绝 ─────────────────────
    def test_03_execute_without_auth_flag_rejected(self) -> None:
        init_root(self.sentinel_root)
        seed_genesis(self.sentinel_root, self.policy)
        # 副本库抄到「哨兵生产库」位：配对（哨兵库↔哨兵页根）放行，剩围栏那一关。
        shutil.copy2(self.db, self.sentinel_db)
        pages_before = len(list(PageStore(self.sentinel_root, policy=self.policy)
                                .iter_pages()))
        os.environ.pop(AUTH_ENV, None)
        # R115.3 授权关下沉后：发射面先查 WRITE_AUTHORIZED——CUTOVER 围栏考题
        # 须带 WRITE 旗越过发射关，让 CUTOVER 围栏照旧拒绝（测试意图不变）。
        os.environ["SIH_LEDGER_WRITE_AUTHORIZED"] = "1"
        self.addCleanup(os.environ.pop, "SIH_LEDGER_WRITE_AUTHORIZED", None)
        try:
            with self.assertRaises(PageLedgerError) as caught:
                repair.repair_batch(root=self.sentinel_root, db_path=self.sentinel_db,
                                    batch_id=self.batch, stream="gate",
                                    policy=self.policy, execute=True)
        finally:
            os.environ.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)
            os.environ.pop(AUTH_ENV, None)
        self.assertIn("缺授权", str(caught.exception))
        self.assertIn(AUTH_ENV, str(caught.exception))
        self.assertEqual(len(list(PageStore(self.sentinel_root, policy=self.policy)
                                  .iter_pages())), pages_before,
                         "拒必须发生在任何写盘之前")

    # ── 报告模式不被配对拒（演练路径不被护栏堵死） ─────────────────────────
    def test_04_report_mode_not_rejected_by_pairing(self) -> None:
        os.environ.pop(AUTH_ENV, None)
        result = repair.repair_batch(root=self.sentinel_root, db_path=self.db,
                                     batch_id=self.batch, stream="gate",
                                     policy=self.policy)
        self.assertEqual(result["action"], "plan")

    # ── CLI 面同口径：不带 --execute 只报告；带 --execute 无旗即红 1 ────────
    def test_05_cli_default_report_and_execute_without_flag_red(self) -> None:
        before = self.snapshot()
        os.environ.pop(AUTH_ENV, None)
        # CLI 没有政策件路径开关 ⇒ 用哨兵政策件替掉装载面（零真实生产路径解析）。
        with mock.patch("page_ledger.cli.load_policy", return_value=self.policy):
            rc = cli_main(["repair-batch", "--root", str(self.root),
                           "--db", str(self.db), "--batch", self.batch,
                           "--stream", "gate"])
            self.assertEqual(rc, 0, "缺省＝报告模式绿")
            self.assertEqual(self.snapshot(), before, "CLI 报告模式也零写盘")
            init_root(self.sentinel_root)
            seed_genesis(self.sentinel_root, self.policy)
            shutil.copy2(self.db, self.sentinel_db)
            rc = cli_main(["repair-batch", "--root", str(self.sentinel_root),
                           "--db", str(self.sentinel_db), "--batch", self.batch,
                           "--stream", "gate", "--execute"])
        self.assertEqual(rc, 1, "带 --execute 缺授权旗＝红 1")


if __name__ == "__main__":
    unittest.main()
