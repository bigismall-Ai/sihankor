"""代码 AST 判重索引考题（test_code_probe）——probe --code 模式的机械考题面。

工单口径（七条）：
  ① 同签名同体不同文件 → 精确重复红（NPL-02）；
  ② 同签名不同体 → 不判精确重复（NPL-04 合法共存：同口不同规格）；
  ③ 改名但结构同 → 近似候选（suspect），不自动红（NPL-03 疑似退人）；
  ④ 未涉及改动文件的存量重复 → check 不红；
  ⑤ 涉及改动文件的新增重复 → check 红且点名；
  ⑥ scan 输出确定、可复算；query 命中；
  ⑦ probe 原公式模式与 --selftest 不回红（加 --code 不得回伤原面）。

考题面纪律：零模型、零网络；夹具落临时目录，不碰盘上被扫描文件。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
ROOT = REPO
PY = PATHS.get("toolkit_devices")

import code_index as ci  # noqa: E402  被测设备面

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

# 两条长函数体（token 数够进近似面；结构同、名字可换）。
BODY_A = """    total = 0
    for item in items:
        if item.weight > limit:
            total += item.weight
        else:
            total += item.weight * 2
    return total
"""

BODY_B = """    total = 0
    for item in items:
        if item.weight > limit:
            total += item.weight
        else:
            total += item.weight * 3
    return total
