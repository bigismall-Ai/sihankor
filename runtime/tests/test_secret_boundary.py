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
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))

import taskbook  # noqa: E402  py 面任务书（派单面）
from sihruntime import guard as rt_guard  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.keybroker import BrokerError, KeyBroker  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402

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
        """禁拷表现读（法源侧声明，不是代码私设）。"""
        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        sb = dict(cfg.get("secret_boundary") or {})
        self.assertIn(KEYS_REL, [str(x) for x in (sb.get("deny_copy") or [])])
        self.assertTrue(str(sb.get("capability_env") or ""))
        self.assertGreater(int(sb.get("capability_ttl_seconds") or 0), 0)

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
        """代理子进程环境：长期钥匙变量洗掉，只留短期资格变量。"""
        policy = taskbook.load_policy()
        cfg = dict(policy.get("dispatch") or {})
        sb = dict(cfg.get("secret_boundary") or {})
        env = taskbook.child_env(cfg, os.environ, keys={"p1": "sk-live-fixture"})
        self.assertNotIn("sk-live-fixture", json.dumps(env, ensure_ascii=False),
                         "代理环境里还留着长期钥匙")
        self.assertIn(str(sb.get("capability_env") or ""), env,
                      "代理环境里没有短期资格变量")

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


if __name__ == "__main__":
    unittest.main()
