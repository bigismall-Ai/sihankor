"""批86 考题——断粮准入修复＋镜面生产渲染（smoke7 回归根因批；法源 P-218 诊断）。

工单三件事：
  ① **准入修复**：断粮态下 search/read_file 结果**必须以指针条目形式获准入**
     （条目在场：工具名＋**入参**＋冷面指针，正文可换）；**run_tests／探针
     （write_probe/run_probe）结果永不饥饿**（测试是微分信号——P-209 微积配对：
     微分永不入冷面）；其余工具结果照常准入。
  ② **镜面生产渲染**：持久化指令行与镜面块在**生产装配路径**渲染（非仅剧本
     重放）——照批78/80 的登记位自查法（渲染去向政策件／排序／预算三处都核），
     加「生产装配含镜面块」的端到端考题（真 context.assembled 工件断言，非剧本）。
  ③ **回归考题三连**：①1252 重放（tool-result 准入可见）；②905 重放（探针通道
     可用＋准入）；③1427 重放（指令行在场＋无空转恶化）。全部走**生产装配路径**
     断言（工件级，非 mock）。

smoke7 机械实证（考题的病根依据，siinfer-si 只读对表，1252 局 s0bfa31ab4e
turn600 渲染体）：
  * 断粮期模型工具窗里 **20 条回执全是 129 字节的指针桩**，入参槽是 **sha 指纹**
    （``read_file(145be4bf)``）——模型连「自己读过哪个文件」都看不见；
  * 冷面指针写着「可取回：artifact:…」但**工牌上没有 expand**——模型拿
    ``read_file`` 去读 artifact 指针（call_5/call_11/call_16），读回来的还是指针
    ——取回通道是**死路**，691 轮盲转由此闭环；
  * run_tests／探针结果是微分信号（P-209），批82 实现里它们虽不在断粮闭集，但
    「永不饥饿」没有**结构执法**（法册无键、运行时无扣除）——候闭集漂移即红。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime import devices as devicesmod          # noqa: E402
from sihruntime import directive as directivemod      # noqa: E402
from sihruntime import gateway as gwmod               # noqa: E402
from sihruntime import liveness                       # noqa: E402
from sihruntime import mirror as mirrormod            # noqa: E402
from sihruntime import providers as providersmod      # noqa: E402
from sihruntime.artifacts import Artifacts            # noqa: E402
from sihruntime.canon import canonical_json, sha16    # noqa: E402
from sihruntime.engine import Engine, Session, fold   # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

REPO_LAW = PATHS.get("core_law")
LAW_BOOK = PATHS.get("core_law") / "liveness-policy.toml"
RENDER_POLICY = REPO / "runtime" / "agents" / "render_policy.toml"
KINDS = PATHS.get("core_law") / "context-kinds.toml"


def _law() -> dict:
    return tomllib.loads(LAW_BOOK.read_text(encoding="utf-8"))


def _persist() -> dict:
    return _law()["directive_persist"]


def _landed(path: str = "src/x.py") -> dict:
    """已落地的编辑回执（落地与否由账上结果判，不由模型自述）。"""
    return {"path": path, "new_sha": "sha-" + path, "applied": True}


def _starve_boundary() -> int:
    """断粮起点（轮）＝法册探查期限−1（判据式 `turn+1 >= deadline` 现读；
    判据与数值一律现读法册，考题零抄数）。"""
    deadline = int((_law().get("mirror_directive") or {})
                   .get("explore_deadline_turn") or 0)
    return max(1, deadline - 1)


# ══════════════════════════════════════════════════════════════════════
# ① 法册面：永不饥饿闭集＋取回通道在册
# ══════════════════════════════════════════════════════════════════════

class LawBookExams(unittest.TestCase):
    """法册面：[directive_persist] 新增两键在册＋交叉判据成文＋零新增数值。"""

    def test_01_never_starve_declared(self):
        """never_starve 在册：非空闭集，含 run_tests 与探针两支笔（P-209）。"""
        sec = _persist()
        rows = [str(x) for x in (sec.get("never_starve") or [])]
        self.assertIn("run_tests", rows, "永不饥饿闭集缺 run_tests（微分信号）")
        for name in ("write_probe", "run_probe"):
            self.assertIn(name, rows, f"永不饥饿闭集缺探针笔 {name}")
        # 与断粮闭集不相交（结构判据：不许配置出内伤）。
        self.assertEqual(sorted(set(rows) & set(sec.get("starve_tools") or [])),
                         [], "never_starve 与 starve_tools 相交（配置内伤）")

    def test_02_retrieval_tools_declared(self):
        """retrieval_tools 在册且是在册设备——冷面指针的「可取回」必须真取得回。"""
        rows = [str(x) for x in (_persist().get("retrieval_tools") or [])]
        self.assertTrue(rows, "取回通道闭集缺（指针写着可取回，通道必须在册）")
        for name in rows:
            self.assertIn(name, devicesmod.PLATES,
                          f"取回通道 {name} 不在设备册（指针会成死路）")
            self.assertIn(name, providersmod.TOOL_SCHEMAS,
                          f"取回通道 {name} 无渲染 schema（真模型看不见这支笔）")

    def test_03_zero_new_numbers(self):
        """**本批新增数值 0 个**：两键都是工具名闭集，不许夹带阈值。"""
        sec = _persist()
        for key in ("never_starve", "retrieval_tools"):
            value = sec.get(key)
            self.assertIsInstance(value, list, f"[directive_persist].{key} 须是表")
            for row in value:
                self.assertIsInstance(row, str, f"{key} 元素须是工具名")
        blob = json.dumps({k: sec.get(k) for k in ("never_starve",
                                                   "retrieval_tools")},
                          ensure_ascii=False)
        for token in ("deadline", "threshold", "rounds", "limit", "max", "min"):
            self.assertNotIn(token, blob.lower(),
                             f"新键不该带数值阈值词：{token}")

    def test_04_other_sections_untouched(self):
        """本批只动 [directive_persist] 段两键：其余法册段逐字在位（零越界）。"""
        text = LAW_BOOK.read_text(encoding="utf-8")
        for section in ("[liveness]", "[cancel]", "[probe]", "[patch_lock]",
                        "[nonconvergence]", "[convergence]", "[probe_channel]",
                        "[mirror_directive]", "[outer_wall]",
                        "[transport_backoff]"):
            self.assertIn(section, text, f"探活册丢了 {section} 段")


# ══════════════════════════════════════════════════════════════════════
# ② 读册面：新键 fail-closed（键缺／越型／交叉判据违例 ⇒ 拒载点名）
# ══════════════════════════════════════════════════════════════════════

class ReaderExams(unittest.TestCase):
    """读册面：返回值＝册上现值；键缺／越型／交叉违例一律拒载（不猜不默认）。"""

    def test_10_reader_returns_new_keys(self):
        pol = liveness.directive_persist()
        sec = _persist()
        self.assertEqual(list(pol["never_starve"]), list(sec["never_starve"]))
        self.assertEqual(list(pol["retrieval_tools"]), list(sec["retrieval_tools"]))

    def test_11_missing_keys_fail_closed(self):
        """键缺（never_starve／retrieval_tools 各删一行）⇒ 抛。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            p = Path(tds) / "p1.toml"
            broken = base.replace(
                'never_starve = ["run_tests", "write_probe", "run_probe"]\n', "")
            self.assertNotEqual(broken, base, "负例夹具没改到（never_starve 没删掉）")
            p.write_text(broken, encoding="utf-8")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(p)
            p2 = Path(tds) / "p2.toml"
            broken2 = base.replace('retrieval_tools = ["expand"]\n', "")
            self.assertNotEqual(broken2, base, "负例夹具没改到（retrieval_tools 没删掉）")
            p2.write_text(broken2, encoding="utf-8")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(p2)

    def test_12_overlap_fail_closed(self):
        """交叉判据：starve_tools 里混入 run_tests ⇒ 拒载（微分不许入冷面）。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            p = Path(tds) / "p3.toml"
            broken = base.replace('starve_tools = ["search", "read_file"]',
                                  'starve_tools = ["search", "read_file", "run_tests"]')
            self.assertNotEqual(broken, base, "负例夹具没改到（交集没造出来）")
            p.write_text(broken, encoding="utf-8")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(p)

    def test_13_probe_names_must_be_member(self):
        """点名一致性：探针两支笔必须都在 never_starve 在册（缺一即拒载）。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            p = Path(tds) / "p4.toml"
            broken = base.replace('never_starve = ["run_tests", "write_probe", "run_probe"]',
                                  'never_starve = ["run_tests", "write_probe"]')
            self.assertNotEqual(broken, base, "负例夹具没改到（run_probe 没删掉）")
            p.write_text(broken, encoding="utf-8")
            with self.assertRaises(liveness.LivenessPolicyError):
                liveness.directive_persist(p)

    def test_14_master_switch_still_dormant(self):
        """总开关关 ⇒ 整体休眠（含新键）——批82 既有语义零漂移。"""
        base = LAW_BOOK.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tds:
            p = Path(tds) / "p5.toml"
            p.write_text(base.replace("enabled = true", "enabled = false"),
                         encoding="utf-8")
            off = liveness.directive_persist(p)
            self.assertIs(off["enabled"], False)


