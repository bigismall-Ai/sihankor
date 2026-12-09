"""批 82：说明书是机器现算的投影，不是手写文档。

钉九件事：
  一 同一输入连生成两次，输出逐字节相同；
  二 `--check` 遇到缺文件报错（非零）；
  三 `--check` 内容一致返回 0；
  四 改 1 字节后返回 1，并打印前 20 行 diff；
  五 新增一张能力面（临时 fixture）必须出现在生成结果里（不是硬编码）；
  六 工具表行数 == len(PLATES)；
  七 法条表包含 CTX-22 与 BLOB-01..05；
  八 已签／未签计数与 signoffs.ndjson（经包仓解析）一致；
  九 输出不含时间戳与 `/Users/` 绝对路径，固定小节顺序不变。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


from sihruntime import handbook  # noqa: E402
from sihruntime.devices import PLATES  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

BIN = PATHS.get("file_runtime_bin_sih")

CAPABILITIES = """
[capability.writer]
charter = "写手"
provider = "p"
model = "m"
tools = ["read_file"]
budget = { calls = 1, tokens = 2, context_tokens = 3 }
max_turns = 1

[capability.newthing]
charter = "新能力面"
provider = "p"
model = "m"
tools = ["read_file", "search"]
budget = { calls = 9, tokens = 90, context_tokens = 9 }
max_turns = 2
"""

PLAN = """
[plan.p]
description = "fixture 计划"

[[plan.p.step]]
id = "s"
capability = "implementer"
needs = []
"""

TASKS = """
[task.t]
description = "fixture 任务"
plan = "p"
profile = "long_horizon_bugfix"
gate = "tests_pass"
"""

RENDER = """
[[slot]]
kind = "task"
to = "user"
order = 10
"""

# 预算册已入固定输入（inputs_sha 绑真实输入）——fixture 必带在册件。
# 本件用内联 budget，此册只进指纹不进正文。
BUDGETPOL = """
[[agent]]
name = "writer"
budget = { calls = 1, tokens = 2, context_tokens = 3 }
"""

CONTEXT = """
[model]
name = "context"

[[formula]]
fact_id = "CTX-01"
semantic_label = "上下文分节装配"
"""

BLOB = """
[model]
name = "blobstore"

[[formula]]
fact_id = "BLOB-01"
semantic_label = "往返恒等"
"""

SIGNPOL = """
[packet]
store = "generated/model/signoff-packets"
"""

BENCH_BANK = """
[bank]
id = "probe-bank"
ruling = "bench-law"

[schema]
categories = ["bugfix_nodes"]
env_forms = ["local-venv"]
gates = ["nodes_pass"]
source_fields = ["origin", "license", "fingerprint"]
gate_params = { nodes_pass = ["fail_to_pass"] }
env_params = { local-venv = ["repo_url", "base_commit", "install_cmd"] }
category_map = { bugfix_nodes = "bugfix_nodes" }

[run]
max_tokens = 1500000
max_rounds = 60
scorecard_fields = ["question", "round", "tokens", "verdict", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution"]
skip_terminals = ["pending", "awaiting_input"]
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]

[terminals]
states = { pending = "pending", awaiting_input = "pending_input" }

[[question]]
id = "probe/one"
book = "questions/probe.toml"
"""

BENCH_QUESTION = """
[question]
id = "probe/one"
source = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["test_probe.py::test_probe"]

[question.env]
form = "local-venv"
repo_url = "file:///probe/one"
base_commit = "0000000000000000000000000000000000000000"
install_cmd = "true"

