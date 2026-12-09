"""批 23（E-FINAL V9）：网关差分回放——替代「活跑逐轮比 ctx_version」。

做法：把同一串**冻结调用**分别灌进旧网关（`LegacyGateway`，逐行抄自本批之前的
`git show HEAD:runtime/sihruntime/gateway.py`）与新网关（`Gateway.invoke`），比较
两侧写入的事件序列。

允许差集**恰好**＝
  - 新增 `effect.decided`（判定边）；
  - `tool.invoked` 多三键 `effect`／`risk`／`plate_sha16`；
  - 对照臂 `approval.auto_granted` 多 `control_ref`（reason 文案随语义变）。
多一条或少一条 ⇒ 回滚。

设备一律换替身（不动真树）；账本与物件库用真件（只落 tmp）。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import gateway as gwmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.devices import PLATES  # noqa: E402
from sihruntime.exec_audit import EXEC2_EVENT_TYPES  # noqa: E402
from sihruntime.gateway import ApprovalRequired, Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from _approval_keys import install_keyring, sign_for  # noqa: E402  P0-1 审批认证夹具
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

AGENTS = {
    "reader": {"tools": ["run_tests", "read_file"],
               "budget": {"calls": 10, "tokens": 1000}},
    "applier": {"tools": ["git_commit", "git_tree"],
                "budget": {"calls": 10, "tokens": 1000}},
    "writer": {"tools": ["read_file"], "budget": {"calls": 10, "tokens": 1000}},
    "tiny": {"tools": ["read_file"], "budget": {"calls": 1, "tokens": 1000}},
}

NEW_KEYS = {"effect", "risk", "plate_sha16"}

STUBS = {
    "run_tests": lambda root, **kw: {"passed": True, "returncode": 0,
                                     "output_sha": "out", "unc": 0.0},
    "git_commit": lambda root, **kw: {"commit": "c" * 40, "branch": "b",
                                      "tree": kw.get("tree", "t"), "unc": 0.0},
    "git_tree": lambda root, **kw: {"tree": "t", "unc": 0.0},
    "read_file": lambda root, **kw: {"path": kw.get("path", "a.py"), "bytes": 1,
                                     "sha": "s", "unc": 0.0},
}


class LegacyGateway(Gateway):
    """本批之前的 `invoke`（逐行抄；只用于差分，不参与生产）。"""

    def _granted_actions_legacy(self) -> set[str]:
        return {ev["payload"]["action_hash"] for ev in self.ledger.events
                if ev["type"] in ("approval.granted", "approval.auto_granted")}

    def invoke(self, actor, tool, args, turn=0, step=""):  # noqa: D401
        agent = self._agent(actor)
        tool = self._plate(tool)
        plate = PLATES[tool]
        if tool not in agent["tools"]:
            raise Reject("AGT-02", f"{actor} 无权调用 {tool}（工牌上没写）")
        if self._count("tool.invoked", actor) >= int(agent["budget"]["calls"]):
            raise Reject("AGT-06", f"{actor} 调用次数超预算")

        defaults = self.tool_defaults.get(tool)
        if defaults:
            args = dict(args or {})
            for key, value in defaults.items():
                args.setdefault(key, value)

        args_hash = sha16(canonical_json({"tool": tool, "args": args}))
        if plate["risk"] == "packet" and args_hash not in self._granted_actions_legacy():
            if not self.require_approval:
                self.ledger.append("approval.auto_granted", {
                    "approval_id": "ap:" + args_hash[:12],
                    "action_hash": args_hash,
                    "actor": actor,
                    "tool": tool,
                    "args": args,
                    "by": "auto",
                    "reason": "本臂不设人签（对照实验）",
                })
            else:
                approval_id = "ap:" + args_hash[:12]
                if approval_id not in self._requested_ids():
                    self.ledger.append("approval.requested", {
                        "approval_id": approval_id,
                        "action_hash": args_hash,
                        "actor": actor,
                        "tool": tool,
                        "args": args,
                        "args_digest": sha16(canonical_json(args)),
                    })
                raise ApprovalRequired(approval_id, {
                    "approval_id": approval_id,
                    "action_hash": args_hash,
                    "actor": actor,
                    "tool": tool,
                    "args": args,
                })

        self.ledger.append("tool.invoked", {
            "actor": actor,
            "tool": tool,
            "args_ref": self.artifacts.put(args),
            "args_hash": args_hash,
            "turn": turn,
            "step": step,
        })
        if plate.get("store") and "store" in args:
            raise Reject("AGT-02", f"{tool} 的 store 由网关注入，入参不许自带")
        try:
            if plate.get("store"):
                result = gwmod.IMPL[tool](self.workroot, store=self.artifacts, **args)
            else:
                result = gwmod.IMPL[tool](self.workroot, **args)
        except Exception as exc:  # noqa: BLE001
            error = {"error": str(exc)[:300], "tool": tool, "rejected": True}
            self.ledger.append("tool.rejected", {
                "actor": actor, "tool": tool, "args_hash": args_hash,
                "out_hash": self.artifacts.put(error),
                "rule": "AGT-03", "detail": str(exc)[:200], "step": step,
            })
            return error

        unc_in = self.unc_in.get(actor, 0.0)
        unc_out = max(unc_in, float(result.get("unc", 0.0)))
        if not plate["effect"] and unc_out < unc_in:
            raise Reject("ONT-24", f"{tool} 是纯设备却缩小了不确定度")
        out_hash = self.artifacts.put(result)
        self.ledger.append("tool.returned", {
            "actor": actor,
            "tool": tool,
            "args_hash": args_hash,
            "out_hash": out_hash,
            "unc": unc_out,
            "step": step,
            "summary": self._summary(tool, result),
        })
        return result


def _normalize(events: list[dict]) -> list[tuple[str, dict]]:
    """抹掉**允许差集**，剩下的必须逐字节相等。"""
    out = []
    for ev in events:
        if ev["type"] == "effect.decided":
            continue
        payload = dict(ev["payload"])
        if ev["type"] == "tool.invoked":
            for key in NEW_KEYS:
                payload.pop(key, None)
        if ev["type"] == "approval.auto_granted":
            payload.pop("control_ref", None)
            payload.pop("reason", None)
        if ev["type"] == "approval.granted":
            # P0-1 允许差集：认证回执带随机回执号／签发时刻，两跑不可逐字节相等
            # （认证本身由 test_approval_auth.py 单独盯）。
            payload.pop("auth", None)
        out.append((ev["type"], payload))
    return out


class GatewayDiff(unittest.TestCase):
    def setUp(self):
        install_keyring(self)          # P0-1：临时密钥环（人签要带认证）
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self._patch = mock.patch.dict(gwmod.IMPL, STUBS)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def _pair(self, *, control_ref="", legacy_unsigned=False):
        old_ledger = Ledger(self.root / "old.ndjson")
        new_ledger = Ledger(self.root / "new.ndjson")
        old = LegacyGateway(old_ledger, Artifacts(self.root / "old-art"), AGENTS,
                            self.work, require_approval=not legacy_unsigned)
        new = Gateway(new_ledger, Artifacts(self.root / "new-art"), AGENTS,
                      self.work, control_ref=control_ref)
        return old, old_ledger, new, new_ledger

    def _scenario(self, gw, signed: bool = True):
        """冻结调用串：E1／E2／E3／E5×4／E8 各走一遍。"""
        gwmod.IMPL["run_tests"] = STUBS["run_tests"]
        out = []
        out.append(gw.invoke("reader", "run_tests", {}))
        try:
            gw.invoke("applier", "git_commit", {"message": "m", "tree": "t"})
        except ApprovalRequired as exc:
            request = exc.request
            if signed:
                gw.grant(request["approval_id"], "moc", "人工签字",
                         auth=sign_for(gw.ledger, request["approval_id"], "moc"))
                out.append(gw.invoke("applier", "git_commit",
                                     {"message": "m", "tree": "t"}))
        out.append(gw.invoke("writer", "read_file", {"path": "a.py"}))
        for actor, tool in (("ghost", "read_file"), ("writer", "git_commit"),
                            ("writer", "no_such_tool")):
            try:
                gw.invoke(actor, tool, {})
            except Reject as exc:
                out.append(exc.rule)
        try:
            gw.invoke("tiny", "read_file", {"path": "a.py"})
            gw.invoke("tiny", "read_file", {"path": "a.py"})  # AGT-06
        except Reject as exc:
            out.append(exc.rule)
        # E8：设备抛异常（run_tests 替身换成会炸的）
        gwmod.IMPL["run_tests"] = lambda root, **kw: (_ for _ in ()).throw(
            RuntimeError("设备故障"))
        out.append(gw.invoke("reader", "run_tests", {}))
        return out

    def test_diff_is_exactly_the_allowed_set(self):
        old, old_led, new, new_led = self._pair()
        old_out = self._scenario(old)
        new_out = self._scenario(new)
        self.assertEqual(old_out, new_out, "行为结果（含异常规则）必须一致")
        self.assertEqual(_normalize(old_led.events), _normalize(new_led.events),
                         "除允许差集外，事件序列必须逐字节相同")
        # 新增事件只能是 effect.decided，且每条都有闭集里的 decision／via。
        old_types = [ev["type"] for ev in old_led.events]
        new_types = [ev["type"] for ev in new_led.events]
        extra = [t for t in new_types if t == "effect.decided"]
        self.assertEqual(new_types.count("effect.decided"), 8)
        self.assertEqual(len(extra), 8)
        for ev in new_led.events:
            if ev["type"] == "effect.decided":
                self.assertIn(ev["payload"]["decision"], ("allow", "ask", "deny"))
                self.assertIn(ev["payload"]["via"], ("auto", "packet", "control", "rule"))
                self.assertNotIn("by", ev["payload"])
        # tool.invoked 三键：新侧必有、旧侧必无。
        for ev in new_led.events:
            if ev["type"] == "tool.invoked":
                self.assertTrue(NEW_KEYS <= set(ev["payload"]))
        for ev in old_led.events:
            if ev["type"] == "tool.invoked":
                self.assertFalse(NEW_KEYS & set(ev["payload"]))

    def test_control_path_only_differs_in_roster_fields(self):
        old, old_led, new, new_led = self._pair(control_ref="ctl-1",
                                                legacy_unsigned=True)
        try:
            old.invoke("applier", "git_commit", {"message": "m", "tree": "t"})
        except Reject:  # pragma: no cover
            pass
        new.invoke("applier", "git_commit", {"message": "m", "tree": "t"})
        self.assertEqual(_normalize(old_led.events), _normalize(new_led.events))
        granted = [ev for ev in new_led.events
                   if ev["type"] == "approval.auto_granted"]
        self.assertEqual(granted[0]["payload"]["control_ref"], "ctl-1")
        decided = [ev for ev in new_led.events if ev["type"] == "effect.decided"]
        self.assertEqual(decided[0]["payload"]["via"], "control")

    def test_live_events_stay_in_exec2_whitelist(self):
        _old, _old_led, new, new_led = self._pair()
        self._scenario(new)
        types = {ev["type"] for ev in new_led.events}
        self.assertTrue(types <= EXEC2_EVENT_TYPES, types - EXEC2_EVENT_TYPES)
        self.assertIn("exec.audited", EXEC2_EVENT_TYPES)


if __name__ == "__main__":
    unittest.main()
