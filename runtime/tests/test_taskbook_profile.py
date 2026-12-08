"""taskbook 跨仓收稿 profile 考题（runtime/tests/test_taskbook_profile.py）。

先红后绿：修前 ①③④⑤⑥ 红（profile 面根本不存在——政策件没有 [collect.profile]，
代码没有 resolve_profile，五项检查硬编码 sihankor 形状）；修后八题全绿。

纯机械考题：不真调后端、不真跑 gates（假命令＋夹具仓＋临时政策件）。
被考面：core/law/taskbook-policy.toml [collect.profile] ＋ py/taskbook.py 的
profile 解析与五项检查参数化（检查语义不变，只参数化命令形状）。
"""
import copy
import importlib.util
import inspect
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_POLICY = _REPO_ROOT / "core" / "law" / "taskbook-policy.toml"


def _load_taskbook():
    spec = importlib.util.spec_from_file_location(
        "sih_taskbook_under_test", PATHS.path("taskbook_src"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


TB = _load_taskbook()

# 钉死形状（sihankor profile，2026-12-03 改钉：-k 词干过匹配全族→-p 精确文件名＋PYTHONPATH）
# ——逐字钉死：profile 解析出来必须与它逐项等价。
OLD_EXAM_GLOBS = ["runtime/tests/test_*.py", "runtime/proofs/**"]
OLD_EXAM_CWD = "."
OLD_EXAM_RUN_CMD = ["env", "PYTHONPATH=runtime", sys.executable, "-m", "unittest",
                    "discover", "-s", "runtime/tests", "-p", "test_taskbook_profile.py"]
OLD_GATES_CMD = ["python3", "py/gates.py"]
OLD_SUPPLEMENT_CMD = [
    ["python3", "py/guide.py", "--agents"],
    ["git", "diff", "--exit-code", "--", "AGENTS.md"],
    ["python3", "runtime/bin/sih", "handbook", "--check"],
]


class ProfileBase(unittest.TestCase):
    def setUp(self):
        self.policy = TB.load_policy(_POLICY)

    def _policy_text(self):
        return _POLICY.read_text(encoding="utf-8")


class TestProfileParse(ProfileBase):
    """①② profile 解析面。"""

    def test_01_sihankor_profile_equals_old_hardcode(self):
        """① sihankor profile 解析＝旧硬编码逐项等价（回归钉——重构不改行为）。"""
        prof = self.policy["collect"]["profile"]["sihankor"]
        self.assertEqual(prof["exam_glob"], OLD_EXAM_GLOBS)
        self.assertEqual(prof["exam_cwd"], OLD_EXAM_CWD)
        self.assertEqual(
            TB.expand_cmd(prof["exam_run_cmd"], exam="test_taskbook_profile",
                          exam_path="runtime/tests/test_taskbook_profile.py"),
            OLD_EXAM_RUN_CMD)
        self.assertEqual(prof["gates_cmd"], OLD_GATES_CMD)
        self.assertEqual(prof["gates_pass"], "same_as_first")
        self.assertEqual(prof["supplement_cmd"], OLD_SUPPLEMENT_CMD)

    def test_02_agent_framework_profile_has_five_items(self):
        """② agent-framework profile 解析出五项（含 PYTHONPATH=src 形与契约自检）。"""
        prof = self.policy["collect"]["profile"]["agent-framework"]
        for key in ("exam_glob", "exam_run_cmd", "gates_cmd", "supplement_cmd", "gates_pass"):
            self.assertIn(key, prof)
            self.assertTrue(prof[key], f"agent-framework profile 的 {key} 不许为空")
        exam_joined = " ".join(prof["exam_run_cmd"])
        self.assertIn("PYTHONPATH=src", exam_joined)
        self.assertIn("pytest", exam_joined)
        gates_joined = " ".join(prof["gates_cmd"])
        self.assertIn("pytest", gates_joined)
        self.assertIn("tests/", gates_joined)
        sup_joined = " ".join(" ".join(step) for step in prof["supplement_cmd"])
        self.assertIn("CONTRACT-SHA256", sup_joined)
        self.assertEqual(prof["gates_pass"], "green")

    def test_05_unknown_repo_rejected_no_silent_fallback(self):
        """⑤ 未知仓→拒收并报「跨仓收稿需 profile」，不静默回落 sihankor。"""
        prof, pname, err = TB.resolve_profile(self.policy, Path("/tmp/no-such-repo-xyz-42"))
        self.assertIsNone(prof)
        self.assertIn("跨仓收稿需 profile", err)
        # 本仓照常对表（不拒）
        prof2, pname2, err2 = TB.resolve_profile(self.policy, _REPO_ROOT)
        self.assertIsNotNone(prof2)
        self.assertEqual(err2, "")
        self.assertEqual(pname2, "sihankor")


class TestProfileFailClosed(ProfileBase):
    """③④⑥ 装载即验：缺声明／含跳过语义／缺 profile 段＝拒载（fail-closed）。"""

    def _load_mutated(self, mutate):
        text = self._policy_text()
        mutated = mutate(text)
        self.assertNotEqual(mutated, text, "夹具变异没生效（政策件文本变了？照盘核对）")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "taskbook-policy.toml"
            p.write_text(mutated, encoding="utf-8")
            with self.assertRaises(TB.PolicyError) as ctx:
                TB.load_policy(p)
            return str(ctx.exception)

    def test_03_missing_declaration_names_the_missing_item(self):
        """③ profile 缺任一项声明→装载即拒并点名缺项。"""
        def mutate(text):
            return text.replace('gates_pass = "same_as_first"', "", 1)
        msg = self._load_mutated(mutate)
        self.assertIn("gates_pass", msg)
        self.assertIn("sihankor", msg)

    def test_04_skip_semantics_and_empty_cmd_rejected(self):
        """④ 防降级：profile 声明含 skip／空命令→拒载（不许跳过检查）。"""
        def mutate_skip(text):
            return text.replace(
                'gates_cmd = ["python3", "py/gates.py"]\ngates_pass = "same_as_first"',
                'gates_cmd = ["skip"]\ngates_pass = "same_as_first"', 1)
        msg = self._load_mutated(mutate_skip)
        self.assertIn("skip", msg)

        def mutate_empty(text):
            return text.replace(
                'exam_run_cmd = ["env", "PYTHONPATH=runtime", "{python}", "-m", "unittest", "discover", "-s", "runtime/tests", "-p", "{exam_file}"]',
                'exam_run_cmd = []', 1)
        msg2 = self._load_mutated(mutate_empty)
        self.assertIn("exam_run_cmd", msg2)

        def mutate_blank(text):
            return text.replace(
                'supplement_cmd = [\n  ["python3", "py/guide.py", "--agents"],',
                'supplement_cmd = [\n  [""],', 1)
        msg3 = self._load_mutated(mutate_blank)
        self.assertIn("supplement_cmd", msg3)

    def test_06_policy_without_profile_section_rejected(self):
        """⑥ 政策件缺 profile 段→装载即验拒载。"""
        def mutate(text):
            head = text.split("[collect.profile.sihankor]")[0]
            tail = text.split("[[collect.conflict_kinds]]", 1)[1]
            return head + "[[collect.conflict_kinds]]" + tail
        msg = self._load_mutated(mutate)
        self.assertIn("profile", msg)


class TestGatesPassSemantics(ProfileBase):
    """⑦ gates_pass 双值各验一例（green 两趟全绿／same_as_first 红集一致）。"""

    def _fake_cmd(self, payload, rc=0):
        script = ("import sys\n"
                   "sys.stdout.write(%r)\n"
                   "sys.exit(%d)\n" % (payload, rc))
        return [sys.executable, "-c", script]

    def test_07a_green_pass_requires_all_runs_green(self):
        with tempfile.TemporaryDirectory() as td:
            wt = Path(td)
            ok = TB.check_gates_twice(self.policy, wt, [], "夹具", None,
                                      profile={"gates_cmd": self._fake_cmd(
                                          '{"detail": {"failed": []}}'), "gates_pass": "green"})
            self.assertTrue(ok["ok"], ok["detail"])
            red = TB.check_gates_twice(self.policy, wt, [], "夹具", None,
                                       profile={"gates_cmd": self._fake_cmd("", rc=1),
                                                "gates_pass": "green"})
            self.assertFalse(red["ok"])

    def test_07b_same_as_first_pass_compares_red_sets(self):
        with tempfile.TemporaryDirectory() as td:
            wt = Path(td)
            cmd = self._fake_cmd('{"detail": {"failed": ["chat"]}}')
            same = TB.check_gates_twice(self.policy, wt, ["chat"], "夹具", None,
                                        profile={"gates_cmd": cmd, "gates_pass": "same_as_first"})
            self.assertTrue(same["ok"], same["detail"])
            worse = TB.check_gates_twice(self.policy, wt, [], "夹具", None,
                                         profile={"gates_cmd": cmd, "gates_pass": "same_as_first"})
            self.assertFalse(worse["ok"])
            self.assertIn("chat", worse["detail"])


class TestSupplementProfileWiring(ProfileBase):
    """⑨⑩ 补笔接线面（跨仓补笔真跑 profile 命令＋sihankor 补笔声明逐字等价旧链）。

    先红后绿：修前 ⑨ 红（collect 路没有「profile 缺声明即拒收」的执法面，
    补笔失败报告不带退出码／命令——空 stderr 报成空消息）；⑩ 是回归钉（前批已绿）。
    """

    def test_09_cross_repo_supplement_runs_profile_cmd(self):
        """⑨ 跨仓补笔真跑 profile.supplement_cmd（标记文件断言＋失败报告自带退出码/命令/stderr）。"""
        with tempfile.TemporaryDirectory() as td:
            wt = Path(td)
            marker = wt / "profile-ran.marker"
            fake = {
                "supplement_cmd": [[sys.executable, "-c",
                                    "open(%r, 'w').write('ran')" % str(marker)]],
                "supplement_restore_paths": [],
                "supplement_restore_after": 0,
            }
            # 旧链（profile 缺省）在夹具仓必红、且不产标记——证两路可分辨
            legacy = TB.check_supplement(self.policy, wt,
                                         ["python3", "py/guide.py", "--agents"],
                                         ["python3", "runtime/bin/sih", "handbook", "--check"])
            self.assertFalse(legacy["ok"], "旧链在夹具仓应当红（无 py/guide.py）")
            self.assertFalse(marker.exists(), "旧链不该产出 profile 标记")

            # collect 路（require_profile）：跑的是 profile 声明的命令，标记文件在场
            res = TB.check_supplement(self.policy, wt, None, None,
                                      profile=fake, require_profile=True)
            self.assertTrue(res["ok"], res["detail"])
            self.assertTrue(marker.is_file(), "profile 补笔命令没跑（标记文件不在场）")
            self.assertEqual(marker.read_text(encoding="utf-8"), "ran")

            # 缺 profile 声明＋collect 路＝拒收（fail-closed，不回落硬编码旧链）
            no_prof = TB.check_supplement(self.policy, wt, None, None, require_profile=True)
            self.assertFalse(no_prof["ok"], "缺 profile 声明却判绿——回落硬编码了")
            self.assertIn("拒收", no_prof["detail"])

            # 失败报告须自带退出码与命令（空 stderr 不许报成空消息）
            silent = {"supplement_cmd": [[sys.executable, "-c", "raise SystemExit(3)"]],
                      "supplement_restore_paths": [], "supplement_restore_after": 0}
            bad = TB.check_supplement(self.policy, wt, None, None,
                                      profile=silent, require_profile=True)
            self.assertFalse(bad["ok"])
            self.assertIn("退出码", bad["detail"])
            self.assertIn("命令", bad["detail"])

            # 子进程 stderr 须进报告（不截成空）
            noisy = {"supplement_cmd": [[sys.executable, "-c",
                                         "import sys; sys.stderr.write('E2E-STDERR-MARK'); raise SystemExit(4)"]],
                     "supplement_restore_paths": [], "supplement_restore_after": 0}
            bad2 = TB.check_supplement(self.policy, wt, None, None,
                                       profile=noisy, require_profile=True)
            self.assertFalse(bad2["ok"])
            self.assertIn("E2E-STDERR-MARK", bad2["detail"])

    def test_10_sihankor_supplement_decl_equals_legacy_chain(self):
        """⑩ sihankor profile 补笔声明＝旧链逐字等价（回归钉——重构不改行为）。"""
        prof = self.policy["collect"]["profile"]["sihankor"]
        sup = next(c for c in self.policy["close_checks"]
                   if c.get("kind") == "supplement_check")
        legacy = [list(sup["agents_cmd"]),
                  ["git", "diff", "--exit-code", "--", "AGENTS.md"],
                  list(sup["handbook_cmd"])]
        self.assertEqual(prof["supplement_cmd"], legacy,
                         "sihankor profile 的补笔声明与旧链不逐字等价——行为会变")
        self.assertEqual(prof["supplement_cmd"], OLD_SUPPLEMENT_CMD)


class TestRepoGenericChecks(ProfileBase):
    """⑧ commit_prefix 与 main_clean_check 仓通用不变（夹具回归）。"""

    def test_08a_commit_prefix_check_is_repo_generic(self):
        params = list(inspect.signature(TB.check_commit_prefix).parameters)
        self.assertNotIn("profile", params)
        params2 = list(inspect.signature(TB.main_clean_check).parameters)
        self.assertNotIn("profile", params2)

    def test_08b_commit_prefix_red_on_bad_prefix_in_fixture_repo(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self.assertEqual(subprocess.run(["git", "init", "-q"], cwd=repo).returncode, 0)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
            (repo / "a.txt").write_text("x\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "wip: 随手一改"], cwd=repo, check=True)
            res = TB.check_commit_prefix(self.policy, repo)
            self.assertFalse(res["ok"])
            self.assertIn("前缀", res["detail"])

    def test_08c_main_clean_check_flags_dirty_fixture_repo(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
            (repo / "a.txt").write_text("x\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "feat: 初始化一版"], cwd=repo, check=True)
            ok, dirty, reason = TB.main_clean_check(repo, self.policy)
            self.assertTrue(ok, reason)
            (repo / "b.txt").write_text("y\n", encoding="utf-8")
            ok2, dirty2, reason2 = TB.main_clean_check(repo, self.policy)
            self.assertFalse(ok2)
            self.assertIn("b.txt", " ".join(dirty2))


if __name__ == "__main__":
    unittest.main()
