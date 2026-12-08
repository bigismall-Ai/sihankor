#!/usr/bin/env python3
"""活页账正式台账门考题面（test_page_ledger_gate）——v2 波三 F 验收口径 ＋ W3 诚实门。

六负例（spec-page-ledger-v2 §9，逐型红；法条映射照执法登记册 PGL 行）：
  一、篡改页（PGL-01）：改页体重写规范字节 → page_id 重算不符即红；
  二、尾截断（PGL-13）：抽掉批内最后一页 → 清单根/条数按实有页重算不符即红；
  三、冲突（PGL-09）：同租约并发落两终局事件 → 「未裁冲突」即红；
  四、缺清单（PGL-13）：已收口批（含终局事件）无清单 → 「缺清单」即红；
  五、未覆盖（PGL-14）：非控制页失去检查点覆盖 → require-checkpoint 即红；
  六、引用指空（PGL-03）：父引用指向不在册页 → 「父页不存在」即红。
诚实门（W3；用户裁定 2026-12-04「先修检查，再按检查搬账」——检查必须诚实）：
  七、无 cutover 的生产形页根（genesis 声明旧档＋checkpoint）→ 门红、文案点名
      「尚未切正」（**本次核心负例**：修前绿＝假绿）；
  八、有 cutover 且档案在盘、sha 相符 → 绿；detail.cutover 非 null；
  九、档案被删 → 红（锚悬空缺席）；档案改 1 字节 → 红（档案重算不符）；
  十、史锚悬空（genesis 已被 cutover 的 supersedes 取代）默认不判红、
      detail.superseded_anchors 点名可见；--require-archive 时升级为红；
  十一、无 genesis 的空账 → 红（空账永不绿）；
  十二、--db 且本账无 cutover（旧库未退役）→ 红（no_watermark 影子期不判绿）。
正例：迷你全账（genesis＋租约批＋清单＋检查点）verify --require-checkpoint 绿。
在途批 pending 口径（spec §9；阈值住 core/law/ledger-policy.toml [pending]）：
  十三、已开未收口批（无终局事件、无清单、新鲜）→ 绿且 detail.pending 列名不红；
  十四、过期 pending（批内最新页 ts 距今超 max_age_hours）→ 红点名「pending 过期」；
  十五、pending 不弱化已收口批：同账收口批再长页 → 「根不符」照红。
门注册面：
  十六、GATES「台账」行（门名/CLI/参数逐字、序在执法登记前、总门数现算）、cli-registry
       page-ledger 行 in_gates=true 且 usage＝头注首行逐字、对齐查无红；
       gate-wiring [[gate]] name=台账 在场、cli 本体在执法面 runs 内、钉面件在盘；
  十七、门命令真身可跑且纯只读：_gate_cmd 模块形真跑生产页根 verify、页字节
       两跑零变化、读数同形（诚实门后生产页根红，读数仍同形）。
全部测试用临时目录（生产页根只在只读面被复制/verify）；不写 ~/.sih、不碰生产库。

授权链：用户裁定 2026-12-03（活页账 v2 波次）
→ experiments/rigs/spec-page-ledger-v2.md §9（正式台账门：注册八处、
   selftest 六负例）→ 本件（考题面，兼 gate-wiring [[gate]] name=台账 的钉面件）
→ 用户裁定 2026-12-04「先修检查，再按检查搬账」（W3 诚实门判据，七～十二）。
跑法：cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest discover -s tests -p 'test_page_ledger_gate.py'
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
import tomllib
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from cli_registry import docstring_first_line, load as load_registry  # noqa: E402
from page_ledger import cli, dag, writer  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY = load_policy()
GATE_CMD = ["verify", "--root", "ledger", "--require-checkpoint"]


def ts_now(offset_seconds: int = 0) -> str:
    """页模型 UTC 形的现时钟（pending 阈值判定的对照面——不硬编码会过期的时刻）。"""
    stamp = datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def ts_old(hours: float = 72.0) -> str:
    """过期 pending 用：距今 hours 小时前（超政策件 [pending].max_age_hours）。"""
    stamp = datetime.now(timezone.utc) - timedelta(hours=hours)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def run_cli(argv: list[str]) -> tuple[int, dict]:
    """跑 cli.main(argv)，捕获输出，返回（退出码, 末行 JSON）。"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(argv)
    lines = [line for line in out.getvalue().splitlines() if line.strip()]
    return code, json.loads(lines[-1]) if lines else {}


