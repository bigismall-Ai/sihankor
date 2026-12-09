"""活页账 v2 G 席考题面（test_page_ledger_cluster）——work 簇路由＋语义候选附注。

法源：spec-page-ledger-v2.md §10（复用 conflict_resolved、候选只列不判、unknown 退人、
不自动取消在跑活）＋ plan-page-ledger-v2-detailed.md W9；执法面
py/page_ledger/cluster.py（簇页构建/查询/applied/路由）＋ py/taskbook.py 的
dispatch 簇指路与 dedupe 附注（不改 D 的精确闸判据）。

考题型（每型红得起来——断言「路由」与「页在/不在」，不抄闭集字面量）：
  一、簇页构建：public 恰三键、chosen 恰三键、resolved 含 canonical、human_by_required
     （机器 by 红）、relation/confidence/members 越形红、resolves 随 refs 落 page: 引用；
  二、幂等：同输入同页 ID；sign_cluster 重签同页（store 幂等，不双页）；
  三、查询：clusters/for_work 成员与 canonical 视角；resolves 指空／指非成员派工页红；
  四、applied：派工页（后代）refs 带 page:<簇页 ID>＝True；非后代引用＝False；
  五、路由：成员拒派指路 canonical；canonical 未 applied 放行随引用；已 applied 不另设
     闸（pass＋标记，D 精确闸照常）；多簇异 canonical／同 canonical 多页＝退人；
     坏 work_key 不归本件管（pass 空手）；簇页读红＝退人；
  六、派单面（沙箱仓＋假后端，页账旗 on）：
     a. 同活不同说法→候选附注但放行（dedupe.candidates 点名既有活，verdict ok）；
     b. 人签 cluster 后成员新派→拒派指路 canonical；canonical 新派→放行且派工页
        随发 page:<簇页 ID>（applied）；canonical 再派→D 精确闸 active 拒；
     c. 像但不同→放行无阻（候选在、簇不在）；
     d. 塔/眼缺席（旗关）→注记不抛；页账旗 off→整面旁路（无 dedupe/cluster 键）；
     e. 簇页读红（chosen 坏形）→拒派退人（fail-closed unknown）；
     f. 不自动取消在跑活：簇签后成员的派工页/租约/运行行原样（反例）。

跑法（PY312 绝对路径；从 runtime 跑）：
  env PYTHONPATH=.:../py SIH_LEDGER_DB=/tmp/v2g-old.sqlite \\
    python3.12 -m unittest tests.test_page_ledger_cluster
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import taskbook  # noqa: E402
# 待开口：taskbook 的函数级读面（dispatch／collect／cancel／runs 已有登记命令口，
# 本文件已改经 boot.call；其余 load_policy／append_run_event／load_runs／
# summarize_runs／dispatch 的假后端注入无命令口）——待设备开口
# 「可注入替身后端／可指定账路的命令口」。
from page_ledger import writer  # noqa: E402
from page_ledger.cluster import (  # noqa: E402
    CLUSTER_PREFIX, applied, build_cluster, clusters, for_work, route, sign_cluster,
)
from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.init import init_root  # noqa: E402
from page_ledger.page import build_page, validate_page  # noqa: E402
from page_ledger.policy import load_policy as page_load_policy  # noqa: E402
from page_ledger.store import PageStore  # noqa: E402

from tests.test_page_ledger_work_gate import (  # noqa: E402 同源夹具复用（只取常量）
    WORK_SPEC,
)
from tests.test_taskbook2 import (  # noqa: E402 沙箱仓与假后端夹具同源复用
    _fake_agent, _fake_prober, _git, _sandbox,
)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

from tests._ledger_mode import ModeSwitch  # noqa: E402

POLICY = page_load_policy()
PAGE_POLICY = page_load_policy()
TS = "2026-12-03T00:00:00Z"
TS2 = "2026-12-03T00:00:01Z"
TS3 = "2026-12-03T00:00:02Z"
TS4 = "2026-12-03T00:00:03Z"
WK_A = "wk:" + "a" * 64
WK_B = "wk:" + "b" * 64
WK_C = "wk:" + "c" * 64
ENV_KEYS = ("SIH_LEDGER_DB", "SIH_PAGE_LEDGER", "SIH_LEDGER_HOME",
            "SIH_BATCH_ID", "SIH_SESSION_ID",
            "SIH_WORK_DEDUPE_TOWER", "SIH_WORK_DEDUPE_EYE")


# ── 通用夹具（in-memory 页面单元测试） ────────────────────────────────────
def make_genesis() -> dict:
    return build_page(
        kind="genesis",
        entity_key="ar:" + "a" * 64,
        semantic_key={"archive_root": "ar:" + "a" * 64},
        decision={"archive_root": "ar:" + "a" * 64, "archive_page_count": 0},
        public={"archive_root": "ar:" + "a" * 64, "archive_page_count": 0,
                "ledger_version": "page-v1", "created_at": TS},
        commitment=None,
        content_ref=None,
        parents=(),
        by="moc",
        via="cluster-test",
        ts=TS,
        batch_id="batch:control",
        policy=POLICY,
    )


def make_dispatch(parents, *, wk=WK_A, lease_id="l1", fence=1, status="active",
                  refs=(), ts=TS2, batch_id="batch:b1") -> dict:
    public = {"work_key": wk, "intent_id": "ih:" + "1" * 16,
              "lease_id": lease_id, "fence": fence, "status": status}
    decision = {"work_key": wk, "lease_id": lease_id, "fence": fence,
                "status": status}
    return build_page(
        kind="work_dispatch",
        entity_key=wk,
        semantic_key={"work_key": wk},
        decision=decision,
        public=public,
        commitment=None,
        content_ref=None,
        refs=list(refs),
        parents=parents,
        by="taskbook",
        via="taskbook.py",
        ts=ts,
        batch_id=batch_id,
        policy=POLICY,
    )


def make_cluster(parents, *, canonical=WK_A, relation="same", confidence=0.9,
                 members=(WK_A, WK_B), resolves=(), ts=TS3,
                 batch_id="batch:cluster:t1", by="moc", via="cluster-test") -> dict:
    return build_cluster(canonical=canonical, relation=relation,
                         confidence=confidence, members=list(members),
                         resolves=list(resolves), by=by, via=via, ts=ts,
                         batch_id=batch_id, parents=parents, policy=POLICY)


def pid(page: dict) -> str:
    return page["page_id"]


# ==========================================================================
# 一～二：构建与幂等
# ==========================================================================
class BuildClusterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.g = make_genesis()

    def test_01_shape_and_page_model(self) -> None:
        page = make_cluster((pid(self.g),), resolves=[])
        self.assertEqual(validate_page(page, POLICY), [])
        self.assertEqual(page["kind"], "conflict_resolved")
        self.assertEqual(page["entity_key"], CLUSTER_PREFIX + WK_A)
        self.assertEqual(set(page["public"]), {"conflict_key", "chosen", "resolved"})
        self.assertEqual(page["public"]["chosen"],
                         {"canonical": WK_A, "relation": "same", "confidence": 0.9})
        self.assertEqual(page["public"]["resolved"], sorted([WK_A, WK_B]))
        self.assertNotIn("resolves", page, "空 resolves＝纯前瞻并簇（字段不落）")

    def test_02_idempotent_same_input_same_page(self) -> None:
        p1 = make_cluster((pid(self.g),))
        p2 = make_cluster((pid(self.g),))
        self.assertEqual(pid(p1), pid(p2), "同输入同页（页 ID 自寻址）")
        self.assertEqual(p1["public"]["resolved"], p2["public"]["resolved"])

    def test_03_resolves_carries_page_refs(self) -> None:
        d1 = make_dispatch((pid(self.g),), wk=WK_A)
        d2 = make_dispatch((pid(self.g),), wk=WK_B, lease_id="l2")
        page = make_cluster((pid(d1), pid(d2)), resolves=[pid(d1), pid(d2)])
        self.assertEqual(validate_page(page, POLICY), [])
        self.assertEqual(page["resolves"], sorted([pid(d1), pid(d2)]))
        self.assertEqual(page["refs"], sorted([f"page:{pid(d1)}", f"page:{pid(d2)}"]))

    def test_04_machine_by_rejected(self) -> None:
        with self.assertRaises(PageLedgerError) as ctx:
            make_cluster((pid(self.g),), by="taskbook")
        self.assertIn("human_names", str(ctx.exception), "by 必须人（human_by_required）")

    def test_05_bad_shapes_rejected(self) -> None:
        with self.assertRaises(PageLedgerError):
            make_cluster((pid(self.g),), relation="merge")
        with self.assertRaises(PageLedgerError):
            make_cluster((pid(self.g),), confidence=1.5)
        with self.assertRaises(PageLedgerError):
            make_cluster((pid(self.g),), confidence="high")
        with self.assertRaises(PageLedgerError):
            make_cluster((pid(self.g),), members=[WK_A], canonical=WK_A)
        with self.assertRaises(PageLedgerError):
            make_cluster((pid(self.g),), members=[WK_B, WK_C], canonical=WK_A)
        with self.assertRaises(PageLedgerError):
            make_cluster((pid(self.g),), resolves=["lease:l1"])


class SignClusterTest(unittest.TestCase):
    """二（续）：sign_cluster 入账——重签同页幂等（store 不双页）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cluster-sign-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "pageroot"
        init_root(self.root)
        ar = "ar:" + "a" * 64
        writer.emit(root=self.root, kind="genesis", entity_key=ar,
                    semantic_key={"archive_root": ar},
                    decision={"archive_root": ar, "archive_page_count": 0},
                    payload={"archive_root": ar, "archive_page_count": 0,
                             "ledger_version": "page-v1", "created_at": TS},
                    parents=[], by="moc", via="cluster-test",
                    batch_id="batch:control", ts=TS, policy=POLICY)

    def _sign(self, parents=None) -> dict:
        return sign_cluster(root=self.root, canonical=WK_A, relation="same",
                            confidence=0.9, members=[WK_A, WK_B], resolves=[],
                            by="moc", via="cluster-test", ts=TS2,
                            batch_id="batch:cluster:t1", parents=parents,
                            policy=POLICY)

    def test_resign_same_page(self) -> None:
        genesis = list(PageStore(self.root, policy=POLICY).iter_pages())[0]
        p1 = self._sign(parents=(genesis["page_id"],))
        p2 = self._sign(parents=(genesis["page_id"],))
        self.assertEqual(pid(p1), pid(p2), "同输入（含父）同页——幂等")
        pages = list(PageStore(self.root, policy=POLICY).iter_pages())
        cluster_pages = [p for p in pages if p["kind"] == "conflict_resolved"]
        self.assertEqual(len(cluster_pages), 1, "重签不双页（store 幂等）")

    def test_auto_parent_chains_after_head(self) -> None:
        p1 = self._sign()
        p2 = self._sign()
        self.assertNotEqual(pid(p1), pid(p2),
                            "parents=None 定头随链走——第二签接在第一签后（合法新页）")
        self.assertEqual(p2["parents"], [pid(p1)])


