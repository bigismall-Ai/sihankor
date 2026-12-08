"""批㉑（2026-11-24 全量 500 复核后）考题：甲 回灌包补 p2p ＋ 乙 传输层三件套。

真机实锤（本批的病根）：
  ① 零补丁死 38 题——死在「会话内第一次模型调用的出向」：`tokens_in` 有（同题
     跨重放分毫不差）、`tokens_out=0`、补丁空；100% 确定性、集中在大仓题。
  ② 引擎零痕迹：6 份 log 无任何 timeout/reset/502/异常记录；`abort_kind` 693 行
     全 null；`status=completed`。「传输失败」是跑批层从结果反推的。
  ③ 重试无效：「传输重试」是 bench 跑批层整题重放（每次换 session＋容器＋重发同
     prompt）——确定性故障下 14 次重放零收益。
  ④ p2p 回灌漏洞：批⑳丙的回灌包只装「通过的节点＋F2P 失败节点」，**p2p 回归
     失败节点的 `failure_excerpt` 从未进包**（数据在
     `detail.judged.pass_to_pass[i].failure_excerpt` 早就有）——5 题「证据不足
     盲修」由此而来。

本文件的红绿主线：

  甲（回灌包补 p2p）——
    ① p2p 败局打回 → 证据材料含**回归节点名＋failure_excerpt**；
    ② F2P＋p2p **混合败局** → 两类节点都在场；
    ③ p2p **全过**回归 → **不误装**（材料里没有回归节点）；
    ④ p2p 节点带 `role="pass_to_pass"` 标（工人据此知道「这题原先是过的」）。

  乙（传输层三件套）——
    ⑤ **模型零输出**（content 空且无 tool_calls）→ 结构化死因在场
       （kind=zero_output）＋成绩行 `abort_kind=transport`（E1＋E3）；
    ⑥ **HTTP 异常** → 死因原文落成绩行 reason（E1）；
    ⑦ **响应畸形**（choices 空）→ 结构化死因 kind=malformed（E1）；
    ⑧ **正常 tool_calls 响应**回归（不误判零输出）（E1）；
    ⑨ **确定性熔断**：同一请求签名连续 2 次零输出 → **第三次不再重放**（E2）；
    ⑩ **非确定性失败** → 照旧重放（E2 判据的另一侧）；
    ⑪ 成绩行**字段闭集**回归（不扩字段）；
    ⑫ **bank 装载**校验（新闭集 transport 在册；越闭集仍拒载）。

零真模型调用：全走 mock provider／mock transport，不连真端点。

跑法：`cd runtime && env PYTHONPATH=. python3 -m unittest discover -s tests \
          -p "test_bench_batch21_transport_p2p.py" -v`
"""
from __future__ import annotations

