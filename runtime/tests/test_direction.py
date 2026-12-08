"""D1 方向受理程序考题（law/direction-intake，2026-12-04）。

考题面：五闸是否真能杀、方向签是否只许人、新裁定门是否只对新裁定生效。
跑法：env PYTHONPATH=py python3 -m unittest runtime.tests.test_direction -v
（本件不在「真机运行时」钉面内——该门钉面册属法源面，本批不动；负例同时由
 py/direction.py probe 与 direction gate 的内置自证真跑。）
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
import direction as D  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

GOAL = "G-MATH-MODEL-PARADIGM"
TEXT = "任何改门的提交必须先跑核签门"


def _root(td: Path) -> tuple[Path, dict]:
    root = td / "repo"
    base = root / "core" / "law"
    base.mkdir(parents=True)
    (base / "direction-law.toml").write_text(
        (PATHS.get("core_law") / "direction-law.toml").read_text(encoding="utf-8"),
        encoding="utf-8")
    (base / "goals.toml").write_text(
        (PATHS.get("core_law") / "goals.toml").read_text(encoding="utf-8"),
        encoding="utf-8")
    return root, D.load_policy(base / "direction-law.toml")


def _clause(**over) -> dict:
    row = {"clause_id": "C1", "statement": TEXT,
           "acceptance": "gate:核签",
           "negative": "run:py/direction.py::probe exit-one",
           "trace": TEXT,
           "rollback": "撤销后回到不要求改门提交先跑核签门的现状。",
           "serves": GOAL}
    row.update(over)
    return row


def _prepare(td: Path, **over) -> tuple[Path, dict, str]:
    root, policy = _root(td)
    D.do_intake("dir-1", TEXT, "考题 2026-12-04", GOAL, root, policy)
    D.do_decompose("dir-1", [_clause(**over)], root, policy)
    return root, policy, "dir-1"


class DirectionTest(unittest.TestCase):
    def test_clean_direction_passes_five_gates(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, did = _prepare(Path(td))
            result = D.run_check(did, root, policy)
            self.assertTrue(result["ok"], result["gates"])

    def test_g1_text_tamper_red(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, did = _prepare(Path(td))
            D.do_freeze(did, root, policy)
            path = D.record_path(did, root, policy)
            rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()]
            rows[0]["text"] += "。"
            path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                                    for r in rows), encoding="utf-8")
            self.assertFalse(D.run_check(did, root, policy)["gates"]["G1"]["ok"])

    def test_g2_missing_acceptance_red(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, did = _prepare(Path(td), acceptance="")
            self.assertFalse(D.run_check(did, root, policy)["gates"]["G2"]["ok"])

    def test_g3_undeclared_ref_red(self):
        text = "本方向与 AX-ALPHA 保持一致。"
        with tempfile.TemporaryDirectory() as td:
            root, policy = _root(Path(td))
            D.do_intake("dir-1", text, "考题", GOAL, root, policy)
            D.do_decompose("dir-1", [_clause(statement=text, trace=text)],
                           root, policy)
            self.assertFalse(D.run_check("dir-1", root, policy)["gates"]["G3"]["ok"])

    def test_g4_trace_not_substring_red(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, did = _prepare(Path(td), trace="原文里没有这句话")
            self.assertFalse(D.run_check(did, root, policy)["gates"]["G4"]["ok"])

    def test_g5_negative_not_killed_red(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, did = _prepare(
                Path(td), negative="run:py/direction.py::probe exit-zero")
            self.assertFalse(D.run_check(did, root, policy)["gates"]["G5"]["ok"])

    def test_sign_only_moc(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, did = _prepare(Path(td))
            D.do_freeze(did, root, policy)
            with self.assertRaises(D.DirectionError):
                D.do_sign(did, "d", root, policy)
            out = D.do_sign(did, "moc", root, policy)
            self.assertEqual(out["status"], "signed")

    def test_new_ruling_gate_unsigned_red_signed_green(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, did = _prepare(Path(td))
            bad = {"new-rule": f"# 新裁定\n\n方向受理：{did}@{'0' * 64}\n\n来源：考题。\n"}
            self.assertTrue(D.gate_violations(bad, {"new-rule": "2026-12-05"},
                                              root, policy))
            D.do_freeze(did, root, policy)
            D.do_sign(did, "moc", root, policy)
            rec, _ = D.load_direction(did, root, policy)
            good = {"new-rule": f"# 新裁定\n\n方向受理：{did}@{rec['frozen_hash']}"
                                "\n\n来源：考题。\n"}
            self.assertEqual(D.gate_violations(good, {"new-rule": "2026-12-05"},
                                               root, policy), [])

    def test_historical_ruling_not_retroactive(self):
        with tempfile.TemporaryDirectory() as td:
            root, policy, _did = _prepare(Path(td))
            old = {"old-rule": "# 旧裁定\n\n来源：旧。\n"}
            self.assertEqual(D.gate_violations(old, {"old-rule": "2026-12-03"},
                                               root, policy), [])
            exempt = {name: "# 先程序裁定\n\n来源：旧。\n"
                      for name in policy["gate"]["exempt_rulings"]}
            dates = {name: "2026-12-04" for name in exempt}
            self.assertEqual(D.gate_violations(exempt, dates, root, policy), [])


if __name__ == "__main__":
    unittest.main()
