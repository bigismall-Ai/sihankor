"""泄漏筛考题（OPT-N3）——考题件字面量 × 实现件 diff 新增行（report-only 先行）。

法源：core/law/taskbook-policy.toml 的 [close.leak_screen] ＋ [[close_checks]] 的 leak_screen 项。
被考面：py/taskbook.py 的 check_leak_screen／_leak_literals／_diff_added_lines＋装载闸（report_only）。
夹具：全合成（临时 git 仓：master 基线＋law/leak 分支），不碰仓内盘、不改任何考题。
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
import taskbook  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"

MAGIC16 = "Zq7-kL2-mN9-vX4"      # 16 字符魔法串（考题里的答案）
MAGIC_NUM = 8675309123           # 数值魔数（10 位）


def _git(repo: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True, check=True)
    return p.stdout.strip()


def _fp(kind: str, value: str) -> str:
    return hashlib.sha256((("s:" if kind == "str" else "n:") + value).encode("utf-8")).hexdigest()[:12]


class LeakBase(unittest.TestCase):
    """合成仓：master 基线＋law/leak 分支（考题件与实现件分开落盘）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="sih-leak-")
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "master")
        _git(self.repo, "config", "user.email", "leak@test.local")
        _git(self.repo, "config", "user.name", "leak")
        (self.repo / "README.md").write_text("base\n", encoding="utf-8")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "--no-verify", "-m", "base")
        _git(self.repo, "checkout", "-q", "-b", "law/leak")
        self.policy = taskbook.load_policy(POLICY_PATH)

    def _write(self, rel: str, content: str) -> None:
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    def _commit(self) -> None:
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "--no-verify", "-m", "feat: 泄漏筛夹具批")

    def _screen(self) -> dict:
        """考题件清单照 close 面现取（commits 项的产物），再跑泄漏筛。"""
        commits = taskbook.check_commits(self.policy, self.repo, "master")
        self.assertTrue(commits["ok"], commits["detail"])
        exam_files = commits["exam_files"]
        self.assertTrue(exam_files, "夹具自检：考题件清单没取到")
        return taskbook.check_leak_screen(self.policy, self.repo, "master", exam_files)


class LeakPositiveTest(LeakBase):
    """考题①：泄漏正例——命中四元组进 detail，指纹与位置对。"""

    def test_01_leak_hit_reports_quadruple(self):
        self._write("runtime/tests/test_probe.py",
                    'MAGIC = "%s"\n\n\ndef test_probe():\n    assert MAGIC == "%s"\n'
                    % (MAGIC16, MAGIC16))
        self._write("src/impl_mod.py",
                    'TOKEN = "%s"\n\n\ndef build():\n    return TOKEN\n' % MAGIC16)
        self._commit()

        res = self._screen()
        self.assertTrue(res["ok"], res["detail"])
        self.assertEqual(len(res["hits"]), 1, res["detail"])
        hit = res["hits"][0]
        self.assertEqual(hit["exam"], "runtime/tests/test_probe.py")
        self.assertEqual(hit["impl"], "src/impl_mod.py")
        self.assertEqual(hit["exam_line"], 1)
        self.assertEqual(hit["impl_line"], 1)
        want = _fp("str", MAGIC16)
        self.assertEqual(hit["fingerprint"], want)
        # 四元组进 detail：考题件:行｜指纹｜实现件:行｜上下文
        self.assertIn("runtime/tests/test_probe.py:1", res["detail"])
        self.assertIn(want, res["detail"])
        self.assertIn("src/impl_mod.py:1", res["detail"])
        # 卫生：字面量值不进报告原文（只进指纹）——照 guard-secrets 的绊线口径
        self.assertNotIn(MAGIC16, res["detail"])
        self.assertNotIn(MAGIC16, hit["context"])


class LeakCleanTest(LeakBase):
    """考题②：干净反例——实现件与考题件无共享长字面量 → 零命中。"""

    def test_02_clean_diff_zero_hits(self):
        self._write("runtime/tests/test_clean.py",
                    'NEEDLE = "Qw3-rT8-zP1-kM5"\n\n\ndef test_clean():\n    assert NEEDLE\n')
        self._write("src/impl_clean.py",
                    'OTHER = "Vb6-xH2-yJ9-nC4"\n\n\ndef build():\n    return OTHER\n')
        self._commit()

        res = self._screen()
        self.assertTrue(res["ok"], res["detail"])
        self.assertEqual(res["hits"], [], res["detail"])


