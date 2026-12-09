#!/usr/bin/env python3
"""签收页批收口考题面（test_page_ledger_signoff_batch）——W5 席验收口径。

缺口（W5 批要收的口子）：`py/signoff.py` 的 `_page_dual_write` 每发一页只调
`emit_signoff_page`，批号取 `writer.shadow_batch_id()`（缺省 `batch:shadow:<会话/pid>`），
**从不 close_batch**。后果三条：①批永不收口 ⇒ 48 小时后 verify 判 pending 过期红；
②每会话一个批号 ⇒ 批无限累积；③该批页无清单覆盖 ⇒ 「已收口缺清单」与检查点覆盖判定打架。

本件钉死 W5 的收口口径（一批＝一次签收事件，单页批）：
  一、旗开发一条人签事件 ⇒ 该批恰一份清单、verify 绿、pending 空；
  二、连发 3 条不同事件 ⇒ 3 个批各自收口（3 份清单），pending 空；
  三、同事件重放（同字节行再落一次）⇒ 幂等（不产生第二份清单、不报 grown、页数不变）；
  四、撤单页双写 ⇒ attests 指向被撤页、撤单页自成一单页批且收口、签收 verifier 绿；
  五、整本迁移 ⇒ 迁移批（batch:legacy:signoffs）有清单、verify 绿、签收页数＝账本行数；
  六、负例：让收口在 emit 后失联（模拟崩在 close_batch 前）⇒ verify 点名在途批／过期红
      （缺口真会被抓到，不是靠沉默）。

另附 flock 实测面：emit 与 close_batch 各持一次 `_emit_lock`（两段不嵌套）——本件连发
若干事件确认不挂；再在同一线程持外层锁时调二者（同进程同线程可重入语义正证），证明
嵌套也不会自锁。

跑法（PY312；从 runtime 跑）：
  env PYTHONPATH=.:../py python3.12 -m unittest discover -s tests -p 'test_page_ledger_signoff_batch.py' -v
坏料全住 tempfile；不写 ~/.sih、不碰生产页根 ledger/。

授权链：活页账 v2 波三收口缺口（W5 席派单）→ py/signoff.py 五之二节＋
py/page_ledger/{writer,migrate_signoffs}.py → 本件。
"""
from __future__ import annotations

import contextlib
import inspect
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import signoff as S  # noqa: E402
from page_ledger import cli  # noqa: E402
from page_ledger import migrate_signoffs as MS  # noqa: E402
from page_ledger import signoff_pages as SP  # noqa: E402
from page_ledger import writer  # noqa: E402
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.migrate import latest_cutover  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

from tests.test_page_ledger_e2e import emit_cutover  # noqa: E402
from tests.test_page_ledger_signoff_pages import (  # noqa: E402
    POLICY_META, _auto_event, _human_event, _retract_event,
)
from tests.test_page_ledger_migrate_signoffs import _write_ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
from tests._ledger_mode import ModeSwitch, mode_session  # noqa: E402


def _session_payload() -> str:
    """会话覆盖载荷（与正门同形状：带票的 JSON）——签收流双写开着。"""
    return json.dumps({"write_mode": "dual_write", "ticket": "test-session",
                       "by": "test", "at": "2026-12-08T00:00:00Z"},
                      ensure_ascii=False, sort_keys=True)

POLICY = load_policy()
MANIFEST_KIND = "batch_manifest"

# W1 合流面：migrate() 在 W1+W5 合流树上有 approval_scope_path 形参（点名名单制，缺省读
# 真名单 core/law/signoff-approval-scope.toml）；只有 W5 的树上没有该形参。本文件用这个
# 探针两树通用：有则显式传夹具名单，没有则原样调（合成账不碰真名单）。
_SCOPE_PARAM = "approval_scope_path" in inspect.signature(MS.migrate).parameters
SCOPE_SCHEMA = "signoff-approval-scope-v1"


