"""法-码忠实性锚挂全量（fv 一期组四）：runtime/proofs/ 两件打样锚随
runtime 全量测试跑（收缩裁定：不建证书册——跑绿即可，无册可查）。

跑法（与全量同）：`cd runtime && env SIH_MODELS_ROOT=… PYTHONPATH=.. python3
-m unittest discover -s tests`
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

PROOFS = PATHS.get("runtime_proofs")
SPECS = [
    ("accept-gate-faithful.py", "accept-gate-faithful"),
    ("ledger-chain-faithful.py", "ledger-chain-faithful"),
]


class ProofSamples(unittest.TestCase):
    """两件性质锚：自退出 0＋末行单行 JSON status=ok（照 py/prop_tests 形态）。"""

    def _run(self, script: str, tool: str) -> None:
        env = dict(os.environ)
        proc = subprocess.run([sys.executable, str(PROOFS / script)],
                              capture_output=True, text=True, timeout=600, env=env)
        self.assertEqual(proc.returncode, 0,
                         f"{script} 退出码 {proc.returncode}\n{proc.stdout[-1500:]}"
                         f"\n{proc.stderr[-500:]}")
        last = proc.stdout.strip().splitlines()[-1]
        row = json.loads(last)
        self.assertEqual(row.get("tool"), tool)
        self.assertEqual(row.get("status"), "ok")
        self.assertEqual(row.get("failed"), 0)
        self.assertGreater(row.get("total", 0), 0)

    def test_accept_gate_faithful(self):
        self._run(*SPECS[0])

    def test_ledger_chain_faithful(self):
        self._run(*SPECS[1])


if __name__ == "__main__":
    unittest.main()