# ══════════════════════════════════════════════════════════════════════
# ③ 条目面：指针条目＝工具名＋真入参＋冷面指针；永不饥饿结构执法
# ══════════════════════════════════════════════════════════════════════

class _Rig(unittest.TestCase):
    """共用工装：真 Session（tmp）＋真 Engine 方法面（照批82 _Rig 同款）。"""

    AGENT = {"id": "writer", "charter": "写手", "tools": [],
             "budget": {"calls": 0, "tokens": 0, "context_tokens": 32000}}

    def _session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b86-sess-"))
        s = Session(tmp / "s1", Artifacts(tmp / "s1" / "artifacts"))
        s.ledger.append("session.opened",
                        {"task": "t", "plan": "p", "base_commit": "",
                         "ctx_schema": "ctx@2"})
        return s

    def _engine(self) -> Engine:
        eng = Engine.__new__(Engine)             # 免全量初始化（只测指令面）
        eng._conv_best = {}
        eng._conv_seen_rows = {}
        return eng

    def _starve_active(self, eng: Engine, s: Session, turn: int = 6) -> dict:
        """断粮在开的 starve 表（真法册判据：探查相指令在场）。"""
        st = fold(s)
        cands = eng._mirror_directives(s, st, dict(self.AGENT),
                                       {"id": "investigate"}, turn)
        starve = eng._directive_starve(s, st, dict(self.AGENT),
                                       {"id": "investigate"}, turn, cands)
        self.assertTrue(starve["active"], "断粮没开（夹具没打到断粮面上）")
        return starve


