#!/usr/bin/env python3
"""活页账正式台账门考题面（test_page_ledger_gate）——v2 波三 F 验收口径。

六负例（spec-page-ledger-v2 §9，逐型红；法条映射照执法登记册 PGL 行）：
  一、篡改页（PGL-01）：改页体重写规范字节 → page_id 重算不符即红；
  二、尾截断（PGL-13）：抽掉批内最后一页 → 清单根/条数按实有页重算不符即红；
  三、冲突（PGL-09）：同租约并发落两终局事件 → 「未裁冲突」即红；
  四、缺清单（PGL-13）：已收口批（含终局事件）无清单 → 「缺清单」即红；
  五、未覆盖（PGL-14）：非控制页失去检查点覆盖 → require-checkpoint 即红；
  六、引用指空（PGL-03）：父引用指向不在册页 → 「缺父」即红。
正例：迷你全账（genesis＋租约批＋清单＋检查点）verify --require-checkpoint 绿。
在途批 pending 口径（spec §9；阈值住 core/law/ledger-policy.toml [pending]）：
  七、已开未收口批（无终局事件、无清单、新鲜）→ 绿且 detail.pending 列名不红；
  八、过期 pending（批内最新页 ts 距今超 max_age_hours）→ 红点名「pending 过期」；
  九、pending 不弱化已收口批：同账收口批再长页 → 「根不符」照红。
门注册面：
  十、GATES「台账」行（门名/CLI/参数逐字、序在执法登记前、29 门）、cli-registry
      page-ledger 行 in_gates=true 且 usage＝头注首行逐字、对齐查无红；
      gate-wiring [[gate]] name=台账 在场、cli 本体在执法面 runs 内、钉面件在盘；
  十一、门命令真身可跑且纯只读：_gate_cmd 模块形真跑生产页根 verify、页字节
      两跑零变化、读数同形。

全部测试用临时目录（生产页根只在只读面被复制/verify）；不写 ~/.sih、不碰生产库。

授权链：用户裁定 2026-12-03（活页账 v2 波次）
→ experiments/rigs/spec-page-ledger-v2.md §9（正式台账门：29 门、注册八处、
   selftest 六负例）→ 本件（考题面，兼 gate-wiring [[gate]] name=台账 的钉面件）。
跑法：cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_gate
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
import tomllib
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from cli_registry import docstring_first_line, load as load_registry  # noqa: E402
from page_ledger import cli, writer  # noqa: E402
from page_ledger.canon import canonical_json  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.policy import load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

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


def genesis(root: Path, ts: str) -> dict:
    """genesis 锚页（batch:control，唯一写路径经 writer.emit）。"""
    ar = "ar:" + "a" * 64
    return writer.emit(
        root=root, kind="genesis", entity_key=ar,
        semantic_key={"archive_root": ar},
        decision={"archive_root": ar, "archive_page_count": 0},
        payload={"archive_root": ar, "archive_page_count": 0,
                 "ledger_version": "page-v1", "created_at": ts},
        parents=[], by="moc", via="gate-test", batch_id="batch:control",
        ts=ts, policy=POLICY,
    )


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
                ts: str | None = None) -> dict:
    """迷你已收口账：genesis＋租约批（sealed→returned）＋清单〔＋合并检查点〕。"""
    ts0 = ts if ts is not None else ts_now()
    g = genesis(root, ts0)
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
            "manifest": result["manifest"], "checkpoint_logs": self_checkpoints}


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
        """负例二（PGL-13）：抽掉批内最后一页 → 清单根/条数按实有页重算不符。"""
        seed_closed(self.root, checkpoint=False)
        pages = [p for p in PageStore(self.root, policy=POLICY).iter_pages()]
        returned = next(p for p in pages if p["kind"] == "lease_event"
                        and p["public"]["event"] == "returned")
        PageStore(self.root, policy=POLICY).path_for(returned["page_id"]).unlink()
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("根不符" in p for p in problems), problems)
        self.assertTrue(any("条数不符" in p for p in problems), problems)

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
        """负例五（PGL-14）：已收口页失去检查点覆盖（删检查点页）→ require-checkpoint 红。"""
        seed_closed(self.root)
        store = PageStore(self.root, policy=POLICY)
        cp = next(p for p in store.iter_pages() if p["kind"] == "checkpoint")
        store.path_for(cp["page_id"]).unlink()
        code, detail = run_cli(["verify", "--root", str(self.root),
                                "--require-checkpoint"])
        self.assertEqual(code, 1, detail)
        problems = detail["detail"]["problems"]
        self.assertTrue(any("未被检查点覆盖" in p for p in problems), problems)
        self.assertTrue(any("batch:lease:ls-g" in p for p in problems),
                        "已收口批的页照旧页页须覆盖（在途豁免不罩已收口）")

    def test_06_dangling_reference_red(self):
        """负例六（PGL-03）：父引用指向不在册页 → 缺父红。"""
        seed_closed(self.root, checkpoint=False)
        g_id = next(p["page_id"] for p in
                    PageStore(self.root, policy=POLICY).iter_pages()
                    if p["kind"] == "genesis")
        PageStore(self.root, policy=POLICY).path_for(g_id).unlink()
        code, detail = run_cli(["verify", "--root", str(self.root)])
        self.assertEqual(code, 1, detail)
        self.assertTrue(any("缺父" in p and g_id in p
                            for p in detail["detail"]["problems"]),
                        detail["detail"]["problems"])


# ── 在途批 pending 口径（spec §9；阈值住政策件 [pending]） ─────────────────
class PendingFace(GateFixture):
    def test_20_inflight_batch_pending_green(self):
        """已开未收口批（无终局事件、无清单、新鲜）→ 绿且 detail.pending 列名。

        require-checkpoint 下也不红：在途批页豁免覆盖点名（判 pending 不判未覆盖），
        「列 pending 不红」对清单面与覆盖面同口径。
        """
        g = genesis(self.root, ts_now())
        lease_emit(self.root, "ls-p", "sealed", ts=ts_now(1),
                   parents=(g["page_id"],))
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
        """GATES「台账」行逐字、序在执法登记前、总门数 29（spec §9）。"""
        import gates as gates_mod
        row = next((g for g in gates_mod.GATES if g[0] == "台账"), None)
        self.assertIsNotNone(row, "GATES 缺「台账」行")
        self.assertEqual(row[1], "page-ledger")
        self.assertEqual(row[2], GATE_CMD)
        names = [g[0] for g in gates_mod.GATES]
        self.assertEqual(len(names), 29, "正式台账门批定稿 29 道（spec v2 §9）")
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
                      "钉面须含本考题面（六负例＋注册面）")


# ── 门命令真身：模块形可跑、纯只读 ────────────────────────────────────────
class GateReadOnly(unittest.TestCase):
    def test_50_gate_cmd_module_form_runs_production_ledger(self):
        """_gate_cmd 对子包件机械转 -m 形且真跑绿（生产页根 verify）。"""
        import gates as gates_mod
        cmd = gates_mod._gate_cmd("py/page_ledger/cli.py", GATE_CMD)
        self.assertEqual(cmd[1], "-m", "py/ 子包件必须转模块形（直跑必 ImportError）")
        self.assertEqual(cmd[2], "page_ledger.cli")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO / "py") + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        proc = subprocess.run(cmd, cwd=str(REPO), env=env,
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0,
                         f"生产页根 verify 门命令真跑红：{proc.stdout[-400:]}"
                         f"{proc.stderr[-400:]}")
        last = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(last["status"], "ok")
        self.assertGreaterEqual(last["detail"]["checkpoints"], 1)

    def test_51_verify_is_readonly_and_stable(self):
        """纯只读：复制生产页根连跑两趟 verify——页字节零变化、读数同形；无索引也绿。"""
        src = REPO / "ledger"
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
        self.assertEqual((code1, code2), (0, 0))
        self.assertEqual(d1["detail"]["pages"], d2["detail"]["pages"])
        self.assertEqual(d1["detail"]["problems"], d2["detail"]["problems"])


if __name__ == "__main__":
    unittest.main()
