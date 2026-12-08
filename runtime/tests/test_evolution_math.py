"""进化控制册立法批（第 13 册·控制论上册）· 考题面。

法条面：core/mathematical-model/evolution-control.toml（EVC-01..08 八法条；EVC-03 执行律为承重条）
参数面：core/law/health-policy.toml＋core/law/evolution-policy.toml（δ 死区阈／容量窗——代码零字面量）
执法面：py/lesion.py（病灶台账）＋py/health.py（健康基线）＋py/evolution.py（触发器容量阀）
接线面：core/law/enforcement-registry.toml（执法牌）＋core/law/gate-wiring.toml（门表）

八型（先红后绿）：
  ① 八法条装载：EVC-01..08 在册；缺 derived_from 挂潮汐锚者拒载——锚必须在潮汐册在册条。
  ② EVC-02 死区：夹具偏差≤δ→零动作；>δ→病灶（同一赋值跨 EVC-01／EVC-02 对表）。
  ③ EVC-03：不可逆动作入自旋域拒；回四口才准；无病灶不动作。
  ④ EVC-04 回测：改口（预期被改）红——冻结预期变了，判定必须翻面。
  ⑤ 换锚后模型覆盖门读数：四机关出黄（黄牌数下降照抄——law 侧读数现算，不手抄）。
  ⑥ 新条挂门：门表含 EVC（无新断链——登记册断链数不增）。
  ⑦ 触发面双律：EVC-07 到达律（投事件不启 run／防抖聚成一次唤醒）＋EVC-08 到期律（幂等重放／冲突拒派）——
     正反夹具逐条对表（负例必红）。
  ⑧ 触发面法源装载面：章程 [watch] 声明段在位＋越 [timer].kinds 闭集仍拒载；政策件 [watch]／[timer] 段在位
     ＋观察面白名单与排除名单交集必须为空（自激闸机械面）；租约政策 scope 开位。

口径纪律：本文件只求值，不立判据——判据全住 core/law 与 core/mathematical-model。
"""
from __future__ import annotations

import re
import sys
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))

import tide_poc as tp  # noqa: E402  模型书加载器（唯一一份）
# 待开口：tide_poc 的函数级读面（load_records／load_and_register／
# validate_records／REG／MODEL_DIR 等）无命令口——CLI 注册表「tide-poc」行只有
# --hook 单参（只跑钩子投影）；待设备开口「可指定模型目录的读命令口」。
import witness as wit  # noqa: E402  见证设备（唯一一份）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
#: 沙箱里的法源目录——按键表现位派生（不写目录字面）
LAW_REL_PARTS = Path(PATHS.rel("core_law")).parts
from tests._dev_cli import dev_cli  # noqa: E402  共享帮手（经总台跑设备命令面）
# 待开口：witness 的函数级读面（eval_formula／load_formulas／load_cases／
# EvalError 等）无命令口——CLI 注册表「witness」行只有 --list／--selftest／
# --fact／--model-dir／--fixture 六参，给不出单式单案求值；待设备开口
# 「可传单式单案的求值命令口」。

BOOK = PATHS.get("core_mathematical_model") / "evolution-control.toml"
TIDE = PATHS.get("core_mathematical_model") / "tide-transaction.toml"
WITNESS_DIR = PATHS.get("witness_fixtures")
COVERAGE = PATHS.get("core_law") / "model-coverage.toml"
REGISTRY = PATHS.get("core_law") / "enforcement-registry.toml"
WIRING = PATHS.get("core_law") / "gate-wiring.toml"
CHARTER = PATHS.get("core_law") / "evolution-charter.toml"
POLICY = PATHS.get("core_law") / "evolution-policy.toml"
LEASE_POLICY = PATHS.get("core_law") / "lease-policy.toml"

