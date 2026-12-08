"""健康指标面执法面（health）：考题六型——纯机械面。

法源：暂无（健康指标的数学化候后续立法；本批先码后法、挂黄牌 provisional）；
判据：core/law/health-policy.toml（指标闭集／指标口径／基线段／重冻纪律／漂移阈）。
测试里不抄闭集进断言字面量——闭集的真身在政策件；本文件顶部的「预注册」块是
开考前写死的预期（实现不得回改它去迎合实现）。

考题六型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 五指标现算对表：夹具各源（黄牌 N／断链 M／人报 K／红门 J／升级清单 M）
     → 指标恰等于手数（夹具改动 → 指标跟着变，证明是现算不是快照）；
  ② 基线指纹：改法源侧源件 → 指纹失配报警「基线过期须重冻」，**不**当漂移误报；
  ③ 漂移：劣化超阈 → 报警产候选（**未落账**）；人跑确认命令 → 台账 open＋1；
     改善方向不报警；
  ④ 重冻：无签发件执行拒；伪签发件（无来源行／正文被改）拒；带签件落段＋记录旧值；
  ⑤ 指标闭集／阈越值拒载（闭集带重复／指标段越闭集／阈为负／阈键越闭集）；
  ⑥ 政策件缺段拒载。

诚实面（前置说明，不藏）：本件全在临时沙箱仓里跑（临时目录＋真文件件），不碰仓内
主检出、不联网、不碰 runtime/bench/** 任何文件。
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import health  # noqa: E402 健康指标面工具执法面（py/health.py）
import lesion  # noqa: E402 病灶台账工具执法面（lesion 件）｜待开口：病灶台账的沙箱仓可指读写面（report/load_policy/load_ledger/derive_human；登记命令 lesion 的 report/list 只认仓根，覆盖不了沙箱根）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

HEALTH_POLICY_SRC = PATHS.get("core_law") / "health-policy.toml"
LESION_POLICY_SRC = PATHS.get("core_law") / "lesion-policy.toml"

# ==========================================================================
# 预注册（开考前写死；实现须对上，不得回改本块去迎合实现）
# ==========================================================================
PRE = {
    "indicators": {
        "yellow_count": 3,        # 夹具 model-coverage.toml 的 provisional 黄牌数
        "broken_count": 2,        # 夹具 enforcement-registry.toml 的 broken 断链数
        "lesion_open": 1,         # 夹具病灶台账人报行的 open 数
        "gate_red_drift": 1,      # 夹具门禁台账最近一行的红门数（基线红名单为空）
        "ruling_backlog": 5,      # 夹具 model-coverage.toml 的升级清单行数
        "model_snapshot_drift": 0,  # P0-5：夹具无金丝雀台账＝无期望可对＝漂移 0
    },
    "after_source_change": {
        "yellow_count": 4,        # 加一张黄牌 → 指标跟着变（现算不是快照）
    },
    "drift_indicator": "lesion_open",
    "drift_delta": 1,            # 人报 K→K+1 → 劣化 1 格（阈 1 → 达阈即报）
    "threshold": 1,
    "fingerprint_file": "core/law/model-coverage.toml",
    "forged_legal_id": "le-forged",
}

_FIX_MC = """[registry]
schema = "model-coverage@1"

[[unit]]
name = "tool-alpha"
kind = "tool"
coverage = "provisional"
since = "2026-11-20"
reason = "夹具：待补数学模型"

[[unit]]
name = "tool-beta"
kind = "tool"
coverage = "provisional"
since = "2026-11-20"
reason = "夹具：待补数学模型"

[[unit]]
name = "tool-gamma"
kind = "tool"
coverage = "provisional"
since = "2026-11-20"
reason = "夹具：待补数学模型"

[[unit]]
name = "tool-green"
kind = "tool"
coverage = "modeled"
anchor = "ruling"
ruling = "bench-law"
since = "2026-11-20"

[[upgrade_queue]]
name = "tool-alpha"
ruling = "bench-law"
since = "2026-11-20"
status = "待签"

[[upgrade_queue]]
name = "tool-beta"
ruling = "bench-law"
since = "2026-11-20"
status = "待签"

[[upgrade_queue]]
name = "tool-gamma"
ruling = "bench-law"
since = "2026-11-20"
status = "待签"

[[upgrade_queue]]
name = "tool-delta"
ruling = "bench-law"
since = "2026-11-20"
status = "待签"

