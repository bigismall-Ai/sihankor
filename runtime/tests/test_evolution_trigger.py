"""触发器（evolution）执法面：考题七型——纯机械面。

法源：暂无（触发器判据的数学化候后续立法；本批先码后法、挂黄牌 provisional）；
判据：core/law/evolution-policy.toml（巡检源闭集／严重度与优先级映射／容量阀两参／
      涉法前缀闭集／建议单骨架模板）。
账：core/law/evolution.ndjson（建议账）＋core/law/evolution-dispatch.ndjson（派单账）。
测试里不抄闭集进断言字面量——闭集的真身在政策件；本文件顶部的「预注册」块是
开考前写死的预期（实现不得回改它去迎合实现）。

考题七型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① idle 合法态：无病灶夹具 → patrol 零建议零派单（不是红，是合法态）；
  ② 黄牌夹具 → 产出建议单恰 N 份，每份带病灶引用＋优先级；
  ③ 涉法病灶（证据触及 core/mathematical-model/）→ 只产建议，--dispatch 也不派；
  ④ 容量阀：夹具超限 → 建议照产、dispatch 拒＋如实报「容量满」；
  ⑤ 幂等：同日重跑 → 建议去重（病灶指纹）；
  ⑥ 优先级闭集越值拒载（政策件装载即验）；
  ⑦ 建议单真派单走 dispatch：dry-run 与 dispatch 的差集实录（派单面用可注入的
     记录式派单器——真派单器 default_dispatcher 走 taskbook dispatch 的完整验收链，
     考题面不真起后端会话，免得在 CI 里拉起后台代理）。

诚实面（前置说明，不藏）：本件全在临时沙箱仓里跑（临时目录＋真文件件），不碰仓内
主检出、不联网、不碰 runtime/bench/** 任何文件。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import evolution  # noqa: E402 触发器工具执法面（py/evolution.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_SRC = REPO_ROOT / "core" / "law" / "evolution-policy.toml"
LESION_POLICY_SRC = REPO_ROOT / "core" / "law" / "lesion-policy.toml"
#: 《进化总章程》件——py/evolution.py 的 load_charter 是 fail-closed（缺件即红）。
#: 批57 修：考题夹具没把它拷进临时仓 ⇒ 7 failed 3 passed（根因＝**夹具缺件**，
#: 不是判据面问题）：章程缺件 → EvolutionError「章程缺件…（fail-closed，不跳过）」。
CHARTER_SRC = REPO_ROOT / "core" / "law" / "evolution-charter.toml"
#: 章程的锚件（章程拒载时逐个查锚件在不在盘：domains.post_hoc 的 anchor 段
#: 只查文件在不在，gates.entry 的 anchor_file 还要查锚段在不在——缺锚即拒载）。
ANCHOR_SRC = (
    PATHS.path("state_chat_memory"),
    REPO_ROOT / "core" / "law" / "mutation-policy.toml",
)

# ==========================================================================
# 预注册（开考前写死；实现须对上，不得回改本块去迎合实现）
# ==========================================================================
PRE = {
    "priority_closed_set": ["P1", "P2", "P3"],
    "severity_closed_set": ["critical", "high", "medium", "low"],
    "idle": {"lesions": 0, "suggestions": 0, "dispatched": 0},
    "yellow_fixture": {"yellow": 2, "suggestions": 2},
    "law_touch": {"suggestions": 1, "dispatched": 0, "reason": "涉法只建议"},
    "capacity_full": {"suggestions": 1, "dispatched": 0, "reason": "容量满"},
    "idempotent": {"first": 1, "second_suggestions": 0},
    "dispatch_diff": {"dry_run": 1, "dispatch": 1},
}


def _mc_toml(rows: list[tuple[str, str]]) -> str:
    out = ["[registry]", 'schema = "model-coverage@1"', ""]
    for name, reason in rows:
        out += ["[[unit]]", f'name = "{name}"', 'kind = "tool"',
                'coverage = "provisional"', 'since = "2026-11-20"',
                f'reason = "{reason}"', ""]
    return "\n".join(out)


def _er_toml(rows: list[tuple[str, str]]) -> str:
    out = ["[registry]", 'schema = "enforcement-registry@1"', ""]
    for fid, note in rows:
        out += ["[[entry]]", f'fact_id = "{fid}"', 'status = "broken"',
                f'note = "{note}"', 'deadline = "2026-12-31"', ""]
    return "\n".join(out)


def _mutation(text: str) -> str:
    return "\n".join([
        "mutation " + text,
        "detects fix",
        "target py/does-not-exist.py",
        "- old line",
        "+ new line",
        "",
    ])


class EvolutionTriggerTest(unittest.TestCase):
    """触发器考题七型。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name) / "repo"
        law = self.base / "core" / "law"
        law.mkdir(parents=True)
        (law / "evolution-policy.toml").write_text(
            POLICY_SRC.read_text(encoding="utf-8"), encoding="utf-8")
        (law / "lesion-policy.toml").write_text(
            LESION_POLICY_SRC.read_text(encoding="utf-8"), encoding="utf-8")
        # 章程件＋其锚件（判据面零改动——只把真身拷进临时仓）。
        (law / "evolution-charter.toml").write_text(
            CHARTER_SRC.read_text(encoding="utf-8"), encoding="utf-8")
        for anchor in ANCHOR_SRC:
            (law / anchor.name).write_text(
                anchor.read_text(encoding="utf-8"), encoding="utf-8")
        (law / "mutations").mkdir()
        (law / "feedback-queue.ndjson").write_text("", encoding="utf-8")
        (law / "model-coverage.toml").write_text("", encoding="utf-8")
        (law / "enforcement-registry.toml").write_text("", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # —— 夹具 ——

    def _no_lesion(self) -> None:
        law = self.base / "core" / "law"
        (law / "model-coverage.toml").write_text(_mc_toml([]), encoding="utf-8")
        (law / "enforcement-registry.toml").write_text(_er_toml([]), encoding="utf-8")

    def _yellow(self, n: int = 2) -> None:
        law = self.base / "core" / "law"
        (law / "model-coverage.toml").write_text(
            _mc_toml([(f"tool-yellow-{i}", "夹具：待补数学模型") for i in range(n)]),
            encoding="utf-8")
        (law / "enforcement-registry.toml").write_text(_er_toml([]), encoding="utf-8")

    def _law_touch(self) -> None:
        """涉法夹具：变异靶件指向 core/mathematical-model/（病灶证据触及判据侧件）。"""
        law = self.base / "core" / "law"
        (law / "model-coverage.toml").write_text(_mc_toml([]), encoding="utf-8")
        (law / "enforcement-registry.toml").write_text(_er_toml([]), encoding="utf-8")
        (law / "mutations" / "lawtouch.mutations").write_text(
            "\n".join([
                "mutation law-touch-target",
                "detects fix",
                "target core/mathematical-model/some-model.toml",
                "- old line",
                "+ new line",
                "",
            ]), encoding="utf-8")

    def _dispatchable(self) -> None:
        """可派夹具：登记册断链（证据不触判据侧件）——纯涉码病灶。"""
        law = self.base / "core" / "law"
        (law / "model-coverage.toml").write_text(_mc_toml([]), encoding="utf-8")
        (law / "enforcement-registry.toml").write_text(
            _er_toml([("ANC-99", "夹具：断链待补")]), encoding="utf-8")

    def _fill_capacity(self) -> None:
        """容量阀夹具：派单账里塞满窗口内的 dispatched 行。"""
        policy = evolution.load_policy(evolution.policy_path(self.base))
        cap = policy["capacity"]
        hours = int(cap["window_hours"])
        maxn = int(cap["max_dispatch_per_window"])
        import datetime
        now = datetime.datetime.now(datetime.timezone.utc)
        rows = []
        for i in range(maxn):
            ts = (now - datetime.timedelta(minutes=i + 1)).strftime("%Y-%m-%dT%H:%M:%SZ")
            rows.append({"id": f"ev-cap-{i}", "event": "dispatched", "ts": ts,
                         "fingerprint": f"cap{i}", "spec_path": "x.md",
                         "status": "ok", "detail": {}})
        path = self.base / str(policy["patrol"]["dispatch_ledger"])
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        self.assertGreater(hours, 0)

    # —— 考题①——

    def test_exam1_idle_zero_suggestion_zero_dispatch(self) -> None:
        """① 无病灶 → 零建议零派单（idle 是合法态：不判红）。"""
        self._no_lesion()
        res = evolution.patrol(root=self.base, dispatch=True)
        d = res["detail"]
        self.assertEqual(d["lesions"], PRE["idle"]["lesions"])
        self.assertEqual(d["suggestions"], PRE["idle"]["suggestions"])
        self.assertEqual(d["dispatched"], PRE["idle"]["dispatched"])
        self.assertTrue(d["idle"])
        self.assertEqual(res["status"], "ok")

    # —— 考题②——

    def test_exam2_yellow_fixture_produces_exact_suggestions(self) -> None:
        """② 黄牌夹具 → 建议单恰 N 份，每份带病灶引用＋优先级。"""
        self._yellow(PRE["yellow_fixture"]["yellow"])
        res = evolution.patrol(root=self.base)
        d = res["detail"]
        self.assertEqual(d["suggestions"], PRE["yellow_fixture"]["suggestions"])
        self.assertEqual(len(d["produced"]), PRE["yellow_fixture"]["suggestions"])
        for sug in d["produced"]:
            self.assertTrue(sug["evidence_ref"], "建议单必须带病灶引用")
            self.assertIn(sug["priority"], PRE["priority_closed_set"])
            self.assertIn(sug["severity"], PRE["severity_closed_set"])
            self.assertTrue(sug["action"], "建议单必须带建议动作一句话")
            spec = (self.base / sug["spec_path"]).read_text(encoding="utf-8")
            self.assertIn(sug["priority"], spec)
            self.assertIn(sug["evidence_ref"], spec)

    # —— 考题③——

    def test_exam3_law_touch_suggest_only_never_dispatched(self) -> None:
        """③ 涉法病灶 → 只产建议；--dispatch 也不派（升级人裁）。"""
        self._law_touch()
        calls: list[str] = []

        def spy(spec_path, root, policy):
            calls.append(str(spec_path))
            return {"status": "ok", "detail": {"branch": "law/never"}}

        res = evolution.patrol(root=self.base, dispatch=True, dispatcher=spy)
        d = res["detail"]
        self.assertEqual(d["suggestions"], PRE["law_touch"]["suggestions"])
        self.assertEqual(d["dispatched"], PRE["law_touch"]["dispatched"])
        self.assertEqual(calls, [], "涉法病灶不许真派单")
        reasons = [r.get("reason") for r in d["refused"]]
        self.assertIn(PRE["law_touch"]["reason"], reasons)

    # —— 考题④——

    def test_exam4_capacity_full_suggest_but_refuse_dispatch(self) -> None:
        """④ 容量阀超限 → 建议照产、dispatch 拒＋如实报「容量满」。"""
        self._dispatchable()
        self._fill_capacity()
        calls: list[str] = []

        def spy(spec_path, root, policy):
            calls.append(str(spec_path))
            return {"status": "ok", "detail": {}}

        res = evolution.patrol(root=self.base, dispatch=True, dispatcher=spy)
        d = res["detail"]
        self.assertEqual(d["suggestions"], PRE["capacity_full"]["suggestions"])
        self.assertEqual(d["dispatched"], PRE["capacity_full"]["dispatched"])
        self.assertEqual(calls, [], "容量阀满不许派单")
        reasons = [r.get("reason") for r in d["refused"]]
        self.assertIn(PRE["capacity_full"]["reason"], reasons)
        self.assertTrue(d["capacity"]["full"])
        self.assertFalse(d["capacity"]["calibrated"], "缺省保守值必须标未校准")

    # —— 考题⑤——

    def test_exam5_idempotent_same_day_dedupe_by_fingerprint(self) -> None:
        """⑤ 同日重跑 → 建议去重（病灶指纹）。"""
        self._yellow(1)
        first = evolution.patrol(root=self.base)["detail"]
        self.assertEqual(first["suggestions"], PRE["idempotent"]["first"])
        second = evolution.patrol(root=self.base)["detail"]
        self.assertEqual(second["suggestions"], PRE["idempotent"]["second_suggestions"])
        self.assertEqual(second["deduped"], PRE["idempotent"]["first"])
        ledger = self.base / "core" / "law" / "evolution.ndjson"
        rows = [json.loads(ln) for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
        fps = [r["fingerprint"] for r in rows]
        self.assertEqual(len(fps), len(set(fps)), "同日同指纹不得重复落账")

    # —— 考题⑥——

    def test_exam6_priority_out_of_closed_set_rejected(self) -> None:
        """⑥ 优先级闭集越值 → 政策件拒载（fail-closed）。"""
        path = evolution.policy_path(self.base)
        text = path.read_text(encoding="utf-8")
        broken = text.replace('priority = "P3"', 'priority = "P9"', 1)
        path.write_text(broken, encoding="utf-8")
        with self.assertRaises(evolution.EvolutionError):
            evolution.load_policy(path)

    def test_exam6b_missing_section_rejected(self) -> None:
        """⑥附 政策件缺段 → 拒载（fail-closed，不跳不默认）。"""
        path = evolution.policy_path(self.base)
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("[capacity]\n", "", 1), encoding="utf-8")
        with self.assertRaises(evolution.EvolutionError):
            evolution.load_policy(path)

    # —— 考题⑦——

    def test_exam7_dry_run_vs_dispatch_diff(self) -> None:
        """⑦ dry-run 与 dispatch 的差集实录：dry-run 只产建议，dispatch 才真派。"""
        self._dispatchable()
        dry = evolution.patrol(root=self.base, dry_run=True)["detail"]
        self.assertEqual(dry["suggestions"], PRE["dispatch_diff"]["dry_run"])
        self.assertEqual(dry["dispatched"], 0)
        self.assertFalse((self.base / "core" / "law" / "evolution.ndjson").exists(),
                         "dry-run 不落建议账")

        calls: list[str] = []

        def spy(spec_path, root, policy):
            calls.append(str(spec_path))
            return {"status": "ok", "detail": {"branch": "law/evo-test",
                                               "worktree": "wt", "run_id": "r-1"}}

        real = evolution.patrol(root=self.base, dispatch=True, dispatcher=spy)["detail"]
        self.assertEqual(real["suggestions"], PRE["dispatch_diff"]["dispatch"])
        self.assertEqual(real["dispatched"], PRE["dispatch_diff"]["dispatch"])
        self.assertEqual(len(calls), 1, "可派病灶必须走一次派单面")
        # 差集：dry-run 产的单 ⊇ dispatch 派的单；dispatch 集＝dry-run 集减去护栏与容量拒绝集
        dry_ids = {s["id"] for s in dry["produced"]}
        real_ids = {s["id"] for s in real["produced"]}
        self.assertTrue(dry_ids == real_ids)
        refused_ids = {r["id"] for r in real["refused"]}
        dispatched_ids = {s["id"] for s in real["produced"]} - refused_ids
        self.assertEqual(dispatched_ids, real_ids)
        # 派单走的件＝建议单 spec 骨架（taskbook 施工型骨架，真派单器走 lint 硬闸）
        spec_text = (self.base / calls[0]).read_text(encoding="utf-8")
        self.assertIn("## 设计", spec_text)
        self.assertIn("## 考题", spec_text)
        self.assertIn("## 验收", spec_text)

    # —— 队列面 ——

    def test_queue_shows_suggestions_and_capacity(self) -> None:
        """队列现势：建议在册＋容量余量可见。"""
        self._yellow(1)
        evolution.patrol(root=self.base)
        q = evolution.queue(self.base)["detail"]
        self.assertEqual(q["count"], 1)
        self.assertIn("remaining", q["capacity"])
        self.assertIn("window_hours", q["capacity"])

    # —— 工具自证 ——

    def test_selftest_green(self) -> None:
        """工具自带负例自证须绿（坏料必被抓住）。"""
        self.assertEqual(evolution.selftest(self.base), 0)


if __name__ == "__main__":
    unittest.main()