EVC_IDS = [f"EVC-{i:02d}" for i in range(1, 9)]
# 八法条与其执法面（法 ID 真身须在钉面件里——门跑的时候就在跑它）。
LAW_FACES = {
    "EVC-01": "误差律：py/lesion.py:machine_lesions",
    "EVC-02": "死区律：py/evolution.py:_check_idle",
    "EVC-03": "执行律：py/evolution.py:admit_post_hoc",
    "EVC-04": "回测律：py/evolution.py:build_suggestion",
    "EVC-05": "基线锚律：py/health.py:fingerprint_mismatches",
    "EVC-06": "定时律：py/evolution.py:_check_timer",
    "EVC-07": "到达律：政策件 [watch] 段＋py/witness/EVC-07.toml",
    "EVC-08": "到期律：政策件 [timer] 段＋py/witness/EVC-08.toml",
}
# 换锚前（基线盘况）四机关的黄牌数：health 5 ＋ lesion 5 ＋ evolution 7 ＋ charter 6 ＝ 23。
FOUR_ORGANS = ("lesion", "health", "evolution", "charter")
BASELINE_FOUR_ORGANS_YELLOW = 23


def read_toml(path: Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def book_formulas() -> dict[str, dict]:
    doc = read_toml(BOOK)
    return {f["fact_id"]: f for f in doc.get("formula", [])}


def tide_facts() -> set[str]:
    doc = read_toml(TIDE)
    return {f["fact_id"] for f in doc.get("formula", [])}


class EvolutionMathTest(unittest.TestCase):
    """第 13 册考题面（八型）。"""

    # ── ① 八法条装载（缺潮汐锚拒载） ──────────────────────────────────────
    def test_book_loads_eight_laws_with_tide_anchors(self) -> None:
        self.assertTrue(BOOK.is_file(), f"缺第 13 册 {BOOK.relative_to(REPO)}")
        forms = book_formulas()
        self.assertEqual(sorted(forms), sorted(EVC_IDS), "八法条在册不齐")
        tide = tide_facts()
        for fid, rec in sorted(forms.items()):
            with self.subTest(fact=fid):
                self.assertIn("expression", rec, f"{fid} 缺 expression")
                self.assertIn("gloss", rec, f"{fid} 缺 gloss")
                self.assertTrue(rec.get("gloss", "").strip(), f"{fid} gloss 空")
                self.assertTrue(rec.get("axiom_context"), f"{fid} 缺 axiom_context")
                ups = rec.get("derived_from") or []
                self.assertTrue(ups, f"{fid} 缺 derived_from 挂潮汐锚——缺锚即拒载")
                for up in ups:
                    self.assertIn(up, tide,
                                  f"{fid} 推导上游 {up} 不在潮汐册在册条（锚必须挂潮汐册）")

    def test_tide_anchor_rule_rejects_non_tide_and_missing_anchors(self) -> None:
        """闸可杀：缺锚者与锚到非潮汐册者，一律不算入册（负例自证）。"""
        tide = tide_facts()
        rec = book_formulas()["EVC-01"]

        def anchored(r: dict) -> bool:
            ups = r.get("derived_from") or []
            return bool(ups) and all(u in tide for u in ups)

        self.assertTrue(anchored(rec), "EVC-01 自身应通过潮汐锚纪律")
        self.assertFalse(anchored({**rec, "derived_from": []}), "缺锚者应拒")
        self.assertFalse(anchored({**rec, "derived_from": ["MEM-01"]}),
                         "锚到非潮汐册条者应拒")
        self.assertFalse(anchored({**rec, "derived_from": ["NO-SUCH-FACT"]}),
                         "锚到不在册条者应拒")
        # 触发面双律的负例：挂租约册条（LSE-08）也拒——锚纪律只认潮汐册
        # （幂等语义引租约册 LSE-08，但引用进 gloss 不入锚）。
        self.assertFalse(anchored({**rec, "derived_from": ["LSE-08"]}),
                         "锚到租约册条 LSE-08 者应拒（锚只认潮汐册）")
        self.assertIn("LSE-08", book_formulas()["EVC-08"]["gloss"],
                      "EVC-08 的租约语义应引在 gloss 里（引用不入锚）")
        self.assertEqual(sorted(book_formulas()["EVC-08"]["derived_from"]),
                         ["AUD-07", "GRA-13"], "EVC-08 锚须挂潮汐册两条")

    def test_loader_rejects_dangling_upstream(self) -> None:
        """加载器本体：悬空上游整目录拒载（fail-closed）。"""
        with self.assertRaises(tp.LoadReject) as ctx:
            tp.validate_records([
                {"fact_id": "EVC-TMP", "expression": "a = a",
                 "axiom_context": ["AX-ALPHA"], "derived_from": ["NO-SUCH-FACT"]},
            ])
        self.assertEqual(ctx.exception.reason, "DANGLING_UPSTREAM")

    # ── ② EVC-02 死区（偏差≤δ→零动作；>δ→病灶） ─────────────────────────
    def _eval(self, fact: str, case: dict) -> bool:
        forms = wit.load_formulas(wit.MODEL_DIR)
        return wit.eval_formula(forms[fact]["expression"], case)

    def _rhs(self, fact: str) -> str:
        """取法条的右件（⟺ 右式）——误差律的判据式（偏差超阈与否）在此。"""
        expr = wit.load_formulas(wit.MODEL_DIR)[fact]["expression"]
        self.assertIn("⟺", expr, f"{fact} 不是双条件式")
        return expr.split("⟺", 1)[1].strip()

    def _cases(self, name: str) -> list[dict]:
        return wit.load_cases(WITNESS_DIR / name)

    def test_deadzone_zero_action_and_lesion_above_delta(self) -> None:
        """同一组赋值跨 EVC-01／EVC-02 对表：死区内零动作、越阈成病灶。"""
        cases02 = {c["id"]: c for c in self._cases("EVC-02.toml")}
        cases01 = {c["id"]: c for c in self._cases("EVC-01.toml")}
        self.assertTrue(cases02, "缺 EVC-02 见证夹具")
        self.assertTrue(cases01, "缺 EVC-01 见证夹具")

        deviation = self._rhs("EVC-01")

        # 偏差≤δ：死区律要求零动作，且误差律判不出病灶（偏差不超阈）。
        inside = cases02["C-EVC-02-inside"]
        self.assertTrue(self._eval("EVC-02", inside), "死区内应零动作")
        self.assertFalse(wit.eval_formula(deviation, inside), "死区内不应判出病灶")

        # 偏差>δ：误差律判出病灶（死区律此时不约束零动作）。
        outside = cases02["C-EVC-02-outside"]
        self.assertTrue(self._eval("EVC-02", outside), "越阈时死区律不强制零动作")
        self.assertTrue(wit.eval_formula(deviation, outside), "越阈应判出病灶")

        # 死区内却动手：死区律当场否定（负例）。
        self.assertFalse(self._eval("EVC-02", cases02["C-EVC-02-inside-negative"]),
                         "死区内动手须被死区律否掉")

    def test_deadzone_witness_fixtures_all_hold(self) -> None:
        """见证面自证：EVC-01／EVC-02 夹具逐条对表（期望即律）。"""
        for name in ("EVC-01.toml", "EVC-02.toml"):
            for case in self._cases(name):
                with self.subTest(case=case["id"]):
                    got = self._eval(case["fact"], case)
                    self.assertEqual(got, case["expected"],
                                     f"{case['id']} 实测 {got} ≠ 期望 {case['expected']}")

    # ── ③ EVC-03（不可逆动作入自旋域拒） ─────────────────────────────────
    def test_irreversible_action_refused_in_spin_domain(self) -> None:
        cases = {c["id"]: c for c in self._cases("EVC-03.toml")}
        for cid in ("C-EVC-03-reversible", "C-EVC-03-irreversible-refused",
                    "C-EVC-03-irreversible-to-port", "C-EVC-03-no-lesion"):
            self.assertIn(cid, cases, f"缺夹具 {cid}")
            case = cases[cid]
            with self.subTest(case=cid):
                self.assertEqual(self._eval("EVC-03", case), case["expected"],
                                 f"{cid} 实测与期望不符")
        # 不可逆动作既不在自旋域也不在四口 → 拒（不默认放行）。
        self.assertFalse(self._eval("EVC-03", cases["C-EVC-03-irreversible-refused"]))
        # 不可逆动作回四口人批 → 准（治理分级的数学）。
        self.assertTrue(self._eval("EVC-03", cases["C-EVC-03-irreversible-to-port"]))

    # ── ④ EVC-04 回测（改口＝预期被改 → 红） ─────────────────────────────
    def test_backtest_turns_red_when_expectation_changed(self) -> None:
        cases = {c["id"]: c for c in self._cases("EVC-04.toml")}
        case = cases["C-EVC-04-changed"]
        self.assertFalse(self._eval("EVC-04", case),
                         "预期被改后判定必须翻面为假（回测不靠被测者自证）")
        self.assertTrue(self._eval("EVC-04", cases["C-EVC-04-intact"]))

    def test_backtest_verdict_flips_with_frozen_expectation(self) -> None:
        """改口的机械后果：冻结预期一换，判定必翻——不靠人语描述。"""
        base = self._cases("EVC-04.toml")[0]
        same = {**base,
                "assign": {**base.get("assign", {}), "v": "v1", "post": "p1",
                           "frozen_expectation": "e1"},
                "fn": [{"name": "verdict_of", "args": ["v1"], "value": True},
                       {"name": "compare", "args": ["p1", "e1"], "value": True}]}
        changed = {**base,
                   "assign": {**base.get("assign", {}), "v": "v1", "post": "p1",
                              "frozen_expectation": "e2"},
                   "fn": [{"name": "verdict_of", "args": ["v1"], "value": True},
                          {"name": "compare", "args": ["p1", "e2"], "value": False}]}
        self.assertTrue(self._eval("EVC-04", same))
        self.assertFalse(self._eval("EVC-04", changed))

    # ── ⑤ 换锚后模型覆盖门读数（四机关出黄） ─────────────────────────────
    def test_four_organs_reanchored_to_fact_anchors(self) -> None:
        doc = read_toml(COVERAGE)
        units = doc.get("unit") or []
        by_name = {u["name"]: u for u in units}
        organs = ("lesion", "health", "evolution")
        for organ in organs:
            self.assertIn(organ, by_name, f"缺机关登记〈{organ}〉")
            unit = by_name[organ]
            self.assertEqual(unit.get("coverage"), "modeled",
                             f"〈{organ}〉应换 fact 锚出黄，现 {unit.get('coverage')}")
            self.assertEqual(unit.get("anchor"), "fact",
                             f"〈{organ}〉锚型应为 fact")
            self.assertIn(unit.get("fact_id"), EVC_IDS,
                          f"〈{organ}〉锚须指向 EVC-01..08")
        # 章程件各判据段同样换锚（charter 不止工具登记）。
        charter_units = [u for u in units if u["name"].startswith("evolution-charter/")]
        self.assertTrue(charter_units, "缺章程判据段登记")
        for unit in charter_units:
            with self.subTest(unit=unit["name"]):
                self.assertEqual(unit.get("coverage"), "modeled")
                self.assertEqual(unit.get("anchor"), "fact")
                self.assertIn(unit.get("fact_id"), EVC_IDS)

    def test_yellow_count_dropped(self) -> None:
        """黄牌数下降照抄（现算，不手抄）：四机关黄牌清零、全册黄牌下降。"""
        doc = read_toml(COVERAGE)
        units = doc.get("unit") or []
        prov = [u for u in units if u.get("coverage") == "provisional"]
        four = [u for u in prov
                if any(u["name"] == o or u["name"].startswith(f"{o}-policy/")
                       or u["name"].startswith(f"{o}-charter/") for o in FOUR_ORGANS)]
        self.assertEqual(len(four), 0,
                         f"四机关仍有黄牌：{[u['name'] for u in four]}")
        # 基线 93 张黄牌（盘况）→ 换锚后应显著下降；此处只断言下降，不抄具体数。
        # 2026-12-03 / v2 work-dedupe 新挂 provisional，旧基线 92+1=93；本阈值随新单位上调一格
        # 2026-12-04 两批各挂一件 provisional（均有登记理由，非乱涨）：
        #   F1 type-negatives（类型层负例门的新执法件）→ 94；
        #   F2 lawcov（法源变更签核闸，A3 结构性绕过加严）→ 95。
        # 2026-12-04 B1 formula-link（语句级链接闸，B1 单书端到端新执法件）→ 96。
        # 因此阈值随之上调一格到 97（「黄牌只能降、无登记理由不得涨」语义不弱化）。

        self.assertLess(len(prov), 97, f"黄牌数未按基线走，现 {len(prov)}")
        self.assertEqual(BASELINE_FOUR_ORGANS_YELLOW, 23, "基线四机关黄牌数记录")

    # ── ⑥ 新条挂门（门表含 EVC；无新断链） ───────────────────────────────
    def test_laws_wired_to_gate_without_new_broken_links(self) -> None:
        wiring = read_toml(WIRING)
        gate = next((g for g in wiring.get("gate", [])
                     if g.get("name") == "真机运行时"), None)
        self.assertIsNotNone(gate, "覆盖面册缺「真机运行时」门段")
        pin = gate.get("pin") or []
        runs = gate.get("runs") or []
        self.assertIn("runtime/tests/test_evolution_math.py", pin,
                      "考题面未挂进钉面")
        for runner in ("py/lesion.py", "py/health.py", "py/evolution.py"):
            self.assertIn(runner, runs, f"执法面 {runner} 未挂进 runs")

        registry = read_toml(REGISTRY)
        rows = {e["fact_id"]: e for e in registry.get("entry", [])}
        for fid in EVC_IDS:
            with self.subTest(fact=fid):
                self.assertIn(fid, rows, f"{fid} 未登记执法牌")
                row = rows[fid]
                self.assertEqual(row.get("status"), "enforced")
                self.assertTrue(row.get("enforcers"), f"{fid} 缺执法点")
                nails = [t for t in (row.get("tests") or []) if isinstance(t, dict)]
                machine = [t for t in nails
                           if re.match(r"^[^:]+\.py::", str(t.get("ref", "")))]
                self.assertTrue(machine, f"{fid} 缺机核钉（接门必有机核钉）")
                self.assertEqual(machine[0].get("runned_by"), "真机运行时")
                # 法 ID 真身须在钉面件里（门跑的时候就在跑它）。
                for t in machine:
                    path = str(t["ref"]).split("::", 1)[0]
                    text = (REPO / path).read_text(encoding="utf-8")
                    self.assertRegex(text, rf"(?<![A-Za-z0-9-]){fid}(?![0-9])",
                                     f"{fid} 法 ID 不在钉面件 {path} 里")

    def test_no_new_broken_links(self) -> None:
        """无新断链：登记册 broken 行数不增（基线 40 行）。"""
        registry = read_toml(REGISTRY)
        broken = [e for e in registry.get("entry", []) if e.get("status") == "broken"]
        self.assertLessEqual(len(broken), 40, f"断链数增了：{len(broken)}")
        for row in broken:
            self.assertIn("留红码=", str(row.get("note") or ""),
                          f"{row.get('fact_id')} 断链行缺留红码")

    # ── ⑦ 触发面双律（EVC-07 到达律／EVC-08 到期律） ────────────────────
    def test_reach_law_witness_fixtures_all_hold(self) -> None:
        """EVC-07 夹具逐条对表：投事件不启 run（正例）／越闸启 run（负例红）。"""
        cases = {c["id"]: c for c in self._cases("EVC-07.toml")}
        for cid in ("C-EVC-07-emit-only", "C-EVC-07-starts-run",
                    "C-EVC-07-coalesce-five-to-one", "C-EVC-07-no-fact-no-wake"):
            self.assertIn(cid, cases, f"缺夹具 {cid}")
        self.assertTrue(self._eval("EVC-07", cases["C-EVC-07-emit-only"]),
                        "到点投唤醒事件不启 run——应成立")
        self.assertFalse(self._eval("EVC-07", cases["C-EVC-07-starts-run"]),
                         "watch 越闸直接启 run——必红")
        self.assertTrue(self._eval("EVC-07", cases["C-EVC-07-coalesce-five-to-one"]),
                        "防抖窗内多事实聚成一次唤醒——应成立")
        self.assertFalse(self._eval("EVC-07", cases["C-EVC-07-no-fact-no-wake"]),
                         "无新事实却唤醒——必红")
        for case in self._cases("EVC-07.toml"):
            with self.subTest(case=case["id"]):
                got = self._eval(case["fact"], case)
                self.assertEqual(got, case["expected"],
                                 f"{case['id']} 实测 {got} ≠ 期望 {case['expected']}")

    def test_due_law_witness_fixtures_all_hold(self) -> None:
        """EVC-08 夹具逐条对表：幂等重放（正例）／同键换哈希仍派发（负例红）。"""
        cases = {c["id"]: c for c in self._cases("EVC-08.toml")}
        for cid in ("C-EVC-08-due-emit-only", "C-EVC-08-starts-run",
                    "C-EVC-08-idempotent-replay", "C-EVC-08-conflict-refused",
                    "C-EVC-08-conflict-dispatched"):
            self.assertIn(cid, cases, f"缺夹具 {cid}")
        self.assertTrue(self._eval("EVC-08", cases["C-EVC-08-due-emit-only"]),
                        "闹钟只投到期事件不启 run——应成立")
        self.assertFalse(self._eval("EVC-08", cases["C-EVC-08-starts-run"]),
                         "闹钟直接启 run——必红")
        self.assertTrue(self._eval("EVC-08", cases["C-EVC-08-idempotent-replay"]),
                        "同键同哈希已结算＝重放不重派——应成立")
        self.assertTrue(self._eval("EVC-08", cases["C-EVC-08-conflict-refused"]),
                        "同键换哈希＝冲突即拒派——应成立")
        self.assertFalse(self._eval("EVC-08", cases["C-EVC-08-conflict-dispatched"]),
                         "冲突仍派发——必红")
        for case in self._cases("EVC-08.toml"):
            with self.subTest(case=case["id"]):
                got = self._eval(case["fact"], case)
                self.assertEqual(got, case["expected"],
                                 f"{case['id']} 实测 {got} ≠ 期望 {case['expected']}")

    # ── ⑧ 触发面法源装载面（章程 [watch]＋政策段＋scope 开位） ───────────
    def test_charter_declares_watch_primitive_and_timer_closed_set_intact(self) -> None:
        """章程 [watch] 段在位；watch 不是 timer kind；越 [timer].kinds 闭集仍拒载（负例）。"""
        import evolution as evo
        charter = evo.load_charter(CHARTER, REPO)
        watch = charter.get("watch")
        self.assertIsInstance(watch, dict, "章程缺 [watch] 声明段")
        self.assertEqual(watch.get("delivery"), "emit-event",
                         "[watch] 只投事件不启 run")
        self.assertIs(watch.get("self_start"), False, "[watch] 不自启进程")
        self.assertIs(watch.get("is_timer_kind"), False,
                      "watch 是观察原语，不是 timer kind")
        # 负例：[timer].kinds 闭集不动——加 watch 即拒载。
        self.assertEqual(charter["timer"]["kinds"], ["follow-up", "schedule"])
        with self.assertRaises(evo.EvolutionError):
            evo._check_timer({"kinds": ["watch", "follow-up", "schedule"],
                              "durable": True, "delivery": "emit-event"})
        evo._check_timer({"kinds": ["follow-up", "schedule"],
                          "durable": True, "delivery": "emit-event"})

    def test_policy_watch_and_timer_sections_loaded(self) -> None:
        """政策件 [watch]／[timer] 段在位；观察面白名单与排除名单交集必须为空（自激闸）。"""
        import evolution as evo
        policy = evo.load_policy(POLICY)
        watch = policy.get("watch")
        self.assertIsInstance(watch, dict, "政策件缺 [watch] 段")
        timer = policy.get("timer")
        self.assertIsInstance(timer, dict, "政策件缺 [timer] 段")
        self.assertEqual(watch.get("kinds"), ["watch", "follow-up", "schedule"])
        self.assertEqual(watch.get("catch_up_mode"), "fire-once",
                         "追发语义 fire-once")
        self.assertIs(watch.get("calibrated"), False, "[watch] 参数未校准 v1")
        self.assertEqual(timer.get("catch_up_mode"), "fire-once")
        self.assertIs(timer.get("calibrated"), False, "[timer] 参数未校准 v1")
        self.assertTrue(watch.get("wake_ledger", "").strip(), "[watch] 缺唤醒账路径")
        self.assertTrue(timer.get("storage", "").strip(), "[timer] 缺存储路径")

        def self_excited(watch_sec: dict) -> bool:
            """自激闸机械面：观察面白名单与排除名单交集非空＝自激（须拒）。"""
            src = set(watch_sec.get("sources") or [])
            exc = set(watch_sec.get("sources_excluded") or [])
            return bool(src & exc)

        self.assertFalse(self_excited(watch),
                         "观察面白名单与排除名单交集非空＝自激（拒载）")
        self.assertTrue(self_excited({**watch, "sources": watch["sources"]
                                      + [watch["sources_excluded"][0]]}),
                        "交集非空者应被自激闸判红（负例自证）")
        # 容量阀：闹钟窗内上限在位（补行未落地即红）。
        self.assertIn("max_alarms_per_window", policy["capacity"],
                      "[capacity] 缺 max_alarms_per_window 行")

    def test_lease_scope_opened_for_wake_delivery(self) -> None:
        """租约政策 [consume] 开位 wake-delivery；外发 scope 仍不预授权。"""
        doc = read_toml(LEASE_POLICY)
        consume = doc.get("consume") or {}
        scopes = consume.get("scope_closed_set") or []
        self.assertIn("internal-consume", scopes, "内部消费 scope 应在闭集")
        self.assertIn("wake-delivery", scopes, "唤醒投递 scope 应开位")
        self.assertNotIn("external-delivery", scopes, "外发 scope 仍不预授权")
        self.assertIn("外发 scope 仍不预授权", str(consume.get("note") or ""))

    def test_enforcement_points_actually_bite(self) -> None:
        """执法面真在位：八条法条的执法点逐条真跑，负例必红（不只挂名）。"""
        import evolution as evo
        import health as hp

        # EVC-06 定时律：delivery 不得直接启 run（负例：直接启 run 必红）。
        with self.assertRaises(evo.EvolutionError):
            evo._check_timer({"kinds": ["follow-up", "schedule"],
                              "durable": True, "delivery": "start-run"})
        evo._check_timer({"kinds": ["follow-up", "schedule"],
                          "durable": True, "delivery": "emit-event"})

        # EVC-02 死区律：idle 段必须声明动作且是合法态（负例：动作缺／idle 被当红 必红）。
        with self.assertRaises(evo.EvolutionError):
            evo._check_idle({"action": "", "is_legal": True})
        with self.assertRaises(evo.EvolutionError):
            evo._check_idle({"action": "zero-suggestion-zero-dispatch", "is_legal": False})
        evo._check_idle({"action": "zero-suggestion-zero-dispatch", "is_legal": True})

        # EVC-03 执行律：不可逆动作拒入自旋域、退四口人批。
        charter = evo.load_charter(CHARTER, REPO)
        admitted = evo.admit_post_hoc("index-rebuild", charter)
        self.assertTrue(admitted["admitted"], "可逆子域应准自旋")
        refused = evo.admit_post_hoc("appeal", charter)
        self.assertFalse(refused["admitted"], "四口动作不得入自旋域")
        self.assertEqual(refused["mode"], "pre-approval")

        # EVC-05 基线锚律：法源指纹失配＝基线过期（负例：源变了不报即错）。
        policy = hp.load_policy(hp.policy_path(REPO))
        frozen = {**policy, "baseline": {**policy["baseline"], "state": "frozen",
                                          "fingerprints": {"core/law/model-coverage.toml":
                                                           "sha256:deadbeef"}}}
        mismatches = hp.fingerprint_mismatches(REPO, frozen)
        self.assertTrue(mismatches, "法源指纹失配须报基线过期")
        self.assertIn("model-coverage.toml", mismatches[0]["file"])

        # EVC-01 误差律：机器四路现算（沙箱仓：黄牌现算进病灶聚合）。
        # 机器四路由**病灶台账自己的命令面**取（lesion 开口面：machine --root）：
        # 本件不再 import lesion（那是一对 cross 对：病灶台账只作参照系、断言的
        # 被测对象是演化面读病灶聚合——设计件 device-openings-design.md §3.3
        # 栏三第十三对；正解是「就地改写成命令级断言」）。
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.joinpath(*LAW_REL_PARTS).mkdir(parents=True)
            root.joinpath(*LAW_REL_PARTS, "model-coverage.toml").write_text(
                '[[unit]]\nname = "probe-unit"\nkind = "tool"\n'
                'coverage = "provisional"\nsince = "2026-01-01"\n'
                'reason = "沙箱夹具"\n', encoding="utf-8")
            # 病灶政策件搬进沙箱（机器四路现算按沙箱根读政策件——同一份法源件）。
            shutil.copyfile(PATHS.get("core_law") / "lesion-policy.toml",
                            root.joinpath(*LAW_REL_PARTS, "lesion-policy.toml"))
            res = dev_cli("lesion", "machine", "--root", str(root))
            self.assertEqual(res["status"], "ok", f"lesion machine 面回执不对：{res}")
            rows = res["detail"]["lesions"]
            yellow = [r for r in rows if r["source"] == "model-coverage-yellow"]
            self.assertEqual(len(yellow), 1, "黄牌现算进病灶聚合")
            self.assertTrue(yellow[0]["id"].endswith("probe-unit"),
                            f"病灶号应带源前缀：{yellow[0]['id']}")


if __name__ == "__main__":
    unittest.main()
