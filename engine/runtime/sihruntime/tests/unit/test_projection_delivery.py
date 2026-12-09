"""投影白名单补漏批（写饥饿家族批④，2026-11-18）——拒收回灌与失败摘录真送达。

病根（2026-11-18 三钉复考的送达判定，做到模型可见层才发现）：工具结果喂回
模型前要过 `providers._project_result` 的字段白名单——**拒收回灌引导**与
**run_tests 失败回灌（failure_excerpt）**两味药全部死在这一米，模型从没见过：
  - 拒收（`result["rejected"]` 为真）时，白名单把 error 正文洗成一排 null 字段
    （propose_patch 白名单只剩 path/kind/changed/old_sha/new_sha/diff，全是 None），
    模型只看见「一排空字段」，看不见「为什么被拒」；
  - run_tests 失败时的断言摘录（failure_excerpt）不在白名单里 → 被丢进 dropped
    清单，模型只拿到末 5 行短摘要。
只有 notices 通道（停滞／写饥饿／收敛等提醒）是真送达。

修法（两笔，逐条照规格）：
  ① **拒绝透传**：函数入口先判 `result.get("rejected")`——为真即原样返回
     `(result, [])`（error 正文一字不截、任何工具适用），不进任何白名单开关；
  ② run_tests 白名单加 `failure_excerpt`；
  ③ 其余白名单与兜底分支逐字节不动。

考题：
  - 被拒的 propose_patch 历史条目经 `build_messages` 渲染后，tool_result 消息的
    result_json 含「old 片段出现」与「write_file 整文件落笔」字样（用真
    DeviceError 文案造 error 字典）；
  - run_tests fail 结果（带 failure_excerpt 键）投影后含 failure_excerpt，
    投影 dropped 清单不再含它；
  - run_tests pass（无 excerpt 键）投影不变；read_file 等其余白名单行为不变。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import providers  # noqa: E402
from sihruntime.providers import build_messages  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 设备原话（devices._target_text 的 0 命中拒收）——逐字照抄，不自造文案。
ZERO_HIT_DETAIL = ("old 片段出现 0 次，必须恰好一次（模糊回退也未命中唯一窗口）；"
                   "引用与文件对不上时，大段修改请改用 write_file 整文件落笔（选笔规则），"
                   "或先重读目标文件段再引用")


def _rejected(detail: str = ZERO_HIT_DETAIL, tool: str = "propose_patch") -> dict:
    """网关 AGT-03 拒收时回灌模型的 result 物件（形状照 devices/gateway）。"""
    return {"error": detail, "tool": tool, "rejected": True}


class RejectedPassthrough(unittest.TestCase):
    """① 拒绝透传：拒收时模型必须看见「为什么被拒」——原样返回，不进白名单。"""

    def test_rejected_result_returned_untouched(self):
        """拒收结果原样返回（投影＝原物件，丢字段清单为空）。"""
        result = _rejected()
        projected, dropped = providers._project_result("propose_patch", result)
        self.assertEqual(projected, result)
        self.assertEqual(dropped, [])

    def test_short_circuits_before_every_whitelist(self):
        """短路在**任何**白名单开关之前——每个有白名单的工具都验一遍。"""
        result = _rejected(detail="设备炸了", tool="read_file")
        for tool in ("read_file", "propose_patch", "apply_patch", "run_tests",
                     "report_verdict", "git_diff", "别的工具"):
            projected, dropped = providers._project_result(tool, result)
            self.assertEqual(projected, result, tool)
            self.assertEqual(dropped, [], tool)

    def test_rejected_read_file_not_truncated(self):
        """被拒的 read_file 不走截断/裁剪分支（原文一字不动）。"""
        result = _rejected(detail="越界：不在工作区内", tool="read_file")
        projected, dropped = providers._project_result("read_file", result)
        self.assertEqual(projected["error"], "越界：不在工作区内")
        self.assertNotIn("text", projected)
        self.assertEqual(dropped, [])

    def test_build_messages_shows_rejection_reason(self):
        """被拒的 propose_patch 历史条目经 build_messages 渲染后，tool_result
        消息的 result_json 含「old 片段出现」与「write_file 整文件落笔」字样。"""
        request = {
            "charter": "写手工牌",
            "task": "修一个 bug",
            "history": [{
                "tool": "propose_patch",
                "args": {"path": "out.txt", "old": "NOPE-NOT-IN-FILE", "new": "X"},
                "result": _rejected(),
                "out_hash": "0" * 16,
            }],
        }
        messages, _dropped, reshaped = build_messages(request)
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        self.assertEqual(len(tool_msgs), 1, messages)
        payload = json.loads(tool_msgs[0]["content"])
        self.assertIn("old 片段出现", payload["error"])
        self.assertIn("write_file 整文件落笔", payload["error"])
        self.assertIs(payload.get("rejected"), True)
        # 修前：白名单把拒收洗成 path/kind/changed/old_sha/new_sha/diff 全 None。
        for key in ("path", "kind", "changed", "old_sha", "new_sha", "diff"):
            self.assertNotIn(key, payload)
        # 原样透传＝没有字段被丢＝不算重塑。
        self.assertFalse(reshaped)


class RunTestsExcerpt(unittest.TestCase):
    """② run_tests 白名单加 failure_excerpt（失败摘录真送达）。"""

    def test_failure_excerpt_survives_projection(self):
        """fail 结果的 failure_excerpt 进投影，且不再出现在 dropped 清单里。"""
        excerpt = "E   AssertionError: usage 进 stderr"
        result = {"passed": False, "returncode": 1, "summary": "1 failed",
                  "failure_excerpt": excerpt}
        projected, dropped = providers._project_result("run_tests", result)
        self.assertEqual(projected["failure_excerpt"], excerpt)
        self.assertNotIn("failure_excerpt", dropped)
        self.assertEqual(dropped, [])

    def test_pass_result_unchanged(self):
        """pass 结果（无 excerpt 键）投影的结论与摘要不变。

        白名单按规格扩为四键，故投影＝旧三键＋`failure_excerpt`（结果里没有这
        个键时为 null——不自造失败摘录）；pass 结论、returncode、摘要逐字节不变，
        丢字段清单仍为空。
        """
        result = {"passed": True, "returncode": 0, "summary": "1 passed"}
        projected, dropped = providers._project_result("run_tests", result)
        self.assertIs(projected["passed"], True)
        self.assertEqual(projected["returncode"], 0)
        self.assertEqual(projected["summary"], "1 passed")
        self.assertIsNone(projected["failure_excerpt"])
        self.assertEqual(dropped, [])


class OtherWhitelistsUnchanged(unittest.TestCase):
    """③ 其余白名单与兜底分支逐字节不动。"""

    def test_read_file_whitelist_unchanged(self):
        """read_file 白名单照旧（path/text/sha/total_lines/ranged/clipped）。"""
        result = {"path": "a.py", "text": "x = 1\n", "sha": "abc",
                  "total_lines": 1, "ranged": False, "bytes": 6}
        projected, dropped = providers._project_result("read_file", result)
        self.assertEqual(projected, {"path": "a.py", "text": "x = 1\n",
                                     "sha": "abc", "total_lines": 1,
                                     "ranged": False, "clipped": False})
        self.assertEqual(dropped, ["bytes"])

    def test_propose_patch_whitelist_unchanged(self):
        """propose_patch 成功结果的白名单照旧（六个键）。"""
        result = {"path": "a.py", "kind": "replace", "changed": True,
                  "old_sha": "aa", "new_sha": "bb", "diff": "@@", "new_content": "x"}
        projected, dropped = providers._project_result("propose_patch", result)
        self.assertEqual(set(projected),
                         {"path", "kind", "changed", "old_sha", "new_sha", "diff"})
        self.assertEqual(dropped, ["new_content"])

    def test_unknown_tool_passthrough(self):
        """不在白名单表的工具走兜底分支（原样返回，丢字段清单为空）。"""
        result = {"whatever": 1}
        projected, dropped = providers._project_result("shell", result)
        self.assertEqual(projected, result)
        self.assertEqual(dropped, [])


if __name__ == "__main__":
    unittest.main()