# ==========================================================================
# 三～五：查询／applied／路由（in-memory）
# ==========================================================================
class QueryRouteBase(unittest.TestCase):
    def setUp(self) -> None:
        self.g = make_genesis()
        self.da = make_dispatch((pid(self.g),), wk=WK_A, lease_id="l1")
        self.db = make_dispatch((pid(self.da),), wk=WK_B, lease_id="l2")
        # 簇：canonical=WK_A，成员 {WK_A, WK_B}，resolves 指成员派工页（B 的）。
        self.cluster = make_cluster((pid(self.db),), canonical=WK_A,
                                    resolves=[pid(self.db)])
        self.pages = [self.g, self.da, self.db, self.cluster]


class ClustersQueryTest(QueryRouteBase):
    def test_01_clusters_found(self) -> None:
        found = clusters(self.pages, POLICY)
        self.assertEqual([pid(p) for p in found], [pid(self.cluster)])

    def test_02_for_work_views(self) -> None:
        view_b = for_work(self.pages, WK_B, POLICY)
        self.assertEqual([pid(p) for p in view_b["member_of"]], [pid(self.cluster)])
        self.assertEqual(view_b["canonical_of"], [])
        view_a = for_work(self.pages, WK_A, POLICY)
        self.assertEqual([pid(p) for p in view_a["canonical_of"]], [pid(self.cluster)])
        self.assertEqual(view_a["member_of"], [])
        view_c = for_work(self.pages, WK_C, POLICY)
        self.assertEqual(view_c, {"member_of": [], "canonical_of": []})
        self.assertEqual(for_work(self.pages, "junk", POLICY),
                         {"member_of": [], "canonical_of": []},
                         "坏 work_key 不落任何簇视角")

    def test_03_resolves_dangling_red(self) -> None:
        bad = make_cluster((pid(self.db),), canonical=WK_A,
                           resolves=["pg:" + "9" * 64])
        with self.assertRaises(PageLedgerError) as ctx:
            clusters(self.pages + [bad], POLICY)
        self.assertIn("指空", str(ctx.exception))

    def test_04_resolves_non_member_red(self) -> None:
        dc = make_dispatch((pid(self.db),), wk=WK_C, lease_id="l3")
        bad = make_cluster((pid(dc),), canonical=WK_A, resolves=[pid(dc)])
        with self.assertRaises(PageLedgerError) as ctx:
            clusters(self.pages + [dc, bad], POLICY)
        self.assertIn("非成员", str(ctx.exception))

    def test_05_bad_chosen_red(self) -> None:
        key = CLUSTER_PREFIX + WK_A
        bad = build_page(
            kind="conflict_resolved",
            entity_key=key,
            semantic_key={"conflict_key": key},
            decision={"chosen": {"canonical": WK_A}, "resolved": [WK_A, WK_B]},
            public={"conflict_key": key, "chosen": {"canonical": WK_A},
                    "resolved": [WK_A, WK_B]},
            commitment=None,
            content_ref=None,
            refs=[],
            parents=(pid(self.cluster),),
            by="moc",
            via="cluster-test",
            ts=TS4,
            batch_id="batch:cluster:bad",
            policy=POLICY,
        )
        self.assertEqual(validate_page(bad, POLICY), [], "页模型过关（chosen 对页模型不透明）")
        with self.assertRaises(PageLedgerError):
            clusters(self.pages + [bad], POLICY)


