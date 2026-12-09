"""批 4A：开工声明（`ctx_schema="none"`）＋模型回答正文留底。

两个真任务缺口：
  一 不开上下文的会话 `session.opened` 没有 `ctx_schema`，`verify_session`／`replay`
    一律判红——分不清「故意不用」和「记录被抹」；
  二 模型回答只记 `response_hash`（16 位），没存正文——查不到「当时说了什么」。

本批口径：
  - `Engine.create(ctx=False)` 落 `ctx_schema="none"`（显式声明，不是缺字段）；
  - none 会话账上零装配面（`context.assembled`／`model.rendered`）→ 绿（不适用）；
    出现装配面 → 红（声明说不用、账上却装了，自相矛盾）；
  - 模型回答正文入会话物件库（`model.answered.response_ref`），账上同时记全宽
    `response_sha256`（旧 16 位 `response_hash` 原样保留在 `model.responded`）；
  - 有 `response_ref` 就必须取回重算 sha256 对得上；旧账无字段不追但列报告。

七条测试：正常开／关各绿；none＋装配事件红；回答物件改一字／删件红（含伪造
物件只改引用一例）；旧账无留底绿但列报告；`sih replay`／`replay-check` 的
none 输出写明「不适用」且退出码 0。
"""
from __future__ import annotations

import contextlib
import hashlib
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
from sihruntime.canon import canonical_json  # noqa: E402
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
        "if __name__ == '__main__':\n    unittest.main()\n",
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


