"""活页账 v2 G 席考题面（test_work_dedupe）——语义候选器「只列不判」。

法源：spec-page-ledger-v2.md §10 ＋ plan-page-ledger-v2-detailed.md W9（R-B 研究：
AI 只提名、unknown 退人、塔/眼缺席如实注记）＋ core/law/work-dedupe-policy.toml
＋ core/law/work-terms.toml；执法面 py/work_dedupe.py（派单报告附注面）。

考题型（每型红得起来——断言「注记」与「只列」，不抄闭集字面量）：
  一、判据装载：政策件/词册正例绿；缺键/越键/坏阈值/别名撞名 fail-closed 红；
  二、L2 词族：cn/alias 子串命中（probe L4 同款形状）＋共享词候选对＋排序确定性；
  三、L3 塔（注入假塔）：tower_sim 附着、weak 注记、judged=True、只列不判注记在；
  四、塔缺席（旗关）：如实注记退精确层，候选照列、judged=False、不抛；
  五、眼（注入假眼）：提名 why/response_hash 附着；缺席（本件自带缺席异常）注记弃用不抛；
  六、预算闸：候选超 L3 预算＝不上塔/眼＋退人注记；超 L2 封顶＝截断注记；
  七、unknown 退人：零命中注记；眼政策关闭注记；同输入同读数（确定性）；
  八、在册词册/判据件自检：仓内两件装载绿（词族 ≥8、判据版本 wdp- 前缀）。

跑法（PY312 绝对路径；从 runtime 跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import os
import sys
import tempfile
import textwrap
import unittest
from fractions import Fraction
from pathlib import Path


import work_dedupe  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))


class _EyeAbsent(Exception):
    """眼缺席（假眼抛的缺席态）——本件自带的缺席异常。

    判重件对眼缺席的处置是「如实注记＋提名全弃」（work_dedupe.eye_nominate
    捕 Exception 注记退精确层），断言的是**处置**不是缺席异常的类名——故本件
    自带缺席异常即可，不再 import eyes（那是一对 cross 对：眼座只是被测件
    自己的依赖参照系，断言的被测对象是判重件的缺席处置——设计件
    device-openings-design.md §3.3 栏三第十对，归 work_dedupe 自测面）。
    """

WK_A = "wk:" + "a" * 64
WK_B = "wk:" + "b" * 64
WK_C = "wk:" + "c" * 64
WK_D = "wk:" + "d" * 64
WK_E = "wk:" + "e" * 64

ENV_KEYS = ("SIH_WORK_DEDUPE_TOWER", "SIH_WORK_DEDUPE_EYE",
            "SIH_EYE_C7_ONNX", "SIH_EYE_C7_VOCAB")

TERMS_MIN = textwrap.dedent("""\
    [[term]]
    id = "t-ledger"
    cn = "台账"
    aliases = ["活页账"]
    definition = "append-only 页账。"
    anchor = "append-only ledger"
    status = "stable"

    [[term]]
    id = "t-gate"
    cn = "门禁"
    aliases = ["正式门"]
    definition = "机械判定清单。"
    anchor = "quality gate"
    status = "stable"
    """)

POLICY_MIN = textwrap.dedent("""\
    [dedupe]
    version = "wdp-test"
    l2_enabled = true
    l2_max_candidates = 8
    l3_max_candidates = 4
    tower_floor = 0.50
    eye_enabled = false
    llm_max_calls = 1
    recordings_dir = "generated/model/eye-recordings"
    """)


def _write(tmp: Path, name: str, text: str) -> Path:
    path = tmp / name
    path.write_text(text, encoding="utf-8")
    return path


class FlagBase(unittest.TestCase):
    """共用夹具：设备旗清场／关闭可还原——测试不碰真模型不碰真端点。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="work-dedupe-"))
        self.addCleanup(self._restore_env)
        self._saved = {key: os.environ.get(key) for key in ENV_KEYS}
        for key in ENV_KEYS:
            os.environ.pop(key, None)

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def flag_off(self) -> None:
        os.environ["SIH_WORK_DEDUPE_TOWER"] = "off"
        os.environ["SIH_WORK_DEDUPE_EYE"] = "off"


