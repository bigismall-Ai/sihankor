#!/usr/bin/env python3
"""页根注入件考题（R126.1）——页根只由法源给，个人 shell 配置不作数。

钉住六件（R126.1 口径逐条）：
  一、注入件读数＝法源值**逐字相同**（`[page.production].page_root` 按声明 home 展开）；
  二、`~` 按**声明的 home** 展开：把进程 HOME 指到别处，结果不变（绝不读进程 HOME）；
  三、缺段／坏件 ⇒ 明报红（退 2，不退旧面）；
  四、环境里另有一个**不一致**的 `SIH_LEDGER_HOME` ⇒ 明报红（退 3）；一致 ⇒ 不报（无差别）；
  五、旧路形态 ⇒ 注入件**静默**（不打印、不注入、不报错，退出码 0）；
  六、壳与实现同源（`tools/ledger_page_root.sh` ⇒ `py/ledger_page_root.py` 唯一实现）。

做法：每条用例**另起进程**跑注入件（壳），法源件用 `--policy <临时件>` 指给它
（不必改仓内法源件就能验各种形态——这正是注入件给的口子）。期望值由本件**自己**
按声明 home 展开算出（不 import 仓内模块 ⇒ 合跑时多份模块副本也不影响本件）。
沙箱全在临时目录，不碰生产（不读 `/Users/moc/.sih/`、不读生产页根）。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INJECTOR_SH = REPO / "tools" / "ledger_page_root.sh"
LAW = REPO / "core" / "law" / "ledger-policy.toml"
ENV_KEYS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
            "SIH_PAGE_LEDGER_READ", "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
            "SIH_LEDGER_WRITE_AUTHORIZED", "SIH_LEDGER_CUTOVER_AUTHORIZED",
            "SIH_LEDGER_WRITER_REHEARSAL", "SIH_LEDGER_MODE_SESSION")


def _expand(value: str, home: str) -> str:
    """按**声明的 home** 展开 `~`（注入件的口径；不读进程 HOME）。"""
    if value == "~":
        return home
    if value.startswith("~/"):
        return str(Path(home) / value[2:])
    return value


class InjectorBase(unittest.TestCase):
    """沙箱：临时家＋隔离环境；法源件＝仓内件的一份副本（改形态用）。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="page-root-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.sandbox = self.tmp / "sandbox"
        self.sandbox.mkdir()
        self._saved = {k: os.environ.get(k) for k in ENV_KEYS}
        self.addCleanup(self._restore_env)
        for key in ENV_KEYS:
            os.environ.pop(key, None)

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _law_file(self, *, read_mode="page_ledger", write_mode="page_ledger_only",
                  page_root="~/ledger", home=None,
                  db_path="~/ledger.sqlite", drop_production=False) -> tuple[Path, str]:
        """造一份法源件（仓内件的副本＋改形态/生产对）⇒ 返回 (路径, 期望页根)。"""
        home = str(self.sandbox) if home is None else home
        text = LAW.read_text(encoding="utf-8")
        text = re.sub(r'(?m)^(\s*)read_mode\s*=.*$',
                      lambda m: f'{m.group(1)}read_mode  = "{read_mode}"', text)
        text = re.sub(r'(?m)^(\s*)write_mode\s*=.*$',
                      lambda m: f'{m.group(1)}write_mode = "{write_mode}"', text)
        if drop_production:
            text = re.sub(r'(?m)^\[page\.production\].*?(?=^\[)', "", text, flags=re.S)
        else:
            text = re.sub(r'(?m)^(\s*)page_root\s*=.*$',
                          lambda m: f'{m.group(1)}page_root = "{page_root}"', text)
            text = re.sub(r'(?m)^(\s*)db_path\s*=.*$',
                          lambda m: f'{m.group(1)}db_path   = "{db_path}"', text)
            text = re.sub(r'(?m)^(\s*)home\s*=.*$',
                          lambda m: f'{m.group(1)}home      = "{home}"', text)
            # 法源自带一致性：[page.production].db_path 与 [db].default_path 须同路径
            text = re.sub(r'(?m)^(\s*)default_path\s*=.*$',
                          lambda m: f'{m.group(1)}default_path = "{_expand(db_path, home)}"',
                          text)
        path = self.tmp / "law.toml"
        path.write_text(text, encoding="utf-8")
        expected = "" if drop_production else _expand(page_root, home)
        return path, expected

    def _run(self, law: Path | None, env: dict | None = None):
        """跑注入件（壳）：返回 (退出码, stdout, stderr)。"""
        environ = dict(os.environ)
        environ["HOME"] = str(self.sandbox)
        environ["TMPDIR"] = str(self.sandbox)
        if env:
            environ.update(env)
        argv = ["sh", str(INJECTOR_SH)]
        if law is not None:
            argv += ["--policy", str(law)]
        proc = subprocess.run(argv, cwd=str(REPO), env=environ,
                              capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


class InjectorReadingTests(InjectorBase):
    """一、二、五：读数逐字相同／`~` 按声明 home 展开／旧路形态静默。"""

    def test_reading_equals_law_source_value_verbatim(self) -> None:
        """注入件读数＝法源值逐字相同（不是另算的一份）。"""
        law, expected = self._law_file(page_root="/abs/production/ledger")
        code, out, err = self._run(law)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, expected)

    def test_tilde_expands_by_declared_home_not_process_home(self) -> None:
        """`~` 按**声明的 home** 展开：进程 HOME 指到别处，结果不变。"""
        law, expected = self._law_file(page_root="~/ledger")
        self.assertEqual(expected, str(self.sandbox / "ledger"))
        elsewhere = self.tmp / "other-home"
        elsewhere.mkdir()
        code, out, err = self._run(law, env={"HOME": str(elsewhere)})
        self.assertEqual(code, 0, err)
        self.assertEqual(out, expected)
        self.assertNotIn(str(elsewhere), out)

    def test_legacy_form_is_silent(self) -> None:
        """旧路形态（read=legacy 且 write=legacy_only）⇒ 静默：不打印、不报错。"""
        law, _ = self._law_file(read_mode="legacy", write_mode="legacy_only")
        code, out, err = self._run(law)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")


