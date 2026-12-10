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

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import copy
import sys
import tomllib
import unittest
from pathlib import Path
import eyes
from eyes.llm import LlmJudge
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
POLICY_PATH = _wake.path('core_law') / 'eye-policy.toml'

class _TransportReached(Exception):
    """哨兵：transport 被叫到＝越线闸**没有**短路（未因预算上限缺席）。"""

def _real_doc() -> dict:
    """真政策件（批㉖归零后的现状）——只读副本，改哪一档就在副本上改。"""
    return tomllib.loads(POLICY_PATH.read_text(encoding='utf-8'))

def _doc_with(**llm_overrides) -> dict:
    """真政策件＋[llm] 段覆写（缺键＝删该键）。"""
    doc = copy.deepcopy(_real_doc())
    for key, value in llm_overrides.items():
        if value is _MISSING:
            doc['llm'].pop(key, None)
        else:
            doc['llm'][key] = value
    return doc

class _Missing:

    def __repr__(self) -> str:
        return '<缺失>'
_MISSING = _Missing()

class BudgetTokensZeroAccepted(unittest.TestCase):
    """① 装载面认 0：真政策件现值即 0，`load_policy()` 不得抛。"""

    def test_real_policy_file_loads_with_zero_budget_tokens(self):
        doc = _real_doc()
        self.assertEqual(doc['llm']['budget_tokens'], 0, '真政策件 [llm].budget_tokens 应为 0（批㉖归零）')
        eyes.validate_policy(doc)
        loaded = eyes.load_policy()
        self.assertEqual(loaded['llm']['budget_tokens'], 0)

    def test_zero_budget_tokens_passes_validation(self):
        eyes.validate_policy(_doc_with(budget_tokens=0))

class ZeroMeansNoCap(unittest.TestCase):
    """② 0＝该档不设：越线闸短路（token 累计再多也不因预算缺席）。"""

    def _eye(self, budget_tokens: int, tokens: int=0) -> LlmJudge:
        policy = {'llm': {'endpoint': '', 'model': '', 'timeout_seconds': 90, 'budget_calls': 100, 'budget_tokens': budget_tokens}}
        eye = LlmJudge(policy=policy, transport=self._transport)
        eye.tokens = tokens
        return eye

    @staticmethod
    def _transport(url, headers, payload, timeout):
        raise _TransportReached()

    def test_zero_budget_tokens_does_not_abort_on_token_overrun(self):
        """token 累计远超任何上限——0 档不参与越线判定，transport 照被叫到。"""
        eye = self._eye(0, tokens=10000000)
        with self.assertRaises(_TransportReached):
            eye.nominate({'label': 'x', 'gloss': 'y'}, [{'fid': 'f1', 'text': 't'}])

    def test_positive_budget_tokens_still_aborts(self):
        """对照：正数档照旧越线即缺席（理由闭集内「预算上限」）——闸没被拆掉。"""
        eye = self._eye(100, tokens=150)
        with self.assertRaises(eyes.EyeAbsent) as ctx:
            eye.nominate({'label': 'x', 'gloss': 'y'}, [{'fid': 'f1', 'text': 't'}])
        self.assertEqual(ctx.exception.reason, '预算上限')

class NegativeAndMissingStillRejected(unittest.TestCase):
    """③ 只放开 0：负数与缺键照旧拒载。"""

    def test_negative_budget_tokens_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(budget_tokens=-1))
        self.assertIn('budget_tokens', str(ctx.exception))

    def test_missing_budget_tokens_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(budget_tokens=_MISSING))
        self.assertIn('budget_tokens', str(ctx.exception))

class OtherLlmKeysUnchanged(unittest.TestCase):
    """④ 同段另两档仍须 ≥1——别的「必须 ≥1」的键不动。"""

    def test_zero_budget_calls_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(budget_calls=0))
        self.assertIn('budget_calls', str(ctx.exception))

    def test_zero_timeout_seconds_is_rejected(self):
        with self.assertRaises(eyes.EyeError) as ctx:
            eyes.validate_policy(_doc_with(timeout_seconds=0))
        self.assertIn('timeout_seconds', str(ctx.exception))
class ScriptedRulesMissingIsRed(unittest.TestCase):
    """剧本规则件缺件／读不了 ⇒ 明拒（不许静默当空）；件在盘但无规则 ⇒ 照旧空。"""

    def _tmp(self):
        import tempfile
        temporary = tempfile.TemporaryDirectory(prefix='eyes-rules-')
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def test_missing_rules_file_is_refused(self):
        from eyes.scripted import ScriptedRulesError, load_rules
        missing = self._tmp() / 'not-there.toml'
        with self.assertRaises(ScriptedRulesError) as ctx:
            load_rules(missing)
        message = str(ctx.exception)
        self.assertIn('file_py_eyes_scripted_rules_toml', message)
        self.assertNotIn(str(missing), message, '提示里不许写位置串')

    def test_unreadable_rules_file_is_refused(self):
        from eyes.scripted import ScriptedRulesError, load_rules
        broken = self._tmp() / 'broken.toml'
        broken.write_bytes(b'\xff\xfe\x00not-utf8')
        with self.assertRaises(ScriptedRulesError):
            load_rules(broken)

    def test_rules_file_without_rules_is_still_empty(self):
        from eyes.scripted import load_rules
        empty = self._tmp() / 'empty.toml'
        empty.write_text('# 没有 [[rule]]\n', encoding='utf-8')
        self.assertEqual(load_rules(empty), [])

    def test_default_rules_key_loads_nominations(self):
        """缺省（按键取）那份规则件在盘 ⇒ 照旧读得出规则（不因改口径而空）。"""
        from eyes.scripted import load_rules
        self.assertTrue(load_rules(), '缺省规则件应读得出规则')

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
