"""批 12 附：工具名容错（`前缀:工具` → 工具）。

动机是实测：F10 有一单模型把工具写成 `preflight:dump`（学上下文小节 id 的 `test:…`
形状），整单按 AGT-02 判死，白丢一个样本。规则收紧——只有**后缀恰好等于册内工具名**
时才归一，并记 `tool.alias` 留痕；别的一律拒。
"""
import unittest
from sihruntime.gateway import Gateway, Reject

class _Ledger:

    def __init__(self):
        self.events = []

    def append(self, type_, payload):
        self.events.append({'type': type_, 'payload': payload})

def _gw():
    gw = Gateway.__new__(Gateway)
    gw.ledger = _Ledger()
    return gw

class ToolAliasTest(unittest.TestCase):

    def test_prefixed_name_normalizes_and_is_logged(self):
        gw = _gw()
        self.assertEqual(gw._plate('preflight:dump'), 'dump')
        self.assertEqual(gw._plate('preflight/read_file'), 'read_file')
        self.assertEqual([e['type'] for e in gw.ledger.events], ['tool.alias', 'tool.alias'])
        self.assertEqual(gw.ledger.events[0]['payload']['used'], 'dump')

    def test_unknown_still_rejected(self):
        gw = _gw()
        with self.assertRaises(Reject) as ctx:
            gw._plate('preflight:not_a_tool')
        self.assertEqual(ctx.exception.rule, 'AGT-02')
        self.assertEqual(gw.ledger.events, [])

    def test_plain_name_untouched(self):
        gw = _gw()
        self.assertEqual(gw._plate('dump'), 'dump')
        self.assertEqual(gw.ledger.events, [])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_ctx_batch12_tool_alias.py', 'env': {}, 'ledger': 'sandbox'}
