#!/usr/bin/env python3
"""页根注入件考题（R126.1）——页根只由法源给，个人 shell 配置不作数。

钉住六件（R126.1 口径逐条）：
  一、注入件读数＝法源值**逐字相同**（`[page.production].page_root` 按声明 home 展开）；
  二、`~` 按**声明的 home** 展开：把进程 HOME 指到别处，结果不变（绝不读进程 HOME）；
  三、缺段／坏件 ⇒ 明报红（退 2，不退旧面）；
  四、环境里另有一个**不一致**的 `SIH_LEDGER_HOME` ⇒ 明报红（退 3）；一致 ⇒ 不报（无差别）；
  五、旧路形态 ⇒ 注入件**静默**（不打印、不注入、不报错，退出码 0）；
  六、壳与实现同源（`tools/ledger_page_root.sh` ⇒ `py/ledger_page_root.py` 唯一实现）。

做法：逻辑面在**进程内**跑 `py/ledger_page_root.py` 的 `main()`（法源文档经登记过的
装载缝 `set_mode_policy_loader` 注入——那是仓内唯一合法的注入面）；壳面另起进程跑
`tools/ledger_page_root.sh`，核它与实现同源（同一读数、同一退出码）。
沙箱全在临时目录，不碰生产（不读 `/Users/moc/.sih/`、不读生产页根）。
"""
from __future__ import annotations

import contextlib
import copy
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import ledger_page_root  # noqa: E402
from page_ledger import policy as page_policy  # noqa: E402
from page_ledger import pairing  # noqa: E402

INJECTOR_SH = REPO / "tools" / "ledger_page_root.sh"
ENV_KEYS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
            "SIH_PAGE_LEDGER_READ", "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
            "SIH_LEDGER_WRITE_AUTHORIZED", "SIH_LEDGER_CUTOVER_AUTHORIZED",
            "SIH_LEDGER_WRITER_REHEARSAL", page_policy.SESSION_MODE_ENV)