def genesis(root: Path, ts: str, *, archive_page_count: int = 0) -> dict:
    """genesis 锚页（batch:control，唯一写路径经 writer.emit）。

    archive_page_count > 0 模拟「旧档已迁进来过」（生产形：la­ge­ga­cy 行已导档案、
    却没有 cutover 冻结水位线页接管）；= 0 为生来页账（无史可锚）。
    """
    ar = "ar:" + "a" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": archive_page_count},
        payload={"archive_root": ar, "archive_page_count": archive_page_count,
                 "ledger_version": "page-v1", "created_at": ts},
        parents=[], by="moc", via="gate-test", batch_id="batch:control",
        ts=ts, policy=POLICY,
    )


def write_archive(root: Path, body: bytes, name: str = "epoch-1.ndjson") -> Path:
    """档案候选面落盘：页根旁 archive/（verify 缺省扫这里，无需 --archive）。"""
    directory = root.parent / "archive"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(body)
    return path


def cutover_emit(root: Path, genesis_page: dict, archive_body: bytes, *,
                 ts: str | None = None, name: str = "epoch-1.ndjson") -> dict:
    """cutover 冻结水位线页（与 migrate.freeze 同形）：锚档案、记旧 genesis 为史。

    - 档案真落页根旁 archive/（候选面现扫）；
    - entity_key／semantic_key＝archive_root；refs 记 archive:＋page:<genesis>；
    - parents＝当前唯一头；批号 batch:cutover:<ts>:<root前12hex> 并立即收口
      （checkpoint_every_batches=1 下 close_batch 顺带贴封条）。
    """
    archive_path = write_archive(root, archive_body, name)
    archive_root = "ar:" + hashlib.sha256(archive_path.read_bytes()).hexdigest()
    rows = len(archive_body.splitlines())
    ts = ts or ts_now()
    watermarks = [{"stream": stream, "rows": rows, "legacy_rows": rows,
                   "max_seq": rows, "last_hash": "GENESIS-LEDGER"}
                  for stream in ("gate", "lease", "taskbook-runs")]
    public = {"archive_root": archive_root, "archive_page_count": rows,
              "frozen_at": ts, "watermarks": watermarks}
    heads = dag.heads(list(PageStore(root, policy=POLICY).iter_pages()))
    batch_id = f"batch:cutover:{ts}:{archive_root[3:15]}"
    refs = [f"archive:{archive_root}", f"page:{genesis_page['page_id']}"]
    page = writer.emit(
        root=root, kind="cutover", entity_key=archive_root,
        semantic_key={"archive_root": archive_root},
        decision=dict(public), payload=dict(public),
        parents=heads, refs=refs, by="moc", via="gate-test",
        batch_id=batch_id, ts=ts, policy=POLICY,
    )
    settlement = writer.close_batch(
        root=root, batch_id=batch_id, replay=[{
            "kind": "cutover", "entity_key": archive_root,
            "semantic_key": {"archive_root": archive_root},
            "decision": dict(public), "payload": dict(public),
            "refs": refs, "by": "moc", "via": "gate-test",
            "batch_id": batch_id, "ts": ts,
        }], by="moc", via="gate-test", ts=ts, policy=POLICY)
    return {"cutover": page, "manifest": settlement["manifest"],
            "checkpoint": settlement["checkpoint"], "archive": archive_path,
            "archive_root": archive_root}


def lease_emit(root: Path, lease_id: str, event: str, *, ts: str,
               parents=None) -> dict:
    """lease_event 单发（公开六键；批键 batch:lease:<lease_id>）。"""
    return writer.emit(
        root=root, kind="lease_event", entity_key=lease_id,
        semantic_key={"lease_id": lease_id, "event": event},
        decision={"lease_id": lease_id, "event": event,
                  "branch": "gate-test-b", "base_commit": "c0"},
        payload={"lease_id": lease_id, "event": event, "branch": "gate-test-b",
                 "base_commit": "c0", "holder": "worker", "run_id": f"r-{lease_id}"},
        refs=[f"lease:{lease_id}"], by="lease", via="gate-test",
        batch_id=f"batch:lease:{lease_id}", ts=ts, parents=parents, policy=POLICY,
    )