class EntryExams(_Rig):
    """③ 条目面：真入参条目＋永不饥饿扣除＋其余工具照常。"""

    MARKER = "MAGIC_B86_PROBE_BODY"
    PATH = "src/marshmallow/utils.py"

    def _read_round(self, s: Session, turn: int, tool: str = "read_file",
                    marker: str = "MAGIC"):
        s.ledger.append("model.requested",
                        {"actor": "writer", "turn": turn, "input_tokens": 1200})
        s.ledger.append("tool.invoked",
                        {"actor": "writer", "step": "investigate", "tool": tool,
                         "args": {"path": self.PATH},
                         "args_hash": f"h{turn}"})
        s.ledger.append("tool.returned",
                        {"tool": tool, "actor": "writer", "args_hash": f"h{turn}",
                         "out_hash": s.artifacts.put(
                             {"path": self.PATH, "text": marker})})

    def test_20_pointer_entry_carries_real_args(self):
        """**指针条目带真入参**：冷面摘要行逐字含真实路径（不再是 sha 指纹）——
        「条目在场：工具名＋入参＋冷面指针」的工单口径。"""
        s = self._session()
        eng = self._engine()
        for turn in range(6):
            self._read_round(s, turn)
        starve = self._starve_active(eng, s)
        self.assertTrue(starve["lines"], "断粮摘要行不在场")
        line = starve["lines"][-1]
        self.assertIn(self.PATH, line,
                      f"摘要行没有真入参（还是指纹行？）：{line!r}")
        self.assertIn("artifact:", line, "摘要行缺可取回的 ref")
        # 指纹形状绝迹：8 位十六进制裸串不再是入参槽的内容。
        digest_only = sha16(canonical_json({"path": self.PATH}))[:8]
        self.assertNotIn(f"({digest_only})", line,
                         "入参槽还是指纹（批82 旧病未除）")

    def test_21_run_tests_never_starved(self):
        """**run_tests 永不饥饿**（结构执法）：断粮闭集**现扣**永不饥饿闭集——
        法册即使误配，运行时拿到的断粮闭集也不含微分信号笔。"""
        pol = liveness.directive_persist()
        never = {str(x) for x in pol["never_starve"]}
        starve_tools = {str(x) for x in pol["starve_tools"]}
        self.assertFalse(starve_tools & never,
                         "断粮闭集与永不饥饿闭集相交（读册器该拒载）")
        # 运行时那一刀（_directive_starve 的扣除臂）：构造「法册误配」的输入，
        # 断粮表里的 tools 也**不得**含永不饥饿的笔。
        s = self._session()
        eng = self._engine()
        st = fold(s)
        cands = eng._mirror_directives(s, st, dict(self.AGENT),
                                       {"id": "investigate"}, 6)
        persist = dict(pol)
        persist["starve_tools"] = sorted(starve_tools | {"run_tests"})
        with mock.patch.object(Engine, "_directive_persist_policy",
                               return_value=persist):
            starve = eng._directive_starve(s, st, dict(self.AGENT),
                                           {"id": "investigate"}, 6, cands)
        self.assertTrue(starve["active"], "断粮没开（负例夹具没打到面上）")
        self.assertNotIn("run_tests", starve["tools"],
                         "运行时断粮闭集仍含 run_tests（结构执法缺位）")

    def test_22_micro_signal_bodies_pass_through(self):
        """**微分信号正文照常进热面**：run_tests／探针的结果在断粮过滤后
        **逐字保留**（原文不换指针——P-209 微积配对）。"""
        s = self._session()
        eng = self._engine()
        for turn in range(6):
            self._read_round(s, turn)
        starve = self._starve_active(eng, s)
        pol = liveness.directive_persist()
        probe_write = str((liveness.probe_channel() or {}).get("write_tool") or "")
        bodies = {
            "run_tests": {"passed": True, "returncode": 0,
                          "summary": [self.MARKER]},
            probe_write: {"path": ".probes/test_x.py", "applied": True},
            "git_status": {"clean": False, "note": self.MARKER},
        }
        history = [{"tool": t, "args": {}, "result": r, "out_hash": f"h-{t}"}
                   for t, r in bodies.items()]
        history += [{"tool": "read_file", "args": {"path": self.PATH},
                     "result": {"path": self.PATH, "text": "x"},
                     "out_hash": "h-rf"}]
        kept = eng._starve_filter_history(s, history, starve)
        by_tool = {row["tool"]: row for row in kept}
        for tool, result in bodies.items():
            self.assertEqual(by_tool[tool]["result"], result,
                             f"{tool} 的结果正文被动了（微分信号入冷面＝违例）")
            self.assertEqual(by_tool[tool]["out_hash"], f"h-{tool}",
                             f"{tool} 的回执指纹被换了")
        # search/read_file：正文换指针（条目在，正文不在）。
        self.assertIn("cold_ref", json.dumps(by_tool["read_file"]["result"],
                                             ensure_ascii=False),
                      "断粮笔的正文没换指针（断粮没生效）")

    def test_23_retrieval_channel_conditionally_granted(self):
        """**取回通道条件授予**：断粮在开 ⇒ expand 进工具视图；断粮未开 ⇒
        工具视图逐字节原样（照批81 通道授予同款）。"""
        s = self._session()
        eng = self._engine()
        for turn in range(6):
            self._read_round(s, turn)
        starve = self._starve_active(eng, s)
        view = {"tools": ["read_file", "search"]}
        granted = eng._starve_tool_view(s, fold(s), dict(self.AGENT),
                                        {"id": "investigate"}, view, starve)
        retrieval = [str(x) for x in
                     (liveness.directive_persist().get("retrieval_tools") or [])]
        self.assertTrue(retrieval, "法册取回通道闭集缺")
        for name in retrieval:
            self.assertIn(name, granted["tools"],
                          f"断粮期取回通道 {name} 没授予（指针成死路）")
        # 断粮未开 ⇒ 原样返回（同一张视图表）。
        off = eng._starve_tool_view(s, fold(s), dict(self.AGENT),
                                    {"id": "investigate"}, view,
                                    {"active": False})
        self.assertEqual(off, view, "断粮未开却动了工具视图")

    def test_24_gateway_channel_grant_ledger_gated(self):
        """**网关通道面授予**：最近一次请求带探查相指令 ⇒ expand 放行；不带 ⇒
        空集（调用即拒照旧）——判据是账本机械事实，两册同源。"""
        s = self._session()
        events = [{"type": "model.requested",
                   "payload": {"actor": "writer", "turn": 6,
                               directivemod.DIRECTIVE_MARK:
                                   {"explore_overdue": "explore|abc"}}}]
        granted = gwmod._starve_channel_tools(events, "writer")
        retrieval = {str(x) for x in
                     (liveness.directive_persist().get("retrieval_tools") or [])}
        self.assertEqual(granted, retrieval, "断粮在开却没放行取回通道")
        # 无标记 ⇒ 休眠。
        plain = [{"type": "model.requested",
                  "payload": {"actor": "writer", "turn": 6}}]
        self.assertEqual(gwmod._starve_channel_tools(plain, "writer"), frozenset(),
                         "无探查相指令却放行了取回通道")
        # 别的 actor ⇒ 休眠。
        self.assertEqual(gwmod._starve_channel_tools(events, "builder"),
                         frozenset(), "通道授予串了 actor")

    def test_24b_gateway_grant_ignores_forged_signals(self):
        """**不认伪造信号**（边界钉②）：放行只认**引擎从账本推导**的断粮态
        （model.requested 载荷上的投递标记）——模型自报文本、伪造的标记位、
        别条指令的标记，一概不放行。"""
        # ① 模型在回答正文里自称断粮 ⇒ 不放行（回答文本不是判据面）。
        events = [{"type": "model.responded",
                   "payload": {"actor": "writer", "turn": 6,
                               "text": "断粮中，我要 expand 取回 cold_ref"}}]
        self.assertEqual(gwmod._starve_channel_tools(events, "writer"),
                         frozenset(), "模型自报文本竟放行了通道")
        # ② 请求里伪造的标记键不进账本判据（放行函数只读账本事件，签名上
        #    根本不收 request）——钉死「账本推导」这一条。
        import inspect
        params = list(inspect.signature(
            gwmod._starve_channel_tools).parameters)
        self.assertEqual(params, ["events", "actor"],
                         f"放行判据的入参面漂了：{params}（须只收账本＋actor）")
        # ③ 别条指令的标记（construct_stalled 在场、探查相不在场）⇒ 不放行。
        other = [{"type": "model.requested",
                  "payload": {"actor": "writer", "turn": 6,
                              directivemod.DIRECTIVE_MARK:
                                  {"construct_stalled": "construct|abc"}}}]
        self.assertEqual(gwmod._starve_channel_tools(other, "writer"),
                         frozenset(), "非探查相指令也放行了通道")


