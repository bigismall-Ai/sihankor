"""批 6：全量读取工具 `dump`——真造「大结果」，验「大结果必转指针」与 expand 救场。

覆盖五件事：
  一 dump 一次返回整份文件全文，行数与 sha 正确（不设 start/end）；
  二 大结果经装配器后**真的**变指针卡（mode=pointer，不是靠调用方自报）；
  三 指针卡带 total_lines，expand 能取回中段且与原文逐字相同；
  四 unit 预算不被「总预算给大一点」绕过：预算再大，单节超 4000 token 仍转指针；
  五 调用与结果照常走网关记账（tool.invoked／tool.returned＋summary）。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.devices import PLATES  # noqa: E402
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

AGENT = {
    "id": "writer", "charter": "写手", "provider": "scripted-writer", "model": "demo",
    "tools": ["read_file", "dump", "expand"],
    "budget": {"calls": 30, "tokens": 200000, "context_tokens": 4000},
}


def _gateway(tmp: Path, agent: dict | None = None):
    work = tmp / "work"
    work.mkdir(exist_ok=True)
    ledger = Ledger(tmp / "ledger.ndjson")
    artifacts = Artifacts(tmp / "artifacts")
    gw = Gateway(ledger, artifacts, {"writer": agent or AGENT}, work,
                 require_approval=False)
    return gw, ledger, artifacts


def _long_lines(count: int, width: int) -> list[str]:
    return [f"第 {i:04d} 行 " + "x" * width for i in range(1, count + 1)]


def _dump_and_assemble(tmp: Path, result: dict, budget: int) -> dict:
    """把一条 dump 结果装一轮，返回 assemble_for_turn 的完整结果。"""
    artifacts = Artifacts(tmp / "artifacts")
    out_hash = artifacts.put(result)
    history = [{"tool": "dump", "args": {"path": result["path"]},
                "result": result, "out_hash": out_hash}]
    return ctxmod.assemble_for_turn(
        agent=AGENT, task="统计这个文件", history=history, session="s", turn=0,
        step="investigate", artifacts_dir=tmp / "artifacts", budget=budget)


class DumpDevice(unittest.TestCase):
    def test_returns_full_text_and_line_count(self):
        """一次给全文：text 逐字等于文件，lines 是全文行数，sha 是全文 sha16。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            text = "\n".join(_long_lines(120, 8))
            (tmp / "work" / "data.txt").write_text(text, encoding="utf-8")

            got = gw.invoke("writer", "dump", {"path": "data.txt"})
            self.assertNotIn("error", got, got)
            self.assertEqual(got["path"], "data.txt")
            self.assertEqual(got["text"], text)          # 全文，不是行段
            self.assertEqual(got["lines"], 120)
            self.assertEqual(got["sha"], sha16(text))
            self.assertEqual(set(got), {"path", "text", "lines", "sha"})
            # 结果照常入物件库（下游 expand 从这里取件）
            self.assertEqual(artifacts.get(sha16(canonical_json(got))), got)

    def test_plate_is_readonly_auto(self):
        plate = PLATES["dump"]
        self.assertFalse(plate["effect"])
        self.assertEqual(plate["risk"], "auto")
        self.assertNotIn("store", plate)
        self.assertIn("全文", plate["spec"])
        self.assertIn("expand", plate["spec"])

    def test_missing_file_and_escape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, ledger, _artifacts = _gateway(tmp)
            missing = gw.invoke("writer", "dump", {"path": "nope.txt"})
            self.assertTrue(missing.get("rejected"), missing)
            self.assertIn("不是文件", missing["error"])

            escape = gw.invoke("writer", "dump", {"path": "../outside.txt"})
            self.assertTrue(escape.get("rejected"), escape)
            self.assertIn("越界", escape["error"])

            rejected = [e for e in ledger.events if e["type"] == "tool.rejected"]
            self.assertEqual(len(rejected), 2)
            self.assertEqual({e["payload"]["tool"] for e in rejected}, {"dump"})

    def test_tool_badged_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            agent = dict(AGENT, tools=["read_file"])
            gw, _ledger, _artifacts = _gateway(tmp, agent)
            with self.assertRaises(Reject) as cm:
                gw.invoke("writer", "dump", {"path": "x.txt"})
            self.assertEqual(cm.exception.rule, "AGT-02")


