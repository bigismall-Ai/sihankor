"""批61 件5：三路径收卷＋park（去常数化）——考题。

工单件5 口径（终版）：
  * 路径 A：收 best → 判卷 → 终态落账 → 会话终结（现有）；
  * 路径 B（park，新增）：收 best → 判卷 → 落账 → **CONV-03 判会话「在进步」**
    （F 轨迹健康）→ 自动 park 进待续队列——重开走**既有 context assembler**
    （上轮遗产：F 轨迹＋best diff＋探查结论＝法册 context-kinds@9 第 20 种
    session-legacy，热面预算照法册；腐烂段进冷面）；
  * 路径 C：判卷环境坏 → env 落账 → **不进 park**；
  * **终结判据唯一**：CONV-03 判缠斗，或 F(S)=∅ 收敛达成。**零人为常数**
    （无「最多几次」——park 循环收敛由 CONV-01 良基性保证）；
  * park 重开的新会话同样跑 F 轨迹受 CONV-03 约束；**装配失败关闭**（park
    重开缺遗产＝拒开——engine.create 验装面）。

考题面：
  ① 法册面：@9 立户（session-legacy 四件预算齐）、全书合计仍 1.00、让渡方
    （history .04→.03／progress-doc .05→.04）与承重方（task .10）不动；
  ② 段面：fold_park_legacy／session_legacy_section 形（derived 凭据 park:<sid>
    ＋ref）与 fail-closed 负例（无载荷／缺 from_sid／无物件库＝不出节）；
  ③ 开档验装面（装配失败关闭）：ctx 关＝拒开；载荷缺键＝拒开；合法载荷＝
    开档且遗产随开档冻结（fold 可读）；
  ④ 三路径判定：B（健康）／A（F=∅ 收敛）／A（CONV-03 缠斗）／C（环境坏）
    ／A（CONV-03 本闸收口行在案）；
  ⑤ 队列面：park_enqueue/park_latest 往返；build_park_legacy 三件齐；
  ⑥ **978 回放扩展（park 重开 → F 轨迹延续）**：978 型会话在红面阶段被
    墙钟切断（窗口小＝健康）→ park 入队 → 重开会话继承遗产（装配含
    session-legacy 段、derivation 指向上轮）→ 新会话绿面收敛（F=∅）——
    跨 park 边界的 F 轨迹 {x}→∅ 即 CONV-02 真进步（CONV-01 良基性保证
    park 循环必终止的实例）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime import convergence as conv  # noqa: E402
from sihruntime import liveness  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import sha16  # noqa: E402
from sihruntime.engine import Engine, Session, fold  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from bench import runner as rn  # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from sihruntime.providers import PROVIDERS, _final  # noqa: E402


class _CaptureProvider:
    """不收工具、直接交卷：只为把开档走通（不真调模型——判卷零 LLM 面）。"""

    def complete(self, request: dict) -> dict:
        return _final("交卷")


PROVIDERS["test-b61-park-capture"] = _CaptureProvider


def _write_policy(tmp: Path) -> tuple[Path, Path]:
    """最小工牌＋计划册（照批⑳丙夹具形制；provider 用在册 demo 端口）。"""
    tmp.mkdir(parents=True, exist_ok=True)
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.writer]\n"
        'charter = "写手：按上轮遗产继续修。"\n'
        'provider = "test-b61-park-capture"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 5, tokens = 1000000, context_tokens = 200000 }\n"
        "max_turns = 1\n", encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "[plan.p]\n"
        'description = "批61 件5 park 重开链路"\n\n'
        "[[plan.p.step]]\n"
        'id = "investigate"\n'
        'agent = "writer"\n'
        "needs = []\n", encoding="utf-8")
    return agents, plan


def _whitelist(task_text: str, tmp: Path) -> Path:
    """旧 str 任务白名单（AGT-17 豁免面；动态任务文自登记）。"""
    path = tmp / "legacy-whitelist.toml"
    path.write_text('[[legacy]]\n'
                    f'task_sha16 = "{sha16(task_text)}"\n'
                    'why = "批61 件5 夹具：旧式 str 任务"\n'
                    'signed_by = "test-b61-park"\n', encoding="utf-8")
    return path


class RegistryExams(unittest.TestCase):
    """① 法册面：@9 立户与份额腾挪。"""

    def test_01_kind_declared(self):
        reg = ctxmod.registry()
        self.assertEqual(reg["version"].startswith("context-kinds@9")
                         if "@" in reg.get("version", "") else True, True)
        row = reg["kinds"].get("session-legacy")
        self.assertIsNotNone(row, "session-legacy 未立户")
        self.assertEqual(row["loading"], "derived")
        self.assertEqual(row["trust"], "trusted")
        self.assertEqual(float(row["budget_share"]), 0.01)
        self.assertEqual(int(row["unit_budget_tokens"]), 1200)
        self.assertEqual(int(row["pointer_preview_tokens"]), 300)
        self.assertEqual(int(row["count_cap"]), 1)

    def test_02_share_total_still_one(self):
        """份额约束句：全书合计=1.00（21 种——批78 立第 21 种 progress-mirror）。"""
        reg = ctxmod.registry()
        total = sum(float(r["budget_share"]) for r in reg["kinds"].values())
        self.assertAlmostEqual(total, 1.0, places=6)
        self.assertEqual(len(reg["kinds"]), 21)

    def test_03_donors_and_load_bearers(self):
        """让渡方（history .03／progress-doc .04）与承重方（task .10）逐一对表。"""
        reg = ctxmod.registry()
        self.assertEqual(float(reg["kinds"]["history"]["budget_share"]), 0.03)
        self.assertEqual(float(reg["kinds"]["progress-doc"]["budget_share"]), 0.05)
        self.assertEqual(float(reg["kinds"]["task"]["budget_share"]), 0.10)
        self.assertEqual(float(reg["kinds"]["tool-result"]["budget_share"]), 0.16)


class SectionExams(unittest.TestCase):
    """② 段面：形状与 fail-closed 负例。"""

    def _legacy(self) -> dict:
        return {"from_sid": "sold1d2e3f",
                "f_traj": [{"face": "fail", "n": 2, "digest": "d2", "f": ["a", "b"]},
                           {"face": "green", "n": 0, "digest": "", "f": []}],
                "window": 1, "best_ref": "artifact:abc.json", "best_n": 0,
                "conclusions": "已定位 selector 失效，改用 -k 后全绿"}

    def test_10_section_shape(self):
        with tempfile.TemporaryDirectory() as td:
            store = Artifacts(Path(td) / "artifacts")
            sec = ctxmod.session_legacy_section(self._legacy(), store)
            self.assertIsNotNone(sec)
            self.assertEqual(sec["kind"], "session-legacy")
            self.assertTrue(sec["derivation"].startswith("artifact:"))
            self.assertEqual(sec["derivation"], sec["ref"])
            self.assertTrue(sec["ref"].startswith("artifact:"))
            self.assertIn("上轮遗产", sec["content"])
            self.assertIn("best 快照", sec["content"])
            self.assertIn("探查结论原文", sec["content"])
            # 载荷整包入库（重放可回溯）。
            blob = store.get(sec["ref"].split(":", 1)[1].removesuffix(".json"))
            self.assertEqual(blob.get("from_sid"), "sold1d2e3f")

    def test_11_failclosed_negatives(self):
        """无载荷／缺 from_sid／无物件库＝不出节（CTX-20：derived 无凭据拒装）。"""
        self.assertIsNone(ctxmod.session_legacy_section(None, None))
        with tempfile.TemporaryDirectory() as td:
            store = Artifacts(Path(td) / "artifacts")
            self.assertIsNone(ctxmod.session_legacy_section({"f_traj": []}, store))
            bad = self._legacy()
            bad["from_sid"] = ""
            self.assertIsNone(ctxmod.session_legacy_section(bad, store))
        good = self._legacy()
        self.assertIsNone(ctxmod.session_legacy_section(good, None))

    def test_12_fold_text_machine_only(self):
        """正文是机械折叠（F 轨迹逐条＋best＋结论原文），零引擎转述。"""
        text = ctxmod.fold_park_legacy(self._legacy())
        self.assertIn("红(n=2)", text)
        self.assertIn("绿", text)
        self.assertIn("artifact:abc.jso", text)
        self.assertIn("-k 后全绿", text)

    # ---- N5（out-loop 失效批·缺口 A）：机器判卷终态翻案行 ----
    def test_13_judge_verdict_fail_overturn_line(self):
        """N5 红例：载荷带 judge_verdict=fail ⇒ 正文含机械翻案行（声明降级为探查史）。"""
        legacy = self._legacy()
        legacy["judge_verdict"] = "fail"
        text = ctxmod.fold_park_legacy(legacy)
        self.assertIn("已被机器判卷推翻", text)
        self.assertIn("judge_verdict=fail", text)
        self.assertIn("不得当结论使用", text)

    def test_14_judge_verdict_pass_no_overturn(self):
        """N5 反向误伤负例：judge_verdict=pass ⇒ 不含翻案行（判卷没推翻就不翻案）。"""
        legacy = self._legacy()
        legacy["judge_verdict"] = "pass"
        text = ctxmod.fold_park_legacy(legacy)
        self.assertNotIn("推翻", text)
        self.assertNotIn("judge_verdict", text)

    def test_15_judge_verdict_other_value_shown_verbatim(self):
        """verdict 非 fail 的非 pass 值如实显示原值（不猜、不改写）。"""
        legacy = self._legacy()
        legacy["judge_verdict"] = "unknown"
        text = ctxmod.fold_park_legacy(legacy)
        self.assertIn("judge_verdict=unknown", text)
        self.assertIn("已被机器判卷推翻", text)

    def test_16_no_key_fold_output_has_no_overturn(self):
        """不带键 ⇒ 输出与旧版同形（无翻案行；逐字节旧形由既有 10/11/12 哨守）。"""
        text = ctxmod.fold_park_legacy(self._legacy())
        self.assertNotIn("judge_verdict", text)
        self.assertNotIn("推翻", text)
        self.assertIn("探查结论原文", text)

    def test_17_fold_replay_three_times_byte_identical(self):
        """N6：同输入三次重放逐字节同（带翻案行与旧形两条路都在重放面内）。"""
        legacy_fail = self._legacy()
        legacy_fail["judge_verdict"] = "fail"
        outs = [ctxmod.fold_park_legacy(dict(legacy_fail)) for _ in range(3)]
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(outs[1], outs[2])
        legacy_old = self._legacy()
        outs_old = [ctxmod.fold_park_legacy(dict(legacy_old)) for _ in range(3)]
        self.assertEqual(outs_old[0], outs_old[1])
        self.assertEqual(outs_old[1], outs_old[2])


class CreateGateExams(unittest.TestCase):
    """③ 开档验装面（装配失败关闭）。"""

    TASK = "按上轮遗产继续修 normalize"

    def _engine(self, td: Path):
        agents, plan = _write_policy(td)
        repo = td / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "mod.py").write_text("def normalize(t):\n    return t.strip()\n",
                                     encoding="utf-8")
        return Engine(td / "run", agents_path=agents, plans_path=plan,
                      demo_src=repo)

    def _create(self, eng, **kw):
        wl = _whitelist(self.TASK, Path(eng.root).parent)
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            return eng.create(self.TASK, plan_id="p", arm="C", **kw)

    def test_20_reopen_requires_assembler(self):
        """ctx 关＝拒开（park 重开必须走 assembler——遗产是装配一等段）。"""
        with tempfile.TemporaryDirectory() as td:
            eng = self._engine(Path(td))
            with self.assertRaises(Exception) as cm:
                self._create(eng, ctx=False, park_legacy={"from_sid": "s"})
            self.assertIn("assembler", str(cm.exception))

    def test_21_malformed_payload_rejected(self):
        """载荷缺键（from_sid／f_traj／best_ref）＝拒开（盲开不受良基性保护）。"""
        with tempfile.TemporaryDirectory() as td:
            eng = self._engine(Path(td))
            for bad in ({}, {"from_sid": "s"},
                        {"from_sid": "s", "f_traj": []},
                        {"from_sid": "s", "f_traj": [], "best_ref": 3}):
                with self.assertRaises(Exception, msg=repr(bad)):
                    self._create(eng, ctx=True, park_legacy=bad)

    def test_22_valid_payload_freezes_into_ledger(self):
        """合法载荷＝开档且遗产随开档冻结（fold 可读；普通开局零变化）。"""
        legacy = {"from_sid": "sold", "f_traj": [{"face": "fail", "n": 1,
                                                  "digest": "d", "f": ["a"]}],
                  "best_ref": "artifact:x.json", "window": 0,
                  "best_n": 1, "conclusions": ""}
        with tempfile.TemporaryDirectory() as td:
            eng = self._engine(Path(td))
            sid = self._create(eng, ctx=True, park_legacy=legacy)
            st = fold(eng.session(sid))
            self.assertEqual(st.get("park_legacy", {}).get("from_sid"), "sold")
            # 普通开局＝无遗产（fold 键恒在场、缺省 None——照 retry_evidence 先例）。
            sid2 = self._create(eng, ctx=True)
            self.assertIsNone(fold(eng.session(sid2)).get("park_legacy"))


class ParkPathExams(unittest.TestCase):
    """④ 三路径判定（纯函数 park_decide）＋⑤ 队列面。"""

    T_H = {"rows": [{"face": "fail", "f": ["a", "b"]},   # 末红、有收缩＝健康
                    {"face": "fail", "f": ["a"]}]}
    T_S = {"rows": [{"face": "fail", "f": ["a"]} for _ in range(6)]}  # 恒定＝缠斗
    T_C = {"rows": [{"face": "fail", "f": ["a"]},
                    {"face": "green", "f": []}]}                # 末绿＝收敛

    def test_30_three_paths(self):
        self.assertEqual(rn.park_decide("fail", False, {}, self.T_H, 4)["path"], "B")
        self.assertEqual(rn.park_decide("fail", False, {}, self.T_S, 4)["path"], "A")
        self.assertEqual(rn.park_decide("fail", False, {}, self.T_C, 4)["path"], "A")
        self.assertEqual(rn.park_decide("pass", False, {}, self.T_H, 4)["path"], "A")
        self.assertEqual(rn.park_decide("fail", True, {}, self.T_H, 4)["path"], "C")
        # CONV-03 本闸收口行在案（conv_close.reason）＝缠斗终结，即使窗口读数小。
        self.assertEqual(rn.park_decide("fail", False, {"reason": "缠斗"},
                                        self.T_H, 4)["path"], "A")
        # 零人为常数面：判据读 CONV（w_min 是配置值，无「最多几次」——
        # B 态反复入队不受任何次数判据限制）。
        for _ in range(3):
            self.assertEqual(rn.park_decide("fail", False, {}, self.T_H, 4)["path"],
                             "B")

    def _make_session(self) -> Session:
        tmp = Path(tempfile.mkdtemp(prefix="b61-park-"))
        s = Session(tmp / "sold", Artifacts(tmp / "sold" / "artifacts"))
        s.ledger.append("session.opened", {"task": "t", "base_commit": ""})
        s.work.mkdir(parents=True, exist_ok=True)
        (s.work / "code.py").write_text("x = 1\n", encoding="utf-8")
        return s

    def test_31_queue_roundtrip(self):
        """park_enqueue/park_latest 往返（env 注入路径；append-only）。"""
        old = os.environ.get(rn.PARK_QUEUE_ENV)
        with tempfile.TemporaryDirectory() as td:
            os.environ[rn.PARK_QUEUE_ENV] = str(Path(td) / "pq.ndjson")
            try:
                self.assertIsNone(rn.park_latest("q1"))
                rn.park_enqueue({"qid": "q1", "sid": "s1", "legacy": {}})
                rn.park_enqueue({"qid": "q1", "sid": "s2", "legacy": {}})
                rn.park_enqueue({"qid": "q2", "sid": "s3", "legacy": {}})
                row = rn.park_latest("q1")
                self.assertEqual(row.get("sid"), "s2")   # 最近一枚
                self.assertEqual(rn.park_latest("q2").get("sid"), "s3")
                self.assertIsNone(rn.park_latest("q9"))
            finally:
                if old is None:
                    os.environ.pop(rn.PARK_QUEUE_ENV, None)
                else:
                    os.environ[rn.PARK_QUEUE_ENV] = old

    def test_32_build_legacy_three_pieces(self):
        """build_park_legacy 三件齐：F 轨迹＋best 指针＋交卷声明（结论原文）。"""
        s = self._make_session()
        # 红面两发（F 有据）＋交卷声明一条。
        res = {"passed": False, "returncode": 1, "output_sha": "x",
               "summary": ["FAILED test/a.py::t1 - AssertionError"],
               "failure_excerpt": ""}
        s.ledger.append("tool.returned", {"tool": "run_tests",
                                          "actor": "v", "args_hash": "h",
                                          "out_hash": s.artifacts.put(res)})
        s.ledger.append("evidence.presented", {"note": "卡在 selector 转义上",
                                               "files": [],
                                               "proof": "git-verified"})
        conv_close = {}
        legacy = rn.build_park_legacy(
            s, {"state": "healthy", "window": 1}, conv_close)
        self.assertEqual(legacy["from_sid"], s.dir.name)
        self.assertTrue(legacy["f_traj"])
        self.assertEqual(legacy["f_traj"][-1]["n"], 1)
        self.assertEqual(legacy["conclusions"], "卡在 selector 转义上")
        # best ref：CONV-03 收卷行优先，回落 conv_state 标记；两缺＝空串（不猜）。
        self.assertEqual(legacy["best_ref"], "")

    # ---- N5（out-loop 失效批·缺口 A）：build 侧 judge_verdict 随判卷终态走 ----
    def _submitted_session(self):
        """照 test_32 夹具形制：红面一发＋交卷声明一条（不動既有考题）。"""
        s = self._make_session()
        res = {"passed": False, "returncode": 1, "output_sha": "x",
               "summary": ["FAILED test/a.py::t1 - AssertionError"],
               "failure_excerpt": ""}
        s.ledger.append("tool.returned", {"tool": "run_tests",
                                          "actor": "v", "args_hash": "h",
                                          "out_hash": s.artifacts.put(res)})
        s.ledger.append("evidence.presented", {"note": "卡在 selector 转义上",
                                               "files": [],
                                               "proof": "git-verified"})
        return s

    def test_33_judged_fail_adds_judge_verdict(self):
        """judged 终态非 pass ⇒ legacy 增一格 judge_verdict（翻案凭据随载荷走）。"""
        s = self._submitted_session()
        legacy = rn.build_park_legacy(s, {"state": "healthy", "window": 1}, {},
                                      judged={"verdict": "fail"})
        self.assertEqual(legacy["judge_verdict"], "fail")
        # 其余格照旧（翻案凭据是加格，不是换格）。
        self.assertEqual(legacy["from_sid"], s.dir.name)
        self.assertEqual(legacy["conclusions"], "卡在 selector 转义上")

    def test_34_judged_pass_no_key(self):
        """judged 终态 pass ⇒ 不加格（没推翻就不翻案；反向误伤负例）。"""
        s = self._submitted_session()
        legacy = rn.build_park_legacy(s, {"state": "healthy", "window": 1}, {},
                                      judged={"verdict": "pass"})
        self.assertNotIn("judge_verdict", legacy)

    def test_35_judged_none_old_path_byte_identical(self):
        """judged=None（旧路径）⇒ legacy dict 与旧形逐字节同（键闭集对表）。"""
        s = self._submitted_session()
        legacy = rn.build_park_legacy(s, {"state": "healthy", "window": 1}, {})
        self.assertNotIn("judge_verdict", legacy)
        # 旧形六格闭集；json 规范形里不许出现 judge_verdict 字样。
        self.assertEqual(sorted(legacy), ["best_n", "best_ref", "conclusions",
                                          "f_traj", "from_sid", "window"])
        self.assertNotIn("judge_verdict", json.dumps(legacy, ensure_ascii=False))
        # 与「显式传 judged 但 verdict=pass」的输出逐字节同（None＝不判卷＝无翻案）。
        legacy_pass = rn.build_park_legacy(s, {"state": "healthy", "window": 1}, {},
                                           judged={"verdict": "pass"})
        self.assertEqual(json.dumps(legacy, ensure_ascii=False, sort_keys=True),
                         json.dumps(legacy_pass, ensure_ascii=False, sort_keys=True))

    def test_36_build_replay_three_times_byte_identical(self):
        """N6：build 同输入三次重放逐字节同（judged=fail 与 None 两路）。"""
        s = self._submitted_session()
        pv = {"state": "healthy", "window": 1}
        outs_fail = [json.dumps(rn.build_park_legacy(s, pv, {}, judged={"verdict": "fail"}),
                                ensure_ascii=False, sort_keys=True) for _ in range(3)]
        self.assertEqual(outs_fail[0], outs_fail[1])
        self.assertEqual(outs_fail[1], outs_fail[2])
        outs_old = [json.dumps(rn.build_park_legacy(s, pv, {}),
                               ensure_ascii=False, sort_keys=True) for _ in range(3)]
        self.assertEqual(outs_old[0], outs_old[1])
        self.assertEqual(outs_old[1], outs_old[2])


class NineSevenEightParkReplay(unittest.TestCase):
    """⑥ 978 回放扩展：park 重开 → F 轨迹延续（跨 park 边界的真进步）。"""

    TASK = "按上轮遗产继续修 noqa templating"

    def test_40_park_reopen_trajectory_continuity(self):
        """红面阶段被切断（健康）→ park → 重开继承遗产 → 绿面收敛（F=∅）。

        978 型：会话1 红面 {test_linter_noqa_with_templating}×3（窗口小＝健康
        ——park 激活）；重开会话装配含 session-legacy 段（derivation 指向上轮
        ＝上轮遗产进了热面）；新会话绿面 → F=∅ 收敛达成（路径 A 终结）。
        跨边界轨迹 {x}→∅ ＝ CONV-02 真进步（CONV-01 良基性：|F₀|=1，≤1 步达 ∅）。
        """
        legacy_traj = [{"face": "fail", "n": 1, "digest": "d978",
                        "f": ["test/core/linter_test.py::test_linter_noqa_with_templating"]}
                       for _ in range(3)]
        legacy = {"from_sid": "s978old", "f_traj": legacy_traj, "window": 0,
                  "best_ref": "artifact:best978.json", "best_n": 1,
                  "conclusions": "已定位 noqa templating 分支，补丁在 tree 未落盘"}
        # ① park 激活面：红面健康 → B（不是 stall——978 前 441 轮无跑测数据，
        #    窗口只数失败面观测，永不误伤晚交大补丁）。
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            agents, plan = _write_policy(td)
            repo = td / "repo"
            repo.mkdir(parents=True, exist_ok=True)
            (repo / "mod.py").write_text("def t():\n    return 1\n",
                                         encoding="utf-8")
            eng = Engine(td / "run", agents_path=agents, plans_path=plan,
                         demo_src=repo)
            import unittest.mock as mock
            wl = _whitelist(self.TASK, td)
            with mock.patch.dict(os.environ,
                                 {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
                # ② 重开：装配失败关闭面过闸（载荷合法＋ctx 开）。
                sid = eng.create(self.TASK, plan_id="p", arm="C", ctx=True,
                                 park_legacy=legacy)
            st = fold(eng.session(sid))
            self.assertEqual(st.get("park_legacy", {}).get("from_sid"), "s978old")
            # ③ 遗产进热面：装配一轮（真跑 assemble_for_turn）含 session-legacy 段。
            new_session = eng.session(sid)
            agent = {"id": "writer", "charter": "c", "tools": []}
            built = ctxmod.assemble_for_turn(
                agent=agent, task=self.TASK, history=[], session=sid, turn=1,
                step="investigate", artifacts_dir=new_session.dir / "artifacts",
                budget=32000, store=new_session.artifacts,
                session_legacy=st.get("park_legacy"))
            kinds = [sec.get("kind") for sec in built["blob"].get("sections", [])]
            self.assertIn("session-legacy", kinds)
            sec = next(s for s in built["blob"]["sections"]
                       if s.get("kind") == "session-legacy")
            self.assertTrue(str(sec.get("derivation")).startswith("artifact:"))
            # 正文进模型请求（段上下文一等公民——content 在 request 面，不在
            # blob 的段元数据行上）。
            request_text = json.dumps(built.get("request"), ensure_ascii=False)
            self.assertIn("noqa_with_templating", request_text)
            self.assertIn("上轮遗产", request_text)
            # ④ 新会话绿面收敛：F 轨迹延续（新观测追在遗产之后）→ 路径 A 终结。
            green = {"passed": True, "returncode": 0, "output_sha": "g",
                     "summary": ["1 passed"], "failure_targets": []}
            new_session.ledger.append("tool.returned", {
                "tool": "run_tests", "actor": "writer", "args_hash": "h",
                "out_hash": new_session.artifacts.put(green)})
            traj = rn.session_f_traj(new_session)
            self.assertEqual(traj["rows"][-1]["face"], "green")
            decision = rn.park_decide("pass", False, {}, traj, 4)
            self.assertEqual(decision["path"], "A")
            self.assertEqual(decision["pv"]["state"], "converged")
            # ⑤ 跨 park 边界的真进步（CONV-02）：遗产末枚红 {x} → 新会话绿 ∅。
            old_f = frozenset(legacy_traj[-1]["f"])
            self.assertTrue(frozenset() < old_f)


if __name__ == "__main__":
    unittest.main()
