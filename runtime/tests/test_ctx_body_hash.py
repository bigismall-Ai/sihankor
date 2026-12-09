"""批 2a：「所见即所哈希」推进到真正发出去的 HTTP body（CTX-17／CTX-03）。

批 1b 的 `payload_hash` 覆盖的是「交给 provider 的 request 对象」；provider 还会
二次拼装（消息封套、工具说明书、阶段提示、`history[-20:]` 截断、工具结果投影），
模型实际收到的字节更大。本件钉住三个契约：

  一 `OpenAICompatible.complete()` 把**最终 HTTP body 的规范 JSON**存进
     `last_body`，并算 `last_body_hash`（全宽 64 hex）；`renderer_version` 是
     TOOL_SCHEMAS＋阶段提示词＋消息形模板＋截断阈值的 16 hex 指纹；
  二 截断不静默：`history[-20:]` 真丢条目时响应带 `dropped_history`
     （数量＋被丢条目的 out_hash 列表）；工具结果丢字段带 `reshaped` 标；
  三 engine 把 body 入会话物件库、落配对事件 `model.rendered`（同 actor／step／turn），
     账上记 `body_hash／body_ref／renderer_version／dropped_history` 计数。
     事件面说明：网关在调用模型**之前**落 `model.requested`（预算须事前拦），
     那时 body 还不存在，而 `gateway.py` 不在批 2a 允许改动面——所以 body 面落成
     紧邻的配对事件，与 `model.requested` 合读即得完整请求面（`_render_problems` 同验）。

负例（每型必须红一次）：
  一 改 body 里一个字并重算 body_hash、改指新物件（物件与事件自洽）→ 红：按账上
     request 重渲染对不上（本批已能红；2B 的载荷校验会从另一侧再验）；
  二 历史真截面 `dropped_history` 却记 0 → 红（CTX-03 静默截断）；
  三 `renderer_version` 同输入两次稳定、改一个提示词常量即变（版本不撒谎）。
"""
from __future__ import annotations

import hashlib
import json
import re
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
    OpenAICompatible, ScriptedSelf, ScriptedVerifier, ScriptedWriter)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX16 = re.compile(r"^[0-9a-f]{16}$")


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
    """按原序重放账本并落回盘（哈希链自动重算），只供负例夹具改单条事件。"""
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


class RecordingProvider:
    """把真渲染器包在剧本演员外面：body 真渲染，行为仍确定性（离线、不花钱）。"""

    name = "recording@1"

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


INNER = {
    "scripted-writer": ScriptedWriter,
    "scripted-verifier": ScriptedVerifier,
    "scripted-self": ScriptedSelf,
}


def _fake_make(name, **options):
    if name in INNER:
        return RecordingProvider(INNER[name]())
    raise providers.ProviderError(f"夹具不认的端口：{name}")


def _rendered(sess) -> list[dict]:
    return [e for e in sess.ledger.events if e["type"] == "model.rendered"]


def _requested(sess) -> list[dict]:
    return [e for e in sess.ledger.events if e["type"] == "model.requested"]


def _history_entry(idx: int) -> dict:
    return {"tool": "read_file", "args": {"path": f"f{idx}.py"},
            "result": {"text": f"content {idx}"}, "out_hash": f"h{idx:02d}"}