class DumpPointerFlow(unittest.TestCase):
    def test_big_dump_becomes_pointer(self):
        """>当前 LONG_TEXT 阈值 → 装配后真是指针卡。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, _artifacts = _gateway(tmp)
            lines = _long_lines(ctxmod.LONG_TEXT // 80 + 1, 80)
            text = "\n".join(lines)
            (tmp / "work" / "big.txt").write_text(text, encoding="utf-8")

            got = gw.invoke("writer", "dump", {"path": "big.txt"})
            self.assertNotIn("error", got, got)
            self.assertGreater(len(got["text"]), ctxmod.LONG_TEXT)

            built = _dump_and_assemble(tmp, got, budget=4000)
            ptrs = [s for s in built["blob"]["sections"] if s["mode"] == "pointer"]
            self.assertEqual(len(ptrs), 1, built["blob"]["sections"])
            self.assertEqual(ptrs[0]["kind"], "tool-result")
            payload = built["request"]["history"][0]["result"]
            self.assertTrue(payload["pointer"].startswith("artifact:"), payload)
            self.assertEqual(payload["total_lines"], len(lines))
            self.assertEqual(payload["expand_tool"], "expand")
            self.assertGreater(payload["size_bytes"], ctxmod.LONG_TEXT)

    def test_pointer_card_then_expand_middle(self):
        """指针卡带 total_lines；expand 按行取回中段 == dump 原文子串。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, _artifacts = _gateway(tmp)
            lines = _long_lines(200, 80)
            text = "\n".join(lines)
            (tmp / "work" / "big.txt").write_text(text, encoding="utf-8")
            got = gw.invoke("writer", "dump", {"path": "big.txt"})
            built = _dump_and_assemble(tmp, got, budget=4000)
            ptr = built["request"]["history"][0]["result"]
            self.assertEqual(ptr["total_lines"], got["lines"])

            back = gw.invoke("writer", "expand",
                             {"ref": ptr["pointer"], "start": 50, "end": 60}, turn=1)
            self.assertNotIn("error", back, back)
            self.assertEqual(back["text"], "\n".join(lines[49:60]))
            self.assertIn(back["text"], text)
            self.assertEqual((back["start"], back["end"], back["total_lines"]),
                             (50, 60, 200))
            self.assertEqual(back["sha"], got["sha"])     # 同源：整份正文 sha 一致
            self.assertFalse(back["truncated"])

    def test_unit_budget_not_bypassed_by_big_total_budget(self):
        """总预算给到很大也不许内联：单节超 unit_budget=4000 token 必须转指针。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, _artifacts = _gateway(tmp)
            lines = _long_lines(ctxmod.LONG_TEXT // 100 + 1, 100)
            (tmp / "work" / "huge.txt").write_text("\n".join(lines), encoding="utf-8")
            got = gw.invoke("writer", "dump", {"path": "huge.txt"})

            built = _dump_and_assemble(tmp, got, budget=200000)  # 份额上限 32000 token
            ptrs = [s for s in built["blob"]["sections"] if s["mode"] == "pointer"]
            self.assertEqual(len(ptrs), 1, built["blob"]["sections"])
            self.assertLessEqual(ptrs[0]["tokens"], 4000)        # 指针卡自身很小
            self.assertTrue(built["request"]["history"][0]["result"]["pointer"]
                            .startswith("artifact:"))

    def test_forced_inline_big_dump_rejected(self):
        """强内联大 dump → 装配器拒装（CTX-16：超单元预算必须转指针）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            artifacts = Artifacts(tmp / "artifacts")
            lines = _long_lines(ctxmod.LONG_TEXT // 80 + 1, 80)
            result = {"path": "big.txt", "text": "\n".join(lines),
                      "lines": len(lines), "sha": sha16("\n".join(lines))}
            out_hash = artifacts.put(result)
            sec = ctxmod._tool_section({"tool": "dump", "args": {"path": "big.txt"},
                                        "result": result, "out_hash": out_hash})
            self.assertEqual(sec["mode"], "pointer")     # 装配单构造侧已转指针
            sec["mode"] = "inline"                        # 故意越权强内联
            plan = {"task": {"budget": 200000, "agent": "writer", "round": 0},
                    "section": [sec]}
            mod = ctxmod._assembler()
            reg = ctxmod.registry()
            with self.assertRaises(mod.AssembleError) as cm:
                mod.assemble(plan, reg, tmp / "artifacts", allow_foreign=True)
            self.assertIn("单元预算", str(cm.exception))


class DumpLedger(unittest.TestCase):
    def test_invoked_and_returned_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, ledger, artifacts = _gateway(tmp)
            text = "\n".join(_long_lines(40, 5))
            (tmp / "work" / "s.txt").write_text(text, encoding="utf-8")
            got = gw.invoke("writer", "dump", {"path": "s.txt"},
                            turn=3, step="investigate")

            invoked = [e for e in ledger.events if e["type"] == "tool.invoked"]
            self.assertEqual(len(invoked), 1)
            self.assertEqual(invoked[0]["payload"]["tool"], "dump")
            self.assertEqual((invoked[0]["payload"]["turn"],
                              invoked[0]["payload"]["step"]), (3, "investigate"))

            returned = [e for e in ledger.events if e["type"] == "tool.returned"]
            self.assertEqual(len(returned), 1)
            summary = returned[0]["payload"]["summary"]
            self.assertEqual(summary["path"], "s.txt")
            self.assertEqual(summary["lines"], 40)
            self.assertEqual(summary["sha"], got["sha"])
            self.assertEqual(artifacts.get(returned[0]["payload"]["out_hash"]), got)


if __name__ == "__main__":
    unittest.main()
