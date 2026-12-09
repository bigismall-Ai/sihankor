"""批 5：按行取回工具 `expand` 的正例与负例。

覆盖四件事：
  一 长结果 → 指针卡（带 total_lines）→ expand 取回中段 → 得到原文子串；
  二 行号越界／ref 形不合 → 拒（错误可读，且账上留 tool.rejected）；
  三 expand 取回的大结果再进装配面仍受单元预算约束（超限仍转指针）；
  四 取回也走网关：tool.invoked 与结果物件都在账上。
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
from sihruntime.devices import (  # noqa: E402
    EXPAND_MAX_CHARS, EXPAND_MAX_LINES, PLATES, document_text, expand,
)
from sihruntime.gateway import Gateway, Reject  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

AGENT = {
    "id": "writer", "charter": "写手", "provider": "scripted-writer", "model": "demo",
    "tools": ["read_file", "expand"],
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


def _pointer_from(tmp: Path, artifacts: Artifacts, result: dict) -> dict:
    """把一条长结果装一轮，返回指针 payload（request.history[0].result）。"""
    out_hash = artifacts.put(result)
    history = [{"tool": "read_file", "args": {"path": "big.txt"},
                "result": result, "out_hash": out_hash}]
    built = ctxmod.assemble_for_turn(
        agent=AGENT, task="读大文件", history=history, session="s", turn=0,
        step="investigate", artifacts_dir=tmp / "artifacts", budget=4000)
    return built["request"]["history"][0]["result"]


class ExpandRoundTrip(unittest.TestCase):
    def test_pointer_then_expand_middle(self):
        """长结果 → 指针（带 total_lines）→ expand 中段 == 原文子串。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            lines = _long_lines(200, 80)          # 每行约 95 字，整份约 19000 字 → 转指针
            text = "\n".join(lines)
            ptr = _pointer_from(tmp, artifacts,
                                {"path": "big.txt", "text": text,
                                 "sha": sha16(text), "bytes": len(text.encode()),
                                 "total_lines": len(lines), "ranged": False})
            self.assertTrue(ptr["pointer"].startswith("artifact:"), ptr)
            self.assertEqual(ptr["total_lines"], 200)
            self.assertGreater(ptr["size_bytes"], 16000)
            self.assertEqual(ptr["expand_tool"], "expand")

            got = gw.invoke("writer", "expand",
                            {"ref": ptr["pointer"], "start": 50, "end": 60}, turn=1)
            self.assertNotIn("error", got, got)
            self.assertEqual(got["text"], "\n".join(lines[49:60]))
            self.assertIn(got["text"], text)
            self.assertEqual((got["start"], got["end"], got["total_lines"]), (50, 60, 200))
            self.assertEqual(got["sha"], sha16(text))
            self.assertEqual(got["field"], "text")
            self.assertFalse(got["truncated"])

    def test_end_omitted_goes_to_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            lines = _long_lines(120, 4)
            text = "\n".join(lines)
            h = artifacts.put({"path": "b.txt", "text": text, "total_lines": 120})
            got = gw.invoke("writer", "expand", {"ref": f"artifact:{h}.json", "start": 118})
            self.assertNotIn("error", got, got)
            self.assertEqual(got["text"], "\n".join(lines[117:]))
            self.assertEqual((got["start"], got["end"]), (118, 120))
            self.assertFalse(got["truncated"])


