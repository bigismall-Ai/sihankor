#!/usr/bin/env python3
"""B-02 根因考题面（test_page_ledger_archive_candidates）——**两份**档案候选面补全。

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

**两份候选面（2c 批 Lead 复审抓的遗漏）**：B-02 的第一修只补了读投影
（`archive_read._candidate_directories`）；CLI 里还住着**第二份**独立实现
（`cli._archive_candidates`），它只扫「显式 --archive／旧库同目录／页根**上一级**」——
于是 `reconcile`／`verify` 不带 `--archive` 时仍找不到页根里的现行档案。本件第五组
（`CliReconcileTest`）**真跑 CLI 子进程**钉这一条：真摆法＋不传 `--archive` → 必须绿。
两份候选面现在同一出处（CLI 直接复用 `archive_read._candidate_directories`）。

**双向留证**：本件在旧代码（`git show d5f30c89:py/page_ledger/archive_read.py`）上
必红、在新代码上必绿——读数两次都留（见 line-a/DONE.md 的 F3 段）。

跑法（从 runtime 目录）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import sys
import tempfile
import unittest
from pathlib import Path


from page_ledger import archive_read, writer  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)

# 页时间戳相对现在取（B023：既有时间炸弹拆除——夹具原写死 2026-12-07T00:00:00Z，
# 在途批普查按墙钟判「最新页距今超 [pending].max_age_hours 即过期」，48 小时一过
# 三例必红、且越放越红；语义不变＝在途批未过期，断言一字不动）。
TS = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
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

    def _write_minimal_old_db(self, legacy_records: list[dict]) -> None:
        """铺旧库：行内容与档案里的**冻结前**行逐条同字节（reconcile 要对表）。

        为什么必须同字节：cutover 水位是「冻结那一刻旧库长什么样」的承诺——旧库缺行或
        改行，reconcile 必报「档案面条数不符」。本考题要对的是候选面，不是水位，所以旧库
        按水位真铺。
        """
        import sqlite3
        self.db.parent.mkdir(parents=True, exist_ok=True)
        if self.db.exists():
            self.db.unlink()
        conn = sqlite3.connect(str(self.db))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT,"
                " ts TEXT NOT NULL, stream TEXT NOT NULL, kind TEXT NOT NULL,"
                " entity_key TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,"
                " prev_hash TEXT NOT NULL, hash TEXT NOT NULL,"
                " origin TEXT NOT NULL DEFAULT 'live', legacy_line INTEGER,"
                " dedup_key TEXT, recovery_generation INTEGER NOT NULL DEFAULT 0)")
            for record in sorted(legacy_records, key=lambda r: (r["stream"], r["seq"])):
                conn.execute(
                    "INSERT INTO events (ts, stream, kind, entity_key, payload, prev_hash,"
                    " hash, origin, legacy_line) VALUES (?,?,?,?,?,?,?,?,?)",
                    (record["ts"], record["stream"], record["kind"],
                     record["entity_key"],
                     json.dumps(record["payload"], ensure_ascii=False, sort_keys=True),
                     str(record.get("prev_hash") or ""), record["hash"],
                     record["origin"], record["seq"]))
            conn.commit()
        finally:
            conn.close()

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
        """旧档案放库位（冻结前每流 1 行），现行档案放页根（冻结时每流 2 行）。

        **seq 口径按真库**：旧库的 seq 是全库单调（`ledger_state.seq_high_water`），
        不是每流从 1 起——cutover 水位的 `max_seq` 是**全库**序号，档案面按
        「seq ≤ max_seq 且属本流」切。若数据按每流从 1 起造，水位线会把别的流的行
        切进来（本考题第一版就这么错过：lease／taskbook 报「条数不符」）。
        故这里按流顺序发全局序号：gate 1,2／lease 3,4／taskbook 5,6。
        """
        legacy_records = []
        frozen_records = []
        next_seq = 1
        for stream in STREAMS:
            legacy_records.append(_record(stream, next_seq, "legacy"))
            next_seq += 1
            frozen_records.append(_record(stream, next_seq, "legacy"))
            next_seq += 1
        # 旧库本体（CLI 的 --db 面要求「现存旧库文件」，不凭空建库）——按**冻结水位**真铺：
        #   水位是「冻结那一刻旧库含 seq ≤ max_seq 的全部行」的承诺，缺行必报「条数不符」。
        self._write_minimal_old_db(legacy_records + frozen_records)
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


class CliReconcileTest(ProductionLayoutBase):
    """五：**CLI 的 reconcile／verify**（真子进程，不传 `--archive`）按生产摆法必须绿。

    这是 Lead 复审抓的遗漏的钉面：B-02 第一修只补了读函数，CLI 那份独立候选面还缺
    「页根自己的 archive/」——于是 `reconcile` 不带 `--archive` 时报「档案哈希不符
    （候选里只有旧库同级 archive）」。
    """

    def _run_cli(self, argv: list[str]) -> tuple[int, dict]:
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(self.tmp / "home"),
            "TMPDIR": str(self.tmp / "tmp"),
            "PYTHONPATH": str(PATHS.get("toolkit_devices")),
            "PYTHONDONTWRITEBYTECODE": "1",
            # 库路走显式旧库；写授权照旧给（reconcile 是读，但底座开库策略要求齐备）
            "SIH_LEDGER_DB": str(self.db),
            "SIH_LEDGER_WRITE_AUTHORIZED": "1",
        }
        for name in ("home", "tmp"):
            (self.tmp / name).mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "page_ledger.cli", *argv],
            capture_output=True, text=True, env=env, cwd=str(REPO))
        lines = [line for line in proc.stdout.splitlines() if line.strip()]
        try:
            payload = json.loads(lines[-1])
        except (IndexError, json.JSONDecodeError):
            self.fail(f"CLI 输出末行不是 JSON：stdout={proc.stdout[-500:]!r}\n"
                      f"stderr={proc.stderr[-500:]!r}")
        return proc.returncode, payload

    def test_reconcile_without_archive_is_green_in_production_layout(self):
        self._seed()
        # 不传 --require-checkpoint：本夹具刻意只有 cutover 页（无检查点页），本考题钉的是
        #   **候选面**（不带 --archive 能不能找到页根里的现行档案），不是检查点覆盖。
        code, payload = self._run_cli([
            "reconcile", "--root", str(self.root), "--db", str(self.db),
            "--streams", "gate,lease,taskbook",
        ])
        detail = payload["detail"]
        self.assertEqual(payload["status"], "ok",
                         f"reconcile 不带 --archive 必须绿：{json.dumps(detail, ensure_ascii=False)[:600]}")
        self.assertEqual(detail["problems"], [], "problems 必须为空")
        self.assertEqual(detail["archive_check"]["state"], "ok",
                         "档案锚必须 resolved（页根里的现行档案被候选面看见）")

    def test_reconcile_with_archive_still_green(self):
        """显式传候选面也不许反向坏（旧口径照旧可用）。"""
        fixture = self._seed()
        code, payload = self._run_cli([
            "reconcile", "--root", str(self.root), "--db", str(self.db),
            "--archive", str(fixture["current_path"]),
        ])
        self.assertEqual(payload["status"], "ok")

    def test_verify_without_archive_is_green_in_production_layout(self):
        self._seed()
        code, payload = self._run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(payload["status"], "ok",
                         f"verify 不带 --archive 必须绿：{json.dumps(payload['detail'], ensure_ascii=False)[:600]}")

    def test_cli_candidates_match_read_projection_order(self):
        """两份候选面同一出处：CLI 的目录序必须与 archive_read 的口径一致。"""
        from page_ledger import cli as cli_mod
        self._seed()
        candidates = cli_mod._archive_candidates(self.root, self.db, [])
        expected_dirs = archive_read._candidate_directories(self.root, self.db)
        seen_dirs = [Path(item).parent for item in candidates]
        # CLI 只扫**在盘**的候选目录（不在盘的不装假候选）；本夹具「页根上一级」刻意不放
        #   archive/，故比的是「在盘候选」与同口径的前缀。
        expected_existing = [d for d in expected_dirs if d.is_dir()]
        self.assertEqual(sorted(set(seen_dirs)), sorted(set(expected_existing)),
                         "CLI 候选目录集必须与 archive_read 同口径（在盘的那些）")
        self.assertEqual(seen_dirs[:len(expected_existing)], expected_existing,
                         "CLI 候选目录序必须与 archive_read 同口径")
        self.assertIn(str(self.current_archive_dir / "frozen.ndjson"), candidates,
                      "CLI 候选面必须看见页根自己的 archive/")


if __name__ == "__main__":
    unittest.main()
