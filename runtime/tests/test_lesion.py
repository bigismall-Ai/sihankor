"""病灶台账执法面（lesion）：考题六型——纯机械面。

法源：暂无（病灶判据的数学化候后续立法；本批先码后法、挂黄牌 provisional）；
判据：core/law/lesion-policy.toml（源闭集五值／条目字段闭集／状态机／聚合纪律／接线）。
账：core/law/lesions.ndjson（人报一手账，append-only＋哈希链）。
测试里不抄闭集进断言字面量——闭集的真身在政策件；本文件顶部的「预注册」块是
开考前写死的预期（实现不得回改它去迎合实现）。

考题六型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 源闭集越值拒载：政策件源闭集带重复／账行 source 越闭集 → 红；
  ② 字段闭集缺/多键拒：政策件条目字段闭集少一键／多一键 → 拒载；账行多键／缺键 → 红；
  ③ 状态非法转移拒（cleared→open）、合法转移过（open→dispatched→cleared）；
  ④ 人报口：无证据引用拒报；传感器路不许人报口代写；
  ⑤ 聚合对表：夹具（黄牌 N＋断链 M＋人报 K）→ list 输出恰 N+M+K 且机器路与源文件
     现势一致（改源文件→聚合变，证明是索引不是拷贝）；
  ⑥ 政策件缺段拒载。

诚实面（前置说明，不藏）：本件全在临时沙箱仓里跑（临时目录＋真文件件），不碰仓内
主检出、不联网、不碰 runtime/bench/** 任何文件。
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "py"))

import lesion  # noqa: E402 病灶台账工具执法面（py/lesion.py）

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

POLICY_SRC = PATHS.get("core_law") / "lesion-policy.toml"

# ==========================================================================
# 预注册（开考前写死；实现须对上，不得回改本块去迎合实现）
# ==========================================================================
PRE = {
    "source_closed_set": ["model-coverage-yellow", "registry-broken", "autopsy-finding",
                          "mutation-red", "human-report"],
    "entry_fields": ["id", "source", "evidence_ref", "found_at", "state", "note"],
    "states": ["open", "dispatched", "cleared", "withdrawn"],
    "legal_chain": ["open", "dispatched", "cleared"],
    "illegal_transition": ("cleared", "open"),
    "aggregate_fixture": {"yellow": 3, "broken": 2, "human": 1, "total": 6},
    "aggregate_after_source_change": {"yellow": 4, "broken": 2, "human": 1, "total": 7},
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
"""

_FIX_MC_4 = """[[unit]]
name = "tool-delta"
kind = "tool"
coverage = "provisional"
since = "2026-11-20"
reason = "夹具：改源文件后新增的黄牌（证明聚合是现算索引不是拷贝）"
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
"""


def _sandbox(tmp: Path) -> Path:
    """造沙箱仓：真政策件（照抄仓内真件）＋夹具源件（黄牌 N＋断链 M）。"""
    root = tmp / "repo"
    law = root / "core" / "law"
    law.mkdir(parents=True)
    shutil.copy(POLICY_SRC, law / "lesion-policy.toml")
    (law / "mutations").mkdir()
    (law / "feedback-queue.ndjson").write_text("", encoding="utf-8")
    (law / "model-coverage.toml").write_text(_FIX_MC, encoding="utf-8")
    (law / "enforcement-registry.toml").write_text(_FIX_REG, encoding="utf-8")
    return root


def _policy_text(root: Path) -> str:
    return (root / "core" / "law" / "lesion-policy.toml").read_text(encoding="utf-8")


def _write_policy(root: Path, text: str) -> None:
    (root / "core" / "law" / "lesion-policy.toml").write_text(text, encoding="utf-8")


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