def seed_closed(root: Path, *, lease_id: str = "ls-g", checkpoint: bool = True,
                ts: str | None = None, cutover: bool = True) -> dict:
    """迷你已收口账：genesis〔＋cutover 冻结锚〕＋租约批＋清单〔＋合并检查点〕。

    诚实门（W3）后「无 cutover ⇒ 红」是字面判据（审计阻断 2 去掉了 count>0 与
    严格面例外）：要拿一张绿账作正例，必须先有 cutover 冻结水位线页＋在盘档案。
    """
    ts0 = ts if ts is not None else ts_now()
    g = genesis(root, ts0)
    anchor = None
    if cutover:
        anchor = cutover_emit(root, g, b'{"stream":"gate","seq":1}\n',
                              ts=ts0, name=f"epoch-{lease_id}.ndjson")
    sealed = lease_emit(root, lease_id, "sealed", ts=ts0, parents=(g["page_id"],))
    returned = lease_emit(root, lease_id, "returned", ts=ts_now(1),
                          parents=(sealed["page_id"],))
    result = writer.close_batch(root=root, batch_id=f"batch:lease:{lease_id}",
                                by="lease", via="gate-test", policy=POLICY)
    self_checkpoints = []
    if checkpoint:
        code, detail = run_cli(["checkpoint", "--root", str(root),
                                "--by", "moc", "--via", "gate-test"])
        self_checkpoints = [detail]
        assert code == 0, detail
    return {"genesis": g, "sealed": sealed, "returned": returned,
            "manifest": result["manifest"], "checkpoint_logs": self_checkpoints,
            "cutover": anchor}


