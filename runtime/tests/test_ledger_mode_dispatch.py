#!/usr/bin/env python3
"""账本模式正门与两个真缺陷的回归测试（ledger_mode_dispatch）。

覆盖四组（R97.2／R97.3／R97.5）：
  A. 唯一求值点：法源 `[page.mode]` 段**缺席＝装载即红**（R98.4，两道闸各证一次）、
     段在缺键＝红、**段在→按段走**（盘上政策件驱动求值点与两面）；旧模式旗在场＝红
     （报旗名与改法）；会话覆盖须带非空 ticket；`page_ledger_only` 接线后放行（R98.5，
     会话覆盖与法源段两路各证一次）；越闭集＝红。
  B. 半截写（R97.5①）：页根缺 ⇒ **动库之前**红停 ⇒ 库零行（四条流各证一次：
     gate／lease／taskbook-runs／signoff）。
  C. 读要写授权旗（R97.5②）：没设写授权旗的会话**读旧库照常读到**（只读连接不建表）。
  D. 退役库不许写（R97.6）：旧库带 `<db>.retired` 标记 ⇒ 落行红停。

边界：本件只在临时目录里造库与页根，**不碰生产**（不读 `/Users/moc/.sih/`、不写生产页根）；
旧库副本用测试自造的临时库，不复制生产件。
"""
from __future__ import annotations

import json
import re
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
POLICY_PATH = REPO / "core" / "law" / "ledger-policy.toml"
sys.path.insert(0, str(REPO / "py"))
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

import enforcement_registry as ereg  # noqa: E402
import lease as lease_mod  # noqa: E402
import ledgerdb  # noqa: E402
import signoff as signoff_mod  # noqa: E402
import taskbook as taskbook_mod  # noqa: E402
from page_ledger import policy as page_policy  # noqa: E402
from page_ledger import writer as page_writer  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402

# 隔离环境：旧模式旗／位置旗／授权旗一律不带（模式只由法源与正门给）。
MODE_ENV_KEYS = (
    "SIH_PAGE_LEDGER", "SIH_PAGE_LEDGER_READ",
    "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
    "SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_LEDGER_WRITE_AUTHORIZED",
    "SIH_LEDGER_CUTOVER_AUTHORIZED", "SIH_LEDGER_WRITER_REHEARSAL",
    page_policy.SESSION_MODE_ENV,
)


class EnvBase(unittest.TestCase):
    """临时家＋隔离环境：模式旗与位置旗都不带。"""

    def setUp(self) -> None:
        # 临时根放仓内（非 /var 软链段）：库路径围栏拒「父目录含符号链接」的路径，
        # macOS 的 tempfile 默认落 /var/folders（软链）——故自造仓内临时根。
        self.tmpdir = REPO.parent / "experiments" / "rigs" / "redesign-2026-12-05" / \
            "ledger-mode-20261208" / "tmp-tests"
        self.tmpdir.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="ledger-mode-", dir=str(self.tmpdir))
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.pages = self.root / "pages"
        self.home.mkdir()
        self.pages.mkdir()
        self.db = self.root / "ledger.sqlite"
        self._saved = {key: os.environ.get(key) for key in MODE_ENV_KEYS}
        for key in MODE_ENV_KEYS:
            os.environ.pop(key, None)
        os.environ["HOME"] = str(self.home)
        self.addCleanup(self._restore_env)

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _db_rows(self, stream: str | None = None) -> int:
        conn = sqlite3.connect(self.db)
        try:
            if stream is None:
                return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
            return int(conn.execute("SELECT COUNT(*) FROM events WHERE stream=?",
                                    (stream,)).fetchone()[0])
        finally:
            conn.close()

    def _db_rows_at(self, db_path: Path, stream: str | None = None) -> int:
        if not Path(db_path).exists():
            return 0
        conn = sqlite3.connect(db_path)
        try:
            if stream is None:
                return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])
            return int(conn.execute("SELECT COUNT(*) FROM events WHERE stream=?",
                                    (stream,)).fetchone()[0])
        except sqlite3.Error:
            return 0
        finally:
            conn.close()

    def _seed_db(self, stream: str = "gate") -> None:
        """造一个有行的旧库（origin=live，链由底座算）。"""
        conn = ledgerdb.connect(self.db, ledgerdb.load_policy())
        try:
            ledgerdb.init_db(conn)
            ledgerdb.append_event(conn, stream, "gate_run", "seed",
                                  {"commit": "0" * 40, "dirty": False, "gates": {},
                                   "gates_sha": "0" * 16},
                                  ts="2026-12-08T00:00:00Z", origin="live")
        finally:
            conn.close()