class BodyHash(unittest.TestCase):
    """契约一＋三：body 入账、可重算、与 request 绑定。"""

    def _session(self, tmp: Path):
        eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
        with mock.patch.object(engine_mod, "make_provider", _fake_make):
            sid = eng.create("修复 add 函数", arm="C", ctx=True)
        return eng, eng.session(sid)

    def test_body_recorded_and_recomputes_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            rendered = _rendered(sess)
            self.assertTrue(rendered, "夹具没有 model.rendered 事件")
            self.assertEqual(len(rendered), len(_requested(sess)),
                             "每次模型调用都要有一条配对 body 账")
            current = providers.renderer_version()
            for ev in rendered:
                p = ev["payload"]
                self.assertRegex(p["body_hash"], HEX64, p["body_hash"])
                self.assertRegex(p["renderer_version"], HEX16, p["renderer_version"])
                self.assertEqual(p["renderer_version"], current,
                                 "同版渲染器指纹必须一致")
                self.assertEqual(p["dropped_history"], 0)
                self.assertEqual(p["dropped_out_hashes"], [])
                obj = sess.artifacts.get(p["body_ref"])
                self.assertEqual(
                    hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest(),
                    p["body_hash"], "账上 body_hash 必须等于物件重算")
                # 与 request 绑定：按账上原 request 重渲染，字节必须逐字相同。
                ctx_ev = next(e for e in sess.ledger.events
                              if e["type"] == "context.assembled"
                              and (e["payload"]["actor"], e["payload"]["step"],
                                   e["payload"]["turn"])
                              == (p["actor"], p["step"], p["turn"]))
                request = sess.artifacts.get(ctx_ev["payload"]["payload_ref"])
                rebuilt = providers.render_request(request, str(obj["model"]))
                self.assertEqual(rebuilt["body_hash"], p["body_hash"],
                                 "重渲染必须复现账上 body 指纹")
                self.assertEqual(rebuilt["body"], canonical_json(obj),
                                 "账上 body 物件就是当时发出去的字节")
            self.assertTrue(eng.replay(sess.dir.name)["ok"])

    def test_body_one_char_change_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = _rendered(sess)[0]
            p = ev["payload"]
            obj = sess.artifacts.get(p["body_ref"])
            obj["messages"][1]["content"] = obj["messages"][1]["content"] + "！"
            forged_ref = sess.artifacts.put(obj)      # 物件自洽：重算就过
            forged_hash = hashlib.sha256(
                canonical_json(obj).encode("utf-8")).hexdigest()
            self.assertEqual(sess.artifacts.get(forged_ref), obj,
                             "物件层自检须过（专测 body→request 的绑定）")
            key = (p["actor"], p["step"], p["turn"])

            def mutate(e):
                if e["type"] == "model.rendered" and \
                        (e["payload"].get("actor"), e["payload"].get("step"),
                         e["payload"].get("turn")) == key:
                    e = json.loads(json.dumps(e))
                    e["payload"]["body_ref"] = forged_ref
                    e["payload"]["body_hash"] = forged_hash
                return e

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            res = eng.replay(sess.dir.name)
            self.assertFalse(res["ok"], "改一个字的 body 必须红")
            self.assertTrue(any("重渲染" in x or "所见非所记" in x
                                for x in res["problems"]), res["problems"])

    def test_truncation_accounting_red_when_zero(self):
        """历史真截了却记 0：静默截断（CTX-03）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = _rendered(sess)[0]
            p = ev["payload"]
            key = (p["actor"], p["step"], p["turn"])

            def mutate(e):
                if e["type"] == "model.rendered" and \
                        (e["payload"].get("actor"), e["payload"].get("step"),
                         e["payload"].get("turn")) == key:
                    e = json.loads(json.dumps(e))
                    e["payload"].update({"history_total": 25, "history_kept": 20,
                                         "dropped_history": 0,
                                         "dropped_out_hashes": []})
                return e

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            res = eng.replay(sess.dir.name)
            self.assertFalse(res["ok"], "截断记 0 必须红")
            self.assertTrue(any("静默截断" in x for x in res["problems"]),
                            res["problems"])


class TruncationAndRenderer(unittest.TestCase):
    """契约二：provider 层就把截断／重塑说清楚。"""

    def test_history_window_drops_are_counted(self):
        history = [_history_entry(i) for i in range(25)]
        built = providers.render_request(
            {"agent": "writer", "charter": "c", "task": "t", "history": history,
             "tools": []}, "m")
        self.assertEqual(built["history_total"], 25)
        self.assertEqual(built["history_kept"], 20)
        self.assertEqual(built["dropped_history"]["count"], 5)
        self.assertEqual(built["dropped_history"]["out_hashes"],
                         [f"h{i:02d}" for i in range(5)])
        # 只有最近 20 条进消息（多出 system＋user 两条）
        self.assertEqual(len(built["payload"]["messages"]), 2 + 2 * 20)

    def test_reshaped_marker(self):
        history = [{"tool": "propose_patch", "args": {"path": "calc.py"},
                    "result": {"path": "calc.py", "kind": "replace", "changed": True,
                               "old_sha": "a", "new_sha": "b", "diff": "d",
                               "new_content": "整文件（不回灌）"},
                    "out_hash": "h1"}]
        built = providers.render_request(
            {"agent": "writer", "charter": "c", "task": "t", "history": history,
             "tools": []}, "m")
        self.assertTrue(built["reshaped"], "丢了 new_content 必须标重塑")
        self.assertNotIn("new_content", built["body"])

        clean = [{"tool": "report_verdict", "args": {},
                  "result": {"verdict": "pass", "reason": "ok"}, "out_hash": "h2"}]
        built = providers.render_request(
            {"agent": "verifier", "charter": "c", "task": "t", "history": clean,
             "tools": []}, "m")
        self.assertFalse(built["reshaped"], "原样回灌不该标重塑")

    def test_complete_exposes_body_and_wire_bytes(self):
        seen = {}

        def fake(url, headers, payload, timeout=120):
            seen["payload"] = payload
            return {"choices": [{"message": {"content": "done"}}],
                    "usage": {"total_tokens": 3}}

        provider = OpenAICompatible("http://x/v1", "k", "m", transport=fake)
        request = {"agent": "w", "charter": "c", "task": "t",
                   "history": [], "tools": []}
        provider.complete(request)
        first = (provider.last_body, provider.last_body_hash,
                 provider.renderer_version)
        self.assertRegex(first[1], HEX64)
        self.assertRegex(first[2], HEX16)
        # transport 收到的 payload 按 _http_json 的规范序列化＝被哈希的字节
        self.assertEqual(json.dumps(seen["payload"], ensure_ascii=False, sort_keys=True),
                         first[0])
        self.assertEqual(hashlib.sha256(first[0].encode("utf-8")).hexdigest(), first[1])
        # 同一输入两次：body 与版本都稳定
        provider.complete(request)
        self.assertEqual((provider.last_body, provider.last_body_hash,
                          provider.renderer_version), first)
        # 返回响应仍带原接口，另加截断／重塑标
        self.assertIn("action", provider.complete(request))

    def test_http_json_sends_canonical_bytes(self):
        """真发出去的字节＝账上 last_body 的同一套规范序列化（sort_keys）。"""
        captured = {}

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self):
                return b'{"choices": [{"message": {"content": "ok"}}]}'

        def fake_urlopen(req, timeout=0):
            captured["data"] = req.data
            return FakeResp()

        payload = {"b": 1, "a": [2, 3]}
        with mock.patch("urllib.request.urlopen", fake_urlopen):
            providers._http_json("http://x", {}, payload)
        self.assertEqual(captured["data"],
                         json.dumps(payload, ensure_ascii=False,
                                    sort_keys=True).encode("utf-8"))

    def test_renderer_version_stable_and_prompt_sensitive(self):
        self.assertRegex(providers.renderer_version(), HEX16)
        self.assertEqual(providers.renderer_version(), providers.renderer_version())
        base = providers.renderer_version()
        with mock.patch.object(providers, "PROMPT_STEP_VERIFY",
                               providers.PROMPT_STEP_VERIFY + "（改一个字）"):
            self.assertNotEqual(providers.renderer_version(), base,
                                "改提示词常量必须换版本")
        with mock.patch.dict(providers.TOOL_SCHEMAS["read_file"],
                             {"description": "改过的说明书"}):
            self.assertNotEqual(providers.renderer_version(), base,
                                "改工具说明书必须换版本")
        self.assertEqual(providers.renderer_version(), base, "补丁退出后必须复原")


if __name__ == "__main__":
    unittest.main()