class PolicyLoadTest(FlagBase):
    """一：判据装载——正例绿；缺键/越键/坏阈值 fail-closed 红。"""

    def test_01_policy_ok(self) -> None:
        cfg = work_dedupe.load_policy(_write(self.tmp, "p.toml", POLICY_MIN))
        self.assertEqual(cfg["version"], "wdp-test")
        self.assertTrue(cfg["l2_enabled"])
        self.assertEqual(cfg["l3_max_candidates"], 4)

    def test_02_policy_missing_key_red(self) -> None:
        bad = POLICY_MIN.replace('l3_max_candidates = 4\n', '')
        with self.assertRaises(work_dedupe.WorkDedupeError):
            work_dedupe.load_policy(_write(self.tmp, "p.toml", bad))

    def test_03_policy_unknown_key_red(self) -> None:
        bad = POLICY_MIN + "\nauto_merge = true\n"
        with self.assertRaises(work_dedupe.WorkDedupeError) as ctx:
            work_dedupe.load_policy(_write(self.tmp, "p.toml", bad))
        self.assertIn("auto_merge", str(ctx.exception), "自动合并旗永不准入册")

    def test_04_policy_bad_floor_red(self) -> None:
        bad = POLICY_MIN.replace("tower_floor = 0.50", "tower_floor = 1.0")
        with self.assertRaises(work_dedupe.WorkDedupeError):
            work_dedupe.load_policy(_write(self.tmp, "p.toml", bad))

    def test_05_policy_missing_file_red(self) -> None:
        with self.assertRaises(work_dedupe.WorkDedupeError):
            work_dedupe.load_policy(self.tmp / "nope.toml")

    def test_06_terms_alias_collision_red(self) -> None:
        bad = TERMS_MIN + textwrap.dedent("""\

            [[term]]
            id = "t-other"
            cn = "租约"
            aliases = ["门禁"]
            definition = "另一族。"
            anchor = "lease"
            status = "stable"
            """)
        with self.assertRaises(work_dedupe.WorkDedupeError) as ctx:
            work_dedupe.load_terms(_write(self.tmp, "t.toml", bad))
        self.assertIn("门禁", str(ctx.exception))


class L2TermFamilyTest(FlagBase):
    """二：L2 词族——子串命中＋共享词候选对＋排序确定性。"""

    def setUp(self) -> None:
        super().setUp()
        self.terms = work_dedupe.load_terms(_write(self.tmp, "t.toml", TERMS_MIN))
        self.items = [
            {"key": WK_A, "text": "给台账判重加闸"},
            {"key": WK_B, "text": "给租约账加续约"},
            {"key": WK_C, "text": "台账门禁双改：台账外验＋门禁红蓝"},
        ]

    def test_01_term_hits_substring(self) -> None:
        hits = work_dedupe.term_hits("给活页账加正式门", self.terms)
        self.assertEqual(sorted(hits), ["t-gate", "t-ledger"])
        self.assertIn("活页账", hits["t-ledger"], "别名与正名同族命中")

    def test_02_l2_candidates_shared_terms(self) -> None:
        cands = work_dedupe.l2_candidates("给台账判重加门禁红蓝", self.items, self.terms)
        keys = [row["key"] for row in cands]
        self.assertIn(WK_A, keys)
        self.assertNotIn(WK_B, keys, "不共享词族不成候选")
        top = cands[0]
        self.assertEqual(top["key"], WK_C, "共享词多者居首")
        self.assertGreater(len(top["via_terms"]), len(cands[-1]["via_terms"]))

    def test_03_l2_candidates_deterministic(self) -> None:
        query = "给台账门禁加外验"
        first = work_dedupe.l2_candidates(query, self.items, self.terms)
        second = work_dedupe.l2_candidates(query, self.items, self.terms)
        self.assertEqual(first, second)

    def test_04_l2_rejects_bad_work_key(self) -> None:
        bad_items = [{"key": "not-a-wk", "text": "台账"}]
        with self.assertRaises(work_dedupe.WorkDedupeError):
            work_dedupe.l2_candidates("台账", bad_items, self.terms)


class _FakeTower:
    """确定性假塔：共享字符比例当分——够考「附着/weak/只列不判」。"""

    def __init__(self, floor_breaker: bool = False):
        self.floor_breaker = floor_breaker

    def score(self, a: str, b: str):
        shared = len(set(a) & set(b))
        denom = max(1, min(len(set(a)), len(set(b))))
        sim = shared / denom / 100 if self.floor_breaker else min(1.0, shared / denom)
        return Fraction(round(sim * 10 ** 6), 10 ** 6)


class _FakeEye:
    """假眼：可控提名／可控缺席。"""

    def __init__(self, noms=None, absent=False):
        self.noms = noms or []
        self.absent = absent

    def nominate(self, query, corpus):
        if self.absent:
            raise _EyeAbsent("端点未配置")
        return list(self.noms)