class GateFixture(unittest.TestCase):
    """共用夹具：一个临时页根（先 init）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-ledger-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "ledger"
        init_root(self.root)


# ── 正例＋六负例（spec §9；法条映射照执法登记册 PGL 行） ──────────────────
class SixNegatives(GateFixture):
    def test_00_green_closed_ledger(self):
        """正例：已收口迷你全账 verify --require-checkpoint 绿、pending 空。"""
        seed_closed(self.root)
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["problems"], [])
        self.assertEqual(detail["detail"]["pending"], [])

    def test_01_tampered_page_red(self):
        """负例一（PGL-01）：改页体（public 面）并重写规范字节 → page_id 重算不符即红。"""
        seed_closed(self.root, checkpoint=False)
        pages = {p["page_id"]: p for p in PageStore(self.root, policy=POLICY).iter_pages()}
        sealed = next(p for p in pages.values() if p["kind"] == "lease_event"
                      and p["public"]["event"] == "sealed")
        path = PageStore(self.root, policy=POLICY).path_for(sealed["page_id"])
        tampered = dict(sealed)
        tampered["public"] = dict(sealed["public"], branch="tampered-b")
        path.write_bytes(canonical_json(tampered).encode("utf-8"))
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("page_id" in p and "重算" in p
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_02_tail_truncation_red(self):
        """负例二（PGL-13）：抽掉批内最后一页 → 「父页不存在」红。"""
        seed_closed(self.root, checkpoint=False)
        pages = [p for p in PageStore(self.root, policy=POLICY).iter_pages()]
        returned = next(p for p in pages if p["kind"] == "lease_event"
                        and p["public"]["event"] == "returned")
        PageStore(self.root, policy=POLICY).path_for(returned["page_id"]).unlink()
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("父页不存在" in p and returned["page_id"] in p
                            for p in problems), problems)

    def test_03_conflict_red(self):
        """负例三（PGL-09）：同租约并发落两终局事件（returned＋cancelled）→ 未裁冲突。"""
        g = genesis(self.root, ts_now())
        sealed = lease_emit(self.root, "ls-c", "sealed", ts=ts_now(1),
                            parents=(g["page_id"],))
        lease_emit(self.root, "ls-c", "returned", ts=ts_now(2),
                   parents=(sealed["page_id"],))
        lease_emit(self.root, "ls-c", "cancelled", ts=ts_now(3),
                   parents=(sealed["page_id"],))
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("未裁冲突" in p for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_04_missing_manifest_for_closed_batch_red(self):
        """负例四（PGL-13）：已收口批（含终局事件）无清单 → 缺清单红（不判 pending）。"""
        g = genesis(self.root, ts_now())
        lease_emit(self.root, "ls-m", "returned", ts=ts_now(1),
                   parents=(g["page_id"],))
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("批 batch:lease:ls-m 缺清单" in p for p in problems),
                        problems)
        self.assertEqual(detail["detail"]["pending"], [],
                         "含终局事件的批是已收口批——不进 pending")

    def test_05_uncovered_red(self):
        """负例五（PGL-14）：已收口页失去检查点覆盖（删检查点页）→ require-checkpoint 红。

        100→1 后每批收口多一张检查点：seed_closed 的 close_batch 自己贴一张，
        下面显式 checkpoint 再贴一张（两张都覆盖同一批页）——只删一张仍有另一张
        覆盖在，故本考删**全部**检查点页，才真正复现「失去覆盖」。
        """
        seed_closed(self.root)
        store = PageStore(self.root, policy=POLICY)
        checkpoints = [p for p in store.iter_pages() if p["kind"] == "checkpoint"]
        self.assertGreaterEqual(len(checkpoints), 2, "100→1 后收口即贴封条＋显式检查点")
        for cp in checkpoints:
            store.path_for(cp["page_id"]).unlink()
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("未被检查点覆盖" in p for p in problems), problems)
        self.assertTrue(any("batch:lease:ls-g" in p for p in problems),
                        "已收口批的页照旧页页须覆盖（在途豁免不罩已收口）")

    def test_06_dangling_reference_red(self):
        """负例六（PGL-03）：父引用指向不在册页 → 「父页不存在」红。"""
        seed_closed(self.root, checkpoint=False)
        g_id = next(p["page_id"] for p in
                    PageStore(self.root, policy=POLICY).iter_pages()
                    if p["kind"] == "genesis")
        PageStore(self.root, policy=POLICY).path_for(g_id).unlink()
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("父页不存在" in p and g_id in p
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])


# ── 诚实门（W3；用户裁定 2026-12-04「先修检查，再按检查搬账」） ────────────
class HonestGate(GateFixture):
    """假绿整治：门只看账本自己不够——无 cutover 的「影子／空壳」两页账不许绿。

    判据不依赖旧库在盘（换机／fresh clone 也要能判）：只看账自身状态＋档案候选面。
    """

    def test_10_production_shape_no_cutover_red(self):
        """核心负例：生产形页根（genesis 声明旧档＋一张 checkpoint、无 cutover）→ 门红。"""
        g = genesis(self.root, ts_now(), archive_page_count=991)
        # 生产账那张悬空 genesis 指向不在盘的旧档案（本考不造档案，即悬空）。
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, f"修前假绿，修后必红：{detail}")
        self.assertIsNone(detail["detail"]["cutover"])
        problems = detail["detail"]["problems"]
        self.assertTrue(any("尚未切正" in p for p in problems),
                        f"文案须点名尚未切正：{problems}")
        self.assertTrue(any("cutover" in p for p in problems), problems)
        # 空账永不绿的第二半：有 genesis 但无检查点覆盖时的红（此处补一张也不救）。
        # （checkpoint 由下面 test_11 的正例覆盖，这里只锁无 cutover 的红。）

    def test_11_cutover_with_archive_present_green(self):
        """有 cutover 且档案在盘、sha 相符 → 门绿；detail.cutover 非 null。"""
        g = genesis(self.root, ts_now(), archive_page_count=3)
        result = cutover_emit(self.root, g, b'{"stream":"gate","seq":1}\n'
                                          b'{"stream":"lease","seq":2}\n'
                                          b'{"stream":"taskbook-runs","seq":3}\n')
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["problems"], [])
        self.assertEqual(detail["detail"]["cutover"], result["cutover"]["page_id"])
        face = detail["detail"]["archive_check"]
        self.assertEqual(face["state"], "ok")
        cutover_anchor = next(a for a in face["anchors"] if a["kind"] == "cutover")
        self.assertEqual(cutover_anchor["state"], "present")
        # genesis 旧锚（本考它的档案 ar:aaaa… 不在盘）被 cutover 接管 ⇒ 史锚点名不判红。
        self.assertEqual(detail["detail"]["superseded_anchors"], [g["page_id"]])
        self.assertEqual(face["dangling_history"][0]["kind"], "genesis")

    def test_12_archive_deleted_red(self):
        """档案被删 → 红（cutover 活锚缺席＝锚悬空）。"""
        g = genesis(self.root, ts_now())
        result = cutover_emit(self.root, g, b'{"stream":"gate","seq":1}\n')
        Path(result["archive"]).unlink()
        # --db 只用于定位候选目录；指向本用例临时位，避免扫到默认生产档案。
        isolated_db = self.tmp / "isolated.sqlite"
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint", "--db", str(isolated_db)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("档案缺席" in p and "cutover" in p
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_13_archive_tampered_one_byte_red(self):
        """档案被改 1 字节 → 红（重算不符，过时快照不得冒充）。"""
        g = genesis(self.root, ts_now())
        result = cutover_emit(self.root, g, b'{"stream":"gate","seq":1}\n')
        archive = Path(result["archive"])
        archive.write_bytes(archive.read_bytes() + b"x")
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("哈希不符" in p for p in problems), problems)
        cutover_anchor = next(a for a in detail["detail"]["archive_check"]["anchors"]
                              if a["kind"] == "cutover")
        self.assertEqual(cutover_anchor["state"], "root_mismatch")

    def test_14_superseded_history_anchor_named_not_red(self):
        """史锚悬空（已被 cutover supersedes 取代）默认不判红、detail 点名可见。"""
        g = genesis(self.root, ts_now())
        cutover_emit(self.root, g, b'{"stream":"gate","seq":1}\n')
        # genesis 档案 ar:aaaa… 从未在盘：这就是「史锚悬空」形。
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, f"被取代的史锚悬空默认不判红：{detail}")
        face = detail["detail"]["archive_check"]
        self.assertEqual(face["state"], "ok")
        self.assertEqual(face["problems"], [])
        self.assertEqual(len(face["dangling_history"]), 1)
        self.assertEqual(face["dangling_history"][0]["kind"], "genesis")
        self.assertIn(g["page_id"], detail["detail"]["superseded_anchors"],
                      "读面必须可见（不静默豁免）")

    def test_15_require_archive_escalates_history_red(self):
        """--require-archive：史锚悬空升级为红。"""
        g = genesis(self.root, ts_now())
        cutover_emit(self.root, g, b'{"stream":"gate","seq":1}\n')
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint", "--require-archive"])
        self.assertEqual(code, 1, "--require-archive 升级史锚为红")
        self.assertTrue(any("genesis" in p and ("哈希不符" in p or "档案缺席" in p)
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_16_bad_cutover_watermark_shape_red(self):
        """cutover 水位页形状不合（三流缺一＝口径无从取）→ 红。

        页是正常发射的合法页（page_id 重算过），只是 watermarks 只声明一流——
        verify 的诚实面须点名「cutover 水位页不合规」，不许拿残页当冻结口径。
        """
        g = genesis(self.root, ts_now())
        ts = ts_now()
        archive_root = "ar:" + "b" * 64
        public = {"archive_root": archive_root, "archive_page_count": 1,
                  "frozen_at": ts,
                  "watermarks": [{"stream": "gate", "rows": 1, "legacy_rows": 1,
                                  "max_seq": 1, "last_hash": "GENESIS-LEDGER"}]}
        heads = dag.heads(list(PageStore(self.root, policy=POLICY).iter_pages()))
        batch_id = f"batch:cutover:{ts}:{archive_root[3:15]}"
        refs = [f"archive:{archive_root}", f"page:{g['page_id']}"]
        writer.emit(root=self.root, kind="cutover", entity_key=archive_root,
                    semantic_key={"archive_root": archive_root},
                    decision=dict(public), payload=dict(public),
                    parents=heads, refs=refs, by="moc", via="gate-test",
                    batch_id=batch_id, ts=ts, policy=POLICY)
        writer.close_batch(root=self.root, batch_id=batch_id, by="moc",
                           via="gate-test", ts=ts, policy=POLICY)
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("cutover 水位页不合规" in p for p in problems), problems)

    def test_17_empty_ledger_no_genesis_red(self):
        """空账永不绿：无 genesis 的空账 → 红（init 后零页）。"""
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("空账永不绿" in p for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_18_db_without_cutover_no_watermark_red(self):
        """--db 给出且本账无 cutover（旧库未退役）→ 红（影子期 no_watermark 不判绿）。"""
        g = genesis(self.root, ts_now(), archive_page_count=2)
        db = self.tmp / "old.sqlite"
        db.write_bytes(b"")  # 只用于定位退役标记（本账无 watermark 面）
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint", "--db", str(db)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("no_watermark" in p for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])
        # 既有「尚未切正」也在红单里（两判据不互吞）。
        self.assertTrue(any("尚未切正" in p for p in detail["detail"]["problems"]))

    def test_19_genesis_count_zero_no_cutover_still_red(self):
        """审计阻断 2：空档案生来账（genesis count=0）无 cutover 也红（无 count>0 例外）。"""
        genesis(self.root, ts_now(), archive_page_count=0)
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("尚未切正" in p for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_19b_plain_verify_no_cutover_red(self):
        """审计阻断 2：非严格面（不带 --require-checkpoint）同样红——不许影子绿出口。"""
        seed_closed(self.root, checkpoint=False, cutover=False)
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("尚未切正" in p for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])

    def test_19c_cutover_in_pending_batch_still_must_be_covered(self):
        """审计阻断 1：cutover 页所在批在途（未收口／无清单）也照旧须被检查点覆盖。

        覆盖判定对在途批豁免只豁免「普通业务页」；cutover 页是冻结动作本体，
        它没被检查点覆盖＝切正没贴封条，必须红（不因 batch pending 而免检）。
        """
        g = genesis(self.root, ts_now())
        archive_root = "ar:" + "c" * 64
        ts = ts_now()
        batch_id = f"batch:cutover:{ts}:{archive_root[3:15]}"
        public = {"archive_root": archive_root, "archive_page_count": 1,
                  "frozen_at": ts,
                  "watermarks": [{"stream": stream, "rows": 1, "legacy_rows": 1,
                                  "max_seq": 1, "last_hash": "GENESIS-LEDGER"}
                                 for stream in ("gate", "lease", "taskbook-runs")]}
        # 只发 cutover 页、不收口（批留在途）、不贴检查点。
        writer.emit(root=self.root, kind="cutover", entity_key=archive_root,
                    semantic_key={"archive_root": archive_root},
                    decision=dict(public), payload=dict(public),
                    parents=dag.heads(list(PageStore(self.root,
                                                     policy=POLICY).iter_pages())),
                    refs=[f"archive:{archive_root}", f"page:{g['page_id']}"],
                    by="moc", via="gate-test", batch_id=batch_id, ts=ts,
                    policy=POLICY)
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("未被检查点覆盖" in p and batch_id in p
                            for p in problems),
                        f"在途批里的 cutover 页必须点覆盖红：{problems}")
        self.assertEqual(detail["detail"]["checkpoints"], 0)

    def test_19d_unreferenced_dangling_genesis_red(self):
        """审计阻断 3：合法 cutover 不引用那张悬空 genesis ⇒ 该 genesis 悬空照红。

        旧口径把「所有 genesis 悬空」都当史锚豁免；真悬空（没新锚接管、档案又不在盘）
        是真缺底稿，必须红。被 cutover 接管的才列 dangling_history 不判红。
        """
        g = genesis(self.root, ts_now())          # 档案 ar:aaaa… 不在盘
        archive_root = "ar:" + "d" * 64
        ts = ts_now()
        public = {"archive_root": archive_root, "archive_page_count": 1,
                  "frozen_at": ts,
                  "watermarks": [{"stream": stream, "rows": 1, "legacy_rows": 1,
                                  "max_seq": 1, "last_hash": "GENESIS-LEDGER"}
                                 for stream in ("gate", "lease", "taskbook-runs")]}
        archive = write_archive(self.root, b'{"stream":"gate","seq":1}\n',
                                name="epoch-d.ndjson")
        batch_id = f"batch:cutover:{ts}:{archive_root[3:15]}"
        # cutover 只锚自己的档案，**不引用** genesis g（refs 无 page:<g>）。
        writer.emit(root=self.root, kind="cutover", entity_key=archive_root,
                    semantic_key={"archive_root": archive_root},
                    decision=dict(public), payload=dict(public),
                    parents=dag.heads(list(PageStore(self.root,
                                                     policy=POLICY).iter_pages())),
                    refs=[f"archive:{archive_root}"],
                    by="moc", via="gate-test", batch_id=batch_id, ts=ts,
                    policy=POLICY)
        writer.close_batch(root=self.root, batch_id=batch_id, by="moc",
                           via="gate-test", ts=ts, policy=POLICY)
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("未被 cutover 接管" in p and g["page_id"] in p
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])
        self.assertEqual(detail["detail"]["superseded_anchors"], [])
        self.assertEqual(detail["detail"]["archive_check"]["state"], "red")

    def test_19e_reconcile_db_without_cutover_red(self):
        """审计阻断 4：reconcile --db 也走诚实面——旧库未退役且无 cutover ⇒ no_watermark 红。"""
        g = genesis(self.root, ts_now())
        db = self.tmp / "old.sqlite"
        db.write_bytes(b"")
        code, detail = run_cli(["reconcile", "--root", str(self.root),
                                "--db", str(db), "--streams", "gate,lease,"
                                "taskbook-runs"])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("no_watermark" in p for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])
        self.assertIsNone(detail["detail"]["cutover"])


class PendingFace(GateFixture):
    def test_20_inflight_batch_pending_green(self):
        """已开未收口批（无终局事件、无清单、新鲜）→ 绿且 detail.pending 列名。

        require-checkpoint 下也不红：在途批页豁免覆盖点名（判 pending 不判未覆盖），
        「列 pending 不红」对清单面与覆盖面同口径。诚实门后先落 cutover（无 cutover
        是字面红），在途批挂在 cutover 检查点之后。
        """
        g = genesis(self.root, ts_now())
        cutover_emit(self.root, g, b'{"stream":"gate","seq":1}\n')
        head = dag.heads(list(PageStore(self.root, policy=POLICY).iter_pages()))[0]
        lease_emit(self.root, "ls-p", "sealed", ts=ts_now(1), parents=(head,))
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 0, detail)
        self.assertEqual(detail["detail"]["pending"], ["batch:lease:ls-p"])
        self.assertEqual(detail["detail"]["problems"], [])

    def test_21_expired_pending_red(self):
        """过期 pending（最新页 ts 距今超 [pending].max_age_hours）→ 红点名。"""
        max_hours = float(POLICY["pending"]["max_age_hours"])
        self.assertGreater(max_hours, 0)
        g = genesis(self.root, ts_now())
        lease_emit(self.root, "ls-old", "sealed",
                   ts=ts_old(max_hours + 24.0),  # 稳超阈值一小时以上
                   parents=(g["page_id"],))
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("pending 过期" in p and "batch:lease:ls-old" in p
                            for p in problems), problems)
        self.assertEqual(detail["detail"]["pending"], [],
                         "过期在途批点名红、不再列 pending")

    def test_22_pending_does_not_weaken_closed_batches(self):
        """pending 不弱化已收口批：同账收口批再长页 → 根不符照红（集合相等在）。"""
        seed_closed(self.root, checkpoint=False)
        store = PageStore(self.root, policy=POLICY)
        pages = list(store.iter_pages())
        head = max(p["page_id"] for p in pages)
        lease_emit(self.root, "ls-g", "renewed", ts=ts_now(10),
                   parents=(head,))  # 收口后再长页（非终局非冲突对事件）
        lease_emit(self.root, "ls-p", "sealed", ts=ts_now(11),
                   parents=(max(p["page_id"] for p in
                                PageStore(self.root, policy=POLICY).iter_pages()),))
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("根不符" in p for p in problems), problems)
        self.assertEqual(detail["detail"]["pending"], ["batch:lease:ls-p"],
                         "在途批照列 pending，不因他批红而消失")


# ── 门注册面（GATES／注册表／接门册三处对表） ─────────────────────────────
class GateRegistration(unittest.TestCase):
    def test_40_gates_row_and_order(self):
        """GATES「台账」行逐字、序在执法登记前、总门数现算（不抄死数）。"""
        import gates as gates_mod
        # 待开口：gates 的函数级读面（GATES 表／load_gate_faces／gates_for_face／
        # alignment_problems／main）无命令口——CLI 注册表「gates」行只有 --face 单参，
        # 给不出门表读面；待设备开口「导出门表与对齐读面的命令口」。
        row = next((g for g in gates_mod.GATES if g[0] == "台账"), None)
        self.assertIsNotNone(row, "GATES 缺「台账」行")
        self.assertEqual(row[1], "page-ledger")
        self.assertEqual(row[2], GATE_CMD,
                         "W3 诚实门：门仍是一条命令（判据落 verify 内部，门方参数不变）")
        names = [g[0] for g in gates_mod.GATES]
        # 门数不抄死数：写死 30 会随每次新门接入假红（F1 接入时 29→30，
        # 法源覆盖／方向受理／语句链接接入后→33）。这里核「表与注册表对得上」
        # 与行唯一性，门总数由 alignment_problems 全表对齐覆盖。
        self.assertGreater(len(names), 25)
        self.assertIn("台账", names)
        self.assertLess(names.index("台账"), names.index("执法登记"),
                        "门序照 plan W7：台账在执法登记之前（不动既有门执法依赖）")
        self.assertEqual(names.count("台账"), 1)

    def test_41_registry_row_usage_and_alignment(self):
        """cli-registry page-ledger 行 in_gates=true、usage＝头注首行逐字、对齐查无红。"""
        import gates as gates_mod
        rows, problems = load_registry()
        self.assertEqual(problems, [])
        row = next(r for r in rows if r["name"] == "page-ledger")
        self.assertTrue(row["in_gates"])
        self.assertEqual(row["path"], "py/page_ledger/cli.py")
        self.assertEqual(row["usage"],
                         docstring_first_line(REPO / "py/page_ledger/cli.py"),
                         "usage 必须与 cli.py 头注释首行逐字同（guide --check 同查）")
        self.assertEqual(gates_mod.alignment_problems(rows), [])
        self.assertEqual(gates_mod.alignment_selftest(rows), [])

    def test_42_wiring_section(self):
        """gate-wiring [[gate]] name=台账 在场：cli 本体在执法面 runs 内、钉面件在盘。"""
        wiring = tomllib.loads((REPO / "core" / "law" / "gate-wiring.toml")
                               .read_text(encoding="utf-8"))
        sec = next((g for g in wiring["gate"] if g["name"] == "台账"), None)
        self.assertIsNotNone(sec, "gate-wiring 缺台账段")
        self.assertEqual(sec["cli"], "page-ledger")
        runs = [r for r in sec["runs"] if r.endswith("/")]
        self.assertTrue(any("py/page_ledger/cli.py".startswith(r) for r in runs),
                        "cli 本体必须落在该门执法面 runs 内（gate_wiring 同查）")
        for pin in sec["pin"]:
            self.assertTrue((REPO / pin).is_file(), f"钉面件不在盘：{pin}")
        self.assertIn("py/page_ledger/cli.py", sec["pin"],
                      "钉面须含门真跑的 verify 接线本体")
        self.assertIn("runtime/tests/test_page_ledger_gate.py", sec["pin"],
                      "钉面须含本考题面（六负例＋诚实门＋注册面）")
        # W3 诚实门新增钉面：freeze 本体（cutover 页与档案锚的写者）＋冻结考题面。
        self.assertIn("py/page_ledger/migrate.py", sec["pin"],
                      "钉面须含 freeze 本体（cutover 页/档案锚写者）")
        self.assertIn("runtime/tests/test_page_ledger_cutover.py", sec["pin"],
                      "钉面须含冻结考题面（archive_check 四态/史锚口径）")
        self.assertIn("诚实门", sec["note"], "台账段 note 须写明诚实门口径")


# ── 门命令真身：模块形可跑、纯只读 ────────────────────────────────────────
class GateReadOnly(unittest.TestCase):
    def test_50_gate_cmd_module_form_runs_production_ledger(self):
        """_gate_cmd 对子包件机械转 -m 形且真跑（生产页根 verify）。

        W3 诚实门后，**生产页根如实红**（`ledger/` 只有 genesis＋checkpoint、无
        cutover 冻结水位线页——正是本次要治的假绿）。本考锁「门命令真能跑、
        红时文案点名尚未切正」；绿态由临时冻结页根（test_11）证。
        """
        import gates as gates_mod
        cmd = gates_mod._gate_cmd("py/page_ledger/cli.py", GATE_CMD)
        self.assertEqual(cmd[1], "-m", "py/ 子包件必须转模块形（直跑必 ImportError）")
        self.assertEqual(cmd[2], "page_ledger.cli")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(PATHS.path("toolkit_devices")) + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        proc = subprocess.run(cmd, cwd=str(REPO), env=env,
                              capture_output=True, text=True, timeout=300)
        last = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(proc.returncode, 1,
                         f"生产页根未切正须如实红：{proc.stdout[-600:]}"
                         f"{proc.stderr[-400:]}")
        self.assertEqual(last["status"], "red")
        problems = last["detail"]["problems"]
        self.assertTrue(any("尚未切正" in p for p in problems),
                        f"红文案须点名尚未切正：{problems}")
        self.assertIsNone(last["detail"]["cutover"])
        self.assertGreaterEqual(last["detail"]["checkpoints"], 1)

    def test_51_verify_is_readonly_and_stable(self):
        """纯只读：复制生产页根连跑两趟 verify——页字节零变化、读数同形。

        生产页根在诚实门后红（未切正）；本考锁「红也纯只读、两跑同读数」——
        门红不是靠写页造成的，换机/fresh clone 同样可判。
        """
        src = PATHS.path("records_ledger")
        tmp = Path(tempfile.mkdtemp(prefix="page-ledger-gate-ro-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        dst = tmp / "ledger"
        shutil.copytree(src, dst)
        (dst / "index.sqlite").unlink(missing_ok=True)  # 无索引（fresh clone 形）
        pages_dir = dst / "pages"

        def snapshot() -> dict:
            return {p.name: p.read_bytes()
                    for p in sorted(pages_dir.iterdir())}

        before = snapshot()
        code1, d1 = run_cli(["verify", "--root", str(dst), "--require-checkpoint"])
        self.assertEqual(snapshot(), before, "verify 落了页（只读纪律破）")
        code2, d2 = run_cli(["verify", "--root", str(dst), "--require-checkpoint"])
        self.assertEqual(snapshot(), before, "第二趟 verify 落了页")
        self.assertEqual((code1, code2), (1, 1), "生产页根未切正——如实红两趟")
        self.assertEqual(d1["detail"]["pages"], d2["detail"]["pages"])
        self.assertEqual(d1["detail"]["problems"], d2["detail"]["problems"])
        self.assertEqual(d1["detail"]["archive_check"], d2["detail"]["archive_check"])


if __name__ == "__main__":
    unittest.main()
