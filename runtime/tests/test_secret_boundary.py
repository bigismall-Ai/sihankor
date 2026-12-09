"""P0-3 秘密边界与钥匙托管——考卷（先红后绿）。

覆盖（对着本单验收清单写）：
  一 派单工区钥匙清零：dispatch 的拷贝计划**不含** .sih/keys.toml（政策件清单里
    没有，禁拷表里也不许有）；工区里不存在钥匙文件。
  二 读侧私密路径拒绝：read_file／dump／expand／search／glob／symbol_search 读
    私密路径＝**拒**（不读、不返回），账上落 tool.rejected，且**只有规则号与长度
    档**（没有路径原文）。
  三 合法公开文件照常读（不许一刀切拒公开面）。
  四 工具结果含秘密 → 物件库与结果体只留占位符，**原文不进库**。
  五 broker 缺席／资格过期／资格撤销 → provider 调用**拒绝**（fail-closed，
    不回退裸读、不回退 env 直取）。
  六 代理侧只持短期资格：资格自述里没有钥匙材料；工区与代理环境里没有长期钥匙。
  七 判据缺段 fail-closed：读侧私密路径规则不在场 → 拒（不放行）。
  八 shell 与解释器读私密路径：P0-2 沙箱面（宿主私域禁读）＋工区无钥匙件。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p "test_secret_boundary.py" -v`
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

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))

import taskbook  # noqa: E402  py 面任务书（派单面）
# 待开口：taskbook 的函数级读面（dispatch／collect／cancel／runs 已有登记命令口，
# 本文件已改经 boot.call；其余 load_policy／append_run_event／load_runs／
# summarize_runs／dispatch 的假后端注入无命令口）——待设备开口
# 「可注入替身后端／可指定账路的命令口」。
from sihruntime import guard as rt_guard  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.keybroker import BrokerError, KeyBroker  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）

#: 私密路径＝席位薄政策声明的接入件落点（法源侧现读；代码零字面量）。
KEYS_REL = str((rt_guard.load_toml(rt_guard.SEATS_POLICY)[0].get("schema") or {})
               .get("keys_rel") or ".sih/keys.toml")

#: 工具结果里模拟的秘密原文（公开格式族；**测试夹具值**，不是真钥匙）。
FAKE_SECRET = "sk-abcdefghijklmnopqrstuvwx"


def _events(ledger: Ledger, kind: str) -> list[dict]:
    return [ev for ev in ledger.events if ev["type"] == kind]


class SecretBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()
        (self.work / "public.txt").write_text("公开文件内容\n", encoding="utf-8")
        (self.work / "secret_leak.py").write_text(
            f'KEY = "{FAKE_SECRET}"\n', encoding="utf-8")
        (self.work / KEYS_REL).parent.mkdir(parents=True, exist_ok=True)
        (self.work / KEYS_REL).write_text('[local]\napi_key = "sk-worktreefixture"\n',
                                          encoding="utf-8")
        self.ledger = Ledger(self.tmp / "ledger.ndjson")
        self.ledger.append("session.opened", {
            "task": "P0-3 秘密边界夹具", "plan": "recreate_loop", "arm": "D",
            "ctx_schema": "none"})
        self.artifacts = Artifacts(self.tmp / "artifacts")
        self.agents = {"builder": {"id": "builder", "tools": [
            "read_file", "dump", "expand", "search", "glob", "symbol_search",
            "shell", "write_file"], "budget": {"calls": 50, "tokens": 100000}}}

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _gateway(self, **kw) -> Gateway:
        return Gateway(self.ledger, self.artifacts, self.agents, self.work,
                       require_approval=False, **kw)

    # —— 一：派单工区钥匙清零 ——
    def test_01_dispatch_plan_has_no_keys_file(self):
        """政策件拷贝清单不含钥匙件；派单计划里也没有；工区里不出现钥匙文件。"""
        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        self.assertNotIn(KEYS_REL, [str(x) for x in (cfg.get("copy_local_files") or [])],
                         "政策件拷贝清单仍含钥匙件——钥匙不该进工区")
        plan = taskbook.plan_local_copies(cfg, REPO)
        self.assertNotIn(KEYS_REL, plan, "派单拷贝计划含钥匙件")
        # 真拷一遍到临时工区：钥匙文件不许落进去。
        wt = self.tmp / "wt"
        wt.mkdir()
        import shutil
        for rel in plan:
            src = REPO / rel
            dst = wt / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        self.assertFalse((wt / KEYS_REL).exists(),
                         "工区里出现了钥匙文件——秘密边界漏了")

    def test_01b_deny_list_is_declared(self):
        """禁拷表现读（法源侧声明，不是代码私设）＋ A 路口径（不发死令牌）。"""
        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        sb = dict(cfg.get("secret_boundary") or {})
        self.assertIn(KEYS_REL, [str(x) for x in (sb.get("deny_copy") or [])])
        self.assertTrue(str(sb.get("capability_env") or ""))
        # A 路：外部后端用自有凭据——**不注入**任何钥匙、不发不可兑换的死令牌。
        self.assertEqual(str(sb.get("route") or ""), "external-own-credentials")
        self.assertFalse(bool(sb.get("inject_capability")))

    # —— 二：读侧私密路径拒绝 ——
    def test_02_read_side_rejects_private_paths(self):
        gw = self._gateway()
        cases = [
            ("read_file", {"path": KEYS_REL}),
            ("dump", {"path": KEYS_REL}),
            ("expand", {"ref": KEYS_REL}),
            ("search", {"pattern": "api_key", "glob": KEYS_REL}),
            ("glob", {"pattern": KEYS_REL}),
            ("symbol_search", {"query": "api_key", "path_prefix": KEYS_REL}),
        ]
        for tool, args in cases:
            out = gw.invoke("builder", tool, dict(args), step="build")
            self.assertTrue(out.get("rejected"), f"{tool} 读私密路径没被拒：{out}")
            self.assertNotIn("api_key =", json.dumps(out, ensure_ascii=False),
                             "拒回执里漏了私密内容")
        rejects = _events(self.ledger, "tool.rejected")
        self.assertGreaterEqual(len(rejects), len(cases),
                                "读侧拒绝没落 tool.rejected")
        for ev in rejects:
            payload = ev.get("payload") or {}
            self.assertTrue(str(payload.get("rule") or ""), "拒因缺规则号")
            self.assertNotIn(KEYS_REL, json.dumps(payload, ensure_ascii=False),
                             "拒因里落了私密路径原文")

    def test_02b_rejection_carries_no_private_path(self):
        """整本账里没有私密路径原文（只规则号与长度档）。"""
        gw = self._gateway()
        gw.invoke("builder", "read_file", {"path": KEYS_REL}, step="build")
        raw = (self.tmp / "ledger.ndjson").read_text(encoding="utf-8")
        self.assertNotIn(KEYS_REL, raw, "账上落了私密路径原文")

    # —— 三：合法公开文件照常读 ——
    def test_03_public_file_reads_normally(self):
        gw = self._gateway()
        out = gw.invoke("builder", "read_file", {"path": "public.txt"}, step="build")
        self.assertFalse(out.get("rejected"), "公开文件被误拒")
        self.assertIn("公开文件内容", str(out.get("text") or ""))

    # —— 四：物件库不落秘密原文 ——
    def test_04_result_secret_is_redacted_in_artifact(self):
        gw = self._gateway()
        out = gw.invoke("builder", "search",
                        {"pattern": "sk-", "glob": "*.py"}, step="build")
        body = json.dumps(out, ensure_ascii=False)
        self.assertNotIn(FAKE_SECRET, body, "结果体里还留着秘密原文")
        self.assertIn("guard:redacted", body, "结果体没留占位符")
        returned = _events(self.ledger, "tool.returned")[-1]
        ref = str((returned.get("payload") or {}).get("out_hash") or "")
        stored = json.dumps(self.artifacts.get(ref), ensure_ascii=False)
        self.assertNotIn(FAKE_SECRET, stored, "物件库里落了秘密原文")
        self.assertIn("guard:redacted", stored, "物件库里没有占位符")

    # —— 五：broker 缺席／资格过期／撤销 → provider 调用拒 ——
    def test_05_provider_call_rejected_without_broker(self):
        gw = self._gateway()                      # broker 不在场
        with self.assertRaises(Reject):
            gw.provider_key("some-provider")

    def test_05b_expired_capability_rejected(self):
        broker = KeyBroker(keys={"p1": "sk-live-fixture"}, ttl_seconds=1,
                           clock=lambda: 1000.0)
        cap = broker.issue("builder", "p1", ttl_seconds=1)
        broker._clock = lambda: 1002.0            # 时间推进 → 资格过期
        gw = self._gateway(broker=broker, capability=cap.token)
        with self.assertRaises(Reject):
            gw.provider_key("p1")

    def test_05c_revoked_capability_rejected(self):
        broker = KeyBroker(keys={"p1": "sk-live-fixture"}, ttl_seconds=300)
        cap = broker.issue("builder", "p1")
        broker.revoke(cap.token, reason="夹具撤销")
        gw = self._gateway(broker=broker, capability=cap.token)
        with self.assertRaises(Reject):
            gw.provider_key("p1")

    def test_05d_valid_capability_resolves(self):
        broker = KeyBroker(keys={"p1": "sk-live-fixture"}, ttl_seconds=300)
        cap = broker.issue("builder", "p1")
        gw = self._gateway(broker=broker, capability=cap.token)
        self.assertEqual(gw.provider_key("p1"), "sk-live-fixture")

    def test_05e_broker_absent_cannot_issue(self):
        broker = KeyBroker(keys={}, ttl_seconds=300)
        with self.assertRaises(BrokerError):
            broker.issue("builder", "p1")

    # —— 六：代理侧只持短期资格 ——
    def test_06_capability_carries_no_key_material(self):
        broker = KeyBroker(keys={"p1": "sk-live-fixture"}, ttl_seconds=60)
        cap = broker.issue("builder", "p1")
        public = json.dumps(cap.public(), ensure_ascii=False)
        self.assertNotIn("sk-live-fixture", public, "资格自述里漏了钥匙原文")
        self.assertNotIn("sk-live-fixture", json.dumps(broker.audit(), ensure_ascii=False),
                         "审计里漏了钥匙原文")
        # 签发资格**不落盘**（代理工作区里不长出钥匙文件）。
        before = sorted(p.name for p in self.work.rglob("*"))
        broker.issue("builder", "p1")
        after = sorted(p.name for p in self.work.rglob("*"))
        self.assertEqual(before, after, "签发资格动了工作区文件")

    def test_06b_agent_env_has_no_long_lived_key(self):
        """代理子进程环境：无长期钥匙、**无死令牌**（A 路：外部后端用自有凭据）。"""
        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        sb = dict(cfg.get("secret_boundary") or {})
        env = taskbook.child_env(cfg, os.environ, keys={"p1": "sk-live-fixture"},
                                  backend="mcode-exec")
        self.assertNotIn("sk-live-fixture", json.dumps(env, ensure_ascii=False),
                         "代理环境里还留着长期钥匙")
        self.assertNotIn(str(sb.get("capability_env") or ""), env,
                         "代理环境里还留着不可兑换的死令牌")

    # —— 七：判据缺段 fail-closed ——
    def test_07_missing_private_path_rule_fails_closed(self):
        gw = self._gateway()
        guard = rt_guard.load(live_keys=())
        broken = guard.without("seat-local-path")     # 抽掉路径级规则
        gw._guard_obj = broken
        out = gw.invoke("builder", "read_file", {"path": KEYS_REL}, step="build")
        self.assertTrue(out.get("rejected"), "规则缺段却放行了")
        rejects = _events(self.ledger, "tool.rejected")
        self.assertTrue(rejects, "规则缺段没落 tool.rejected")

    # —— 八：shell/解释器面（P0-2 沙箱）＋工区无钥匙 ——
    def test_08_sandbox_denies_host_private_tree(self):
        """P0-2 沙箱面：宿主私域禁读（密钥件落点在宿主私域内）；工区里本就没有钥匙件。"""
        from sihruntime import shell_sandbox
        doc = shell_sandbox.load_policy()
        plan = shell_sandbox.build_plan(doc, workspace=self.work)
        text = json.dumps(plan, ensure_ascii=False, default=str)
        self.assertIn("deny file-read*", text, "沙箱面没有禁读子句")
        home_tree = str(Path.home().parent)
        self.assertIn(home_tree, text, "宿主私域不在禁读面里")


# —— 九：provider 真实调用走宿主 broker（本地假端点；零付费请求）——

#: 夹具钥匙（**测试值**，不是真钥匙）。
BROKER_KEY = "sk-brokerfixturekey0001"


class _FakeProviderEndpoint:
    """本地假 provider 端点：记下收到的请求头（测试夹具；**零付费请求**）。"""

    def __init__(self):
        self.seen: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802——BaseHTTPRequestHandler 的形
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                outer.seen.append({
                    "path": self.path,
                    "auth": self.headers.get("Authorization") or "",
                    "body": raw.decode("utf-8", "replace"),
                })
                payload = json.dumps({
                    "choices": [{"message": {"role": "assistant", "content": "ok"},
                                 "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1,
                              "total_tokens": 2}}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):  # noqa: ANN002——静音
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


PROVIDER_REQUEST = {"agent": "writer", "charter": "你是写手。", "task": "打个招呼。",
                    "turn": 1, "history": [], "tools": []}

#: 派单冒烟用的书（骨架十节齐——过 lint 硬闸；本单只证环境面）。
SMOKE_SPEC = """# p03 派单微批 · 施工图（mcode 任务书，2026-12-01）

