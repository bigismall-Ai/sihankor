"""P0-1 审批认证——考题（先红后绿）。

红＝当前 `by` 自报即可批准（无 auth 也能签）。
绿＝执行前拒绝冒名签；审计分子只认真实授权。

七道必考（裁定原话逐条落成用例）：
  1. 无 auth／空 auth：执行前拒绝，副作用未发生。
  2. 伪造 by＋伪造 auth：拒绝。
  3. 有效 auth：批准并恢复。
  4. auth 绑定另一 approval_id 或另一 action_hash：拒绝。
  5. 重放同一 auth：拒绝。
  6. 旧账缺 auth：审计记 bad_signer，不进 covered_packet 分子。
  7. CLI 旧路径无认证参数：fail-closed。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import approval_auth  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.exec_audit import audit_session, load_signers  # noqa: E402
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

PY = sys.executable


def _agents_toml() -> str:
    return """[[agent]]
name = "writer"
role = "写手"
provider = "test"
model = "test-model"

[[agent]]
name = "judge"
role = "判官"
provider = "test"
model = "test-model"
"""


class AuthBase(unittest.TestCase):
    """共用家当：一个临时密钥环＋一把「moc」的钥匙。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="p01auth-"))
        self.keys = self.tmp / "keys.toml"
        entry, _ = approval_auth.new_key("moc", kid="moc-1",
                                         keyring_path=self.keys)
        self.entry = entry
        patcher = mock.patch.dict(os.environ,
                                  {approval_auth.keyring_env(): str(self.keys)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 家当：账本＋网关（不跑模型）----
    AGENTS = {"builder": {"id": "builder", "tools": ["shell"],
                          "budget": {"calls": 20, "tokens": 100000}}}

    def _ledger(self):
        lp = self.tmp / "ledger.ndjson"
        led = Ledger(lp)
        led.append("session.opened", {
            "approval_auth": approval_auth.auth_version(),
            "approval_nonce": "n0ncen0ncen0nce",
            "exec_schema": "exec@2:" + sha16(canonical_json({})),
            "task": "P0-1 夹具", "plan": "", "arm": "D", "ctx_schema": "none",
            "require_sign_for_effects": False,
        })
        return led

    def _gateway(self, ledger=None):
        led = ledger if ledger is not None else self._ledger()
        gw = Gateway(led, Artifacts(self.tmp / "art"), dict(self.AGENTS),
                     self.tmp / "work", approval_keys=self.keys)
        return gw

    def _ask(self, gw, cmd="sudo -n true"):
        """请签一件（落 approval.requested 并抛 ApprovalRequired）。"""
        from sihruntime.gateway import ApprovalRequired
        with self.assertRaises(ApprovalRequired) as ctx:
            gw.invoke("builder", "shell", {"cmd": cmd}, step="build")
        req = ctx.exception.request
        return str(req["approval_id"]), str(req["action_hash"])

    def _engine_session(self):
        """手工造一节会话（开档＋一件待批）——不跑模型。"""
        eng = Engine(self.tmp / "run")
        sid = "sess-manual"
        sdir = eng.sessions_dir / sid
        sdir.mkdir(parents=True, exist_ok=True)
        led = Ledger(sdir / "ledger.ndjson")
        led.append("session.opened", {
            "approval_auth": approval_auth.auth_version(),
            "approval_nonce": "n0ncen0ncen0nce",
            "exec_schema": "exec@2:" + sha16(canonical_json({})),
            "task": "P0-1 夹具", "plan": "", "arm": "D", "ctx_schema": "none",
            "require_sign_for_effects": False,
        })
        led.append("approval.requested", {
            "approval_id": "ap:manual1", "action_hash": "h-manual",
            "actor": "builder", "tool": "shell", "args": {"cmd": "sudo -n true"},
            "args_digest": sha16("{}")})
        return eng, sid


class TestNoAuth(AuthBase):
    """考题 1：无 auth／空 auth ⇒ 执行前拒绝，副作用未发生。"""

    def test_grant_without_auth_rejected(self):
        gw = self._gateway()
        aid, _ = self._ask(gw)
        with self.assertRaises(Reject) as ctx:
            gw.grant(aid, "moc", "我同意")
        self.assertIn("认证", str(ctx.exception))
        # 账上不得有批准事件。
        self.assertEqual([e for e in gw.ledger.events
                          if e["type"] == "approval.granted"], [])

    def test_empty_auth_rejected(self):
        gw = self._gateway()
        aid, _ = self._ask(gw)
        with self.assertRaises(Reject):
            gw.grant(aid, "moc", "我同意", auth={})
        self.assertEqual([e for e in gw.ledger.events
                          if e["type"] == "approval.granted"], [])

    def test_engine_approve_without_auth_no_event_no_resume(self):
        """执行前拒绝：批准事件不落、会话不恢复（副作用未发生）。"""
        eng, sid = self._engine_session()
        before = len(eng.session(sid).ledger.events)
        with self.assertRaises(Reject) as ctx:
            eng.approve(sid, "ap:manual1", "moc", "我同意")
        self.assertIn("认证", str(ctx.exception))
        after = eng.session(sid).ledger.events
        # 一个字节都不许多（没落批准事件，也没续跑）。
        self.assertEqual(len(after), before)
        self.assertEqual([e for e in after
                          if e["type"] == "approval.granted"], [])


class TestForged(AuthBase):
    """考题 2：伪造 by＋伪造 auth ⇒ 拒绝。"""

    def test_forged_by_and_forged_auth_rejected(self):
        gw = self._gateway()
        aid, ah = self._ask(gw)
        forged = {
            "v": approval_auth.auth_version(),
            "alg": approval_auth.auth_alg(),
            "kid": "moc-1",
            "owner": "moc",
            "approval_id": aid,
            "action_hash": ah,
            "nonce": "n0ncen0ncen0nce",
            "receipt": "deadbeefdeadbeef",
            "issued_at": "2026-12-01T00:00:00Z",
            "sig": "00" * 32,
        }
        with self.assertRaises(Reject) as ctx:
            gw.grant(aid, "moc", "我同意", auth=forged)
        self.assertIn("签名", str(ctx.exception))
        self.assertEqual([e for e in gw.ledger.events
                          if e["type"] == "approval.granted"], [])

    def test_by_name_mismatch_rejected(self):
        """落款人不是钥匙主人 ⇒ 拒绝（名字对不上就签不了）。"""
        gw = self._gateway()
        aid, ah = self._ask(gw)
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        with self.assertRaises(Reject) as ctx:
            gw.grant(aid, "冒名者", "我同意", auth=auth)
        self.assertIn("主人", str(ctx.exception))

    def test_auto_by_cannot_enter_human_channel(self):
        """自动放行 by=auto 永不冒充人签（走 control 分账）。"""
        gw = self._gateway()
        aid, ah = self._ask(gw)
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        with self.assertRaises(Reject):
            gw.grant(aid, "auto", "自动", auth=auth)
        self.assertEqual([e for e in gw.ledger.events
                          if e["type"] == "approval.granted"], [])


class TestValid(AuthBase):
    """考题 3：有效 auth ⇒ 批准并恢复。"""

    def test_valid_auth_grants(self):
        gw = self._gateway()
        aid, ah = self._ask(gw)
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        ev = gw.grant(aid, "moc", "我同意", auth=auth)
        self.assertEqual(ev["payload"]["by"], "moc")
        self.assertEqual(ev["payload"]["auth"]["kid"], "moc-1")
        self.assertEqual(ev["payload"]["auth"]["approval_id"], aid)
        # 待批清空（批准确实生效）。
        self.assertEqual(gw.pending_approvals(), [])

    def test_valid_auth_resumes_session(self):
        """批准并恢复：批准事件落了（批准确实生效，会话可续跑）。"""
        eng, sid = self._engine_session()
        auth = approval_auth.make_auth(
            approval_id="ap:manual1", action_hash="h-manual",
            nonce="n0ncen0ncen0nce", owner="moc", kid="moc-1",
            secret=self.entry.secret)
        eng.approve(sid, "ap:manual1", "moc", "我同意", resume=False, auth=auth)
        granted = [e for e in eng.session(sid).ledger.events
                   if e["type"] == "approval.granted"]
        self.assertEqual(len(granted), 1)
        self.assertEqual(granted[0]["payload"]["auth"]["owner"], "moc")


class TestBinding(AuthBase):
    """考题 4：auth 绑的是另一件／另一个动作 ⇒ 拒绝。"""

    def test_auth_bound_to_other_approval_id(self):
        gw = self._gateway()
        aid, ah = self._ask(gw, "sudo -n true #a")
        other, other_ah = self._ask(gw, "sudo -n true #b")
        auth = approval_auth.make_auth(
            approval_id=other, action_hash=other_ah,
            nonce="n0ncen0ncen0nce", owner="moc", kid="moc-1",
            secret=self.entry.secret)
        with self.assertRaises(Reject) as ctx:
            gw.grant(aid, "moc", "我同意", auth=auth)
        self.assertIn("另一件", str(ctx.exception))
        self.assertEqual([e for e in gw.ledger.events
                          if e["type"] == "approval.granted"], [])

    def test_auth_bound_to_other_action_hash(self):
        gw = self._gateway()
        aid, ah = self._ask(gw, "sudo -n true #a")
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash="0" * 64,
            nonce="n0ncen0ncen0nce", owner="moc", kid="moc-1",
            secret=self.entry.secret)
        with self.assertRaises(Reject) as ctx:
            gw.grant(aid, "moc", "我同意", auth=auth)
        self.assertIn("另一个动作", str(ctx.exception))

    def test_auth_bound_to_other_session_nonce(self):
        """跨会话冒用：nonce 不合 ⇒ 拒。"""
        gw = self._gateway()
        aid, ah = self._ask(gw)
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="othernonce000000",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        with self.assertRaises(Reject) as ctx:
            gw.grant(aid, "moc", "我同意", auth=auth)
        self.assertIn("会话", str(ctx.exception))


class TestReplay(AuthBase):
    """考题 5：重放同一 auth ⇒ 拒绝。"""

    def test_replay_same_auth_rejected(self):
        gw = self._gateway()
        aid, ah = self._ask(gw)
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        gw.grant(aid, "moc", "我同意", auth=auth)
        with self.assertRaises(Reject) as ctx:
            gw.grant(aid, "moc", "再签一次", auth=auth)
        self.assertIn("重放", str(ctx.exception))
        self.assertEqual(len([e for e in gw.ledger.events
                               if e["type"] == "approval.granted"]), 1)

    def test_replay_receipt_with_other_id_rejected(self):
        """换一件用旧回执 ⇒ 仍拒（回执一次性）。"""
        gw = self._gateway()
        aid, ah = self._ask(gw, "sudo -n true #a")
        aid2, ah2 = self._ask(gw, "sudo -n true #b")
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        gw.grant(aid, "moc", "我同意", auth=auth)
        replay = dict(auth)
        replay["approval_id"] = aid2
        replay["action_hash"] = ah2
        # 改了绑定＝签名失效（先被签名抓住）。
        with self.assertRaises(Reject):
            gw.grant(aid2, "moc", "再签", auth=replay)
        self.assertEqual(len([e for e in gw.ledger.events
                               if e["type"] == "approval.granted"]), 1)


class TestAuditMolecule(AuthBase):
    """考题 6：旧账缺 auth ⇒ 审计记 bad_signer，不进 covered_packet 分子。"""

    def _events(self, granted_payload: dict) -> list[dict]:
        return [
            {"type": "session.opened", "t": 0, "payload": {
                "approval_auth": approval_auth.auth_version(),
                "approval_nonce": "n0ncen0ncen0nce",
                "exec_schema": "exec@2:" + sha16(canonical_json({})),
                "require_sign_for_effects": False}},
            {"type": "effect.decided", "t": 1, "payload": {
                "actor": "writer", "tool": "run_tests", "decision": "ask",
                "via": "packet", "approval_id": "ap:h", "args_hash": "h",
                "turn": 1, "step": "s1"}},
            {"type": "approval.requested", "t": 2, "payload": {
                "approval_id": "ap:h", "action_hash": "h", "actor": "writer",
                "tool": "run_tests", "args": {}, "args_digest": "d"}},
            {"type": "approval.granted", "t": 3, "payload": granted_payload},
            {"type": "tool.invoked", "t": 4, "payload": {
                "tool": "run_tests", "args_hash": "h", "effect": True,
                "risk": "packet", "plate_sha16": "0" * 16}},
            {"type": "effect.decided", "t": 5, "payload": {
                "actor": "writer", "tool": "run_tests", "decision": "allow",
                "via": "packet", "approval_id": "ap:h", "args_hash": "h",
                "turn": 1, "step": "s1"}},
        ]

    def test_missing_auth_not_in_molecule(self):
        row = audit_session("s1", self._events(
            {"approval_id": "ap:h", "action_hash": "h", "by": "moc",
             "reason": "旧账"}),
            signers=load_signers(None), approval_keys=self.keys)
        self.assertEqual(row["covered_packet"]["signed"], 0)
        self.assertEqual(row["_bad_signer"], 1)

    def test_valid_auth_in_molecule(self):
        auth = approval_auth.make_auth(
            approval_id="ap:h", action_hash="h", nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        row = audit_session("s1", self._events(
            {"approval_id": "ap:h", "action_hash": "h", "by": "moc",
             "reason": "签了", "auth": auth}),
            signers=load_signers(None), approval_keys=self.keys)
        self.assertEqual(row["covered_packet"]["signed"], 1)
        self.assertEqual(row["_bad_signer"], 0)

    def test_forged_auth_not_in_molecule(self):
        """签了但认证验不过 ⇒ 不进分子（记 bad_signer）。"""
        auth = approval_auth.make_auth(
            approval_id="ap:h", action_hash="h", nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        auth["sig"] = "00" * 32
        row = audit_session("s1", self._events(
            {"approval_id": "ap:h", "action_hash": "h", "by": "moc",
             "reason": "签了", "auth": auth}),
            signers=load_signers(None), approval_keys=self.keys)
        self.assertEqual(row["covered_packet"]["signed"], 0)
        self.assertEqual(row["_bad_signer"], 1)

    def test_legacy_session_classification_unchanged(self):
        """旧账（开档没有认证标记）按旧口径读——历史分类不动。"""
        events = self._events({"approval_id": "ap:h", "action_hash": "h",
                               "by": "moc", "reason": "旧账"})
        events[0]["payload"].pop("approval_auth")
        row = audit_session("s1", events, signers=load_signers(None),
                            approval_keys=self.keys)
        self.assertEqual(row["covered_packet"]["signed"], 1)
        self.assertEqual(row["_bad_signer"], 0)


class TestPolicyFailClosed(AuthBase):
    """考题 8（法面收口）：缺政策／坏政策 ⇒ fail-closed（不许降级、不许猜）。"""

    def _broken_policy(self, body: str) -> Path:
        """写一份坏政策件（缺段／坏值），返回路径。"""
        bad = self.tmp / "bad-policy.toml"
        bad.write_text(body, encoding="utf-8")
        return bad

    def _good_policy(self) -> str:
        return approval_auth.POLICY_FILE.read_text(encoding="utf-8")

    def test_missing_policy_blocks_grant(self):
        """政策件缺件 ⇒ 执行前拒签（且不落批准事件）。"""
        gw = self._gateway()
        aid, ah = self._ask(gw)
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        missing = self.tmp / "no-such-policy.toml"
        with mock.patch.object(approval_auth, "POLICY_FILE", missing):
            with self.assertRaises(Reject) as ctx:
                gw.grant(aid, "moc", "我同意", auth=auth)
        self.assertIn("认证", str(ctx.exception))
        self.assertEqual([e for e in gw.ledger.events
                          if e["type"] == "approval.granted"], [])

    def test_broken_policy_blocks_grant(self):
        """政策件坏件（缺 [replay] 段）⇒ 执行前拒签。"""
        gw = self._gateway()
        aid, ah = self._ask(gw)
        auth = approval_auth.make_auth(
            approval_id=aid, action_hash=ah, nonce="n0ncen0ncen0nce",
            owner="moc", kid="moc-1", secret=self.entry.secret)
        body = self._good_policy().split("[replay]")[0]
        bad = self._broken_policy(body)
        with mock.patch.object(approval_auth, "POLICY_FILE", bad):
            with self.assertRaises(Reject) as ctx:
                gw.grant(aid, "moc", "我同意", auth=auth)
        self.assertIn("认证", str(ctx.exception))
        self.assertEqual([e for e in gw.ledger.events
                          if e["type"] == "approval.granted"], [])

    def test_missing_policy_blocks_minting(self):
        """政策件缺件 ⇒ 签发面也发不出回执（不许私造回执）。"""
        gw = self._gateway()
        aid, _ = self._ask(gw)
        missing = self.tmp / "no-such-policy.toml"
        with mock.patch.object(approval_auth, "POLICY_FILE", missing):
            with self.assertRaises(approval_auth.AuthError):
                approval_auth.sign_pending(gw.ledger, aid, "moc")

    def test_broken_policy_not_in_audit_molecule(self):
        """政策件坏件 ⇒ 审计不进分子（fail-closed，不许当已签）。"""
        events = [
            {"type": "session.opened", "t": 0, "payload": {
                "approval_auth": approval_auth.auth_version(),
                "approval_nonce": "n0ncen0ncen0nce",
                "exec_schema": "exec@2:" + sha16(canonical_json({})),
                "require_sign_for_effects": False}},
            {"type": "effect.decided", "t": 1, "payload": {
                "actor": "writer", "tool": "run_tests", "decision": "ask",
                "via": "packet", "approval_id": "ap:h", "args_hash": "h",
                "turn": 1, "step": "s1"}},
            {"type": "approval.requested", "t": 2, "payload": {
                "approval_id": "ap:h", "action_hash": "h", "actor": "writer",
                "tool": "run_tests", "args": {}, "args_digest": "d"}},
            {"type": "approval.granted", "t": 3, "payload": {
                "approval_id": "ap:h", "action_hash": "h", "by": "moc",
                "reason": "签了", "auth": {
                    "v": approval_auth.auth_version(),
                    "alg": approval_auth.auth_alg(),
                    "kid": "moc-1", "owner": "moc",
                    "approval_id": "ap:h", "action_hash": "h",
                    "nonce": "n0ncen0ncen0nce", "receipt": "abc123",
                    "issued_at": "2026-12-01T00:00:00Z", "sig": "00" * 32}}},
            {"type": "tool.invoked", "t": 4, "payload": {
                "tool": "run_tests", "args_hash": "h", "effect": True,
                "risk": "packet", "plate_sha16": "0" * 16}},
            {"type": "effect.decided", "t": 5, "payload": {
                "actor": "writer", "tool": "run_tests", "decision": "allow",
                "via": "packet", "approval_id": "ap:h", "args_hash": "h",
                "turn": 1, "step": "s1"}},
        ]
        bad = self._broken_policy(self._good_policy().split("[replay]")[0])
        with mock.patch.object(approval_auth, "POLICY_FILE", bad):
            row = audit_session("s1", events, signers=load_signers(None),
                                approval_keys=self.keys)
        self.assertEqual(row["covered_packet"]["signed"], 0)
        self.assertEqual(row["_bad_signer"], 1)
        self.assertTrue(any("政策件" in p for p in row["_problems"]))

    def test_policy_file_is_law_side_and_live(self):
        """政策件住法源侧（core/law/），且读数现读（改件即改判据）。"""
        self.assertTrue(approval_auth.POLICY_FILE.is_file())
        self.assertEqual(approval_auth.POLICY_FILE.parent.name, "law")
        self.assertIn("core", approval_auth.POLICY_FILE.parts)
        # 现读：同一个件读两次内容一致；指纹随全文哈希派生（不是代码字面量）。
        self.assertEqual(approval_auth.policy_version(),
                         approval_auth.policy_version())
        self.assertTrue(approval_auth.policy_version().startswith("aa:"))


class TestCliFailClosed(AuthBase):
    """考题 7：CLI 旧路径无认证参数 ⇒ fail-closed。"""

    def test_cli_approve_without_auth_is_fail_closed(self):
        """旧调用形（无认证参数）＝判废：非零退出＋账上无批准事件。"""
        eng, sid = self._engine_session()
        code = subprocess.run(
            [PY, "-m", "sihruntime.cli", "--root", str(self.tmp / "run"),
             "approve", "ap:manual1", "--by", "moc", "--reason", "我同意",
             "--session", sid],
            capture_output=True, text=True,
            # 子进程搜索路径经 boot 公开面显式给（不靠字面目录、不靠 cwd）：
            # 仓根＋导入面目录集＋runtime 树（键 engine_runtime）。
            env={**os.environ, "PYTHONPATH": os.pathsep.join(
                [str(REPO), *boot.import_surface_dirs(REPO), str(RUNTIME)])})
        self.assertNotEqual(code.returncode, 0)
        self.assertIn("认证", code.stderr + code.stdout)
        self.assertEqual([e for e in eng.session(sid).ledger.events
                          if e["type"] == "approval.granted"], [])

    def test_cli_approve_parser_marks_auth_surface(self):
        """命令面：approve 有认证参数位（--auth／--auth-file）。"""
        from sihruntime.cli import build_parser
        parser = build_parser()
        args = parser.parse_args(["approve", "ap:x", "--by", "moc",
                                  "--reason", "r", "--auth", "{}"])
        self.assertTrue(hasattr(args, "auth"))
        self.assertTrue(hasattr(args, "auth_file"))


if __name__ == "__main__":
    unittest.main()