class AppliedTest(QueryRouteBase):
    def test_01_not_applied_before_descendant(self) -> None:
        self.assertFalse(applied(self.pages, self.cluster, POLICY))

    def test_02_applied_by_descendant_dispatch_ref(self) -> None:
        dc = make_dispatch((pid(self.cluster),), wk=WK_A, lease_id="l3",
                           refs=[f"page:{pid(self.cluster)}"], ts=TS4)
        self.assertTrue(applied(self.pages + [dc], self.cluster, POLICY))

    def test_03_non_descendant_ref_not_applied(self) -> None:
        # 并发旁枝（非后代）带同款引用——不算施用（spec：须后代页）。
        sibling = make_dispatch((pid(self.g),), wk=WK_A, lease_id="lx",
                                refs=[f"page:{pid(self.cluster)}"], ts=TS4,
                                batch_id="batch:b2")
        self.assertEqual(validate_page(sibling, POLICY), [])
        self.assertFalse(applied(self.pages + [sibling], self.cluster, POLICY))


class RouteTest(QueryRouteBase):
    def test_01_no_cluster_no_route_change(self) -> None:
        res = route(WK_C, self.pages, POLICY)
        self.assertEqual(res["verdict"], "pass")
        self.assertIsNone(res["cluster_page_id"])
        self.assertFalse(res["applied"])

    def test_02_member_rejected_pointing_canonical(self) -> None:
        res = route(WK_B, self.pages, POLICY)
        self.assertEqual(res["verdict"], "reject")
        self.assertEqual(res["detail"]["status"], "cluster-member")
        self.assertEqual(res["detail"]["canonical"], WK_A)
        self.assertEqual(res["cluster_page_id"], pid(self.cluster))

    def test_03_canonical_pass_with_ref_when_not_applied(self) -> None:
        res = route(WK_A, self.pages, POLICY)
        self.assertEqual(res["verdict"], "pass")
        self.assertEqual(res["cluster_page_id"], pid(self.cluster))
        self.assertFalse(res["applied"])

    def test_04_canonical_applied_annotated_not_gated(self) -> None:
        dc = make_dispatch((pid(self.cluster),), wk=WK_A, lease_id="l3",
                           refs=[f"page:{pid(self.cluster)}"], ts=TS4)
        res = route(WK_A, self.pages + [dc], POLICY)
        self.assertEqual(res["verdict"], "pass", "已 applied 不另设闸（D 精确闸照常判）")
        self.assertTrue(res["applied"])

    def test_05_member_multi_canonical_human_fallback(self) -> None:
        other = make_cluster((pid(self.cluster),), canonical=WK_C,
                             members=[WK_C, WK_B], resolves=[pid(self.db)],
                             ts=TS4, batch_id="batch:cluster:t2")
        res = route(WK_B, self.pages + [other], POLICY)
        self.assertEqual(res["verdict"], "reject")
        self.assertEqual(res["detail"]["status"], "unknown", "多簇异 canonical＝退人")
        self.assertIn(WK_A, res["detail"]["canonicals"])
        self.assertIn(WK_C, res["detail"]["canonicals"])

    def test_06_same_canonical_multi_cluster_human_fallback(self) -> None:
        other = make_cluster((pid(self.cluster),), canonical=WK_A,
                             members=[WK_A, WK_C], resolves=[],
                             ts=TS4, batch_id="batch:cluster:t3")
        res = route(WK_A, self.pages + [other], POLICY)
        self.assertEqual(res["verdict"], "reject")
        self.assertEqual(res["detail"]["status"], "unknown", "同 canonical 多份簇页＝退人")

    def test_07_bad_work_key_no_opinion(self) -> None:
        res = route("not-a-wk", self.pages, POLICY)
        self.assertEqual(res["verdict"], "pass")
        self.assertIsNone(res["cluster_page_id"], "坏形不归簇管（D 精确闸自会 unknown 退人）")

    def test_08_red_cluster_page_human_fallback(self) -> None:
        key = CLUSTER_PREFIX + WK_C
        bad = build_page(
            kind="conflict_resolved",
            entity_key=key,
            semantic_key={"conflict_key": key},
            decision={"chosen": {"canonical": WK_C}, "resolved": [WK_A, WK_C]},
            public={"conflict_key": key, "chosen": {"canonical": WK_C},
                    "resolved": [WK_A, WK_C]},
            commitment=None,
            content_ref=None,
            refs=[],
            parents=(pid(self.cluster),),
            by="moc",
            via="cluster-test",
            ts=TS4,
            batch_id="batch:cluster:bad",
            policy=POLICY,
        )
        res = route(WK_C, self.pages + [bad], POLICY)
        self.assertEqual(res["verdict"], "reject", "簇页读红＝fail-closed 退人")
        self.assertEqual(res["detail"]["status"], "unknown")


