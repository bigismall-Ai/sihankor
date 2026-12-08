"""法条承重句句子级断言（抄三样接入批第三样，2026-11-15）——防文本静默漂移。

两道断言（判据无硬编码副本，全部从盘上现读）：
  S1 句子在册（行级存在性）：每条 formula 的 expression 以 `expression = "…"` 单行规范形
     仍在其册原文里——句子不许漂成多行/异形序列化（mutations 锚与门禁都吃这个行形）。
  S2 身份钉对表：册现算身份（tide_poc 装载重算）＝generated/model/identities.tsv 钉面逐条相等
     ——篡改任一 expression（语义变）必红；复原即绿。身份计算复用 py/tide_poc.py（零重造）。

同款对表执法登记册的钉面（不重造）：登记册按 fact_id 罩全部公式，本测试断言
enforced 条目集 ⊆ 句子钉面（句子钉罩全部 173 条，执法登记的语义钉按 fact_id 消费同一张钉面）。

跑法：`cd runtime && env SIH_MODELS_ROOT=… PYTHONPATH=.. python3 -m unittest discover -s tests`
篡改夹具全住 tempfile（照 test_enforcement_registry 先例：跑考题不改盘上法册）。
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
ROOT = RUNTIME.parent
sys.path.insert(0, str(ROOT / "py"))
sys.path.insert(0, str(ROOT))

import tide_poc as tp  # noqa: E402  身份计算复用潮汐机械（权威＝Python 法源侧）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
# 待开口：tide_poc 的函数级读面（load_records／load_and_register／
# validate_records／REG／MODEL_DIR 等）无命令口——CLI 注册表「tide-poc」行只有
# --hook 单参（只跑钩子投影）；待设备开口「可指定模型目录的读命令口」。

MODEL = PATHS.path("core_mathematical_model")
PINNED = PATHS.get("generated") / "model" / "identities.tsv"
REGISTRY = PATHS.get("core_law") / "enforcement-registry.toml"


def books() -> dict[str, Path]:
    return {p.name: p for p in sorted(MODEL.glob("*.toml"))}


def formulas_of(path: Path) -> list[dict]:
    return tomllib.loads(path.read_text(encoding="utf-8")).get("formula", [])


def serialized_line(expr: str) -> str:
    """expression 的单行规范形（TOML basic string＝json 转义兼容面）。"""
    return f"expression = {json.dumps(expr, ensure_ascii=False)}"


def sentence_problems(model_dir: Path = MODEL) -> list[str]:
    """S1：逐条断言 expression 字符串仍在其册内（行级、从册现读、无硬编码副本）。"""
    problems: list[str] = []
    for path in sorted(Path(model_dir).glob("*.toml")):
        raw = path.read_text(encoding="utf-8")
        raw_lines = [ln.rstrip("\r") for ln in raw.splitlines()]
        for f in formulas_of(path):
            want = serialized_line(f.get("expression", ""))
            if want not in raw_lines:
                problems.append(f"{path.name} {f.get('fact_id', '?')}：承重句不在册内"
                                f"（行形漂移或缺席）：{want[:60]}…")
    return problems


def boot(model_dir: Path) -> None:
    tp.MODEL_DIR = Path(model_dir)
    tp.reset_state()
    tp.load_axioms()
    tp.load_records()
    tp.load_and_register()


def pinned_identities() -> dict[str, str]:
    out: dict[str, str] = {}
    for line in PINNED.read_text(encoding="utf-8").splitlines()[1:]:
        if line.strip():
            parts = line.split("\t")
            out[parts[0]] = parts[2]
    return out


def identity_problems(model_dir: Path = MODEL) -> list[str]:
    """S2：册现算身份 vs 钉面逐条对表（双向：钉面无孤行、册无漏钉）。"""
    boot(model_dir)
    pinned = pinned_identities()
    problems: list[str] = []
    for fid, f in sorted(tp.REG.items()):
        if pinned.get(fid) != f["identity"]:
            problems.append(f"{fid}：算 {f['identity']} ≠ 钉 {pinned.get(fid)}"
                            "（expression 被篡改或钉面漂移）")
    for fid in sorted(set(pinned) - set(tp.REG)):
        problems.append(f"{fid}：钉面有、册里无（孤钉）")
    return problems


class LawSentences(unittest.TestCase):
    """S1＋S2 绿面（真仓）：句子在册、身份对钉、登记册钉面同源对表。"""

    def test_every_expression_line_still_in_its_book(self):
        self.assertEqual(sentence_problems(), [],
                         "S1：每条承重句必须以单行规范形仍在其册内")

    def test_every_identity_matches_pinned_face(self):
        self.assertEqual(identity_problems(), [],
                         "S2：册现算身份必须与 identities.tsv 钉面逐条相等")

    def test_registry_enforced_set_covered_by_sentence_pin(self):
        """同款对表执法登记册的钉面：enforced 条目全落进句子钉面（不重造，只对表）。"""
        doc = tomllib.loads(REGISTRY.read_text(encoding="utf-8"))
        enforced = {e["fact_id"] for e in doc["entry"] if e.get("status") == "enforced"}
        boot(MODEL)
        self.assertLessEqual(enforced, set(tp.REG),
                             "enforced 条目必须全部被句子钉面罩住（钉面按 fact_id 消费）")
        self.assertLessEqual(set(tp.REG), set(pinned_identities()),
                             "册内全部公式必须都有身份钉（钉面一张、不另造）")


class TamperAnyExpression(unittest.TestCase):
    """考题④：篡改任一册的任一 expression（临时夹具）→红；复原→绿。

    篡改形＝E → (E) ∧ (E)：对一切可解析的 formula 普适（命题自合取仍合语法），
    且 α-归一化不吸收（语义树变了）——身份必变。逐册逐句全扫（173/173）。"""

    def _sweep(self, model_tmp: Path) -> list[tuple[str, str]]:
        bad: list[tuple[str, str]] = []
        pristine = {n: (model_tmp / n).read_text(encoding="utf-8") for n in books()}
        for name in books():
            target = model_tmp / name
            text = pristine[name]
            for f in formulas_of(ROOT / "core" / "mathematical-model" / name):
                fid, expr = f["fact_id"], f["expression"]
                line = serialized_line(expr)
                tampered = serialized_line(f"({expr}) ∧ ({expr})")
                target.write_text(text.replace(line, tampered, 1), encoding="utf-8")
                problems = identity_problems(model_tmp)
                if not any(fid in p for p in problems):
                    bad.append((fid, "篡改未被钉面点名"))
                target.write_text(text, encoding="utf-8")
        return bad

    def test_tampering_any_expression_of_any_book_is_red(self):
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td) / "model"
                shutil.copytree(MODEL, tmp)
                bad = self._sweep(tmp)
        finally:
            boot(MODEL)          # 夹具退场复位：tide 全局状态回到真册（进程内共享）
        self.assertEqual(bad, [], f"逐句篡改必须句句红，漏网：{bad[:5]}")

    def test_restored_books_are_green_again(self):
        """复原→绿：真仓（从未被夹具碰过）现算即绿——与上一测夹具互证。"""
        self.assertEqual(identity_problems(), [])
        self.assertEqual(sentence_problems(), [])


if __name__ == "__main__":
    unittest.main()