[[upgrade_queue]]
name = "tool-eps"
ruling = "bench-law"
since = "2026-11-20"
status = "待签"
"""

_FIX_MC_EXTRA = """
[[unit]]
name = "tool-delta"
kind = "tool"
coverage = "provisional"
since = "2026-11-20"
reason = "夹具：改源文件后新增的黄牌（证明指标是现算不是快照）"
"""

_FIX_REG = """[registry]
schema = "enforcement-registry@1"

[[entry]]
fact_id = "AGT-01"
status = "enforced"

[[entry]]
fact_id = "AGT-02"
status = "broken"

[[entry]]
fact_id = "AGT-03"
status = "broken"

[[entry]]
fact_id = "AGT-04"
status = "pure_law"
"""

_FIX_GATE_LEDGER = json.dumps({
    "ts": "2026-11-20T00:00:00Z",
    "commit": "0" * 40,
    "dirty": False,
    "gates": {"自检": "ok", "自报": "reject", "接门": "ok"},
}, ensure_ascii=False) + "\n"


def _sandbox(tmp: Path) -> Path:
    """造沙箱仓：真政策件（照抄仓内真件）＋夹具源件。"""
    root = tmp / "repo"
    law = root / "core" / "law"
    law.mkdir(parents=True)
    shutil.copy(HEALTH_POLICY_SRC, law / "health-policy.toml")
    shutil.copy(LESION_POLICY_SRC, law / "lesion-policy.toml")
    (law / "model-coverage.toml").write_text(_FIX_MC, encoding="utf-8")
    (law / "enforcement-registry.toml").write_text(_FIX_REG, encoding="utf-8")
    (law / "gate-ledger.ndjson").write_text(_FIX_GATE_LEDGER, encoding="utf-8")
    # 病灶台账人报一手行（用病灶台账自己的写手落行——哈希链自洽，不手抄链）
    lesion.report(root=root, source="human-report",
                  evidence="runtime/tests/test_health.py:夹具", note="夹具人报")
    return root


def _policy_text(root: Path) -> str:
    return (root / "core" / "law" / "health-policy.toml").read_text(encoding="utf-8")


def _write_policy(root: Path, text: str) -> None:
    (root / "core" / "law" / "health-policy.toml").write_text(text, encoding="utf-8")


def _drop_section(text: str, name: str) -> str:
    """从 TOML 文本里整段切掉一张表（含 [name.x] 子表，到下一张别的表头为止）。"""
    lines = text.splitlines()
    out: list[str] = []
    skipping = False
    for line in lines:
        stripped = line.strip()
        if stripped == f"[{name}]" or stripped.startswith(f"[{name}."):
            skipping = True
            continue
        if skipping:
            if stripped.startswith("[") and not stripped.startswith(f"[{name}."):
                skipping = False
                out.append(line)
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def _freeze(root: Path, signer: str = "测试人", day: str = "2026-11-20") -> dict:
    """走完整重冻链：产待签件 → 人签两行 → 落段（机器永不自冻，人签才生效）。"""
    pending = health.refreeze_dry_run(root)
    path = Path(pending["pending"])
    text = path.read_text(encoding="utf-8")
    text = text.replace('signed_by = ""', f'signed_by = "{signer}"')
    text = text.replace('signed_at = ""', f'signed_at = "{day}"')
    path.write_text(text, encoding="utf-8")
    landed = health.refreeze_signed(root, path)
    return {"pending": pending, "landed": landed}


def _ledger_rows(root: Path) -> list[dict]:
    lp = lesion.load_policy(root / "core" / "law" / "lesion-policy.toml")
    rows, problems = lesion.load_ledger(root / "core" / "law" / "lesions.ndjson", lp)
    assert not problems, problems
    return rows


def _open_count(root: Path) -> int:
    lp = lesion.load_policy(root / "core" / "law" / "lesion-policy.toml")
    rows, problems = lesion.load_ledger(root / "core" / "law" / "lesions.ndjson", lp)
    assert not problems, problems
    entries = lesion.derive_human(rows, lp)
    return sum(1 for e in entries if e["state"] == "open")


class TestHealthIndicators(unittest.TestCase):
    """①五指标现算对表：指标恰等于手数；改源文件 → 指标跟着变（现算不是快照）。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_01_five_indicators_match_hand_count(self) -> None:
        """①五指标现算对表（夹具各源 → 指标恰等于手数）。"""
        detail = health.status(self.root)
        got = detail["indicators"]
        self.assertEqual(got, PRE["indicators"],
                         f"指标与手数对不上：{got} ≠ {PRE['indicators']}")

        # 闭集真身在政策件——测试不抄闭集进断言字面量。
        policy = health.load_policy(self.root / "core" / "law" / "health-policy.toml")
        self.assertEqual(sorted(got), sorted(policy["schema"]["indicator_closed_set"]))

        # 改源文件 → 指标跟着变（证明是现算索引不是快照）。
        mc = self.root / "core" / "law" / "model-coverage.toml"
        mc.write_text(mc.read_text(encoding="utf-8") + _FIX_MC_EXTRA, encoding="utf-8")
        after = health.status(self.root)["indicators"]
        self.assertEqual(after["yellow_count"], PRE["after_source_change"]["yellow_count"],
                         "改源文件后指标没变——不是现算")
        self.assertEqual(after["ruling_backlog"], PRE["indicators"]["ruling_backlog"])

        # 冻基线后：红门进了基线红名单 → 差集归零（相对基线，不是绝对红数）。
        _freeze(self.root)
        frozen = health.status(self.root)
        self.assertEqual(frozen["baseline_state"], "frozen")
        self.assertEqual(frozen["indicators"]["gate_red_drift"], 0,
                         "基线红名单收了红门 → 差集应归零")


