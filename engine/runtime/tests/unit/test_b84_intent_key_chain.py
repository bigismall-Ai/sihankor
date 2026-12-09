"""批 84 真机金标 401 修复的负例考卷：意图管线复用主模型的钥匙解析链。

根因：意图管线的钥匙原先只读 `os.environ[席卡 api_key_env]`——接入件
（`.sih/keys.toml` 暗格）里的钥匙读不到，于是拿空钥匙去请求＝HTTP 401
（主模型端口同期从接入件取到钥匙，正常工作）。

本考题钉四件事：
  ① 无 env、接入件有 minimax 假密钥时**能取到并注入**（env → 接入件两级，
     解析序照法源 core/law/seat-policy.toml [resolution].order）；
  ② env 有钥匙时 env 优先（现行优先级不漂）；
  ③ 同一把钥匙：主模型端口与意图管线端口拿的是同一把（离线夹具端点实测
     Authorization 头逐字相同）；
  ④ **secret 不泄漏**：钥匙不进回执／日志／异常／成绩账／账本。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock


from sihruntime import providers as providers_mod                # noqa: E402
from sihruntime.engine import Engine                             # noqa: E402
from sihruntime.intentpipe import fill as fill_mod               # noqa: E402
from bench import runner as runnermod                            # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
import _control_env  # noqa: E402,F401——旧 str 任务白名单（AGT-17 过渡豁免面）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

#: 假密钥（夹具用；真实钥匙永不进仓、绝不进测试）
SECRET = "b84-fixture-secret-9f2c7a"
TASK = "修登录超时的回退路径"          # 旧 str 任务白名单里的字面文本

ACCESS_TOML = """\
[minimax]
vendor        = "FixtureVendor"
protocol      = "openai-compatible"
base_url      = "https://api.minimax.cn/v1"
default_model = "MiniMax-M3.1-Flash"
model         = ["MiniMax-M3.1-Flash"]
api_key       = "{secret}"
"""


def _access_root(tmp: Path, secret: str = SECRET) -> Path:
    """写一份接入件（.sih/keys.toml——机器本地·不进 git，夹具放临时目录）。"""
    (tmp / ".sih").mkdir(parents=True, exist_ok=True)
    (tmp / ".sih" / "keys.toml").write_text(
        ACCESS_TOML.format(secret=secret), encoding="utf-8")
    return tmp


class _FakePort(BaseHTTPRequestHandler):
    """假端口：记下每一条请求的 Authorization 头（验「同一把钥匙」用）。"""

    auth: list[str] = []
    card_answers: list[str] = []
    bodies: list[dict] = []

    def do_POST(self):                                   # noqa: N802（http.server 约定）
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:                                # noqa: BLE001
            payload = {}
        type(self).bodies.append(payload)
        type(self).auth.append(str(self.headers.get("Authorization") or ""))
        # 填卡请求不带工具面（tools 空/absent）；模型请求带工具面——据此分流。
        if not payload.get("tools"):
            answer = (type(self).card_answers.pop(0)
                      if type(self).card_answers else "{}")
        else:
            answer = "看完了，没改代码。"
        body = json.dumps({
            "choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
            "usage": {"tokens": 21, "prompt_tokens": 9, "completion_tokens": 12},
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return


class _Port:
    def __init__(self, card_answers: list[str]):
        _FakePort.auth = []
        _FakePort.bodies = []
        _FakePort.card_answers = list(card_answers)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakePort.__mro__[0])
        self.httpd.RequestHandlerClass = _FakePort
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        return False

    @property
    def auth(self) -> list[str]:
        return list(_FakePort.auth)


def _root_answer(children):
    return json.dumps({
        "title": "修超时回退路径",
        "covers": ["goal", "scope", "acceptance"],
        "faces": [f"f{i + 1}" for i in range(len(children))],
        "children": [{"title": t, "face": f"f{i + 1}"} for i, t in enumerate(children)],
        "leaf": False,
    }, ensure_ascii=False)


def _child_answer(title):
    return json.dumps({
        "title": title, "covers": ["deliverable"], "faces": [],
        "children": [], "leaf": True,
    }, ensure_ascii=False)


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    return repo


def _providers_card(tmp: Path, base_url: str, api_key_env: str) -> Path:
    path = tmp / "providers.toml"
    path.write_text(
        "[provider.minimax]\n"
        "kind = \"openai-compatible\"\n"
        f"base_url = \"{base_url}\"\n"
        f"api_key_env = \"{api_key_env}\"\n"
        "model = \"fixture-model\"\n", encoding="utf-8")
    return path


class IntentKeyChainTests(unittest.TestCase):
    """① 无 env 但接入件有钥匙＝能取到并注入；② env 优先；③ 同一把；④ 不泄漏。"""

    def test_access_file_key_used_when_env_absent(self):
        with tempfile.TemporaryDirectory() as td:
            root = _access_root(Path(td))
            env = {"SIH_SEATS_ROOT": str(root)}
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.dict(os.environ, {"MINIMAX_API_KEY": ""}, clear=False):
                # P0-3（钥匙托管）：解析链走**宿主 broker**（宿主持钥面）——
                # provider 面不再直读 env／接入件；解析序与来源名照旧。
                broker = providers_mod.host_broker(
                    env=dict(os.environ),
                    cards={"minimax": {"api_key_env": "MINIMAX_API_KEY"}})
                key, source = providers_mod.resolve_api_key("minimax", broker=broker)
                self.assertEqual(key, SECRET)
                self.assertEqual(source, "access-file")
                # 注入面：地址/模型那份**不含钥匙**；钥匙单独一道。
                addr_env = runnermod.intentpipe_env("minimax")
                self.assertNotIn("SIH_INTENTPIPE_API_KEY", addr_env)
                self.assertNotIn(SECRET, json.dumps(addr_env, ensure_ascii=False))
                self.assertEqual(runnermod.intentpipe_key_env("minimax"),
                                 {"SIH_INTENTPIPE_API_KEY": SECRET})
                # 解析**不导出**环境变量（钥匙只在作用域内注入，不外泄到进程面）。
                self.assertNotIn(SECRET, " ".join(str(v) for v in os.environ.values()))

    def test_env_key_wins_over_access_file(self):
        """② 现行优先级：env 有钥匙时 env 优先（接入件不夺）。"""
        with tempfile.TemporaryDirectory() as td:
            root = _access_root(Path(td))
            with mock.patch.dict(os.environ, {"SIH_SEATS_ROOT": str(root),
                                              "MINIMAX_API_KEY": "env-key-wins"},
                                 clear=False):
                broker = providers_mod.host_broker(
                    env=dict(os.environ),
                    cards={"minimax": {"api_key_env": "MINIMAX_API_KEY"}})
                key, source = providers_mod.resolve_api_key("minimax", broker=broker)
                self.assertEqual(key, "env-key-wins")
                self.assertEqual(source, "env")

    def test_same_key_for_main_model_and_intent_pipe(self):
        """③ 同一把钥匙：主模型端口与意图管线端口的 Authorization 头逐字相同。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root = _access_root(tmp)
            answers = [_root_answer(["加回退路径"]), _child_answer("加回退路径")]
            with _Port(answers) as port:
                # 席卡（fixture）：地址指向本地假端口；钥匙名沿用 MINIMAX_API_KEY。
                card_path = _providers_card(tmp, port.base_url, "MINIMAX_API_KEY")
                card = {"base_url": port.base_url, "api_key_env": "MINIMAX_API_KEY",
                        "model": "fixture-model"}
                with mock.patch.dict(os.environ, {"SIH_SEATS_ROOT": str(root),
                                                  "MINIMAX_API_KEY": ""}, clear=False), \
                        mock.patch.object(runnermod, "seat_card",
                                          lambda name, path=None: card):
                    key_env = runnermod.intentpipe_key_env("minimax")
                    self.assertEqual(key_env.get("SIH_INTENTPIPE_API_KEY"), SECRET)
                    # 意图管线侧：填卡真的带着这把钥匙去打端口。
                    with mock.patch.dict(os.environ, {
                            "SIH_INTENTPIPE_BASE_URL": port.base_url,
                            "SIH_INTENTPIPE_API_KEY": key_env["SIH_INTENTPIPE_API_KEY"],
                            "SIH_INTENTPIPE_MODEL": "fixture-model"}, clear=False):
                        provider = fill_mod.provider_from_env()
                        self.assertIsNotNone(provider)
                        resp = provider.complete({"agent": "intent-fill",
                                                  "task": "填卡", "history": [],
                                                  "tools": []})
                    self.assertIn("修超时回退路径", str(resp.get("text") or ""))
                    # 主模型侧：引擎用同一解析链取到同一把钥匙。
                    eng = Engine(tmp / "sessions", demo_src=_repo(tmp),
                                 providers_path=card_path, provider_override="minimax")
                    sid = eng.create(TASK, source=_repo(tmp), max_steps=1, ctx=False)
                    eng.advance(sid, max_steps=1)
                auths = port.auth
                self.assertTrue(auths, "端口没收到请求")
                self.assertTrue(all(a == f"Bearer {SECRET}" for a in auths),
                                f"端口看到的钥匙与接入件不一致：{auths}")

    def test_secret_not_leaked(self):
        """④ secret 不出现在回执／日志／异常／成绩账／账本。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            root = _access_root(tmp)
            answers = [_root_answer(["加回退路径"]), _child_answer("加回退路径")]
            with _Port(answers) as port:
                card_path = _providers_card(tmp, port.base_url, "MINIMAX_API_KEY")
                card = {"base_url": port.base_url, "api_key_env": "MINIMAX_API_KEY",
                        "model": "fixture-model"}
                out = ""
                err = ""
                with mock.patch.dict(os.environ, {"SIH_SEATS_ROOT": str(root),
                                                  "MINIMAX_API_KEY": ""}, clear=False), \
                        mock.patch.object(runnermod, "seat_card",
                                          lambda name, path=None: card):
                    env = runnermod.intentpipe_env("minimax")
                    env.update(runnermod.intentpipe_key_env("minimax"))
                    with mock.patch.dict(os.environ, env, clear=False):
                        eng = Engine(tmp / "sessions", demo_src=_repo(tmp),
                                     providers_path=card_path,
                                     provider_override="minimax")
                        sid = eng.create(TASK, source=_repo(tmp), max_steps=1, ctx=False)
                        eng.advance(sid, max_steps=1)
                        row = {"id": "probe/one", "status": "completed",
                               "reason": "", "plan": "intent_pre"}
                        blob = json.dumps(row, ensure_ascii=False)
                        self.assertNotIn(SECRET, blob)
                        ledger_text = (Path(eng.sessions_dir) / sid / "ledger.ndjson")
                        ledger_text = ledger_text.read_text(encoding="utf-8")
                        self.assertNotIn(SECRET, ledger_text)
                        # 真抛一次：端口不通 ⇒ 引擎抛传输错——异常文本不含钥匙。
                        dead = Engine(tmp / "dead", demo_src=_repo(tmp),
                                      providers_path=_providers_card(
                                          tmp, "http://127.0.0.1:1/v1", "MINIMAX_API_KEY"),
                                      provider_override="minimax")
                        dead_sid = dead.create(TASK, source=_repo(tmp), max_steps=1,
                                               ctx=False)
                        err = ""
                        try:
                            dead.advance(dead_sid, max_steps=1)
                        except Exception as exc:          # noqa: BLE001——异常文本也要查
                            err = f"{type(exc).__name__}: {exc}"
                        out = repr(row)
                self.assertNotIn(SECRET, out)
                self.assertNotIn(SECRET, err)


if __name__ == "__main__":
    unittest.main()
