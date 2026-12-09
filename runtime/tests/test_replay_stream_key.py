"""replay --check 的 CTX-17 传输键豁免考题（bench 复核批，2026-12-04）。

病根（四题复核实锤：四会话逐轮 replay --check 全红 CTX-17，逐键 diff 唯一
差异键是 `stream`）：`_render_problems` 第三道按账上 request 重渲染用
`render_request` 纯函数——不带席卡的传输态（wire×stream）；流式席卡真发的
body 多一个 `"stream": true` 传输键 ⇒ 逐字节必不符 ⇒ 假红。messages／tools／
temperature 逐字节一致。

修法（内容级可复现口径）：重渲染 hash 不符时，双侧各剔除传输键（`stream`）
再比内容——仅传输参数不同＝绿；messages 内容不同＝照旧红（比对不放宽）。

考题：
  ① body 物件自洽地补上 `"stream": true`（重算 body_hash、改指新物件）→
     replay 绿——修前红「所见非所记」。
  ② body 内容改一个字（同样物件自洽）→ replay 照旧红——传输键豁免不放宽
     内容比对（承 test_ctx_body_hash 的负例一）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import engine as engine_mod  # noqa: E402
from sihruntime import providers  # noqa: E402
from sihruntime.canon import canonical_json  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import (  # noqa: E402
    ScriptedSelf, ScriptedVerifier, ScriptedWriter)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 传输键（与引擎 TRANSPORT_BODY_KEYS 同源；考题自报，防常量漂移无声）。
STREAM_KEY = "stream"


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
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "import unittest\n\nfrom calc import add\n\n\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n",
        encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本（含一个回归）")
    return repo


class RecordingProvider:
    """把真渲染器包在剧本演员外面（照 test_ctx_body_hash 先例）。"""

    name = "replay-stream-recording@1"

    def __init__(self, inner):
        self.inner = inner
        self.last_body = ""
        self.last_body_hash = ""
        self.renderer_version = ""

    def complete(self, request: dict) -> dict:
        built = providers.render_request(request, "m")
        self.last_body = built["body"]
        self.last_body_hash = built["body_hash"]
        self.renderer_version = built["renderer_version"]
        response = self.inner.complete(request)
        response["dropped_history"] = built["dropped_history"]
        response["history_total"] = built["history_total"]
        response["history_kept"] = built["history_kept"]
        response["reshaped"] = built["reshaped"]
        response["renderer_version"] = built["renderer_version"]
        return response


INNER = {"scripted-writer": ScriptedWriter,
         "scripted-verifier": ScriptedVerifier,
         "scripted-self": ScriptedSelf}


def _fake_make(name, **options):
    if name in INNER:
        return RecordingProvider(INNER[name]())
    raise providers.ProviderError(f"夹具不认的端口：{name}")


def _rewrite_ledger(sess, mutate):
    """逐事件改账（照 test_ctx_body_hash 先例：规范渲染整本重写）。"""
    path = sess.dir / "ledger.ndjson"
    tmp = path.with_suffix(".tmp")
    led = Ledger(tmp)
    for old in sess.ledger.events:
        new = mutate(old)
        led.append(new["type"], new["payload"])
    tmp.replace(path)


class _Session(unittest.TestCase):
    def _session(self, tmp: Path):
        eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
        with mock.patch.object(engine_mod, "make_provider", _fake_make):
            sid = eng.create("修复 add 函数", arm="C", ctx=True)
        return eng, eng.session(sid), sid

    def _forge_body(self, eng, sid, mutate_body):
        """把第一条 model.rendered 的 body 物件按 mutate_body 改写并自洽重算
        （body_hash／body_ref 同步改账——物件层自检必过，专测与 request 的绑定）。
        返回重开后的引擎（账已整本重写，须重取会话）。"""
        sess = eng.session(sid)
        ev = next(e for e in sess.ledger.events if e["type"] == "model.rendered")
        p = ev["payload"]
        obj = sess.artifacts.get(p["body_ref"])
        mutate_body(obj)
        forged_ref = sess.artifacts.put(obj)
        forged_hash = hashlib.sha256(
            canonical_json(obj).encode("utf-8")).hexdigest()
        key = (p["actor"], p["turn"])

        def mutate(e):
            if e["type"] == "model.rendered" and \
                    (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                e = json.loads(json.dumps(e))
                e["payload"]["body_ref"] = forged_ref
                e["payload"]["body_hash"] = forged_hash
            return e

        _rewrite_ledger(sess, mutate)
        return eng


class StreamOnlyDiffIsGreen(_Session):
    """① 仅 stream 不同 → replay 绿（修前：CTX-17「所见非所记」假红）。"""

    def test_stream_key_alone_keeps_replay_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._session(tmp)
            self.assertTrue(eng.replay(sid)["ok"], "夹具基线必须绿")

            def add_stream(obj):
                obj[STREAM_KEY] = True          # 流式席卡真发的形态

            eng2 = self._forge_body(eng, sid, add_stream)
            res = eng2.replay(sid)
            self.assertTrue(
                res["ok"],
                f"仅传输键 stream 不同必须绿：{res['problems']}")
            self.assertFalse(
                any("所见非所记" in p for p in res["problems"]),
                res["problems"])


class ContentDiffStillRed(_Session):
    """② messages 内容改一个字（物件自洽）→ 照旧红——豁免不放宽内容比对。"""

    def test_content_change_still_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._session(tmp)

            def touch_content(obj):
                obj["messages"][1]["content"] += "！"

            eng2 = self._forge_body(eng, sid, touch_content)
            res = eng2.replay(sid)
            self.assertFalse(res["ok"], "内容差异必须红")
            self.assertTrue(
                any("所见非所记" in p for p in res["problems"]),
                res["problems"])

    def test_stream_plus_content_change_still_red(self):
        """stream 在场＋内容也改 → 照旧红（剔除传输键后内容仍不等）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess, sid = self._session(tmp)

            def add_stream_and_touch(obj):
                obj[STREAM_KEY] = True
                obj["messages"][1]["content"] += "！"

            eng2 = self._forge_body(eng, sid, add_stream_and_touch)
            res = eng2.replay(sid)
            self.assertFalse(res["ok"], "内容差异必须红（stream 在场也不豁免）")
            self.assertTrue(
                any("所见非所记" in p for p in res["problems"]),
                res["problems"])


if __name__ == "__main__":
    unittest.main()
