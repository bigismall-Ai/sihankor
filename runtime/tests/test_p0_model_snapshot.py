"""P0-5 模型快照身份：考题六型——纯机械面（不接网、不真调模型、不碰主检出）。

法源：core/law/health-policy.toml（[canary] 探针段＋[baseline.model_snapshots] 期望锚
＋[drift] 告警形态——复用基线冻结／人签发／漂移候选全链）＋
core/law/taskbook-policy.toml（[runs].optional_fields 运行账可选字段闭集）。
执法面：runtime/sihruntime/providers.py（回包身份提取，IDENTITY_KEYS）＋
runtime/sihruntime/gateway.py（model.responded 落账）＋ py/model_snapshot.py
（金丝雀探针写手＋台账读面）＋ py/health.py（漂移判读）＋ py/taskbook.py（运行账补身份）。

考题六型（每型红得起来——断言「拒／侦测到」而不是「没发生」）：
  ① 回包身份正例：model/system_fingerprint/revision 全给 → `model.responded` 带
     model_identity；键缺席 → 账上没有这个键（旧账不漂）；SSE 流片身份照抄；
     anthropic 通道 model 名带过。
  ② 同名换指纹负例（可侦测）：基线期望钉 ms:A，同名模型最新探针 ms:B →
     model_snapshot_drift＝1＋告警＋病灶候选（未落账）；snapshots 面如实报 drifted。
  ③ unknown 负例（不冒充已钉）：端点无身份键 → unknown 行；不算漂移；
     冻基线不把 unknown 钉进期望；snapshots 面如实报 unknown。
  ④ 重冻人签：待签件带 old/new_model_snapshots；篡改期望 → 来源行失配拒；
     人签落段 → [baseline.model_snapshots] 生效＋重冻记录带旧期望；
     漂移后期望变更走重冻人签（落段后漂移归零）。
  ⑤ taskbook 运行账：dispatched 行带 model＋可得到的 model_snapshot（探过）；
     没探过 → 只有 model（不冒充已钉）；旧账行（无 model 键）装载不红；
     越闭集键仍拒（fail-closed 不松）。
  ⑥ 两根对表：py 面 [canary].identity_keys 与 runtime 面 IDENTITY_KEYS 同文一致。
  ⑦ 防回归静态检查（验收批补）：本批新件里 .open( 必须住在 with 里
    （文件句柄泄漏＝ResourceWarning 的病根——AST 行号点名，不玩 GC 时序）。

诚实面（前置说明，不藏）：本件全在临时沙箱仓里跑（临时目录＋真文件件＋注入传输
替身），不碰仓内主检出、不联网；taskbook 考题复用 test_taskbook2 的沙箱与假后端
夹具族（替身件同源复用，本仓先例）。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(RUNTIME / "tests"))
sys.path.insert(0, str(REPO_ROOT / "py"))

import health  # noqa: E402 健康指标面执法面（漂移判读的真身）
import model_snapshot  # noqa: E402 模型快照身份面执法面（金丝雀写手）
import taskbook  # noqa: E402 任务书闸执法面（运行账）
# 待开口：taskbook 的函数级读面（dispatch／collect／cancel／runs 已有登记命令口，
# 本文件已改经 boot.call；其余 load_policy／append_run_event／load_runs／
# summarize_runs／dispatch 的假后端注入无命令口）——待设备开口
# 「可注入替身后端／可指定账路的命令口」。
import test_health as TH  # noqa: E402 夹具族同源复用（沙箱仓＋预注册预期）
from sihruntime.gateway import Gateway  # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import (  # noqa: E402
    IDENTITY_KEYS, OpenAICompatible, _assemble_openai_sse, _from_anthropic_message,
    _sse_events, response_identity)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ledger_mode import session_pin  # noqa: E402 形态钉住（R128.1）〔账本线侧：形态钉住保留〕

TASKBOOK_POLICY_PATH = PATHS.get("core_law") / "taskbook-policy.toml"

# 夹具：与 test_taskbook2 同源的 lint 正样本（施工型书：十节齐、零唠叨词）。
GOOD_SPEC = """# P0-5 模型快照身份微批 · 施工图（mcode 任务书，2026-12-01）

