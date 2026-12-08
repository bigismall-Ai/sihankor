"""bench 引擎修复批 P1/P2 考题。

出处（四题小批三道 fail 的调查报告，用户批准修复；P0 三件另卷）：
  P1.4 run_tests 失败摘录为空（sqlfluff 实锤：11 次返回 failure_excerpt=""、
       无 FAILED 行，模型只见 pip/pytest 弃用警告；同工具在 marshmallow 正常送
       全摘录）。修法：解析不出断言结构时**回退原始输出尾部**（收集错误／
       FAILED／ERROR 行都在尾部）；参数化 id 含换行的 selector 按行拆节点；
       收集崩形态落结构化标记（collect_error）；账上 rc 与工件 rc 同源一致
       （一致口径考题钉住）。
  P1.5 apply_patch 拒绝原因不可见且拒后终局（sphinx 实锤：拒文「旧文件哈希
       对不上」，模型带着「已交卷」假象收场；正确提案留在工件但下一局没带）。
       修法：非致命拒收不终局——拒因作为通知进模型可见层，会话可继续（下一轮
       补救）；park 遗产携带上一局提案引用（proposal_ref／carried_refs）供
       重开局可取。
  P2.6 write_file 定义被预算裁掉（over-share），而章程／AGT-03 拒文都叫模型用
       write_file。修法：关键交付工具（write_file／edit_file／apply_patch／
       present／task_done）不参与常规裁剪——说明书卡被挤时工具菜单仍钉在模型
       手里（照批 86 通道笔补齐同款纪律）。
  P2.7 gold_e2e 状态未随成绩落账（本批行 gold_e2e=unknown）。修法：不破成绩行
       字段闭集——重放面按 score_ref 对表自验账（独立账 join），读数随重放
       输出显示。

跑法：cd runtime && env PYTHONPATH=. python3 -m unittest discover -s tests \
        -p "test_bench_engine_fixes_p1p2.py" -v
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

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import devices                     # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.canon import sha16                 # noqa: E402
from sihruntime.engine import Engine, fold         # noqa: E402
from sihruntime.providers import PROVIDERS, _final  # noqa: E402
from sihruntime import context as ctxmod           # noqa: E402
from bench import runner as runnermod              # noqa: E402

REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
for p in (str(PATHS.get("toolkit_devices")),):
    if p not in sys.path:
        sys.path.insert(0, p)


# ---------------------------------------------------------------------------
# P1.4 考题
# ---------------------------------------------------------------------------
RAW_COLLECT_ERROR = (
    "DEPRECATION: Legacy editable install is deprecated. pip 25.1 will enforce "
    "this behaviour change.\n"
    "WARNING: Running pip as the 'root' user can result in broken permissions.\n"
    "ERROR collecting test/core/parser/markers_test.py\n"
    "ImportError while importing test module "
    "'/testbed/test/core/parser/markers_test.py': No module named "
    "'test.core.parser'\n"
    "1 error in 0.42s\n")

RAW_USAGE_ERROR = (
    "ERROR: usage: pytest [options] [file_or_dir] [file_or_dir] [...]\n"
    "pytest: error: unrecognized arguments: -start_pos2-end_pos2]\n"
    "  DEPRECATION: Legacy editable install of sqlfluff[dev]==0.5.4 is "
    "deprecated. pip 25.1 will enforce this behaviour change.\n")

RAW_FAILED_NO_E = (
    "internal pippo deprecation warning noise line one\n"
    "another warning line two\n"
    "FAILED test/core/parser/markers_test.py::test_markers__infer_next_position - "
    "assert result == expected\n"
    "1 failed in 0.03s\n")


class FailureExcerptFallback(unittest.TestCase):
    """P1.4 主线：解析不出断言结构 ⇒ 回退原始输出尾部（摘录不得为空）。"""

    def test_collect_error_form_gets_raw_tail(self):
        """收集错误形态（E 行在尾部但断言段抽取器认不出时）→ 摘录取原始尾部。

        修前：_failure_excerpt 找 `E `／AssertionError 起点失败 → 空串 →
        模型只见 summary 尾 5 行的 pip 弃用警告（sqlfluff 11 次盲跑的病根）。
        """
        raw = ("WARNING: pip deprecation noise\n" * 8
               + RAW_COLLECT_ERROR)
        excerpt = devices._failure_excerpt(raw)
        self.assertEqual(excerpt, "")               # 修前行为：抽取器空手而回
        result = devices._failure_excerpt_or_tail(raw)
        self.assertIn("ERROR collecting", result)
        self.assertIn("No module named", result)

    def test_usage_error_form_gets_raw_tail(self):
        """usage 错形态（参数化 id 被空白拆碎 → unrecognized arguments）→ 尾部。"""
        result = devices._failure_excerpt_or_tail(RAW_USAGE_ERROR)
        self.assertIn("unrecognized arguments", result)
        self.assertIn("DEPRECATION", result)        # 尾部如实（警告也在）

    def test_failed_line_without_e_form_gets_raw_tail(self):
        """FAILED 行无 E 段形态 → 尾部带 FAILED 行（不再是空摘录）。"""
        result = devices._failure_excerpt_or_tail(RAW_FAILED_NO_E)
        self.assertIn("FAILED test/core/parser/markers_test.py", result)

    def test_assertion_excerpt_still_preferred(self):
        """有断言结构（E 行）时照旧取断言段——回退只在空手时发生，不放宽。"""
        raw = "head noise\nE   AssertionError: assert 1 == 2\ntail"
        self.assertEqual(devices._failure_excerpt_or_tail(raw),
                         devices._failure_excerpt(raw))

    def test_run_tests_device_fills_excerpt_on_collect_error(self):
        """设备整链：失败跑测的 failure_excerpt 非空且带收集错误行；rc 同源。"""
        from sihruntime.gateway import Gateway
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fake = mock.Mock(return_value=mock.Mock(
                returncode=1, stdout="", stderr=RAW_COLLECT_ERROR))
            with mock.patch.object(devices.subprocess, "run", fake):
                result = devices.run_tests(root, selector="test/x.py::t1")
            self.assertFalse(result["passed"])
            self.assertEqual(result["returncode"], 1)
            excerpt = str(result.get("failure_excerpt") or "")
            self.assertTrue(excerpt, "修前＝空摘录（sqlfluff 病根）")
            self.assertIn("ERROR collecting", excerpt)
            self.assertTrue(result.get("collect_error"))
            # rc 口径统一（P1.4）：账上 tool.returned.summary 的 rc 与工件 rc
            # 同源同值（gateway._summary 就吃这同一份 result）——rc∈{4,5} 的
            # 收集崩也不许出现「账一面、工件一面」。
            summary = Gateway._summary("run_tests", result)
            self.assertEqual(summary.get("returncode"), result["returncode"])
            self.assertEqual(summary.get("passed"), result["passed"])

    def test_rc45_forms_still_carry_excerpt(self):
        """rc∈{4,5}（收集崩传统形态）也必须带非空摘录（修前空摘录洞）。"""
        for rc, raw in ((4, RAW_USAGE_ERROR), (5, "no tests ran in 0.01s\n")):
            with tempfile.TemporaryDirectory() as td:
                fake = mock.Mock(return_value=mock.Mock(
                    returncode=rc, stdout="", stderr=raw))
                with mock.patch.object(devices.subprocess, "run", fake):
                    result = devices.run_tests(Path(td), selector="test/x.py::t1")
                self.assertEqual(result["returncode"], rc)
                self.assertTrue(str(result.get("failure_excerpt") or ""),
                                f"rc={rc} 空摘录")
                self.assertTrue(result.get("collect_error"), f"rc={rc} 无标记")


class SelectorNodeSplit(unittest.TestCase):
    """P1.4 考题：参数化 id 含换行的 selector 按行拆节点（不得拆碎一个 id）。"""

    def test_multiline_selector_splits_by_lines(self):
        """多行 selector：每行一个节点 id（sqlfluff 形态——F 清单整段复制的）。"""
        selector = ("test/core/parser/markers_test.py::test_markers__infer_next"
                    "_position[-start_pos2-end_pos2]\n"
                    "test/core/parser/markers_test.py::test_markers__infer_next"
                    "_position[boo-start_pos3-end_pos3]")
        nodes = devices._selector_nodes(selector)
        self.assertEqual(len(nodes), 2, nodes)
        self.assertTrue(nodes[0].endswith("-start_pos2-end_pos2]"), nodes)

    def test_single_line_whitespace_split_unchanged(self):
        """单行 selector 照旧按空白拆（旧行为逐字节不变）。"""
        selector = "test/a.py::t1 test/b.py::t2"
        self.assertEqual(devices._selector_nodes(selector),
                         ["test/a.py::t1", "test/b.py::t2"])

    def test_blank_lines_and_strip(self):
        """空行剔除、首尾空白剥离；全空白＝空表（不传节点）。"""
        self.assertEqual(devices._selector_nodes("  \n\ntest/a.py::t1\n\n"),
                         ["test/a.py::t1"])
        self.assertEqual(devices._selector_nodes("   "), [])

    def test_run_tests_command_keeps_whole_ids(self):
        """设备整链：多行 selector 的 pytest 命令里节点 id 保持完整（不拆碎）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            captured: list[list[str]] = []

            def _fake_run(cmd, **kw):
                captured.append(list(cmd))
                return mock.Mock(returncode=0, stdout="1 passed", stderr="")

            with mock.patch.object(devices.subprocess, "run", _fake_run):
                devices.run_tests(root, selector="test/x.py::t[\n-a]\ntest/x.py::t[b]")
            (cmd,) = captured
            joined = " ".join(cmd)
            self.assertIn("t[\n-a]", joined)          # 换行 id 完整在 argv 里
            self.assertIn("t[b]", joined)