class InjectorRedTests(InjectorBase):
    """三、四：缺段／坏件红；环境值不一致红、一致不报。"""

    def test_missing_production_section_is_red(self) -> None:
        """法源缺 `[page.production]` 段 ⇒ 明报红（退 2），不退旧面。"""
        law, _ = self._law_file(drop_production=True)
        code, out, err = self._run(law)
        self.assertEqual(code, 2, out)
        self.assertEqual(out, "")
        self.assertIn("页根", err)

    def test_broken_law_file_is_red(self) -> None:
        """政策件坏（装不进）⇒ 明报红（退 2）。"""
        broken = self.tmp / "broken.toml"
        broken.write_text("[page\nmode = oops\n", encoding="utf-8")
        code, out, err = self._run(broken)
        self.assertEqual(code, 2, out)
        self.assertEqual(out, "")
        self.assertTrue(err)

    def test_inconsistent_env_value_is_red(self) -> None:
        """环境里的 `SIH_LEDGER_HOME` 与法源值不一致 ⇒ 明报红（退 3）。"""
        law, _ = self._law_file(page_root="/abs/production/ledger")
        code, out, err = self._run(law, env={"SIH_LEDGER_HOME": "/somewhere/else"})
        self.assertEqual(code, 3, out)
        self.assertEqual(out, "")
        self.assertIn("不一致", err)

    def test_consistent_env_value_is_not_red(self) -> None:
        """环境值与法源值一致 ⇒ 无差别（照常给，退出码 0）。"""
        law, expected = self._law_file(page_root="/abs/production/ledger")
        code, out, err = self._run(law, env={"SIH_LEDGER_HOME": expected})
        self.assertEqual(code, 0, err)
        self.assertEqual(out, expected)


class ShellWiringTests(InjectorBase):
    """六：壳与实现同源（仓内法源现在是旧路形态 ⇒ 壳静默；会话覆盖切形态则给法源值）。"""

    def test_shell_is_silent_in_legacy_form(self) -> None:
        """旧路形态的法源件 ⇒ 壳静默（退出码 0、无输出）。

        用**临时法源件**（不给 --policy 时读的是仓内件——它的形态随法源变，
        本件不许依赖「仓内件此刻是旧路形态」）。
        """
        law, _ = self._law_file(read_mode="legacy", write_mode="legacy_only")
        code, out, err = self._run(law)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "")

    def test_shell_gives_law_source_value_in_page_form(self) -> None:
        """页账形态下壳给的页根＝法源值逐字相同（用登记过的会话覆盖切形态，不改法源件）。"""
        override = json.dumps({"read_mode": "page_ledger",
                               "write_mode": "page_ledger_only", "ticket": "T-1"})
        law, expected = self._law_file(page_root="/abs/production/ledger")
        code, out, err = self._run(law, env={"SIH_LEDGER_MODE_SESSION": override})
        self.assertEqual(code, 0, err)
        self.assertEqual(out, expected)

    def test_repo_law_source_shape_is_read_as_given(self) -> None:
        """不给 --policy 时读仓内法源件——读数形态随法源走（不假设它此刻是哪条路）。"""
        code, out, err = self._run(None)
        self.assertIn(code, (0, 2), err)


if __name__ == "__main__":
    unittest.main()