class ExpandBudget(unittest.TestCase):
    def test_line_cap_truncates_with_actual_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            lines = [f"{i % 100:02d}" for i in range(5000)]  # 5000 行、约 15000 字
            h = artifacts.put({"text": "\n".join(lines)})
            got = gw.invoke("writer", "expand",
                            {"ref": f"artifact:{h}.json", "start": 1, "end": 5000})
            self.assertNotIn("error", got, got)
            self.assertTrue(got["truncated"])
            self.assertEqual(got["end"], EXPAND_MAX_LINES)
            self.assertEqual(got["truncated_by"], "lines")
            self.assertEqual(got["next_start"], EXPAND_MAX_LINES + 1)
            self.assertEqual(got["text"], "\n".join(lines[:EXPAND_MAX_LINES]))

    def test_char_cap_truncates(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            lines = ["y" * 300 for _ in range(100)]       # 30000 字 > 20000 字顶
            h = artifacts.put({"text": "\n".join(lines)})
            got = gw.invoke("writer", "expand", {"ref": f"artifact:{h}.json", "start": 1})
            self.assertNotIn("error", got, got)
            self.assertTrue(got["truncated"])
            self.assertEqual(got["truncated_by"], "chars")
            self.assertLessEqual(len(got["text"]), EXPAND_MAX_CHARS)
            self.assertLess(got["end"], 100)
            # 截断后仍是原文子串
            self.assertIn(got["text"], "\n".join(lines))

    def test_single_line_over_char_cap_is_clamped(self):
        """单行就超字符顶：也不能整行塞回去（预算不许被单行绕过）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            one = "q" * (EXPAND_MAX_CHARS + 5000)
            h = artifacts.put({"text": one})
            got = gw.invoke("writer", "expand", {"ref": f"artifact:{h}.json", "start": 1})
            self.assertNotIn("error", got, got)
            self.assertEqual(len(got["text"]), EXPAND_MAX_CHARS)
            self.assertTrue(got["truncated"])
            self.assertTrue(got.get("partial_line"))
            self.assertEqual(got["truncated_by"], "chars")
            self.assertIn(got["text"], one)

    def test_expanded_result_still_becomes_pointer(self):
        """expand 取回的大结果下一轮不能整块塞进上下文：仍按预算转指针。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            lines = ["z" * 200 for _ in range(ctxmod.LONG_TEXT // 200 + 1)]
            h = artifacts.put({"text": "\n".join(lines)})
            got = gw.invoke("writer", "expand", {"ref": f"artifact:{h}.json", "start": 1})
            self.assertTrue(got["truncated"])
            self.assertGreater(len(got["text"]), 1000)

            out_hash = artifacts.put(got)
            history = [{"tool": "expand", "args": {"ref": f"artifact:{h}.json"},
                        "result": got, "out_hash": out_hash}]
            # expand 上限 20k 低于现行 LONG_TEXT 48k；把阈值临时压低，
            # 仍然钉住「一旦超单元预算就必须转指针」这条不变契约。
            with mock.patch.object(ctxmod, "LONG_TEXT", 1000):
                built = ctxmod.assemble_for_turn(
                    agent=AGENT, task="继续读", history=history, session="s", turn=2,
                    step="investigate", artifacts_dir=tmp / "artifacts", budget=4000)
            ptrs = [s for s in built["blob"]["sections"] if s["mode"] == "pointer"]
            self.assertTrue(ptrs, built["blob"]["sections"])
            payload = built["request"]["history"][0]["result"]
            self.assertTrue(payload["pointer"].startswith("artifact:"))
            self.assertEqual(payload["total_lines"], len(got["text"].splitlines()))


class ExpandRejects(unittest.TestCase):
    def test_start_out_of_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, ledger, artifacts = _gateway(tmp)
            h = artifacts.put({"text": "\n".join(_long_lines(10, 2))})
            got = gw.invoke("writer", "expand",
                            {"ref": f"artifact:{h}.json", "start": 11})
            self.assertTrue(got.get("rejected"), got)
            self.assertIn("越界", got["error"])
            self.assertIn("10 行", got["error"])
            rejected = [e for e in ledger.events if e["type"] == "tool.rejected"]
            self.assertEqual(len(rejected), 1)
            self.assertEqual(rejected[0]["payload"]["tool"], "expand")

    def test_bad_range_and_bad_ref(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, artifacts = _gateway(tmp)
            h = artifacts.put({"text": "\n".join(_long_lines(10, 2))})
            bad_range = gw.invoke("writer", "expand",
                                  {"ref": f"artifact:{h}.json", "start": 5, "end": 3})
            self.assertTrue(bad_range.get("rejected"))
            self.assertIn("小于", bad_range["error"])

            for ref in ("file:/etc/passwd#L1-L2", "artifact:../../etc/passwd.json",
                        "artifact:not-a-digest.json", ""):
                got = gw.invoke("writer", "expand", {"ref": ref})
                self.assertTrue(got.get("rejected"), (ref, got))
                self.assertIn("expand", got["error"])

    def test_tool_badged_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            agent = dict(AGENT, tools=["read_file"])
            gw, _ledger, _artifacts = _gateway(tmp, agent)
            with self.assertRaises(Reject) as cm:
                gw.invoke("writer", "expand", {"ref": "artifact:0123456789abcdef.json"})
            self.assertEqual(cm.exception.rule, "AGT-02")

    def test_model_cannot_supply_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, _ledger, _artifacts = _gateway(tmp)
            with self.assertRaises(Reject) as cm:
                gw.invoke("writer", "expand",
                          {"ref": "artifact:0123456789abcdef.json", "store": "/tmp"})
            self.assertEqual(cm.exception.rule, "AGT-02")


class ExpandLedger(unittest.TestCase):
    def test_invoked_and_result_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            gw, ledger, artifacts = _gateway(tmp)
            text = "\n".join(_long_lines(30, 4))
            h = artifacts.put({"text": text})
            got = gw.invoke("writer", "expand",
                            {"ref": f"artifact:{h}.json", "start": 3, "end": 5},
                            turn=7, step="investigate")

            invoked = [e for e in ledger.events if e["type"] == "tool.invoked"]
            self.assertEqual(len(invoked), 1)
            self.assertEqual(invoked[0]["payload"]["tool"], "expand")
            self.assertEqual((invoked[0]["payload"]["turn"],
                              invoked[0]["payload"]["step"]), (7, "investigate"))

            returned = [e for e in ledger.events if e["type"] == "tool.returned"]
            self.assertEqual(len(returned), 1)
            out_hash = returned[0]["payload"]["out_hash"]
            self.assertEqual(artifacts.get(out_hash), got)
            summary = returned[0]["payload"]["summary"]
            self.assertEqual(summary["start"], 3)
            self.assertEqual(summary["end"], 5)
            self.assertEqual(summary["total_lines"], 30)
            self.assertFalse(summary["truncated"])


class DocumentText(unittest.TestCase):
    def test_picks_longest_text_field(self):
        doc, field = document_text({"path": "a.py", "text": "x\ny\nz", "sha": "0123"})
        self.assertEqual(doc, "x\ny\nz")
        self.assertEqual(field, "text")

    def test_list_of_lines_joins(self):
        doc, field = document_text({"passed": True, "summary": ["a", "b"]})
        self.assertEqual(doc, "a\nb")
        self.assertEqual(field, "summary")

    def test_falls_back_to_canonical_json(self):
        doc, field = document_text({"passed": False, "returncode": 1})
        self.assertEqual(field, "")
        self.assertEqual(doc, '{"passed": false, "returncode": 1}')

    def test_plate_declares_store(self):
        self.assertTrue(PLATES["expand"]["store"])
        self.assertEqual(PLATES["expand"]["risk"], "auto")
        self.assertFalse(PLATES["expand"]["effect"])


if __name__ == "__main__":
    unittest.main()