# ---------------------------------------------------------------------------
# P1.5 考题
# ---------------------------------------------------------------------------
def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    """夹具仓：out.txt（'base\\n'——提案的 old 恰好唯一命中）。"""
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / "out.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


def _tool(tool: str, args: dict) -> dict:
    return {"action": "tool", "tool": tool, "args": args, "unc": 0.0}


class _StaleProposalWriter:
    """两轮写手（sphinx 形态）：

    第 1 轮：propose（old='base'→'GOOD'，**不落盘**）→ edit_file 把文件改成
    'base\\nTAIL\\n'（提案的 old_sha 过期）→ final；
    ⇒ apply 步吃提案 → 「旧文件哈希对不上」拒收（sphinx-13261 同形）。
    第 2 轮（打回后）：**断言拒因在模型可见层**（notices／blocks 有拒文）→
    按现状重新 propose → final ⇒ apply 成功 → completed。
    """

    name = "stale-proposal-writer@1"
    seen_notices: list = []

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        notices = list(request.get("notices") or [])
        blocks = request.get("blocks") or []
        block_text = "\n".join(str(b.get("text") or "") for b in blocks)
        proposed = any(h.get("tool") == "propose_patch" for h in history)
        type(self).seen_notices.append({"notices": notices, "blocks": block_text})
        if not proposed:
            return _tool("propose_patch",
                         {"path": "out.txt", "old": "base", "new": "GOOD"})
        # 第 1 轮收尾（提案已提）：文件还干净时先自己动一下文件（把提案弄旧）
        edited = any(h.get("tool") == "edit_file" for h in history)
        if not edited:
            return _tool("edit_file",
                         {"path": "out.txt", "old": "base\n", "new": "base\nTAIL\n"})
        if any("旧文件哈希对不上" in n for n in notices) or \
                "旧文件哈希对不上" in block_text:
            # 第 2 轮：看见拒文 → 按现状重新提案 → final。
            return _tool("propose_patch",
                         {"path": "out.txt",
                          "old": "base\nTAIL\n", "new": "GOOD\nTAIL\n"})
        return {"action": "final", "text": "补丁已提交，交卷", "unc": 0.0}