> 你在 /tmp/p0s-sandbox/repo-wt-p0s（git worktree，基线 master，分支 law/p0s）干活。
> 一句话目标：**给运行账补上模型快照身份，并留一行可查的账**。
> 用户裁定（2026-12-01）：「模型快照身份进任务账。」
> 先读：py/taskbook.py、core/law/taskbook-policy.toml。

## 设计（定死，别另起）

1. 派单面：lint 硬闸 → 建场 → 异步起会话 → 落账 dispatched（带 model）。

## 执行受阻协议

宿主闸挡解释器时：绕行命令 `uv run --no-project --python-preference only-system python3` 优先用。

## 考题（先红后绿，新测试件 runtime/tests/test_p0_model_snapshot.py）

先红：运行账没有 model 键；修前实测红点＝dispatched 行缺模型身份。

## 验收（照抄进报告）

`cd runtime && python3 -m unittest discover -s tests -k test_p0_model_snapshot`。

## 边界

不 push、不合并、不 sign。commit（--no-verify）：`feat: P0-5 模型快照身份`

## 报告格式

①先红后绿摘录 ②改动清单 ③考题实跑 ④验收照抄 ⑤偏差如实 ⑥遗留

## 补笔条款

重渲落点：AGENTS.md 与 HANDBOOK.md；重渲时序：最终提交之后跑。
"""

GUIDE_STUB = '''#!/usr/bin/env python3
"""替身 guide（单测用）：渲 AGENTS.md。"""
from pathlib import Path

Path("AGENTS.md").write_text("AGENTS-STUB-CANONICAL\\n", encoding="utf-8")
'''

SIH_STUB = '''#!/usr/bin/env python3
"""替身 runtime/bin/sih（单测用）：渲 HANDBOOK（--check ＝ 逐字节对表）。"""
import sys
from pathlib import Path

CANON = "HANDBOOK-STUB-CANONICAL\\n"
p = Path("docs/HANDBOOK.md")
if "--check" in sys.argv:
    sys.exit(0 if p.is_file() and p.read_text(encoding="utf-8") == CANON else 1)
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(CANON, encoding="utf-8")
'''

GATES_STUB = '''#!/usr/bin/env python3
"""替身 gates（单测用）：出与真 gates 同形的末行 JSON。"""
import json

print("  [stub] gates 替身跑完")
print(json.dumps({"tool": "gates", "status": "ok",
                  "detail": {"failed": []}, "forms_pending": []}, ensure_ascii=False))
'''


def _git(repo: Path, *args: str) -> None:
    import subprocess
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True)
    assert proc.returncode == 0, f"git {' '.join(args)} 红：{proc.stdout}{proc.stderr}"


def _fake_prober(argv):
    return 0, "stub", ""


def _fake_agent():
    """假后端（同 test_taskbook2 夹具族）：在 worktree 里造一单「完工」的工作。"""
    def runner(argv, cwd, out_path, err_path) -> int:
        (cwd / "runtime" / "tests").mkdir(parents=True, exist_ok=True)
        (cwd / "runtime" / "tests" / "test_p0_probe.py").write_text(
            '"""探针。"""\nimport unittest\n\n'
            'class P(unittest.TestCase):\n    def test_green(self):\n'
            '        self.assertTrue(True)\n', encoding="utf-8")
        (cwd / "AGENTS.md").write_text("AGENTS-STUB-CANONICAL\n", encoding="utf-8")
        (cwd / "docs").mkdir(parents=True, exist_ok=True)
        (cwd / "docs" / "HANDBOOK.md").write_text("HANDBOOK-STUB-CANONICAL\n",
                                                  encoding="utf-8")
        _git(cwd, "add", "-A")
        _git(cwd, "commit", "--no-verify", "-m", "feat: P0-5 假后端微批")
        out_path.write_text("假后端产出\n", encoding="utf-8")
        err_path.write_text("", encoding="utf-8")
        return 0
    return runner


def _tb_sandbox(tmp: Path) -> Path:
    """taskbook 沙箱仓（test_taskbook2 同款）＋真 health-policy 复件（金丝雀面用）。"""
    repo = tmp / "repo"
    (repo / "py").mkdir(parents=True)
    (repo / "runtime" / "bin").mkdir(parents=True)
    (repo / "core" / "law").mkdir(parents=True)
    (repo / "py" / "guide.py").write_text(GUIDE_STUB, encoding="utf-8")
    (repo / "py" / "gates.py").write_text(GATES_STUB, encoding="utf-8")
    (repo / "runtime" / "bin" / "sih").write_text(SIH_STUB, encoding="utf-8")
    (repo / "core" / "law" / "gate-ledger.ndjson").write_text(json.dumps({
        "ts": "2026-12-01T00:00:00Z", "commit": "0" * 40, "dirty": False,
        "gates": {"自检": "ok"}, "gates_sha": "stub"}, ensure_ascii=False) + "\n",
        encoding="utf-8")
    shutil_copy_health_policy(repo)
    _git(repo, "init", "-b", "master")
    _git(repo, "config", "user.email", "p0s@example.com")
    _git(repo, "config", "user.name", "p0s")
    _git(repo, "add", "-A")
    _git(repo, "commit", "--no-verify", "-m", "chore: 沙箱基线")
    return repo


def shutil_copy_health_policy(repo: Path) -> None:
    import shutil
    shutil.copy(PATHS.get("core_law") / "health-policy.toml",
                repo / "core" / "law" / "health-policy.toml")


def _probe(root: Path, label: str, model: str, raw) -> dict:
    """发一次金丝雀探针（注入传输替身：raw=None＝端点不给身份键）。"""
    if raw is None:
        raw = {"choices": [{"message": {"content": "pong"}}], "usage": {}}
    def transport(url, headers, payload, timeout_s):
        return raw
    return model_snapshot.canary("https://ep.test/v1", model, root=root,
                                 endpoint_label=label, transport=transport)


def _freeze(root: Path, signer: str = "测试人", day: str = "2026-12-01") -> dict:
    """走完整重冻链：产待签件 → 人签两行 → 落段（机器永不自冻，人签才生效）。"""
    pending = health.refreeze_dry_run(root)
    path = Path(pending["pending"])
    text = path.read_text(encoding="utf-8")
    text = text.replace('signed_by = ""', f'signed_by = "{signer}"')
    text = text.replace('signed_at = ""', f'signed_at = "{day}"')
    path.write_text(text, encoding="utf-8")
    landed = health.refreeze_signed(root, path)
    return {"pending": pending, "landed": landed}


def _policy(root: Path) -> dict:
    return health.load_policy(root / "core" / "law" / "health-policy.toml")


# ==========================================================================
# ① 回包身份正例（runtime 面）
# ==========================================================================
class ResponseIdentityTest(unittest.TestCase):
    """model/system_fingerprint/revision → response_identity → model.responded。"""

    def test_01_response_identity_extracted(self):
        raw = {"model": "glm-5.3", "system_fingerprint": "fp_abc",
               "revision": 7, "choices": []}
        ident = response_identity(raw)
        self.assertEqual(ident, {"model": "glm-5.3", "system_fingerprint": "fp_abc",
                                 "revision": 7})
        # 键缺席不写：回包没有身份键 → 空表（不猜、不伪造）。
        self.assertEqual(response_identity({"choices": []}), {})
        self.assertEqual(response_identity("不是表"), {})
        # 布尔与空串不入身份（不是快照证据）。
        self.assertEqual(response_identity({"model": True, "system_fingerprint": "  ",
                                            "revision": False}), {})

    def _responded(self, raw: dict) -> dict:
        def transport(url, headers, payload, timeout=120):
            return raw
        prov = OpenAICompatible("http://example.invalid", "k", "m", transport=transport)
        with tempfile.TemporaryDirectory() as tmp:
            agents = {"writer": {"id": "writer",
                                 "budget": {"calls": 100, "tokens": 10_000_000}}}
            gw = Gateway(Ledger(Path(tmp) / "ledger.ndjson"),
                         Artifacts(Path(tmp) / "artifacts"), agents, Path(tmp))
            gw.model_call("writer", 0, prov, {"agent": "writer"})
            return [e["payload"] for e in gw.ledger.events
                    if e["type"] == "model.responded"][-1]

    def test_02_responded_carries_identity(self):
        """正例：端口给了身份 → model.responded 带 model_identity（原样抄录）。"""
        ev = self._responded({
            "model": "glm-5.3", "system_fingerprint": "fp_abc",
            "choices": [{"message": {"role": "assistant", "content": "好"}}],
            "usage": {"total_tokens": 9}})
        self.assertEqual(ev["model_identity"],
                         {"model": "glm-5.3", "system_fingerprint": "fp_abc"})

    def test_03_responded_without_identity_has_no_key(self):
        """旧账不漂：端点不给身份键 → 账上没有 model_identity 这个键（不伪造）。"""
        ev = self._responded({
            "choices": [{"message": {"role": "assistant", "content": "好"}}],
            "usage": {"total_tokens": 9}})
        self.assertNotIn("model_identity", ev)
        # 旧键面一字不动（tokens／response_hash 照旧）。
        self.assertIn("tokens", ev)
        self.assertIn("response_hash", ev)

    def test_04_sse_stream_identity_captured(self):
        """SSE 流片身份照抄（OpenAI 系流式每片头带 model／system_fingerprint）。"""
        lines = [
            'data: {"model":"glm-5.3","system_fingerprint":"fp_sse","choices":'
            '[{"delta":{"role":"assistant"},"index":0}]}',
            'data: {"model":"glm-5.3","choices":[{"delta":{"content":"好"},'
            '"finish_reason":"stop","index":0}],"usage":{"total_tokens":5}}',
            "data: [DONE]",
        ]
        raw = _assemble_openai_sse(_sse_events(lines))
        self.assertEqual(raw["model"], "glm-5.3")
        self.assertEqual(raw["system_fingerprint"], "fp_sse")
        # 无身份片的残流不造身份。
        plain = _assemble_openai_sse(_sse_events([
            'data: {"choices":[{"delta":{"content":"x"},'
            '"finish_reason":"stop","index":0}]}',
            "data: [DONE]"]))
        self.assertNotIn("model", plain)

    def test_05_anthropic_model_passthrough(self):
        """anthropic 通道：服务端回的 model 名出口归一时带过（指纹键缺席＝不写）。"""
        anth = {"model": "claude-x", "stop_reason": "end_turn",
                "content": [{"type": "text", "text": "好"}],
                "usage": {"input_tokens": 3, "output_tokens": 2}}
        raw = _from_anthropic_message(anth)
        self.assertEqual(raw["model"], "claude-x")
        self.assertEqual(response_identity(raw), {"model": "claude-x"})
        self.assertNotIn("model", _from_anthropic_message({"content": []}))


# ==========================================================================
# ②③④ 漂移判读（health 面——复用基线冻结／人签发／漂移候选全链）
# ==========================================================================
class CanaryDriftTest(unittest.TestCase):
    """金丝雀台账 → 基线冻结 → 同名换指纹可侦测；unknown 不冒充已钉。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = TH._sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def _policy_text(self) -> str:
        return (self.root / "core" / "law" / "health-policy.toml").read_text(
            encoding="utf-8")

    def test_06_freeze_pins_known_only_and_unknown_stays_unknown(self):
        """③ 正例＋unknown 负例：冻基线只钉已知指纹；unknown 如实另报、不进锚。"""
        row_a = _probe(self.root, "ep1", "glm-5.3",
                       {"model": "glm-5.3", "system_fingerprint": "fp_one"})
        row_b = _probe(self.root, "ep2", "bare-vllm", None)      # 端点不给身份
        self.assertEqual(row_a["status"], "ok")
        self.assertEqual(row_b["status"], "unknown")
        self.assertEqual(row_b["fingerprint"],
                         str(_policy(self.root)["canary"]["unknown_sentinel"]))
        # 冻基线：期望表只收 ok 行（unknown 不冒充已钉）。
        landed = _freeze(self.root)["landed"]
        snaps = _policy(self.root)["baseline"]["model_snapshots"]
        self.assertEqual(sorted(snaps), ["ep1#glm-5.3"],
                         f"unknown 不许进期望锚：{snaps}")
        self.assertTrue(snaps["ep1#glm-5.3"].startswith(
            _policy(self.root)["canary"]["fingerprint_prefix"]))
        detail = health.status(self.root)
        self.assertEqual(detail["indicators"]["model_snapshot_drift"], 0)
        states = {row["key"]: row["state"] for row in detail["snapshots"]}
        self.assertEqual(states.get("ep1#glm-5.3"), "ok")
        self.assertEqual(states.get("ep2#bare-vllm"), "unknown",
                         "无快照能力须如实报 unknown（不冒充已钉）")

    def test_07_same_name_new_fingerprint_is_detected(self):
        """② 同名换指纹负例（可侦测）：期望钉 ms:A → 最新探针 ms:B → 漂移告警。"""
        _probe(self.root, "ep1", "glm-5.3",
               {"model": "glm-5.3", "system_fingerprint": "fp_A"})
        _freeze(self.root)
        before = health.status(self.root)
        self.assertEqual(before["indicators"]["model_snapshot_drift"], 0)
        # 同名模型，服务端换了快照（system_fingerprint 变了）。
        _probe(self.root, "ep1", "glm-5.3",
               {"model": "glm-5.3", "system_fingerprint": "fp_B"})
        after = health.status(self.root)
        self.assertEqual(after["indicators"]["model_snapshot_drift"], 1,
                         "同名换指纹必须被侦测")
        self.assertTrue(after["alarms"], "漂移必须告警")
        self.assertEqual(len(after["candidates"]), 1, "报警出口＝病灶候选")
        self.assertFalse(after["candidates"][0]["landed"], "候选未确认前不许落账")
        self.assertEqual(after["candidates"][0]["indicator"], "model_snapshot_drift")
        rows = {r["key"]: r for r in after["snapshots"]}
        self.assertEqual(rows["ep1#glm-5.3"]["state"], "drifted")
        self.assertEqual(rows["ep1#glm-5.3"]["current"],
                         row_fp := model_snapshot.fingerprint_of(
                             {"model": "glm-5.3", "system_fingerprint": "fp_B"},
                             _policy(self.root)))
        self.assertNotEqual(rows["ep1#glm-5.3"]["baseline"],
                            rows["ep1#glm-5.3"]["current"])

    def test_08_unknown_change_is_not_drift(self):
        """③ unknown 负例：端点停发身份 → unknown 如实另报，不算漂移不告警。"""
        _probe(self.root, "ep1", "glm-5.3",
               {"model": "glm-5.3", "system_fingerprint": "fp_A"})
        _freeze(self.root)
        _probe(self.root, "ep1", "glm-5.3", None)     # 端点不再给身份
        detail = health.status(self.root)
        self.assertEqual(detail["indicators"]["model_snapshot_drift"], 0,
                         "unknown 不算漂移（不冒充已钉，也不误报）")
        self.assertEqual(detail["alarms"], [])
        rows = {r["key"]: r for r in detail["snapshots"]}
        self.assertEqual(rows["ep1#glm-5.3"]["state"], "unknown")

    def test_09_refreeze_human_signoff_covers_snapshots(self):
        """④ 重冻人签：待签件带快照期望；篡改拒；人签落段生效＋记录旧期望；
        漂移后期望变更走重冻（落段后漂移归零）。"""
        _probe(self.root, "ep1", "glm-5.3",
               {"model": "glm-5.3", "system_fingerprint": "fp_A"})
        pending = health.refreeze_dry_run(self.root)
        self.assertIn("old_model_snapshots", pending), "待签件须带旧期望表"
        text = Path(pending["pending"]).read_text(encoding="utf-8")
        self.assertIn("[new_model_snapshots]", text)
        self.assertIn("ep1#glm-5.3", text)
        # 篡改期望 → 来源行失配 → 拒（防事后改数冒签）。
        path = Path(pending["pending"])
        tampered = text.replace('signed_by = ""', 'signed_by = "某甲"').replace(
            'signed_at = ""', 'signed_at = "2026-12-01"')
        marker = None
        for ln in tampered.splitlines():
            if ln.startswith('"ep1#glm-5.3"'):
                marker = ln
                break
        self.assertIsNotNone(marker, "待签件里须有期望行（考题需同步）")
        # 指纹值是 ms:<sha16>——改末位十六进制＝正文被改（来源行必失配）。
        forged = tampered.replace(marker, marker[:-2] + ("0" if marker[-2] != "0"
                                                         else "1") + '"')
        self.assertNotEqual(forged, tampered, "篡改没生效——考题需同步（先红）")
        path.write_text(forged, encoding="utf-8")
        with self.assertRaises(health.HealthError) as ctx:
            health.refreeze_signed(self.root, path)
        self.assertIn("来源", str(ctx.exception))
        # 人签（不篡改）→ 落段生效＋重冻记录带旧期望。
        path.write_text(tampered, encoding="utf-8")
        landed = health.refreeze_signed(self.root, path)
        self.assertTrue(landed["landed"])
        self.assertEqual(landed["new_model_snapshots"], pending["new_model_snapshots"])
        record_path = self.root / "core" / "law" / "health-refreeze.ndjson"
        rows = [json.loads(ln) for ln in
                record_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(rows[-1]["new_model_snapshots"], pending["new_model_snapshots"])
        self.assertIn("old_model_snapshots", rows[-1])
        # 漂移 → 期望变更走重冻人签 → 落段后漂移归零（告警出口不替代基线变更）。
        _probe(self.root, "ep1", "glm-5.3",
               {"model": "glm-5.3", "system_fingerprint": "fp_B"})
        self.assertEqual(health.status(self.root)["indicators"]["model_snapshot_drift"], 1)
        second = _freeze(self.root, signer="测试乙", day="2026-12-02")
        self.assertEqual(second["landed"]["old_model_snapshots"],
                         pending["new_model_snapshots"], "旧期望须留痕")
        policy = _policy(self.root)
        self.assertEqual(health.status(self.root)["indicators"]["model_snapshot_drift"], 0,
                         "新期望落段后漂移归零")
        self.assertEqual(policy["baseline"]["signed_by"], "测试乙")

    def test_10_canary_ledger_closed_set_enforced(self):
        """坏账红：越字段闭集的行 → health 读面红（fail-closed 不静默跳过）。"""
        import health as h
        _probe(self.root, "ep1", "glm-5.3",
               {"model": "glm-5.3", "system_fingerprint": "fp_A"})
        policy = _policy(self.root)
        ledger = self.root / str(policy["canary"]["ledger"])
        with ledger.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": "x", "endpoint": "e", "model": "m",
                                 "status": "ok", "identity": {},
                                 "fingerprint": "fp", "probe_sha256": "p",
                                 "note": "", "sneaky": 1}, ensure_ascii=False) + "\n")
        with self.assertRaises(h.HealthError):
            h.snapshot_states(self.root, policy)
        with self.assertRaises(h.HealthError):
            health.status(self.root)

    def test_11_two_faces_identity_keys_match(self):
        """⑥ 两根对表：py 面 [canary].identity_keys ≡ runtime 面 IDENTITY_KEYS。"""
        policy_keys = [str(k) for k in _policy(self.root)["canary"]["identity_keys"]]
        self.assertEqual(sorted(policy_keys), sorted(IDENTITY_KEYS),
                         "两根身份键闭集对不上（runtime 不 import py——一致性靠考题盯）")
        # runtime 面与 py 面的提取口径同文：同一回包两脸同身份。
        raw = {"model": "m", "system_fingerprint": "fp", "revision": 3}
        self.assertEqual(response_identity(raw),
                         model_snapshot.identity_of(raw, _policy(self.root)))


