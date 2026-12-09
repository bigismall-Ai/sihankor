"""常驻绊线：docs/HANDBOOK.md 必须是 `sih handbook` 的现算投影。

文档过期（有人手改、或输入件变了没重算）→ 本条红。修法只有一条：
跑 `sih handbook` 重算，不手改文档。
"""
from __future__ import annotations
import desk_wake as _wake
import sys
import unittest
from pathlib import Path
from sihruntime import handbook
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')

class HandbookFreshnessTest(unittest.TestCase):

    def test_docs_handbook_is_current_projection(self):
        out = REPO / handbook.DEFAULT_OUT
        self.assertTrue(out.is_file(), f'缺生成物：{handbook.DEFAULT_OUT}')
        self.assertEqual(out.read_text(encoding='utf-8'), handbook.render(REPO))
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/sihruntime/tests/contracts/test_handbook_freshness.py', 'env': {}, 'ledger': 'sandbox'}
