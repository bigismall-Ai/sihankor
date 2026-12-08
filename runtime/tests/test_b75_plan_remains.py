# M Plan 余额查询考题（批75）——查得到就落账，查不到就一行不落；跑批不受阻。
#
# 背景：工单批75（用户令 2026-11-29「AB 同时开始」之 A 线）——引擎跑批前后自动查
#       M Plan 用量余额并落账（percent 当粗仪表；跑批消耗与订阅额度不再人工看面板）。
# 考题清单（工单「三件事·考题」节逐条落）：
#   ① 正例：mock http 回包（200·形态合规）→ 读数解析正确（percent／窗口终点／provider）；
#   ② 缺 remains_url 行＝不查不造数（连请求都不发；另：无钥匙＝不查）；
#   ③ 网络失败＝best-effort（返回 None，跑批不受阻）；
#   ④ 非 200＝不落账；
#   ⑤ 回包形态不合（缺 model_remains／base_resp 非 0／percent 非整数／越界）＝None；
#   ⑥ remains.ndjson 形制：append-only（追加不覆盖旧行）＋行字段闭集；
#   ⑦ phase 两值闭集：越值即拒；reading=None＝一行不落；
#   ⑧ 非 minimax provider＝零行为变化（不查、不落行）；
#   ⑨ bench 接线：minimax provider → pre/post 两行落账（阶段闭集正确）；
#   ⑩ 接入件不因本行被拒载（本机 .sih/keys.toml 带余额端点行，席装载器仍能装载）。
# 跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_b75_plan_remains.py" -v

import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(REPO / "runtime"))
import plan_remains as pr  # noqa: E402
from bench import cli as benchcli  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。

#: 本机接入件（机器本地·不进 git）——端点行所在处。
KEYS_FILE = PATHS.path("state_config_secrets")

#: 合规回包（照主编排 2026-11-29 实测形）。
GOOD_PAYLOAD = {
    "model_remains": [{
        "model_name": "general",
        "current_interval_remaining_percent": 99,
        "current_weekly_remaining_percent": 19,
        "end_time": 1764500000000,
        "weekly_end_time": 1765100000000,
        "current_interval_total_count": 0,
        "current_interval_usage_count": 0,
        "current_weekly_total_count": 0,
        "current_weekly_usage_count": 0,
    }],
    "base_resp": {"status_code": 0},
}

ACCESS_WITH_URL = """[minimax]
vendor        = "MiniMax"
protocol      = "openai-compatible"
base_url      = "https://api.minimax.cn/v1"
api_key       = "sk-fixture-key"
default_model = "MiniMax-M3.1-Flash"
remains_url   = "https://www.minimaxi.com/v1/api/openplatform/coding_plan/remains"
"""

ACCESS_NO_URL = """[minimax]
vendor        = "MiniMax"
protocol      = "openai-compatible"
base_url      = "https://api.minimax.cn/v1"
api_key       = "sk-fixture-key"
default_model = "MiniMax-M3.1-Flash"
"""

ACCESS_NO_KEY = """[minimax]
vendor        = "MiniMax"
protocol      = "openai-compatible"
base_url      = "https://api.minimax.cn/v1"
default_model = "MiniMax-M3.1-Flash"
remains_url   = "https://www.minimaxi.com/v1/api/openplatform/coding_plan/remains"
"""


class _Resp:
    """假回包（http 替身）——status ＋ body，够 query 面读。"""

    def __init__(self, body: bytes, status: int = 200):
        self.status = status
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Opener:
    """假 opener（http 替身）：记录发了哪些请求；可回包／可报错。"""

    def __init__(self, payload=None, status: int = 200, error=None):
        self.payload = payload
        self.status = status
        self.error = error
        self.calls = []

    def __call__(self, req, timeout=None):
        self.calls.append(req)
        if self.error is not None:
            raise self.error
        body = json.dumps(self.payload if self.payload is not None else {}).encode("utf-8")
        return _Resp(body, self.status)


def _access(tmp: Path, text: str) -> Path:
    path = tmp / "keys.toml"
    path.write_text(text, encoding="utf-8")
    return path


