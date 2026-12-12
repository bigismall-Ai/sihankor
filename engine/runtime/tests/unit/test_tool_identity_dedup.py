"""R39-DUP3c 乙·模型可见工具的身份判重（装载即验，失败关闭）。

覆盖：
  一 两件规格完全相同（参数与结果都同）→ 装载即拒（Reject，AGT-02 口径，点出是哪两件）；
  二 参数相同、结果不同 → 不拒，且读数面记下这一对；
  三 现树 35 件铭牌装载不拒，模型可见 26 件的同身份对数为 0（读数如实贴）。

只跑本文件；不跑整套。
"""
from __future__ import annotations

import unittest

import _control_env  # noqa: F401  导入环境（对照名单）由 runner 给
from sihruntime import tools as toolsmod
from sihruntime.devices import PLATES
from sihruntime.providers import TOOL_SCHEMAS


def _schema(param_name: str) -> dict:
    return {"description": "夹具工具",
            "parameters": {"type": "object",
                           "properties": {param_name: {"type": "string"}},
                           "required": [param_name]}}


def _plate(result: str) -> dict:
    return {"sig": f"(x) → {result}", "spec": "", "effect": False,
            "risk": "auto", "timeout": 5}


class ToolIdentityDedupTest(unittest.TestCase):
    def test_same_identity_rejected(self):
        schemas = {"alpha": _schema("path"), "beta": _schema("path")}
        plates = {"alpha": _plate("Text"), "beta": _plate("Text")}
        with self.assertRaises(toolsmod.Reject) as caught:
            toolsmod.audit_tool_identities(schemas, plates)
        message = str(caught.exception)
        self.assertIn("alpha", message)
        self.assertIn("beta", message)

    def test_same_params_different_result_not_rejected(self):
        schemas = {"alpha": _schema("path"), "beta": _schema("path")}
        plates = {"alpha": _plate("Text"), "beta": _plate("命中列表")}
        reading = toolsmod.audit_tool_identities(schemas, plates)
        self.assertEqual(reading["same_identity"], [])
        self.assertEqual(reading["same_params_diff_result"], [["alpha", "beta"]])

    def test_current_tree_loads_without_collision(self):
        # 现树：35 件铭牌全在盘，模型可见 26 件；装载一次不抛。
        reading = toolsmod.audit_tool_identities()
        self.assertEqual(len(PLATES), 35)
        self.assertEqual(reading["pairs"], len(TOOL_SCHEMAS))
        self.assertEqual(reading["same_identity"], [])
        self.assertEqual(toolsmod.TOOL_IDENTITY_READING["same_identity"], [])


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