> 你在 /tmp/p03-sandbox/repo-wt-p03（git worktree，基线 master，分支 law/p03）干活。
> 一句话目标：**证明派单子进程环境里没有宿主长期钥匙**。
> 用户裁定（2026-12-01）：「秘密只活在网关持有面。」
> 先读：py/taskbook.py、core/law/taskbook-policy.toml。

## 设计（定死，别另起）

1. 派单面：lint 硬闸 → 建场 → 异步起会话 → 落账 dispatched。
2. 环境面：子进程环境洗掉本仓自有的长期钥匙变量。

## 执行受阻协议

宿主闸挡解释器时：绕行命令 `uv run --no-project --python-preference only-system python3` 优先用。

## 考题（先红后绿，新测试件 runtime/tests/test_p03_probe.py）

先红：派单面把宿主钥匙带进子进程环境；修前实测红点＝子进程环境里有 MINIMAX_API_KEY。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests`；仓根 `python3 py/gates.py` 对照零回归。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: p03 派单微批`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""


class ProductionWiringTest(unittest.TestCase):
    """生产接线面：provider 真调用走 broker；读侧绕过全修；判据缺段 fail-closed。"""

    def setUp(self):
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()
        (self.work / "public.txt").write_text("公开文件内容\n", encoding="utf-8")
        self.ledger = Ledger(self.tmp / "ledger.ndjson")
        self.ledger.append("session.opened", {
            "task": "P0-3 生产接线夹具", "plan": "recreate_loop", "arm": "D",
            "ctx_schema": "none"})
        self.artifacts = Artifacts(self.tmp / "artifacts")
        self.agents = {"builder": {"id": "builder", "tools": [
            "read_file", "dump", "expand", "search", "glob", "symbol_search",
            "shell", "write_file"], "budget": {"calls": 50, "tokens": 100000}}}

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _gateway(self, **kw) -> Gateway:
        return Gateway(self.ledger, self.artifacts, self.agents, self.work,
                       require_approval=False, **kw)

    def _engine(self, providers_file: Path, broker=None):
        from sihruntime.engine import Engine
        return Engine(self.tmp, agents_path=RUNTIME / "agents" / "agents.go.toml",
                      providers_path=providers_file, broker=broker)

    # —— ① provider 真调用：钥匙来自宿主 broker ——
    def test_09_provider_call_takes_key_from_broker(self):
        """真实端口调用：请求头里的钥匙来自**宿主 broker**（provider 面不直读 env）。"""
        endpoint = _FakeProviderEndpoint()
        self.addCleanup(endpoint.close)
        providers_file = self.tmp / "providers.toml"
        providers_file.write_text(
            "[provider.fixture]\n"
            "kind = \"openai-compatible\"\n"
            f"base_url = \"{endpoint.base_url}\"\n"
            "api_key_env = \"\"\n"
            "model = \"fixture-model\"\n", encoding="utf-8")
        broker = KeyBroker(keys={"fixture": BROKER_KEY}, ttl_seconds=300)
        eng = self._engine(providers_file, broker=broker)
        prov = eng._provider({"provider": "fixture", "model": "fixture-model"})
        prov.complete(dict(PROVIDER_REQUEST))
        self.assertTrue(endpoint.seen, "假端点没收到请求")
        self.assertEqual(endpoint.seen[0]["auth"], f"Bearer {BROKER_KEY}",
                         "请求头里的钥匙不是 broker 那把")
        # 审计里只有令牌指纹与来源名，**没有钥匙原文**。
        self.assertNotIn(BROKER_KEY, json.dumps(broker.audit(), ensure_ascii=False))
        # 再经网关真跑一次（生产路径：网关 → 端口 → 网络出口）：**账上无原文**。
        gw = self._gateway()
        gw.model_call("builder", 1, prov, dict(PROVIDER_REQUEST))
        self.assertEqual(endpoint.seen[-1]["auth"], f"Bearer {BROKER_KEY}")
        raw = (self.tmp / "ledger.ndjson").read_text(encoding="utf-8")
        self.assertNotIn(BROKER_KEY, raw, "账上落了钥匙原文")
        self.assertNotIn(BROKER_KEY, json.dumps(endpoint.seen[-1]["body"]),
                         "请求体里落了钥匙原文（出网体不该带钥匙）")

    def test_09b_auth_provider_without_broker_is_key01(self):
        """需鉴权的 provider 缺 broker＝KEY-01 拒（fail-closed，不静默无钥匙）。"""
        from sihruntime.providers import ProviderError
        providers_file = self.tmp / "providers.toml"
        providers_file.write_text(
            "[provider.fixture]\n"
            "kind = \"openai-compatible\"\n"
            "base_url = \"http://127.0.0.1:1/v1\"\n"
            "api_key_env = \"\"\n"
            "model = \"fixture-model\"\n", encoding="utf-8")
        eng = self._engine(providers_file, broker=False)
        with self.assertRaises(ProviderError) as ctx:
            eng._provider({"provider": "fixture", "model": "fixture-model"})
        self.assertIn("KEY-01", str(ctx.exception))

    def test_09c_local_no_auth_provider_needs_no_broker(self):
        """显式 `auth = "none"` 的本地端口：无钥匙也放行（不发 Authorization 头）。"""
        from sihruntime.providers import probe_target
        providers_file = self.tmp / "providers.toml"
        providers_file.write_text(
            "[provider.local]\n"
            "kind = \"openai-compatible\"\n"
            "base_url = \"http://127.0.0.1:1/v1\"\n"
            "api_key_env = \"\"\n"
            "auth = \"none\"\n"
            "model = \"fixture-model\"\n", encoding="utf-8")
        eng = self._engine(providers_file, broker=False)
        prov = eng._provider({"provider": "local", "model": "fixture-model"})
        self.assertEqual(prov.api_key, "")
        _, headers, _, _ = probe_target(
            {"base_url": "http://127.0.0.1:1/v1", "auth": "none"},
            "fixture-model")
        self.assertNotIn("Authorization", headers)

    def test_09d_probe_target_without_broker_is_key01(self):
        """探针面也不许直读 env：缺 broker＝KEY-01 拒。"""
        from sihruntime.providers import ProviderError, probe_target
        row = {"base_url": "http://127.0.0.1:1/v1", "api_key_env": "SOME_KEY_ENV"}
        with self.assertRaises(ProviderError) as ctx:
            probe_target(row, "fixture-model", scope="fixture")
        self.assertIn("KEY-01", str(ctx.exception))

    def test_09e_probe_target_with_broker_carries_key(self):
        """探针面与端口面同一把钥匙（broker 取的同一处）。"""
        from sihruntime.providers import probe_target
        broker = KeyBroker(keys={"fixture": BROKER_KEY}, ttl_seconds=300)
        _, headers, _, _ = probe_target(
            {"base_url": "http://127.0.0.1:1/v1"}, "fixture-model",
            broker=broker, scope="fixture")
        self.assertEqual(headers.get("Authorization"), f"Bearer {BROKER_KEY}")

    # —— ② 读侧绕过全修 ——
    def test_10_read_side_bypass_forms_all_rejected(self):
        """同一落点的多种写法都拒：`.sih/./keys.toml`／`.sih//keys.toml`／软链别名。"""
        gw = self._gateway()
        (self.work / KEYS_REL).parent.mkdir(parents=True, exist_ok=True)
        (self.work / KEYS_REL).write_text('[a]\napi_key = "x"\n', encoding="utf-8")
        alias = self.work / "alias.toml"
        try:
            alias.symlink_to(self.work / KEYS_REL)
        except OSError:
            self.skipTest("本机不许建软链")
        cases = [
            ("read_file", {"path": ".sih/./keys.toml"}),
            ("read_file", {"path": ".sih//keys.toml"}),
            ("read_file", {"path": "alias.toml"}),
            ("dump", {"path": ".sih/./keys.toml"}),
            ("glob", {"pattern": "**/*.toml", "base": ".sih"}),
        ]
        for tool, args in cases:
            out = gw.invoke("builder", tool, dict(args), step="build")
            self.assertTrue(out.get("rejected"), f"{tool} {args} 没被拒：{out}")
        raw = (self.tmp / "ledger.ndjson").read_text(encoding="utf-8")
        self.assertNotIn("alias.toml", raw, "账上落了私密路径原文")

    def test_11_result_plane_redacts_private_path_names(self):
        """结果面（含 search/glob 的路径名）也脱敏：私密路径名不进结果与物件库。"""
        gw = self._gateway()
        (self.work / KEYS_REL).parent.mkdir(parents=True, exist_ok=True)
        (self.work / KEYS_REL).write_text('[a]\napi_key = "x"\n', encoding="utf-8")
        out = gw.invoke("builder", "search",
                        {"pattern": "api_key", "glob": "*.toml"}, step="build")
        body = json.dumps(out, ensure_ascii=False)
        self.assertNotIn(KEYS_REL, body, "结果体里留着私密路径名")
        self.assertIn("guard:redacted", body, "结果体没留占位符")
        returned = _events(self.ledger, "tool.returned")[-1]
        ref = str((returned.get("payload") or {}).get("out_hash") or "")
        stored = json.dumps(self.artifacts.get(ref), ensure_ascii=False)
        self.assertNotIn(KEYS_REL, stored, "物件库里留着私密路径名")

    # —— ③ 判据缺段 fail-closed ——
    def test_12_artifact_plane_missing_fails_closed(self):
        """物件库扫描面缺段＝拒（不许落未脱敏结果）。"""
        gw = self._gateway()
        guard = rt_guard.load(live_keys=())
        secrets = json.loads(rt_guard.canon(guard.secrets))
        secrets["schema"]["surface"] = [
            s for s in secrets["schema"]["surface"]
            if str(s.get("tool") or "") != "tool_result"]
        gw._guard_obj = rt_guard.Guard(
            secrets=secrets, secrets_text=rt_guard.canon(secrets),
            actions=guard.actions, actions_text=rt_guard.canon(guard.actions),
            cases=guard.cases, cases_text=rt_guard.canon(guard.cases),
            policy=guard.policy, live_keys=())
        with self.assertRaises(Reject) as ctx:
            gw.invoke("builder", "read_file", {"path": "public.txt"}, step="build")
        self.assertIn("GUARD-00", str(ctx.exception))
        rejects = _events(self.ledger, "tool.rejected")
        self.assertTrue(rejects, "缺段没落 tool.rejected")

    # —— ④ live-key 来源补接入件 ——
    def test_13_live_key_includes_access_file_value(self):
        """接入件（.sih/keys.toml）里的钥匙也进 live-key 面（解析态那把）。"""
        root = self.tmp / "seatroot"
        (root / ".sih").mkdir(parents=True)
        (root / ".sih" / "keys.toml").write_text(
            '[minimax]\napi_key = "sk-accessfilefixture"\n', encoding="utf-8")
        old = os.environ.get("SIH_SEATS_ROOT")
        os.environ["SIH_SEATS_ROOT"] = str(root)
        try:
            keys = rt_guard.live_keys_from_providers(env={})
        finally:
            if old is None:
                os.environ.pop("SIH_SEATS_ROOT", None)
            else:
                os.environ["SIH_SEATS_ROOT"] = old
        self.assertIn("sk-accessfilefixture", keys,
                      "接入件里的钥匙没进 live-key 面")

    # —— ⑤ 子进程环境清洗 ——
    def test_14_child_env_scrub_is_complete(self):
        """清洗面：provider 名录变量名＋SIH_API_KEY＋SIH_SEAT_*_API_KEY 族＋死令牌。"""
        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        base = {"MINIMAX_API_KEY": "sk-hostfixture", "SIH_API_KEY": "sk-hostfixture",
                "SIH_SEAT_MINIMAX_API_KEY": "sk-hostfixture",
                "SIH_CALL_CAPABILITY": "dead-token", "UNRELATED": "keep"}
        env = taskbook.child_env(cfg, base, backend="mcode-exec")
        for name in ("MINIMAX_API_KEY", "SIH_API_KEY", "SIH_SEAT_MINIMAX_API_KEY",
                     "SIH_CALL_CAPABILITY"):
            self.assertNotIn(name, env, f"{name} 没洗掉（代理环境里还留着）")
        self.assertEqual(env.get("UNRELATED"), "keep")

    def test_14b_backend_own_credentials_are_preserved(self):
        """后端在政策件里声明的自有凭据**不洗**（区分口径＝声明，不是猜）。"""
        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        sb = dict(cfg.get("secret_boundary") or {})
        sb["backend_own_env"] = {"mcode-exec": ["BACKEND_OWN_KEY"]}
        cfg = {**cfg, "secret_boundary": sb}
        base = {"BACKEND_OWN_KEY": "backend-own", "MINIMAX_API_KEY": "sk-hostfixture"}
        env = taskbook.child_env(cfg, base, backend="mcode-exec")
        self.assertEqual(env.get("BACKEND_OWN_KEY"), "backend-own",
                         "后端自有凭据被洗掉了——后端就登不上了")
        self.assertNotIn("MINIMAX_API_KEY", env)

    # —— ⑥ 真派单冒烟（本地假后端；零付费请求）——
    def test_15_taskbook_real_dispatch_smoke(self):
        """真派单：子进程真起来（本地假后端）——环境里没有宿主钥匙，工区无钥匙件。"""
        import subprocess as _subprocess
        import time as _time

        repo = self.tmp / "repo"
        (repo / "core" / "law").mkdir(parents=True)
        # 机器本地件不进 git（真机器上 .sih/ 就是这样）——拷不拷由派单面说了算。
        (repo / ".gitignore").write_text(".sih/\n", encoding="utf-8")
        for cmd in (["init", "-b", "master"], ["config", "user.email", "p03@example.com"],
                    ["config", "user.name", "p03"], ["add", "-A"],
                    ["commit", "--no-verify", "-m", "chore: 沙箱基线"]):
            _subprocess.run(["git", *cmd], cwd=str(repo), check=True,
                            capture_output=True, text=True)
        # 主检出在场的机器本地件（真机器上就是这份接入件）——**不许进工区**。
        (repo / ".sih").mkdir(parents=True)
        (repo / ".sih" / "keys.toml").write_text(
            '[local]\napi_key = "sk-worktreefixture"\n', encoding="utf-8")

        # 假后端：把子进程环境原样落到工区里（**零付费请求**）。
        script = self.tmp / "fake_backend.py"
        script.write_text(
            "import json, os\n"
            "from pathlib import Path\n"
            "cwd = Path(os.getcwd())\n"          # 子进程的 cwd ＝工区（派单面给的）
            "(cwd / 'child_env.json').write_text("
            "json.dumps(dict(os.environ), ensure_ascii=False), encoding='utf-8')\n"
            "print('fake backend started')\n", encoding="utf-8")

        # 后端政策件：真件副本，把 mcode-exec 换成上面的假后端（探活＝python --version）。
        rb_src = Path(taskbook.ROOT) / "core" / "law" / "redblue-tool.toml"
        rb_text = rb_src.read_text(encoding="utf-8")
        rb_text = rb_text.replace(
            'cmd = "mcode"\n'
            'args = ["exec", "--cwd", "{cwd}", "--permission", "{permission}", '
            '"--timeout", "{timeout}"]\nmodel_flag = "--model"',
            f'cmd = "{sys.executable}"\nargs = ["{script}", "{{cwd}}"]\nmodel_flag = ""')
        rb_text = rb_text.replace(
            'probe = { "mcode-exec" = ["mcode", "--version"], '
            '"zcode-prompt" = ["zcode", "version"] }',
            f'probe = {{ "mcode-exec" = ["{sys.executable}", "--version"], '
            f'"zcode-prompt" = ["zcode", "version"] }}')
        rb_file = self.tmp / "redblue-tool.toml"
        rb_file.write_text(rb_text, encoding="utf-8")

        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        cfg["backend_source"] = str(rb_file)
        policy = {**policy, "dispatch": cfg}
        spec = repo / "spec.md"
        spec.write_text(SMOKE_SPEC, encoding="utf-8")

        host_env = {"MINIMAX_API_KEY": "sk-hostfixture", "SIH_API_KEY": "sk-hostfixture",
                    "SIH_SEAT_MINIMAX_API_KEY": "sk-hostfixture",
                    "SIH_CALL_CAPABILITY": "dead-token"}
        old = {k: os.environ.get(k) for k in host_env}
        os.environ.update(host_env)
        try:
            res = taskbook.dispatch(spec, policy=policy, backend="mcode-exec",
                                     seat="g", repo_dir=repo,
                                     backend_policy_path=rb_file)
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.assertEqual(res["status"], "ok", res.get("detail"))
        wt = Path(res["detail"]["worktree"])
        self.assertTrue(wt.is_dir(), "工区没建起来")
        self.assertFalse((wt / ".sih" / "keys.toml").exists(),
                         "工区里出现了钥匙文件——钥匙没清零")
        env_file = wt / "child_env.json"
        for _ in range(200):
            if env_file.is_file():
                break
            _time.sleep(0.05)
        self.assertTrue(env_file.is_file(), "假后端没跑起来（命令没启动？）")
        child_env = json.loads(env_file.read_text(encoding="utf-8"))
        for name in ("MINIMAX_API_KEY", "SIH_API_KEY", "SIH_SEAT_MINIMAX_API_KEY",
                     "SIH_CALL_CAPABILITY"):
            self.assertNotIn(name, child_env, f"子进程环境里还留着 {name}")


if __name__ == "__main__":
    unittest.main()
