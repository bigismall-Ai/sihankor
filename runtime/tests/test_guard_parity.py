"""守卫跨面对表（守卫批一，铁律八：零 import 跨面）。

两面各持一份同式副本：py/guard.py（母本，带命令面）与 runtime/sihruntime/guard.py
（runtime 面库件）。本测试盯四件事：

  ① 同式：两副本的核心段（CORE-BEGIN…CORE-END 之间）**逐字节相同**——改了任一面
     必须同批改另一面，否则本测试红。
  ② 同判：同一批判例（core/law/guard-cases.toml）在两面跑出的结论逐条相同。
  ③ 同源：两面读同一批法源件、同一张锁表（不是两份各自的）。
  ④ 同拒：词典漂一字，两面都拒载（fail-closed 方向一致）。

跨面装载只在本测试面发生（importlib 按路径加载 py 侧副本）——**代码面零跨面 import**：
runtime/sihruntime/guard.py 不 import py/ 的任何模块，py/guard.py 不 import runtime/ 的。
跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests`
"""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))

from sihruntime import guard as rt_guard  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


def _load_py_face():
    """按路径加载 py 侧副本（测试面跨面装载；代码面不跨面 import）。"""
    path = PATHS.get("file_py_guard_py")
    spec = importlib.util.spec_from_file_location("py_guard_face", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["py_guard_face"] = module
    spec.loader.exec_module(module)
    return module


def _core_text(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text[text.index("# ==== CORE-BEGIN ===="):text.index("# ==== CORE-END ====")]


class GuardParityTest(unittest.TestCase):
    def setUp(self):
        self.py = _load_py_face()
        self.rt = rt_guard

    # ① 同式

    def test_core_sections_are_byte_identical(self):
        a = _core_text(PATHS.get("file_py_guard_py"))
        b = _core_text(PATHS.get("runtime_sihruntime") / "guard.py")
        self.assertEqual(a, b, "两面核心段不同式了（改一面必须同批改另一面）")

    def test_no_cross_face_import(self):
        """代码面零跨面 import：runtime 副本不碰 py/，py 副本不碰 runtime/。"""
        rt_src = (PATHS.get("runtime_sihruntime") / "guard.py").read_text(encoding="utf-8")
        py_src = (PATHS.get("file_py_guard_py")).read_text(encoding="utf-8")
        for bad in ("import seats", "from seats import", "sihruntime"):
            self.assertNotIn(bad, rt_src, f"runtime 副本不该出现 {bad!r}")
        for bad in ("import sihruntime", "from sihruntime", "sihruntime"):
            self.assertNotIn(bad, py_src, f"py 副本不该出现 {bad!r}")

    # ② 同判

    def test_same_verdict_on_every_case(self):
        live = ["k-fixture-live-key-0123456789"]
        py_guard = self.py.load(live_keys=live)
        rt_guard = self.rt.load(live_keys=live)
        cases = py_guard.case_rows()
        self.assertTrue(cases)
        for case in cases:
            got_py = self.py._case_outcome(py_guard, case)
            got_rt = self.rt._case_outcome(rt_guard, case)
            self.assertEqual(got_py, got_rt, f"{case.get('id')}：两面判定不同")
            self.assertEqual(got_py, str(case.get("expect")),
                             f"{case.get('id')}：判定与判例对不上")

    def test_same_scan_hits_and_redaction(self):
        live = ["k-fixture-live-key-0123456789"]
        py_guard = self.py.load(live_keys=live)
        rt_guard = self.rt.load(live_keys=live)
        text = "token=sk-abcdefghijklmnopqrstuvwx key=k-fixture-live-key-0123456789"
        for surface in py_guard.secret_surfaces():
            a = py_guard.scan(surface, text)
            b = rt_guard.scan(surface, text)
            self.assertEqual(a, b, f"{surface}：两面命中清单不同")
            self.assertEqual(py_guard.redact(text, a), rt_guard.redact(text, b))

    # ③ 同源

    def test_same_law_files_and_lock(self):
        self.assertEqual(self.py.SECRETS_FILE, self.rt.SECRETS_FILE)
        self.assertEqual(self.py.ACTIONS_FILE, self.rt.ACTIONS_FILE)
        self.assertEqual(self.py.CASES_FILE, self.rt.CASES_FILE)
        self.assertEqual(self.py.LOCK_FILE, self.rt.LOCK_FILE)
        self.assertTrue(self.rt.LOCK_FILE.is_file(), "词典锁表缺件")

    def test_same_seat_local_paths(self):
        """席位册搬家批：两面席位私密路径清单同源（路径级规则的现读源一样）。"""
        self.assertEqual(self.py.seat_local_paths(), self.rt.seat_local_paths(),
                         "两面席位私密路径清单不同源")

    def test_same_fingerprints(self):
        live = ["k-fixture-live-key-0123456789"]
        self.assertEqual(self.py.load(live_keys=live).versions,
                         self.rt.load(live_keys=live).versions)

    # ④ 同拒（词典漂一字＝拒载）

    def test_both_faces_refuse_on_lock_drift(self):
        secrets, secrets_text = self.py.load_toml(self.py.SECRETS_FILE)
        actions, actions_text = self.py.load_toml(self.py.ACTIONS_FILE)
        cases, cases_text = self.py.load_toml(self.py.CASES_FILE)
        drifted = self.py.lock_body(secrets, secrets_text + " ",
                                    actions, actions_text, cases, cases_text)
        problems = self.py.verify_lock(drifted)
        self.assertTrue(problems, "锁表对表没抓到词典漂移（闸不自证）")
        self.assertTrue(self.rt.verify_lock(drifted), "runtime 面同查也没抓到")

    def test_lock_self_proof_detects_hand_edit(self):
        import json
        lock = json.loads(self.rt.LOCK_FILE.read_text(encoding="utf-8"))
        lock["body"]["guard-secrets"]["rules"]["sk-prefix-key"] = "0" * 16
        self.assertNotEqual(self.py.lock_self_proof(lock["body"]),
                            str(lock.get("self_proof")),
                            "锁表被手改后自证 sha 竟然还对得上")


if __name__ == "__main__":
    unittest.main()