class Batch4A(unittest.TestCase):
    """开工声明＋回答留底。"""

    def _make(self, tmp: Path, ctx: bool):
        eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
        sid = eng.create("修复 add 函数", arm="C", ctx=ctx)
        return eng, eng.session(sid), sid

    @staticmethod
    def _events(sess, kind: str):
        return [e for e in sess.ledger.events if e["type"] == kind]

    # ---- 一：不开上下文 → 开工声明 none、装配面不适用、绿 ----
    def test_ctx_off_declares_none_and_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=False)
            opened = sess.ledger.events[0]["payload"]
            self.assertEqual(opened.get("ctx_schema"), "none")
            self.assertEqual(self._events(sess, "context.assembled"), [])
            self.assertEqual(self._events(sess, "model.rendered"), [])
            self.assertTrue(ctxmod.verify_session(
                sess, {n: int(a["budget"]["tokens"]) for n, a in eng.agents.items()}) == [])
            res = eng.replay(sid)
            self.assertTrue(res["ok"], res["problems"])
            self.assertFalse(res["ctx_applicable"])
            self.assertIn("不适用（本单未启用上下文）", res["ctx_note"])

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = climod.main(["--root", str(tmp / "run"), "replay", sid])
            out = buf.getvalue()
            self.assertEqual(code, 0, out)
            self.assertIn("不适用（本单未启用上下文）", out)

    # ---- 二：开上下文 → ctx@2、绿；回答正文按全宽 sha256 留底 ----
    def test_ctx_on_green_and_answer_sealed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=True)
            self.assertEqual(sess.ledger.events[0]["payload"].get("ctx_schema"), "ctx@2")
            answered = self._events(sess, "model.answered")
            self.assertTrue(answered, "每次模型回答都要有 model.answered 留底")
            for ev in answered:
                p = ev["payload"]
                self.assertEqual(len(p.get("response_sha256", "")), 64,
                                 "回答留底必须记全宽 sha256")
                self.assertEqual(p["response_sha256"][:16], p["response_hash"],
                                 "旧 16 位口径与新全宽指纹同源")
                obj = sess.artifacts.get(p["response_ref"])
                actual = hashlib.sha256(
                    canonical_json(obj).encode("utf-8")).hexdigest()
                self.assertEqual(actual, p["response_sha256"],
                                 "回答物件重算必须等于账上指纹")
            self.assertTrue(eng.replay(sid)["ok"])

    # ---- 三：none 却出现装配事件 → 红（自相矛盾）----
    def test_none_with_assembly_event_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=False)
            sess.ledger.append("context.assembled", {"actor": "writer", "turn": 0})
            res = eng.replay(sid)
            self.assertFalse(res["ok"], "声明不用上下文却出现装配事件必须红")
            self.assertTrue(any("自相矛盾" in x for x in res["problems"]),
                            res["problems"])

    # ---- 三之二：none 却出现 model.rendered → 红 ----
    def test_none_with_rendered_event_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=False)
            sess.ledger.append("model.rendered", {"actor": "writer", "turn": 0})
            res = eng.replay(sid)
            self.assertFalse(res["ok"])
            self.assertTrue(any("自相矛盾" in x for x in res["problems"]),
                            res["problems"])

    # ---- 四：回答物件被改一个字 → 红 ----
    def test_answer_object_one_char_change_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=True)
            ev = self._events(sess, "model.answered")[0]
            path = sess.artifacts.root / f"{ev['payload']['response_ref']}.json"
            text = path.read_text(encoding="utf-8")
            self.assertIn('"tool"', text)
            path.write_text(text.replace('"tool"', '"t00l"', 1), encoding="utf-8")
            res = eng.replay(sid)
            self.assertFalse(res["ok"], "回答物件改一个字必须红")
            self.assertTrue(any("回答" in x for x in res["problems"]), res["problems"])

    # ---- 四之二：伪造自洽物件、只改引用（指纹不对）→ 红 ----
    def test_answer_forged_ref_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=True)
            ev = self._events(sess, "model.answered")[0]
            p = ev["payload"]
            obj = sess.artifacts.get(p["response_ref"])
            obj["text"] = str(obj.get("text", "")) + "（改）"
            forged = sess.artifacts.put(obj)      # 物件自洽：内容寻址这一关过得去
            key = (p["actor"], p["turn"])

            def mutate(e):
                if e["type"] == "model.answered" and \
                        (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                    e = json.loads(json.dumps(e))
                    e["payload"]["response_ref"] = forged
                return e

            _rewrite_ledger(sess, mutate)
            res = eng.replay(sid)
            self.assertFalse(res["ok"], "物件自洽但指纹不对必须红")
            self.assertTrue(any("response_sha256" in x for x in res["problems"]),
                            res["problems"])

    # ---- 五：回答物件被删 → 红 ----
    def test_answer_object_deleted_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=True)
            ev = self._events(sess, "model.answered")[0]
            path = sess.artifacts.root / f"{ev['payload']['response_ref']}.json"
            path.unlink()
            res = eng.replay(sid)
            self.assertFalse(res["ok"], "回答物件被删必须红（不是跳过）")
            self.assertTrue(any("取不到回答原文" in x for x in res["problems"]),
                            res["problems"])

    # ---- 六：旧账无 response_ref → 不追红，但列报告 ----
    def test_legacy_answer_without_ref_green_but_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=True)

            def mutate(ev):
                if ev["type"] == "model.answered":
                    return None
                return ev

            _rewrite_ledger(sess, mutate)
            res = eng.replay(sid)
            self.assertTrue(res["ok"], res["problems"])
            self.assertTrue(res["answers_without_ref"],
                            "旧账回答无留底必须列在报告里（不追红）")

    # ---- 七：replay-check 对 none → 不适用、绿、退出码 0 ----
    def test_replay_check_none_not_applicable_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._make(tmp, ctx=False)
            report = ctxmod.replay_check(sess)
            self.assertTrue(report["ok"], report["problems"])
            self.assertFalse(report["applicable"])
            self.assertIn("本单未启用上下文，无法检查装配面", report["boundary"])

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = climod.main(["--root", str(tmp / "run"), "replay-check", sid])
            out = buf.getvalue()
            self.assertEqual(code, 0, out)
            self.assertIn("不适用（本单未启用上下文）", out)
            self.assertIn("本单未启用上下文，无法检查装配面", out)
            last = json.loads(out.strip().splitlines()[-1])
            self.assertEqual(last["status"], "ok")
            self.assertFalse(last["detail"]["applicable"])


if __name__ == "__main__":
    unittest.main()
