"""CHAT-2b 预算册考题——钉住「预算判据住册·零死数字」（先红后绿）。

由来：CHAT-2（分支 law/chat-budget-align）把聊天口自测的预算段改成现读册，但当时
  没有独立考题件——收稿闸要的「考题钉住预算判据」由本件补上。

覆盖（对着本单验收清单写）：
  a 缺省＝法源册现值：SessionBudget() 缺省构造现读 core/law/budget-policy.toml 的
    [scene.chat.session]；期望值现读册比对，**零死数字**（册改数值即改期望）。
  b 0＝不限：册值 0 时 spend 后 over_line() 仍 False（该档不设，不是「上限为零」）。
  c 账照记：spend(1000) 后 tokens == 1000（归零不是不记，是不限——用户原话：
    「我的本意是要知道每次的消耗，而不是每次都要给我限制用量」）。
  d 改册：册副本 calls = 1 → 第 1 次后 over_line() True（时机随册变·判据住册不走码）。

跑法：`env PYTHONPATH=runtime python3 -m unittest discover -s runtime/tests -p "test_chat_budget.py" -v`
全离线：夹具合成、临时目录、不碰真册、不出网、不读任何钥匙值。
"""
from __future__ import annotations

import contextlib
import os
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))

import budget_policy  # noqa: E402  py 面预算册读册器（判据住 core/law/budget-policy.toml）
import chat_worker as cw  # noqa: E402  py 面会话共享预算（SessionBudget 在此）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 法源册（判据唯一来源）：chat 会话共享预算段。
BOOK = PATHS.get("core_law") / "budget-policy.toml"
SCENE = "chat.session"


def _book_copy(tmp: Path, *, calls: int, tokens: int) -> Path:
    """造册副本：只改 [scene.chat.session] 段里 budget 行的 calls/tokens。

    **不写死整行字面量**——册里那一行随裁定变；定位靠段名＋行首关键字，其余字节照旧。
    真册只读不写（副本落临时目录）。
    """
    lines = BOOK.read_text(encoding="utf-8").splitlines(keepends=True)
    hit = False
    for i, ln in enumerate(lines):
        if ln.strip() != "[scene.chat.session]":
            continue
        for j in range(i + 1, len(lines)):
            s = lines[j].strip()
            if s.startswith("["):
                break
            if not s.startswith("budget"):
                continue
            lines[j] = re.sub(r"\bcalls\s*=\s*\d+", f"calls = {calls}", lines[j], count=1)
            lines[j] = re.sub(r"\btokens\s*=\s*\d+", f"tokens = {tokens}", lines[j], count=1)
            hit = True
            break
        break
    if not hit:
        raise AssertionError(
            "法源册里没找到 [scene.chat.session] 段的 budget 行（册形变了？——册改形即改考题）")
    out = tmp / "budget-policy.toml"
    out.write_text("".join(lines), encoding="utf-8")
    return out


class ChatBudgetExam(unittest.TestCase):
    """预算判据住册·零死数字（a/b/c/d 四题＋一条源码钉）。"""

    def setUp(self):
        self._prev_env = os.environ.get("SIH_BUDGET_POLICY")

    def tearDown(self):
        if self._prev_env is None:
            os.environ.pop("SIH_BUDGET_POLICY", None)
        else:
            os.environ["SIH_BUDGET_POLICY"] = self._prev_env
        budget_policy.reset_cache()

    @contextlib.contextmanager
    def _book_env(self, *, calls: int, tokens: int):
        """把读册面指向册副本（临时目录·真册不动），出上下文即复原。"""
        tmp = tempfile.TemporaryDirectory()
        try:
            path = _book_copy(Path(tmp.name), calls=calls, tokens=tokens)
            os.environ["SIH_BUDGET_POLICY"] = str(path)
            budget_policy.reset_cache()
            yield path
        finally:
            if self._prev_env is None:
                os.environ.pop("SIH_BUDGET_POLICY", None)
            else:
                os.environ["SIH_BUDGET_POLICY"] = self._prev_env
            budget_policy.reset_cache()
            tmp.cleanup()

    # —— a：缺省＝法源册现值（期望值现读册·零死数字）——
    def test_01_default_equals_book_scene_chat_session(self):
        """SessionBudget() 缺省构造＝册 [scene.chat.session] 现值（期望现读册，不写死）。"""
        raw = tomllib.loads(BOOK.read_text(encoding="utf-8"))
        exp_calls = int(raw["scene"]["chat"]["session"]["budget"]["calls"])
        exp_tokens = int(raw["scene"]["chat"]["session"]["budget"]["tokens"])
        b = cw.SessionBudget()
        self.assertEqual(b.budget_calls, exp_calls,
                         f"缺省 calls 不＝册现值（册={exp_calls}·码={b.budget_calls}）")
        self.assertEqual(b.budget_tokens, exp_tokens,
                         f"缺省 tokens 不＝册现值（册={exp_tokens}·码={b.budget_tokens}）")
        # 读册器与码两路读出来的数一致（读册面不许漂）
        self.assertEqual(b.budget_calls, int(budget_policy.chat_session_budget()["calls"]))
        self.assertEqual(b.budget_tokens, int(budget_policy.chat_session_budget()["tokens"]))

    # —— b：0＝不限（该档不设，不是「上限为零」）——
    def test_02_zero_means_unlimited(self):
        """册值 0 时 spend 之后 over_line() 仍 False（该档不设）。"""
        with self._book_env(calls=0, tokens=0):
            b = cw.SessionBudget()
            self.assertEqual(b.budget_calls, 0)
            self.assertEqual(b.budget_tokens, 0)
            b.spend(1000)
            self.assertFalse(b.over_line(),
                             "0 档还判越线——0＝该档不设（用户裁定：预算可改成 0＝不设预算）")

    # —— c：账照记（归零不是不记，是不限）——
    def test_03_spend_is_still_recorded(self):
        """spend(1000) 后 tokens == 1000（消耗照记·不受归零影响）。"""
        b = cw.SessionBudget()
        b.spend(1000)
        self.assertEqual(b.tokens, 1000, "消耗没入账——归零不是不记")
        self.assertEqual(b.calls, 1, "调用次数没入账")

    # —— d：改册 → over_line 时机随册变（判据住册不走码）——
    def test_04_changed_book_moves_over_line(self):
        """册副本 calls = 1 → 第 1 次后 over_line() True（时机随册变）。"""
        with self._book_env(calls=1, tokens=0):
            b = cw.SessionBudget()
            self.assertEqual(b.budget_calls, 1, "改册后缺省 calls 没跟着变")
            self.assertEqual(b.budget_tokens, 0)
            b.spend(1)
            self.assertTrue(b.over_line(),
                            "改册 calls=1 后第 1 次还不越线——时机没随册变")

    # —— 源码钉：聊天口自测的预算段不许再写死期望数字 ——
    def test_05_selftest_budget_block_has_no_dead_number(self):
        """py/chat_entry.py 的预算自测段：期望现读册，不许再写死 calls=4。"""
        src = (PATHS.get("file_py_chat_entry_py")).read_text(encoding="utf-8")
        self.assertNotIn("_bud_default.budget_calls == 4", src,
                         "聊天口自测又写死 calls=4（册现值归零）——判据住册·零死数字")
        self.assertIn("cw.budget_policy.chat_session_budget()", src,
                      "聊天口自测的预算期望没现读册")


if __name__ == "__main__":
    unittest.main()
