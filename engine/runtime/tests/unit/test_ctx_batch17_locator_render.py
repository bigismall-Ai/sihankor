"""批 17：定位卡必须真的进模型所见原文（此前只在账本里，模型从没看见）。

背景：F13–F19 复盘的请求原文里 **没有一条含 `_asciidoc_row`**——装配单上
`locator` 小节一直在（45 token），`request["locator"]` 也写了，但渲染器
`build_messages` 只读 charter/task/history/notices，**从不读 locator**。
结果：卡做了四批（8/9/10/12），模型一次也没见过。
"""
import unittest
from sihruntime.providers import build_messages

class LocatorRenderTest(unittest.TestCase):

    def _req(self, **extra):
        req = {'agent': 'writer', 'charter': '你是写手。', 'task': '修 #408', 'history': [], 'tools': []}
        req.update(extra)
        return req

    def test_locator_goes_into_system(self):
        msgs, _, _ = build_messages(self._req(locator={'text': 'tabulate/__init__.py:_asciidoc_row:257 [237-277] 任务词命中', 'derivation': 'ev:abc'}))
        system = msgs[0]['content']
        self.assertIn('【定位卡】', system)
        self.assertIn('_asciidoc_row', system)
        self.assertIn('你是写手', system)
        self.assertEqual(msgs[1]['role'], 'user')
        self.assertNotIn('_asciidoc_row', msgs[1]['content'])

    def test_no_locator_no_block(self):
        msgs, _, _ = build_messages(self._req())
        self.assertNotIn('【定位卡】', msgs[0]['content'])

    def test_empty_locator_text_ignored(self):
        msgs, _, _ = build_messages(self._req(locator={'text': '   '}))
        self.assertNotIn('【定位卡】', msgs[0]['content'])
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/tests/unit/test_ctx_batch17_locator_render.py', 'env': {}, 'ledger': 'sandbox'}