# ==========================================================================
# 六：派单面（沙箱仓＋假后端；页账旗 on；塔/眼旗关＝注记退精确层）
# ==========================================================================
def _reworded(title: str, goal: str) -> str:
    """从 WORK_SPEC 派生考题书：换标题＋换一句话目标行（骨架/验收节原样保留）。"""
    return WORK_SPEC.replace(
        "# workgate 派单判重 · 施工图", f"# {title} · 施工图").replace(
        "> 一句话目标：**让 dispatch 走 work gate 只派一次**。",
        f"> 一句话目标：**{goal}**。")


SPEC_A = _reworded("cluster-a 台账判重", "给台账判重加派单门禁")
SPEC_B = _reworded("cluster-b 台账判重", "给台账判重把派单门禁补齐")
SPEC_C = _reworded("cluster-c 台账外验", "给台账外验加裸跑验真门禁")
SPEC_Z = _reworded("cluster-z 台账签收", "给台账判重补签收门禁")


class ClusterDispatchBase(unittest.TestCase):
    """共用夹具：沙箱仓（真 git）＋临时页根/临时库；页账旗 on；塔/眼旗关。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cluster-dispatch-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = _sandbox(self.tmp)
        self.page_root = self.tmp / "pageroot"
        self.db = self.tmp / "ledger.sqlite"
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        self.addCleanup(self._restore_env)
        self.setenv("SIH_LEDGER_DB", str(self.db))
        self.policy = taskbook.load_policy(
            PATHS.get("core_law") / "taskbook-policy.toml")
        self._genesis()
        # 模式开关（沙箱政策件；旧旗已作废——见 runtime/tests/_ledger_mode.py）。
        self._mode_switch = ModeSwitch()
        self.addCleanup(self._mode_switch.close)
        self.flag_on()
        os.environ["SIH_WORK_DEDUPE_TOWER"] = "off"
        os.environ["SIH_WORK_DEDUPE_EYE"] = "off"

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def setenv(self, key: str, value: str | None) -> None:
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value

    def flag_on(self) -> None:
        """双写开着——模式判据走**沙箱政策件**的 [page.mode] 段（旧旗 SIH_PAGE_LEDGER 已作废）。"""
        self._mode_switch.on()
        self.setenv("SIH_LEDGER_HOME", str(self.page_root))

    def flag_off(self) -> None:
        self._mode_switch.off()      # 模式回缺省（旧旗已作废）
        self.setenv("SIH_LEDGER_HOME", None)

    def _genesis(self) -> None:
        init_root(self.page_root)
        ar = "ar:" + "a" * 64
        writer.emit(root=self.page_root, kind="genesis", entity_key=ar,
                    semantic_key={"archive_root": ar},
                    decision={"archive_root": ar, "archive_page_count": 0},
                    payload={"archive_root": ar, "archive_page_count": 0,
                             "ledger_version": "page-v1", "created_at": TS},
                    parents=[], by="moc", via="cluster-test",
                    batch_id="batch:control", ts=TS, policy=PAGE_POLICY)

    # ── 动作 ─────────────────────────────────────────────────────────────
    def dispatch(self, spec_text: str, *, name: str, branch: str,
                 rerun_of: str = "") -> dict:
        spec = self.repo / name
        spec.write_text(spec_text, encoding="utf-8")
        return taskbook.dispatch(spec, policy=self.policy, backend="mcode-exec",
                                 seat="g", branch=branch, repo_dir=self.repo,
                                 runner=_fake_agent(True), prober=_fake_prober,
                                 rerun_of=rerun_of)

    def sign(self, *, canonical: str, members: list[str], resolves: list[str],
             ts: str = TS2, batch_id: str = "batch:cluster:t1") -> dict:
        return sign_cluster(root=self.page_root, canonical=canonical,
                            relation="same", confidence=0.9, members=members,
                            resolves=resolves, by="moc", via="ZCode", ts=ts,
                            batch_id=batch_id, policy=PAGE_POLICY)

    def dispatch_page_of(self, wk: str) -> dict:
        hits = [p for p in self.pages() if p.get("kind") == "work_dispatch"
                and p["public"].get("work_key") == wk]
        self.assertEqual(len(hits), 1, f"wk {wk[:14]}… 恰一张派工页")
        return hits[0]

    # ── 读数 ─────────────────────────────────────────────────────────────
    def pages(self) -> list[dict]:
        return list(PageStore(self.page_root, policy=PAGE_POLICY).iter_pages())

    def run_rows(self) -> list[dict]:
        ledger = self.repo / str(self.policy["runs"]["path"])
        rows, problems = taskbook.load_runs(ledger, self.policy)
        self.assertEqual(problems, [], "运行账装载须绿")
        return rows

    def lease_rows(self) -> list[dict]:
        import lease  # noqa: PLC0415
        # 待开口：lease 的函数级读面（load_policy／load_ledger／seal／renew／cancel／
        # derive／append_event 等）无命令口——CLI 注册表「lease」行只有 status／renew／
        # cancel／sweep 四口，且都只认本仓（无 --repo 参数）；待设备开口
        # 「可指定账路/仓位的命令口」。
        lease_policy = lease.load_policy()
        path = self.repo / str(lease_policy["ledger"]["path"])
        rows, problems = lease.load_ledger(path, lease_policy)
        self.assertEqual(problems, [], "租约账装载须绿")
        return rows

    def branches(self) -> list[str]:
        out = _git(self.repo, "branch", "--list", "--format=%(refname:short)",
                   check=True).stdout
        return [ln.strip() for ln in out.splitlines() if ln.strip()]


class CandidateNoteTest(ClusterDispatchBase):
    """六.a：同活不同说法→候选附注但放行。"""

    def test_01_reworded_same_work_passes_with_candidate_note(self) -> None:
        first = self.dispatch(SPEC_A, name="a.md", branch="law/cluster-a")
        self.assertEqual(first["status"], "ok", first.get("detail"))
        wk_a = first["detail"]["work_key"]
        second = self.dispatch(SPEC_B, name="b.md", branch="law/cluster-b")
        self.assertEqual(second["status"], "ok",
                         "换说法尚未人签簇＝放行（精确层 wk 不同）")
        self.assertNotEqual(second["detail"]["work_key"], wk_a)
        dedupe = second["detail"].get("dedupe")
        self.assertIsInstance(dedupe, dict, "派单报告附注须带语义候选面")
        self.assertIn(wk_a, [row["key"] for row in dedupe["candidates"]],
                      "既有活被点名候选（只列不判）")
        self.assertFalse(dedupe["judged"], "塔/眼旗关＝未经语义打分（退人复核注记）")
        self.assertTrue(any("退人" in note or "复核" in note
                            for note in dedupe["notes"]), str(dedupe["notes"]))
        self.assertNotIn("cluster", second["detail"], "无 cluster 页不改路由")


class ClusterRoutingDispatchTest(ClusterDispatchBase):
    """六.b：人签 cluster 后——成员新派指路 canonical；canonical 新派随引用；再派 active 拒。"""

    def test_02_member_redirect_then_canonical_dispatch_marks_applied(self) -> None:
        first = self.dispatch(SPEC_B, name="b.md", branch="law/cluster-b")
        self.assertEqual(first["status"], "ok")
        wk_b = first["detail"]["work_key"]
        wk_a = taskbook._work_key_of(SPEC_A, self.policy)
        wk_z = taskbook._work_key_of(SPEC_Z, self.policy)
        self.assertRegex(wk_a, r"^wk:[0-9a-f]{64}$")
        self.assertNotIn(wk_z, (wk_a, wk_b), "Z 是从未派过的第三说法（成员）")
        b_page = self.dispatch_page_of(wk_b)
        cluster = self.sign(canonical=wk_a, members=[wk_a, wk_b, wk_z],
                            resolves=[b_page["page_id"]])
        self.assertEqual(cluster["by"], "moc", "簇页必人签")
        # 从未派过的成员新派：D 闸 none 放行 → 簇路由拒派并指路 canonical。
        member_try = self.dispatch(SPEC_Z, name="z.md", branch="law/cluster-z")
        self.assertEqual(member_try["status"], "reject")
        detail = member_try["detail"]
        self.assertEqual(detail["status"], "cluster-member")
        self.assertEqual(detail["canonical"], wk_a)
        self.assertEqual(detail["cluster_page_id"], cluster["page_id"])
        self.assertEqual(detail["work_key"], wk_z, "被拒的正是成员说法本身")
        self.assertFalse([r for r in self.run_rows()
                          if r.get("branch") == "law/cluster-z"],
                         "成员拒派不落运行行（建场前拒）")
        self.assertNotIn("law/cluster-z", self.branches(), "成员拒派不建场")
        # canonical 新派：放行，派工页随发 page:<簇页 ID>——applied。
        canon = self.dispatch(SPEC_A, name="a.md", branch="law/cluster-a")
        self.assertEqual(canon["status"], "ok", canon.get("detail"))
        self.assertEqual(canon["detail"]["work_key"], wk_a)
        self.assertEqual(canon["detail"]["cluster"]["cluster_page_id"],
                         cluster["page_id"])
        a_page = self.dispatch_page_of(wk_a)
        self.assertIn(f"page:{cluster['page_id']}", a_page["refs"],
                      "canonical 派工页随发簇引用（发射即施用）")
        self.assertTrue(applied(self.pages(), cluster, PAGE_POLICY))
        # canonical 再派：D 精确闸照常 active 拒（簇不另设闸）。
        again = self.dispatch(SPEC_A, name="a2.md", branch="law/cluster-a2")
        self.assertEqual(again["status"], "reject")
        self.assertEqual(again["detail"]["status"], "active")

    def test_03_member_annotation_on_active_reject(self) -> None:
        """成员在跑时再派成员说法：D 闸 active 拒（原判据），报告附簇指路。"""
        first = self.dispatch(SPEC_B, name="b.md", branch="law/cluster-b")
        wk_b = first["detail"]["work_key"]
        wk_a = taskbook._work_key_of(SPEC_A, self.policy)
        self.sign(canonical=wk_a, members=[wk_a, wk_b], resolves=[])
        second = self.dispatch(SPEC_B, name="b3.md", branch="law/cluster-b3")
        self.assertEqual(second["status"], "reject")
        self.assertEqual(second["detail"]["status"], "active", "D 精确闸判据不变")
        self.assertEqual(second["detail"]["cluster"]["canonical"], wk_a,
                         "拒派报告附簇指路")


class SimilarButDifferentTest(ClusterDispatchBase):
    """六.c：像但不同→放行无阻（候选在、簇不在）。"""

    def test_04_similar_but_different_passes(self) -> None:
        first = self.dispatch(SPEC_A, name="a.md", branch="law/cluster-a")
        self.assertEqual(first["status"], "ok")
        wk_a = first["detail"]["work_key"]
        other = self.dispatch(SPEC_C, name="c.md", branch="law/cluster-c")
        self.assertEqual(other["status"], "ok", "共享词族但确是两件活＝放行")
        self.assertNotEqual(other["detail"]["work_key"], wk_a)
        dedupe = other["detail"]["dedupe"]
        self.assertIn(wk_a, [row["key"] for row in dedupe["candidates"]],
                      "候选照列（只列不判）")
        self.assertEqual(clusters(self.pages(), PAGE_POLICY), [], "未签簇＝零簇页")
        self.assertNotIn("cluster", other["detail"])
        third = self.dispatch(SPEC_C, name="c2.md", branch="law/cluster-c2")
        self.assertEqual(third["status"], "reject", "同 work_key 二派仍被精确闸拒")


class NoteBypassTest(ClusterDispatchBase):
    """六.d：塔/眼缺席注记不抛；页账旗 off＝整面旁路。"""

    def test_05_absent_equipment_noted_not_raised(self) -> None:
        first = self.dispatch(SPEC_A, name="a.md", branch="law/cluster-a")
        self.assertEqual(first["status"], "ok", first.get("detail"))
        self.assertEqual(first["detail"]["dedupe"]["candidates"], [],
                         "首单无语料＝零候选（零命中注记退精确层）")
        second = self.dispatch(SPEC_C, name="c.md", branch="law/cluster-c")
        self.assertEqual(second["status"], "ok", second.get("detail"))
        dedupe = second["detail"]["dedupe"]
        self.assertTrue(dedupe["candidates"], "有候选才上设备解析")
        notes = "；".join(dedupe["notes"])
        self.assertIn("塔按旗关闭", notes, str(dedupe["notes"]))
        self.assertIn("眼按政策关闭", notes, str(dedupe["notes"]))
        self.assertFalse(dedupe["judged"])

    def test_06_flag_off_bypasses_both_notes(self) -> None:
        self.flag_off()
        first = self.dispatch(SPEC_A, name="a.md", branch="law/cluster-a")
        self.assertEqual(first["status"], "ok")
        self.assertNotIn("dedupe", first["detail"])
        self.assertNotIn("cluster", first["detail"])
        second = self.dispatch(SPEC_A, name="a2.md", branch="law/cluster-a2")
        self.assertEqual(second["status"], "ok", "旗 off＝精确闸整面旁路（旧路一字不变）")
        self.assertEqual([p for p in self.pages() if p.get("kind") == "work_dispatch"],
                         [], "页根零新页")


class RedClusterFallbackTest(ClusterDispatchBase):
    """六.e：簇页读红→拒派退人（fail-closed unknown）。"""

    def test_07_bad_cluster_page_falls_back_to_human(self) -> None:
        wk_a = taskbook._work_key_of(SPEC_A, self.policy)
        key = CLUSTER_PREFIX + wk_a
        writer.emit(root=self.page_root, kind="conflict_resolved",
                    entity_key=key, semantic_key={"conflict_key": key},
                    decision={"chosen": {"canonical": wk_a},
                              "resolved": [wk_a, WK_C]},
                    payload={"conflict_key": key, "chosen": {"canonical": wk_a},
                             "resolved": [wk_a, WK_C]},
                    refs=[], by="moc", via="cluster-test",
                    batch_id="batch:cluster:bad", ts=TS, policy=PAGE_POLICY)
        res = self.dispatch(SPEC_A, name="a.md", branch="law/cluster-a")
        self.assertEqual(res["status"], "reject", "簇页坏形＝fail-closed，不静默放行")
        self.assertEqual(res["detail"]["status"], "unknown")
        self.assertIn("cluster", res["detail"]["reason"])


class NoAutoCancelTest(ClusterDispatchBase):
    """六.f：不自动取消在跑活的反例——簇签后成员的页/租约/运行行原样。"""

    def test_08_cluster_does_not_cancel_running_member(self) -> None:
        first = self.dispatch(SPEC_B, name="b.md", branch="law/cluster-b")
        self.assertEqual(first["status"], "ok")
        wk_b = first["detail"]["work_key"]
        b_lease = first["detail"]["lease_id"]
        b_page = self.dispatch_page_of(wk_b)
        wk_a = taskbook._work_key_of(SPEC_A, self.policy)
        cluster = self.sign(canonical=wk_a, members=[wk_a, wk_b],
                            resolves=[b_page["page_id"]])
        canon = self.dispatch(SPEC_A, name="a.md", branch="law/cluster-a")
        self.assertEqual(canon["status"], "ok", canon.get("detail"))
        # 反例断言：成员的在跑活原样——不取消、不改页、不动租约。
        self.assertEqual(self.dispatch_page_of(wk_b)["public"]["status"], "active",
                         "成员派工页仍 active（簇只改以后路由）")
        rows = self.run_rows()
        self.assertFalse([r for r in rows if r.get("event") == "cancelled"],
                         "运行账零 cancelled 行")
        leases = self.lease_rows()
        self.assertFalse([r for r in leases if r.get("event") == "cancelled"
                          and r.get("lease_id") == b_lease],
                         "成员租约未被动过")
        self.assertIn("law/cluster-b", self.branches(), "成员工地仍在场")
        self.assertTrue(applied(self.pages(), cluster, PAGE_POLICY),
                        "canonical 已随簇引用施用")


if __name__ == "__main__":
    unittest.main()
