"""差分噪声带考题件（OPT-N1·批次一，runtime/tests/test_noise_band.py）。

被判面：core/law/taskbook-policy.toml [close].noise_band_diff（带值＋provenance
四键）／noise_band_applies_to（适用门名单）／core/law/enforcement-registry.toml
[anchors]（锚定门派生）＋ py/taskbook.py check_gates_twice 的差分判式
＋ py/runtime_tests.py 的 --gate-delta 现算模式。

考题五型（每型须红得起来——断言「拒／绿」而不是「没发生」）：
  ① 差分带判式：第二趟红数 − 第一趟红数 ≤ 带值＝不劣；> 带值＝劣；
  ② 锚定名单门新红：带宽内也判劣（零豁免钉——差分带不许碰锚定语义）；
  ③ 适用名单门抖动：带内放行且 detail 点名（黄报不阻塞，但必须点名）；
  ④ 点名器现算：Δ_hurt（上版能过这次改坏）／Δ_gap（两版都不行）／已愈（上版红本次绿）
     三清单逐项对；零参数（不依赖锚定假设、不看法面、不看手册）；
  ⑤ 法面装载闸：noise_band_diff 缺 provenance 或测量趟数不足 → 拒载（fail-closed）。

先红后绿（修前 ①②③ 红）：旧判式认死集合比较（第二趟红名逐个对基线），没有带
就没有「差 ≤ 带值即不劣」这回事；② 修前报「比基线多红」，报不出「锚定零豁免」。
门名一律从法面现读（带值／名单／锚定名单都不抄进断言字面量）。

跑法：`env PYTHONPATH=runtime python3 -m unittest discover -s runtime/tests -p "test_noise_band.py" -v`
"""
from __future__ import annotations

import copy
import inspect
import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import runtime_tests as RT  # noqa: E402  点名器（py/runtime_tests.py）
import taskbook as TB  # noqa: E402  任务书闸（py/taskbook.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"


def load_policy() -> dict:
    return tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))


def fake_gates_cmd(state: Path, payloads: list[list[str]]) -> list[str]:
    """替身 gates 命令：第 n 趟吐 payloads[n]（形状同真 gates 末行 JSON）。

    真 gates 两趟要编 Rust 核心与 Lean 证书链，不宜进单测；替身与真 gates 出同形
    末行 JSON（tool/status/detail.failed），走的判定代码是同一条。
    """
    script = (
        "import json,os,sys\n"
        "state, payload_file = sys.argv[1], sys.argv[2]\n"
        "payloads = json.load(open(payload_file, encoding='utf-8'))\n"
        "i = 0\n"
        "if os.path.exists(state):\n"
        "    i = len(open(state, encoding='utf-8').read().split())\n"
        "with open(state, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(str(i))\n"
        "sys.stdout.write(json.dumps({'tool': 'gates', 'status': 'reject',\n"
        "                          'detail': {'failed': payloads[i]}}))\n"
        "sys.exit(1)\n"
    )
    payload_file = state.parent / "payloads.json"
    payload_file.write_text(json.dumps(payloads), encoding="utf-8")
    return [sys.executable, "-c", script, str(state), str(payload_file)]


class NoiseBandBase(unittest.TestCase):
    def setUp(self):
        self.policy = load_policy()
        close = self.policy.get("close") or {}
        self.band = close.get("noise_band_diff") or {}
        self.scope_rows = close.get("noise_band_applies_to") or []
        self.anchor_gates = TB.derive_anchor_gates(REPO_ROOT)

    def policy_with_band(self, value: int) -> dict:
        """夹具政策件：带值旋钮（其余键照法面现读，不抄）。"""
        pol = copy.deepcopy(self.policy)
        pol["close"]["noise_band_diff"] = dict(pol["close"]["noise_band_diff"])
        pol["close"]["noise_band_diff"]["value"] = value
        return pol

    def judge(self, policy: dict, baseline: list[str], runs: list[list[str]]) -> dict:
        with tempfile.TemporaryDirectory() as td:
            wt = Path(td)
            cmd = fake_gates_cmd(wt / "state", runs)
            return TB.check_gates_twice(policy, REPO_ROOT, baseline, "夹具基线",
                                        None, profile={"gates_cmd": cmd})

    def scope_gate(self) -> str:
        self.assertTrue(self.scope_rows, "法面 [close].noise_band_applies_to 缺适用门名单")
        return str(self.scope_rows[0].get("gate"))

    def anchor_gate(self) -> str:
        self.assertTrue(self.anchor_gates,
                        "执法登记册 [anchors] 派不出锚定门——锚定零豁免面失效")
        return self.anchor_gates[0]