# ==========================================================================
# ⑤ taskbook 运行账（dispatched 行带 model＋可得到的快照标识）
# ==========================================================================
class TaskbookRunsIdentityTest(unittest.TestCase):
    """运行账补身份：探过→带 model_snapshot；没探过→只有 model；旧账不回红。"""

    def setUp(self) -> None:
        # R128.1：本件测的是**旧路**（写账走旧账面）⇒ 形态钉住 legacy／legacy_only
        # （不许靠「法源缺省碰巧是 legacy」——值支一并，缺省就翻成页账形态，
        # 写账会被「缺页根」fail-closed 拒掉）。会话级覆盖＝登记过的唯一通道，
        # 子进程也继承 ⇒ 进程内与子进程同形态。
        self._mode_pin = session_pin(read_mode="legacy", write_mode="legacy_only")
        self._mode_pin.__enter__()
        self.addCleanup(self._mode_pin.__exit__, None, None, None)
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = _tb_sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)
        self.policy = taskbook.load_policy(TASKBOOK_POLICY_PATH)
        self.spec = self.repo / "spec.md"
        self.spec.write_text(GOOD_SPEC, encoding="utf-8")

    def _dispatch(self, model: str) -> dict:
        return taskbook.dispatch(self.spec, policy=self.policy, backend="mcode-exec",
                                 seat="g", repo_dir=self.repo, model=model,
                                 runner=_fake_agent(), prober=_fake_prober)

    def _runs(self):
        ledger = self.repo / str(self.policy["runs"]["path"])
        return taskbook.load_runs(ledger, self.policy)

    def test_12_dispatched_row_carries_model_and_snapshot(self):
        """正例：探过金丝雀 → dispatched 行带 model＋model_snapshot（ms: 指纹）。"""
        row = _probe(self.repo, "ep1", "glm-5.3",
                     {"model": "glm-5.3", "system_fingerprint": "fp_A"})
        res = self._dispatch("glm-5.3")
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(res["detail"]["model"], "glm-5.3")
        self.assertEqual(res["detail"]["model_snapshot"], row["fingerprint"])
        rows, problems = self._runs()
        self.assertEqual(problems, [], f"运行账装载红：{problems}")
        dispatched = [r for r in rows if r["event"] == "dispatched"][-1]
        self.assertEqual(dispatched["model"], "glm-5.3")
        self.assertEqual(dispatched["model_snapshot"], row["fingerprint"])
        # 汇总面可读（模型身份进入任务账的读出口）。
        summary = taskbook.summarize_runs(rows, self.policy)
        self.assertEqual(summary["runs"][-1]["model"], "glm-5.3")
        self.assertEqual(summary["runs"][-1]["model_snapshot"], row["fingerprint"])

    def test_13_dispatched_without_canary_data_has_model_only(self):
        """没探过 → 行带 model、不带 model_snapshot（可得到才写——不冒充已钉）。"""
        res = self._dispatch("never-probed")
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(res["detail"]["model_snapshot"], "")
        rows, problems = self._runs()
        self.assertEqual(problems, [], f"运行账装载红：{problems}")
        dispatched = [r for r in rows if r["event"] == "dispatched"][-1]
        self.assertEqual(dispatched["model"], "never-probed")
        self.assertNotIn("model_snapshot", dispatched)

    def test_14_old_runs_rows_still_load_and_undeclared_keys_still_red(self):
        """旧账兼容：无 model 键的旧行装载不红；越闭集键仍拒（fail-closed 不松）。"""
        ledger = self.repo / str(self.policy["runs"]["path"])
        old_row = {"run_id": "old-1", "event": "merged", "ts": "2026-11-01T00:00:00Z",
                   "spec_path": "s.md", "spec_sha256": "0" * 64, "branch": "law/old",
                   "worktree": "/tmp/wt", "backend": "mcode-exec", "seat": "g",
                   "session_pid": 1, "output_file": "/tmp/out",
                   "note": "P0-5 之前的旧行（无 model 键）", "steps": []}
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(json.dumps(old_row, ensure_ascii=False) + "\n",
                          encoding="utf-8")
        rows, problems = taskbook.load_runs(ledger, self.policy)
        self.assertEqual(problems, [], f"旧账行不许回红：{problems}")
        self.assertEqual(len(rows), 1)
        # 新行可带可选字段；越闭集的键依旧红。
        taskbook.append_run_event(dict(old_row, run_id="new-1", model="glm-5.3",
                                       model_snapshot="ms:abc"),
                                  ledger, self.policy)
        rows, problems = taskbook.load_runs(ledger, self.policy)
        self.assertEqual(problems, [], f"带可选字段的新行不许红：{problems}")
        with self.assertRaises(taskbook.PolicyError):
            taskbook.append_run_event(dict(old_row, run_id="new-2", sneaky_key="x"),
                                      ledger, self.policy)
        # 缺必填键依旧红（可选字段不豁免必填面）。
        with self.assertRaises(taskbook.PolicyError):
            taskbook.append_run_event({"run_id": "new-3", "event": "dispatched",
                                       "model": "m"}, ledger, self.policy)