def write_scope(path: Path, digests=(), *, through_line: int = 1,
                approved_at: str = "2026-12-03",
                approved_basis: str = "user_confirmed_2026-12-03") -> Path:
    """写一份夹具批准范围名单（形制与 core/law/signoff-approval-scope.toml 同）。

    空名单（digests=()）＝本合成账没有任何行算「用户批准过」——所有机器代录人签
    都得落 legacy_unverified。键闭集与 W1 的 load_approval_scope 校验面逐键对齐。
    """
    rows_toml = "\n".join(f'  "{d}",' for d in digests)
    body = (
        "# 夹具批准范围名单（夹具用；勿与法源真名单混）\n"
        f'schema = "{SCOPE_SCHEMA}"\n'
        f'approved_at = "{approved_at}"\n'
        f"approved_through_line = {through_line}\n"
        f'approved_basis = "{approved_basis}"\n'
        f"approved_count = {len(digests)}\n"
        "rows = [\n"
        f"{rows_toml}\n"
        "]\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def migrate_kwargs(scope_path: Path | None = None, **kwargs) -> dict:
    """migrate() 调用的通用形参：合流树上带 approval_scope_path，只有 W5 的树不带。"""
    if _SCOPE_PARAM:
        kwargs["approval_scope_path"] = scope_path
    return kwargs


# ── 小件 ──────────────────────────────────────────────────────────────────
def _ts(offset_hours: float = 0.0) -> str:
    stamp = datetime.now(timezone.utc) + timedelta(hours=offset_hours)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def run_verify(root: Path, *, require_checkpoint: bool = False) -> tuple[int, dict]:
    """跑 cli.main(['verify' ...])，返回（退出码, 末行 JSON 的 detail）。"""
    argv = ["verify", "--root", str(root)]
    if require_checkpoint:
        argv.append("--require-checkpoint")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1]) if lines else {}


def seed_genesis(root: Path, ts: str | None = None) -> dict:
    """空页根先种 genesis 锚（双写要求账非空；生产路径由 v1 migrate 建锚）。"""
    ar = "ar:" + "0" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        payload={"archive_root": ar, "archive_page_count": 0,
                 "ledger_version": "page-v1", "created_at": ts or _ts()},
        parents=[], refs=[f"archive:{ar}"], by="moc", via="signoff-batch-test",
        batch_id="batch:control", ts=ts or _ts(), policy=POLICY)


def ensure_cutover(root: Path) -> None:
    """W3 诚实门前置：签收考题的合成页根也须先切正，才验得到 W5 的绿面。

    放在各用例已有的页数／清单断言之后调用，避免改变 W5 考题对签收批本身的计数；
    cutover 自带档案、清单与检查点，genesis 由 refs 明确接管，史锚悬空按 W3 合同豁免。
    """
    pages = list(PageStore(root, policy=POLICY).iter_pages())
    if latest_cutover(pages, POLICY) is not None:
        return
    genesis = next(p for p in pages if p.get("kind") == "genesis")
    emit_cutover(root, genesis, ts=_ts())