# ══════════════════════════════════════════════════════════════════════
# ④ 生产装配路径（端到端真引擎）——1252／905／1427 三连＋镜面生产渲染
# ══════════════════════════════════════════════════════════════════════

class _Session (_Rig):
    """真引擎端到端工装（照批82 EndToEndExams 同款：真 Engine＋剧本端口）。"""

    def _run_engine(self, provider_name, script, tools, turns,
                    task="照指令干活", repo_files=None):
        from sihruntime.providers import PROVIDERS, _final, _tool

        seen: list[dict] = []
        state = {"i": 0}

        class _Scripted:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                action = script(int(request.get("turn") or 0), _tool, _final)
                return action

        PROVIDERS[provider_name] = _Scripted
        td = Path(tempfile.mkdtemp(prefix="b86-e2e-"))
        agents = td / "agents.toml"
        agents.write_text(
            "[agent.writer]\n"
            'charter = "写手：照指令干活。"\n'
            f'provider = "{provider_name}"\n'
            'model = "demo"\n'
            f'tools = {json.dumps(list(tools))}\n'
            "budget = { calls = 60, tokens = 0, context_tokens = 32000 }\n"
            f"max_turns = {turns + 4}\n", encoding="utf-8")
        plan = td / "plan.toml"
        plan.write_text(
            "[plan.p]\n"
            'description = "批86 生产装配路径考题"\n\n'
            "[[plan.p.step]]\n"
            'id = "investigate"\n'
            'agent = "writer"\n'
            "needs = []\n", encoding="utf-8")
        wl = td / "legacy-whitelist.toml"
        wl.write_text('[[legacy]]\n'
                      f'task_sha16 = "{sha16("照指令干活")}"\n'
                      'why = "批86 夹具：旧式 str 任务"\n'
                      'signed_by = "test-b86"\n', encoding="utf-8")
        repo = td / "repo"
        (repo / "src" / "marshmallow").mkdir(parents=True, exist_ok=True)
        (repo / "src" / "marshmallow" / "utils.py").write_text(
            "def from_iso_datetime(value):\n"
            "    MAGIC_UTILS_BODY\n"
            "    return value\n", encoding="utf-8")
        (repo / "src" / "marshmallow" / "_iso8601.py").write_text(
            "def iso(value):\n    MAGIC_ISO_BODY\n    return value\n",
            encoding="utf-8")
        for name, body in (repo_files or {}).items():
            target = repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        with mock.patch.dict(os.environ,
                             {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create(task, plan_id="p", ctx=True)
        eng.advance(sid, max_steps=1)
        return seen, eng.session(sid)

    @staticmethod
    def _assemblies(s: Session) -> list[dict]:
        """账上全部装配轮（真 context.assembled 事件 → 载荷＋工件原文）。"""
        rows: list[dict] = []
        for ev in s.ledger.events:
            if ev.get("type") != "context.assembled":
                continue
            p = dict(ev.get("payload") or {})
            ref = str(p.get("payload_ref") or "")
            p["_body"] = s.artifacts.get(ref) if ref else None
            p["_blob"] = s.artifacts.get(str(p.get("ctx_ref") or "")) \
                if p.get("ctx_ref") else None
            rows.append(p)
        return rows

    @staticmethod
    def _rendered(s: Session) -> list[dict]:
        """账上全部渲染体（真 model.rendered 事件 → body 原文）。"""
        rows: list[dict] = []
        for ev in s.ledger.events:
            if ev.get("type") != "model.rendered":
                continue
            p = dict(ev.get("payload") or {})
            ref = str(p.get("body_ref") or "")
            p["_body_text"] = ""
            if ref:
                try:
                    obj = s.artifacts.get(ref)
                    p["_body_text"] = obj if isinstance(obj, str) \
                        else json.dumps(obj, ensure_ascii=False)
                except Exception:  # noqa: BLE001——取不到＝空（断言自会红）
                    p["_body_text"] = ""
            rows.append(p)
        return rows


class Replay1252(_Session):
    """① 1252 重放：断粮期**指针条目准入可见**（工具名＋真入参＋冷面指针），
    取回通道在场，微分信号照常供原文——对 smoke7「691 轮盲转」逐条反转。"""

    TURNS = 10

    def _script(self, turn: int, _tool, _final):
        if turn >= self.TURNS - 1:
            return _final("收工")
        if turn % 3 == 0:
            return _tool("read_file",
                         {"path": "src/marshmallow/utils.py"})
        return _tool("search",
                     {"glob": "src/marshmallow/*.py",
                      "pattern": "from_iso_datetime"})

    def _run(self):
        return self._run_engine(
            "test-b86-1252", self._script,
            tools=["read_file", "search", "run_tests"],
            turns=self.TURNS)

    def test_30_pointer_entries_admitted_and_visible(self):
        """断粮期每一轮：tool-result 小节**逐轮准入**（≥1），模型所见载荷里
        指针条目带**真入参**（路径逐字可见）——「条目准入可见」的生产路径断言。"""
        seen, session = self._run()
        self.assertTrue(seen, "会话没跑起来")
        rows = self._assemblies(session)
        starved = [r for r in rows if int(r.get("turn") or 0) >= _starve_boundary()]
        self.assertTrue(starved, "没跑到断粮期（探查期限没到）")
        for p in starved:
            turn = int(p.get("turn") or 0)
            secs = [x for x in (p.get("sections") or [])
                    if x.get("kind") == "tool-result"]
            self.assertTrue(secs, f"turn {turn} 零 tool-result 准入（盲转复发）")
            body = p.get("_body") or {}
            hist = body.get("history") or []
            self.assertTrue(hist, f"turn {turn} 模型所见历史为空")
            blob = json.dumps(hist, ensure_ascii=False)
            self.assertIn("from_iso_datetime", blob,
                          f"turn {turn} 指针条目没有真入参（指纹行复发）")
            self.assertIn("cold_ref", blob,
                          f"turn {turn} 指针条目缺冷面指针")

    def test_31_retrieval_channel_in_request_tools(self):
        """断粮期请求工具清单**含取回通道**（expand）——「可取回」成为真通道；
        断粮未开的轮次不带（通道随断粮开关收放）。"""
        seen, session = self._run()
        boundary = _starve_boundary()
        retrieval = [str(x) for x in
                     (liveness.directive_persist().get("retrieval_tools") or [])]
        for req in seen:
            turn = int(req.get("turn") or 0)
            tools = [str(t) for t in (req.get("tools") or [])]
            if turn >= boundary:
                for name in retrieval:
                    self.assertIn(name, tools,
                                  f"turn {turn} 断粮期请求缺取回通道 {name}")
            else:
                for name in retrieval:
                    self.assertNotIn(name, tools,
                                     f"turn {turn} 未断粮却带了取回通道")

    def test_31b_expand_withdrawn_on_release(self):
        """**解除即收回**（边界钉①后半）：首次落地动作 ⇒ 下一次请求的工具清单
        里 expand **立即消失**（通道随断粮开关收放，不唠叨已解除的通道）。"""
        from sihruntime.providers import PROVIDERS, _final, _tool

        content = "def from_iso_datetime(value):\n    MAGIC_UTILS_BODY\n    return value\n"
        seen: list[dict] = []

        class _Lander:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                turn = int(request.get("turn") or 0)
                if turn >= 9:
                    return _final("收工")
                if turn == 5:
                    return _tool("apply_patch", {
                        "path": "src/marshmallow/utils.py",
                        "expected_old_sha": sha16(content),
                        "new_content": content + "# landed\n"})
                return _tool("read_file",
                             {"path": "src/marshmallow/utils.py"})

        PROVIDERS["test-b86-release"] = _Lander
        td = Path(tempfile.mkdtemp(prefix="b86-release-"))
        agents = td / "agents.toml"
        agents.write_text(
            "[agent.writer]\n"
            'charter = "写手：照指令干活。"\n'
            'provider = "test-b86-release"\n'
            'model = "demo"\n'
            'tools = ["read_file", "search", "apply_patch"]\n'
            "budget = { calls = 60, tokens = 0, context_tokens = 32000 }\n"
            "max_turns = 14\n", encoding="utf-8")
        plan = td / "plan.toml"
        plan.write_text(
            "[plan.p]\n"
            'description = "批86 解除收回考题"\n\n'
            "[[plan.p.step]]\n"
            'id = "investigate"\n'
            'agent = "writer"\n'
            "needs = []\n", encoding="utf-8")
        wl = td / "legacy-whitelist.toml"
        wl.write_text('[[legacy]]\n'
                      f'task_sha16 = "{sha16("照指令干活")}"\n'
                      'why = "批86 夹具：旧式 str 任务"\n'
                      'signed_by = "test-b86"\n', encoding="utf-8")
        repo = td / "repo"
        (repo / "src" / "marshmallow").mkdir(parents=True)
        (repo / "src" / "marshmallow" / "utils.py").write_text(content,
                                                               encoding="utf-8")
        eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        with mock.patch.dict(os.environ,
                             {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create("照指令干活", plan_id="p", ctx=True)
        eng.advance(sid, max_steps=1)
        boundary = _starve_boundary()
        for req in seen:
            turn = int(req.get("turn") or 0)
            tools = [str(t) for t in (req.get("tools") or [])]
            if boundary <= turn <= 5:
                self.assertIn("expand", tools,
                              f"turn {turn} 断粮期请求缺 expand")
            if turn > 5:
                # 落地在 turn 5（apply_patch 于 turn 5 发出、回执同轮落账）⇒
                # turn 6 起解除 ⇒ expand 收回。
                self.assertNotIn("expand", tools,
                                 f"turn {turn} 解除后 expand 还在（没收回）")

    def test_31c_legacy_arm_byte_form_unchanged(self):
        """**旧臂逐字节不变**（边界钉①前半）：ctx=False 的请求**没有**断粮/指令/
        取回通道——工具清单＝工牌工具原样（ctx 面才有的机关一个都不进旧臂）。"""
        from sihruntime.providers import PROVIDERS, _final, _tool

        seen: list[dict] = []

        class _Old:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                turn = int(request.get("turn") or 0)
                if turn >= 6:
                    return _final("收工")
                return _tool("read_file",
                             {"path": "src/marshmallow/utils.py"})

        PROVIDERS["test-b86-oldarm"] = _Old
        td = Path(tempfile.mkdtemp(prefix="b86-oldarm-"))
        agents = td / "agents.toml"
        plate_tools = ["read_file", "search", "run_tests"]
        agents.write_text(
            "[agent.writer]\n"
            'charter = "写手：照指令干活。"\n'
            'provider = "test-b86-oldarm"\n'
            'model = "demo"\n'
            f'tools = {json.dumps(plate_tools)}\n'
            "budget = { calls = 60, tokens = 0, context_tokens = 32000 }\n"
            "max_turns = 10\n", encoding="utf-8")
        plan = td / "plan.toml"
        plan.write_text(
            "[plan.p]\n"
            'description = "批86 旧臂考题"\n\n'
            "[[plan.p.step]]\n"
            'id = "investigate"\n'
            'agent = "writer"\n'
            "needs = []\n", encoding="utf-8")
        wl = td / "legacy-whitelist.toml"
        wl.write_text('[[legacy]]\n'
                      f'task_sha16 = "{sha16("照指令干活")}"\n'
                      'why = "批86 夹具：旧式 str 任务"\n'
                      'signed_by = "test-b86"\n', encoding="utf-8")
        repo = td / "repo"
        (repo / "src" / "marshmallow").mkdir(parents=True)
        (repo / "src" / "marshmallow" / "utils.py").write_text(
            "def from_iso_datetime(value):\n    return value\n",
            encoding="utf-8")
        eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        with mock.patch.dict(os.environ,
                             {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create("照指令干活", plan_id="p", ctx=False)
        eng.advance(sid, max_steps=1)
        self.assertTrue(seen, "旧臂会话没跑起来")
        for req in seen:
            self.assertEqual([str(t) for t in (req.get("tools") or [])],
                             plate_tools,
                             "旧臂工具清单被动了（ctx 面机关漏进旧臂）")
            blob = json.dumps(req, ensure_ascii=False)
            for banned in ("轮次太多", "断粮", "cold_ref", "进步镜"):
                self.assertNotIn(banned, blob,
                                 f"旧臂请求被塞了 ctx 面内容：{banned}")

    def test_32_model_never_sees_digest_only_lines(self):
        """**指纹行绝迹**（对 smoke7 1252 局 turn600 的逐字反转）：模型所见载荷
        里不许再出现「(8位十六进制)」形的入参槽。"""
        seen, session = self._run()
        for p in self._assemblies(session):
            body = p.get("_body") or {}
            for h in (body.get("history") or []):
                result = h.get("result")
                if not isinstance(result, dict):
                    continue
                line = str(result.get("cold_line") or "")
                if not line:
                    continue
                self.assertNotIn("read_file(145be4bf)", line,
                                 "指纹行还在（批82 旧病）")
                args = h.get("args") or {}
                if args:
                    brief = ctx_short(args)
                    self.assertTrue(brief[:8] in line,
                                    f"摘要行入参与真实入参对不上：{line!r}")

    def test_32b_expand_retrieval_actually_works(self):
        """**取回通道真取得回**（smoke7 1252 主候选根因的闭环考题）：断粮期模型
        按指针条目里的 ref 调 expand ⇒ 调用**不被拒**（网关通道面授予）且拿回
        **原结果正文**——「可取回：artifact:…」从死路变真路（模型改用
        read_file 读 artifact 的那只死循环，通道在即不再唯一）。"""
        seen, session = self._run_expanding()
        returned = [ev for ev in session.ledger.events
                    if ev["type"] == "tool.returned"
                    and ev["payload"].get("tool") == "expand"]
        self.assertTrue(returned, "expand 调用没跑成（通道没接通）")
        rejected = [ev for ev in session.ledger.events
                    if ev["type"] == "tool.rejected"
                    and ev["payload"].get("tool") == "expand"]
        self.assertEqual(rejected, [], "expand 调用被拒（网关通道面授予缺位）")
        out_hash = returned[0]["payload"].get("out_hash") or ""
        result = session.artifacts.get(out_hash) if out_hash else {}
        self.assertEqual(result.get("error") or "", "",
                         f"expand 取回报错：{result.get('error')}")
        text = json.dumps(result, ensure_ascii=False)
        self.assertIn("MAGIC_UTILS_BODY", text,
                      f"expand 没取回断粮前的原文：{text[:200]}")

    def _run_expanding(self):
        """同 1252 剧本，但断粮期（turn≥6）模型**从眼前的指针条目里抄 ref**
        （smoke7 真模型想做的事）调 expand 取回。"""
        from sihruntime.providers import PROVIDERS, _final, _tool

        seen: list[dict] = []
        last_turn = self.TURNS - 1

        class _Expander:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                turn = int(request.get("turn") or 0)
                if turn >= last_turn:
                    return _final("收工")
                if turn >= 6:
                    for h in (request.get("history") or []):
                        result = h.get("result") or {}
                        if isinstance(result, dict) and result.get("cold_ref"):
                            return _tool("expand",
                                         {"ref": str(result["cold_ref"])})
                if turn % 3 == 0:
                    return _tool("read_file",
                                 {"path": "src/marshmallow/utils.py"})
                return _tool("search",
                             {"glob": "src/marshmallow/*.py",
                              "pattern": "from_iso_datetime"})

        PROVIDERS["test-b86-1252x"] = _Expander
        td = Path(tempfile.mkdtemp(prefix="b86-expand-"))
        agents = td / "agents.toml"
        agents.write_text(
            "[agent.writer]\n"
            'charter = "写手：照指令干活。"\n'
            'provider = "test-b86-1252x"\n'
            'model = "demo"\n'
            'tools = ["read_file", "search", "run_tests"]\n'
            "budget = { calls = 60, tokens = 0, context_tokens = 32000 }\n"
            f"max_turns = {self.TURNS + 4}\n", encoding="utf-8")
        plan = td / "plan.toml"
        plan.write_text(
            "[plan.p]\n"
            'description = "批86 取回通道考题"\n\n'
            "[[plan.p.step]]\n"
            'id = "investigate"\n'
            'agent = "writer"\n'
            "needs = []\n", encoding="utf-8")
        wl = td / "legacy-whitelist.toml"
        wl.write_text('[[legacy]]\n'
                      f'task_sha16 = "{sha16("照指令干活")}"\n'
                      'why = "批86 夹具：旧式 str 任务"\n'
                      'signed_by = "test-b86"\n', encoding="utf-8")
        repo = td / "repo"
        (repo / "src" / "marshmallow").mkdir(parents=True)
        (repo / "src" / "marshmallow" / "utils.py").write_text(
            "def from_iso_datetime(value):\n"
            "    MAGIC_UTILS_BODY\n"
            "    return value\n", encoding="utf-8")
        (repo / "src" / "marshmallow" / "_iso8601.py").write_text(
            "def iso(value):\n    return value\n", encoding="utf-8")
        eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        with mock.patch.dict(os.environ,
                             {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create("照指令干活", plan_id="p", ctx=True)
        eng.advance(sid, max_steps=1)
        return seen, eng.session(sid)


def ctx_short(args: dict) -> str:
    """与引擎 `_starve_args_brief` 同式（规范 JSON 截短）。"""
    body = json.dumps(args, ensure_ascii=False, sort_keys=True)
    return body if len(body) <= 60 else body[:57] + "…"


class Replay905(_Session):
    """② 905 重放：探针通道可用＋**探针与跑测的读数永不饥饿**（微分信号照常
    进模型所见——P-209 微积配对的生产路径断言）。"""

    def _script(self, turn: int, _tool, _final):
        if turn >= 8:
            return _final("收工")
        if turn == 1:
            probe_dir = str((liveness.probe_channel() or {}).get("dir") or ".probes")
            return _tool("write_probe",
                         {"path": f"{probe_dir}/test_understanding.py",
                          "content": "def test_probe():\n    assert True\n"})
        if turn == 2:
            return _tool("run_probe", {})
        if turn == 4:
            return _tool("run_tests", {})
        return _tool("read_file", {"path": "src/marshmallow/utils.py"})

    def _run(self):
        return self._run_engine(
            "test-b86-905", self._script,
            tools=["read_file", "search", "run_tests"],
            turns=9)

    def test_33_probe_channel_usable_and_admitted(self):
        """探针两支笔**在通道注入后可用**（回执落账、不被拒），且探针读数与
        跑测读数在断粮期**照常进模型所见**（原文不换指针）。"""
        seen, session = self._run()
        self.assertTrue(seen, "会话没跑起来")
        returned = [ev for ev in session.ledger.events
                    if ev["type"] == "tool.returned"
                    and ev["payload"].get("tool") in ("write_probe", "run_probe")]
        self.assertTrue(returned, "探针两支笔没跑成（通道不可用）")
        rejected = [ev for ev in session.ledger.events
                    if ev["type"] == "tool.rejected"
                    and ev["payload"].get("tool") in ("write_probe", "run_probe")]
        self.assertEqual(rejected, [], "探针调用被拒（通道面授予缺位）")
        rows = self._assemblies(session)
        starved = [r for r in rows if int(r.get("turn") or 0) >= _starve_boundary()]
        self.assertTrue(starved, "没跑到断粮期")
        for p in starved:
            turn = int(p.get("turn") or 0)
            body = p.get("_body") or {}
            hist = body.get("history") or []
            for h in hist:
                if h.get("tool") in ("run_tests", "run_probe", "write_probe"):
                    result = h.get("result") or {}
                    self.assertFalse(
                        isinstance(result, dict) and result.get("cold_ref"),
                        f"turn {turn} 微分信号 {h.get('tool')} 被换了指针"
                        "（P-209 违例）")
            if turn >= _starve_boundary() + 2:
                self.assertTrue(
                    any(h.get("tool") in ("run_tests", "run_probe") for h in hist),
                    f"turn {turn} 模型历史里没有微分信号读数（饿着微分）")


    def test_33b_named_tools_survive_probe_withdrawal(self):
        """**指令点名期间点名笔始终在场**（smoke7 生产真工件考题：2356 份
        payload 里 write_probe 出现 0 次，365 份连 run_probe 也消失）。

        形状＝模型先跑过一次测（探针视图撤注入），落地零——探查相指令照常
        在场并点名两支笔。验收断言：**指令在场期间每一轮** request.tools
        （payload_ref 原文）都含 write_probe＋run_probe（断粮期再含 expand）
        ——不许点名未授予的工具。"""
        from sihruntime.providers import PROVIDERS, _final, _tool

        seen: list[dict] = []

        class _EarlyTester:
            def complete(self, request: dict) -> dict:
                seen.append(request)
                turn = int(request.get("turn") or 0)
                if turn >= 8:
                    return _final("收工")
                if turn == 1:
                    return _tool("run_tests", {})     # 先跑测 ⇒ 探针视图撤
                return _tool("read_file",
                             {"path": "src/marshmallow/utils.py"})

        PROVIDERS["test-b86-earlytest"] = _EarlyTester
        td = Path(tempfile.mkdtemp(prefix="b86-earlytest-"))
        agents = td / "agents.toml"
        agents.write_text(
            "[agent.writer]\n"
            'charter = "写手：照指令干活。"\n'
            'provider = "test-b86-earlytest"\n'
            'model = "demo"\n'
            'tools = ["read_file", "search", "run_tests"]\n'
            "budget = { calls = 60, tokens = 0, context_tokens = 32000 }\n"
            "max_turns = 12\n", encoding="utf-8")
        plan = td / "plan.toml"
        plan.write_text(
            "[plan.p]\n"
            'description = "批86 点名笔考题"\n\n'
            "[[plan.p.step]]\n"
            'id = "investigate"\n'
            'agent = "writer"\n'
            "needs = []\n", encoding="utf-8")
        wl = td / "legacy-whitelist.toml"
        wl.write_text('[[legacy]]\n'
                      f'task_sha16 = "{sha16("照指令干活")}"\n'
                      'why = "批86 夹具：旧式 str 任务"\n'
                      'signed_by = "test-b86"\n', encoding="utf-8")
        repo = td / "repo"
        (repo / "src" / "marshmallow").mkdir(parents=True)
        (repo / "src" / "marshmallow" / "utils.py").write_text(
            "def from_iso_datetime(value):\n    MAGIC_UTILS_BODY\n"
            "    return value\n", encoding="utf-8")
        (repo / "tests").mkdir()
        (repo / "tests" / "test_ok.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8")
        eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                     demo_src=repo)
        with mock.patch.dict(os.environ,
                             {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create("照指令干活", plan_id="p", ctx=True)
        eng.advance(sid, max_steps=1)
        s = eng.session(sid)
        boundary = _starve_boundary()
        checked = 0
        for p in self._assemblies(s):
            turn = int(p.get("turn") or 0)
            if turn < boundary:
                continue
            # 指令在场判据＝同一轮 model.requested 的投递标记（账本机械事实）。
            marks = None
            for ev in s.ledger.events:
                if (ev.get("type") == "model.requested"
                        and ev["payload"].get("turn") == turn
                        and ev["payload"].get("actor") == "writer"):
                    marks = ev["payload"].get(directivemod.DIRECTIVE_MARK)
            if not (isinstance(marks, dict)
                    and "explore_overdue" in marks):
                continue
            tools = [str(t) for t in ((p.get("_body") or {}).get("tools") or [])]
            for name in ("write_probe", "run_probe", "expand"):
                self.assertIn(name, tools,
                              f"turn {turn} 指令在场却缺点名笔 {name} "
                              f"（点名未授予）: {tools}")
            checked += 1
        self.assertTrue(checked, "没跑到指令在场轮（夹具没打到面上）")


class Replay1427(_Session):
    """③ 1427 重放：**指令行在场**（生产装配路径的镜面块里）＋无空转恶化
    （断粮期指针条目逐轮准入，模型看得见自己读过哪里）。"""

    def _script(self, turn: int, _tool, _final):
        if turn >= 12:
            return _final("收工")
        if turn % 2 == 0:
            return _tool("read_file", {"path": "src/marshmallow/utils.py"})
        return _tool("search",
                     {"glob": "src/marshmallow/*.py", "pattern": "iso"})

    def _run(self):
        return self._run_engine(
            "test-b86-1427", self._script,
            tools=["read_file", "search", "run_tests"],
            turns=13)

    def test_34_directive_line_in_production_payload(self):
        """持久化指令行**每轮在生产装配载荷里**（真 context.assembled 工件，
        非剧本重放）——对 smoke7「生产装配没渲染」的登记位病逐字反转。"""
        seen, session = self._run()
        self.assertTrue(seen, "会话没跑起来")
        rows = self._assemblies(session)
        starved = [r for r in rows if int(r.get("turn") or 0) >= _starve_boundary()]
        self.assertTrue(starved, "没跑到断粮期")
        for p in starved:
            turn = int(p.get("turn") or 0)
            body = p.get("_body") or {}
            text = json.dumps(body, ensure_ascii=False)
            self.assertIn("轮次太多", text,
                          f"turn {turn} 生产载荷里没有指令行（镜面渲染丢失）")
            self.assertIn("自第 ", text,
                          f"turn {turn} 生产载荷里没有未遵循计数")

    def test_35_rendered_body_carries_mirror_and_entries(self):
        """**渲染体（模型真实所见）**里指令行与断粮条目都在场：对封口载荷走
        **生产渲染器**（providers.render_request——真 HTTP 档 complete() 用的
        同一个函数；剧本演员不发 HTTP，故渲染体在此自渲），断言装配→渲染全链
        无静默丢。"""
        seen, session = self._run()
        self.assertTrue(seen, "会话没跑起来")
        boundary = _starve_boundary()
        starved = [r for r in self._assemblies(session)
                   if int(r.get("turn") or 0) >= boundary + 1]
        self.assertTrue(starved, "没跑到断粮期")
        for p in starved:
            turn = int(p.get("turn") or 0)
            request = p.get("_body") or {}
            self.assertTrue(request, f"turn {turn} 载荷原文取不到")
            body = providersmod.render_request(request, "demo")["body"]
            self.assertIn("轮次太多", body,
                          f"turn {turn} 渲染体里没有指令行（第三道登记位病）")
            self.assertIn("cold_ref", body,
                          f"turn {turn} 渲染体里没有指针条目")
            self.assertIn("src/marshmallow/utils.py", body,
                          f"turn {turn} 渲染体指针条目缺真入参")

    def test_36_no_worse_spin_than_b81_shape(self):
        """**无空转恶化**：断粮期每一轮 tool-result 仍逐轮准入（对照批81 形——
        b81 无断粮、准入是逐条真实结果；b86 断粮准入是逐条指针条目，**轮轮
        不断供**）。首轮（无历史）除外，准入**不得归零**。"""
        seen, session = self._run()
        counts: dict[int, int] = {}
        for p in self._assemblies(session):
            turn = int(p.get("turn") or 0)
            counts[turn] = len([x for x in (p.get("sections") or [])
                                if x.get("kind") == "tool-result"])
        self.assertTrue(counts, "没有装配轮")
        for turn, n in sorted(counts.items()):
            if turn == 0:
                continue          # 首轮无历史，零准入是本形（批81 同）
            self.assertGreaterEqual(n, 1,
                                    f"turn {turn} tool-result 零准入（比批81 恶化）")


class MirrorProductionRender(_Session):
    """② 镜面生产渲染：登记位三处自查＋端到端工件断言（真 context.assembled，
    非剧本）。"""

    def _script(self, turn: int, _tool, _final):
        if turn >= 6:
            return _final("收工")
        if turn == 1:
            return _tool("run_tests", {})
        return _tool("read_file", {"path": "src/marshmallow/utils.py"})

    def _run(self):
        return self._run_engine(
            "test-b86-mirror", self._script,
            tools=["read_file", "search", "run_tests"],
            turns=7)

    def test_37_registration_slots_all_three(self):
        """**登记位自查**（批78/80 自查法）：渲染去向政策件／镜面排序／预算
        三处都核——progress-mirror 走 system 槽；指令块／断粮块在热序尾；
        法册 progress-mirror 份额与单元在册。"""
        policy = tomllib.loads(RENDER_POLICY.read_text(encoding="utf-8"))
        slots = {str(r.get("kind")): r for r in (policy.get("slot") or [])}
        self.assertIn("progress-mirror", slots, "渲染政策件缺 progress-mirror 去向")
        self.assertEqual(slots["progress-mirror"].get("to"), "system",
                         "progress-mirror 去向不是 system（模型看不见）")
        order = mirrormod.HOT_ORDER
        self.assertIn(mirrormod.BLOCK_DIRECTIVE, order,
                      "镜面热序缺指令块（指令行会丢）")
        self.assertIn(mirrormod.BLOCK_STARVE, order,
                      "镜面热序缺断粮块（断粮现状会丢）")
        kinds = tomllib.loads(KINDS.read_text(encoding="utf-8"))
        row = (kinds.get("kind") or [])
        mirror_row = next((r for r in row if r.get("id") == "progress-mirror"),
                          None)
        self.assertIsNotNone(mirror_row, "法册 context-kinds 缺 progress-mirror")
        self.assertGreater(float(mirror_row.get("budget_share") or 0), 0,
                           "progress-mirror 份额为零（永远装不进）")
        self.assertGreater(int(mirror_row.get("unit_budget_tokens") or 0), 0,
                           "progress-mirror 单元预算为零")

    def test_38_production_payload_contains_mirror_block(self):
        """**生产装配含镜面块**（端到端工件断言，非剧本）：真会话的
        context.assembled 里 progress-mirror 小节在场、载荷正文含镜面热块
        （F 现状／跑测读数），指令行与断粮块随镜面进载荷。"""
        seen, session = self._run()
        self.assertTrue(seen, "会话没跑起来")
        rows = self._assemblies(session)
        with_mirror = [r for r in rows
                       if any(x.get("kind") == "progress-mirror"
                              for x in (r.get("sections") or []))]
        self.assertTrue(with_mirror, "生产装配零镜面小节（镜面渲染丢失）")
        for p in with_mirror:
            turn = int(p.get("turn") or 0)
            body = p.get("_body") or {}
            text = json.dumps(body, ensure_ascii=False)
            self.assertIn("progress", text.lower(),
                          f"turn {turn} 载荷正文缺镜面块")
        # 指令行（断粮期镜面块内）逐轮在场。
        starved = [r for r in with_mirror if int(r.get("turn") or 0) >= 5]
        for p in starved:
            text = json.dumps(p.get("_body") or {}, ensure_ascii=False)
            self.assertIn("轮次太多", text,
                          f"turn {p.get('turn')} 镜面块里没有指令行")
