"""忠实性锚覆盖面扩展批（2→6）考题件：runtime/proofs/ 四件新锚 ＋ 锚核验传感器接线。

法源：core/law/enforcement-registry.toml [anchors] 段（锚表登记面）＋
      core/mathematical-model/agent-runtime.toml（AGT-06／AGT-17／AGT-18／AGT-16 法条）；
      传感器＝py/feedback.py verify-anchors（切片核验四查＋漏登即红）。
形态：照 runtime/tests/test_proofs.py（锚件自退出 0＋末行单行 JSON）＋
      runtime/tests/test_fv_phase1.py 的 R-08 五本同答件（链验族）。

考题（先红后绿）：
  ① 每锚基线绿：真穷举跑通、断言非空转（PASS 行数＝total、cases>0、total≥8——
     空转锚件不许蒙混；每性质至少 1 真样本由 ② 的 caught≥1 兜住）。
  ② 每锚内置变异全红：detects 声明的每个坏形态必在至少一个样本上被逮（caught≥1）。
  ③ 锚核验传感器：新四锚全被 verify-anchors 认到（6 件齐）。
  ④ 变异抽验（考题内置）：篡改任一新锚 quote 一词 → verify-anchors 红；复原绿。
  ⑤ 登记册双向脱钩：锚表漏登一件 → 红（covers 漏登＝双向脱钩红；整条漏登＝漏登即红）。
  ⑥ rust 面锚（链验族含 rust）：cargo test 配套负例在场。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path


import enforcement_registry as er  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)

PROOFS = PATHS.get("runtime_proofs")
REGISTRY = PATHS.get("core_law") / "enforcement-registry.toml"

#: 四件新锚（文件名, 末行 JSON 的 tool 名, 锚表 id）＋打样两件（回归护栏）。
NEW_ANCHORS = [
    ("budget-gate-faithful.py", "budget-gate-faithful", "budget-gate"),
    ("workorder-seal-faithful.py", "workorder-seal-faithful", "workorder-seal"),
    ("workorder-open-faithful.py", "workorder-open-faithful", "workorder-open"),
    ("chain-verify-family-faithful.py", "chain-verify-family-faithful",
     "chain-verify-family"),
]
OLD_ANCHORS = [
    ("accept-gate-faithful.py", "accept-gate-faithful", "accept-gate"),
    ("ledger-chain-faithful.py", "ledger-chain-faithful", "ledger-chain"),
]
ALL_ANCHORS = NEW_ANCHORS + OLD_ANCHORS

#: 锚件跑的缓存（一批只跑一遍——②复用①的真跑结果，避免两跑两算）。
_RUN_CACHE: dict[str, dict] = {}


def run_anchor(script: str, tool: str) -> dict:
    """真跑一件锚件：返回 {rc, stdout, stderr, summary}（末行单行 JSON）。"""
    key = f"{script}|{tool}"
    if key in _RUN_CACHE:
        return _RUN_CACHE[key]
    env = dict(os.environ)
    # 兜底搜索路径经 boot 公开面给（不灌字面目录）：仓根＋导入面目录集
    env.setdefault("PYTHONPATH", os.pathsep.join(
        [str(REPO), *boot.import_surface_dirs(REPO)]))
    proc = subprocess.run([sys.executable, str(PROOFS / script)],
                          capture_output=True, text=True, timeout=900, env=env,
                          cwd=str(REPO))
    out = proc.stdout or ""
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    summary: dict = {}
    if lines:
        try:
            summary = json.loads(lines[-1])
        except json.JSONDecodeError:
            summary = {}
    res = {"rc": proc.returncode, "stdout": out, "stderr": proc.stderr or "",
           "summary": summary, "lines": lines}
    _RUN_CACHE[key] = res
    return res


def run_sensor() -> dict:
    """真跑锚核验传感器（py/feedback.py verify-anchors）。"""
    proc = subprocess.run([sys.executable, str(PATHS.get("file_py_feedback_py")),
                           "verify-anchors"],
                          capture_output=True, text=True, timeout=300,
                          cwd=str(REPO))
    out = proc.stdout or ""
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    summary: dict = {}
    if lines:
        try:
            summary = json.loads(lines[-1])
        except json.JSONDecodeError:
            summary = {}
    return {"rc": proc.returncode, "stdout": out, "stderr": proc.stderr or "",
            "summary": summary}


def mutate_quote(quote: str) -> str:
    """把引文改一个词（末字母换掉）——改完引文不再逐字在法源窗口内。"""
    m = re.search(r"[A-Za-z]{3,}", quote)
    if not m:
        return quote + "（篡）"
    word = m.group(0)
    tail = "x" if word[-1] != "x" else "y"
    return quote.replace(word, word[:-1] + tail, 1)


# ---------------------------------------------------------------------------
# 考题①②：每锚基线绿＋内置变异全红
# ---------------------------------------------------------------------------
class NewAnchorsBaseline(unittest.TestCase):
    """①基线绿（真穷举跑通＋非空转）②内置变异全红（每个坏形态被逮）。"""

    def test_anchors_baseline_green_and_non_vacuous(self):
        for script, tool, aid in ALL_ANCHORS:
            with self.subTest(anchor=aid):
                res = run_anchor(script, tool)
                self.assertEqual(res["rc"], 0,
                                 f"{script} 退出码 {res['rc']}\n"
                                 f"{res['stdout'][-1500:]}\n{res['stderr'][-500:]}")
                row = res["summary"]
                self.assertEqual(row.get("tool"), tool)
                self.assertEqual(row.get("status"), "ok")
                self.assertEqual(row.get("failed"), 0)
                total = int(row.get("total") or 0)
                self.assertGreaterEqual(total, 8,
                                        f"{script} 断言过少（空转嫌疑）")
                self.assertGreater(int(row.get("cases") or 0), 0,
                                   f"{script} 穷举面为空")
                passed_lines = [ln for ln in res["lines"]
                                if ln.strip().startswith("[PASS]")]
                self.assertEqual(len(passed_lines), total,
                                 f"{script} PASS 行数与 total 不符（非空转检查）")

    def test_every_declared_mutation_is_caught(self):
        for script, tool, aid in NEW_ANCHORS:
            with self.subTest(anchor=aid):
                res = run_anchor(script, tool)
                row = res["summary"]
                muts = row.get("mutations")
                self.assertTrue(isinstance(muts, list) and muts,
                                f"{script} 未声明内置变异")
                for m in muts:
                    self.assertIsInstance(m, dict,
                                          f"{script} 变异声明须为结构化对象：{m!r}")
                    self.assertTrue(str(m.get("label") or "").strip(),
                                    f"{script} 变异缺 label")
                    self.assertTrue(str(m.get("detects") or "").strip(),
                                    f"{script} 变异缺 detects（须点名所逮性质）")
                    self.assertGreaterEqual(int(m.get("caught") or 0), 1,
                                            f"{script} 变异没被逮住：{m!r}")

    def test_anchor_files_declare_covers_and_registry_agrees(self):
        """锚件自声明的 covers 与登记册锚表须一致（双向脱钩即红）。"""
        doc = er.load_registry(REGISTRY)
        table = er.anchor_table(doc)
        for script, tool, aid in NEW_ANCHORS:
            with self.subTest(anchor=aid):
                self.assertIn(aid, table, f"锚表漏登 {aid}")
                covers = er.anchor_covers_of(PROOFS / script)
                self.assertTrue(covers, f"{script} 无 ANCHOR_COVERS 声明")
                self.assertEqual({str(c.get("fact_id")) for c in covers},
                                 {str(c) for c in (table[aid].get("covers") or [])},
                                 f"{aid} covers 双向脱钩")


# ---------------------------------------------------------------------------
# 考题③：锚核验传感器认到 6 件
# ---------------------------------------------------------------------------
class AnchorSensor(unittest.TestCase):
    """③新四锚全被 verify-anchors 认到（6 件齐、切片核验全过）。"""

    def test_sensor_sees_six_anchors(self):
        res = run_sensor()
        self.assertEqual(res["rc"], 0,
                         f"verify-anchors 红了\n{res['stdout'][-1200:]}"
                         f"\n{res['stderr'][-400:]}")
        self.assertEqual(res["summary"].get("status"), "ok")
        detail = res["summary"].get("detail") or {}
        self.assertEqual(int(detail.get("checked") or 0), 6,
                         f"锚件数不是 6：{detail}")
        self.assertIn("6 件忠实性锚", res["stdout"])


# ---------------------------------------------------------------------------
# 考题④：变异抽验——篡 quote 一词 → 传感器红；复原绿
# ---------------------------------------------------------------------------
class QuoteTamperRedGreen(unittest.TestCase):
    """④任一新锚的 quote 改一个词 → verify-anchors 红（引文不在锚行窗口）；复原绿。"""

    def test_quote_tamper_red_and_restore_green(self):
        for script, tool, aid in NEW_ANCHORS:
            with self.subTest(anchor=aid):
                path = PROOFS / script
                original = path.read_bytes()
                try:
                    covers = er.anchor_covers_of(path)
                    self.assertTrue(covers, f"{script} 无 covers 行")
                    quote = str((covers or [{}])[0].get("quote") or "")
                    self.assertTrue(quote, f"{script} covers 行缺引文")
                    src = original.decode("utf-8")
                    self.assertIn(quote, src)
                    bad = mutate_quote(quote)
                    self.assertNotEqual(bad, quote)
                    path.write_text(src.replace(quote, bad, 1), encoding="utf-8")
                    res = run_sensor()
                    self.assertNotEqual(res["rc"], 0,
                                        f"{aid} 篡引文后传感器竟绿")
                    self.assertIn("引文不在锚行窗口", res["stdout"],
                                  f"{aid} 篡引文未点名红因：{res['stdout'][-600:]}")
                finally:
                    path.write_bytes(original)
                after = run_sensor()
                self.assertEqual(after["rc"], 0,
                                 f"{aid} 复原后仍红\n{after['stdout'][-800:]}")


# ---------------------------------------------------------------------------
# 考题⑤：登记册双向脱钩——锚表漏登一件 → 红
# ---------------------------------------------------------------------------
class RegistryAnchorTableTwoWay(unittest.TestCase):
    """⑤covers 漏登＝双向脱钩红；整条漏登＝漏登即红（在盘锚件未登记）。"""

    def _problems(self, doc: dict) -> list[str]:
        return er.anchor_slice_problems(doc, REPO, er.load_formulas())

    def test_missing_covers_entry_is_red(self):
        doc = er.load_registry(REGISTRY)
        tampered = copy.deepcopy(doc)
        rows = tampered.get("anchors", {}).get("entry", [])
        hit = [r for r in rows if r.get("id") == "budget-gate"]
        self.assertTrue(hit, "锚表没有 budget-gate 行")
        hit[0]["covers"] = []                      # covers 漏登
        problems = self._problems(tampered)
        self.assertTrue(any("双向脱钩" in p for p in problems),
                        f"covers 漏登未判红：{problems}")

    def test_unregistered_anchor_file_is_red(self):
        doc = er.load_registry(REGISTRY)
        tampered = copy.deepcopy(doc)
        rows = tampered.get("anchors", {}).get("entry", [])
        tampered["anchors"]["entry"] = [
            r for r in rows if r.get("id") != "budget-gate"]   # 整条漏登
        problems = self._problems(tampered)
        self.assertTrue(any("未登记" in p for p in problems),
                        f"锚表整条漏登未判红：{problems}")

    def test_clean_registry_has_no_problems(self):
        doc = er.load_registry(REGISTRY)
        self.assertEqual(self._problems(doc), [])


# ---------------------------------------------------------------------------
# 考题⑥：rust 面锚（链验族含 rust）——配套负例在场
# ---------------------------------------------------------------------------
class RustNegativeCase(unittest.TestCase):
    """⑥rust 本的「只篡 t」负例在场（cargo test chain_tamper_t_only_detected）。"""

    RUST = PATHS.get("engine_kernel")
    NEG = "chain_tamper_t_only_detected"

    def test_rust_negative_case_source_present(self):
        hits = []
        for p in list((self.RUST / "src").rglob("*.rs")) + \
                list((self.RUST / "tests").rglob("*.rs")):
            if self.NEG in p.read_text(encoding="utf-8", errors="ignore"):
                hits.append(p.relative_to(self.RUST).as_posix())
        self.assertTrue(hits, f"rust 负例 {self.NEG} 不在场")

    def test_rust_negative_case_passes(self):
        cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo")
        if not Path(cargo).exists():
            self.skipTest("cargo 不在 PATH（rust 本考题跳过，见报告偏差）")
        proc = subprocess.run([cargo, "test", self.NEG], cwd=str(self.RUST),
                              capture_output=True, text=True, timeout=1800)
        self.assertEqual(proc.returncode, 0,
                         f"cargo test {self.NEG} 红了\n{proc.stdout[-800:]}"
                         f"\n{proc.stderr[-400:]}")


if __name__ == "__main__":
    unittest.main()
