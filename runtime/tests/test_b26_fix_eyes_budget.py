"""批㉖返工（b26-fix）考题：py/eyes 装载面认 `budget_tokens = 0`（0＝该档不设）。

背景（批㉖用户裁定：「必须是默认是 0，就是不限制」）：`core/law/eye-policy.toml`
的 `[llm].budget_tokens` 已归零，但 `py/eyes/__init__.py` 的装载闸仍写死「该键须 ≥1
整数」→ 装载即拒：「[llm] budget_tokens 须 ≥1 整数，收到 0」。波及面：核签门、
探针 probe、网页聊天口的判同塔接线（`py/chat_web.py` 走 `load_policy()`）。

本件锁四件事（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① `budget_tokens = 0` 时装载通过（真政策件现值即 0，装载面得认）；
  ② 0＝**不设该档**：越线闸短路——token 累计超限也不因预算缺席（与
     `core/law/budget-policy.toml`「0＝该档不设」同义）；
  ③ `budget_tokens = -1`（负数）与**缺键**照旧拒载——只放开 0，不放宽整类；
  ④ 同段另两档（`timeout_seconds`／`budget_calls`）仍须 ≥1——别的「必须 ≥1」的键不动。

跑法：cd runtime && PYTHONPATH=. python3 -m unittest discover -s tests -p "test_b26_fix_eyes_budget.py" -v
"""
from __future__ import annotations

import copy
import sys
import tomllib
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))

import eyes  # noqa: E402  眼睛插座（装载面在本件，执法面在 py/eyes/llm.py）
from eyes.llm import LlmJudge  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "eye-policy.toml"


class _TransportReached(Exception):
    """哨兵：transport 被叫到＝越线闸**没有**短路（未因预算上限缺席）。"""


def _real_doc() -> dict:
    """真政策件（批㉖归零后的现状）——只读副本，改哪一档就在副本上改。"""
    return tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))


def _doc_with(**llm_overrides) -> dict:
    """真政策件＋[llm] 段覆写（缺键＝删该键）。"""
    doc = copy.deepcopy(_real_doc())
    for key, value in llm_overrides.items():
        if value is _MISSING:
            doc["llm"].pop(key, None)
        else:
            doc["llm"][key] = value
    return doc


class _Missing:
    def __repr__(self) -> str:  # pragma: no cover - 只为报错可读
        return "<缺失>"


_MISSING = _Missing()


class BudgetTokensZeroAccepted(unittest.TestCase):
    """① 装载面认 0：真政策件现值即 0，`load_policy()` 不得抛。"""

    def test_real_policy_file_loads_with_zero_budget_tokens(self):
        doc = _real_doc()
        self.assertEqual(doc["llm"]["budget_tokens"], 0,
                         "真政策件 [llm].budget_tokens 应为 0（批㉖归零）")
        eyes.validate_policy(doc)          # 不抛＝绿
        loaded = eyes.load_policy()
        self.assertEqual(loaded["llm"]["budget_tokens"], 0)

    def test_zero_budget_tokens_passes_validation(self):
        eyes.validate_policy(_doc_with(budget_tokens=0))


class ZeroMeansNoCap(unittest.TestCase):
    """② 0＝该档不设：越线闸短路（token 累计再多也不因预算缺席）。"""

    def _eye(self, budget_tokens: int, tokens: int = 0) -> LlmJudge:
        policy = {"llm": {"endpoint": "", "model": "", "timeout_seconds": 90,
                          "budget_calls": 100, "budget_tokens": budget_tokens}}
        eye = LlmJudge(policy=policy, transport=self._transport)
        eye.tokens = tokens
        return eye

    @staticmethod
    def _transport(url, headers, payload, timeout):
        raise _TransportReached()

    def test_zero_budget_tokens_does_not_abort_on_token_overrun(self):
        """token 累计远超任何上限——0 档不参与越线判定，transport 照被叫到。"""
        eye = self._eye(0, tokens=10_000_000)
        with self.assertRaises(_TransportReached):
            eye.nominate({"label": "x", "gloss": "y"},
                         [{"fid": "f1", "text": "t"}])

    def test_positive_budget_tokens_still_aborts(self):
        """对照：正数档照旧越线即缺席（理由闭集内「预算上限」）——闸没被拆掉。"""
        eye = self._eye(100, tokens=150)
        with self.assertRaises(eyes.EyeAbsent) as ctx:
            eye.nominate({"label": "x", "gloss": "y"},
                         [{"fid": "f1", "text": "t"}])
        self.assertEqual(ctx.exception.reason, "预算上限")


class NegativeAndMissingStillRejected(unittest.TestCase):
    """③ 只放开 0：负数与缺键照旧拒载。"""

    def test_negative_budget_tokens_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(budget_tokens=-1))
        self.assertIn("budget_tokens", str(ctx.exception))

    def test_missing_budget_tokens_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(budget_tokens=_MISSING))
        self.assertIn("budget_tokens", str(ctx.exception))


class OtherLlmKeysUnchanged(unittest.TestCase):
    """④ 同段另两档仍须 ≥1——别的「必须 ≥1」的键不动。"""

    def test_zero_budget_calls_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(budget_calls=0))
        self.assertIn("budget_calls", str(ctx.exception))

    def test_zero_timeout_seconds_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(timeout_seconds=0))
        self.assertIn("timeout_seconds", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