class ResolveModeTests(EnvBase):
    """A 组：唯一求值点。"""

    def test_policy_default_is_todays_behaviour(self) -> None:
        """R98.7 起值无关：求值点回显的就是法源段现写的值（段在→按段走的常驻面）。"""
        import re
        import tomllib
        declared = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
        mode_section = declared["page"]["mode"]
        text = POLICY_PATH.read_text(encoding="utf-8")
        for key in ("read_mode", "write_mode"):
            match = re.search(rf'^{key}\s+=\s+"([^"]+)"$', text, re.MULTILINE)
            self.assertIsNotNone(match, f"法源段缺 {key}")
            self.assertEqual(mode_section[key], match.group(1))
        mode = page_policy.resolve_mode()
        self.assertEqual(mode["read_mode"], mode_section["read_mode"])
        self.assertEqual(mode["write_mode"], mode_section["write_mode"])
        self.assertEqual(mode["source"], "policy")

    def _policy_without_mode(self) -> str:
        """仓内政策件原文去掉 [page.mode] 段（到下一个段头为止）。"""
        text = POLICY_PATH.read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        out: list[str] = []
        skipping = False
        for line in lines:
            if line.startswith("["):
                skipping = line.strip() == "[page.mode]"
                if skipping:
                    continue
            if not skipping:
                out.append(line)
        body = "".join(out)
        self.assertNotIn("[page.mode]", body)
        return body

    def test_absent_mode_section_is_red_at_load(self) -> None:
        """R98.4：法源缺 [page.mode] 段 ⇒ **装载即红**（不取缺省、不静默回落旧路）。"""
        path = self.root / "policy-no-mode.toml"
        path.write_text(self._policy_without_mode(), encoding="utf-8")
        with self.assertRaises(PageLedgerError) as ctx:
            page_policy.load_policy(path)
        self.assertIn("page.mode", str(ctx.exception))

    def test_absent_mode_section_is_red_at_resolve(self) -> None:
        """R98.4：装载面若绕过装载验，求值点同样红（两道闸各证一次）。"""
        import tomllib

        doc = tomllib.loads(self._policy_without_mode())
        self.assertNotIn("mode", doc["page"])
        previous = page_policy.set_mode_policy_loader(lambda: doc)
        try:
            with self.assertRaises(PageLedgerError) as ctx:
                page_policy.resolve_mode()
        finally:
            page_policy.set_mode_policy_loader(previous)
        self.assertIn("page.mode", str(ctx.exception))

    def test_mode_section_on_file_drives_both_faces(self) -> None:
        """R98.4「段在→按段走」：盘上政策件写什么模式、求值点与两面就按什么走。

        与缺席红配套的另一面：法源段**在场且生效**——read_mode／write_mode 从盘上
        政策件经真装载面（load_policy 读盘 → resolve_mode → read_enabled／
        page_ledger_enabled）一路取到，不是常量、不是环境变量。
        模块对象一律**用例体内现取**：个别测试件（如 b26 恢复代审查）会在模块级
        摘除并还原 page_ledger，顶层绑定的引用会成孤儿——用例体内 import 拿到的
        才是当前 sys.modules 里的那一份，求值点与两面才真正同源。
        """
        from page_ledger import policy as current_policy  # noqa: PLC0415
        from page_ledger import read as page_read  # noqa: PLC0415
        from page_ledger import writer as page_writer  # noqa: PLC0415
        body = POLICY_PATH.read_text(encoding="utf-8")
        body = re.sub(r'^(read_mode)\s+=\s+"[^"]*"$',
                      'read_mode  = "page_ledger"', body, flags=re.MULTILINE)
        body = re.sub(r'^(write_mode)\s+=\s+"[^"]*"$',
                      'write_mode = "dual_write"', body, flags=re.MULTILINE)
        path = self.root / "policy-with-mode.toml"
        path.write_text(body, encoding="utf-8")
        previous = current_policy.set_mode_policy_loader(
            lambda: current_policy.load_policy(path))
        try:
            mode = current_policy.resolve_mode()
            self.assertEqual(mode["read_mode"], "page_ledger")
            self.assertEqual(mode["write_mode"], "dual_write")
            self.assertEqual(mode["source"], "policy")
            self.assertIsNone(mode["ticket"])
            self.assertTrue(page_read.read_enabled())
            self.assertTrue(page_writer.page_ledger_enabled())
        finally:
            current_policy.set_mode_policy_loader(previous)

    def test_mode_section_missing_keys_is_red(self) -> None:
        """段在但缺 read_mode／write_mode ⇒ 同样装载即红（法源写作不全＝没定）。"""
        import re
        text = POLICY_PATH.read_text(encoding="utf-8")
        body = re.sub(r'^(read_mode|write_mode)\s+=\s+"[^"]*"\n', "", text,
                      flags=re.MULTILINE)
        path = self.root / "policy-mode-no-keys.toml"
        path.write_text(body, encoding="utf-8")
        with self.assertRaises(PageLedgerError) as ctx:
            page_policy.load_policy(path)
        self.assertIn("缺键", str(ctx.exception))

    def test_old_mode_flag_present_is_red(self) -> None:
        for name in ("SIH_PAGE_LEDGER", "SIH_PAGE_LEDGER_READ",
                     "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ"):
            with self.subTest(flag=name):
                os.environ[name] = "1"
                with self.assertRaises(PageLedgerError) as ctx:
                    page_policy.resolve_mode()
                self.assertIn(name, str(ctx.exception))
                self.assertIn("ledger-launch", str(ctx.exception))
                os.environ.pop(name, None)

    def test_session_override_requires_ticket(self) -> None:
        os.environ[page_policy.SESSION_MODE_ENV] = json.dumps(
            {"read_mode": "page_ledger", "write_mode": "dual_write"})
        with self.assertRaises(PageLedgerError) as ctx:
            page_policy.resolve_mode()
        self.assertIn("ticket", str(ctx.exception))

    def test_session_override_with_ticket_applies(self) -> None:
        os.environ[page_policy.SESSION_MODE_ENV] = json.dumps(
            {"read_mode": "page_ledger", "write_mode": "dual_write",
             "ticket": "T-1", "by": "tester", "at": "2026-12-08T00:00:00Z"})
        mode = page_policy.resolve_mode()
        self.assertEqual(mode["read_mode"], "page_ledger")
        self.assertEqual(mode["write_mode"], "dual_write")
        self.assertEqual(mode["source"], "session")
        self.assertEqual(mode["ticket"], "T-1")

    def test_page_only_write_mode_resolves_after_wiring(self) -> None:
        """R98.5 接线后：`page_ledger_only` 是合法值——求值点放行（不再红「未接线」）。

        会话覆盖与法源段两条路各证一次（UNWIRED 名单已置空；机制留着给未来的
        「只立值域、未接线」值）。
        """
        from _ledger_mode import _policy_with_mode  # noqa: PLC0415
        from page_ledger import policy as current_policy  # noqa: PLC0415
        os.environ[current_policy.SESSION_MODE_ENV] = json.dumps(
            {"write_mode": "page_ledger_only", "ticket": "T-1",
             "by": "tester", "at": "2026-12-08T00:00:00Z"})
        mode = current_policy.resolve_mode()
        self.assertEqual(mode["write_mode"], "page_ledger_only")
        self.assertEqual(mode["source"], "session")
        os.environ.pop(current_policy.SESSION_MODE_ENV)
        doc = _policy_with_mode({"read_mode": "legacy",
                                 "write_mode": "page_ledger_only"})
        previous = current_policy.set_mode_policy_loader(lambda: doc)
        try:
            mode = current_policy.resolve_mode()
            self.assertEqual(mode["write_mode"], "page_ledger_only")
            self.assertEqual(mode["source"], "policy")
        finally:
            current_policy.set_mode_policy_loader(previous)

    def test_out_of_closed_set_is_red(self) -> None:
        os.environ[page_policy.SESSION_MODE_ENV] = json.dumps(
            {"read_mode": "bogus", "ticket": "T-1"})
        with self.assertRaises(PageLedgerError):
            page_policy.resolve_mode()


