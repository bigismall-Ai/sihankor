"""接门批新钉考题面——门表外执法点的补钉见证（AGT-01／CTX-14 真跑）。

法条面：core/mathematical-model/agent-runtime.toml（AGT-01）／core/mathematical-model/context.toml（CTX-14）
执法面：runtime/sihruntime/gateway.py（网关开工查章程）、runtime/sihruntime/policy.py（能力面装载即验）
本件两型（先红后绿，每型必须红得起来——断言「拒」而不是「没发生」）：
  ① AGT-01 代理必有章程：不在册代理开工 → 网关拒（Reject AGT-01）；
  ② CTX-14 预算须声明：能力面未声明每轮上下文预算 context_tokens → 装载即拒（PolicyError CTX-14）。
接门批口径：这两条原本「有册、有执法点、未挂门表」——本件补钉后由「真机运行时」门真跑。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime.artifacts import Artifacts  # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.policy import PolicyError, _validate_capability  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _gateway(tmp: Path, agents: dict | None = None) -> Gateway:
    work = tmp / "work"
    work.mkdir(exist_ok=True)
    (work / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    ledger = Ledger(tmp / "ledger.ndjson")
    artifacts = Artifacts(tmp / "artifacts")
    return Gateway(ledger, artifacts, agents or {}, work)


class AGT01Charter(unittest.TestCase):
    """AGT-01：代理必有章程——没有在册代理身份，一律不许开工。"""

    def test_unregistered_actor_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw = _gateway(Path(tmp))
            with self.assertRaises(Reject) as ctx:
                gw.invoke("nobody", "read_file", {"path": "calc.py"})
            self.assertEqual(ctx.exception.rule, "AGT-01")
            self.assertIn("没有章程", ctx.exception.detail)


class CTX14BudgetDeclaration(unittest.TestCase):
    """CTX-14：预算须声明——能力面未声明每轮上下文预算即拒载。"""

    def test_missing_context_tokens_is_rejected(self):
        raw = {"charter": "写手", "provider": "scripted", "tools": ["read_file"],
               "max_turns": 2, "budget": {"calls": 3, "tokens": 100}}
        with self.assertRaises(PolicyError) as ctx:
            _validate_capability("writer", raw)
        self.assertIn("CTX-14", str(ctx.exception))

    def test_declared_context_tokens_passes(self):
        raw = {"charter": "写手", "provider": "scripted", "tools": ["read_file"],
               "max_turns": 2, "budget": {"calls": 3, "tokens": 100, "context_tokens": 4000}}
        out = _validate_capability("writer", raw)
        self.assertEqual(out["budget"]["context_tokens"], 4000)


if __name__ == "__main__":
    unittest.main()