class TestDeltaBandJudge(NoiseBandBase):
    """① 差分带判式：差 ≤ 带值＝不劣；差 > 带值＝劣。"""

    def test_01a_within_band_is_not_worse(self):
        """第二趟比第一趟多一道「适用名单内」的红，差在带内 → 判不劣（且点名）。"""
        gate = self.scope_gate()
        res = self.judge(self.policy_with_band(1), [gate], [[], [gate]])
        self.assertTrue(res["ok"], res["detail"])
        self.assertIn(gate, res["detail"])

    def test_01b_over_band_is_worse(self):
        """同一读数，差超出带值 → 判劣（红）。"""
        gate = self.scope_gate()
        res = self.judge(self.policy_with_band(0), [gate], [[], [gate]])
        self.assertFalse(res["ok"], "差超带值却判不劣——判式没生效")
        self.assertIn("差分带", res["detail"])

    def test_01c_delta_is_measured_between_two_runs(self):
        """Δ 取「第二趟红数 − 第一趟红数」（不是对基线）：第一趟多红、第二趟少红＝不劣。"""
        gate = self.scope_gate()
        res = self.judge(self.policy_with_band(0), [gate], [[gate, "甲"], [gate]])
        self.assertTrue(res["ok"], res["detail"])
        self.assertEqual(res["delta"], -1)


class TestAnchorZeroExemption(NoiseBandBase):
    """② 锚定名单门新红：带宽内也判劣（零豁免钉）。"""

    def test_02_anchor_gate_new_red_is_worse_inside_band(self):
        gate = self.anchor_gate()
        res = self.judge(self.policy_with_band(5), [], [[], [gate]])
        self.assertFalse(res["ok"], "锚定语义闸新红却在带宽内放行——零豁免失效")
        self.assertIn("锚定", res["detail"])

    def test_02b_anchor_gate_not_in_applies_to(self):
        """锚定语义闸永不进适用名单（名单与锚定面不相交——统计带不许碰锚定语义）。"""
        scope = {str(r.get("gate")) for r in self.scope_rows}
        for gate in self.anchor_gates:
            self.assertNotIn(gate, scope,
                             f"锚定门 {gate} 进了适用名单——锚定语义不许走带")


class TestScopeFlapAllowed(NoiseBandBase):
    """③ 适用名单门抖动：带内放行且 detail 点名。"""

    def test_03_listed_gate_flap_allowed_and_named(self):
        gate = self.scope_gate()
        res = self.judge(self.policy_with_band(1), [], [[], [gate]])
        self.assertTrue(res["ok"], res["detail"])
        self.assertIn(gate, res["detail"])
        self.assertIn(gate, res.get("covered") or [])

    def test_03b_unlisted_gate_new_red_still_hard_red(self):
        """名单外新红仍硬红（闸有牙）：差分带不是无差别放行。"""
        res = self.judge(self.policy_with_band(5), [], [[], ["门·夹具不在名单"]])
        self.assertFalse(res["ok"], "名单外新红被放行——闸没牙了")


