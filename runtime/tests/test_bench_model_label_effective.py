"""成绩行 model/provider＝**实际生效值**（2026-12 修）——考题先写后码。

**病灶（warmup20 实锤，发车记录原话）**：cloud 路跑
`SIH_MODEL=deepseek-v4.1-flash-eco`，成绩行 model 列却记席卡行名
`deepseek-v4.1-flash`——请求面（sihruntime/engine.py）的优先级是
`SIH_MODEL` env ＞ 席卡 model，env 整局换模型时请求真发给 env 名；
标签若还记席卡缺省名就是**冒充**。版本化时间线数据集要准确，
model/provider 必须记实际生效值（env 覆盖优先，取不到才回退席卡，
两处都取不到＝null 如实缺）。

**修法**：runner 落账侧新增 `effective_model(provider)`（与请求面同链），
`_run_real_inner` 的成绩行 model 列改用它。**只动标签落账，不动调度／
请求行为**；旧行不改史（缺列＝null 读侧兼容照旧）。

考题：
  ① env 覆盖优先：`SIH_MODEL=deepseek-v4.1-flash-eco` ＋ 席卡记 flash
     → effective_model 返回 eco（非席卡 flash）；
  ② 未设 env → 席卡值；
  ③ env 空串 ＝ 未设（回退席卡）；
  ④ env 设了但 provider 不在席卡 → env 值（不因席缺册而丢实际值）；
  ⑤ 两处都没有 → None（不猜）；
  ⑥ 端到端（scripted 夹具真跑一局）：env 设 eco → 成绩行 model=eco、
     provider=scripted-writer（实际值两列齐全）；
  ⑦ 端到端：env 未设 → 成绩行 model=席卡值。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests \
    -p "test_bench_model_label_effective.py" -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bench_real as BR                     # 夹具族同源复用（mini bank＋迷你靶场）
from bench import runner as runnermod            # noqa: E402

#: 席卡行名（席卡缺省）与 env 覆盖名（实际跑的）——warmup20 的真实对形。
SEAT_FLASH = "deepseek-v4.1-flash"
ENV_ECO = "deepseek-v4.1-flash-eco"

#: 席卡夹具（只给 runner 的 PROVIDERS_CARD——引擎读自己的 DEFAULT_PROVIDERS，
#: 夹具 provider 走内置剧本演员，请求行为零改动）。
SEAT_CARD_TOML = """
[provider.scripted-writer]
model = "{model}"
"""


def _seat_card_path(model: str) -> str:
    handle = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
    handle.write(SEAT_CARD_TOML.format(model=model))
    handle.close()
    return handle.name


class EffectiveModelUnit(unittest.TestCase):
    """①–⑤：effective_model 的优先级链（与请求面同链）。"""

    def setUp(self):
        self.card = _seat_card_path(SEAT_FLASH)
        self.addCleanup(os.unlink, self.card)
        old = os.environ.pop(runnermod.MODEL_OVERRIDE_ENV, None)

        def _restore():
            if old is None:
                os.environ.pop(runnermod.MODEL_OVERRIDE_ENV, None)
            else:
                os.environ[runnermod.MODEL_OVERRIDE_ENV] = old

        self.addCleanup(_restore)

    def _with_card(self):
        return mock.patch.object(runnermod, "PROVIDERS_CARD", Path(self.card))

    def test_01_env_override_wins_over_seat_card(self):
        """① env 覆盖优先：SIH_MODEL=eco ＋ 席卡 flash → eco（不冒充）。"""
        os.environ[runnermod.MODEL_OVERRIDE_ENV] = ENV_ECO
        with self._with_card():
            self.assertEqual(runnermod.effective_model("scripted-writer"),
                             ENV_ECO)

    def test_02_no_env_falls_back_to_seat_card(self):
        """② 未设 env → 席卡值。"""
        with self._with_card():
            self.assertEqual(runnermod.effective_model("scripted-writer"),
                             SEAT_FLASH)

    def test_03_empty_env_equals_unset(self):
        """③ env 空串＝未设（回退席卡）。"""
        os.environ[runnermod.MODEL_OVERRIDE_ENV] = ""
        with self._with_card():
            self.assertEqual(runnermod.effective_model("scripted-writer"),
                             SEAT_FLASH)

    def test_04_env_wins_even_without_seat_card(self):
        """④ env 设了但 provider 不在席卡 → env 值（实际值不丢）。"""
        os.environ[runnermod.MODEL_OVERRIDE_ENV] = ENV_ECO
        self.assertEqual(runnermod.effective_model("no-such-provider"),
                         ENV_ECO)

    def test_05_neither_available_is_none(self):
        """⑤ 两处都没有 → None（如实缺，不猜）。"""
        self.assertIsNone(runnermod.effective_model("no-such-provider"))


class ScoreRowCarriesEffectiveModel(BR.BenchRealBase):
    """⑥⑦：端到端（scripted 夹具真跑一局）——成绩行两列记实际生效值。"""

    def setUp(self):
        super().setUp()
        # 夹具库带的是旧 13 列闭集（夹具自设）；本批考的是 model/provider 两列
        # ——换用生产全列闭集（兜底闭集与生产册一致，有钉子）。
        self.bank.run["scorecard_fields"] = list(runnermod.SCORECARD_FIELDS)
        self.card = _seat_card_path(SEAT_FLASH)
        self.addCleanup(os.unlink, self.card)
        old = os.environ.pop(runnermod.MODEL_OVERRIDE_ENV, None)

        def _restore():
            if old is None:
                os.environ.pop(runnermod.MODEL_OVERRIDE_ENV, None)
            else:
                os.environ[runnermod.MODEL_OVERRIDE_ENV] = old

        self.addCleanup(_restore)

    def _with_card(self):
        return mock.patch.object(runnermod, "PROVIDERS_CARD", Path(self.card))

    def test_06_env_eco_lands_in_score_row(self):
        """⑥ env 设 eco 真跑一局 → 成绩行 model=eco（非席卡 flash）＋provider=实际。"""
        os.environ[runnermod.MODEL_OVERRIDE_ENV] = ENV_ECO
        with self._with_card():
            out = runnermod.run_real(self.bank, self.qid,
                                     provider=BR.FIXTURE_PROVIDER)
        self.assertEqual(out["status"], "completed", out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        self.assertEqual(row["model"], ENV_ECO, row)
        self.assertNotEqual(row["model"], SEAT_FLASH, row)
        self.assertEqual(row["provider"], BR.FIXTURE_PROVIDER, row)

    def test_07_no_env_lands_seat_card_model(self):
        """⑦ env 未设真跑一局 → 成绩行 model=席卡值。"""
        with self._with_card():
            out = runnermod.run_real(self.bank, self.qid,
                                     provider=BR.FIXTURE_PROVIDER)
        self.assertEqual(out["status"], "completed", out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]["model"], SEAT_FLASH, rows)
        self.assertEqual(rows[0]["provider"], BR.FIXTURE_PROVIDER, rows)


if __name__ == "__main__":
    unittest.main()