AGENTS = """\
[agent.writer]
charter = "P1.5 夹具：写手提补丁。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "propose_patch", "edit_file"]
budget = {{ calls = 20, tokens = 200000, context_tokens = 4000 }}
max_turns = 10

[agent.applier]
charter = "P1.5 夹具：落盘员。"
provider = "{provider}"
model = "demo"
tools = ["apply_patch", "git_tree", "git_commit", "git_rollback"]
budget = {{ calls = 8, tokens = 1000, context_tokens = 2000 }}
max_turns = 1
"""

PLAN = """\
[plan.prop]
description = "P1.5 夹具：写手提补丁 → 落盘员打进分支"

[[plan.prop.step]]
id = "investigate"
agent = "writer"
needs = []

[[plan.prop.step]]
id = "apply"
agent = "applier"
tool = "apply_patch"
needs = ["investigate"]
uses_proposal = true
"""


class ApplyRejectBounce(unittest.TestCase):
    """P1.5：apply 拒收不终局——拒因进模型可见层、会话可继续、重提案可落盘。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(
            ["rm", "-rf", str(self.tmp)]))
        self.repo = _repo(self.tmp)
        PROVIDERS.setdefault(_StaleProposalWriter.name, _StaleProposalWriter)
        _StaleProposalWriter.seen_notices = []
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(
            AGENTS.format(provider=_StaleProposalWriter.name), encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN, encoding="utf-8")

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, demo_src=self.repo)

    def test_reject_is_visible_and_session_continues(self):
        """拒文进模型可见层；拒后不 task.failed；重提案落盘成功收口。"""
        eng = self._eng()
        sid = eng.create("P1.5 夹具单：提案变旧后被拒", plan_id="prop",
                         source=self.repo, ctx=False)
        st = eng.advance(sid, max_steps=40)
        events = eng.session(sid).ledger.events
        types = [e["type"] for e in events]
        self.assertEqual(st.get("done"), "completed", types)
        self.assertNotIn("task.failed", types)          # 拒收不终局（修前＝终局）
        # 拒因进了第 2 轮写手的模型可见层（notices 通道）。
        later = _StaleProposalWriter.seen_notices[1:]
        self.assertTrue(any("旧文件哈希对不上" in n["notices"][0]
                            for n in later if n["notices"]),
                        _StaleProposalWriter.seen_notices)
        # 最终落盘＝打回后按现状重提的补丁。
        self.assertEqual((eng.session(sid).work / "out.txt").read_text(
            encoding="utf-8"), "GOOD\nTAIL\n")

    def test_rejected_apply_recorded_as_tool_rejection(self):
        """账面如实：拒收落 tool.rejected（AGT-03 旁证），审计面可查。"""
        eng = self._eng()
        sid = eng.create("P1.5 夹具单：账面留痕", plan_id="prop",
                         source=self.repo, ctx=False)
        eng.advance(sid, max_steps=40)
        rejected = [e["payload"] for e in eng.session(sid).ledger.events
                    if e["type"] == "tool.rejected"
                    and e["payload"].get("tool") == "apply_patch"]
        self.assertEqual(len(rejected), 1, rejected)
        self.assertEqual(rejected[0].get("rule"), "AGT-03")
        self.assertIn("旧文件哈希对不上", str(rejected[0].get("detail")))

    def test_bounce_is_bounded(self):
        """打回有界（复核席返工必修 2，宽预算形）：终局由 **AGT-03 打回上限**
        收口——不是 AGT-06 预算、不是轮数、不是停滞闸兜底；final.rejected 条数
        ≤ 上限+1。

        修前病根：计数过滤按 `step`（apply 步 id）而落账写的是产提案步 id ⇒
        计数永 0 ⇒ 上限永不耗尽；本考题旧版「过绿」全靠 applier 的 AGT-06
        预算兜底（假钉）。本版把双方预算开到兜底闸够不着（writer/applier
        calls=200、tokens=1000 万），终局只能来自打回上限本身。
        """
        class _Stubborn:
            """每轮都「提案后自己改文件」——提案永远过期（永远拒）。

            剧本按账面状态机走：提案数＝改档数 ⇒ 看拒文（在场＝打回轮开头提案；
            不在场且已干过活＝交卷）；提案数＝改档数＋1 ⇒ 改档。每轮时序＝
            提案 → 改档 → 交卷 ⇒ 落盘时提案的 old_sha 永远过期 ⇒ 永远拒。
            （每轮恰一提案——不触发 AGT-07 版数到顶自动收口。）
            """

            name = "stubborn-stale-writer@1"

            def complete(self, request: dict) -> dict:
                history = request.get("history") or []
                props = sum(1 for h in history
                            if h.get("tool") == "propose_patch"
                            and isinstance(h.get("result"), dict)
                            and h["result"].get("path"))
                edits = sum(1 for h in history if h.get("tool") == "edit_file")
                notice = any("旧文件哈希对不上" in str(n)
                             for n in (request.get("notices") or []))
                if props == edits and (props == 0 or notice):
                    if notice:
                        # 打回轮：提案＋改档**同一轮批量发**——提案落账后文件就变
                        # （提案永不过期不了），版数到顶收口也拦不住它过期。
                        return {"action": "tool", "calls": [
                            _tool("propose_patch",
                                  {"path": "out.txt", "old": "base",
                                   "new": "GOOD"}),
                            _tool("edit_file",
                                  {"path": "out.txt", "old": "base\n",
                                   "new": "base\nTAIL\n"}),
                        ], "unc": 0.0}
                    return _tool("propose_patch",
                                 {"path": "out.txt", "old": "base",
                                  "new": "GOOD"})
                if props == edits + 1:
                    return _tool("edit_file",
                                 {"path": "out.txt", "old": "base\n",
                                  "new": "base\nTAIL\n"})
                return {"action": "final", "text": "交卷", "unc": 0.0}

        PROVIDERS.setdefault(_Stubborn.name, _Stubborn)
        agents = self.tmp / "agents2.toml"
        # 宽预算：AGT-06（预算尽）在这局里够不着——终局不许靠它兜底。
        agents.write_text(
            AGENTS.format(provider=_Stubborn.name)
            .replace("calls = 20, tokens = 200000",
                     "calls = 200, tokens = 10000000")
            .replace("calls = 8, tokens = 1000",
                     "calls = 200, tokens = 10000000"),
            encoding="utf-8")
        eng = Engine(self.tmp / "run2", agents_path=agents,
                     plans_path=self.plan, demo_src=self.repo)
        sid = eng.create("P1.5 夹具单：顽固过期提案（宽预算）", plan_id="prop",
                         source=self.repo, ctx=False)
        st = eng.advance(sid, max_steps=60)
        types = [e["type"] for e in eng.session(sid).ledger.events]
        self.assertEqual(st.get("done"), "failed", types)
        # 终局签名＝AGT-03 打回上限（不是预算 AGT-06／轮数 AGT-07）。
        failed = [e["payload"] for e in eng.session(sid).ledger.events
                  if e["type"] == "task.failed"]
        self.assertEqual(len(failed), 1, types)
        self.assertEqual(failed[-1].get("rule"), "AGT-03", failed)
        self.assertIn("拒收打回用尽", str(failed[-1].get("reason")), failed)
        self.assertEqual(failed[-1].get("reason_code"), "real", failed)
        self.assertNotIn("AGT-06", types, types)
        # final.rejected 条数 ≤ 上限+1（缺省上限 1 ⇒ 恰 1 条打回行）。
        bounced = [e for e in eng.session(sid).ledger.events
                   if e["type"] == "final.rejected"
                   and e["payload"].get("rule") == "AGT-03"]
        self.assertLessEqual(len(bounced), 2, bounced)
        self.assertEqual(len(bounced), 1, bounced)

    def test_has_final_rejection_ignores_bounce_rows(self):
        """轮数耗尽归属（复核席返工必修 2 同根次生）：`_has_final_rejection`
        只认**取数覆盖族**（CTX-18／CTX-19）——apply 打回行（AGT-03）同占
        (actor, step) 键位，不得被误认成「取数覆盖重试用尽」。"""
        eng = self._eng()
        sid = eng.create("P1.5 夹具单：打回行不冒充 CTX-18", plan_id="prop",
                         source=self.repo, ctx=False)
        eng.advance(sid, max_steps=40)               # 走到打回→自纠→收口全程
        sess = eng.session(sid)
        bounced = [e["payload"] for e in sess.ledger.events
                   if e["type"] == "final.rejected"
                   and e["payload"].get("rule") == "AGT-03"]
        self.assertTrue(bounced, "夹具应有打回行")
        # 有 AGT-03 打回行、无取数覆盖拒收 ⇒ 不得判「有取数覆盖拒收」。
        self.assertFalse(eng._has_final_rejection(sess, "writer", "investigate"))
        # 机制对表：CTX-18 行在场 ⇒ True（本闸原语义不放宽）。
        sess.ledger.append("final.rejected", {
            "rule": "CTX-18", "actor": "writer", "step": "investigate",
            "missing": [], "notice": "x"})
        self.assertTrue(eng._has_final_rejection(sess, "writer", "investigate"))


class ParkLegacyCarriesProposal(unittest.TestCase):
    """P1.5 后半：park 遗产携带上一局提案引用，重开局可取。"""

    class _FakeLedger:
        def __init__(self, events: list[dict]):
            self.events = events

    def _sess_with(self, tmp: Path, sid: str, lines: list[dict]):
        store = __import__("sihruntime.artifacts", fromlist=["Artifacts"]) \
            .Artifacts(tmp / "artifacts")
        session = tempfile.mkdtemp(dir=str(tmp))
        sdir = Path(session) / sid
        sdir.mkdir(parents=True, exist_ok=True)

        class _Sess:
            dir = sdir
            artifacts = store
            ledger = self._FakeLedger(lines)

        return _Sess()

    def test_build_park_legacy_carries_proposal_ref(self):
        """build_park_legacy 读账上最后一条 proposal.created ⇒ legacy.proposal_ref。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sess = self._sess_with(tmp, "sOLD", [
                {"type": "proposal.created", "payload": {
                    "step": "investigate", "path": "sphinx/util/typing.py",
                    "artifact": "0bdd708a2f3c14d9",
                    "old_sha": "a" * 16, "new_sha": "b" * 16,
                    "diff_sha": "c" * 16}},
            ])
            legacy = runnermod.build_park_legacy(sess, {"state": "healthy",
                                                        "window": 0}, {})
            # 规范形（CTX-20 凭据形，与 best_ref 同款）：artifact:<sha16>.json。
            self.assertEqual(legacy.get("proposal_ref"),
                             "artifact:0bdd708a2f3c14d9.json")

    def test_no_proposal_legacy_has_no_key(self):
        """无提案的遗产不加键（载荷字节零漂移——旧账逐字节不变）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            sess = self._sess_with(tmp, "sEMPTY", [])
            legacy = runnermod.build_park_legacy(sess, {"state": "healthy",
                                                        "window": 0}, {})
            self.assertNotIn("proposal_ref", legacy)

    def test_fold_park_legacy_mentions_proposal(self):
        """遗产正文带上轮提案指针（模型可见层据此可取回上轮补丁）。"""
        text = ctxmod.fold_park_legacy({
            "from_sid": "sOLD", "f_traj": [{"face": "fail", "n": 1,
                                            "digest": "d", "f": ["t::x"]}],
            "window": 0, "best_ref": "artifact:best.json", "best_n": 1,
            "conclusions": "上轮定位完成",
            "proposal_ref": "artifact:0bdd708a2f3c14d9.json"})
        self.assertIn("0bdd708a2f3c14d9", text)
        self.assertIn("提案", text)

    def test_proposal_ref_reachable_across_stores(self):
        """复核席探针④：上轮提案工件**跨库可取回**——重开拷贝面把 best 快照
        与提案两件都拷进新会话库（内容寻址不变，ref 原样可取）。"""
        store_mod = __import__("sihruntime.artifacts", fromlist=["Artifacts"])
        Artifacts = store_mod.Artifacts
        PROVIDERS.setdefault(_StaleProposalWriter.name, _StaleProposalWriter)
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            # 上局库在引擎的 sessions 目录下（_carry_park_artifacts 按同一根找源）。
            old_store = Artifacts(tmp / "run" / ".sessions" / "sOLD" / "artifacts")
            best = old_store.put({"n_fail": 1, "rows": []})
            patch = old_store.put({"path": "a.py", "diff": "--- a\n+++ b\n"})
            legacy = {"from_sid": "sOLD",
                      "best_ref": f"artifact:{best}.json",
                      "proposal_ref": f"artifact:{patch}.json"}
            agents = tmp / "agents.toml"
            agents.write_text(AGENTS.format(provider=_StaleProposalWriter.name),
                              encoding="utf-8")
            plan = tmp / "plan.toml"
            plan.write_text(PLAN, encoding="utf-8")
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=tmp)
            carried = eng._carry_park_artifacts(tmp / "run" / ".sessions" / "sNEW",
                                                legacy)
            self.assertIn(best, carried, carried)
            self.assertIn(patch, carried, carried)
            new_store = Artifacts(tmp / "run" / ".sessions" / "sNEW" / "artifacts")
            self.assertEqual(new_store.get(f"artifact:{best}.json"),
                             {"n_fail": 1, "rows": []})
            self.assertEqual(new_store.get(f"artifact:{patch}.json"),
                             {"path": "a.py", "diff": "--- a\n+++ b\n"})


# ---------------------------------------------------------------------------
# P2.6 考题
# ---------------------------------------------------------------------------
class DeliveryToolsNotTrimmed(unittest.TestCase):
    """P2.6：关键交付工具定义被份额逐出 ⇒ 工具菜单仍钉在模型手里。

    sphinx 局实证：tool-def:write_file（80 tok）被 over-share 逐出 →
    request["tools"] 里没有 write_file，而章程／AGT-03 拒文都在叫它用
    write_file——点名了未授予的笔。
    """

    WRITER_TOOLS = ["read_file", "search", "expand", "propose_patch",
                    "write_file", "edit_file", "run_tests", "report_verdict"]

    def _assemble(self, budget: int):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            art = __import__("sihruntime.artifacts", fromlist=["Artifacts"]) \
                .Artifacts(tmp / "artifacts")
            result = {"text": "x = 1\n"}
            history = [{"tool": "read_file", "args": {"path": "a.py"},
                        "result": result,
                        "out_hash": art.put(result)}]
            built = ctxmod.assemble_for_turn(
                agent={"id": "writer", "charter": "c", "tools": self.WRITER_TOOLS},
                task="修 a.py", history=history, session="sp26", turn=0,
                step="investigate", artifacts_dir=tmp / "artifacts",
                budget=budget, store=art)
            return built

    def test_low_budget_keeps_delivery_tools_in_menu(self):
        """预算极小（tool-def 份额被其它说明书挤爆）⇒ write_file 仍在菜单。"""
        built = self._assemble(budget=2000)
        tools = list(built["request"].get("tools") or [])
        self.assertIn("write_file", tools)
        self.assertIn("edit_file", tools)
        dropped = [d.get("id") for d in built["blob"].get("dropped", [])]
        self.assertIn("tool-def:write_file", dropped)   # 挤出留痕照旧（如实账）

    def test_healthy_budget_menu_unchanged(self):
        """预算充足 ⇒ 菜单＝全工牌（逐字节不变的口径）。"""
        built = self._assemble(budget=8000)
        tools = list(built["request"].get("tools") or [])
        for name in self.WRITER_TOOLS:
            self.assertIn(name, tools)


# ---------------------------------------------------------------------------
# P2.7 考题
# ---------------------------------------------------------------------------
class GoldE2eReadout(unittest.TestCase):
    """P2.7：gold_e2e 状态随成绩可对表（独立自验账 join，不破行字段闭集）。"""

    def test_replay_score_reports_gold_e2e_buckets(self):
        """重放读数带 gold_e2e 桶（unknown 单列——不冒充绿）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            row = {"question": "q1", "round": 1, "tokens": 0, "tokens_in": 0,
                   "tokens_out": 0, "verdict": "fail", "source": "self:x",
                   "wall_seconds": 1.0, "session_id": "s1", "diff": "",
                   "reason": "r", "abort_kind": None, "image_digest": None,
                   "bank_sha256": None, "gold_e2e": "unknown", "ts": "x"}
            (root / "scorecard.ndjson").write_text(
                json.dumps(row) + "\n", encoding="utf-8")
            bank = runnermod._default_bank()
            out = runnermod.replay_score(root, bank)
            self.assertIn("gold_e2e", out)
            self.assertGreaterEqual(out["gold_e2e"].get("unknown", 0), 1)

    def test_gold_binding_joins_score_ref_to_ledger(self):
        """score_ref 对表读数：行内 gold_e2e 与自验账最近一条逐行并列。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            row = {"question": "q1", "round": 1, "tokens": 0, "tokens_in": 0,
                   "tokens_out": 0, "verdict": "fail", "source": "self:x",
                   "wall_seconds": 1.0, "session_id": "s1", "diff": "",
                   "reason": "r", "abort_kind": None, "image_digest": None,
                   "bank_sha256": None, "gold_e2e": "unknown", "ts": "t"}
            (root / "scorecard.ndjson").write_text(
                json.dumps(row) + "\n", encoding="utf-8")
            bank = runnermod._default_bank()
            binding = runnermod.gold_e2e_binding(root, bank)
            self.assertEqual(len(binding), 1)
            entry = binding[0]
            self.assertTrue(str(entry.get("score_ref")).startswith("sha256:"))
            self.assertEqual(entry.get("recorded"), "unknown")
            self.assertEqual(entry.get("ledger"), "unknown")   # 自验账查无＝unknown


if __name__ == "__main__":
    unittest.main()
