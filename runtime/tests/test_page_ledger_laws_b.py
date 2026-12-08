#!/usr/bin/env python3
"""活页账 v2 规矩册考题面（test_page_ledger_laws_b）——PGL 七条入册的机器钉面。

七组考题（判据住法源件，本件只求值）：
  一、册面：ledger.toml 七条公式在册、号段/标签/公理挂靠合 spec-page-ledger-v2 §6，
     PGL-04 挂核心档公式级证书（零 import 证明件＋hash 对表＋无 sorry）；
  二、登记面：执法登记册恰七行 PGL（一行不少一行不多），七条如实 pure_law
     （机械接门闸：enforced 机核钉须落 runned_by 门 pin——钉面件归 F 批；
     upgrade_when 各在其钟，执法点 enforcers 在盘可解）；
  三、覆盖面：model-coverage 九个页账机关全绿 fact 锚（锚到 PGL 在册法条）；
  四、见证面：每条 PGL 至少一正一反夹具（真臂与假臂都承重）；
  五、整册模型：book-model/ledger.toml 单一有限模型下七条同时为真（逐条复算，不靠声明）；
  六、脱敏边界事实面：A2 已落地（2026-12-03，五流 sensitive_fields 置空）——
     PGL-06 upgrade_when=test-appears 的钟已触发（登记行改定性归 B/F 批，A2 不代裁）；
  七、生成面：enforcement-candidates.tsv 与机械重渲逐字节同（生成物手改即红）。

跑法（runtime 分根，2026-12-03 形状）：
  cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p test_page_ledger_laws_b.py
"""
from __future__ import annotations

import hashlib
import sys
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))

import enforcement_registry as er        # noqa: E402  登记册工具面（scan／verify 纯函数）
# 待开口：enforcement-registry 的函数级读面无命令口——CLI 注册表
# 「enforcement-registry」行只有 scan／stats／verify／--staged 四口，
# 且都只认本仓；待设备开口「可传仓根与账路的命令口」。
import tide_poc as tp                    # noqa: E402  同一解析器（式子解析只此一份）
# 待开口：tide_poc 的函数级读面（load_records／load_and_register／
# validate_records／REG／MODEL_DIR 等）无命令口——CLI 注册表「tide-poc」行只有
# --hook 单参（只跑钩子投影）；待设备开口「可指定模型目录的读命令口」。
import witness as wit                    # noqa: E402  同一求值器（有限模型口径同源）
from tests._dev_cli import dev_cli       # noqa: E402  共享帮手（经总台跑设备命令面·第十二批并一份）
# 待开口：witness 的函数级读面（eval_formula／load_formulas／load_cases／
# EvalError 等）无命令口——CLI 注册表「witness」行只有 --list／--selftest／
# --fact／--model-dir／--fixture 六参，给不出单式单案求值；待设备开口
# 「可传单式单案的求值命令口」。
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
# 整册模型与种子 case 改经**总台**取（derive-check 开口面：books／case）——
# 本件不再 import derive_check 的函数：那是 §3.3 的一对 cross 对，正解是
# 「就地改写成命令级断言」（第十二批·乙一段第一对）。

MODEL = PATHS.get("core_mathematical_model")
LAW = PATHS.get("core_law")
BOOK = PATHS.get("core_mathematical_model") / "ledger.toml"
REGISTRY = PATHS.get("core_law") / "enforcement-registry.toml"
COVERAGE = PATHS.get("core_law") / "model-coverage.toml"
POLICY = PATHS.get("core_law") / "ledger-policy.toml"
LEAN_PROOF = PATHS.get("core_law") / "axioms" / "PGL-04.lean"