class PlanRemainsTest(unittest.TestCase):
    # ① 正例

    def test_01_good_payload_parses_reading(self):
        """合规回包 → 读数：percent／窗口终点／provider 逐字对上。"""
        with tempfile.TemporaryDirectory() as td:
            path = _access(Path(td), ACCESS_WITH_URL)
            opener = _Opener(payload=GOOD_PAYLOAD)
            reading = pr.query_remains(path=path, opener=opener)
        self.assertIsNotNone(reading, "合规回包必须读得出读数")
        self.assertEqual(reading["provider"], "minimax")
        self.assertEqual(reading["interval_pct"], 99)
        self.assertEqual(reading["weekly_pct"], 19)
        self.assertEqual(reading["interval_end"], 1764500000000)
        self.assertEqual(reading["weekly_end"], 1765100000000)

    def test_01b_request_carries_bearer_and_accept(self):
        """请求面：Authorization Bearer＋Accept: application/json（头形别错）。"""
        with tempfile.TemporaryDirectory() as td:
            path = _access(Path(td), ACCESS_WITH_URL)
            opener = _Opener(payload=GOOD_PAYLOAD)
            pr.query_remains(path=path, opener=opener)
        self.assertEqual(len(opener.calls), 1)
        req = opener.calls[0]
        self.assertEqual(req.get_header("Authorization"), "Bearer sk-fixture-key")
        self.assertEqual(req.get_header("Accept"), "application/json")

    # ② 缺 remains_url 行＝不查不造数

    def test_02_missing_remains_url_means_no_query(self):
        """缺端点行＝不查：返回 None，且一个请求都不发（不造数、不猜端点）。"""
        with tempfile.TemporaryDirectory() as td:
            path = _access(Path(td), ACCESS_NO_URL)
            opener = _Opener(payload=GOOD_PAYLOAD)
            reading = pr.query_remains(path=path, opener=opener)
        self.assertIsNone(reading, "缺 remains_url 行必须返回 None")
        self.assertEqual(opener.calls, [], "缺端点行还发了请求＝查了不该查的")

    def test_02b_missing_api_key_means_no_query(self):
        """有端点行但没钥匙＝不查：返回 None，零请求。"""
        with tempfile.TemporaryDirectory() as td:
            path = _access(Path(td), ACCESS_NO_KEY)
            opener = _Opener(payload=GOOD_PAYLOAD)
            reading = pr.query_remains(path=path, opener=opener)
        self.assertIsNone(reading)
        self.assertEqual(opener.calls, [])

    # ③ 网络失败＝best-effort

    def test_03_network_failure_is_none(self):
        """网络失败（URLError）→ None（跑批不受阻；不抛不炸）。"""
        with tempfile.TemporaryDirectory() as td:
            path = _access(Path(td), ACCESS_WITH_URL)
            opener = _Opener(error=urllib.error.URLError("boom"))
            reading = pr.query_remains(path=path, opener=opener)
        self.assertIsNone(reading, "网络失败必须返回 None（best-effort）")

    # ④ 非 200

    def test_04_non_200_is_none(self):
        """非 200（403）→ None（不落账）。"""
        with tempfile.TemporaryDirectory() as td:
            path = _access(Path(td), ACCESS_WITH_URL)
            opener = _Opener(payload=GOOD_PAYLOAD, status=403)
            reading = pr.query_remains(path=path, opener=opener)
        self.assertIsNone(reading, "非 200 必须返回 None")

    # ⑤ 回包形态不合

    def test_05_malformed_payload_is_none(self):
        """形态不合四型（缺 model_remains／base_resp 非 0／percent 非整数／越界）→ None。"""
        bads = [
            {"base_resp": {"status_code": 0}},
            {"model_remains": [], "base_resp": {"status_code": 0}},
            {"model_remains": GOOD_PAYLOAD["model_remains"], "base_resp": {"status_code": 1}},
            {"model_remains": [{"model_name": "general",
                                "current_interval_remaining_percent": "99",
                                "current_weekly_remaining_percent": 19}],
             "base_resp": {"status_code": 0}},
            {"model_remains": [{"model_name": "general",
                                "current_interval_remaining_percent": 140,
                                "current_weekly_remaining_percent": 19}],
             "base_resp": {"status_code": 0}},
        ]
        for payload in bads:
            with self.subTest(payload=payload):
                self.assertIsNone(pr.parse_reading(payload), "形态不合的包必须读不出读数")

    # ⑥ 落账形制（append-only）

    def test_06_append_only_and_row_shape(self):
        """remains.ndjson：只追加不改写旧行；行字段闭集（ts/phase/读数五件/provider）。"""
        reading = {"provider": "minimax", "interval_pct": 99, "weekly_pct": 19,
                   "interval_end": 1764500000000, "weekly_end": 1765100000000}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = pr.append_remains(root, "pre", reading)
            self.assertEqual(path, root / "remains.ndjson")
            first = path.read_text(encoding="utf-8")
            pr.append_remains(root, "post", reading)
            lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2, "两行＝追加不覆盖（append-only）")
        self.assertIn(first.strip(), lines, "旧行被改写＝append-only 破功")
        row = json.loads(lines[0])
        self.assertEqual(sorted(row), sorted(["ts", "phase"] + list(pr.READING_FIELDS)))
        self.assertEqual(row["phase"], "pre")

    # ⑦ phase 闭集

    def test_07_phase_closed_set_and_no_reading_no_row(self):
        """phase 越闭集＝拒（fail-closed）；reading=None＝一行不落。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(ValueError):
                pr.append_remains(root, "mid", {"provider": "minimax"})
            self.assertIsNone(pr.append_remains(root, "pre", None))
            self.assertFalse((root / "remains.ndjson").exists(),
                             "没读到读数却落了行＝造数")

    # ⑧ 非 minimax provider＝零行为变化

    def test_08_non_minimax_provider_is_noop(self):
        """provider 非 minimax：不查、不落行（现状逐字节不变）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            prev = os.environ.get(pr.KEYS_ENV)
            os.environ[pr.KEYS_ENV] = str(_access(Path(td), ACCESS_WITH_URL))
            prev_root = os.environ.get("SIH_BENCH_ROOT")
            os.environ["SIH_BENCH_ROOT"] = str(root)
            try:
                benchcli._remains_hook("opencode-go", "pre")
            finally:
                if prev is None:
                    os.environ.pop(pr.KEYS_ENV, None)
                else:
                    os.environ[pr.KEYS_ENV] = prev
                if prev_root is None:
                    os.environ.pop("SIH_BENCH_ROOT", None)
                else:
                    os.environ["SIH_BENCH_ROOT"] = prev_root
            self.assertFalse((root / "remains.ndjson").exists(),
                             "非 minimax provider 落了行＝零行为变化破功")

    # ⑨ bench 接线（pre/post 两行，走真跑档 CLI 面）

    def test_09_bench_real_run_writes_pre_and_post(self):
        """接线面：真跑档 CLI（_cmd_run_real）→ pre/post 两行落账，阶段闭集正确。

        跑批面用替身（不调模型、不烧额度）：只验「开跑前／收卷后各查一次」这条
        接线本身——两路真跑（迭代档／冻笔拆批档）的公共面在 CLI 里，故钉 CLI 面。
        """
        reading = {"provider": "minimax", "interval_pct": 88, "weekly_pct": 17,
                   "interval_end": 1764500000000, "weekly_end": 1765100000000}
        fake_result = {"id": "fx-q", "provider": "minimax", "status": "completed",
                       "terminal": "completed", "rounds": 1, "tokens_in": 10,
                       "tokens_out": 20, "wall_seconds": 1.0, "session": "s1",
                       "session_dir": "/tmp/s1", "diff": "", "verdict": "pass",
                       "reason": "", "limit_tokens": 0, "limit_rounds": 0,
                       "scorecard": {"total": 1, "passed": 1, "failed": 0,
                                     "aborted": 0, "rejected": 0, "score": 1.0}}

        class _Bank:
            run = {}

        class _Args:
            id = "fx-q"
            provider = "minimax"
            judge_retry = 0
            freeze_split = None
            unit_nodes = None
            max_units = None
            max_tokens = None
            max_rounds = None
            wall_budget = None
            intent_seat = None
            gate_rounds = None

        calls = []

        def _fake_iterative(*a, **kw):
            calls.append("iterative")
            return dict(fake_result)

        orig_q = pr.query_remains
        orig_run = benchcli.runnermod.run_real_iterative
        pr.query_remains = lambda **kw: reading
        benchcli.runnermod.run_real_iterative = _fake_iterative
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            prev_root = os.environ.get("SIH_BENCH_ROOT")
            os.environ["SIH_BENCH_ROOT"] = str(root)
            try:
                code = benchcli._cmd_run_real(_Bank(), _Args(), lambda *a, **kw: None)
            finally:
                pr.query_remains = orig_q
                benchcli.runnermod.run_real_iterative = orig_run
                if prev_root is None:
                    os.environ.pop("SIH_BENCH_ROOT", None)
                else:
                    os.environ["SIH_BENCH_ROOT"] = prev_root
            ledger = root / "remains.ndjson"
            self.assertTrue(ledger.is_file(), "真跑档没落余额账")
            lines = ledger.read_text(encoding="utf-8").splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(calls, ["iterative"], "真跑档没真跑（接线面被别处截胡）")
        self.assertEqual(len(lines), 2, "pre/post 两行")
        self.assertEqual([json.loads(x)["phase"] for x in lines], ["pre", "post"])
        self.assertEqual(json.loads(lines[0])["interval_pct"], 88)

    # ⑩ 接入件不因本行被拒载

    def test_10_live_access_still_loads(self):
        """本机接入件带余额端点行时，席装载器仍能装载（段级键是闭集——不许越形）。"""
        if not KEYS_FILE.is_file():
            self.skipTest("本机无接入件（克隆态）——无可比")
        import seats  # noqa: PLC0415——席装载器（接入件装载即验）
        doc = seats.load_access(root=REPO)   # 越形键＝整件拒载（这里会抛）
        self.assertTrue(doc.get("_present"), "接入件不在场＝本机形不对")
        seg = doc["segments"].get("minimax") or {}
        self.assertTrue(seg, "接入件里没有 minimax 段")
        self.assertTrue(pr.remains_url({"minimax": seg}),
                        "本机接入件读不出余额端点（端点行没落到位）")


if __name__ == "__main__":
    unittest.main()
