import sys
import unittest
from pathlib import Path

# 落点 runtime/tests/test_shell_jail.py：parents[2]=仓库根，parents[1]=runtime。
# 模板原样入 parents[2]（仓库根），另补 parents[1]（runtime）——sihruntime 住
# runtime/ 下，两条都入路才能从任意 cwd 起跑。
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sihruntime.devices import DeviceError, shell


class TestShellJail(unittest.TestCase):
    """shell 牢笼（转正批 87）：模型面越界拒两态＋验收面豁免＋界内放行。"""

    def setUp(self):
        self.root = Path(__file__).resolve().parents[2]

    def test_parent_escape_rejected(self):
        with self.assertRaises(DeviceError):
            shell(self.root, "cat ../ledger.ndjson")

    def test_abs_outside_rejected(self):
        with self.assertRaises(DeviceError):
            shell(self.root, "cat /Users/somebody/elsewhere/secret.txt")

    def test_in_repo_passes(self):
        r = shell(self.root, "ls")
        self.assertEqual(r["exit_code"], 0)

    def test_accept_face_exempt(self):
        # 验收面（inherit_env=True）不受牢笼限——不管命令成败，只许没有越界 DeviceError。
        try:
            shell(self.root, "cat ../不存在的文件.xyz", inherit_env=True)
        except DeviceError as e:
            self.assertNotIn("越界", str(e))


if __name__ == "__main__":
    unittest.main()