PGL_IDS = ["PGL-01", "PGL-03", "PGL-04", "PGL-06", "PGL-09", "PGL-13", "PGL-14"]
LABEL_OF = {
    "PGL-01": "内容寻址", "PGL-03": "因果闭合", "PGL-04": "并集幂等",
    "PGL-06": "脱敏边界", "PGL-09": "决定唯一", "PGL-13": "批清单完整",
    "PGL-14": "检查点单调",
}
AXIOMS_OF = {
    "PGL-01": {"AX-HASH"}, "PGL-03": {"AX-CANON-SUBSET", "AX-APPEND"},
    "PGL-04": {"AX-CANON-SUBSET"}, "PGL-06": {"AX-CANON-SUBSET"},
    "PGL-09": {"AX-APPEND", "AX-CANON-SUBSET"},
    "PGL-13": {"AX-HASH", "AX-CANON-SUBSET"},
    "PGL-14": {"AX-APPEND", "AX-HASH"},
}
#: 七条全 pure_law（机械接门闸：enforced 机核钉须落 runned_by 门 pin 清单内，
#: 钉面件 gate-wiring.toml 归 F 批——照 CONV-01 先例挂转绿钟，落 pin 后转人重定性）。
STATUS_OF = {fid: "pure_law" for fid in PGL_IDS}
UPGRADE_OF = {**{fid: "test-appears" for fid in PGL_IDS},
              "PGL-04": "structural-acknowledged"}

#: A2 落地面（2026-12-03 置空后回钉，防 v1 敏感面倒灌）：这些流的 sensitive_fields
#: 恒空——原文留原系统，页只写公开字段＋refs；conflict_resolved 同批置空另见考题面。
A2_PENDING_STREAMS = ("lease_event", "taskbook_run", "work_dispatch", "work_result")


def load_book() -> dict:
    return tomllib.loads(BOOK.read_text(encoding="utf-8"))


def load_registry_rows() -> dict[str, dict]:
    doc = tomllib.loads(REGISTRY.read_text(encoding="utf-8"))
    return {r["fact_id"]: r for r in doc.get("entry", []) if "fact_id" in r}


def load_policy() -> dict:
    return tomllib.loads(POLICY.read_text(encoding="utf-8"))


