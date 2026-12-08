"""guide --check 的册盘对表判据自测：三种情形钉死（不在盘／在盘无守卫／在盘有守卫）。

判据住 py/guide.py 的 ``registry_disk_problems``（自报门「册盘对表」那条）：
  1. 登记的 path 在盘上不存在 → 红「注册表指空：在册却不在盘」；
  2. 登记的 path 在盘上存在但没有 ``__main__``／``__name__`` 守卫 → 红「注册表指空：… 丢了 __main__ 守卫」；
  3. 登记的 path 在盘上存在且带守卫（设备面 ``toolkit/devices/*/src/`` 的行属于这一类）→ 不红。

跑法（导入环境由命令给）：
    env PYTHONPATH=py python3 -m unittest discover -s runtime/tests -p test_guide_registry_disk.py -v
"""
from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
import guide  # noqa: E402  自报门（册盘对表判据的宿主件）

#: 沙箱布局**从键表派生**（不手拼仓内位置串）：设备面现位与目标位都取自键表行。
PATHS = boot.paths(REPO)
_KEY_ROWS = {str(r["id"]): r for r in
             tomllib.loads(PATHS.registry_path.read_text(encoding="utf-8"))["paths"]}
PY_REL = PATHS.rel("toolkit_devices")                        # 设备面现位（键表 current）
DEV_REL = str(_KEY_ROWS["toolkit_devices"]["target"])        # 设备面目标位（键表 target）

GUARDED = '"""件头注释。"""\n\nif __name__ == "__main__":\n    print("x")\n'
UNGUARDED = '"""件头注释。"""\n\nprint("x")\n'


class RegistryDiskProblemsTest(unittest.TestCase):
    """三种情形各一例（不弱化检查器：三种情形都钉住）。"""

    def _row(self, path: str) -> dict:
        return {"name": "probe", "path": path, "usage": "u", "in_gates": False,
                "note": "", "scope": "repo"}

    def _sandbox(self, root: Path, *parts: str) -> Path:
        """沙箱里的件位：键表派生的相对串拼根（不写仓内位置字面量）。"""
        return root.joinpath(*parts)

    def test_missing_file_is_red(self):
        """情形一：在册却不在盘 → 红。"""
        problems = guide.registry_disk_problems(
            [self._row(f"{PY_REL}/definitely_absent_cli.py")])
        self.assertTrue(any("注册表指空" in p and "在册却不在盘" in p for p in problems),
                        problems)

    def test_on_disk_without_main_guard_is_red(self):
        """情形二：在盘但丢了 __main__ 守卫 → 仍红。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._sandbox(root, *PY_REL.split("/")).mkdir()
            self._sandbox(root, *PY_REL.split("/"), "unguarded_cli.py").write_text(
                UNGUARDED, encoding="utf-8")
            original_root = guide.ROOT
            original_target = guide.declared_target
            guide.ROOT = root
            guide.declared_target = lambda rel: root.joinpath(*rel.split("/"))
            try:
                problems = guide.registry_disk_problems(
                    [self._row(f"{PY_REL}/unguarded_cli.py")])
            finally:
                guide.ROOT = original_root
                guide.declared_target = original_target
        self.assertTrue(any("注册表指空" in p and "__main__" in p for p in problems), problems)

    def test_on_disk_with_main_guard_is_not_red(self):
        """情形三：在盘且带守卫（设备面行属此类）→ 不红。"""
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._sandbox(root, *PY_REL.split("/")).mkdir()
            self._sandbox(root, *DEV_REL.split("/"), "probe", "src").mkdir(parents=True)
            self._sandbox(root, *DEV_REL.split("/"), "probe", "src",
                          "probe_cli.py").write_text(GUARDED, encoding="utf-8")
            original_root = guide.ROOT
            original_target = guide.declared_target
            guide.ROOT = root
            guide.declared_target = lambda rel: root.joinpath(*rel.split("/"))
            try:
                problems = guide.registry_disk_problems(
                    [self._row(f"{DEV_REL}/probe/src/probe_cli.py")])
            finally:
                guide.ROOT = original_root
                guide.declared_target = original_target
        self.assertEqual([p for p in problems if "注册表指空" in p], [], problems)


if __name__ == "__main__":
    unittest.main()
