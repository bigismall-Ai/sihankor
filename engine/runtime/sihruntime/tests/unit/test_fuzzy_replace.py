"""模糊替换模块考题桩（写饥饿家族·exp 批）——骨架布景先行（红），施工目标＝全绿。

口径（写饥饿批任务书定死）：
①空白不敏感唯一命中 ②零命中 None ③多命中 None ④替换保结构 ⑤空 old None
⑥空行容忍（old 里的空行 strip 后为空行，窗口里对应行也须为空行）。
纯函数考题（罐头字符串），零 I/O、零模型。
python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import unittest
from sihruntime.fuzzy_replace import find_fuzzy_window, fuzzy_replace
CONTENT = 'import os\n\ndef handler(request):\n    if request.bad:\n        return None\n    return handle(request)\n\ndef main():\n    handler(None)\n'

class TestFindFuzzyWindow(unittest.TestCase):

    def test_1_unique_hit(self):
        """空白漂移的 old（缩进不同）→ 唯一窗口命中。"""
        old = 'if request.bad:\n  return None\nreturn handle(request)'
        self.assertEqual(find_fuzzy_window(CONTENT, old), (3, 5))

    def test_2_zero_hit_none(self):
        """内容里根本没有对应行 → None（不猜）。"""
        self.assertIsNone(find_fuzzy_window(CONTENT, 'def missing():\n    pass'))

    def test_3_multi_hit_none(self):
        """同一片段出现两次（strip 后）→ 多命中 → None（不猜）。"""
        content = CONTENT + '    if request.bad:\n        return None\n'
        self.assertIsNone(find_fuzzy_window(content, 'if request.bad:\nreturn None'))

    def test_4_empty_old_none(self):
        """old 无实文行 → None。"""
        self.assertIsNone(find_fuzzy_window(CONTENT, ''))
        self.assertIsNone(find_fuzzy_window(CONTENT, '\n\n'))

class TestFuzzyReplace(unittest.TestCase):

    def test_5_replace_keeps_structure(self):
        """命中窗口被 new 的行替换，窗口外的原行原样保留。"""
        old = 'if request.bad:\nreturn None'
        new = 'if request.bad:\nlog(request)\nreturn reject()'
        out = fuzzy_replace(CONTENT, old, new)
        self.assertIsNotNone(out)
        self.assertIn('log(request)', out)
        self.assertIn('return reject()', out)
        self.assertIn('def main():', out)
        self.assertNotIn('return None\n    return handle', out)

    def test_6_miss_returns_none(self):
        """未命中 → None（调用方拒，不半改）。"""
        self.assertIsNone(fuzzy_replace(CONTENT, 'no such line', 'x'))

    def test_7_blank_lines_tolerated(self):
        """old 里的空行（strip 后为空）与窗口里的空行对得上 → 命中。"""
        old = 'def handler(request):\n\n    if request.bad:\n        return None'
        self.assertIsNotNone(find_fuzzy_window(CONTENT, old))
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'target': 'engine/runtime/sihruntime/tests/unit/test_fuzzy_replace.py', 'env': {}, 'ledger': 'sandbox'}