class BookFace(unittest.TestCase):
    """一、册面：七条在册、挂靠与证书合规矩。"""

    def setUp(self):
        self.book = load_book()
        self.formulas = {f["fact_id"]: f for f in self.book.get("formula", [])}

    def test_seven_formulas_in_book(self):
        self.assertEqual(sorted(self.formulas), sorted(PGL_IDS),
                         "PGL 号段恰七条（一行不少一行不多）")

    def test_labels_and_axioms(self):
        for fid in PGL_IDS:
            f = self.formulas[fid]
            self.assertEqual(f.get("semantic_label"), LABEL_OF[fid], f"{fid} 标签")
            self.assertEqual(set(f.get("axiom_context", [])), AXIOMS_OF[fid],
                             f"{fid} 公理挂靠")
            tier, _ = tp.canonical(f["expression"])
            self.assertEqual(tier, "alpha_normalized", f"{fid} 式子解析不了")

    def test_pgl04_certificate_core_tier(self):
        certs = [c for c in self.book.get("formula_certificate", [])
                 if c.get("fact_id") == "PGL-04"]
        self.assertEqual(len(certs), 1, "PGL-04 恰一张公式级证书")
        cert = certs[0]
        self.assertEqual(cert.get("tier"), "core", "PGL-04 证书＝核心档")
        self.assertEqual(cert.get("prover"), "lean4")
        proof = REPO / cert["proof"]
        self.assertTrue(proof.is_file(), "证明件在盘")
        digest = hashlib.sha256(proof.read_bytes()).hexdigest()
        self.assertEqual(cert.get("hash"), "sha256:" + digest, "证书 hash 与证明件一致")
        text = proof.read_text(encoding="utf-8")
        self.assertIn(cert["theorem"], text, "定理在证明件里有声明")
        for word in ("sorry", "admit"):
            self.assertNotIn(f" {word}", text, f"核心档证明禁 {word}")

    def test_pgl04_lean_compiles(self):
        """PGL-04 小定理真编译（照证书门同一条 check 路——PATH 缺 lean 时前置 ~/.elan/bin）。"""
        import certificates as certs_mod
        cert = [c for c in load_book().get("formula_certificate", [])
                if c.get("fact_id") == "PGL-04"][0]
        status, detail, output = certs_mod.run_check(cert["check"])
        self.assertEqual(status, "ok", f"Lean 编译红：{detail}")
        self.assertIn("depends on axioms", output, "#print axioms 段在输出里")
        self.assertIn("propext", output, "依赖面如实（零新公理，只 propext）")

    # ── S2 PGL-03 真证批：写入路径模型的考题面 ──────────────────────────
    def test_pgl03_certificate_core_tier(self):
        """PGL-03 入公式级：证书在册、hash 对表、证明件零 axiom 零 sorry。"""
        certs = [c for c in self.book.get("formula_certificate", [])
                 if c.get("fact_id") == "PGL-03"]
        self.assertEqual(len(certs), 1, "PGL-03 恰一张公式级证书")
        cert = certs[0]
        self.assertEqual(cert.get("tier"), "core", "PGL-03 证书＝核心档")
        self.assertEqual(cert.get("prover"), "lean4")
        proof = REPO / cert["proof"]
        self.assertTrue(proof.is_file(), "证明件在盘")
        digest = hashlib.sha256(proof.read_bytes()).hexdigest()
        self.assertEqual(cert.get("hash"), "sha256:" + digest, "证书 hash 与证明件一致")
        text = proof.read_text(encoding="utf-8")
        self.assertIn(cert["theorem"], text, "定理在证明件里有声明")
        self.assertIn("writepath_closed", text, "公式级定理实例自写入路径主定理")
        code = text.split("-/", 1)[1] if "-/" in text else text
        for word in ("sorry", "admit", "axiom "):
            self.assertNotIn(word, code, f"核心档证明代码禁 {word}")

    def test_pgl03_lean_compiles_and_axioms_honest(self):
        """PGL-03 真编译：语句链接过、#print axioms 只 propext（无新数学假设）。"""
        import certificates as certs_mod
        cert = [c for c in load_book().get("formula_certificate", [])
                if c.get("fact_id") == "PGL-03"][0]
        status, detail, output = certs_mod.run_check(cert["check"])
        self.assertEqual(status, "ok", f"Lean 编译红：{detail}")
        self.assertIn("F_PGL_03", output, "#print axioms 段点名定理")
        self.assertIn("propext", output, "依赖面如实（只 propext）")
        for bad in ("sorryAx", "Classical.choice", "Quot.sound"):
            self.assertNotIn(bad, output, f"依赖面不许出现 {bad}")

    def test_pgl03_counterexample_boundary_holds(self):
        """边界对照：不受写入路径约束的任意父关系仍可自环（反例件继续为真）。"""
        text = (PATHS.get("core_law") / "axioms" / "PGL-03.counterexample.lean").read_text(encoding="utf-8")
        self.assertIn("self_loop_is_self_ancestor", text, "自环反例仍在盘")
        self.assertIn("pgl03_irreflexivity_not_free", text, "任意图反例仍在盘")



