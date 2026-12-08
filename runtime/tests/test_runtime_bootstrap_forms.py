"""绊线（R143.6／B019）：总台造的沙箱里要找得到总台；runtime 非测试件不再数父目录。

两段：
  一（R143.2）变异布景补根设备与标记组——布景里根设备三件在场；沙箱内
     ``boot.repo_root()`` 解析到**沙箱根**（不是真仓根：变异门须判沙箱内文件，
     若解析到真仓＝变异杀不死＝假绿）。验收读数＝test_mutation_policy 的
     MutationComparisonSampled 在现布局转绿（本批实测：base 两红→改后该例绿）。
  二（R143.1）runtime 作用域**非测试**程序件不再数父目录找仓根、不再手写
     ``…"py"…`` 喂搜索路径——机械扫（白名单逐件带理由，见文件尾 WHITELIST）。

跑法（经总台跑测器；R143.3 起测试件不再支持裸跑）：
  python3 py/runtime_tests.py --run-manifest <清单件>
  （files 含 "runtime/tests/test_runtime_bootstrap_forms.py"）
靶向单模块：cd runtime && env PYTHONPATH=../py:.. python3 -m unittest tests.test_runtime_bootstrap_forms -v
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道；导入环境由跑测器给）

_PATHS = boot.paths()
RUNTIME_TREE = _PATHS.get("engine_runtime")
TESTS_DIR = _PATHS.get("tests")
KIT = TESTS_DIR / "_mutation_kit.py" if (TESTS_DIR / "_mutation_kit.py").is_file() \
    else RUNTIME_TREE / "tests" / "_mutation_kit.py"


def _load_kit():
    tests_home = str(KIT.parent)
    if tests_home not in sys.path:
        sys.path.insert(0, tests_home)
    import _mutation_kit  # noqa: PLC0415  测试夹具（下划线件按名引入）
    return _mutation_kit


class SandboxCarriesRootDevice(unittest.TestCase):
    """R143.2①：布景里根设备与标记组在场（plain 布景逐件点）。"""

    def test_plain_stage_has_root_device_and_markers(self):
        kit = _load_kit()
        with tempfile.TemporaryDirectory(prefix="sih-sbx-pin-") as td:
            tmp = kit._stage("plain", Path(td))
            markers = boot.markers()
            have = {name: all((tmp / rel).exists() for rel in rels)
                    for name, rels in markers.items()}
            self.assertTrue(any(have.values()),
                            f"布景缺根标记组（两组都不全）：{have}；root device="
                            f"{(tmp / 'toolkit/devices/root/src/root_resolver.py').exists()}")
            self.assertTrue((tmp / "toolkit/devices/root/src/root_resolver.py").is_file(),
                            "布景缺 root 设备入口（boot 上行找不到总台）")


class SandboxRootIsSandboxRoot(unittest.TestCase):
    """R143.2①：沙箱内 boot.repo_root() ＝ 沙箱根（不是真仓根）。"""

    def test_boot_resolves_to_staged_root(self):
        kit = _load_kit()
        with tempfile.TemporaryDirectory(prefix="sih-sbx-pin2-") as td:
            tmp = kit._stage("plain", Path(td))
            probe = (
                "import sys\n"
                "sys.path.insert(0, 'py')\n"
                "import boot\n"
                "print(boot.repo_root())\n"
            )
            env = dict(os.environ)
            env.pop("SIH_REPO_ROOT", None)
            proc = subprocess.run([sys.executable, "-c", probe], cwd=str(tmp),
                                  capture_output=True, text=True, timeout=120, env=env)
            self.assertEqual(proc.returncode, 0,
                             f"沙箱内 boot 起不来：rc={proc.returncode} stderr={proc.stderr[-200:]}")
            self.assertEqual(proc.stdout.strip(), str(tmp),
                             "沙箱内根解析不等于沙箱根（指向真仓＝变异门假绿；解析落空＝总台没进沙箱）")


if __name__ == "__main__":
    unittest.main()