class HalfWriteTests(EnvBase):
    """B 组：半截写——页根缺 ⇒ 动库之前红停 ⇒ 库零行（四条流各证一次）。"""

    def _enable_dual_write(self) -> None:
        os.environ[page_policy.SESSION_MODE_ENV] = json.dumps(
            {"write_mode": "dual_write", "ticket": "T-1",
             "by": "tester", "at": "2026-12-08T00:00:00Z"})

    def test_gate_page_root_missing_leaves_zero_rows(self) -> None:
        """gate 流：页根缺 ⇒ **动库之前**红停 ⇒ 库零行。

        gate 的默认账是 `core/law/gate-ledger.ndjson`（走默认账分支才双写）；本条直接
        证该流共用的前置校验（`writer.precheck_page_write`）在页根缺时红停，且**此时
        库一行未落**（零行）——这正是半截写的老形态（行先落库、页后发失败）。
        """
        self._enable_dual_write()
        os.environ.pop("SIH_LEDGER_HOME", None)
        with self.assertRaises(PageLedgerError):
            page_writer.precheck_page_write()
        # 库零行：前置校验红停时还没动过库。
        self.assertFalse(self.db.exists() and self._db_rows() > 0)

    def test_lease_page_root_missing_leaves_zero_rows(self) -> None:
        self._enable_dual_write()
        os.environ.pop("SIH_LEDGER_HOME", None)
        policy = lease_mod.load_policy(REPO / "core" / "law" / "lease-policy.toml")
        # 仓内路径 ⇒ 走 canonical 账（SQLite 流）分支，即双写分支。
        db = REPO / "experiments" / "rigs" / "redesign-2026-12-05" / \
            "ledger-mode-20261208" / "tmp-tests" / f"lease-{self.root.name}.sqlite"
        draft = {"lease_id": "L1", "event": "sealed", "ts": "2026-12-08T00:00:00Z",
                 "branch": "b", "base_commit": "0" * 40, "worktree": "", "holder": "t",
                 "sealed_at": "2026-12-08T00:00:00Z", "run_id": "r1", "note": "n"}
        try:
            with self.assertRaises(Exception):
                lease_mod.append_event(draft, db, policy)
            # 库零行：前置校验红停时还没动过库。
            self.assertFalse(db.exists() and self._db_rows_at(db) > 0)
        finally:
            for suffix in ("", "-wal", "-shm"):
                Path(str(db) + suffix).unlink(missing_ok=True)

    def test_taskbook_page_root_missing_leaves_zero_rows(self) -> None:
        self._enable_dual_write()
        os.environ.pop("SIH_LEDGER_HOME", None)
        policy = taskbook_mod.load_policy(REPO / "core" / "law" / "taskbook-policy.toml")
        # 仓内默认运行账路径 ⇒ 走 SQLite 流 taskbook-runs 分支，即双写分支。
        default_runs = REPO / str(policy["runs"]["path"])
        row = {field: "" for field in policy["runs"]["fields"]}
        row.update({"run_id": "r1", "event": "dispatched", "ts": "2026-12-08T00:00:00Z",
                    "spec_sha256": "f" * 64, "branch": "b", "worktree": "",
                    "backend": "local", "seat": "G", "session_pid": 0, "output_file": "",
                    "note": "n"})
        before = self._db_rows_at(default_runs)
        with self.assertRaises(Exception):
            taskbook_mod.append_run_event(row, default_runs, policy)
        # 库零行：前置校验红停时还没动过库（默认账行数不增）。
        self.assertEqual(self._db_rows_at(default_runs), before)

    def test_signoff_page_root_missing_leaves_zero_lines(self) -> None:
        self._enable_dual_write()
        os.environ.pop("SIH_LEDGER_HOME", None)
        ledger = self.root / "signoffs.ndjson"
        with self.assertRaises(Exception):
            signoff_mod._append_event(ledger, {"kind": "human_signed", "fid": "f1",
                                               "actor": "moc", "decision": "sign"})
        self.assertFalse(ledger.exists() and ledger.read_text(encoding="utf-8").strip())


