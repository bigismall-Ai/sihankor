"""法-码忠实性锚挂全量（fv 一期组四）：runtime/proofs/ 两件打样锚随
runtime 全量测试跑（收缩裁定：不建证书册——跑绿即可，无册可查）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）
"""
from __future__ import annotations
import desk_wake as _wake
import json
import unittest
from pathlib import Path
import desk_gateway as _desk
REPO = _wake.project_dir(Path(__file__))
PROOFS = _wake.path('runtime_proofs')
SPECS = [('accept-gate-faithful.py', 'accept-gate-faithful'), ('ledger-chain-faithful.py', 'ledger-chain-faithful')]

class ProofSamples(unittest.TestCase):
    """两件性质锚：自退出 0＋末行单行 JSON status=ok（照 py/prop_tests 形态）。"""

    def _run(self, script: str, tool: str) -> None:
        # 器件子进程一律经总台起（唤醒上下文由总台在子进程里现建——本件不自己拼环境）
        res = _desk.spawn({'file': str(PROOFS / script)})
        out = (res.get('streams') or {}).get('stdout', '') or ''
        err = (res.get('streams') or {}).get('stderr', '') or ''
        code = res.get('device_exit_code')
        self.assertEqual(code, 0, f'{script} 退出码 {code}\n{out[-1500:]}\n{err[-500:]}')
        last = out.strip().splitlines()[-1]
        row = json.loads(last)
        self.assertEqual(row.get('tool'), tool)
        self.assertEqual(row.get('status'), 'ok')
        self.assertEqual(row.get('failed'), 0)
        self.assertGreater(row.get('total', 0), 0)

    def test_accept_gate_faithful(self):
        self._run(*SPECS[0])

    def test_ledger_chain_faithful(self):
        self._run(*SPECS[1])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
