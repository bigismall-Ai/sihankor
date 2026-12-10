"""推导门实验考卷（derive-check）——推导边反例搜索的考卷面。

close 闸按 experiments 考卷面跑（core/law/taskbook-policy.toml [close.exam_roots.experiments]）：
    cd <仓根> && python3 -m unittest discover -s experiments/rigs/derive_check -p test_derive_check.py

考卷只核「门是不是真的在跑、是不是真能杀、读数是不是自洽」——不钉今日条数（公式册会长），
也不替门做判定（判据住 derive-check 设备与后续法源件）。
"""
import json
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PY = ROOT / "py"          # 引导面：唯一 bootstrap 与路径通道住这
MODEL = ROOT / "core" / "mathematical-model"

sys.path.insert(0, str(PY))
import boot  # noqa: E402  路径通道唯一入口（件里不自己拼键表位）

#: 工具位置只认这一把键（键表是位置唯一出处）。
TOOL_KEY = "file_py_derive_check_py"


def tool_path() -> Path:
    """工具现位按键表取：缺键／缺件都失败关闭，提示只写键名。"""
    tool = boot.paths(ROOT).get(TOOL_KEY)
    if not tool.is_file():
        raise FileNotFoundError(f"键 {TOOL_KEY} 的 current 所指文件不在盘")
    return tool


def wake_bootstrap() -> str:
    """子进程唤醒引导：照总台那一份（唯一出处），考卷不另抄一份。

    工具与它的库件在导入期按唤醒上下文取值，裸进程起会失败关闭；故与总台起设备同一形态。
    """
    import desk_gateway  # noqa: PLC0415 只有本处要，导入期不建面
    return desk_gateway._WAKE_BOOTSTRAP


def run_tool(*args: str) -> tuple[int, dict, str]:
    """跑一次 derive_check，返回（退出码, 末行 JSON, 全量 stdout）。"""
    env = dict(os.environ)
    tool = tool_path()
    env["PYTHONPATH"] = str(tool.parent)
    env["SIH_DESK_PROJECT_DIR"] = str(ROOT)
    proc = subprocess.run([sys.executable, "-c", wake_bootstrap(), str(tool), *args],
                          cwd=str(ROOT), capture_output=True, text=True, env=env)
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip().startswith("{")]
    payload = json.loads(lines[-1]) if lines else {}
    return proc.returncode, payload, proc.stdout + proc.stderr


def derived_edges() -> int:
    """模型书里（子, 父）对的条数——考卷自己算，不抄报告。"""
    n = 0
    for path in sorted(MODEL.glob("*.toml")):
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        for rec in doc.get("formula", []):
            n += len(rec.get("derived_from", []))
    return n


class DeriveCheckExam(unittest.TestCase):
    def test_selftest_green(self):
        """闸可杀自证：四型负例＋同口径复算必须全绿（exit 0）。"""
        code, payload, out = run_tool("--selftest")
        self.assertEqual(code, 0, f"自证红：{out[-400:]}")
        self.assertEqual(payload.get("tool"), "derive-check")
        checks = payload["detail"]["selftest"]
        self.assertGreaterEqual(len(checks), 4)
        self.assertTrue(all(c["ok"] for c in checks),
                        [c["name"] for c in checks if not c["ok"]])
        names = " ".join(c["name"] for c in checks)
        self.assertIn("假边父真子假必红", names)
        self.assertIn("同口径", names)

    def test_default_face_counts_consistent(self):
        """默认面：边数＝模型书推导边数，红＋已判定黄＋不足黄＝总数，退出码只许 0/1。"""
        code, payload, out = run_tool()
        self.assertIn(code, (0, 1), f"用法/崩溃：{out[-400:]}")
        detail = payload["detail"]
        self.assertEqual(detail["edges"], derived_edges())
        self.assertEqual(detail["red"] + detail["yellow_decided"]
                         + detail["yellow_undetermined"], detail["edges"])
        # 判定分档不许互相串：红必有反例，已判定黄必无反例
        self.assertEqual(len(detail["counterexamples"]), detail["red"])
        if detail["red"] == 0:
            self.assertIn(payload["status"], ("ok",))

    def test_single_edge_scope(self):
        """--edge 只搜一条子公式的出边，且仍带自证。"""
        code, payload, out = run_tool("--edge", "ANC-02")
        self.assertEqual(code, 0, f"单边红：{out[-400:]}")
        self.assertEqual(payload["detail"]["edges"], 1)
        self.assertTrue(all(c["ok"] for c in payload["detail"]["selftest"]))

    def test_usage_is_usage(self):
        """不认识的参数＝用法错（退出码 2），不冒充红也不冒充绿。"""
        code, payload, _ = run_tool("--no-such-flag")
        self.assertEqual(code, 2)
        self.assertEqual(payload.get("status"), "usage")


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
