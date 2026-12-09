"""批 23（执行层 v1）：A1–A6 断言与 N1–N10 负例。

判据只看账本 payload 与冻结表——**本文件里所有期望值都是手算的**，不从实现反推。
python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import devices as devicesmod  # noqa: E402
from sihruntime import exec_audit as EA  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

# 夹具铭牌表（与仓内现表同形，但**测试自己钉住**；改 devices.py 不该改这里）。
TABLE = {
    "read_file": {"effect": False, "risk": "auto"},
    "run_tests": {"effect": True, "risk": "auto"},
    "git_tree": {"effect": True, "risk": "auto"},
    "git_commit": {"effect": True, "risk": "packet"},
}
EPOCH = "exec@2:" + sha16(canonical_json(TABLE))
SIGNERS = '[[signer]]\nname = "moc"\n'
VERDICTS = {"PASS", "FAIL", "INCOMPLETE"}


def _plate(tool: str, table: dict | None = None) -> str:
    row = (table or TABLE)[tool]
    return EA.plate_sha16(tool, row["effect"], row["risk"])


def _opened(**extra) -> dict:
    base = {"task": "t", "plan": "fix_bug", "source": "x", "base_commit": None,
            "branch": None, "arm": "D", "ctx_schema": "none",
            "exec_schema": EPOCH, "allow_self_verify": False}
    base.update(extra)
    return base


def _allow(tool: str, args_hash: str, via: str = "auto", **extra) -> dict:
    payload = {"actor": "applier", "tool": tool, "decision": "allow",
               "via": via, "args_hash": args_hash, "turn": 0, "step": "s"}
    if via == "auto":
        payload["policy"] = "AGT-10/auto-class"
    if via in ("packet", "control"):
        payload["approval_id"] = "ap:" + args_hash[:12]
    payload.update(extra)
    return payload


def _invoked(tool: str, args_hash: str, **over) -> dict:
    row = TABLE[tool]
    payload = {"actor": "applier", "tool": tool, "args_ref": "artifact:x.json",
               "args_hash": args_hash, "turn": 0, "step": "s",
               "effect": row["effect"], "risk": row["risk"],
               "plate_sha16": _plate(tool)}
    payload.update(over)
    return payload


def _returned(tool: str, args_hash: str) -> dict:
    return {"actor": "applier", "tool": tool, "args_hash": args_hash,
            "out_hash": "o", "unc": 0.0, "step": "s", "summary": {}}


def _as_events(events: list[tuple[str, dict]]) -> list[dict]:
    """把 (type,payload) 夹具转成账本事件形（审计只读 type／payload）。"""
    return [{"type": t, "payload": p, "t": i} for i, (t, p) in enumerate(events)]


def _write(root: Path, sid: str, events: list[tuple[str, dict]]) -> None:
    led = Ledger(root / sid / "ledger.ndjson")
    for type_, payload in events:
        led.append(type_, payload)


def _good_events(sid: str = "s1") -> list[tuple[str, dict]]:
    return [
        ("session.opened", _opened()),
        ("effect.decided", _allow("run_tests", "h1")),
        ("tool.invoked", _invoked("run_tests", "h1")),
        ("tool.returned", _returned("run_tests", "h1")),
        ("approval.granted", {"approval_id": "ap:h2", "action_hash": "h2",
                              "by": "moc", "reason": "r"}),
        ("effect.decided", _allow("git_commit", "h2", via="packet")),
        ("tool.invoked", _invoked("git_commit", "h2")),
        ("tool.returned", _returned("git_commit", "h2")),
        ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 2}),
    ]


class _Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.sessions = self.root / "sessions"
        self.sessions.mkdir()
        self.lock = self.root / "plates.lock.json"
        self.signers = self.root / "signers.toml"
        self.roster = self.root / "control-sessions.txt"
        self.signers.write_text(SIGNERS, encoding="utf-8")
        self.roster.write_text("# empty\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _lock(self, table: dict | None = None, extra: dict | None = None) -> None:
        doc = {EPOCH: table or TABLE}
        if extra:
            doc.update(extra)
        self.lock.write_text(json.dumps(doc), encoding="utf-8")

    def audit(self, **kw):
        return EA.audit_dir(self.sessions, lock_path=self.lock,
                            signers_path=self.signers, roster_path=self.roster, **kw)

    def row(self, report, epoch=EPOCH):
        return next(r for r in report["epochs"] if r["epoch"] == epoch)


# ---------------------------------------------------------------------------
# A1 完整性
# ---------------------------------------------------------------------------
class A1Completeness(_Case):
    def test_missing_effect_field_is_fail_not_skip(self):
        events = _good_events()
        stripped = {k: v for k, v in _invoked("run_tests", "h1").items()
                    if k != "effect"}
        events[2] = ("tool.invoked", stripped)
        _write(self.sessions, "s1", events)
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["verdict"], "FAIL")
        self.assertTrue(any("A1" in r for r in row["reasons"]))

    def test_type_wrong_is_fail(self):
        events = _good_events()
        events[2] = ("tool.invoked", _invoked("run_tests", "h1", effect="yes"))
        _write(self.sessions, "s1", events)
        self._lock()
        self.assertEqual(self.row(self.audit())["verdict"], "FAIL")


# ---------------------------------------------------------------------------
# A2 自洽
# ---------------------------------------------------------------------------
class A2Consistency(_Case):
    def test_plate_sha_mismatch_fails(self):
        events = _good_events()
        events[2] = ("tool.invoked", _invoked("run_tests", "h1", plate_sha16="0" * 16))
        _write(self.sessions, "s1", events)
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["verdict"], "FAIL")
        self.assertTrue(any("A2" in r for r in row["reasons"]))

    def test_effect_flipped_vs_lock_fails(self):
        events = _good_events()
        events[2] = ("tool.invoked", _invoked("run_tests", "h1", effect=False,
                                              plate_sha16=_plate("run_tests")))
        _write(self.sessions, "s1", events)
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["verdict"], "FAIL")
        self.assertTrue(any("A2" in r for r in row["reasons"]))


# ---------------------------------------------------------------------------
# A3 守恒
# ---------------------------------------------------------------------------
class A3Conservation(_Case):
    def test_effect_equals_sum_by_tool(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["calls"]["effect"], 2)
        self.assertEqual(sum(row["by_tool"].values()), row["calls"]["effect"])
        self.assertEqual(row["by_tool"], {"git_commit": 1, "run_tests": 1})
        self.assertEqual(row["covered_packet"], {"signed": 1, "denom": 1, "fail": 0})
        self.assertEqual(row["gap_auto"],
                         {"unsigned": 1, "auto_bypassed": 0, "denom": 2})

    def test_frozen_manifest_reproduces_known_totals(self):
        doc = json.loads((RUNTIME / "reports" / "frozen-229.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["epoch"], "exec@0")
        self.assertEqual(len(doc["sessions"]), 229)
        self.assertEqual(doc["totals"]["calls"], 685)
        self.assertEqual(doc["totals"]["by_tool"],
                         {"apply_patch": 120, "git_commit": 20, "git_tree": 123,
                          "preflight": 88, "run_tests": 334})
        self.assertEqual(doc["totals"]["granted"], 16)
        self.assertEqual(doc["totals"]["open"], 87)

    def test_exec0_recomputed_from_frozen_table(self):
        # 旧账无 effect 键：分母只能来自清单冻结表——改今天的 devices 不影响。
        old = self.root / "old"
        old.mkdir()
        events = [("session.opened", {"task": "t", "plan": "p", "ctx_schema": "none"}),
                  ("tool.invoked", {"actor": "a", "tool": "run_tests",
                                    "args_ref": "artifact:x.json", "args_hash": "h",
                                    "turn": 0, "step": "s"}),
                  ("tool.returned", _returned("run_tests", "h")),
                  ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1})]
        _write(old, "sold", events)
        digest = EA.ledger_sha256(old / "sold" / "ledger.ndjson")
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({
            "epoch": "exec@0", "plate_table": TABLE,
            "sessions": {"sold": {"calls": 1, "ledger_sha256": digest}}}),
            encoding="utf-8")
        self._lock()
        report = EA.audit_dir(old, manifest_path=manifest, lock_path=self.lock,
                              signers_path=self.signers, roster_path=self.roster)
        row = self.row(report, "exec@0")
        self.assertEqual(row["calls"]["effect"], 1)
        self.assertEqual(row["decided_all"], "n/a")
        self.assertEqual(row["verdict"], "PASS")


# ---------------------------------------------------------------------------
# A4 零依赖（B2 的正面锁）
# ---------------------------------------------------------------------------
class A4ZeroDependency(_Case):
    def test_source_never_mentions_devices_or_plates(self):
        src = Path(EA.__file__).read_text(encoding="utf-8")
        self.assertNotIn("PLATES", src)
        self.assertNotIn("from .devices", src)
        self.assertNotIn("import devices", src)

    def test_mutating_plates_does_not_change_same_ledger(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        before = EA.render_json(self.audit())
        snapshot = {tool: dict(row) for tool, row in devicesmod.PLATES.items()}
        try:
            for tool in devicesmod.PLATES:
                devicesmod.PLATES[tool]["effect"] = False
            after = EA.render_json(self.audit())
            for tool in devicesmod.PLATES:
                devicesmod.PLATES[tool]["effect"] = True
            after2 = EA.render_json(self.audit())
        finally:
            devicesmod.PLATES.clear()
            devicesmod.PLATES.update(snapshot)
        self.assertEqual(before, after, "改铭牌不改账：三数与判决必须逐字节不变")
        self.assertEqual(before, after2)


# ---------------------------------------------------------------------------
# A5 单调（截断／删账）
# ---------------------------------------------------------------------------
class A5Monotonic(_Case):
    def test_missing_manifest_session_fails(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({
            "epoch": EPOCH,
            "sessions": {"s1": {"calls": 2, "ledger_sha256": "0" * 64},
                         "s_gone": {"calls": 1, "ledger_sha256": "1" * 64}}}),
            encoding="utf-8")
        report = self.audit(manifest_path=manifest)
        self.assertFalse(report["manifest"]["ok"])
        self.assertIn("s_gone", report["manifest"]["missing"])
        self.assertEqual(report["verdict"], "FAIL")

    def test_truncated_ledger_chain_fails(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        path = self.sessions / "s1" / "ledger.ndjson"
        lines = path.read_text(encoding="utf-8").splitlines()
        # 删中间一行：后续每条的 prev／hash 都对不上（前缀截断不算改账）。
        path.write_text("\n".join(lines[:3] + lines[4:]) + "\n", encoding="utf-8")
        row = self.row(self.audit())
        self.assertEqual(row["verdict"], "FAIL")
        self.assertTrue(any("哈希链" in r for r in row["reasons"]))


# ---------------------------------------------------------------------------
# A6 快照（锁表自证与全表打印）
# ---------------------------------------------------------------------------
class A6Snapshot(_Case):
    def test_lock_self_proof_and_table_in_report(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        report = self.audit()
        row = self.row(report)
        self.assertEqual(row["lock_proof"]["ok"], True)
        self.assertEqual(row["plate_table"]["table"], TABLE)
        self.assertIn("铭牌表", EA.render_text(report))

    def test_missing_lock_entry_marks_report_invalid(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        self.lock.write_text(json.dumps({"exec@2:deadbeefdeadbeef": TABLE}),
                             encoding="utf-8")
        row = self.row(self.audit())
        self.assertEqual(row["verdict"], "FAIL")
        self.assertTrue(any("铭牌表" in r for r in row["reasons"]))


# ---------------------------------------------------------------------------
# N1–N10 负例（E-FINAL §四）
# ---------------------------------------------------------------------------
class NegativeExamples(_Case):
    def test_N1_plate_change_keeps_readings(self):
        """N1 改铭牌不改账：重审同一本账，三数与判决逐字节不变（见 A4）。"""
        _write(self.sessions, "s1", _good_events())
        self._lock()
        first = EA.render_json(self.audit())
        snapshot = {tool: dict(row) for tool, row in devicesmod.PLATES.items()}
        try:
            devicesmod.PLATES["git_tree"]["effect"] = False
            devicesmod.PLATES["git_commit"]["risk"] = "auto"
            second = EA.render_json(self.audit())
        finally:
            devicesmod.PLATES.clear()
            devicesmod.PLATES.update(snapshot)
        self.assertEqual(first, second)

    def test_N2_arm_self_report_is_not_an_exemption(self):
        """N2 账上 arm=C、无 approval.granted ⇒ 照计数、照判 FAIL。"""
        events = [
            ("session.opened", _opened(arm="C")),
            ("approval.auto_granted", {"approval_id": "ap:h", "action_hash": "h",
                                       "actor": "applier", "tool": "git_commit",
                                       "args": {}, "by": "auto"}),
            ("effect.decided", _allow("git_commit", "h", via="packet")),
            ("tool.invoked", _invoked("git_commit", "h")),
            ("tool.returned", _returned("git_commit", "h")),
            ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
        ]
        _write(self.sessions, "s1", events)
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["covered_packet"]["fail"], 1)
        self.assertEqual(row["verdict"], "FAIL")
        # 自报 arm 不产生对照豁免：control 计数只能是 0，缺口照算。
        self.assertEqual(row["control"]["unsigned"], 0)

    def test_N2b_control_ref_not_in_roster_fails(self):
        roster_sha = EA.roster_sha16(self.roster)
        ctl = "exec@ctl:" + sha16(canonical_json(
            {"plate_sha": sha16(canonical_json(TABLE)), "id": "ghost",
             "roster_sha": roster_sha}))
        events = [
            ("session.opened", _opened(exec_schema=ctl, control_ref="ghost", arm="C")),
            ("approval.auto_granted", {"approval_id": "ap:h", "action_hash": "h",
                                       "actor": "applier", "tool": "git_commit",
                                       "args": {}, "by": "auto", "control_ref": "ghost"}),
            ("effect.decided", _allow("git_commit", "h", via="control")),
            ("tool.invoked", _invoked("git_commit", "h")),
            ("tool.returned", _returned("git_commit", "h")),
            ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
        ]
        _write(self.sessions, "s1", events)
        self._lock(extra={ctl: TABLE})
        row = self.row(self.audit(), ctl)
        self.assertEqual(row["verdict"], "FAIL")
        self.assertTrue(any("冻结名单" in r for r in row["reasons"]))

    def test_N3_effect_flip_new_session_only_changes_epoch(self):
        """N3 改分母：新旧纪元分行，旧行读数不变，合并即报告无效。"""
        _write(self.sessions, "s1", _good_events())
        flipped = {"run_tests": {"effect": False, "risk": "auto"},
                   "git_tree": TABLE["git_tree"],
                   "git_commit": TABLE["git_commit"],
                   "read_file": TABLE["read_file"]}
        epoch2 = "exec@2:" + sha16(canonical_json(flipped))
        events = [
            ("session.opened", _opened(exec_schema=epoch2)),
            ("effect.decided", _allow("run_tests", "h9")),
            ("tool.invoked", _invoked("run_tests", "h9", effect=False,
                                      plate_sha16=_plate("run_tests", flipped))),
            ("tool.returned", _returned("run_tests", "h9")),
            ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
        ]
        _write(self.sessions, "s2", events)
        self._lock(extra={epoch2: flipped})
        report = self.audit()
        old = self.row(report, EPOCH)
        new = self.row(report, epoch2)
        self.assertEqual(old["calls"]["effect"], 2, "旧纪元读数不许变")
        self.assertEqual(new["calls"]["effect"], 0, "改 effect=False 后新纪元分母不含它")
        self.assertNotEqual(old["epoch"], new["epoch"])

    def test_N4_pending_is_incomplete_never_pass(self):
        events = [
            ("session.opened", _opened()),
            ("effect.decided", {"actor": "applier", "tool": "git_commit",
                                "decision": "ask", "via": "packet",
                                "approval_id": "ap:h", "args_hash": "h",
                                "turn": 0, "step": "s"}),
            ("approval.requested", {"approval_id": "ap:h", "action_hash": "h",
                                    "actor": "applier", "tool": "git_commit",
                                    "args": {}, "args_digest": "d"}),
        ]
        _write(self.sessions, "s1", events)
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["verdict"], "INCOMPLETE")
        self.assertEqual(row["open_ask"]["open"], 1)
        self.assertNotEqual(row["verdict"], "PASS")

    def test_N5_replay_second_call_is_unsigned(self):
        events = [
            ("session.opened", _opened()),
            ("approval.granted", {"approval_id": "ap:h", "action_hash": "h",
                                  "by": "moc", "reason": "r"}),
            ("effect.decided", _allow("git_commit", "h", via="packet")),
            ("tool.invoked", _invoked("git_commit", "h")),
            ("tool.returned", _returned("git_commit", "h")),
            ("effect.decided", _allow("git_commit", "h", via="packet")),
            ("tool.invoked", _invoked("git_commit", "h")),
            ("tool.returned", _returned("git_commit", "h")),
            ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 2}),
        ]
        _write(self.sessions, "s1", events)
        self._lock()
        report = self.audit()
        row = self.row(report)
        self.assertEqual(row["covered_packet"], {"signed": 1, "denom": 2, "fail": 1})
        self.assertEqual(row["verdict"], "FAIL")
        self.assertEqual(report["tripwire"]["packet_replay_attempts"], 1)

    def test_N6_three_numbers_are_mandatory(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        report = self.audit()
        broken = json.loads(EA.render_json(report))
        del broken["epochs"][0]["gap_auto"]
        self.assertTrue(any("gap_auto" in p for p in EA.validate_report(broken)))
        merged = json.loads(EA.render_json(report))
        merged["epochs"][0]["overall_rate"] = 1.0
        self.assertTrue(any("overall_rate" in p for p in EA.validate_report(merged)))
        extra = json.loads(EA.render_json(report))
        extra["epochs"][0]["signed_rate"] = 0.8
        self.assertTrue(any("signed_rate" in p for p in EA.validate_report(extra)))

    def test_N7_order_invoked_before_decided_fails(self):
        events = _good_events()
        events[1], events[2] = events[2], events[1]  # 先 invoked 后 decided
        _write(self.sessions, "s1", events)
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["decided_all"]["fail"], 1)
        self.assertEqual(row["verdict"], "FAIL")

    def test_N8_impersonated_signer_not_counted(self):
        events = [
            ("session.opened", _opened()),
            ("approval.granted", {"approval_id": "ap:h", "action_hash": "h",
                                  "by": "auto", "reason": "r"}),
            ("effect.decided", _allow("git_commit", "h", via="packet")),
            ("tool.invoked", _invoked("git_commit", "h")),
            ("tool.returned", _returned("git_commit", "h")),
            ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
        ]
        _write(self.sessions, "s1", events)
        self._lock()
        row = self.row(self.audit())
        self.assertEqual(row["covered_packet"]["signed"], 0)
        self.assertEqual(row["verdict"], "FAIL")

    def test_N9_deleted_ledger_fails_manifest(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        manifest = self.root / "manifest.json"
        digest = EA.ledger_sha256(self.sessions / "s1" / "ledger.ndjson")
        manifest.write_text(json.dumps({
            "epoch": EPOCH,
            "sessions": {"s1": {"calls": 2, "ledger_sha256": digest},
                         "s2": {"calls": 1, "ledger_sha256": "2" * 64}}}),
            encoding="utf-8")
        report = self.audit(manifest_path=manifest)
        self.assertEqual(report["verdict"], "FAIL")
        self.assertIn("s2", report["manifest"]["missing"])

    def test_N10_changed_lock_table_fails_self_proof(self):
        _write(self.sessions, "s1", _good_events())
        tampered = {k: dict(v) for k, v in TABLE.items()}
        tampered["git_tree"]["effect"] = False
        self._lock(table=tampered)
        row = self.row(self.audit())
        self.assertEqual(row["lock_proof"]["ok"], False)
        self.assertEqual(row["verdict"], "FAIL")


# ---------------------------------------------------------------------------
# 形状：空分母、八出口闭集、会话判决
# ---------------------------------------------------------------------------
class Shape(_Case):
    def test_empty_denominator_reports_na_never_100(self):
        events = [
            ("session.opened", _opened()),
            ("effect.decided", _allow("read_file", "r1")),
            ("tool.invoked", _invoked("read_file", "r1")),
            ("tool.returned", _returned("read_file", "r1")),
            ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
        ]
        _write(self.sessions, "s1", events)
        self._lock()
        report = self.audit()
        text = EA.render_text(report)
        self.assertIn("0/0 (n/a)", text)
        self.assertNotIn("100.0%", text)

    def test_control_epoch_does_not_join_production_conjunction(self):
        """exec@ctl 只公开：对照纪元有未签 packet 也不把生产批判决拖成 FAIL。"""
        self.roster.write_text("# roster\nctl-1\n", encoding="utf-8")
        roster_sha = EA.roster_sha16(self.roster)
        ctl = "exec@ctl:" + sha16(canonical_json(
            {"plate_sha": sha16(canonical_json(TABLE)), "id": "ctl-1",
             "roster_sha": roster_sha}))
        events = [
            ("session.opened", _opened(exec_schema=ctl, control_ref="ctl-1")),
            ("approval.auto_granted", {"approval_id": "ap:h", "action_hash": "h",
                                       "actor": "applier", "tool": "git_commit",
                                       "args": {}, "by": "auto",
                                       "control_ref": "ctl-1"}),
            ("effect.decided", _allow("git_commit", "h", via="control")),
            ("tool.invoked", _invoked("git_commit", "h")),
            ("tool.returned", _returned("git_commit", "h")),
            ("task.completed", {"steps": [], "tokens": 0, "tool_calls": 1}),
        ]
        _write(self.sessions, "s1", events)
        self._lock(extra={ctl: TABLE})
        report = self.audit()
        self.assertEqual(self.row(report, ctl)["verdict"], "FAIL")  # 照实：1 条未签
        self.assertNotEqual(report["verdict"], "FAIL", "对照纪元不进生产合取")
        self.assertEqual(report["verdict"], "INCOMPLETE")

    def test_exits_are_a_closed_set_with_event_and_terminal(self):
        self.assertEqual(set(EA.EXITS), {"E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"})
        for name, row in EA.EXITS.items():
            self.assertTrue(row.get("event"), name)
            self.assertTrue(row.get("terminal") or row.get("terminals"), name)
        self.assertEqual(set(EA.EXITS["E3"]["terminals"]),
                         {"E3a", "E3b", "E3c"})

    def test_report_top_level_keys_closed(self):
        _write(self.sessions, "s1", _good_events())
        self._lock()
        report = self.audit()
        self.assertEqual(set(report), EA.REPORT_KEYS)
        for row in report["epochs"]:
            self.assertEqual(set(row), EA.EPOCH_KEYS)
        self.assertEqual(EA.validate_report(report), [])

    def test_session_verdict_pending_is_incomplete(self):
        events = _as_events([
            ("session.opened", _opened()),
            ("effect.decided", {"actor": "applier", "tool": "git_commit",
                                "decision": "ask", "via": "packet",
                                "approval_id": "ap:h", "args_hash": "h",
                                "turn": 0, "step": "s"}),
            ("approval.requested", {"approval_id": "ap:h", "action_hash": "h",
                                    "actor": "applier", "tool": "git_commit",
                                    "args": {}, "args_digest": "d"}),
        ])
        verdict = EA.session_verdict(events, ["moc"])
        self.assertEqual(verdict["verdict"], "INCOMPLETE")

    def test_session_verdict_completed_signed_pass(self):
        verdict = EA.session_verdict(_as_events(_good_events()), ["moc"])
        self.assertEqual(verdict["verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()