class RegistryFace(unittest.TestCase):
    """二、登记面：恰七行、状态如实、执法点在盘。"""

    def setUp(self):
        self.rows = load_registry_rows()

    def test_seven_rows_exact(self):
        for fid in PGL_IDS:
            self.assertIn(fid, self.rows, f"{fid} 无登记行")
        pgl = [k for k in self.rows if k.startswith("PGL-")]
        self.assertEqual(sorted(pgl), sorted(PGL_IDS), "PGL 行恰七条")

    def test_statuses_honest(self):
        for fid in PGL_IDS:
            row = self.rows[fid]
            self.assertEqual(row.get("book"), "ledger.toml", f"{fid} 来历书名")
            self.assertEqual(row.get("status"), STATUS_OF[fid], f"{fid} 登记态")
            self.assertEqual(row.get("watchers"), ["执法登记"], f"{fid} watchers")
            self.assertEqual(row.get("upgrade_when"), UPGRADE_OF[fid], f"{fid} 升级钟")
            self.assertTrue(str(row.get("note", "")).strip(), f"{fid} pure_law 带 note")

    def test_enforcers_resolvable(self):
        """执法点在盘可解（pure_law 也带 enforcers 面——真执法点不虚记）。"""
        for fid in ("PGL-01", "PGL-03", "PGL-04", "PGL-09", "PGL-13", "PGL-14"):
            problems = er.enforcer_problems(self.rows[fid], root=REPO)
            self.assertEqual(problems, [], f"{fid} 执法点在盘可解：{problems}")

    def test_no_smuggled_enforced(self):
        """反例护栏：PGL 七行不得谎报 enforced（机械接门闸未过即不许挂绿牌）。"""
        for fid in PGL_IDS:
            self.assertNotEqual(self.rows[fid].get("status"), "enforced",
                                f"{fid} 在 F 批落 pin 前不得登 enforced")


class CoverageFace(unittest.TestCase):
    """三、覆盖面：九个页账机关全绿 fact 锚。"""

    UNITS = [
        ("py/page_ledger/page.py:compute_page_id", "PGL-01"),
        ("py/page_ledger/page.py:validate_page", "PGL-01"),
        ("py/page_ledger/dag.py:validate", "PGL-03"),
        ("py/page_ledger/dag.py:union", "PGL-04"),
        ("py/page_ledger/conflict.py:conflicts", "PGL-09"),
        ("py/page_ledger/conflict.py:unresolved", "PGL-09"),
        ("py/page_ledger/manifest.py:verify_manifest", "PGL-13"),
        ("py/page_ledger/checkpoint.py:verify_monotonic", "PGL-14"),
        ("py/page_ledger/checkpoint.py:uncovered", "PGL-14"),
    ]

    def test_engine_units_modeled(self):
        doc = tomllib.loads(COVERAGE.read_text(encoding="utf-8"))
        units = {u["name"]: u for u in doc.get("unit", [])}
        for name, fid in self.UNITS:
            self.assertIn(name, units, f"机关未登记：{name}")
            u = units[name]
            self.assertEqual(u.get("coverage"), "modeled", f"{name} 应绿")
            self.assertEqual(u.get("anchor"), "fact", f"{name} 锚型")
            self.assertEqual(u.get("fact_id"), fid, f"{name} 锚 {fid}")


class WitnessFace(unittest.TestCase):
    """四、见证面：每条至少一正一反，且真臂假臂都承重（同书逐条复算）。"""

    def test_each_fact_positive_and_negative(self):
        formulas = {f["fact_id"]: f["expression"] for f in load_book()["formula"]}
        wdir = PATHS.get("witness_fixtures")
        for fid in PGL_IDS:
            cases = []
            for path in sorted(wdir.glob(f"{fid}.toml")):
                doc = tomllib.loads(path.read_text(encoding="utf-8"))
                cases += [c for c in doc.get("case", []) if c.get("fact") == fid]
            self.assertGreaterEqual(len(cases), 2, f"{fid} 至少两条夹具")
            trues = [c for c in cases if c["expected"] is True]
            falses = [c for c in cases if c["expected"] is False]
            self.assertGreaterEqual(len(trues), 1, f"{fid} 缺正例臂")
            self.assertGreaterEqual(len(falses), 1, f"{fid} 缺反例臂")
            # 逐条真算（不只看声明）：得值必须与期望一致
            for c in cases:
                got = wit.eval_formula(formulas[fid], c)
                self.assertEqual(got, c["expected"],
                                 f"{fid}/{c['id']} 得 {got}，期望 {c['expected']}")

    def test_selftest_flip_red(self):
        """自证：每条期望取反必红（期望不承重即本面是摆设）。"""
        formulas = {f["fact_id"]: f["expression"] for f in load_book()["formula"]}
        wdir = PATHS.get("witness_fixtures")
        for fid in PGL_IDS:
            for path in sorted(wdir.glob(f"{fid}.toml")):
                for c in tomllib.loads(path.read_text(encoding="utf-8")).get("case", []):
                    if c.get("fact") != fid:
                        continue
                    got = wit.eval_formula(formulas[fid], c)
                    self.assertNotEqual(got, (not c["expected"]),
                                        f"{fid}/{c['id']} 期望取反仍同值——不承重")