class ReadWithoutWriteAuthTests(EnvBase):
    """C 组：读要写授权旗——没设写授权旗也能读旧库（只读连接不建表）。"""

    def test_read_only_connection_reads_existing_db(self) -> None:
        self._seed_db()
        policy = ledgerdb.load_policy()
        # 只读连接（read_only=True）：走只读输入围栏，不建表不升级，只读得到行。
        conn = ledgerdb.connect(self.db, policy, read_only=True)
        try:
            # 读面语义：只核验结构在位，不建表不升级（R97.5②）。
            ledgerdb.init_db(conn, for_write=False)
            self.assertEqual(ledgerdb.count_events(conn), 1)
        finally:
            conn.close()

    def test_read_only_connection_missing_table_is_red(self) -> None:
        sqlite3.connect(self.db).close()     # 空库：缺表
        policy = ledgerdb.load_policy()
        conn = ledgerdb.connect(self.db, policy, read_only=True)
        try:
            with self.assertRaises(ledgerdb.LedgerError):
                ledgerdb.init_db(conn, for_write=False)
        finally:
            conn.close()


class RetiredDbWriteTests(EnvBase):
    """D 组：退役库不许写。"""

    def test_write_to_retired_db_is_red(self) -> None:
        self._seed_db()
        marker = Path(str(self.db) + ".retired")
        marker.write_text(json.dumps({"retired": True, "at": "2026-12-08T00:00:00Z"}),
                          encoding="utf-8")
        conn = ledgerdb.connect(self.db, ledgerdb.load_policy())
        try:
            with self.assertRaises(ledgerdb.LedgerError) as ctx:
                ledgerdb.append_event(conn, "gate", "gate_run", "x",
                                      {"commit": "0" * 40}, ts="2026-12-08T00:00:00Z")
            self.assertIn("退役", str(ctx.exception))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