# ==========================================================================
# 防回归静态检查（验收批补）：本批新件里 .open( 必须住在 with 里
# ==========================================================================
class NoUnclosedFileGuard(unittest.TestCase):
    """测试资源泄漏防回归：新件里每个 `.open(` 调用必须是 with 的子句。

    病根（2026-12-01 验收实录）：`ledger.open("a").write(...)` 链式写不关句柄
    → ResourceWarning（文件句柄靠 GC 兜底收）。修法＝with；防回归＝AST 静态查
    （确定性行号点名，不玩 GC 时序的运气）——两件新件里出现「不住在 with 里
    的 .open(」即红。判据只扫本批新件（py/model_snapshot.py＋本考题件），不越界。
    """

    GUARD_FILES = (
        PATHS.get("file_py_model_snapshot_py"),
        Path(__file__).resolve(),
    )

    def test_15_every_open_call_sits_inside_with(self) -> None:
        import ast
        violations: list[str] = []
        for path in self.GUARD_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            parents: dict[ast.AST, ast.AST] = {}
            for node in ast.walk(tree):
                for child in ast.iter_child_nodes(node):
                    parents[child] = node
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "open"):
                    continue
                cur, inside_with = node, False
                while cur in parents:
                    cur = parents[cur]
                    if isinstance(cur, ast.With):
                        inside_with = True
                        break
                if not inside_with:
                    violations.append(f"{path.name}:{node.lineno} 的 .open( 不在 with 里")
        self.assertEqual(
            violations, [],
            "文件句柄不住在 with（测试资源泄漏防回归红）：" + "；".join(violations))


if __name__ == "__main__":
    unittest.main()