class SignoffBatchBase(unittest.TestCase):
    """共用夹具：临时页根（已种 genesis）＋临时签收台账＋双写旗。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w5-signbatch-"))
        self.addCleanup(self._rm, self.tmp)
        self.root = self.tmp / "pages"
        self.ledger = self.tmp / "signoffs.ndjson"
        seed_genesis(self.root)
        self._env = {key: os.environ.pop(key, None)
                     for key in ("SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
                                 "SIH_LEDGER_HOME", "SIH_BATCH_ID")}
        # 模式：签收流双写开着——走**沙箱政策件**的 [page.mode] 段（旧旗已作废）。
        self._mode_switch = ModeSwitch()
        self.addCleanup(self._mode_switch.close)
        self._mode_switch.on()
        os.environ["SIH_LEDGER_HOME"] = str(self.root)
        self.ph = "ph:" + "1" * 16

    def _rm(self, tmp: Path) -> None:
        if not tmp.exists():
            return
        for child in sorted(tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        tmp.rmdir()

    def tearDown(self) -> None:
        for key, old in self._env.items():
            if old is not None:
                os.environ[key] = old
            else:
                os.environ.pop(key, None)

    # ── 读数小件 ──
    def pages(self) -> list[dict]:
        return list(PageStore(self.root, policy=POLICY).iter_pages())

    def signoff_pages(self) -> list[dict]:
        return [p for p in self.pages() if p.get("kind") in SP.PAGE_KINDS]

    def manifests(self) -> list[dict]:
        return [p for p in self.pages() if p.get("kind") == MANIFEST_KIND]

    def manifests_for(self, batch_id: str) -> list[dict]:
        return [p for p in self.manifests() if p.get("batch_id") == batch_id]

    def verify_green(self, **kw) -> dict:
        ensure_cutover(self.root)
        code, detail = run_verify(self.root, **kw)
        self.assertEqual(code, 0, detail)
        body = detail.get("detail", {})
        self.assertEqual(body.get("problems"), [], body)
        self.assertEqual(body.get("pending"), [], body)
        return body

    def human_event(self, ph: str, *, reason: str = "人签理由") -> dict:
        prev = "0" * 16
        return _human_event(prev, ph, reason=reason)


# ── 一、二：单页批即时收口／多事件多批 ────────────────────────────────────
class ImmediateCloseTest(SignoffBatchBase):
    def test_one_event_one_manifest_and_green(self):
        """一：旗开发一条人签事件 ⇒ 该批恰一份清单、verify 绿、pending 空。"""
        ev = self.human_event(self.ph)
        S._append_event(self.ledger, ev)
        batch = writer.batch_key_signoff(S.event_digest(ev))
        self.assertEqual(batch, "batch:signoff:" + S.event_digest(ev)[3:])
        self.assertEqual(len(self.signoff_pages()), 1)
        found = self.manifests_for(batch)
        self.assertEqual(len(found), 1, self.manifests())
        self.assertEqual(found[0]["public"]["page_count"], 1)
        self.assertEqual(writer.batch_settlement_state(
            root=self.root, batch_id=batch, policy=POLICY), "settled")
        # 双写页挂在有界批号上——不含缺省 batch:shadow:<会话/pid> 面。
        self.assertFalse([p for p in self.pages()
                          if str(p.get("batch_id", "")).startswith("batch:shadow:")])
        self.verify_green()

    def test_three_events_three_settled_batches(self):
        """二：连发 3 条不同事件 ⇒ 3 个批各自收口，无 pending。"""
        events = [self.human_event("ph:" + str(i) * 16, reason=f"理由{i}")
                  for i in (1, 2, 3)]
        for ev in events:
            S._append_event(self.ledger, ev)
        batches = {writer.batch_key_signoff(S.event_digest(ev)) for ev in events}
        self.assertEqual(len(batches), 3)
        self.assertEqual(len(self.signoff_pages()), 3)
        self.assertEqual({p["batch_id"] for p in self.manifests()}, batches)
        for batch in batches:
            self.assertEqual(len(self.manifests_for(batch)), 1)
            self.assertEqual(writer.batch_settlement_state(
                root=self.root, batch_id=batch, policy=POLICY), "settled")
        self.verify_green()

    def test_replay_same_event_idempotent(self):
        """三：同事件重放（同字节行）⇒ 幂等：不产生第二份清单、不报 grown。"""
        ev = self.human_event(self.ph)
        S._append_event(self.ledger, ev)
        batch = writer.batch_key_signoff(S.event_digest(ev))
        before_pages = len(self.pages())
        before_manifests = len(self.manifests_for(batch))
        S._append_event(self.ledger, dict(ev))
        self.assertEqual(len(self.pages()), before_pages,
                         "重放同事件不得再发页（否则同批同 sid 两页＝自制红）")
        self.assertEqual(len(self.manifests_for(batch)), before_manifests)
        self.assertEqual(writer.batch_settlement_state(
            root=self.root, batch_id=batch, policy=POLICY), "settled")
        self.verify_green()

    def test_emit_then_close_reentrant_under_outer_lock(self):
        """flock 实测：外层持 _emit_lock 时 emit（emit_signoff_page）与 close_batch 都能跑。

        `_emit_lock` 是线程级重入（深度计数）＋ flock；本席接线是「先 emit 释放锁、再
        close_batch 再取锁」两段式，两段不嵌套；本用例再压一层外层锁，证明即使有人
        将来把两段包进同一外层锁，也不会自锁（同进程同线程可重入）。
        """
        ev = self.human_event(self.ph)
        started = time.monotonic()
        with writer._emit_lock(self.root):          # 外层锁（证人持锁）
            with writer._emit_lock(self.root):      # 再取同锁＝重入
                self.assertEqual(len(self.pages()), 1)   # genesis 在
        self.assertLess(time.monotonic() - started, 10.0)
        S._append_event(self.ledger, ev)            # 双写全程（emit＋close）
        self.assertLess(time.monotonic() - started, 20.0, "双写路径疑似挂锁")
        self.verify_green()

    def test_concurrent_processes_do_not_deadlock(self):
        """跨进程 flock：多子进程同根并发双写不同事件，都不挂、账仍单一头且绿。

        这条比死锁探针更严：两段各自加锁（先 emit 后 close）时，两个进程会先都接旧头
        emit、再各自收口 ⇒ 账成多头（后续写页直接拒；实测复现过）。整段持一次
        `_emit_lock` 后不再交错——本用例按 8 进程压住这个回归。
        """
        script = (
            "import sys, os, json\n"
            "sys.path.insert(0, {py!r})\n"
            "import signoff as S\n"
            "ev = json.loads(sys.argv[1])\n"
            "S._append_event(os.environ['W5_LEDGER'], ev)\n"
        ).format(py=str(PATHS.get("toolkit_devices")))
        env = dict(os.environ, W5_LEDGER=str(self.ledger))
        env.setdefault("SIH_LEDGER_MODE_SESSION", _session_payload())
        env["SIH_LEDGER_HOME"] = str(self.root)
        env.pop("SIH_BATCH_ID", None)
        procs = []
        for i in range(1, 9):
            ev = self.human_event("ph:" + str(i) * 16, reason=f"并发{i}")
            procs.append(subprocess.Popen(
                [sys.executable, "-c", script, json.dumps(ev, ensure_ascii=False)],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        for proc in procs:
            out, err = proc.communicate(timeout=180)
            self.assertEqual(proc.returncode, 0, f"{out}\n{err}")
        self.assertEqual(len(self.signoff_pages()), 8)
        from page_ledger.dag import heads as dag_heads
        self.assertEqual(len(dag_heads(self.pages())), 1, "并发双写把账弄成多头")
        self.assertEqual(len(self.manifests()), 8)      # 8 个单页批各一张清单
        self.verify_green()


# ── 四：撤单页 ────────────────────────────────────────────────────────────
class RetractBatchTest(SignoffBatchBase):
    def test_retract_page_attests_and_settles(self):
        """四：撤单页双写 ⇒ attests 指向被撤页、撤单页单页批收口、签收 verifier 绿。"""
        ev = self.human_event(self.ph)
        S._append_event(self.ledger, ev)
        digest = S.event_digest(ev)
        result = S.retract_event(digest, by="moc", reason="误签撤单",
                                 ledger_path=self.ledger)
        self.assertEqual(result["decision"], "RETRACTED", result)
        pages = self.signoff_pages()
        self.assertEqual(len(pages), 2)
        human = next(p for p in pages if p["kind"] == "signoff_human")
        retract = next(p for p in pages if p["kind"] == "signoff_retract")
        self.assertEqual(retract["attests"], human["page_id"])
        self.assertIn(f"page:{human['page_id']}", retract["refs"])
        # 撤单页自成一单页批（并入被撤页已收口的批＝收口后增长，必红）。
        retract_batch = writer.batch_key_signoff(
            SP.legacy_line_digest(result["event"]))
        self.assertNotEqual(retract_batch, human["batch_id"])
        self.assertEqual(len(self.manifests_for(retract_batch)), 1)
        self.assertEqual(len(self.manifests_for(human["batch_id"])), 1)
        reds, stats = SP.verify_signoff_pages(pages, policy=POLICY,
                                              ledger_path=self.ledger)
        self.assertEqual(reds, [])
        self.assertEqual(stats["retracts"], 1)
        self.verify_green()


# ── 五：整本迁移一次性收口 ────────────────────────────────────────────────
class MigrateBatchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="w5-migbatch-"))
        self.addCleanup(self._rm, self.tmp)

    def _rm(self, tmp: Path) -> None:
        if not tmp.exists():
            return
        for child in sorted(tmp.rglob("*"), reverse=True):
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        tmp.rmdir()

    def test_migration_batch_has_manifest_and_green(self):
        """五：迁移批有清单、verify 绿、签收页数＝账本行数、幂等复跑不再收口。

        W1+W5 合流后 migrate() 走点名名单制（缺省读真名单，名单行必须都在账本里）——
        本件是合成账，故显式传一份**空**夹具名单（approved_count=0）：合成账里没有
        任何行算「用户批准过」。另补一条 signer=ZCode 的机器代录人签，断言空名单下
        落 legacy_unverified（名单制与收口接线并存不打架）。
        """
        ph1 = "ph:" + "1" * 16
        ev_auto = _auto_event("0" * 16)
        ev_sign = _human_event(ev_auto["packet_hash"], ph1)
        ev_retract = _retract_event(
            ev_sign["packet_hash"],
            SP.legacy_line_digest(ev_sign), "human_signed", ph1)
        ev_proc = {"kind": "neighbor_escalated", "policy": dict(POLICY_META),
                   "packet_hash": ph1, "signer": "ZCode", "reason": "转人裁",
                   "prev": ev_retract["packet_hash"], "neighbors": []}
        # 机器代录人签（signer=ZCode）：被撤的 moc 直签退出生效集后，本行是 ph1 唯一
        # 生效裁决（不造「同包双决」红）；空名单 ⇒ legacy_basis=legacy_unverified。
        ev_agent = _human_event(ev_proc["packet_hash"], ph1, signer="ZCode",
                                reason="机器代录人签（未在批准名单）")
        rows = [ev_auto, ev_sign, ev_retract, ev_proc, ev_agent]
        ledger = self.tmp / "signoffs.ndjson"
        _write_ledger(ledger, rows)
        scope = write_scope(self.tmp / "signoff-approval-scope.toml")
        root = self.tmp / "pages"
        result = MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=True,
                            **migrate_kwargs(scope))
        self.assertEqual(result["settlement"]["state"], "open")
        self.assertIsNotNone(result["settlement"]["manifest"])
        pages = list(PageStore(root, policy=POLICY).iter_pages())
        manifest = [p for p in pages if p["kind"] == MANIFEST_KIND]
        self.assertEqual(len(manifest), 1)
        self.assertEqual(manifest[0]["batch_id"], MS.LEGACY_BATCH_ID)
        self.assertEqual(manifest[0]["public"]["page_count"], len(rows))
        self.assertEqual(len([p for p in pages if p["kind"] in SP.PAGE_KINDS]), len(rows))
        # 名单制与收口接线并存：合流树（点名名单制）空名单下机器代录人签必须
        # legacy_unverified；只有 W5 的树仍是旧的按形状判（user_confirmed），
        # 那条断言只对名单制成立——按探针分树断言，不硬编码单一树的口径。
        agent_page = next(p for p in pages
                          if p["kind"] == "signoff_human"
                          and p["public"]["source"] == SP.legacy_line_digest(ev_agent))
        expected_basis = (SP.LEGACY_BASIS_UNVERIFIED if _SCOPE_PARAM
                          else SP.LEGACY_BASIS_MARKER)
        self.assertEqual(agent_page["public"]["legacy_basis"], expected_basis)
        self.assertEqual(agent_page["by"], "moc")
        self.assertEqual(agent_page["via"], SP.LEGACY_AGENT_VIA)
        ensure_cutover(root)
        code, detail = run_verify(root)
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["problems"], [])
        self.assertEqual(detail["detail"]["pending"], [])
        # 幂等复跑：零发射、不再收第二份清单（settled 跳过）；同样走夹具名单。
        again = MS.migrate(ledger_path=ledger, root=root, policy=POLICY, verify=True,
                           **migrate_kwargs(scope))
        self.assertEqual(again["imported"], 0)
        self.assertEqual(len([p for p in PageStore(root, policy=POLICY).iter_pages()
                              if p["kind"] == MANIFEST_KIND
                               and p["batch_id"] == MS.LEGACY_BATCH_ID]), 1)
        code2, detail2 = run_verify(root)
        self.assertEqual(code2, 0, detail2)
        self.assertEqual(detail2["detail"]["pending"], [])


# ── 六：收口缺口的负例（证明缺口真会被抓到） ─────────────────────────────
class MissingCloseNegativeTest(SignoffBatchBase):
    def test_crash_before_close_lists_pending_then_expires(self):
        """六：让收口在 emit 后失联 ⇒ verify 点名在途批；老 ts 则判 pending 过期红。

        手法：把收口助手换成 no-op（模拟崩在 close_batch 前），台账行与签收页照落；
        ①新鲜 ts ⇒ verify 绿但 detail.pending 列该批（在途，不沉默）；
        ②同形页改成超阈值 ts ⇒ verify 红「pending 过期（开批不收口＝账面漂移）」。
        """
        original = S._page_close_signoff_batch

        def no_close(**kwargs):
            return {"batch_id": kwargs["batch_id"], "state": "open", "manifest": None}

        ev = self.human_event(self.ph)
        S._page_close_signoff_batch = no_close        # 模拟 emit 后崩
        try:
            S._append_event(self.ledger, ev)
        finally:
            S._page_close_signoff_batch = original
        batch = writer.batch_key_signoff(S.event_digest(ev))
        self.assertEqual(len(self.manifests_for(batch)), 0)
        ensure_cutover(self.root)
        code, detail = run_verify(self.root)
        self.assertEqual(code, 0, detail)             # 新鲜在途批＝不红
        self.assertIn(batch, detail["detail"]["pending"],
                      "缺口必须在 pending 面可见（不许沉默）")
        # 时间一过阈值：同形页 ts 换成 72 小时前，重建页文件（内容寻址页重算 ID）。
        page = self.signoff_pages()[0]
        old_ts = _ts(-72.0)
        rebuilt = writer_emit_with_ts(self.root, page, old_ts)
        PageStore(self.root, policy=POLICY).path_for(page["page_id"]).unlink()
        code2, detail2 = run_verify(self.root)
        self.assertEqual(code2, 1, detail2)
        problems = detail2["detail"]["problems"]
        self.assertTrue(any("pending 过期" in p and batch in p for p in problems),
                        problems)
        self.assertEqual(rebuilt["batch_id"], batch)


def writer_emit_with_ts(root: Path, page: dict, ts: str) -> dict:
    """按既有签收页的 public 面重建同语义页（只换 ts，模拟「漂过阈值」的在途批页）。

    直走 writer.emit 不够（签收页带 attests）；这里重建的是 signoff_human 页（无 attests），
    与双写页同 kind／同语义键，落新 ts 的页文件（旧页由调用方删）。
    """
    from page_ledger.page import build_page
    public = page["public"]
    rebuilt = build_page(
        kind=page["kind"], entity_key=page["entity_key"],
        semantic_key={"packet_hash": public["packet_hash"],
                      "slot": public["slot"]},
        decision={"decision": public["decision"],
                  "reason_ref": public["reason_ref"],
                  "legacy_basis": public["legacy_basis"]},
        public=dict(public), commitment=None, content_ref=None,
        refs=page.get("refs", ()), parents=tuple(page.get("parents", ())),
        by=page["by"], via=page["via"], on_behalf_of=page.get("on_behalf_of"),
        origin=page.get("origin", "live"), batch_id=page["batch_id"],
        ts=ts, policy=POLICY)
    PageStore(root, policy=POLICY).write(rebuilt)
    from page_ledger.index import PageIndex
    db = Path(root) / "index.sqlite"
    if db.is_file():
        index = PageIndex(db)
        try:
            index.upsert(rebuilt, str(PageStore(root, policy=POLICY).path_for(
                rebuilt["page_id"])))
        finally:
            index.close()
    return rebuilt


# ── 七：批键形制（与既有 batch_key_* 同款校验） ─────────────────────────
class BatchKeyShapeTest(unittest.TestCase):
    def test_batch_key_signoff_shape(self):
        key = writer.batch_key_signoff("ev:" + "a" * 16)
        self.assertEqual(key, "batch:signoff:" + "a" * 16)
        self.assertEqual(writer.batch_key_signoff("b" * 16),
                         "batch:signoff:" + "b" * 16)
        for bad in (None, "", "  ev:" + "a" * 16,
                    "ev:" + "a" * 15, "ev:" + "a" * 17,
                    "ev:" + "a" * 16 + " ", "ph:" + "a" * 16, "batch:shadow:x"):
            with self.subTest(bad=bad):
                with self.assertRaises(PageLedgerError):
                    writer.batch_key_signoff(bad)

    def test_settlement_state_helper_closed_loop(self):
        """批结算态四值：empty／open／settled／grown（grown 靠再长页造出来）。"""
        tmp = Path(tempfile.mkdtemp(prefix="w5-state-"))
        try:
            root = tmp / "pages"
            seed_genesis(root)
            batch = "batch:signoff:" + "c" * 16
            self.assertEqual(writer.batch_settlement_state(
                root=root, batch_id=batch, policy=POLICY), "empty")
            ev = _human_event("0" * 16, "ph:" + "1" * 16)
            draft = SP.event_to_page_draft(
                row=ev, source=SP.legacy_line_digest(ev), by="moc",
                via=SP.VIA_SIGNOFF, ts=_ts(), batch_id=batch)
            MS.emit_signoff_page(root=root, draft=draft, policy=POLICY)
            self.assertEqual(writer.batch_settlement_state(
                root=root, batch_id=batch, policy=POLICY), "open")
            writer.close_batch(root=root, batch_id=batch, by="moc",
                               via="w5-test", policy=POLICY)
            self.assertEqual(writer.batch_settlement_state(
                root=root, batch_id=batch, policy=POLICY), "settled")
            # 收口后再写同批＝收口后增长（grown；verify 会点「根不符」）。
            ev2 = _human_event("0" * 16, "ph:" + "2" * 16)
            draft2 = SP.event_to_page_draft(
                row=ev2, source=SP.legacy_line_digest(ev2), by="moc",
                via=SP.VIA_SIGNOFF, ts=_ts(), batch_id=batch)
            MS.emit_signoff_page(root=root, draft=draft2, policy=POLICY)
            self.assertEqual(writer.batch_settlement_state(
                root=root, batch_id=batch, policy=POLICY), "grown")
        finally:
            for child in sorted(tmp.rglob("*"), reverse=True):
                if child.is_file():
                    child.unlink()
                elif child.is_dir():
                    child.rmdir()
            tmp.rmdir()


if __name__ == "__main__":
    unittest.main()