class TestGateDeltaNamer(NoiseBandBase):
    """④ 点名器现算：Δ_hurt／Δ_gap／已愈三清单逐项对（零参数）。"""

    def _rows(self):
        def row(gates):
            return {"commit": "0" * 40, "gates": gates}
        return [
            row({"甲": "ok", "乙": "reject", "丙": "ok"}),
            row({"甲": "reject", "乙": "reject", "丙": "ok"}),
        ]

    def test_04a_three_lists(self):
        rows = self._rows()
        d = RT.gate_delta(rows, 0, 1)
        self.assertEqual(d["hurt"], ["甲"], "Δ_hurt＝上版能过这次改坏")
        self.assertEqual(d["gap"], ["乙"], "Δ_gap＝两版都不行")
        self.assertEqual(d["healed"], [], "已愈＝上版红本次绿")

    def test_04b_healed_list(self):
        rows = self._rows()
        rows[1] = {"commit": "1" * 40, "gates": {"甲": "ok", "乙": "ok", "丙": "ok"}}
        d = RT.gate_delta(rows, 0, 1)
        self.assertEqual(d["healed"], ["乙"])

    def test_04c_zero_parameters(self):
        """现算零参数：无锚定假设、不读法面、不读手册——签名只有行与索引。"""
        params = list(inspect.signature(RT.gate_delta).parameters)
        self.assertEqual(params, ["rows", "i1", "i2"])

    def test_04d_cli_mode_reports_three_lists(self):
        """CLI 现算模式：--gate-delta 两行 → 三清单现算（纯报告，不改状态）。"""
        rows = self._rows()
        with tempfile.TemporaryDirectory() as td:
            ledger = Path(td) / "ledger.ndjson"
            ledger.write_text("\n".join(json.dumps(r, ensure_ascii=False)
                                        for r in rows) + "\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(PATHS.get("file_py_runtime_tests_py")),
                 "--gate-delta", "1", "2", "--ledger", str(ledger)],
                cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        detail = payload["detail"]["gate_delta"]
        self.assertEqual(detail["hurt"], ["甲"])
        self.assertEqual(detail["gap"], ["乙"])
        self.assertEqual(detail["healed"], [])


class TestBandLoadGate(NoiseBandBase):
    """⑤ 法面装载闸：缺 provenance 或测量趟数不足 → 拒载（fail-closed）。"""

    def test_05a_missing_band_rejected(self):
        pol = copy.deepcopy(self.policy)
        pol["close"].pop("noise_band_diff", None)
        band, problems = TB.load_noise_band(pol)
        self.assertIsNone(band)
        self.assertTrue(problems)

    def test_05b_missing_provenance_rejected(self):
        for key in ("measured_at", "head", "runs", "condition"):
            pol = copy.deepcopy(self.policy)
            pol["close"]["noise_band_diff"] = dict(pol["close"]["noise_band_diff"])
            pol["close"]["noise_band_diff"].pop(key, None)
            band, problems = TB.load_noise_band(pol)
            self.assertIsNone(band, f"缺 {key} 竟装载成功——provenance 不许省")
            self.assertTrue(problems)

    def test_05c_insufficient_runs_rejected(self):
        pol = copy.deepcopy(self.policy)
        pol["close"]["noise_band_diff"] = dict(pol["close"]["noise_band_diff"])
        pol["close"]["noise_band_diff"]["runs"] = 1
        band, problems = TB.load_noise_band(pol)
        self.assertIsNone(band, "测量趟数不足竟装载成功——未测够不许用带")
        self.assertTrue(problems)

    def test_05d_judge_fails_closed_on_broken_band(self):
        """判式面 fail-closed：法面带坏了 → 门对照直接红（不回落旧硬比口径）。"""
        pol = copy.deepcopy(self.policy)
        pol["close"]["noise_band_diff"] = dict(pol["close"]["noise_band_diff"])
        pol["close"]["noise_band_diff"]["runs"] = 1
        res = self.judge(pol, [], [[], []])
        self.assertFalse(res["ok"], "法面带坏了却判绿")
        self.assertIn("拒载", res["detail"])


if __name__ == "__main__":
    unittest.main()