class BookModelFace(unittest.TestCase):
    """五、整册模型：单一有限模型下七条同时为真（逐条复算）。"""

    def test_whole_book_model_true(self):
        # 整册模型清单与每条公式的种子 case：经总台跑 derive-check 的 books／case
        # 两个具名子命令取（不再 import 设备函数）——断言强度不变（同数据同求值）。
        books = dev_cli("derive-check", "books")
        self.assertEqual(books["status"], "ok",
                         f"derive-check books 面回执不对：{books}")
        self.assertIn("ledger", books["detail"]["book_models"], "整册模型在盘")
        formulas = {f["fact_id"]: f["expression"] for f in load_book()["formula"]}
        for fid in PGL_IDS:
            res = dev_cli("derive-check", "case", "--book", "ledger", "--fact", fid)
            self.assertEqual(res["status"], "ok",
                             f"derive-check case 面（{fid}）回执不对：{res}")
            case = res["detail"]["case"]
            got = wit.eval_formula(formulas[fid], case)
            self.assertIs(got, True, f"{fid} 在整册模型下不为真（得 {got}）")


class A2BoundaryFace(unittest.TestCase):
    """六、脱敏边界事实面：A2 已落地（2026-12-03 用户定案「只脱敏，不锁」，A2 席置空）。

    落地前本面钉「sensitive_fields 非空」（PGL-06 转绿钟不许敲）；A2 落地后钟面
    test-appears 已触发——登记行仍如实 pure_law（改登记必挂裁定，归 B/F 批转人
    重定性，A2 不代裁），本面改为钉「已置空」的落地事实，防倒灌回 v1 敏感面。
    """

    def test_policy_sensitive_fields_emptied_by_a2(self):
        policy = load_policy()
        kinds = policy["page"]["kinds"]
        for kind in A2_PENDING_STREAMS:
            sensitive = kinds[kind].get("sensitive_fields", [])
            self.assertEqual(
                sensitive, [],
                f"{kind}.sensitive_fields 非空＝v1 敏感面倒灌（A2 已于 2026-12-03 置空）"
                "——原文留原系统，页只写公开字段＋refs")

    def test_pgl06_registered_pure_law(self):
        row = load_registry_rows()["PGL-06"]
        self.assertEqual(row.get("status"), "pure_law")
        self.assertEqual(row.get("upgrade_when"), "test-appears")


class GeneratedFace(unittest.TestCase):
    """七、生成面：candidates 与机械重渲逐字节同。"""

    def test_candidates_fresh(self):
        problems = er.candidates_freshness_problems(
            PATHS.get("generated") / "model" / "enforcement-candidates.tsv")
        self.assertEqual(problems, [], f"候选面新鲜：{problems}")

    def test_intake_book_has_pgl(self):
        """intake 归属书表有 PGL 归宿——**经总台**取（intake 开口面：book）。

        本件不再 import intake（那是一对 cross 对：归属书表只作参照系、断言的
        被测对象是页账书自己的法条归属——设计件 device-openings-design.md §3.3
        栏三第十一对，归活页账自测面；正解是「就地改写成命令级断言」）。
        """
        res = dev_cli("intake", "book")
        self.assertEqual(res["status"], "ok", f"intake book 面回执不对：{res}")
        self.assertEqual(res["detail"]["books"].get("PGL"), "ledger.toml",
                         "intake BOOK 有 PGL 归宿")


if __name__ == "__main__":
    unittest.main()
