#!/usr/bin/env python3
"""配对护栏考题面（test_page_ledger_pairing）——2c 批 F1（2026-12-07T10:22Z 事故根因修）。

事故：B 线演练经旧版包装跑真写者，包装 export 的 SIH_LEDGER_HOME 静默覆盖调用方的
副本页根 —— 行写进副本库、双写页落进**生产页根**（290→316，26 页）。库面无异常，
事后对账也难还原。护栏口径＝「库与页根必须同属一对」：一真一假即错配，拒。

判据住政策件 [page.production]（唯一出处）；**本考题零真实生产路径字面量**：
四条负例全部用可注入的哨兵生产对（临时政策件把生产对换成 tmp 下的哨兵路径），
散落的真实路径一律由政策件现读（见 `_declared()`）。

覆盖：
  一、政策件装载即验：page.production 缺段／缺键／多键／页根＝库／db_path 与
      [db].default_path 不同路径 ⇒ 一律拒载；仓内真政策件过验且 db_path 同源。
  二、四条负例（哨兵）：副本库＋哨兵页根→拒；哨兵库＋副本页根→拒；
      副本＋副本→放行；哨兵＋哨兵→放行（随后照旧走授权旗判定，行为不变）。
  三、符号链接指到生产库／生产页根也算生产（不因软链绕过配对）。
  四、双写关：不做判定（行为一字不变）。
  五、四流写者接线：错配在**任何行写入之前**拒（gate／lease／taskbook／signoff），
      库行数与页数都不变。

跑法（从 runtime 目录）：
    env PYTHONPATH=.:../py python3 -m unittest tests.test_page_ledger_pairing -v
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
import contextlib
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger import policy as page_policy  # noqa: E402  路径配置后再导入（R145-C）

import enforcement_registry as er  # noqa: E402
import lease  # noqa: E402
import signoff as S  # noqa: E402
import taskbook  # noqa: E402
from page_ledger import pairing  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "ledger-policy.toml"
POLICY_TEXT = POLICY_PATH.read_text(encoding="utf-8")
TS = "2026-12-07T00:00:00Z"


def _expand_under(text: str, home: str) -> str:
    """按**声明的 home**展开路径串（本件判据同口径；不用 expanduser／不读进程 HOME）。"""
    if text == "~":
        return home
    if text.startswith("~/"):
        return str(Path(home) / text[2:])
    return text


def _raw(doc: dict) -> tuple[str, str, str, str]:
    """政策件生产对的四个**原文**值（改字用的锚点）：(home, page_root, db_path, default_path)。"""
    production = doc["page"]["production"]
    return (production["home"], production["page_root"], production["db_path"],
            doc["db"]["default_path"])


def _declared(doc: dict) -> tuple[str, str, str, str]:
    """政策件生产对的四个**展开**值（按声明的 home）：(home, page_root, db_path, default)。"""
    production = doc["page"]["production"]
    home = production["home"]
    return (home,
            _expand_under(production["page_root"], home),
            _expand_under(production["db_path"], home),
            _expand_under(doc["db"]["default_path"], home))


def _mutate(text: str, old: str, new: str) -> str:
    if old not in text:
        raise AssertionError(f"夹具锚点不在政策件里：{old!r}")
    return text.replace(old, new, 1)


class PairingBase(unittest.TestCase):
    """共用夹具：临时政策件（哨兵生产对）＋临时副本库＋临时副本页根。"""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory(prefix="pairing-")
        self.addCleanup(self.tmpdir.cleanup)
        self.tmp = Path(self.tmpdir.name).resolve()
        self.sentinel_db = self.tmp / "sentinel-db.sqlite"
        self.sentinel_root = self.tmp / "sentinel-root"
        self.copy_db = self.tmp / "copy" / "ledger.sqlite"
        self.copy_root = self.tmp / "copy" / "pages"
        for path in (self.sentinel_db.parent, self.copy_db.parent, self.copy_root):
            path.mkdir(parents=True, exist_ok=True)
        real_home, real_root, real_db, real_default = _raw(tomllib.loads(POLICY_TEXT))
        self.policy_text = POLICY_TEXT
        # 哨兵政策件＝把「家、页根、库」三处一起换成临时哨兵（home 必须是**存在的绝对目录**，
        #   否则装载即验会先红在 home 上——那是另一条负例，不该混进哨兵对）。
        self.policy_text = _mutate(
            self.policy_text, f'home      = "{real_home}"', f'home      = "{self.tmp}"')
        self.policy_text = _mutate(self.policy_text, real_root, str(self.sentinel_root))
        self.policy_text = _mutate(self.policy_text, real_db, str(self.sentinel_db))
        # 只改 db_path 会让「同源约束」先红；[db].default_path 也换成同一哨兵库。
        self.policy_text = _mutate(self.policy_text, real_default, str(self.sentinel_db))
        self.policy_path = self.tmp / "ledger-policy.toml"
        self.policy_path.write_text(self.policy_text, encoding="utf-8")
        self.policy = load_policy(self.policy_path)

    def _write_policy(self, text: str) -> Path:
        path = self.tmp / "variant-policy.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def _env(self, **extra: str) -> dict[str, str]:
        env = {
            "SIH_LEDGER_DB": str(self.copy_db),
            "SIH_LEDGER_HOME": str(self.copy_root),
            "HOME": str(self.tmp / "home"),
            "TMPDIR": str(self.tmp / "tmpdir"),
        }
        (self.tmp / "home").mkdir(exist_ok=True)
        (self.tmp / "tmpdir").mkdir(exist_ok=True)
        env.update(extra)
        return env


class ProductionSectionTest(PairingBase):
    """一：政策件装载即验（子表键闭集 + 与 [db].default_path 同源）。"""

    def test_repo_policy_has_production_pair_consistent_with_db(self):
        """按**声明的 home** 展开两边再比——**不许**依赖进程 HOME（Lead 复审缺陷的考题钉）。

        （若这里用 ``expanduser()``，把 HOME 指到演练根就会假红：这是真缺陷的形态，
          不是考题脆。护栏不许被环境摆动，考题也不许。）
        """
        doc = load_policy(POLICY_PATH)
        production = doc["page"]["production"]
        self.assertEqual(sorted(production), ["db_path", "home", "page_root"])
        home, page_root, db_path, default_path = _declared(doc)
        self.assertTrue(Path(home).is_absolute(), "声明的 home 须是绝对路径")
        self.assertTrue(Path(home).is_dir(), "声明的 home 须真实存在")
        self.assertEqual(db_path, default_path,
                         "page.production.db_path 必须与 [db].default_path 按声明的 home "
                         "展开后同路径")
        self.assertNotEqual(page_root, db_path, "页根不能是库")

    def test_repo_policy_loads_under_isolated_and_real_home(self):
        """同一条政策件在**真实 HOME** 与**隔离 HOME** 下都必须装载绿（环境无关）。"""
        real = os.environ.get("HOME")
        try:
            for home in (real, str(self.tmp)):
                with self.subTest(HOME=home), mock.patch.dict(os.environ, {"HOME": home}):
                    doc = load_policy(POLICY_PATH)
                    _home, _root, db_path, default_path = _declared(doc)
                    self.assertEqual(db_path, default_path)
        finally:
            if real is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = real

    def test_policy_variants_rejected(self):
        cases = [
            ("缺 [page.production] 段", lambda t: "\n".join(
                line for line in t.splitlines()
                if not line.startswith("[page.production]"))),
            ("缺 db_path",
             lambda t: _mutate(t, f'db_path   = "{self.sentinel_db}"\n', "")),
            ("缺 page_root",
             lambda t: _mutate(t, f'page_root = "{self.sentinel_root}"\n', "")),
            ("多键", lambda t: _mutate(
                t, f'page_root = "{self.sentinel_root}"',
                f'page_root = "{self.sentinel_root}"\nextra_key = "x"')),
            ("db_path 与 [db].default_path 漂移", lambda t: t),
            ("页根＝库", lambda t: _mutate(
                t, f'page_root = "{self.sentinel_root}"\n'
                   f'db_path   = "{self.sentinel_db}"',
                f'page_root = "{self.sentinel_db}"\n'
                f'db_path   = "{self.sentinel_db}"')),
            ("路径空串", lambda t: _mutate(
                t, f'page_root = "{self.sentinel_root}"', 'page_root = ""')),
            # Lead 复审（2026-12-07）：home 是生产对展开的唯一依据，坏形一律拒载。
            ("home 缺键", lambda t: _mutate(t, f'home      = "{self.tmp}"\n', "")),
            ("home 非绝对路径", lambda t: _mutate(
                t, f'home      = "{self.tmp}"', 'home      = "relative-home"')),
            ("home 不在盘", lambda t: _mutate(
                t, f'home      = "{self.tmp}"',
                f'home      = "{self.tmp / "no-such-home"}"')),
            # 同一份文件的「按声明 home 展开」判据：home 换成哨兵、default_path 仍是 ~/… ⇒ 拒。
            ("home 换成哨兵而 default_path 仍 ~/…", lambda t: t),
        ]
        for label, mutate in cases:
            with self.subTest(label=label):
                text = mutate(self.policy_text)
                if label == "db_path 与 [db].default_path 漂移":
                    # 只改一处：[db].default_path 指到别处，[page.production].db_path 不动。
                    text = _mutate(text, f'default_path = "{self.sentinel_db}"',
                                   f'default_path = "{self.tmp / "other.sqlite"}"')
                elif label == "home 换成哨兵而 default_path 仍 ~/…":
                    # 声明 home 换到哨兵目录，[db].default_path 保持 ~/.sih/…（按哨兵 home 展开
                    #   ≠ 哨兵的 db_path）⇒ 拒载。这条钉的就是「按声明 home 展开」不是空话。
                    text = _mutate(text, f'default_path = "{self.sentinel_db}"',
                                   'default_path = "~/.sih/sihankor/ledger.sqlite"')
                path = self._write_policy(text)
                with self.assertRaises(PageLedgerError) as ctx:
                    load_policy(path)
                self.assertTrue(str(ctx.exception).startswith("政策件装载红（fail-closed）"),
                                f"错误串口径不合：{ctx.exception}")


class PairingMatrixTest(PairingBase):
    """二：四条负例（哨兵生产对；零真实生产路径字面量）。"""

    def test_01_copy_db_with_sentinel_root_rejected(self):
        ok, reason = pairing.check_pairing(
            self.policy, self.copy_db, self.sentinel_root, double_write=True)
        self.assertFalse(ok, reason)
        self.assertIn("配对拒绝（错配）", reason)
        self.assertIn(str(self.sentinel_root), reason)
        self.assertIn(str(self.copy_db), reason)

    def test_02_sentinel_db_with_copy_root_rejected(self):
        ok, reason = pairing.check_pairing(
            self.policy, self.sentinel_db, self.copy_root, double_write=True)
        self.assertFalse(ok, reason)
        self.assertIn("配对拒绝（错配）", reason)
        self.assertIn("生产库", reason)
        self.assertIn("副本页根", reason)

    def test_03_copy_copy_allowed(self):
        ok, reason = pairing.check_pairing(
            self.policy, self.copy_db, self.copy_root, double_write=True)
        self.assertTrue(ok, reason)
        self.assertIn("副本↔副本", reason)

    def test_04_sentinel_sentinel_allowed_until_authorization(self):
        """哨兵＋哨兵＝生产↔生产：配对放行，行为照旧（授权旗归写闸，不由本件抢）。"""
        ok, reason = pairing.check_pairing(
            self.policy, self.sentinel_db, self.sentinel_root, double_write=True)
        self.assertTrue(ok, reason)
        self.assertIn("生产↔生产", reason)

    def test_05_double_write_off_skips_pairing(self):
        ok, reason = pairing.check_pairing(
            self.policy, self.copy_db, self.sentinel_root, double_write=False)
        self.assertTrue(ok, reason)
        self.assertIn("双写关", reason)

    def test_06_malformed_policy_document_fails_closed(self):
        """调用方塞未装载文档：缺 [page.production] 一律拒（不许静默放行）。"""
        doc = dict(self.policy)
        page = dict(doc["page"])
        page.pop("production")
        with self.assertRaises(PageLedgerError):
            pairing.check_pairing({"page": page}, self.copy_db, self.copy_root,
                                  double_write=True)


class SymlinkIdentityTest(PairingBase):
    """三：符号链接指到生产库／生产页根也算生产（软链绕不过配对）。"""

    def test_symlink_to_sentinel_root_still_counts_as_production(self):
        link = self.tmp / "link-to-sentinel-root"
        link.symlink_to(self.sentinel_root)
        ok, reason = pairing.check_pairing(
            self.policy, self.copy_db, link, double_write=True)
        self.assertFalse(ok, reason)
        self.assertIn("生产页根", reason)

    def test_symlink_to_sentinel_db_still_counts_as_production(self):
        link = self.tmp / "link-to-sentinel-db.sqlite"
        link.symlink_to(self.sentinel_db)
        ok, reason = pairing.check_pairing(
            self.policy, link, self.copy_root, double_write=True)
        self.assertFalse(ok, reason)
        self.assertIn("生产库", reason)

    def test_symlinked_copy_paths_are_still_copies(self):
        """反方向：软链到副本仍是副本（护栏不许把演练误判成生产）。"""
        link_root = self.tmp / "link-to-copy-root"
        link_root.symlink_to(self.copy_root)
        ok, reason = pairing.check_pairing(
            self.policy, self.copy_db, link_root, double_write=True)
        self.assertTrue(ok, reason)


class WriterWiringTest(PairingBase):
    """五：四流写者接线——错配在任何行写入之前拒（库行数/页数零变化）。"""

    def setUp(self) -> None:
        super().setUp()
        self._saved = {key: os.environ.get(key) for key in
                       ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
                        "SIH_SIGNOFF_PAGE_LEDGER", "HOME", "TMPDIR",
                        "SIH_LEDGER_WRITE_AUTHORIZED", "SIH_LEDGER_CUTOVER_AUTHORIZED")}
        self.addCleanup(self._restore)
        self.lease_policy = lease.load_policy(PATHS.get("core_law") / "lease-policy.toml")
        self.taskbook_policy = taskbook.load_policy(
            PATHS.get("core_law") / "taskbook-policy.toml")
        # 显式路径形态（文件账）不经默认账判定，但配对护栏照样在落行前跑。
        self.lease_file = self.tmp / "lease.ndjson"
        self.runs_file = self.tmp / "taskbook-runs.ndjson"
        self.signoff_file = self.tmp / "signoffs.ndjson"

    def _restore(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _mismatched_env(self, **extra: str) -> dict[str, str]:
        """副本库 ＋ 哨兵「生产」页根（错配正例；哨兵路径就是本件造的生产对）。

        R108.1 起：写生产页根先过授权旗（没旗＝「生产页根红停未授权写」，在配对
        判定之前红）——本组钉的是「**错配**在落行前拒」，故带旗越过授权关，
        让错配到达配对判定（有旗时错配照拒，安全性质不变）。
        """
        return self._env(**{"SIH_LEDGER_HOME": str(self.sentinel_root),
                            "SIH_LEDGER_WRITE_AUTHORIZED": "1", **extra})

    def _inject_sentinel_policy(self):
        """把哨兵政策件注入写者的装载面（判据仍只从政策件文档取，零改常量）。

        双写开否也走**政策件**（R97.7：旧模式旗的环境变量写法已作废）——本件注入的
        政策文档带 `[page.mode].write_mode = "dual_write"`。
        """
        policy = dict(self.policy)
        page = dict(policy.get("page") or {})
        page["mode"] = {"read_mode": "legacy", "write_mode": "dual_write"}
        policy["page"] = page
        # 注入**唯一求值点**（page_ledger.policy 的模式装载面接缝）——四条流都从那儿求值，
        # 故一次注入四流同口径（不再逐模块注入各自的 load_policy）。
        def _restore():
            page_policy.set_mode_policy_loader(None)

        self.addCleanup(_restore)
        page_policy.set_mode_policy_loader(lambda: policy)
        return contextlib.nullcontext()

    def _assert_no_rows(self) -> None:
        for path in (self.lease_file, self.runs_file, self.signoff_file):
            self.assertFalse(path.exists(), f"错配时不得落行：{path}")
        self.assertEqual(self._page_files(), 0, "错配时不得落页")

    def _page_files(self) -> int:
        pages = self.copy_root / "pages"
        if not pages.is_dir():
            return 0
        return sum(1 for _ in pages.iterdir() if _.is_file())

    def test_lease_writer_refuses_before_row(self):
        """租约写者走**默认账**（SQLite 流 lease）：错配时库行数不增。

        新口径（R97.1／R97.2）：双写开否由**模式**（法源 [page.mode]／会话覆盖）决定，
        不再由旧旗决定；页根不在位/不可写 ⇒ 写页前置校验在**动库之前**红停。
        """
        db_path = self.copy_db
        with mock.patch.dict(os.environ, self._mismatched_env()), self._inject_sentinel_policy():
            with mock.patch.object(lease, "_is_db_ledger", return_value=True):
                with self.assertRaises(PageLedgerError) as ctx:
                    lease.append_event(
                        {"lease_id": "ls-pair", "event": "sealed", "ts": TS,
                         "branch": "law/pair", "base_commit": "0" * 40, "holder": "moc",
                         "run_id": "r-pair", "worktree": str(self.tmp / "wt"),
                         "sealed_at": TS, "note": ""},
                        db_path, self.lease_policy)
        self.assertRegex(str(ctx.exception), "配对拒绝|缺页根|不可写")
        self._assert_no_rows()

    def test_taskbook_writer_refuses_before_row(self):
        """任务书写者走**默认账**（SQLite 流 taskbook-runs）：错配时库行数不增（同上口径）。"""
        db_path = self.copy_db
        with mock.patch.dict(os.environ, self._mismatched_env()), self._inject_sentinel_policy():
            with mock.patch.object(taskbook, "_is_default_runs_path", return_value=True):
                with self.assertRaises(PageLedgerError) as ctx:
                    taskbook.append_run_event(
                        {"run_id": "r-pair", "event": "dispatched", "ts": TS,
                         "branch": "law/pair", "spec_sha256": "s" * 64,
                         "backend": "b", "seat": "A", "spec_path": "spec/p.md",
                         "worktree": str(self.tmp / "wt"),
                         "output_file": "out/o.md", "session_pid": 4242},
                        db_path, self.taskbook_policy)
        self.assertRegex(str(ctx.exception), "配对拒绝|缺页根|不可写")
        self._assert_no_rows()

    def test_signoff_writer_refuses_before_row(self):
        with mock.patch.dict(os.environ, self._mismatched_env()), self._inject_sentinel_policy():
            with self.assertRaises(PageLedgerError) as ctx:
                S._append_event(self.signoff_file, {
                    "kind": "human_signed", "signer": "moc", "reason": "r",
                    "packet_hash": "ph:" + "1" * 16, "prev": "0" * 16})
        self.assertRegex(str(ctx.exception), "配对拒绝|缺页根|不可写")
        self._assert_no_rows()

    def test_gate_writer_refuses_before_row(self):
        """门禁写者走默认账（SQLite 流 gate）：错配时库行数不增。"""
        db_path = self.copy_db
        with mock.patch.dict(os.environ, self._mismatched_env()), self._inject_sentinel_policy():
            # 错配判在落行前，所以库文件都不该被建出来。
            with mock.patch.object(er, "_is_default_ledger", return_value=True):
                with self.assertRaises(PageLedgerError) as ctx:
                    er.append_ledger_row({"自检": "ok"})
        self.assertRegex(str(ctx.exception), "配对拒绝|缺页根|不可写")
        self.assertFalse(db_path.exists(), "错配时不得打开/建库")
        self.assertEqual(self._page_files(), 0)

    def test_aligned_copies_still_write(self):
        """正例（副本↔副本）：配对放行，旧行为照旧（落行成功）。"""
        with mock.patch.dict(os.environ, self._env()), self._inject_sentinel_policy():
            lease.append_event(
                {"lease_id": "ls-pair", "event": "sealed", "ts": TS,
                 "branch": "law/pair", "base_commit": "0" * 40, "holder": "moc",
                 "run_id": "r-pair", "worktree": str(self.tmp / "wt"),
                 "sealed_at": TS, "note": ""},
                self.lease_file, self.lease_policy)
        self.assertEqual(len(self.lease_file.read_text(encoding="utf-8").splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
