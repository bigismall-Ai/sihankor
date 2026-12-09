"""决策声明金标：**第一实现 × 独立第二实现**的对表（跨设备只经总台，零 import）。

H-01（收编第一批）：金标解码器收编成独立设备 ``decision-claim-golden-decode``
（它是「独立第二实现」——只用标准库、不 import 治理件、不算摘要）。于是本条对表
不能靠 import 拿对面的结果（设备之间零 import）：改**经总台**起那台设备取它的
机器可读读数（JSON 报告里的 ``decision_claims`` 段），再与本设备自己的解码逐字对表。

对表口径（与搬走前同）：同一批决策声明用例（4 个）——独立实现解出的
``claim`` 字典、结论字节、canonical 字节，与本实现解出的逐字相同。
"""
from __future__ import annotations
import base64
import json
import unittest
from pathlib import Path
import desk_wake as _wake
import desk_gateway as _desk
from governance_replica.claims import DecisionClaimContract, decode_decision_claim
REPO = _wake.project_dir(Path(__file__))
#: 治理包目录（决策声明 schema/golden 所在）——按键取。
CLAIMS_ROOT = _wake.path('governance_replica_src') / 'governance_replica'
ARTIFACTS = REPO.parent / 'experiments' / 'rigs' / 'redesign-2026-12-05' / 'contract-rounds' / 'artifacts' / 'v0.4-candidate-r6'

class DecisionClaimGoldenParityTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        cls.first_contract = DecisionClaimContract.load()
        cls.report = cls._decode_via_desk()

    @staticmethod
    def _decode_via_desk() -> dict:
        """经**总台**起「金标解码器」设备，取它的机器可读读数。"""
        res = _desk.spawn({
            'tool': 'decision-claim-golden-decode',
            'argv': ['--claims-root', str(CLAIMS_ROOT), '--artifacts', str(ARTIFACTS)],
            'timeout': 900,
        })
        streams = res.get('streams') or {}
        out = (streams.get('stdout') or '').strip()
        err = (streams.get('stderr') or '').strip()
        if res.get('status') != 'ok' or int(res.get('device_exit_code') or 0) != 0:
            raise AssertionError(f'总台起解码器不成：{res.get("reason") or res.get("status")}｜{err}')
        return json.loads(out.splitlines()[-1])

    def test_independent_decoder_matches_first_implementation(self) -> None:
        cases = self.report.get('decision_claims') or []
        self.assertEqual(len(cases), 4)
        for payload in cases:
            with self.subTest(case=payload['name']):
                canonical = base64.b64decode(payload['canonical_base64'])
                first = decode_decision_claim(canonical, self.first_contract)
                self.assertEqual(payload['claim'], first.to_dict())
                self.assertEqual(payload['claim']['conclusion'], first.to_dict()['conclusion'])
                self.assertEqual(canonical, first.to_bytes())
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