class LeakWhitelistTest(LeakBase):
    """考题③：白名单路径命中不报；公共短串（<min_len）不报；白名单子串不报。"""

    def test_03_whitelist_path_not_reported(self):
        self._write("runtime/tests/test_wl.py",
                    'MAGIC = "%s"\n\n\ndef test_wl():\n    assert MAGIC\n' % MAGIC16)
        self._write("core/law/impl_law.py", 'TOKEN = "%s"\n' % MAGIC16)
        self._commit()

        res = self._screen()
        self.assertTrue(res["ok"], res["detail"])
        self.assertEqual(res["hits"], [], res["detail"])
        self.assertIn("白名单路径豁免", res["detail"])

    def test_03b_short_string_below_min_len_not_reported(self):
        self._write("runtime/tests/test_short.py",
                    'SHORT = "abc"\n\n\ndef test_short():\n    assert SHORT\n')
        self._write("src/impl_short.py", 'SHORT = "abc"\n')
        self._commit()

        res = self._screen()
        self.assertTrue(res["ok"], res["detail"])
        self.assertEqual(res["hits"], [], res["detail"])

    def test_03c_whitelist_substring_not_reported(self):
        self._write("runtime/tests/test_sub.py",
                    'LIT = "core/law/taskbook-policy.toml"\n\n\ndef test_sub():\n    assert LIT\n')
        self._write("src/impl_sub.py", 'L = "core/law/taskbook-policy.toml"\n')
        self._commit()

        res = self._screen()
        self.assertTrue(res["ok"], res["detail"])
        self.assertEqual(res["hits"], [], res["detail"])


class LeakNumericTest(LeakBase):
    """考题④：数值字面量——考题断言的魔数出现在实现件 → 命中。"""

    def test_04_numeric_literal_hit(self):
        self._write("runtime/tests/test_num.py",
                    'def test_num():\n    assert %d == %d\n' % (MAGIC_NUM, MAGIC_NUM))
        self._write("src/impl_num.py", 'N = %d\n' % MAGIC_NUM)
        self._commit()

        res = self._screen()
        self.assertTrue(res["ok"], res["detail"])
        self.assertEqual(len(res["hits"]), 1, res["detail"])
        hit = res["hits"][0]
        want = _fp("num", str(MAGIC_NUM))
        self.assertEqual(hit["fingerprint"], want)
        self.assertEqual(hit["exam_line"], 2)
        self.assertEqual(hit["impl_line"], 1)
        self.assertNotIn(str(MAGIC_NUM), res["detail"])


class LeakPolicyGateTest(unittest.TestCase):
    """考题⑤：report_only 装载闸——政策件把它改 false → 拒载；真政策件 report_only=true。"""

    def test_05_report_only_false_rejected_on_load(self):
        text = POLICY_PATH.read_text(encoding="utf-8")
        patched = text.replace("report_only = true", "report_only = false", 1)
        self.assertNotEqual(patched, text, "夹具自检：政策件的 report_only 行没找到")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "taskbook-policy.toml"
            p.write_text(patched, encoding="utf-8")
            with self.assertRaises(taskbook.PolicyError) as ctx:
                taskbook.load_policy(p)
        self.assertIn("report_only", str(ctx.exception))

    def test_05b_real_policy_is_report_only(self):
        policy = taskbook.load_policy(POLICY_PATH)
        self.assertIs(policy["close"]["leak_screen"]["report_only"], True)

    def test_06_leak_screen_ordered_before_exam_run(self):
        """时序：泄漏筛排在考题实跑之前（评估前筛——泄漏候选不得先挣分）。"""
        policy = taskbook.load_policy(POLICY_PATH)
        ids = [str(c.get("id")) for c in policy["close_checks"]]
        self.assertIn("leak_screen", ids)
        self.assertLess(ids.index("leak_screen"), ids.index("exam_run"), ids)


class LeakSkipTest(LeakBase):
    """受阻协议：非 .py 考题件（proofs/** 等）跳过并列明，不硬解析。"""

    def test_07_non_python_exam_skipped_and_listed(self):
        self._write("runtime/proofs/lemma.lean", "theorem foo : True := trivial\n")
        self._write("runtime/tests/test_lean.py", 'def test_x():\n    assert True\n')
        self._write("src/impl_x.py", "X = 1\n")
        self._commit()

        res = self._screen()
        self.assertTrue(res["ok"], res["detail"])
        self.assertTrue(any("runtime/proofs/lemma.lean" in s for s in res["skipped"]),
                        res["skipped"])


if __name__ == "__main__":
    unittest.main()