class TestLesionPolicyLoad(unittest.TestCase):
    """①②⑥：装载即验——源闭集越值／字段闭集缺多键／缺段，一律拒载。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_01_source_closed_set_violation_rejected(self) -> None:
        """①源闭集越值拒载：政策件闭集带重复 → 拒载；账行 source 越闭集 → 红。"""
        text = _policy_text(self.root)
        marker = '"mutation-red", "human-report"]'
        self.assertIn(marker, text, "政策件源闭集行形状变了——考题需同步（先红）")
        broken = text.replace(marker, '"mutation-red", "human-report", "human-report"]')
        _write_policy(self.root, broken)
        with self.assertRaises(lesion.LesionError) as ctx:
            lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml")
        self.assertIn("闭集", str(ctx.exception))

        # 回到真件后：账行 source 越闭集 → 红（不是静默吞掉）。
        _write_policy(self.root, text)
        ledger = self.root / "core" / "law" / "lesions.ndjson"
        ledger.write_text(json.dumps({
            "id": "le-bad", "event": "reported", "source": "not-a-source",
            "evidence_ref": "x:1", "found_at": "2026-11-20T00:00:00Z",
            "state": "open", "prev_state": "", "note": "", "ts": "2026-11-20T00:00:00Z",
            "prev": "0000000000000000", "hash": "0" * 16}, ensure_ascii=False) + "\n",
            encoding="utf-8")
        policy = lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml")
        rows, problems = lesion.load_ledger(ledger, policy)
        self.assertEqual(len(rows), 1)
        self.assertTrue(problems, "账行 source 越闭集必须红单")
        self.assertTrue(any("闭集" in p for p in problems), problems)

    def test_02_field_closed_set_violation_rejected(self) -> None:
        """②字段闭集缺/多键拒：政策件少一键／多一键 → 拒载；账行多键／缺键 → 红。"""
        text = _policy_text(self.root)
        marker = 'fields = ["id", "source", "evidence_ref", "found_at", "state", "note"]'
        self.assertIn(marker, text, "政策件条目字段闭集行形状变了——考题需同步（先红）")

        _write_policy(self.root, text.replace(
            marker, 'fields = ["id", "source", "found_at", "state", "note"]'))
        with self.assertRaises(lesion.LesionError) as ctx:
            lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml")
        self.assertIn("字段闭集", str(ctx.exception))

        _write_policy(self.root, text.replace(
            marker, 'fields = ["id", "source", "evidence_ref", "found_at", "state", "note", "oops"]'))
        with self.assertRaises(lesion.LesionError) as ctx:
            lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml")
        self.assertIn("字段闭集", str(ctx.exception))

        _write_policy(self.root, text)
        policy = lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml")
        ledger = self.root / "core" / "law" / "lesions.ndjson"
        base = {"id": "le-x", "event": "reported", "source": "human-report",
                "evidence_ref": "x:1", "found_at": "2026-11-20T00:00:00Z", "state": "open",
                "prev_state": "", "note": "", "ts": "2026-11-20T00:00:00Z",
                "prev": "0000000000000000", "hash": "0" * 16}
        extra = dict(base, oops=1)
        missing = {k: v for k, v in base.items() if k != "note"}
        ledger.write_text(json.dumps(extra, ensure_ascii=False) + "\n"
                          + json.dumps(missing, ensure_ascii=False) + "\n", encoding="utf-8")
        _rows, problems = lesion.load_ledger(ledger, policy)
        self.assertTrue(any("多键" in p for p in problems), problems)
        self.assertTrue(any("缺键" in p for p in problems), problems)

    def test_06_policy_missing_section_rejected(self) -> None:
        """⑥政策件缺段拒载：切掉 [aggregate] → 拒载（点出缺哪段）。"""
        text = _policy_text(self.root)
        _write_policy(self.root, _drop_section(text, "aggregate"))
        with self.assertRaises(lesion.LesionError) as ctx:
            lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml")
        self.assertIn("缺段", str(ctx.exception))
        self.assertIn("aggregate", str(ctx.exception))


class TestLesionStateMachine(unittest.TestCase):
    """③④：人报口与状态机——无证据引用拒报；非法转移拒；合法链过。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_03_illegal_transition_rejected_legal_chain_passes(self) -> None:
        """③状态非法转移拒（cleared→open）／合法转移过（open→dispatched→cleared）。"""
        policy = lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml")
        for state in PRE["states"]:
            self.assertIn(state, policy["entry"]["states"], "状态闭集与预注册对不上")

        row = lesion.report(root=self.root, source="human-report",
                            evidence="runtime/tests/test_lesion.py:③", note="状态机夹具")
        self.assertEqual(row["state"], PRE["legal_chain"][0], "新报病灶的初态不是 open")
        lid = row["id"]

        for target in PRE["legal_chain"][1:]:
            moved = lesion.mark(root=self.root, lesion_id=lid, state=target)
            self.assertEqual(moved["state"], target)

        before = lesion.mark
        with self.assertRaises(lesion.LesionError) as ctx:
            before(root=self.root, lesion_id=lid, state=PRE["illegal_transition"][1])
        self.assertIn("转移", str(ctx.exception))

        # 越态闭集的目标态也拒。
        with self.assertRaises(lesion.LesionError) as ctx:
            lesion.mark(root=self.root, lesion_id=lid, state="not-a-state")
        self.assertIn("闭集", str(ctx.exception))

        # 账是 append-only：报 1 行＋转移 2 行，历史行一字未改。
        ledger = self.root / "core" / "law" / "lesions.ndjson"
        rows, problems = lesion.load_ledger(ledger, policy)
        self.assertEqual(problems, [], problems)
        self.assertEqual(len(rows), 3, rows)
        self.assertEqual([r["event"] for r in rows], ["reported", "marked", "marked"])
        self.assertEqual(rows[0]["state"], "open", "历史行不许被回改")
        self.assertEqual(rows[-1]["state"], "cleared")

    def test_04_report_without_evidence_rejected(self) -> None:
        """④人报口：无证据引用拒报；传感器路不许人报口代写（自动写入归轮 3）。"""
        with self.assertRaises(lesion.LesionError) as ctx:
            lesion.report(root=self.root, source="human-report", evidence="", note="无引用")
        self.assertIn("证据", str(ctx.exception))

        with self.assertRaises(lesion.LesionError) as ctx:
            lesion.report(root=self.root, source="model-coverage-yellow",
                          evidence="core/law/model-coverage.toml#unit/tool-alpha", note="越权代写")
        self.assertIn("人报", str(ctx.exception))

        ledger = self.root / "core" / "law" / "lesions.ndjson"
        self.assertFalse(ledger.exists(), "被拒的报不得落账")

        ok = lesion.report(root=self.root, source="human-report",
                           evidence="runtime/tests/test_lesion.py:④", note="带证据的人报")
        self.assertTrue(ok["evidence_ref"])
        self.assertEqual(ok["source"], "human-report")