class InjectorBase(unittest.TestCase):
    """沙箱：临时家＋隔离环境；法源文档经 `set_mode_policy_loader` 注入（登记过的缝）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-root-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sandbox = self.tmp / "sandbox"
        self.sandbox.mkdir()
        self._saved = {k: os.environ.get(k) for k in ENV_KEYS}
        self.addCleanup(self._restore_env)
        for key in ENV_KEYS:
            os.environ.pop(key, None)
        self._loader_prev = None

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        if self._loader_prev is not None:
            page_policy.set_mode_policy_loader(self._loader_prev)
            self._loader_prev = None

    def _install_doc(self, doc: dict) -> None:
        self._loader_prev = page_policy.set_mode_policy_loader(lambda: doc)

    def _doc_with(self, *, read_mode="page_ledger", write_mode="page_ledger_only",
                  page_root="~/ledger", home="/declared/home",
                  db_path="~/ledger.sqlite") -> dict:
        doc = copy.deepcopy(page_policy.load_policy())
        doc["page"]["mode"] = {"read_mode": read_mode, "write_mode": write_mode,
                               "session_env": page_policy.SESSION_MODE_ENV}
        doc["page"]["production"] = {"home": home, "page_root": page_root,
                                      "db_path": db_path}
        return doc

    def _run(self) -> tuple[int, str, str]:
        """进程内跑注入件实现：返回 (退出码, stdout, stderr)。"""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ledger_page_root.main([])
        return code, out.getvalue().strip(), err.getvalue().strip()

    def _run_shell(self, env: dict | None = None):
        """壳面：另起进程跑 `tools/ledger_page_root.sh`。"""
        import subprocess
        environ = dict(os.environ)
        environ["HOME"] = str(self.sandbox)
        environ["TMPDIR"] = str(self.sandbox)
        if env:
            environ.update(env)
        proc = subprocess.run(["sh", str(INJECTOR_SH)], cwd=str(REPO),
                              env=environ, capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


class InjectorReadingTests(InjectorBase):
    """一、二、五：读数逐字相同／`~` 按声明 home 展开／旧路形态静默。"""

    def test_reading_equals_law_source_value_verbatim(self) -> None:
        """注入件读数＝法源值逐字相同（不是另算的一份）。"""
        doc = self._doc_with(page_root="/abs/production/ledger")
        self._install_doc(doc)
        expected = str(pairing.production_pair(doc)[0])
        code, out, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertEqual(out, expected)

    def test_tilde_expands_by_declared_home_not_process_home(self) -> None:
        """`~` 按**声明的 home** 展开：进程 HOME 指到别处，结果不变。"""
        doc = self._doc_with(page_root="~/ledger", home="/declared/home")
        self._install_doc(doc)
        expected = str(pairing.production_pair(doc)[0])
        self.assertTrue(expected.startswith("/declared/home"), expected)
        code, out, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertEqual(out, expected)
        self.assertNotIn(str(self.sandbox), out)

    def test_legacy_form_is_silent(self) -> None:
        """旧路形态（read=legacy 且 write=legacy_only）⇒ 静默：不打印、不报错。"""
        self._install_doc(self._doc_with(read_mode="legacy", write_mode="legacy_only"))
        code, out, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")


class InjectorRedTests(InjectorBase):
    """三、四：缺段／坏件红；环境值不一致红、一致不报。"""

    def test_missing_production_section_is_red(self) -> None:
        """法源缺 `[page.production]` 段 ⇒ 明报红（退 2），不退旧面。"""
        doc = self._doc_with()
        doc["page"].pop("production", None)
        self._install_doc(doc)
        code, out, err = self._run()
        self.assertEqual(code, 2, out)
        self.assertEqual(out, "")
        self.assertIn("页根", err)

    def test_broken_law_file_is_red(self) -> None:
        """政策件坏（装不进）⇒ 明报红（退 2）。"""
        broken = self.tmp / "broken-policy.toml"
        broken.write_text("[page\nmode = oops\n", encoding="utf-8")
        old_path = page_policy.POLICY_PATH
        page_policy.POLICY_PATH = broken
        self.addCleanup(setattr, page_policy, "POLICY_PATH", old_path)
        self._install_doc({})          # 装载缝空文档 → 真读盘上那件（坏的）
        page_policy.set_mode_policy_loader(None)
        code, out, err = self._run()
        self.assertEqual(code, 2, out)
        self.assertEqual(out, "")
        self.assertTrue(err)

    def test_inconsistent_env_value_is_red(self) -> None:
        """环境里的 `SIH_LEDGER_HOME` 与法源值不一致 ⇒ 明报红（退 3）。"""
        doc = self._doc_with(page_root="/abs/production/ledger")
        self._install_doc(doc)
        os.environ["SIH_LEDGER_HOME"] = "/somewhere/else"
        code, out, err = self._run()
        self.assertEqual(code, 3, out)
        self.assertEqual(out, "")
        self.assertIn("不一致", err)

    def test_consistent_env_value_is_not_red(self) -> None:
        """环境值与法源值一致 ⇒ 无差别（照常给，退出码 0）。"""
        doc = self._doc_with(page_root="/abs/production/ledger")
        self._install_doc(doc)
        os.environ["SIH_LEDGER_HOME"] = "/abs/production/ledger"
        code, out, err = self._run()
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "/abs/production/ledger")


class ShellWiringTests(InjectorBase):
    """六：壳与实现同源（壳读法＝实现读法，退出码一致）。"""

    def test_shell_is_silent_in_legacy_form(self) -> None:
        """仓内法源现在是旧路形态 ⇒ 壳静默（退出码 0、无输出）。"""
        code, out, err = self._run_shell()
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")

    def test_shell_gives_law_source_value_in_page_form(self) -> None:
        """页账形态下壳给的页根＝法源值逐字相同（用登记过的会话覆盖切形态，不改法源件）。"""
        import json as _json
        import subprocess
        override = _json.dumps({"read_mode": "page_ledger",
                                "write_mode": "page_ledger_only", "ticket": "T-1"})
        expected = str(pairing.production_pair(page_policy.load_policy())[0])
        environ = dict(os.environ)
        environ.update({"HOME": str(self.sandbox), "TMPDIR": str(self.sandbox),
                        page_policy.SESSION_MODE_ENV: override})
        proc = subprocess.run(["sh", str(INJECTOR_SH)], cwd=str(REPO), env=environ,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), expected)


if __name__ == "__main__":
    unittest.main()