"""

FUNC_ALPHA = "def alpha(items, limit):\n" + BODY_A
FUNC_BETA = "def beta(items, limit):\n" + BODY_A      # 改名但结构同
FUNC_GAMMA = "def gamma(items, limit):\n" + BODY_B     # 同签名不同体


class CodeProbeBase(unittest.TestCase):
    """临时仓根（py/ 子目录）＋真政策件（roots 相对仓根）。"""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "py").mkdir(parents=True, exist_ok=True)
        self.policy = ci.load_policy()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def index(self):
        return ci.build_index(self.policy, self.root)

    def groups_of(self, index, name: str):
        return [g for g in index["exact_groups"] if g["name"] == name]


class TestExactDuplicate(CodeProbeBase):
    """① 同签名同体不同文件 → 精确重复红；② 同签名不同体 → 不判重。"""

    def test_same_signature_same_body_is_exact_duplicate(self):
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_ALPHA + "\n")
        index = self.index()
        groups = self.groups_of(index, "alpha")
        self.assertEqual(len(groups), 1, "同签名同体应成一组精确重复")
        members = {m["path"] for m in groups[0]["members"]}
        self.assertEqual(members, {"py/a.py", "py/b.py"})
        # 改动面内的精确重复 ⇒ 红并点名
        verdict = ci.check(index, {"py/b.py"})
        self.assertEqual(verdict["verdict"], "red")
        self.assertEqual(len(verdict["red"]), 1)
        named = {m["path"] for m in verdict["red"][0]["members"]}
        self.assertEqual(named, {"py/a.py", "py/b.py"})

    def test_same_signature_different_body_is_not_duplicate(self):
        """NPL-04：同口不同规格可以共存——不判精确重复。"""
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_GAMMA + "\n")
        index = self.index()
        self.assertEqual(self.groups_of(index, "alpha"), [])
        self.assertEqual(self.groups_of(index, "gamma"), [])
        verdict = ci.check(index, {"py/a.py", "py/b.py"})
        self.assertEqual(verdict["verdict"], "green", "同签名不同体不得判红")


class TestNearDuplicate(CodeProbeBase):
    """③ 改名但结构同 → 近似候选，不自动红。"""

    def test_renamed_same_structure_is_suspect_not_red(self):
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_BETA + "\n")
        index = self.index()
        # 不是精确重复（口不同：名字不同）
        self.assertEqual(self.groups_of(index, "alpha"), [])
        self.assertEqual(self.groups_of(index, "beta"), [])
        # 是近似候选（结构同）
        pairs = [(p["a_name"], p["b_name"]) for p in index["suspect_pairs"]]
        self.assertIn(("alpha", "beta"), pairs, "改名但结构同应进近似候选")
        # 近似候选不判红
        verdict = ci.check(index, {"py/a.py", "py/b.py"})
        self.assertEqual(verdict["verdict"], "green", "近似候选不得自动红")


class TestCheckFace(CodeProbeBase):
    """④ 存量重复不红；⑤ 涉及改动文件的新增重复 → 红且点名。"""

    def test_stored_duplicate_not_in_changed_files_stays_green(self):
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_ALPHA + "\n")
        self.write("py/c.py", "def gamma(x):\n    return x + 1\n")
        index = self.index()
        verdict = ci.check(index, {"py/c.py"})
        self.assertEqual(verdict["verdict"], "green", "未涉及改动文件的存量重复不得红")
        self.assertGreater(verdict["stored_count"], 0, "存量重复仍须被点名计数")

    def test_new_duplicate_in_changed_file_goes_red_and_names(self):
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_ALPHA + "\n")
        index = self.index()
        verdict = ci.check(index, {"py/b.py"})
        self.assertEqual(verdict["verdict"], "red")
        red = verdict["red"][0]
        self.assertEqual(red["name"], "alpha")
        self.assertIn("py/b.py", {m["path"] for m in red["members"]})
        self.assertIn("py/a.py", {m["path"] for m in red["members"]})

    def test_pre_existing_member_touched_but_not_new_stays_green(self):
        """基线对表面：base 已有的重复成员即便文件被改，也不是「新增」⇒ 不红。"""
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_ALPHA + "\n")
        index = self.index()
        base = self.index()          # 以同面充当 base 时刻的索引（成员全在 base ⇒ 无新增）
        verdict = ci.check(index, {"py/a.py", "py/b.py"}, base)
        self.assertEqual(verdict["verdict"], "green", "存量重复（成员 base 已在）不得红")
        self.assertTrue(verdict["base_compared"])


class TestScanQuery(CodeProbeBase):
    """⑥ scan 输出确定、可复算；query 命中。"""

    def test_scan_is_deterministic_and_recomputable(self):
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_GAMMA + "\n")
        i1 = self.index()
        i2 = self.index()
        self.assertEqual(i1["digest"], i2["digest"], "同盘两次索引必须逐字节同")
        out = self.root / "generated" / "code-index.json"
        ci.write_index(i1, out, self.policy)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], "code-index@1")
        self.assertEqual(len(payload["symbols"]), len(i1["symbols"]))
        self.assertNotIn("_seq", payload["symbols"][0], "私有字段不得落盘")

    def test_query_finds_same_name_signature_and_body(self):
        self.write("py/a.py", FUNC_ALPHA + "\n")
        self.write("py/b.py", FUNC_ALPHA + "\n")
        index = self.index()
        res = ci.query(index, "alpha")
        self.assertGreater(res["hit_count"], 0)
        rels = {r for h in res["hits"] for r in h["relation"]}
        self.assertIn("same_name", rels)
        self.assertIn("same_signature", rels)
        paths = {h["symbol"]["path"] for h in res["hits"]}
        self.assertIn("py/b.py", paths, "query 应命中同名/同体候选")


class TestCli(CodeProbeBase):
    """CLI 面：--code scan/query/check 真跑（末行单行 JSON）。"""

    def _run(self, *args: str, cwd: Path | None = None):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(PY), env.get("PYTHONPATH", "")])
        return subprocess.run([sys.executable, str(PATHS.get("file_py_probe_py")), *args],
                              cwd=str(cwd or ROOT), capture_output=True, text=True, env=env)

    def test_cli_scan_and_check_in_temp_git_repo(self):
        # 造临时 git 仓：基线提交含 a.py，随后新增 b.py（同签名同体）⇒ 改动面新增重复 ⇒ 红
        git = lambda *a: subprocess.run(["git", *a], cwd=str(self.root),
                                        capture_output=True, text=True)
        git("init", "-q")
        git("config", "user.email", "probe@test.local")
        git("config", "user.name", "probe-test")
        self.write("py/a.py", FUNC_ALPHA + "\n")
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        self.write("py/b.py", FUNC_ALPHA + "\n")

        res = self._run("--code", "check", "--base", "HEAD", "--root", str(self.root))
        last = res.stdout.strip().splitlines()[-1]
        payload = json.loads(last)
        self.assertEqual(payload["tool"], "probe")
        self.assertEqual(payload["status"], "reject", "改动面新增重复应判红")
        self.assertEqual(payload["detail"]["verdict"], "red")
        self.assertEqual(res.returncode, 1)

        # scan：落盘索引件且末行 JSON
        res2 = self._run("--code", "scan", "--root", str(self.root),
                         "--out", str(self.root / "idx.json"))
        payload2 = json.loads(res2.stdout.strip().splitlines()[-1])
        self.assertEqual(payload2["status"], "ok")
        self.assertTrue((self.root / "idx.json").is_file())

        # query：命中
        res3 = self._run("--code", "query", "alpha", "--root", str(self.root))
        payload3 = json.loads(res3.stdout.strip().splitlines()[-1])
        self.assertEqual(payload3["status"], "ok")
        self.assertGreater(payload3["detail"]["hit_count"], 0)

    def test_cli_usage_errors(self):
        res = self._run("--code", "check")
        payload = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["status"], "usage")
        res2 = self._run("--code", "bogus")
        payload2 = json.loads(res2.stdout.strip().splitlines()[-1])
        self.assertEqual(payload2["status"], "usage")


class TestProbeOriginalFace(CodeProbeBase):
    """⑦ 加 --code 不得回伤原面：--selftest 与自由文本模式照旧。"""

    def test_selftest_still_green(self):
        # 原面回归只测 probe 公式/五层漏斗；隔离 live 眼睛席位，避免 anchored
        # LLM 提名把“同料两次”变成模型抖动（主仓/工地偶发不一致，非 AST 回退）。
        empty_seats = self.root / "empty-seats"
        empty_seats.mkdir()
        env = dict(os.environ)
        env["SIH_SEATS_ROOT"] = str(empty_seats)
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(PY), env.get("PYTHONPATH", "")])
        res = subprocess.run([sys.executable, str(PATHS.get("file_py_probe_py")), "--selftest"],
                             cwd=str(ROOT), capture_output=True, text=True, env=env)
        self.assertEqual(res.returncode, 0, res.stdout[-2000:] + res.stderr[-2000:])
        payload = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["status"], "ok")

    def test_free_text_mode_still_green(self):
        empty_seats = self.root / "empty-seats"
        empty_seats.mkdir()
        env = dict(os.environ)
        env["SIH_SEATS_ROOT"] = str(empty_seats)
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(PY), env.get("PYTHONPATH", "")])
        res = subprocess.run([sys.executable, str(PATHS.get("file_py_probe_py")), "上下文只记引用"],
                             cwd=str(ROOT), capture_output=True, text=True, env=env)
        self.assertEqual(res.returncode, 0, res.stdout[-2000:] + res.stderr[-2000:])
        payload = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["status"], "ok")


if __name__ == "__main__":
    unittest.main()