[task]
text = "探针题面"
"""


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    rest = text[start:]
    nxt = rest.find("\n## ", 1)
    return rest if nxt < 0 else rest[:nxt]


def _table_rows(section: str) -> list[str]:
    rows = [line for line in section.splitlines() if line.startswith("|")]
    return rows[2:]


def _write_minimal(root: Path) -> None:
    # 总台登记面先行（B023 步2）：render(root) 经 boot.paths(root) 取该根自己的
    # 键表——夹具必须带键表＋引导件＋根设备＋根标记。一份实现＝_face.stage_host_face。
    tests_home = str(Path(__file__).resolve().parent)
    if tests_home not in sys.path:
        sys.path.insert(0, tests_home)
    import _face  # noqa: PLC0415  共享搬运件（_mutation_kit._stage 同调它）
    _face.stage_host_face(root)
    files = {
        "runtime/agents/capabilities.toml": CAPABILITIES,
        "runtime/agents/plan.toml": PLAN,
        "runtime/agents/tasks.toml": TASKS,
        "runtime/agents/render_policy.toml": RENDER,
        "core/mathematical-model/context.toml": CONTEXT,
        "core/mathematical-model/blobstore.toml": BLOB,
        "core/law/signoffs.ndjson": "",
        "core/law/signoff-policy.toml": SIGNPOL,
        "core/law/assets.toml": "",
        "core/law/budget-policy.toml": BUDGETPOL,
        "runtime/bench/bank.toml": BENCH_BANK,
        "runtime/bench/questions/probe.toml": BENCH_QUESTION,
    }
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    # PLATES／判据表从真件机械抄入 fixture（只读）。
    for rel in ("runtime/sihruntime/devices.py", "runtime/sihruntime/gates.py"):
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, dst)


class HandbookBatch82Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = handbook.render(REPO)
        cls.model = handbook.build_model(REPO)

    def test_generate_twice_byte_identical(self):
        self.assertEqual(handbook.render(REPO), handbook.render(REPO))

    def test_check_missing_file_errors(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "HANDBOOK.md"
            result = handbook.check_document(REPO, out)
            self.assertFalse(result.ok)
            self.assertTrue(result.missing)
            proc = subprocess.run(
                [sys.executable, str(BIN), "handbook", "--check", "--out", str(out)],
                cwd=str(REPO), capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("缺文件", proc.stderr)

    def test_check_matches_returns_zero(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "HANDBOOK.md"
            out.write_text(self.text, encoding="utf-8")
            self.assertTrue(handbook.check_document(REPO, out).ok)

    def test_check_one_byte_change_returns_one_with_diff(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "HANDBOOK.md"
            bad = self.text.replace("## 1. 概览", "## 1. 概览X", 1)
            out.write_text(bad, encoding="utf-8")
            result = handbook.check_document(REPO, out)
            self.assertFalse(result.ok)
            self.assertFalse(result.missing)
            lines = result.diff.splitlines()
            self.assertTrue(lines)
            self.assertLessEqual(len(lines), 20)
            self.assertIn("--- disk", lines[0])
            proc = subprocess.run(
                [sys.executable, str(BIN), "handbook", "--check", "--out", str(out)],
                cwd=str(REPO), capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("--- disk", proc.stdout)

    def test_new_capability_appears_from_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_minimal(root)
            text = handbook.render(root)
            self.assertIn("| newthing | 2 | 9/90/9 |", text)  # 不是硬编码的旧名单
            self.assertIn("- 能力面数：2", text)

    def test_tool_table_row_count_equals_plates(self):
        rows = _table_rows(_section(self.text, handbook.SECTIONS[2]))
        self.assertEqual(len(rows), len(PLATES))
        for name in PLATES:
            self.assertIn(f"| {name} |", self.text)

    def test_law_table_contains_ctx22_and_blob01_05(self):
        section = _section(self.text, handbook.SECTIONS[3])
        for fid in ("CTX-22", "BLOB-01", "BLOB-02", "BLOB-03", "BLOB-04", "BLOB-05"):
            self.assertIn(f"| {fid} |", section)
        self.assertIn("| CTX-22 | 装配即送达 | 已签 |", section)

    def test_signed_counts_match_signoffs(self):
        packets = {}
        for path in sorted((REPO / "generated/model/signoff-packets").glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            packets[doc["packet_hash"]] = doc
        signed = set()
        for line in (REPO / "core/law/signoffs.ndjson").read_text(
                encoding="utf-8").splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("kind") not in ("human_signed", "auto_signed"):
                continue
            for change in packets[ev["packet_hash"]].get("changes") or []:
                signed.add(change["fact_id"])
        expected = sum(1 for row in self.model["laws"] if row["id"] in signed)
        self.assertEqual(self.model["signed"], expected)
        self.assertEqual(self.model["signed"] + self.model["unsigned"],
                         len(self.model["laws"]))
        overview = _section(self.text, handbook.SECTIONS[0])
        self.assertIn(f"- 已签：{expected}", overview)

    def test_no_timestamp_or_absolute_path(self):
        self.assertNotIn("/Users/", self.text)
        self.assertNotRegex(self.text, r"\b20\d{2}-\d{2}-\d{2}\b")
        self.assertNotRegex(self.text, r"\b\d{2}:\d{2}:\d{2}\b")

    def test_fixed_sections_in_order(self):
        positions = [self.text.index(heading) for heading in handbook.SECTIONS]
        self.assertEqual(positions, sorted(positions))
        self.assertTrue(self.text.startswith(handbook.HEADER + "\n"))
        self.assertRegex(self.text.splitlines()[1], r"^<!-- inputs_sha: [0-9a-f]{16} -->$")

    def test_cli_check_green(self):
        proc = subprocess.run(
            [sys.executable, str(BIN), "handbook", "--check"],
            cwd=str(REPO), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