class AssessTest(FlagBase):
    """三～七：assess 组合面——塔/眼注入、缺席注记、预算闸、退人、确定性。"""

    def setUp(self) -> None:
        super().setUp()
        self.flag_off()
        self.terms = work_dedupe.load_terms(_write(self.tmp, "t.toml", TERMS_MIN))
        self.policy = work_dedupe.load_policy(_write(self.tmp, "p.toml", POLICY_MIN))
        self.items = [
            {"key": WK_A, "text": "给台账判重加门禁闸"},
            {"key": WK_B, "text": "给租约账加续约"},
        ]
        self.query = "给台账判重加门禁红蓝"

    def test_03_tower_scoring_attached(self) -> None:
        res = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                 policy=self.policy, tower=_FakeTower())
        self.assertEqual(res["layer"], "l3")
        self.assertTrue(res["judged"])
        row = next(r for r in res["candidates"] if r["key"] == WK_A)
        self.assertIn("tower_sim", row)
        self.assertGreaterEqual(row["tower_sim"], 0.0)
        self.assertLessEqual(row["tower_sim"], 1.0)
        self.assertTrue(any("只列不判" in note for note in res["notes"]))
        self.assertTrue(any("cluster 页" in note for note in res["notes"]),
                        "合并须人签 cluster 页的口径须随注记在场")

    def test_04_tower_absent_noted_not_raised(self) -> None:
        res = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                 policy=self.policy, tower=None)
        self.assertEqual(res["layer"], "l2")
        self.assertFalse(res["judged"])
        self.assertTrue(res["candidates"], "塔缺席＝候选照列（只列不判）")
        self.assertTrue(any("塔按旗关闭" in note for note in res["notes"]))

    def test_05_tower_weak_noted_not_vetoed(self) -> None:
        res = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                 policy=self.policy, tower=_FakeTower(floor_breaker=True))
        weak_rows = [r for r in res["candidates"] if r.get("weak")]
        self.assertTrue(weak_rows, "低于地板线的候选须注记 weak")
        self.assertTrue(all(r["key"] in {WK_A, WK_B} for r in res["candidates"]),
                        "weak 只注记，不做否决")

    def test_06_eye_nomination_with_hash(self) -> None:
        eye = _FakeEye(noms=[{"fid": WK_A, "why": "同族同活",
                              "response_hash": "rh:0123456789abcdef"}])
        res = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                 policy=self.policy, tower=None, eye=eye)
        row = next(r for r in res["candidates"] if r["key"] == WK_A)
        self.assertEqual(row["eye"]["why"], "同族同活")
        self.assertEqual(row["eye"]["response_hash"], "rh:0123456789abcdef")
        self.assertTrue(res["judged"])

    def test_07_eye_absent_noted_not_raised(self) -> None:
        res = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                 policy=self.policy, tower=None,
                                 eye=_FakeEye(absent=True))
        self.assertTrue(res["candidates"])
        self.assertTrue(any("眼缺席" in note for note in res["notes"]))

    def test_08_eye_disabled_by_policy(self) -> None:
        res = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                 policy=self.policy, tower=None, eye=None)
        self.assertTrue(any("eye_enabled=false" in note for note in res["notes"]),
                        str(res["notes"]))
        self.assertTrue(any("眼按政策关闭" in note for note in res["notes"]))

    def test_09_over_l3_budget_falls_back_to_human(self) -> None:
        many = [{"key": "wk:" + f"{i:02d}" + "0" * 62,
                 "text": f"台账门禁第 {i} 号活"}
                for i in range(6)]
        res = work_dedupe.assess("给台账门禁加外验", many, terms=self.terms,
                                 policy=self.policy, tower=None)
        self.assertEqual(res["layer"], "l2")
        self.assertFalse(res["judged"])
        self.assertTrue(any("退人" in note for note in res["notes"]),
                        "候选超预算＝注记退人，不上塔/眼")
        self.assertTrue(any("不上塔" in note for note in res["notes"]))

    def test_10_over_l2_cap_truncated(self) -> None:
        many = [{"key": "wk:" + f"{i:02d}" + "0" * 62, "text": f"台账第 {i} 号活"}
                for i in range(10)]
        res = work_dedupe.assess("台账", many, terms=self.terms, policy=self.policy,
                                 tower=None)
        self.assertLessEqual(len(res["candidates"]), self.policy["l2_max_candidates"])
        self.assertTrue(any("截断" in note for note in res["notes"]))

    def test_11_zero_hit_notes_human_fallback(self) -> None:
        res = work_dedupe.assess("完全无关的一句话", self.items, terms=self.terms,
                                 policy=self.policy, tower=None)
        self.assertEqual(res["candidates"], [])
        self.assertFalse(res["judged"])
        self.assertTrue(any("零命中" in note for note in res["notes"]))

    def test_12_deterministic_same_input(self) -> None:
        first = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                   policy=self.policy, tower=_FakeTower())
        second = work_dedupe.assess(self.query, self.items, terms=self.terms,
                                    policy=self.policy, tower=_FakeTower())
        self.assertEqual(first, second)


class RegistrySelfTest(FlagBase):
    """八：仓内在册两件（词册/判据件）装载自检——判据面不得坏形在场。"""

    def test_01_repo_terms_load(self) -> None:
        rows = work_dedupe.load_terms()
        self.assertGreaterEqual(len(rows), 8, "词族不少于 8——收词太瘦＝候选层失明")
        ids = [row["id"] for row in rows]
        self.assertEqual(len(ids), len(set(ids)))

    def test_02_repo_policy_load(self) -> None:
        cfg = work_dedupe.load_policy()
        self.assertTrue(cfg["version"].startswith("wdp-"))
        self.assertTrue(cfg["l2_enabled"])
        self.assertFalse(cfg["eye_enabled"], "缺省保守态：眼关——派单热路不借外端点")


if __name__ == "__main__":
    unittest.main()
