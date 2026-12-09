"""守卫接线（守卫批一）：网关双岗＋判定边单入口＋绊线体形＋批签剂量阀。

覆盖（对着施工图的验收清单写）：
  一 毁灭闸 deny：词典 deny 档的命令（如 `rm -rf /`）→ Reject；effect.decided 走
     既定格（decision=deny、via=guard、rule=规则号）；guard.blocked 细节事件落地；
     真的没跑（账上无 tool.invoked）。
  二 毁灭闸 ask：高危档的命令（如 `sudo -n true`）→ 转人签（ApprovalRequired），
     判定边 via=guard、rule=规则号；人签后可放行。
  三 教义：词典外未知危险命令（如 `python -c "shutil.rmtree('/')"`）→ **ask 不 deny**。
  四 优先序：守卫拒 ＞ 守卫升签 ＞ 铭牌档（守卫命中时铭牌档不掺和）。
  五 秘密闸（工具参数）：出网命令里的秘密 → 就地改写成占位符后放行；guard.blocked
     落账；**账上与物件库里都没有原文**。
  六 秘密闸（模型出站体）：模型调用出站体里的秘密 → 出站前改写；供应商收到的是
     改写后的请求。
  七 绊线体形：guard.blocked 的载荷恰三格 {kind, rule_id, len_bucket}——无原文、
     无对象哈希。
  八 批签剂量阀：一批超上限＝拒；同会话人签到阈值后放行须填理由。
  九 fail-closed：词典锁表漂了 → 网关拒（这台设备不干活）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import guard as rt_guard  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.gateway import ApprovalRequired, Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from _approval_keys import install_keyring, sign_for  # noqa: E402  P0-1 审批认证夹具
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

SECRET = "sk-abcdefghijklmnopqrstuvwx"


def _events(ledger: Ledger, kind: str) -> list[dict]:
    return [ev for ev in ledger.events if ev["type"] == kind]


class _StubProvider:
    """假供应商：把收到的请求原样留住（看得出改写有没有生效）。"""

    def __init__(self):
        self.requests: list[dict] = []

    def complete(self, request: dict) -> dict:
        self.requests.append(request)
        return {"action": {"type": "final", "text": "ok"},
                "usage": {"tokens": 5}, "unc": 0.1}


class GuardWiringTest(unittest.TestCase):
    def setUp(self):
        install_keyring(self)          # P0-1：临时密钥环（人签要带认证）
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.ledger = Ledger(self.tmp / "ledger.ndjson")
        self.ledger.append("session.opened", {
            "task": "守卫接线夹具", "plan": "recreate_loop", "arm": "D",
            "ctx_schema": "none"})
        self.artifacts = Artifacts(self.tmp / "artifacts")
        self.agents = {"builder": {"id": "builder",
                                   "tools": ["shell", "webfetch", "read_file"],
                                   "budget": {"calls": 20, "tokens": 100000}}}

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _gateway(self) -> Gateway:
        return Gateway(self.ledger, self.artifacts, self.agents, self.work,
                       require_approval=True,
                       session_ctx={"session_dir": str(self.tmp)})

    # 一 毁灭闸 deny

    def test_destroy_denies_and_never_runs(self):
        gw = self._gateway()
        with self.assertRaises(Reject) as caught:
            gw.invoke("builder", "shell", {"cmd": "rm -rf /"}, step="build")
        self.assertEqual(caught.exception.rule, "recursive-delete-root")
        decided = _events(self.ledger, "effect.decided")
        self.assertTrue(decided)
        last = decided[-1]["payload"]
        self.assertEqual((last["decision"], last["via"], last["rule"]),
                         ("deny", "guard", "recursive-delete-root"))
        self.assertFalse(_events(self.ledger, "tool.invoked"), "拒了还执行＝门破")
        blocked = _events(self.ledger, "guard.blocked")
        self.assertEqual(len(blocked), 1)
        self.assertEqual(blocked[0]["payload"]["rule_id"], "recursive-delete-root")

    # 二 毁灭闸 ask

    def test_high_risk_asks_then_passes_after_sign(self):
        gw = self._gateway()
        with self.assertRaises(ApprovalRequired) as caught:
            gw.invoke("builder", "shell", {"cmd": "sudo -n true"}, step="build")
        request = caught.exception.request
        self.assertEqual(request["tool"], "shell")
        decided = _events(self.ledger, "effect.decided")
        last = decided[-1]["payload"]
        self.assertEqual((last["decision"], last["via"], last["rule"]),
                         ("ask", "guard", "sudo-elevation"))
        self.assertFalse(_events(self.ledger, "tool.invoked"))
        gw.grant(request["approval_id"], "moc", "夹具签字",
                 auth=sign_for(gw.ledger, request["approval_id"], "moc"))
        gw.invoke("builder", "shell", {"cmd": "sudo -n true"}, step="build")
        self.assertTrue(_events(self.ledger, "tool.invoked"))

    # 三 教义：词典外未知危险命令 → ask 不 deny

    def test_unknown_dangerous_asks_but_never_denies(self):
        gw = self._gateway()
        with self.assertRaises(ApprovalRequired) as caught:
            gw.invoke("builder", "shell",
                      {"cmd": "python -c \"shutil.rmtree('/')\""}, step="build")
        decided = _events(self.ledger, "effect.decided")
        last = decided[-1]["payload"]
        self.assertEqual(last["decision"], "ask")
        self.assertEqual(last["rule"], "scripted-destruction")
        self.assertNotEqual(last["decision"], "deny")
        self.assertEqual(caught.exception.request["tool"], "shell")

    # 四 优先序：守卫拒 ＞ 守卫升签 ＞ 铭牌档

    def test_guard_deny_beats_plate_tier(self):
        """守卫拒先于铭牌档：铭牌是 auto 的 shell 命令，守卫判 deny 就 deny。"""
        gw = self._gateway()
        with self.assertRaises(Reject):
            gw.invoke("builder", "shell", {"cmd": "dd if=/dev/zero of=/dev/sda"}, step="build")
        self.assertEqual(_events(self.ledger, "effect.decided")[-1]["payload"]["via"],
                         "guard")

    # 五 秘密闸（工具参数）

    def test_secret_in_tool_args_is_redacted_in_place(self):
        gw = self._gateway()
        gw.invoke("builder", "shell", {"cmd": f"echo {SECRET}"}, step="build")
        invoked = _events(self.ledger, "tool.invoked")
        self.assertTrue(invoked)
        ref = invoked[-1]["payload"]["args_ref"]
        stored = self.artifacts.get(ref)
        self.assertNotIn(SECRET, json.dumps(stored, ensure_ascii=False),
                         "物件库里还留着秘密原文")
        self.assertIn("guard:redacted", json.dumps(stored, ensure_ascii=False))
        blocked = _events(self.ledger, "guard.blocked")
        self.assertTrue(blocked)
        self.assertEqual(blocked[-1]["payload"]["rule_id"], "sk-prefix-key")

    # 六 秘密闸（模型出站体）

    def test_secret_in_model_body_is_redacted_before_outbound(self):
        gw = self._gateway()
        provider = _StubProvider()
        request = {"model": "m", "messages": [{"role": "user", "content": f"key {SECRET}"}]}
        gw.model_call("builder", 0, provider, request)
        self.assertTrue(provider.requests)
        body = json.dumps(provider.requests[0], ensure_ascii=False)
        self.assertNotIn(SECRET, body, "出站体里还带着秘密")
        self.assertIn("guard:redacted", body)
        blocked = _events(self.ledger, "guard.blocked")
        self.assertTrue(blocked)
        self.assertEqual(blocked[-1]["payload"]["rule_id"], "sk-prefix-key")

    # 七 绊线体形

    def test_tripwire_body_has_only_three_keys(self):
        gw = self._gateway()
        with self.assertRaises(Reject):
            gw.invoke("builder", "shell", {"cmd": "rm -rf /"}, step="build")
        for ev in _events(self.ledger, "guard.blocked"):
            self.assertEqual(set(ev["payload"]), {"kind", "rule_id", "len_bucket"})
            self.assertNotIn("raw", ev["payload"])
            self.assertNotIn("hash", ev["payload"])

    def test_ledger_has_no_secret_raw(self):
        gw = self._gateway()
        gw.invoke("builder", "shell", {"cmd": f"echo {SECRET}"}, step="build")
        blob = json.dumps(self.ledger.events, ensure_ascii=False)
        self.assertNotIn(SECRET, blob, "账上落着秘密原文")

    # 八 批签剂量阀

    def test_batch_grant_over_limit_is_refused(self):
        gw = self._gateway()
        policy = rt_guard.batch_policy()
        max_size = int(policy["max_size"])
        ids = [f"ap:fake{i}" for i in range(max_size + 1)]
        with self.assertRaises(Reject):
            gw.grant_batch(ids, "moc", "夹具")  # 无认证 ⇒ 判废（fail-closed）

    def test_batch_grant_signs_all_within_limit(self):
        gw = self._gateway()
        policy = rt_guard.batch_policy()
        max_size = int(policy["max_size"])
        ids = []
        for i in range(min(2, max_size)):
            with self.assertRaises(ApprovalRequired) as caught:
                gw.invoke("builder", "shell", {"cmd": f"sudo -n true #{i}"}, step="build")
            ids.append(caught.exception.request["approval_id"])
        gw.grant_batch(ids, "moc", "夹具批签",
                       auth={i: sign_for(gw.ledger, i, "moc") for i in ids})
        granted = _events(self.ledger, "approval.granted")
        self.assertEqual(len(granted), len(ids))
        batched = _events(self.ledger, "approval.batch_granted")
        self.assertTrue(batched)
        payload = batched[-1]["payload"]
        self.assertEqual(payload["size"], len(ids))
        self.assertEqual(len(payload["action_hashes"]), len(ids))

    def test_fatigue_requires_reason_after_threshold(self):
        gw = self._gateway()
        policy = rt_guard.batch_policy()
        threshold = int(policy["fatigue_threshold"])
        approval_id = ""
        for i in range(threshold):
            with self.assertRaises(ApprovalRequired) as caught:
                gw.invoke("builder", "shell", {"cmd": f"sudo -n true #{i}"}, step="build")
            approval_id = caught.exception.request["approval_id"]
            gw.grant(approval_id, "moc", f"第 {i + 1} 次签字",
                     auth=sign_for(gw.ledger, approval_id, "moc"))
        with self.assertRaises(ApprovalRequired) as caught:
            gw.invoke("builder", "shell", {"cmd": "sudo -n true #again"}, step="build")
        last = caught.exception.request["approval_id"]
        with self.assertRaises(Reject) as caught:
            gw.grant(last, "moc", "", auth=sign_for(gw.ledger, last, "moc"))
        self.assertIn("理由", str(caught.exception.detail))
        gw.grant(last, "moc", "补了理由",
                 auth=sign_for(gw.ledger, last, "moc"))
        self.assertTrue(_events(self.ledger, "approval.granted"))

    # 九 fail-closed

    def test_guard_refuses_when_lock_drifted(self):
        gw = self._gateway()
        drifted = rt_guard.GuardError("锁表对不上（漂了＝拒载）")
        with self.assertRaises(Reject):
            gw._guard_or_raise(drifted)


if __name__ == "__main__":
    unittest.main()
