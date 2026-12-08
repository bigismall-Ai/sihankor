"""批⑳丙（2026-11-21）：bench 层打回证据接进 verify-result 段类（真机复跑 VR段=0 实锤）。

病根：批⑳乙把 `verify-result` 段类立了户（法册 context-kinds@8 第 19 种）、接进了
engine 的 **accept-retry 机关**——但那条机关的资格门是「工具面有 present＋task_done」
（chat／施工线）。**bench 工位没有这两件工具** → 打回材料永远 None → 99 轮里
verify-result 段零在场（VR段=0 实锤）。而 bench 的打回证据走的是**另一条路**：
bench 层判回后自组「【上一轮验收失败（打回迭代）】」通知（节点摘要截 160、行内再
截 120），随下一局注入——还挂着旧字符帽，法册的 12000 单元预算管不着它。

修法不是动资格门（chat／施工线的门是对的），而是**把 bench 层的证据也接上户**：
bench 层组**结构化证据材料**（JSON 落靶场根）→ 引擎开局读件、按面投递——
  ① ctx 面（ctx@1／ctx@2）：经乙已立的 `verify_result_section()` 进装配（法册执法：
     单元／份额／指针全套；CTX-16 超限转指针）；
  ② 非 ctx 面：回退**旧文本通知**（逐字节照旧 2026-11-17 bench 口径）；
  ③ 首局无件：零变化。

本文件的红绿主线（八道）：
  ① 材料形：结构化 JSON（nodes／cumulative／attempt），摘录**完整不预截**；
  ② 旧文本通知：逐字节照旧（下游兼容）；
  ③ **bench 判回 → 下一局 assembled sections 出现 `verify-result` 段**（kind／来源
     断言）——本批的正题；
  ④ **证据材料超 12000 → 段转指针**（ref／preview 断言）；
  ⑤ **完整摘录不再被 160／120 截断**（长 TypeError 全文在场）；
  ⑥ **首局无证据件 → assembled 逐字节不变**（回归）；
  ⑦ 非 ctx 面 → 旧文本通知逐字节在场（逐字节不变）；
  ⑧ 两线各走各的投递路：chat 线 accept-retry 机关的资格门原样保留。

跑法：`cd runtime && env PYTHONPATH=. python3 -m unittest discover -s tests -p "test_ctx_batch20c_bench_retry_evidence.py" -v`
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
for _p in (str(RUNTIME), str(REPO / "py")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

import context_assembler as ca  # noqa: E402  法源侧装配器（只求值、不私设规则）
# 待开口：context_assembler 的函数级读面（assemble／load_registry／
# declare_slots／read_ref）无命令口——CLI 注册表「context-assembler」行只认
# 装配单文件（--registry／--artifacts／--out），给不出库内函数级调用；
# 待设备开口「可指定装配单的读命令口」。
from bench import bank as bankmod  # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from bench import runner as runnermod  # noqa: E402
from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.providers import PROVIDERS, _final  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 法册定标值（context-kinds@8；与乙的立户套件同源）。
VERIFY_UNIT = 12000
VERIFY_SHARE = 0.12
VERIFY_PREVIEW = 300

#: 判卷侧的一个红节点（bench 真机口径：node/status/summary/failure_excerpt）。
RED_NODE = {
    "node": "tests/test_x.py::test_y",
    "status": "failed",
    "summary": ["E   TypeError: boom", "FAILED tests/test_x.py::test_y"],
    "failure_excerpt": ("E   TypeError: unsupported operand type(s) for +: "
                        "'int' and 'str'\n"
                        "E   assert normalize('x') == 1\n"),
    "evidence_ref": "artifact:abc123.json",
}

#: 旧文本通知（2026-11-17 bench 口径）——本批**逐字节照旧**。
LEGACY_HEAD = ("【上一轮验收失败（打回迭代）】以下节点仍红，请在上版补丁基础上"
               "继续修复（本仓改动已累积，勿重做已修部分）：")

#: 长 TypeError（考题⑤：完整摘录不再被 160／120 截断）。
LONG_TYPE_ERROR = ("E   TypeError: unsupported operand type(s) for +: 'int' and 'str'\n"
                   + "".join(f"E   栈帧 {i}: normalize() 里少了一次转换\n"
                             for i in range(60)))


def _old_legacy_notice(judged: dict) -> str:
    """旧实现（2026-11-17）——本批的**对照 oracle**：逐字节照旧就照它。"""
    reds = [(n.get("node"), str(n.get("summary"))[-160:])
            for n in (judged or {}).get("nodes") or [] if n.get("status") != "passed"]
    if not reds:
        return ""
    return ("【上一轮验收失败（打回迭代）】以下节点仍红，请在上版补丁基础上"
            "继续修复（本仓改动已累积，勿重做已修部分）：\n"
            + "\n".join(f"· {n}: {sm[:120]}" for n, sm in reds))


class _CaptureProvider:
    """不收工具、直接交卷：只为把装配后的 request 抓下来。"""

    CAPTURED: list[dict] = []

    def complete(self, request: dict) -> dict:
        _CaptureProvider.CAPTURED.append(request)
        return _final("交卷")


PROVIDERS["test-b20c-capture"] = _CaptureProvider


def _write_policy(tmp: Path, context_tokens: int = 200000) -> tuple[Path, Path]:
    tmp.mkdir(parents=True, exist_ok=True)
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.writer]\n"
        'charter = "写手：按打回证据继续修。"\n'
        'provider = "test-b20c-capture"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        f"budget = {{ calls = 5, tokens = 1000000, context_tokens = {context_tokens} }}\n"
        "max_turns = 1\n",
        encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.p]\n"
        'description = "批⑳丙 打回证据链路"\n\n'
        "[[plan.p.step]]\n"
        'id = "investigate"\n'
        'agent = "writer"\n'
        "needs = []\n",
        encoding="utf-8")
    return agents, plan


def _make_repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir(parents=True)
    (repo / "mod.py").write_text("def normalize(t):\n    return t.strip()\n",
                                 encoding="utf-8")
    return repo


def _whitelist(task_texts: list[str], tmp: Path) -> Path:
    """旧 str 任务白名单（AGT-17 豁免面）——动态任务文自登记。

    两条都登记（照 bench 线的做法）：带打回通知的那条（非 ctx 面逐字节照旧）与
    摘掉通知的那条（ctx 面引擎把通知摘了、改由 verify-result 段承载）——两面各
    命中自己那条。
    """
    path = tmp / "legacy-whitelist.toml"
    entries = []
    for text in task_texts:
        entries.append('[[legacy]]\n'
                       f'task_sha16 = "{sha16(text)}"\n'
                       'why = "批⑳丙 夹具：旧式 str 任务"\n'
                       'signed_by = "test-b20c"\n')
    path.write_text("".join(entries), encoding="utf-8")
    return path


def _of(sess, kind: str) -> list[dict]:
    return [e["payload"] for e in sess.ledger.events if e["type"] == kind]


def _plan(sess) -> dict:
    """装配单（引擎**实际装了什么**的全量快照；正文在物件库）。"""
    ctx_ev = _of(sess, "context.assembled")[0]
    return sess.artifacts.get(ctx_ev["plan_ref"])


def _blob(sess) -> dict:
    """上下文物件（账上那一份：每节一行的读数）。"""
    ctx_ev = _of(sess, "context.assembled")[0]
    return sess.artifacts.get(ctx_ev["ctx_ref"])


def _cards(sess) -> list[dict]:
    """装配器最终装出来的 verify-result 卡（照乙的套件口径：拿装配单重装一遍）。"""
    plan = _plan(sess)
    res = ca.assemble(plan, ca.load_registry(), sess.dir / "artifacts",
                      allow_foreign=True)
    return [c for c in res["sections"] if c.get("kind") == "verify-result"]


def _rows(sess) -> list[dict]:
    """账上那几行（kind／mode／trust 的读数面）。"""
    return [r for r in _blob(sess)["sections"] if r.get("kind") == "verify-result"]


class BenchEvidenceMaterialTest(unittest.TestCase):
    """bench 层：结构化证据材料（打回注信点）。"""

    def test_material_shape_and_full_excerpt(self):
        """① 材料形：nodes／cumulative／attempt；摘录**完整不预截**。"""
        mat = runnermod.build_retry_evidence({"nodes": [RED_NODE]}, attempt=2)
        self.assertEqual(set(mat), {"nodes", "cumulative", "attempt"})
        self.assertTrue(mat["cumulative"])
        self.assertEqual(mat["attempt"], 2)
        row = mat["nodes"][0]
        self.assertEqual(row["node"], "tests/test_x.py::test_y")
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["evidence_ref"], "artifact:abc123.json")
        # 完整摘录：断言失败段全文在（不是 160／120 两截的残渣）。
        self.assertIn("TypeError: unsupported operand type(s)", row["summary"])
        self.assertIn("assert normalize('x') == 1", row["summary"])

    def test_material_keeps_long_excerpt_untruncated(self):
        """长摘录**不预截**（长度交给法册管）。"""
        long_node = dict(RED_NODE)
        long_node["failure_excerpt"] = LONG_TYPE_ERROR
        mat = runnermod.build_retry_evidence({"nodes": [long_node]}, attempt=1)
        self.assertEqual(mat["nodes"][0]["summary"], LONG_TYPE_ERROR)
        self.assertGreater(len(mat["nodes"][0]["summary"]), 160)

    def test_material_without_nodes_is_empty(self):
        """没有红节点＝没有材料（空材料不投）。"""
        self.assertEqual(runnermod.build_retry_evidence({"nodes": []}, attempt=1), {})
        self.assertEqual(runnermod.build_retry_evidence({}, attempt=1), {})

    def test_legacy_notice_is_byte_identical(self):
        """② 旧文本通知逐字节照旧（下游兼容——非 ctx 面的消费者还认这串字节）。"""
        judged = {"nodes": [RED_NODE, {"node": "tests/test_x.py::test_z",
                                       "status": "passed", "summary": ["ok"]}]}
        self.assertEqual(runnermod.legacy_retry_notice(judged),
                         _old_legacy_notice(judged))
        self.assertIn(LEGACY_HEAD, runnermod.legacy_retry_notice(judged))

    def test_material_file_lands_in_range_root(self):
        """材料落件：靶场根 `retry_evidence.json`（下一局开局读它）。"""
        with tempfile.TemporaryDirectory() as td:
            target = Path(td)
            mat = runnermod.build_retry_evidence({"nodes": [RED_NODE]}, attempt=3)
            path = runnermod.write_retry_evidence(target, mat)
            self.assertTrue(path)
            self.assertEqual(Path(path).parent, target)
            self.assertEqual(Path(path).name, "retry_evidence.json")
            self.assertEqual(json.loads(Path(path).read_text(encoding="utf-8")), mat)
            # 空材料不落件（首局无件＝零变化）。
            self.assertEqual(runnermod.write_retry_evidence(target, {}), "")


class BenchEvidenceDeliveryTest(unittest.TestCase):
    """接取面（engine）：结构化证据按面投递。"""

    def _run(self, tmp: Path, *, ctx: bool, evidence: dict | None,
             notice: str = "", task: str = "修 normalize 的空格处理"):
        agents, plan = _write_policy(tmp)
        repo = _make_repo(tmp)
        ev_path = ""
        if evidence is not None:
            ev_path = runnermod.write_retry_evidence(tmp / "range", evidence)
        wl = _whitelist([task, task.replace("\n" + notice, "", 1)] if notice
                        else [task], tmp)
        _CaptureProvider.CAPTURED.clear()
        eng = Engine(tmp / "run", agents_path=agents, plans_path=plan, demo_src=repo)
        with mock.patch.dict(os.environ, {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            sid = eng.create(task, plan_id="p", arm="C", ctx=ctx,
                             retry_evidence=ev_path or None, retry_notice=notice)
        return eng, sid

    def test_ctx_face_has_verify_result_section(self):
        """③ bench 判回 → 下一局 assembled sections 出现 verify-result 段。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            mat = runnermod.build_retry_evidence({"nodes": [RED_NODE]}, attempt=1)
            eng, sid = self._run(tmp, ctx=True, evidence=mat)
            sess = eng.session(sid)
            # 账上那几行：kind／来源／信任级／模式都在。
            rows = _rows(sess)
            self.assertEqual(len(rows), 1, _blob(sess)["sections"])
            self.assertEqual(rows[0]["kind"], "verify-result")
            self.assertEqual(rows[0]["mode"], "inline")
            self.assertEqual(rows[0]["trust"], "untrusted")
            # 装配器装出来的那张卡：来源＝验收工位，正文是完整摘录。
            cards = _cards(sess)
            self.assertEqual(len(cards), 1)
            card = cards[0]
            self.assertEqual(card["kind"], "verify-result")
            self.assertEqual(card["source"], "验收工位")
            text = json.loads(card["content"])
            self.assertIn("tests/test_x.py::test_y", text)
            self.assertIn("TypeError: unsupported operand type(s)", text)
            self.assertIn("artifact:abc123.json", text)
            # 模型视图是纯文本（不是 JSON 转义形）。
            view = ctxmod._model_view(_blob(sess)["sections"])
            vr = [c for c in view if c["kind"] == "verify-result"]
            self.assertEqual(len(vr), 1)

    def test_oversized_evidence_becomes_pointer_card(self):
        """④ 超单元预算（>12000）→ 段转指针（ref／preview 断言，kind 不换装）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            big_node = dict(RED_NODE)
            big_node["failure_excerpt"] = "E" * ((VERIFY_UNIT + 6000) * 4)
            mat = runnermod.build_retry_evidence({"nodes": [big_node]}, attempt=1)
            eng, sid = self._run(tmp, ctx=True, evidence=mat)
            sess = eng.session(sid)
            card = _cards(sess)[0]
            self.assertEqual(card["mode"], "pointer")
            self.assertEqual(card["kind"], "verify-result")        # kind 不换装
            self.assertTrue(card["ref"].startswith("artifact:"))
            self.assertTrue(card["preview"])
            self.assertLessEqual(len(card["preview"]), VERIFY_PREVIEW * 4)
            # 账上那几行也记着转指针（转指针不许静默）。
            self.assertEqual(_rows(sess)[0]["mode"], "pointer")

    def test_long_excerpt_is_not_truncated_by_the_old_caps(self):
        """⑤ 完整摘录不再被 160／120 截断（长 TypeError 全文在场）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            long_node = dict(RED_NODE)
            long_node["failure_excerpt"] = LONG_TYPE_ERROR
            mat = runnermod.build_retry_evidence({"nodes": [long_node]}, attempt=1)
            eng, sid = self._run(tmp, ctx=True, evidence=mat)
            sess = eng.session(sid)
            card = _cards(sess)[0]
            self.assertEqual(card["mode"], "inline")
            text = json.loads(card["content"])
            self.assertIn(LONG_TYPE_ERROR, text)          # 全文在
            self.assertIn("栈帧 59", text)                  # 末尾也在
            # 旧那两截的残渣不会单独在场（摘录没被 160／120 切过）。
            self.assertGreater(len(text), 160)

    def test_first_round_without_evidence_is_byte_identical(self):
        """⑥ 首局无证据件 → assembled 逐字节不变（回归）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            eng_a, sid_a = self._run(tmp / "a", ctx=True, evidence=None)
            eng_b, sid_b = self._run(tmp / "b", ctx=True, evidence=None,
                                     task="修 normalize 的空格处理")
            blob_a = _blob(eng_a.session(sid_a))
            blob_b = _blob(eng_b.session(sid_b))
            self.assertEqual(json.dumps(blob_a, sort_keys=True, ensure_ascii=False),
                             json.dumps(blob_b, sort_keys=True, ensure_ascii=False))
            self.assertEqual(_rows(eng_a.session(sid_a)), [])   # 首局无该段
            # 账上也没有多这一键（零变化）。
            opened = _of(eng_a.session(sid_a), "session.opened")[0]
            self.assertNotIn("retry_evidence", opened)

    def test_missing_evidence_file_is_harmless(self):
        """证据件不在场（读不出）→ 如实当没有（不崩、不投）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            agents, plan = _write_policy(tmp)
            repo = _make_repo(tmp)
            task = "修 normalize 的空格处理"
            wl = _whitelist([task], tmp)
            eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            with mock.patch.dict(os.environ, {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                sid = eng.create(task, plan_id="p", arm="C", ctx=True,
                                 retry_evidence=str(tmp / "没有这个件.json"))
            sess = eng.session(sid)
            self.assertEqual(_rows(sess), [])
            opened = _of(sess, "session.opened")[0]
            self.assertNotIn("retry_evidence", opened)

    def test_non_ctx_face_falls_back_to_legacy_notice(self):
        """⑦ 非 ctx 面 → 回退旧文本通知（逐字节照旧，一个字节都不改）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            judged = {"nodes": [RED_NODE]}
            mat = runnermod.build_retry_evidence(judged, attempt=1)
            notice = runnermod.legacy_retry_notice(judged)
            # bench 线的真通路：旧通知随任务文走（extra_task），另加材料通道。
            task = "修 normalize 的空格处理\n" + notice
            eng, sid = self._run(tmp, ctx=False, evidence=mat, notice=notice,
                                 task=task)
            sess = eng.session(sid)
            st = eng.state(sid)
            # 任务文里那串老字节原样在（非 ctx 面逐字节不变）。
            self.assertIn(notice, str(st.get("task") or ""))
            self.assertIn(LEGACY_HEAD, str(st.get("task") or ""))
            # 请求里没有 verify-result 段（非 ctx 面没有装配面）。
            request = _CaptureProvider.CAPTURED[0]
            self.assertNotIn("verify-result", json.dumps(request, ensure_ascii=False))
            # 也没重复投一份 notices（老字节只该来一次）。
            for item in (request.get("notices") or []):
                self.assertNotIn(LEGACY_HEAD, str(item))

    def test_ctx_face_drops_the_legacy_notice_from_the_task(self):
        """ctx 面：任务文里那段截断通知被摘掉（证据改由段承载，不重复投递）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            judged = {"nodes": [RED_NODE]}
            mat = runnermod.build_retry_evidence(judged, attempt=1)
            notice = runnermod.legacy_retry_notice(judged)
            task = "修 normalize 的空格处理\n" + notice
            eng, sid = self._run(tmp, ctx=True, evidence=mat, notice=notice,
                                 task=task)
            sess = eng.session(sid)
            st = eng.state(sid)
            self.assertNotIn(LEGACY_HEAD, str(st.get("task") or ""))
            self.assertIn("修 normalize 的空格处理", str(st.get("task") or ""))
            # 证据改由 verify-result 段承载（完整摘录）。
            cards = _cards(sess)
            self.assertEqual(len(cards), 1)
            text = json.loads(cards[0]["content"])
            self.assertIn("tests/test_x.py::test_y", text)

    def test_two_lines_keep_their_own_delivery_routes(self):
        """⑧ 两线各走各的投递路：chat 线 accept-retry 机关的资格门原样保留。

        chat 线的资格门是「工具面有 present＋task_done」——bench 工位没有这两件
        工具，所以那条机关在 bench 线**永远不投**（这正是病根）；本批不动它，
        另开材料通道接上户。
        """
        src = (PATHS.get("runtime_sihruntime") / "engine.py").read_text(encoding="utf-8")
        self.assertIn('{"present", "task_done"}.issubset', src)
        # 资格门仍在 accept-retry 机关里（没被挪走、没被放宽）。
        self.assertIn("def _retry_material", src)


class BenchJudgeBackHandoffTest(unittest.TestCase):
    """bench 层：判回 → 下一局（**证据材料落件并交到引擎手上**）。"""

    def setUp(self):
        import test_bench_real as BR                  # 夹具族同源复用
        self._BR = BR
        self.tmp = Path(tempfile.mkdtemp(prefix="b20c-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bench_root = self.tmp / "bench"
        self.bench_root.mkdir(parents=True, exist_ok=True)
        old = os.environ.get("SIH_BENCH_ROOT")
        os.environ["SIH_BENCH_ROOT"] = str(self.bench_root)
        self.addCleanup(lambda: os.environ.__setitem__("SIH_BENCH_ROOT", old)
                        if old is not None else os.environ.pop("SIH_BENCH_ROOT", None))
        self.bank = bankmod.load_bank(BR._write_mini_bank(self.tmp))
        self.qid = "probe/mini"
        BR._make_range(self.bench_root, self.qid, BR.CALC_BUG)

    def test_judge_back_hands_structured_evidence_to_next_round(self):
        """判回后：材料落靶场根（结构化 JSON）＋旧文本通知，一起交给下一局。"""
        patch_path = self.tmp / "note.patch"
        patch_path.write_text(
            "diff --git a/note_keep.txt b/note_keep.txt\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            "+++ b/note_keep.txt\n"
            "@@ -0,0 +1 @@\n"
            "+kept\n", encoding="utf-8")
        red = {"node": "tests/test_x.py::test_y", "status": "failed",
               "summary": ["E   TypeError: boom"],
               "failure_excerpt": "E   TypeError: boom\n"}
        calls: list[dict] = []

        def _fake(bank, qid, **kw):
            calls.append(kw)
            if len(calls) == 1:                       # 首局：判负（带补丁）
                return {"id": qid, "status": "completed", "verdict": "fail",
                        "reason": "验收未过：节点红", "terminal": "failed",
                        "session_dir": "", "diff": str(patch_path),
                        "judged": {"nodes": [red]}}
            return {"id": qid, "status": "completed", "verdict": "pass",
                    "reason": "过", "terminal": "completed", "session_dir": "",
                    "diff": "", "judged": {}}

        orig = runnermod.run_real
        runnermod.run_real = _fake
        try:
            out = runnermod.run_real_iterative(self.bank, self.qid,
                                               provider="scripted-writer",
                                               judge_retry_max=1)
        finally:
            runnermod.run_real = orig
        self.assertEqual(out.get("verdict"), "pass", out)
        self.assertEqual(len(calls), 2, calls)
        # 第 1 局（首局）没有证据件（零变化）。
        self.assertFalse(calls[0].get("retry_evidence"))
        # 第 2 局（判回开的）拿到材料件＋旧文本通知。
        kw = calls[1]
        ev = str(kw.get("retry_evidence") or "")
        self.assertTrue(ev, kw)
        self.assertEqual(Path(ev).name, "retry_evidence.json")
        mat = json.loads(Path(ev).read_text(encoding="utf-8"))
        self.assertEqual(set(mat), {"nodes", "cumulative", "attempt"})
        self.assertTrue(mat["cumulative"])
        self.assertEqual(mat["attempt"], 1)
        self.assertEqual(mat["nodes"][0]["node"], "tests/test_x.py::test_y")
        self.assertIn("TypeError: boom", mat["nodes"][0]["summary"])
        # 旧文本通知照旧随任务文走（下游兼容）。
        notice = str(kw.get("retry_notice") or "")
        self.assertIn(LEGACY_HEAD, notice)
        self.assertIn("上一轮验收失败", str(kw.get("extra_task") or ""))


if __name__ == "__main__":
    unittest.main()
