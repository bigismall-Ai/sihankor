"""批 3：重放比对（`sih replay-check`）——请求可复现性，不是模型输出复现。

口径：装配前把完整装配单（plan）规范 JSON 入会话物件库，账上 `context.assembled`
记 `plan_ref`（原文指针）与 `plan_hash`（全宽 sha256）。`replay_check` 取回该装配单，
用**当前**装配器重跑 `assemble(plan, registry, artifacts, allow_foreign=True)`，比对：

  一 `plan_hash`（账上 vs 物件重算）——不等即「plan 被改」；
  二 `ctx_version`（账上 vs 重跑）——不等即「产物变」；
  三 `kinds_version`（账上 vs 现册）——不等即「配置版本漂移」；
  四 `ctx_ref`（产物字节）＋外层请求层的 `payload_hash` 自洽（请求层绑回产物层）。

五条测试：
  1 正常一轮 → 绿（且 CLI 子命令可用、输出写明边界）；
  2 改 plan 物件一个字 → 红（plan 被改／物件不符）；
  3 删 plan 物件 → 红（重放不了即红，不是跳过）；
  4 改注册表（配置漂移：换 calibration 一字）→ 红（kinds_version 不符）；
  5 模型回答不参与比对（改 `model.responded` 记录 → 仍绿；只核记录自洽）。
"""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import cli as climod  # noqa: E402
from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n",
        encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "import unittest\n\nfrom calc import add, sub\n\n\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n\n"
        "    def test_sub(self):\n"
        "        self.assertEqual(sub(5, 3), 2)\n\n\n"
        "if __name__ == '__main__':\n"
        "    unittest.main()\n",
        encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本（含一个回归）")
    return repo


def _rewrite_ledger(session, mutate) -> None:
    """按原序重放账本并落回盘（只供夹具改写单条事件，哈希链自动重算）。"""
    path = session.dir / "ledger.ndjson"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
              if line.strip()]
    tmp = session.dir / "ledger.rewrite"
    tmp.unlink(missing_ok=True)
    led = Ledger(tmp)
    for ev in events:
        new = mutate(ev)
        if new is None:
            continue
        led.append(new["type"], new["payload"])
    tmp.replace(path)


class ReplayCheck(unittest.TestCase):
    """批 3：重放比对五条测试。"""

    def _session(self, tmp: Path):
        eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
        sid = eng.create("修复 add 函数", arm="C", ctx=True)
        return eng, eng.session(sid), sid

    @staticmethod
    def _ctx_events(sess):
        return [e for e in sess.ledger.events if e["type"] == "context.assembled"]

    # ---- 一：正常一轮 → 绿（含 CLI 实跑）----
    def test_normal_round_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._session(tmp)
            events = self._ctx_events(sess)
            self.assertTrue(events, "夹具没有 context.assembled 事件")
            for ev in events:
                p = ev["payload"]
                self.assertTrue(p.get("plan_ref"), "装配事件必须留 plan_ref")
                self.assertEqual(len(p.get("plan_hash", "")), 64,
                                 "plan_hash 须是全宽 sha256")
                plan = sess.artifacts.get(p["plan_ref"])
                self.assertEqual(ctxmod.payload_hash_of(plan), p["plan_hash"],
                                 "plan_ref 指的原文须与 plan_hash 逐字同源")

            report = ctxmod.replay_check(sess)
            self.assertTrue(report["ok"], report["problems"])
            self.assertEqual(report["problems"], [])
            self.assertTrue(all(r.get("payload_bound_to_rerun") for r in report["turns"]),
                            report["turns"])
            self.assertIn("请求可复现", report["boundary"])
            self.assertIn("不证明模型输出可复现", report["boundary"])

            # CLI：子命令已注册且可用，输出写明边界与比对层
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = climod.main(["--root", str(tmp / "run"), "replay-check", sid])
            out = buf.getvalue()
            self.assertEqual(code, 0, out)
            self.assertIn("绿", out)
            self.assertIn("比对层", out)
            self.assertIn("边界", out)
            self.assertIn("不证明模型输出", out)
            last = json.loads(out.strip().splitlines()[-1])
            self.assertEqual(last["status"], "ok")
            self.assertTrue(last["detail"]["ok"])

    # ---- 二：改 plan 物件一个字 → 红 ----
    def test_plan_one_char_change_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, _sid = self._session(tmp)
            ev = self._ctx_events(sess)[0]
            path = sess.artifacts.root / f"{ev['payload']['plan_ref']}.json"
            text = path.read_text(encoding="utf-8")
            self.assertIn("修复", text)
            path.write_text(text.replace("修复", "修改", 1), encoding="utf-8")

            report = ctxmod.replay_check(eng.session(sess.dir.name))
            self.assertFalse(report["ok"], "plan 改了一个字必须红")
            self.assertTrue(any("plan" in x for x in report["problems"]),
                            report["problems"])

    # ---- 三：删 plan 物件 → 红 ----
    def test_plan_deleted_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, _sid = self._session(tmp)
            ev = self._ctx_events(sess)[0]
            path = sess.artifacts.root / f"{ev['payload']['plan_ref']}.json"
            path.unlink()

            report = ctxmod.replay_check(eng.session(sess.dir.name))
            self.assertFalse(report["ok"], "plan 物件被删必须红（不是跳过）")
            self.assertTrue(any("plan" in x for x in report["problems"]),
                            report["problems"])

    # ---- 四：改注册表（配置漂移）→ 红 ----
    def test_registry_version_drift_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, _sid = self._session(tmp)
            kind_path = tmp / "context-kinds.drift.toml"
            text = ctxmod.KINDS.read_text(encoding="utf-8")
            self.assertIn('calibration = "uncalibrated-v1"', text)
            kind_path.write_text(
                text.replace('calibration = "uncalibrated-v1"',
                             'calibration = "uncalibrated-v2-drift"', 1),
                encoding="utf-8")

            old = (ctxmod.KINDS, ctxmod._REG, ctxmod._REG_MTIME)
            try:
                ctxmod.KINDS = kind_path
                ctxmod._REG = None
                ctxmod._REG_MTIME = None
                report = ctxmod.replay_check(eng.session(sess.dir.name))
            finally:
                ctxmod.KINDS, ctxmod._REG, ctxmod._REG_MTIME = old

            self.assertFalse(report["ok"], "注册表变了必须红（配置版本漂移）")
            self.assertTrue(any("配置版本漂移" in x for x in report["problems"]),
                            report["problems"])
            self.assertTrue(any("kinds_version" in x for x in report["problems"]),
                            report["problems"])

    # ---- 五：模型回答不参与比对 ----
    def test_model_answer_not_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, _sid = self._session(tmp)
            self.assertTrue(any(e["type"] == "model.responded"
                                for e in sess.ledger.events), "夹具缺模型回答事件")

            def mutate(ev):
                if ev["type"] == "model.responded":
                    ev = json.loads(json.dumps(ev))
                    ev["payload"]["action"] = "changed-by-fixture"
                    ev["payload"]["tokens"] = int(ev["payload"].get("tokens", 0)) + 7
                    ev["payload"]["response_hash"] = "e" * 16
                return ev

            _rewrite_ledger(sess, mutate)
            report = ctxmod.replay_check(eng.session(sess.dir.name))
            self.assertTrue(report["ok"], report["problems"])
            self.assertGreaterEqual(report["answers_checked"], 1,
                                    "回答面应只做记录自洽核对（不参与指纹）")
            self.assertIn("不参与装配指纹", report["answer_note"])


if __name__ == "__main__":
    unittest.main()