class TestLesionAggregate(unittest.TestCase):
    """⑤聚合对表：夹具（黄牌 N＋断链 M＋人报 K）→ 恰 N+M+K；改源文件 → 聚合变。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _sandbox(Path(self._tmp.name))
        self.addCleanup(self._tmp.cleanup)

    def test_05_aggregate_matches_sources_and_is_index_not_copy(self) -> None:
        fix = PRE["aggregate_fixture"]
        lesion.report(root=self.root, source="human-report",
                      evidence="runtime/tests/test_lesion.py:⑤", note="人报夹具")

        rows = lesion.list_lesions(root=self.root)
        self.assertEqual(len(rows), fix["total"], "聚合总数与预注册对不上")
        by_source: dict[str, int] = {}
        for row in rows:
            by_source[row["source"]] = by_source.get(row["source"], 0) + 1
        self.assertEqual(by_source.get("model-coverage-yellow"), fix["yellow"], by_source)
        self.assertEqual(by_source.get("registry-broken"), fix["broken"], by_source)
        self.assertEqual(by_source.get("human-report"), fix["human"], by_source)

        # 索引不是拷贝：机器路不入账（账里只有人报行）。
        ledger = self.root / "core" / "law" / "lesions.ndjson"
        ledger_rows, problems = lesion.load_ledger(
            ledger, lesion.load_policy(self.root / "core" / "law" / "lesion-policy.toml"))
        self.assertEqual(problems, [], problems)
        self.assertEqual(len(ledger_rows), fix["human"], "机器路病灶不得拷进账")
        self.assertTrue(all(r["source"] == "human-report" for r in ledger_rows))

        # 改源文件 → 聚合现算变（证明是索引不是快照）。
        mc = self.root / "core" / "law" / "model-coverage.toml"
        mc.write_text(mc.read_text(encoding="utf-8") + _FIX_MC_4, encoding="utf-8")
        after = PRE["aggregate_after_source_change"]
        rows2 = lesion.list_lesions(root=self.root)
        self.assertEqual(len(rows2), after["total"], "改源文件后聚合没变——不是现算索引")
        by_source2: dict[str, int] = {}
        for row in rows2:
            by_source2[row["source"]] = by_source2.get(row["source"], 0) + 1
        self.assertEqual(by_source2.get("model-coverage-yellow"), after["yellow"], by_source2)

        # 状态过滤：人报行可流转，过滤照闭集走。
        filtered = lesion.list_lesions(root=self.root, state="open")
        self.assertTrue(all(r["state"] == "open" for r in filtered), filtered)
        self.assertEqual(len(filtered), after["total"], "夹具里全在 open 态")


if __name__ == "__main__":
    unittest.main()
