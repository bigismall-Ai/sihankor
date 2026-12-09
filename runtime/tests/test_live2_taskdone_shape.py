"""真跑修复批二（live2 phase2 现场）：task_done 收尾形状示例进工具说明。

现场：引擎 39 轮干完活（测试绿、present 过），task_done 提交的 validation 是
人读叙述 [{"cmd", "result"}]，被 AGT-03 拒（要求逐项 out_hash 或 {label, out_hash}）；
拒因里有提示但模型没看懂，重交前预算耗尽（80 万 token 主耗见 BACKLOG 候办②）。

修法边界（判据住数据件，改的是工具说明不是判法）：
一 模型工具菜单（providers.TOOL_SCHEMAS）里 task_done 的 description 必须写明
   「validation 必须逐项给 out_hash（或 {label, out_hash}）」＋完整正例＋反例；
二 菜单 schema 不得与正例自相矛盾（{label, out_hash} 数组形也是判法认的形）；
三 设备铭牌（devices.PLATES）的 task_done spec 同口径（ctx@1/@2 工具节渲染源）；
四 拒收提示（devices.task_done_notice）在 validation:* 缺项时附带形状示例——
   拒因一句话模型看不懂正是现场病根；其它缺项提示保持原样（不夹带）。

判定逻辑（_validation_rows／task_done_checks）本批一字不动。
python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import providers  # noqa: E402
from sihruntime.devices import PLATES, task_done_notice  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

# 正例形状（说明里必须逐字可 grep 到——模型照抄即可过形状关）
POSITIVE_BARE = '"validation": ["a1b2c3d4e5f60718"]'
POSITIVE_LABELLED = ('"validation": [{"label": "pytest", '
                     '"out_hash": "a1b2c3d4e5f60718"}]')
# 反例形状（现场真跑交上来的那形——说明里必须点名它不收）
NEGATIVE_NARRATIVE = '"validation": [{"cmd":'


class ModelMenuShapeExamples(unittest.TestCase):
    """一：模型菜单 description 带规则＋正例＋反例（可 grep）。"""

    def test_description_carries_rule_positive_and_negative_examples(self):
        desc = str(providers.TOOL_SCHEMAS["task_done"]["description"])
        self.assertIn("out_hash", desc, "说明没写 out_hash 规则")
        self.assertIn(POSITIVE_BARE, desc, "说明缺正例（裸 out_hash 数组形）")
        self.assertIn(POSITIVE_LABELLED, desc, "说明缺正例（{label, out_hash} 数组形）")
        self.assertIn(NEGATIVE_NARRATIVE, desc, "说明缺反例（cmd/result 人读叙述形）")
        self.assertIn("拒", desc, "反例没说不收的后果")

    def test_schema_allows_labelled_hash_array(self):
        """二：菜单 schema 与判法一致——{label, out_hash} 数组也是认的形。"""
        props = providers.TOOL_SCHEMAS["task_done"]["parameters"]["properties"]
        one_of = props["validation"]["oneOf"]
        # 数组项里必须有 object 形（properties 含 out_hash）——与判法三形对齐
        obj_items = [item for item in one_of
                     if item.get("type") == "array"
                     and isinstance(item.get("items"), dict)
                     and "out_hash" in (item["items"].get("properties") or {})]
        self.assertTrue(obj_items, f"schema 不认 {{label, out_hash}} 数组形：{one_of}")


class DevicePlateShapeRule(unittest.TestCase):
    """三：设备铭牌 spec 同口径（ctx 工具节的渲染源）。"""

    def test_plate_spec_carries_shape_rule_and_example(self):
        spec = str(PLATES["task_done"]["spec"])
        self.assertIn("out_hash", spec, "铭牌 spec 没写 out_hash 规则")
        self.assertIn("a1b2c3d4e5f60718", spec, "铭牌 spec 缺正例哈希形状")


class RejectionNoticeShapeHint(unittest.TestCase):
    """四：validation:* 缺项的拒收提示附形状示例；其它缺项不夹带。"""

    def test_shape_miss_notice_carries_example(self):
        notice = task_done_notice(
            ["validation:shape"],
            ["validation 第 1 项形状不对（应为 out_hash 或 {label, out_hash}）"])
        self.assertIn("out_hash", notice)
        self.assertIn("a1b2c3d4e5f60718", notice, "提示缺可照抄的正例形状")
        self.assertIn("cmd", notice, "提示没点名现场反例（cmd/result 叙述形）")

    def test_other_miss_notice_unchanged(self):
        notice = task_done_notice(["present:missing"], ["本会话没有成功的 present 声明"])
        self.assertNotIn("out_hash", notice, "非 validation 缺项不该夹带形状提示")
        self.assertTrue(notice.startswith("【MOD-06 交付】task_done 被拒："))


if __name__ == "__main__":
    unittest.main()