class TestHealthBaselineFingerprint(unittest.TestCase):
    """②基线指纹：源文件变 → 指纹失配报「基线过期」，不当漂移误报。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_02_fingerprint_mismatch_reports_stale_baseline_not_drift(self) -> None:
        """②改法源侧源件 → 基线过期报警；不报漂移（不是指标退化）。"""
        _freeze(self.root)
        before = health.status(self.root)
        self.assertEqual(before["baseline_expired"], False)
        self.assertEqual(before["drift"], [])
        self.assertEqual(before["indicators"]["yellow_count"], PRE["indicators"]["yellow_count"])

        mc = self.root / "core" / "law" / "model-coverage.toml"
        mc.write_text(mc.read_text(encoding="utf-8") + _FIX_MC_EXTRA, encoding="utf-8")

        after = health.status(self.root)
        self.assertTrue(after["baseline_expired"], "源件变了基线指纹必须失配")
        self.assertTrue(any("基线过期" in a for a in after["alarms"]), after["alarms"])
        self.assertTrue(any(PRE["fingerprint_file"] in m["file"]
                            for m in after["fingerprint"]["mismatched"]),
                        after["fingerprint"]["mismatched"])
        # 关键：不是漂移误报——基线不可信时不产漂移、不产候选。
        self.assertEqual(after["drift"], [], "基线过期时不得当漂移误报")
        self.assertEqual(after["candidates"], [], "基线过期时不得产候选")
        # 指标本身照现算（现数没丢）。
        self.assertEqual(after["indicators"]["yellow_count"],
                         PRE["after_source_change"]["yellow_count"])


class TestHealthDrift(unittest.TestCase):
    """③漂移：劣化超阈 → 产候选（未落账）；人确认 → 台账 open＋1；改善不报。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_03_drift_alarm_produces_candidate_then_human_confirm(self) -> None:
        """③劣化超阈→候选（未落账）；人跑确认命令→台账 open＋1；改善不报警。"""
        _freeze(self.root)
        self.assertEqual(_open_count(self.root), PRE["indicators"]["lesion_open"])

        # 劣化：人报台账多一行（病灶台账人报口；不碰法源侧源件 → 指纹不失配）。
        lesion.report(root=self.root, source="human-report",
                      evidence="runtime/tests/test_health.py:劣化夹具", note="劣化")
        detail = health.status(self.root)
        self.assertEqual(len(detail["drift"]), 1, detail["drift"])
        row = detail["drift"][0]
        self.assertEqual(row["indicator"], PRE["drift_indicator"])
        self.assertEqual(row["delta"], PRE["drift_delta"])
        self.assertEqual(row["threshold"], PRE["threshold"])
        self.assertEqual(row["baseline"], PRE["indicators"]["lesion_open"])
        self.assertEqual(row["current"], PRE["indicators"]["lesion_open"] + 1)

        # 报警只产候选：不落账（台账行数没被 health 改动）。
        self.assertEqual(len(detail["candidates"]), 1, detail["candidates"])
        cand = detail["candidates"][0]
        self.assertFalse(cand["landed"], "候选未确认前不许落账")
        self.assertEqual(cand["source"], "human-report")
        self.assertTrue(cand["evidence_ref"].startswith("core/law/health-policy.toml#drift/"))
        self.assertIn("py/lesion.py report human-report", cand["confirm_command"])
        before_rows = len(_ledger_rows(self.root))
        self.assertEqual(before_rows, 2, "夹具应有 1 行人报＋1 行劣化人报")
        self.assertEqual(_open_count(self.root), PRE["indicators"]["lesion_open"] + 1,
                         "报警不得自己落账（open 数不该被 health 改动）")

        # 人跑确认命令 → 台账 open＋1（闸①：账面的入口是人确认）。
        cmd = cand["confirm_command"]
        proc = subprocess.run(shlex.split(cmd), cwd=str(REPO_ROOT),
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(_open_count(self.root),
                         PRE["indicators"]["lesion_open"] + 2,
                         "人确认后台账 open 应＋1")

        # 改善方向不报警：撤掉劣化行 → 现势回落 → 无漂移无候选。
        (self.root / "core" / "law" / "lesions.ndjson").unlink()
        better = health.status(self.root)
        self.assertEqual(better["drift"], [], "改善方向不报警")
        self.assertEqual(better["candidates"], [])
        self.assertEqual(better["alarms"], [])


class TestHealthRefreeze(unittest.TestCase):
    """④重冻：无签发件拒；伪签发件拒；带签件落段＋记录旧值。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_04_refreeze_requires_human_signature(self) -> None:
        """④重冻纪律：无签发件执行拒；伪签发件拒；带签件落段＋记录旧值。"""
        # (a) 无签发件执行拒——机器永不自冻。
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = health.main(["health", "--root", str(self.root), "refreeze"])
        self.assertEqual(code, 1, "无签发件的重冻必须被拒")
        self.assertIn("机器永不自冻", buf.getvalue())

        # (b) 伪签发件：无来源行 → 拒。
        forged = self.root / "core" / "law" / "forged-signed.toml"
        forged.write_text('signed_by = "某甲"\nsigned_at = "2026-11-20"\n'
                          'new_values = { yellow_count = 0 }\n', encoding="utf-8")
        with self.assertRaises(health.HealthError) as ctx:
            health.refreeze_signed(self.root, forged)
        self.assertIn("来源", str(ctx.exception))

        # (c) 伪签发件：来源行在但正文被改 → 拒。
        pending = health.refreeze_dry_run(self.root)
        ppath = Path(pending["pending"])
        text = ppath.read_text(encoding="utf-8")
        text = text.replace('signed_by = ""', 'signed_by = "某甲"')
        text = text.replace('signed_at = ""', 'signed_at = "2026-11-20"')
        tampered_lines = []
        for ln in text.splitlines():
            if ln.startswith("new_values = "):
                ln = ln.replace("yellow_count = 3", "yellow_count = 9")
            tampered_lines.append(ln)
        tampered = "\n".join(tampered_lines) + "\n"
        self.assertNotEqual(tampered, text, "篡改没生效——考题需同步（先红）")
        ppath.write_text(tampered, encoding="utf-8")
        with self.assertRaises(health.HealthError) as ctx:
            health.refreeze_signed(self.root, ppath)
        self.assertIn("来源", str(ctx.exception))

        # (d) 带签件落段＋记录旧值。
        first = _freeze(self.root)
        policy = health.load_policy(self.root / "core" / "law" / "health-policy.toml")
        self.assertEqual(policy["baseline"]["state"], "frozen")
        self.assertEqual(policy["baseline"]["signed_by"], "测试人")
        self.assertEqual(policy["baseline"]["values"]["yellow_count"],
                         PRE["indicators"]["yellow_count"])

        # 改现势（加一张黄牌）→ 再重冻 → 旧值进记录。
        mc = self.root / "core" / "law" / "model-coverage.toml"
        mc.write_text(mc.read_text(encoding="utf-8") + _FIX_MC_EXTRA, encoding="utf-8")
        second = _freeze(self.root, signer="测试乙", day="2026-11-21")
        landed = second["landed"]
        self.assertEqual(landed["old_values"]["yellow_count"],
                         PRE["indicators"]["yellow_count"], "旧值没记进重冻记录")
        self.assertEqual(landed["new_values"]["yellow_count"],
                         PRE["after_source_change"]["yellow_count"])
        self.assertEqual(landed["signed_by"], "测试乙")

        policy = health.load_policy(self.root / "core" / "law" / "health-policy.toml")
        self.assertEqual(policy["baseline"]["values"]["yellow_count"],
                         PRE["after_source_change"]["yellow_count"], "落段没生效")
        self.assertTrue(policy["baseline"]["fingerprints"], "落段须写基线指纹")

        record_path = self.root / "core" / "law" / "health-refreeze.ndjson"
        rows = [json.loads(ln) for ln in record_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(rows), 2, "重冻记录只追加，一冻一行")
        self.assertEqual(rows[0]["old_values"], first["landed"]["old_values"])
        self.assertEqual(rows[1]["old_values"]["yellow_count"],
                         PRE["indicators"]["yellow_count"])
        self.assertEqual(rows[1]["new_values"]["yellow_count"],
                         PRE["after_source_change"]["yellow_count"])
        self.assertEqual(rows[1]["signed_by"], "测试乙")


class TestHealthPolicyLoad(unittest.TestCase):
    """⑤⑥装载即验：指标闭集／阈越值拒载；政策件缺段拒载。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_05_indicator_closed_set_and_threshold_violations_rejected(self) -> None:
        """⑤指标闭集带重复／指标段越闭集／阈为负／阈键越闭集 → 一律拒载。"""
        text = _policy_text(self.root)
        marker = ('indicator_closed_set = ["yellow_count", "broken_count", "lesion_open", '
                  '"gate_red_drift", "ruling_backlog", "model_snapshot_drift"]')
        self.assertIn(marker, text, "政策件指标闭集行形状变了——考题需同步（先红）")

        _write_policy(self.root, text.replace(
            marker,
            'indicator_closed_set = ["yellow_count", "yellow_count", "lesion_open", '
            '"gate_red_drift", "ruling_backlog", "model_snapshot_drift"]'))
        with self.assertRaises(health.HealthError) as ctx:
            health.load_policy(self.root / "core" / "law" / "health-policy.toml")
        self.assertIn("闭集", str(ctx.exception))

        _write_policy(self.root, text.replace(
            "[indicators.yellow_count]\n", "[indicators.not_a_metric]\n"))
        with self.assertRaises(health.HealthError) as ctx:
            health.load_policy(self.root / "core" / "law" / "health-policy.toml")
        self.assertIn("闭集", str(ctx.exception))

        _write_policy(self.root, text.replace(
            'warn_delta = { yellow_count = 1, broken_count = 1, lesion_open = 1, '
            'gate_red_drift = 1, ruling_backlog = 1, model_snapshot_drift = 1 }',
            'warn_delta = { yellow_count = -1, broken_count = 1, lesion_open = 1, '
            'gate_red_drift = 1, ruling_backlog = 1, model_snapshot_drift = 1 }'))
        with self.assertRaises(health.HealthError) as ctx:
            health.load_policy(self.root / "core" / "law" / "health-policy.toml")
        self.assertIn("越值", str(ctx.exception))

        _write_policy(self.root, text.replace(
            'warn_delta = { yellow_count = 1, broken_count = 1, lesion_open = 1, '
            'gate_red_drift = 1, ruling_backlog = 1, model_snapshot_drift = 1 }',
            'warn_delta = { yellow_count = 1, broken_count = 1, lesion_open = 1, '
            'gate_red_drift = 1, ruling_backlog = 1, not_a_metric = 1 }'))
        with self.assertRaises(health.HealthError) as ctx:
            health.load_policy(self.root / "core" / "law" / "health-policy.toml")
        self.assertIn("闭集", str(ctx.exception))

    def test_06_policy_missing_section_rejected(self) -> None:
        """⑥政策件缺段拒载：切掉 [drift]／[baseline] → 拒载（点出缺哪段）。"""
        text = _policy_text(self.root)
        for section in ("drift", "baseline"):
            _write_policy(self.root, _drop_section(text, section))
            with self.assertRaises(health.HealthError) as ctx:
                health.load_policy(self.root / "core" / "law" / "health-policy.toml")
            self.assertIn("缺段", str(ctx.exception))
            self.assertIn(section, str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