import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
for _p in (str(RUNTIME), str(REPO / "py")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_bench_real as BR                     # 夹具族同源复用（mini bank＋迷你靶场）
from bench import bank as bankmod               # noqa: E402
from bench import runner as runnermod            # noqa: E402
from sihruntime import providers                # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.ledger import Ledger            # noqa: E402


# ══════════════════════════════════════════════════════════════════════
# 甲：回灌包（打回证据材料）夹具
# ══════════════════════════════════════════════════════════════════════

#: F2P 红节点（判卷面真机口径：node/status/summary/failure_excerpt）。
F2P_RED = {
    "node": "tests/test_x.py::test_y",
    "status": "failed",
    "summary": ["E   TypeError: boom", "FAILED tests/test_x.py::test_y"],
    "failure_excerpt": ("E   TypeError: unsupported operand type(s) for +: "
                        "'int' and 'str'\n"),
    "evidence_ref": "artifact:abc123.json",
}

#: F2P 绿节点（回灌包里也带着——旧口径照旧，不动）。
F2P_GREEN = {"node": "tests/test_x.py::test_ok", "status": "passed",
             "summary": ["ok"]}

#: p2p 回归**失败**节点（真机口径：数据早就在 judged.pass_to_pass[i] 里，
#: 只是批⑳丙的回灌包没装它）。
P2P_RED = {
    "node": "tests/test_legacy.py::test_regression",
    "status": "failed",
    "summary": ["FAILED tests/test_legacy.py::test_regression"],
    "failure_excerpt": ("E   AssertionError: assert legacy(3) == 4\n"
                        "E   assert legacy(3) == 4\n"),
    "evidence_ref": "artifact:p2p456.json",
}

#: p2p 回归**通过**节点（不误装的那一侧）。
P2P_GREEN = {"node": "tests/test_legacy.py::test_still_ok", "status": "passed",
             "summary": ["ok"]}


class P2PEvidenceMaterialTest(unittest.TestCase):
    """甲：回灌包补 p2p 失败节点（批⑳丙的遗漏分支）。"""

    def test_p2p_failed_node_enters_material(self):
        """① p2p 败局打回 → 材料含回归节点名＋failure_excerpt（原文不预截）。"""
        judged = {"nodes": [F2P_RED], "pass_to_pass": [P2P_RED],
                  "p2p_failed": ["tests/test_legacy.py::test_regression"]}
        mat = runnermod.build_retry_evidence(judged, attempt=1)
        names = [str(r.get("node")) for r in mat["nodes"]]
        self.assertIn("tests/test_legacy.py::test_regression", names, mat)
        p2p_row = [r for r in mat["nodes"]
                   if r.get("node") == "tests/test_legacy.py::test_regression"][0]
        # 摘录是**引擎面权威口径的断言失败段**（不是 summary 那一行）。
        self.assertIn("AssertionError: assert legacy(3) == 4", p2p_row["summary"])
        self.assertNotIn("FAILED tests/test_legacy.py", p2p_row["summary"])
        # evidence_ref 有则带（照 F2P 同规格）。
        self.assertEqual(p2p_row.get("evidence_ref"), "artifact:p2p456.json")

    def test_mixed_f2p_and_p2p_both_present(self):
        """② F2P＋p2p 混合败局 → 两类节点都在场（F2P 行逐字节不变）。"""
        judged = {"nodes": [F2P_RED, F2P_GREEN], "pass_to_pass": [P2P_RED],
                  "p2p_failed": ["tests/test_legacy.py::test_regression"]}
        mat = runnermod.build_retry_evidence(judged, attempt=2)
        names = [str(r.get("node")) for r in mat["nodes"]]
        self.assertIn("tests/test_x.py::test_y", names, mat)
        self.assertIn("tests/test_legacy.py::test_regression", names, mat)
        self.assertIn("tests/test_x.py::test_ok", names, mat)   # 绿节点照旧带着
        # F2P 行的形不变（批⑳丙的老口径逐字节照旧）。
        f2p = [r for r in mat["nodes"] if r.get("node") == "tests/test_x.py::test_y"][0]
        self.assertEqual(set(f2p), {"node", "status", "summary", "evidence_ref"}, f2p)
        self.assertEqual(f2p["status"], "failed")

    def test_p2p_all_pass_not_installed(self):
        """③ p2p 全过回归 → **不误装**（材料里没有回归节点）。"""
        judged = {"nodes": [F2P_RED], "pass_to_pass": [P2P_GREEN],
                  "p2p_failed": []}
        mat = runnermod.build_retry_evidence(judged, attempt=1)
        names = [str(r.get("node")) for r in mat["nodes"]]
        self.assertEqual(names, ["tests/test_x.py::test_y"], mat)
        self.assertEqual(len(mat["nodes"]), 1, mat)

    def test_p2p_row_is_marked_as_regression(self):
        """④ p2p 节点带 `role="pass_to_pass"`（工人据此知道它是回归面）。"""
        judged = {"nodes": [F2P_RED], "pass_to_pass": [P2P_RED],
                  "p2p_failed": ["tests/test_legacy.py::test_regression"]}
        mat = runnermod.build_retry_evidence(judged, attempt=1)
        p2p_row = [r for r in mat["nodes"] if r.get("role") == "pass_to_pass"]
        self.assertEqual(len(p2p_row), 1, mat)
        self.assertEqual(p2p_row[0]["node"], "tests/test_legacy.py::test_regression")

    def test_p2p_failed_list_alone_is_enough(self):
        """判卷面自带 `p2p_failed` 清单 → 以它为准（不靠 status 反推）。"""
        judged = {"nodes": [F2P_RED],
                  "pass_to_pass": [dict(P2P_RED, status="not_found")],
                  "p2p_failed": ["tests/test_legacy.py::test_regression"]}
        mat = runnermod.build_retry_evidence(judged, attempt=1)
        names = [str(r.get("node")) for r in mat["nodes"]]
        self.assertIn("tests/test_legacy.py::test_regression", names, mat)

    def test_not_found_p2p_without_judgement_is_not_a_failure(self):
        """`not_found`（官方命令没跑到）且判卷面没点它 → 不算败（没跑 ≠ 坏）。"""
        judged = {"nodes": [F2P_RED],
                  "pass_to_pass": [dict(P2P_RED, status="not_found")]}
        mat = runnermod.build_retry_evidence(judged, attempt=1)
        names = [str(r.get("node")) for r in mat["nodes"]]
        self.assertNotIn("tests/test_legacy.py::test_regression", names, mat)

    def test_p2p_marker_reaches_the_worker_text(self):
        """回灌正文里 p2p 节点点名「回归面」（F2P 行的渲染逐字节不变）。"""
        from sihruntime import engine as engmod
        judged = {"nodes": [F2P_RED], "pass_to_pass": [P2P_RED],
                  "p2p_failed": ["tests/test_legacy.py::test_regression"]}
        mat = runnermod.build_retry_evidence(judged, attempt=1)
        text = engmod.retry_evidence_text(mat)
        self.assertIn("tests/test_legacy.py::test_regression", text)
        self.assertIn("回归面", text)
        self.assertIn("AssertionError: assert legacy(3) == 4", text)
        # F2P 行不带标记（老口径逐字节照旧）。
        f2p_line = [ln for ln in text.splitlines()
                    if ln.startswith("· tests/test_x.py::test_y")][0]
        self.assertEqual(f2p_line, "· tests/test_x.py::test_y → failed", f2p_line)


# ══════════════════════════════════════════════════════════════════════
# 乙 E1：传输层死因结构化（provider 面）
# ══════════════════════════════════════════════════════════════════════

#: 一份合法的 chat/completions 请求（渲染器要的最小形状）。
REQUEST = {"task": "t", "history": [], "charter": "c", "tools": [],
           "agent": "builder", "turn": 0, "step": "s"}


def _prov(transport):
    return providers.OpenAICompatible("http://x/v1", "k", "m", transport=transport)


class ProviderTransportDeathTest(unittest.TestCase):
    """E1：三个可观测死法 → 结构化死因（kind＋原文短摘）。"""

    def test_zero_output_raises_structured_error(self):
        """⑤ 模型零输出（content 空且无 tool_calls）→ kind＝零输出**子类**。

        批㉓ R2（2026-11-24 用户总授权）：零输出拆两子类——判别位判「推理烧穿」
        （truncated）还是「服务端空回」（empty）。本夹具的回包没有 finish_reason、
        没有 reasoning ⇒ 判别位判不出烧穿 ⇒ 落 **empty**（真没出字）。
        """
        def transport(url, headers, payload, timeout=None):
            return {"choices": [{"message": {"role": "assistant", "content": ""}}],
                    "usage": {"total_tokens": 7}}

        with self.assertRaises(providers.TransportError) as ctx:
            _prov(transport).complete(dict(REQUEST))
        self.assertEqual(ctx.exception.kind, "empty")
        self.assertEqual(providers.transport_error_kind(str(ctx.exception)),
                         "empty")
        self.assertIn("content 空且无 tool_calls", ctx.exception.error)
        # 父类仍在闭集里（判别位读不出时的兜底，不猜子类）。
        self.assertIn("zero_output", providers.TRANSPORT_ERROR_KINDS)

    def test_http_exception_raises_structured_error(self):
        """⑥ HTTP 异常 → kind=http，死因原文（服务端那一句）在场。"""
        def transport(url, headers, payload, timeout=None):
            raise urllib.error.HTTPError("http://x", 502, "Bad Gateway", {}, None)

        with self.assertRaises(providers.TransportError) as ctx:
            _prov(transport).complete(dict(REQUEST))
        self.assertEqual(ctx.exception.kind, "http")
        self.assertIn("502", ctx.exception.error)
        self.assertIn("Bad Gateway", ctx.exception.error)

    def test_malformed_response_raises_structured_error(self):
        """⑦ 响应畸形（choices 空）→ kind=malformed。"""
        def transport(url, headers, payload, timeout=None):
            return {"choices": [], "usage": {}}

        with self.assertRaises(providers.TransportError) as ctx:
            _prov(transport).complete(dict(REQUEST))
        self.assertEqual(ctx.exception.kind, "malformed")
        self.assertIn("模型回复形状不对", ctx.exception.error)

    def test_tool_call_response_is_not_misjudged(self):
        """⑧ 正常 tool_calls 响应 → 不误判零输出（回归）。"""
        def transport(url, headers, payload, timeout=None):
            return {"choices": [{"message": {"role": "assistant", "content": "",
                                             "tool_calls": [{"id": "c1",
                                                             "function": {
                                                                 "name": "read_file",
                                                                 "arguments": "{}"}}]}}],
                    "usage": {"total_tokens": 9}}

        out = _prov(transport).complete(dict(REQUEST))
        self.assertEqual(out.get("action"), "tool", out)
        self.assertNotIn("error", out)

    def test_text_response_is_not_misjudged(self):
        """正常文本响应 → 不误判零输出（回归）。"""
        def transport(url, headers, payload, timeout=None):
            return {"choices": [{"message": {"role": "assistant", "content": "交卷"}}],
                    "usage": {"total_tokens": 9}}

        out = _prov(transport).complete(dict(REQUEST))
        self.assertEqual(out.get("action"), "final", out)
        self.assertEqual(out.get("text"), "交卷", out)

    def test_error_kind_closure_is_data_driven(self):
        """死因类闭集在 provider 面（下游现读；越闭集不认）。"""
        self.assertIn("zero_output", providers.TRANSPORT_ERROR_KINDS)
        self.assertIn("http", providers.TRANSPORT_ERROR_KINDS)
        self.assertIn("malformed", providers.TRANSPORT_ERROR_KINDS)
        # 不是契约括号头 → 取不到类（不猜）。
        self.assertEqual(providers.transport_error_kind("模型调用失败：随便一句"), "")
        self.assertEqual(providers.transport_error_kind("[野类] x"), "")


# ══════════════════════════════════════════════════════════════════════
# 乙 E2／E3：跑批层（成绩行 ＋ 重放熔断）
# ══════════════════════════════════════════════════════════════════════

class _ZeroOutputProvider:
    """假端口：每次调用都零输出——复刻 2026-11-24 复核的 38 题零补丁死。"""

    name = "b21-zero-output-provider@1"
    calls = 0

    def complete(self, request):
        type(self).calls += 1
        raise providers.TransportError(
            "zero_output", "模型零输出：content 空且无 tool_calls（可观测的没出字）")


def _session_with_death(root: Path, name: str, error: str, rule: str = "AGT-05",
                         reason_code: str = "network") -> Path:
    """造一个会话账：model.failed（契约括号头）＋ task.failed（终局）。"""
    session = root / "sessions" / name
    session.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(session / "ledger.ndjson")
    ledger.append("model.failed", {"actor": "writer", "turn": 1, "error": error})
    ledger.append("task.failed", {"rule": rule, "reason": f"模型调用失败：{error}",
                                  "reason_code": reason_code})
    return session


class _ScriptedDeath:
    """run_real 替身：按剧本回局（每次都是同一个请求签名——同题同轮同 tokens_in）。"""

    def __init__(self, script, root: Path, error: str, tokens_in: int = 4321):
        self.script = list(script)
        self.calls: list[dict] = []
        self.root = root
        self.error = error
        self.tokens_in = tokens_in

    def __call__(self, bank, qid, **kw):
        self.calls.append(kw)
        kind = self.script.pop(0) if self.script else "dead"
        prefix = str(kw.get("reason_prefix") or "")
        if kind == "pass":
            return {"id": qid, "status": "completed", "verdict": "pass",
                    "reason": f"{prefix}过", "terminal": "completed",
                    "session_dir": "", "diff": "", "judged": {}, "rounds": 1,
                    "tokens_in": self.tokens_in, "tokens_out": 10}
        sess = _session_with_death(self.root, f"fake-{len(self.calls)}", self.error)
        return {"id": qid, "status": "completed", "verdict": "fail",
                "reason": f"{prefix}传输死因：{self.error}",
                "terminal": "failed", "session_dir": str(sess), "diff": "",
                "judged": {}, "rounds": 1, "tokens_in": self.tokens_in,
                "tokens_out": 0}


class TransportDeathScoreRowTest(BR.BenchRealBase):
    """E1＋E3：零输出的局 → 死因原文落 reason，死因类落 abort_kind=transport。"""

    def test_zero_output_row_lands_abort_kind_transport(self):
        """⑤ 整链：模型零输出 → 成绩行 abort_kind=transport ＋ reason 带死因原文。"""
        _ZeroOutputProvider.calls = 0
        with mock.patch.dict(providers.PROVIDERS,
                             {"b21-zero-output": _ZeroOutputProvider}):
            out = runnermod.run_real(self.bank, self.qid, provider="b21-zero-output")
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        row = rows[0]
        # E3：死因类落 abort_kind（值住册子闭集）。
        self.assertEqual(row.get("abort_kind"), "transport", row)
        # E1：死因**原文短摘**进 reason（跑批层原来只说「空补丁」）。
        self.assertIn("模型零输出", str(row.get("reason")), row)
        self.assertIn("传输死因", str(row.get("reason")), row)
        # 成绩账不认野值（行能重放＝闭集过关）。
        replay = runnermod.replay_score(None)
        self.assertEqual(replay["total"], 1, replay)
        self.assertEqual(replay["causes"].get("transport"), 1, replay)

    def test_scorecard_fields_closed_set_unchanged(self):
        """⑪ 成绩行字段闭集对表（死因走既有字段）。

        P0-6（2026-12-01）扩位：兜底闭集追加 image_digest／bank_sha256／gold_e2e
        三列（判卷供应链身份，判据住 core/law/judge-supply-chain.toml）——
        「两份须一致」的真不变量＝兜底闭集与**生产册**一致（迷你夹具册保留自己的
        十三列闭集，随行键按各自册子过滤，互不越界）。
        """
        self.assertEqual(runnermod.SCORECARD_FIELDS,
                         runnermod.scorecard_fields(bankmod.load_bank()))
        for name in ("reason", "abort_kind", "image_digest", "bank_sha256",
                     "gold_e2e"):
            self.assertIn(name, runnermod.SCORECARD_FIELDS)
        question = type("Q", (), {"origin": "self:probe"})()
        row = runnermod._score_row(qid="probe/mini", question=question,
                                   rounds=1, tokens_in=1, tokens_out=0, verdict="fail",
                                   sid="s", diff="", reason="r", abort_kind="transport",
                                   wall=0.1)
        self.assertEqual(set(row), set(runnermod.SCORECARD_FIELDS), row)


class DeterministicFuseTest(BR.BenchRealBase):
    """E2：确定性熔断——同签名连续 2 次零输出 → 第三次不再重放。"""

    def _run(self, error: str, script=None, **kw):
        script = script or ["dead"] * 6
        fake = _ScriptedDeath(script, self.tmp, error)
        orig = runnermod.run_real
        runnermod.run_real = fake
        try:
            out = runnermod.run_real_iterative(self.bank, self.qid,
                                               provider="scripted-writer", **kw)
        finally:
            runnermod.run_real = orig
        return out, fake

    def test_deterministic_zero_output_stops_third_replay(self):
        """⑨ 同签名连续 2 次零输出 → 熔断（第三次不再开，如实落败因收工）。"""
        out, fake = self._run("[zero_output] 模型零输出：content 空且无 tool_calls")
        # 首发 ＋ 1 次重放＝2 局（第 3 局被熔断挡掉）。
        self.assertEqual(len(fake.calls), 2, fake.calls)
        self.assertIn("确定性熔断", str(out.get("reason")), out)
        self.assertIn("不再重放", str(out.get("reason")), out)
        # 熔断理由带签名——可对表。批㉓ R3：签名改**请求身份**
        # （`ctx_ref`＋`ctx_version`）；本夹具的会话账没有 `model.requested`
        # （无请求身份）⇒ 退回旧度量并点名 `noctx`（不拿漂移的度量冒充身份）。
        # 带请求身份的签名（ctx_ref＋ctx_version）见批㉓新考题。
        self.assertIn(f"probe/mini#noctx#r1#in4321", str(out.get("reason")), out)

    def test_non_deterministic_failure_still_replays(self):
        """⑩ 非确定性失败（HTTP 抖动那一类）→ 照旧重放（上限 transport_retry_max）。"""
        out, fake = self._run("[http] HTTPError: HTTP Error 502: Bad Gateway")
        self.assertEqual(len(fake.calls), 3, fake.calls)      # 首发 ＋ 2 次重开
        self.assertNotIn("确定性熔断", str(out.get("reason")), out)
        self.assertIn("传输重试2次后仍死", str(out.get("reason")), out)

    def test_different_signature_is_not_fused(self):
        """签名不同（tokens_in 变了）→ 不熔断（不是同一个请求）。"""
        fake = _ScriptedDeath(["dead"] * 6, self.tmp,
                              "[zero_output] 模型零输出：content 空且无 tool_calls")
        orig = runnermod.run_real

        def varying(bank, qid, **kw):
            kw_backup = dict(kw)
            out = fake(bank, qid, **kw_backup)
            # 每次重放的 tokens_in 不同 → 签名不同 → 判据判「非确定性」。
            out["tokens_in"] = 4321 + len(fake.calls) * 7
            return out

        runnermod.run_real = varying
        try:
            out = runnermod.run_real_iterative(self.bank, self.qid,
                                               provider="scripted-writer")
        finally:
            runnermod.run_real = orig
        self.assertEqual(len(fake.calls), 3, fake.calls)
        self.assertNotIn("确定性熔断", str(out.get("reason")), out)


class BankClosedSetTest(unittest.TestCase):
    """E3：册子装载（新闭集在册；越闭集仍拒载）。"""

    def test_real_bank_has_transport_kind(self):
        bank = bankmod.load_bank(RUNTIME / "bench" / "bank.toml")
        self.assertIn("transport", runnermod.abort_kinds(bank))
        # 册内注释带裁定出处（2026-11-24 全量复核）。
        text = (RUNTIME / "bench" / "bank.toml").read_text(encoding="utf-8")
        self.assertIn("2026-11-24", text)
        self.assertIn("transport", text)

    def test_row_outside_closed_set_still_rejected(self):
        """越闭集仍拒载（扩位不等于开口子）。"""
        with self.assertRaises(bankmod.BankError):
            bankmod.load_rows(bankmod.load_bank(RUNTIME / "bench" / "bank.toml"),
                              _write_row_with_kind("野死因"))


def _write_row_with_kind(kind: str) -> Path:
    import tempfile
    path = Path(tempfile.mkdtemp(prefix="b21-bank-")) / "scorecard.ndjson"
    path.write_text(json.dumps({"question": "probe/mini", "verdict": "fail",
                                 "abort_kind": kind}, ensure_ascii=False) + "\n",
                    encoding="utf-8")
    return path


if __name__ == "__main__":
    unittest.main()
