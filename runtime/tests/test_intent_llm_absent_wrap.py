"""LlmDecomposer 传输层缺席翻译（fix/llm-absent-wrap；真跑 2026-11-11 暴露的裸崩）。

真跑实测（live-e2e/cli-crash-demo.out/.err）：--decomposer llm 撞上端点报错
（curl --fail-with-body rc=22＝HTTP 401 一类）时，LlmDecomposer._ask 里
self.transport(...) 抛出的 chat_proposer.ProposerAbsent 没被翻成 DecomposerAbsent
——DecomposerSeat.route/decompose 只接 DecomposerAbsent，整条会话循环裸崩
exit 1＋裸 traceback。教义＝缺席＝优雅回退剧本演员顶位＋一行如实记
（intent.routed 的 reason＋hypothesis.progress 缺席行）＋exit 0。

两层负例（修复前 SeatWrap 以 ProposerAbsent 裸抛红、CliExitZero 以 exit 1＋
Traceback 红——红得起来才算负例）：
- SeatWrap（席面，照 run_loop 的 llm 档接线 router=None）：transport 抛
  ProposerAbsent("端点报错") 的 LlmDecomposer 接真 DecomposerSeat 喂一条意图
  ——不崩、剧本演员顶位（anchor.derived 有锚点入列）、intent.routed
  via=heuristic 且 reason=端点报错（原因如实进事件不吞）、hypothesis.progress
  有「拆解席缺席（原因：端点报错）——回退剧本演员顶位」行、席面 absent_reason 照记。
- CliExitZero（CLI 面，真进程真 curl）：子进程跑 py/chat_entry.py --decomposer llm，
  端点指不可达本地口（SIH_BASE_URL=http://127.0.0.1:9 → curl 拒连 →
  ProposerAbsent「端点不可达」）——整跑 exit 0、stderr 无 Traceback、会话账
  intent.routed.reason＝端点不可达＋缺席行如实（不吞原因）。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests \\
          -p "test_intent_llm_absent_wrap.py" -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))                    # chat 写侧（chat_entry/chat_proposer）

import chat_entry as ce                                 # noqa: E402
import chat_proposer                                    # noqa: E402  传输层缺席闭集原件

ABSENT_INTENT = "给工具库加一个 slugify 函数并附三个单元测试用例"


class SeatWrap(unittest.TestCase):
    """席面负例：传输层缺席必须被包成 DecomposerAbsent，走既有优雅回退路。"""

    def setUp(self):
        import shutil
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.intents = self.tmp / "intent-events.ndjson"
        os.environ["SIH_INTENT_EVENTS"] = str(self.intents)   # 侧账隔离（不碰仓件）
        self.addCleanup(os.environ.pop, "SIH_INTENT_EVENTS", None)
        self.ledger = self.tmp / "chat-session.ndjson"
        self.errs: list[str] = []

    def test_transport_absent_wrapped_graceful(self):
        def _fx_absent(url, headers, payload, timeout):
            # 真跑形：curl rc=22（--fail-with-body 撞 HTTP 401 一类）→ 端点报错
            raise chat_proposer.ProposerAbsent("端点报错")

        llm = ce.LlmDecomposer(transport=_fx_absent,
                               recordings_dir=self.tmp / "rec")
        sess = ce.Session(self.ledger, clock=lambda: 1790000000.0)
        sess.append("session.opened", {"sid": "absent", "source": "llm"})
        # 照 run_loop 的 llm 档接线：主席 LLM 席、回退剧本演员、独立判官不配（None）
        seat = ce.DecomposerSeat(
            llm, ce.ScriptedDecomposer(),
            lambda t: sess.append("hypothesis.progress", {"note": t}))
        eng = ce.ChatEngine(sess, seat, self.errs.append, root=self.tmp)
        eng.feed(ABSENT_INTENT)   # 修复前：ProposerAbsent 裸抛即崩（本行即负例红线）

        types = [e["type"] for e in sess.events]
        # ① 判官面缺席→启发兜底，原因如实进 intent.routed 事件（不吞）
        self.assertIn("intent.routed", types)
        routed = next(e["payload"] for e in sess.events if e["type"] == "intent.routed")
        self.assertEqual(routed["kind"], "task")
        self.assertEqual(routed["via"], "heuristic")
        self.assertEqual(routed.get("reason"), "端点报错")
        # ② 拆解面缺席→剧本演员顶位，产出真入列（流不瘫）
        self.assertIn("anchor.derived", types)
        derived = next(e["payload"] for e in sess.events if e["type"] == "anchor.derived")
        self.assertTrue(derived["anchors"], "回退剧本演员顶位须产锚点入列")
        # ③ 一行如实记进 hypothesis.progress（含原因）
        prog = [e["payload"]["note"] for e in sess.events
                if e["type"] == "hypothesis.progress"]
        self.assertTrue(any("拆解席缺席" in n and "原因：端点报错" in n
                            and "剧本演员" in n for n in prog), prog)
        # ④ 席面原样保留缺席原因（不吞）
        self.assertEqual(seat.absent_reason, "端点报错")
        self.assertEqual(seat.absent_hops, ["端点报错"])


class CliExitZero(unittest.TestCase):
    """CLI 面负例：真进程真 curl，端点不可达时整跑必须 exit 0（修复前 exit 1 裸崩）。"""

    def test_cli_llm_decomposer_endpoint_absent_exit_zero(self):
        tmp = Path(tempfile.mkdtemp())
        import shutil
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        # 席位册搬家批（2026-11-11）：席位数据行住 .sih/seats.toml（机器本地·不进 git），
        #   接入件批（2026-11-11）：接入件 .sih/keys.toml 升格为完整接入（一条＝一家：
        #   厂家/协议/端点/模型/钥匙五键齐），席位册退为纯派席（access 引用＋角色）。
        #   旧 env 名（SIH_BASE_URL 等）须经席位自己的 legacy_env 映射才认——故本负例自造
        #   一份临时席位册＋临时接入件（落点由薄政策声明的环境变量 SIH_SEATS_ROOT 指向，
        #   只换根不换落点），端点照旧指不可达本地口：curl rc≠22 → 端点不可达。
        seats_root = tmp / "seats-root"
        (seats_root / ".sih").mkdir(parents=True)
        (seats_root / ".sih" / "seats.toml").write_text(
            '[defaults]\n'
            'seat_of_role = { chat-decomposer = "fx-go" }\n\n'
            '[[seat]]\n'
            'name = "fx-go"\n'
            'kind = "openai-compatible"\n'
            'access = "fx-go-access"\n'
            'auth_env = "FX_GO_KEY"\n'
            'roles = ["chat-decomposer"]\n'
            'enabled = true\n'
            'legacy_env = { base_url = "SIH_BASE_URL", model = "SIH_MODEL",'
            ' api_key = "SIH_API_KEY" }\n', encoding="utf-8")
        (seats_root / ".sih" / "keys.toml").write_text(
            '[fx-go-access]\n'
            'vendor = "FxVendor"\n'
            'protocol = "openai-compatible"\n'
            'base_url = ""\n'
            'model = "fixture-absent"\n'
            'api_key = ""\n', encoding="utf-8")
        env = dict(os.environ)
        env.update(SIH_BASE_URL="http://127.0.0.1:9",       # 拒连口：curl rc≠22 → 端点不可达
                   SIH_MODEL="fixture-absent",
                   SIH_SEATS_ROOT=str(seats_root),          # 席位册根目录覆盖（临时册子·不进 git）
                   SIH_INTENT_EVENTS=str(tmp / "intent-events.ndjson"),
                   SIH_TOWER_PYTHON=str(tmp / "no-such-python"),  # 塔桥/闸桥快断缺席（不载本地模型）
                   NO_PROXY="*",                              # 代理不劫持本地口
                   PYTHONIOENCODING="utf-8")
        for k in ("SIH_EYE_OFFLINE", "http_proxy", "https_proxy", "all_proxy",
                  "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            env.pop(k, None)
        ledger = tmp / "chat-session.ndjson"
        proc = subprocess.run(
            [sys.executable, str(REPO / "py" / "chat_entry.py"),
             "--ledger", str(ledger), "--decomposer", "llm",
             "--worker", "scripted", "--plain"],
            input=ABSENT_INTENT + "\n", capture_output=True, text=True,
            env=env, cwd=tmp, timeout=180)
        self.assertEqual(proc.returncode, 0,
                         f"缺席须优雅收场 exit 0（stderr 尾：\n{proc.stderr[-2000:]}）")
        self.assertNotIn("Traceback", proc.stderr)
        rows = [json.loads(ln) for ln in
                ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
        routed = [r["payload"] for r in rows if r["type"] == "intent.routed"]
        self.assertEqual(routed[-1].get("reason"), "端点不可达")   # 原因如实入事件
        notes = [r["payload"]["note"] for r in rows
                 if r["type"] == "hypothesis.progress"]
        self.assertTrue(any("拆解席缺席" in n and "原因：端点不可达" in n
                            and "剧本演员" in n for n in notes), notes)
        self.assertIn("anchor.derived", [r["type"] for r in rows])  # 顶位产出入列


if __name__ == "__main__":
    unittest.main()
