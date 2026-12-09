import desk_wake as _wake
import sys
import unittest
from pathlib import Path
from sihruntime.devices import DeviceError, shell

class TestShellJail(unittest.TestCase):
    """shell 牢笼（转正批 87）：模型面越界拒两态＋验收面豁免＋界内放行。"""

    def setUp(self):
        self.root = _wake.project_dir()

    def test_parent_escape_rejected(self):
        with self.assertRaises(DeviceError):
            shell(self.root, 'cat ../ledger.ndjson')

    def test_abs_outside_rejected(self):
        with self.assertRaises(DeviceError):
            shell(self.root, 'cat /Users/somebody/elsewhere/secret.txt')

    def test_in_repo_passes(self):
        r = shell(self.root, 'ls')
        self.assertEqual(r['exit_code'], 0)

    def test_accept_face_exempt(self):
        try:
            shell(self.root, 'cat ../不存在的文件.xyz', inherit_env=True)
        except DeviceError as e:
            self.assertNotIn('越界', str(e))
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/sihruntime/tests/contracts/test_shell_jail.py', 'env': {}, 'ledger': 'sandbox'}
