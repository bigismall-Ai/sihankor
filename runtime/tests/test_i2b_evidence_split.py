"""I2b 断言/证据三分口径钉面——批 I2b 考题（绑定 law/evidence-split2 的语义重写）。

对象：三条公式与七个符号类型一旦被改回去，本件必红：
  一 claim／content／evidence 三分：要求清单＝set claim、读到／条目＝set evidence；
    缺失清单＝「没判过的断言」（set claim），不是「没读到的文本」。
  二 ev 是**整批**判定（方案 a）：set evidence -> claim -> verdict；
    EVI-04 的 ev(refs(gate(c)), gate(c)) 因此不动——改回单件即红。
  三 CTX-18/19 判「判过」不判「读过」；CTX-19 的记账外壳（声明即记账）不许拆。

跑法：仓根 `env PYTHONPATH=runtime python3 -m unittest runtime.tests.test_i2b_evidence_split`
（close 闸按 `runtime/tests/test_*.py` 形状实跑）。
"""
from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(REPO / "py"))
import sys
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
LAW = PATHS.get("core_law")
MODEL = PATHS.get("core_mathematical_model")
WITNESS = PATHS.get("witness_fixtures")

# 口径①：三分后的类型面（逐条钉死；改回 content 即红）
TYPED = {
    "evidence_req": "id -> set claim",          # 要求清单＝断言集
    "read": "id -> set evidence",               # 读到＝证据件集
    "entries": "id -> set evidence",            # 定位卡条目＝证据件集
    "hits": "evidence -> claim",                # 条目(证据) × 需求(断言)；谓词返回固定 prop
    "missing": "id -> set claim",               # 缺失＝没判过的断言
    "arg": "content -> prod id (set claim)",    # 账本条目＝(代理, 缺失断言清单)
    "final": "id",                              # CTX-18 的 a 是代理（id）
    "declared_unknown": "id",                   # 同上
    "ev": "set evidence -> claim -> verdict",   # 方案 a：对一批证据做判定
}

CTX20_EXPR = ("locator(a) → ∀ e . e ∈ entries(a) → "
              "∃ q . q ∈ evidence_req(a) ∧ hits(e, q)")
EVI04_EXPR = "passed(c) → ev(refs(gate(c)), gate(c)) = pass"


def load(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def signature() -> dict:
    doc = load(PATHS.get("core_law") / "signature.toml")
    return {row["name"]: row for row in doc["symbol"]}


def formula(book: str, fact_id: str) -> str:
    doc = load(MODEL / f"{book}.toml")
    for rec in doc["formula"]:
        if rec["fact_id"] == fact_id:
            return rec["expression"]
    raise AssertionError(f"{book} 里找不到 {fact_id}")


class ThreeWaySortTest(unittest.TestCase):
    """① 符号类型三分：claim／content／evidence 各归各位。"""

    def setUp(self) -> None:
        self.sig = signature()

    def test_types_pinned(self) -> None:
        wrong = {name: (self.sig[name]["type"], want)
                 for name, want in TYPED.items()
                 if self.sig[name]["type"] != want}
        self.assertEqual(wrong, {}, f"三分类型面偏离：{wrong}")

    def test_ev_takes_whole_batch(self) -> None:
        # ev 收单件（evidence）会当场把 EVI-04 的整组引用变成类型错——方案 a 的钉面。
        self.assertTrue(self.sig["ev"]["type"].startswith("set evidence ->"),
                        "ev 必须收整批证据（方案 a）；收单件会破 EVI-04")


class ContextFormulaTest(unittest.TestCase):
    """② CTX-18/19 判「判过」不判「读过」；CTX-19 外壳不拆。"""

    def test_ctx18_judges_pass_not_read(self) -> None:
        expr = formula("context", "CTX-18")
        self.assertIn("ev(read(a), c) = pass", expr,
                      "CTX-18 必须要求读到的证据把断言判过")
        self.assertIn("∀ c", expr, "CTX-18 须逐条断言量词")
        self.assertNotIn("covers_read", expr,
                         "CTX-18 不许退回「读过就算过」")

    def test_ctx19_keeps_record_shell(self) -> None:
        expr = formula("context", "CTX-19")
        self.assertIn("arg(e) = (a, missing(a))", expr,
                      "CTX-19 的记账外壳（声明即记账）不许拆")
        self.assertIn("ev(read(a), d) ≠ pass", expr,
                      "CTX-19 的缺失＝需求里且没被判过的断言")
        self.assertNotIn("d ∉ read(a)", expr,
                         "缺失不许退回「没读到的文本」")

    def test_ctx20_sentence_unchanged(self) -> None:
        self.assertEqual(formula("context", "CTX-20"), CTX20_EXPR,
                         "CTX-20 只落类型，句子不许动")

    def test_evi04_unchanged(self) -> None:
        self.assertEqual(formula("evidence", "EVI-04"), EVI04_EXPR,
                         "EVI-04 在方案 a 下一字不动")


class WitnessFixtureTest(unittest.TestCase):
    """③ 见证夹具钉住新语义的牙齿（判据只紧不松）。"""

    def _case(self, path: Path, case_id: str) -> dict:
        for c in load(path)["case"]:
            if c["id"] == case_id:
                return c
        raise AssertionError(f"{path.name} 缺 {case_id}")

    def test_unknown_is_not_pass(self) -> None:
        c = self._case(WITNESS / "CTX-18.toml", "C-CTX-18-f")
        self.assertFalse(c["expected"], "unknown 不算判过：这条必须红")
        ev_rows = [r for r in c.get("fn", []) if r["name"] == "ev"]
        self.assertTrue(any(r["value"] == "unknown" for r in ev_rows),
                        "C-CTX-18-f 须真喂 unknown 判值")

    def test_ctx18_no_covers_read(self) -> None:
        doc = load(WITNESS / "CTX-18.toml")
        rows = [r for c in doc["case"] for r in c.get("fn", [])
                if r["name"] == "covers_read"]
        self.assertEqual(rows, [], "CTX-18 夹具不许再解释 covers_read")

    def test_ctx19_missing_omission_negative(self) -> None:
        c = self._case(WITNESS / "CTX-19.toml", "C-CTX-19-f")
        self.assertFalse(c["expected"], "漏记（清单空、实有缺）必须红")
        rows = [r for r in c.get("fn", []) if r["name"] == "missing"]
        self.assertTrue(rows and rows[0]["value"] == [],
                        "C-CTX-19-f 的缺失清单须为空")


class IdentityWaveDeclaredTest(unittest.TestCase):
    """条文改＝内容类：逐条申报旧→新，且新身份与申报逐字对上。"""

    def test_rebases_declare_content_changes(self) -> None:
        entries: dict[str, list[tuple[str, str]]] = {}
        for path in (PATHS.get("core_law") / "rebases").glob("*.toml"):
            for r in load(path).get("rebase", []):
                entries.setdefault(r["fact_id"], []).append((r["old"], r["new"]))
        ids: dict[str, str] = {}
        for line in (PATHS.get("generated") / "model" / "identities.tsv").read_text(
                encoding="utf-8").splitlines()[1:]:
            if line.strip():
                fid, _tier, ident = line.split("\t")
                ids[fid] = ident
        for fid in ("CTX-18", "CTX-19", "CTX-20", "CTX-21"):
            self.assertIn(fid, entries, f"{fid} 身份变了却没申报")
            self.assertIn(ids[fid], [new for _old, new in entries[fid]],
                          f"{fid} 申报里没有 identities.tsv 的现身份")


if __name__ == "__main__":
    unittest.main()
