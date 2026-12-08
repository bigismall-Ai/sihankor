"""P-200b：park 续局承诺兑现——park_latest 接线＋遗产跨会话可达。

病根 3（P-200 诊断 §②）：`park=queued` 那一行承诺着「重开走 assembler 继承上轮
遗产」，但 `park_latest` 全仓无生产调用方，`run_real_iterative` 开局不传
`park_legacy` ⇒ 承诺文本对应的代码路不存在。另有一处可达性疑点（诊断报告
标注「推断，未实测」）：`Artifacts` 每会话一个库（且每会话一个 blobstore），
上局 `best_ref` 落在上局库 ⇒ 新会话取不回。

本件考题（先红后绿）：
  ① 接线：`run_real_iterative` 真调 `park_latest`／真传 `park_legacy`；
  ② 可达性实测：跨库不可达**属实**则修（上局 best_ref 在新会话可取回）；
  ③ 无人喂的旧路径逐字节不变（`run_real` 不传遗产时行为零漂移）；
  ④ 既有回归面：`test_b61_park.py` 零回红。
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime")):
    if p not in sys.path:
        sys.path.insert(0, p)

from sihruntime.artifacts import Artifacts            # noqa: E402
from sihruntime.canon import sha16                    # noqa: E402
from sihruntime.engine import Engine, fold            # noqa: E402
from sihruntime import engine as engine_mod           # noqa: E402
from sihruntime.providers import PROVIDERS, _final    # noqa: E402
from bench import runner as rn                        # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。

TASK = "按上轮遗产继续修 normalize"


class _CaptureProvider:
    """不收工具、直接交卷：只为把开档走通（不真调模型——判卷零 LLM 面）。"""

    def complete(self, request: dict) -> dict:
        return _final("交卷")


PROVIDERS["test-p200b-capture"] = _CaptureProvider


def _write_policy(tmp: Path) -> tuple[Path, Path]:
    """最小工牌＋计划册（照批61 件5 夹具形制；ctx_default 开着＝装配面在场）。"""
    tmp.mkdir(parents=True, exist_ok=True)
    agents = tmp / "agents.toml"
    agents.write_text(
        "[agent.writer]\n"
        'charter = "写手：按上轮遗产继续修。"\n'
        'provider = "test-p200b-capture"\n'
        'model = "demo"\n'
        'tools = ["read_file"]\n'
        "budget = { calls = 5, tokens = 1000000, context_tokens = 200000 }\n"
        "max_turns = 1\n", encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(
        "ctx_default = true\n\n"
        "[plan.p]\n"
        'description = "P-200b park 重开接线"\n\n'
        "[[plan.p.step]]\n"
        'id = "investigate"\n'
        'agent = "writer"\n'
        "needs = []\n", encoding="utf-8")
    return agents, plan


def _whitelist(task_text: str, tmp: Path) -> Path:
    """旧 str 任务白名单（AGT-17 豁免面）。"""
    path = tmp / "legacy-whitelist.toml"
    path.write_text('[[legacy]]\n'
                    f'task_sha16 = "{sha16(task_text)}"\n'
                    'why = "P-200b 夹具：旧式 str 任务"\n'
                    'signed_by = "test-p200b"\n', encoding="utf-8")
    return path


class ParkReopenWiring(unittest.TestCase):
    """① 接线面：生产入口真调 park_latest／真传 park_legacy。"""

    def test_10_run_real_iterative_wires_park_legacy(self):
        """`run_real_iterative` 开局取待续队列遗产并喂给 `run_real`。

        真调用生产入口（用桩替 `run_real` 观察喂进去的参数）——不替它猜。
        """
        seen: dict = {}

        def _fake_run_real(bank, qid, **kw):
            seen.update(kw)
            return {"verdict": "pass", "status": "completed", "reason": "ok",
                    "session_dir": "", "diff": "", "judged": {}}

        old_env = os.environ.get(rn.PARK_QUEUE_ENV)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            os.environ[rn.PARK_QUEUE_ENV] = str(td / "pq.ndjson")
            legacy = {"from_sid": "sPARKOLD",
                      "f_traj": [{"face": "fail", "n": 1, "digest": "d",
                                  "f": ["t/a.py::t1"]}],
                      "window": 1, "best_ref": "artifact:abc.json",
                      "best_n": 1, "conclusions": "上轮定位到 selector 转义"}
            rn.park_enqueue({"qid": "q1", "sid": "sPARKOLD", "reason": "r",
                             "legacy": legacy})
            try:
                import unittest.mock as mock
                with mock.patch.object(rn, "run_real", _fake_run_real), \
                        mock.patch.object(rn, "recheck_port",
                                          lambda *a, **k: {"dead": False}), \
                        mock.patch.object(rn, "stall_fact",
                                          lambda *a, **k: None), \
                        mock.patch.object(rn, "cancel_requested",
                                          lambda: False):
                    rn.run_real_iterative(object(), "q1", provider="demo",
                                          ctx=True)
            finally:
                if old_env is None:
                    os.environ.pop(rn.PARK_QUEUE_ENV, None)
                else:
                    os.environ[rn.PARK_QUEUE_ENV] = old_env
        # 遗产真喂进去了（不是「只查不喂」）。
        self.assertIsNotNone(seen.get("park_legacy"),
                             "run_real_iterative 没把 park_legacy 喂给 run_real")
        self.assertEqual(seen["park_legacy"].get("from_sid"), "sPARKOLD")
        self.assertTrue(seen["park_legacy"].get("f_traj"))

    def test_11_park_reopen_legacy_gate(self):
        """接线面的准入：必备三键齐才给；不齐／无此题＝不给（不猜、不瞎喂）。"""
        old_env = os.environ.get(rn.PARK_QUEUE_ENV)
        with tempfile.TemporaryDirectory() as td:
            os.environ[rn.PARK_QUEUE_ENV] = str(Path(td) / "pq.ndjson")
            try:
                self.assertIsNone(rn.park_reopen_legacy("q-none"))
                rn.park_enqueue({"qid": "q-bad", "sid": "s1", "legacy": {}})
                self.assertIsNone(rn.park_reopen_legacy("q-bad"))
                rn.park_enqueue({"qid": "q-ok", "sid": "s2", "legacy": {
                    "from_sid": "s2", "f_traj": [], "best_ref": "artifact:x.json"}})
                got = rn.park_reopen_legacy("q-ok")
                self.assertIsNotNone(got)
                self.assertEqual(got["from_sid"], "s2")
            finally:
                if old_env is None:
                    os.environ.pop(rn.PARK_QUEUE_ENV, None)
                else:
                    os.environ[rn.PARK_QUEUE_ENV] = old_env

    def test_12_no_legacy_zero_drift(self):
        """无人喂的旧路径逐字节不变：不传遗产时 `run_real` 不带 park_legacy。

        零漂移＝参数面上根本没有这个键（旧调用方逐字节不变）。
        """
        seen: dict = {}

        def _fake_run_real(bank, qid, **kw):
            seen.update(kw)
            return {"verdict": "pass", "status": "completed", "reason": "ok",
                    "session_dir": "", "diff": "", "judged": {}}

        old_env = os.environ.get(rn.PARK_QUEUE_ENV)
        with tempfile.TemporaryDirectory() as td:
            os.environ[rn.PARK_QUEUE_ENV] = str(Path(td) / "pq.ndjson")
            try:
                import unittest.mock as mock
                with mock.patch.object(rn, "run_real", _fake_run_real), \
                        mock.patch.object(rn, "recheck_port",
                                          lambda *a, **k: {"dead": False}), \
                        mock.patch.object(rn, "stall_fact",
                                          lambda *a, **k: None), \
                        mock.patch.object(rn, "cancel_requested",
                                          lambda: False):
                    rn.run_real_iterative(object(), "q-none", provider="demo",
                                          ctx=True)
            finally:
                if old_env is None:
                    os.environ.pop(rn.PARK_QUEUE_ENV, None)
                else:
                    os.environ[rn.PARK_QUEUE_ENV] = old_env
        self.assertNotIn("park_legacy", seen)


class ParkLegacyReachability(unittest.TestCase):
    """② 可达性面：跨库不可达实测 ＋ 修后新会话可取回。"""

    def _engine(self, td: Path):
        agents, plan = _write_policy(td)
        repo = td / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "mod.py").write_text("def normalize(t):\n    return t.strip()\n",
                                     encoding="utf-8")
        return Engine(td / "run", agents_path=agents, plans_path=plan,
                      demo_src=repo)

    def _create(self, eng, **kw):
        wl = _whitelist(TASK, Path(eng.root).parent)
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            return eng.create(TASK, plan_id="p", arm="C", **kw)

    def test_20_cross_store_unreachable_is_real(self):
        """**实测**：跨库不可达属实——上局库的工件在新会话库里取不回。

        这是诊断报告标注「推断，未实测」的那一条：现在实测落锤。
        """
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            eng = self._engine(td)
            sid_old = self._create(eng, ctx=True)
            old_store = eng.session(sid_old).artifacts
            digest = old_store.put({"kind": "conv_best_snapshot", "diff": "PATCH",
                                    "f": ["t/a.py::t1"], "n_pass": 0, "n_fail": 1})
            # 新会话的库是**另一个**库（每会话一个 artifacts ＋ 一个 blobstore）。
            sid_new = self._create(eng, ctx=True)
            new_store = eng.session(sid_new).artifacts
            with self.assertRaises(Exception):
                new_store.get(digest)          # 跨库取不回（原始状态）

    def test_21_best_ref_reachable_in_new_session(self):
        """修后：上局 best_ref 在新会话**可取回**（内容寻址不变）。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            eng = self._engine(td)
            sid_old = self._create(eng, ctx=True)
            old_store = eng.session(sid_old).artifacts
            blob = {"kind": "conv_best_snapshot", "diff": "PATCH",
                    "f": ["t/a.py::t1"], "n_pass": 0, "n_fail": 1}
            digest = old_store.put(blob)
            legacy = {"from_sid": sid_old,
                      "f_traj": [{"face": "fail", "n": 1, "digest": "d",
                                  "f": ["t/a.py::t1"]}],
                      "window": 1, "best_ref": f"artifact:{digest}.json",
                      "best_n": 1, "conclusions": "上轮已定位"}
            sid_new = self._create(eng, ctx=True, park_legacy=legacy)
            new_store = eng.session(sid_new).artifacts
            # 真取回（新会话库里的那份，内容寻址不变 ⇒ digest 相同）。
            got = new_store.get(digest)
            self.assertEqual(got.get("diff"), "PATCH")
            # 账上如实：继承自哪一局＋携了什么工件，都落在开档读数里。
            st = fold(eng.session(sid_new))
            self.assertEqual(st.get("park_legacy", {}).get("from_sid"), sid_old)
            self.assertIn(digest, st.get("park_legacy", {}).get("carried_refs") or [])

    def test_22_missing_source_not_faked(self):
        """上局库读不出＝**不拷**（不塞占位、不冒充继承）。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            eng = self._engine(td)
            legacy = {"from_sid": "sNOPE",
                      "f_traj": [{"face": "fail", "n": 1, "digest": "d", "f": []}],
                      "window": 0, "best_ref": "artifact:0123456789abcdef.json",
                      "best_n": 0, "conclusions": ""}
            sid = self._create(eng, ctx=True, park_legacy=legacy)
            st = fold(eng.session(sid))
            self.assertEqual(st.get("park_legacy", {}).get("from_sid"), "sNOPE")
            self.assertEqual(st.get("park_legacy", {}).get("carried_refs"), None)


class ParkReopenRefreshOnRetry(unittest.TestCase):
    """③ 刷新面：**传输重试每轮现取**遗产（拿到刚失败那一局新入队的载荷）。

    r2 半成品的差行：`park_legacy` 在循环外只取一次 ⇒ 第二轮还抱着第一轮之前的
    旧载荷（继承的是过期遗产，不是刚失败那一局的）。本面证明第二轮喂的是
    **新** `from_sid`。
    """

    def test_30_retry_round_gets_fresh_legacy(self):
        """传输重试开第二轮时，`run_real` 收到的是**新**的 from_sid。

        真跑生产入口（桩只替 `run_real` 观察喂进去的参数）：第一轮喂旧载荷，
        第一轮失败后往待续队列**新入队**一枚新载荷（模拟刚失败那一局 park 入队），
        第二轮必须喂**新**载荷。
        """
        seen: list = []
        rounds = {"n": 0}

        def _fake_run_real(bank, qid, **kw):
            rounds["n"] += 1
            seen.append(kw.get("park_legacy"))
            if rounds["n"] == 1:
                # 第一轮失败后：刚失败那一局把**自己的**遗产新入队。
                rn.park_enqueue({"qid": "q1", "sid": "sNEW", "reason": "r",
                                 "legacy": {"from_sid": "sNEW",
                                            "f_traj": [{"face": "fail", "n": 1,
                                                        "digest": "d", "f": []}],
                                            "window": 1,
                                            "best_ref": "artifact:abc.json",
                                            "best_n": 1, "conclusions": "新一轮"}})
                # 传输死局（模型调用失败）⇒ 跑批层重开一局。
                return {"verdict": "fail", "status": "aborted",
                        "reason": "模型调用失败：传输死局", "session_dir": "",
                        "diff": "", "judged": {}}
            return {"verdict": "pass", "status": "completed", "reason": "ok",
                    "session_dir": "", "diff": "", "judged": {}}

        old_env = os.environ.get(rn.PARK_QUEUE_ENV)
        with tempfile.TemporaryDirectory() as td:
            os.environ[rn.PARK_QUEUE_ENV] = str(Path(td) / "pq.ndjson")
            rn.park_enqueue({"qid": "q1", "sid": "sOLD", "reason": "r",
                             "legacy": {"from_sid": "sOLD",
                                        "f_traj": [{"face": "fail", "n": 1,
                                                    "digest": "d", "f": []}],
                                        "window": 1,
                                        "best_ref": "artifact:abc.json",
                                        "best_n": 1, "conclusions": "旧轮"}})
            try:
                import unittest.mock as mock
                with mock.patch.object(rn, "run_real", _fake_run_real), \
                        mock.patch.object(rn, "recheck_port",
                                          lambda *a, **k: {"dead": False}), \
                        mock.patch.object(rn, "stall_fact",
                                          lambda *a, **k: None), \
                        mock.patch.object(rn, "cancel_requested",
                                          lambda: False):
                    rn.run_real_iterative(object(), "q1", provider="demo",
                                          ctx=True, transport_retry_max=2)
            finally:
                if old_env is None:
                    os.environ.pop(rn.PARK_QUEUE_ENV, None)
                else:
                    os.environ[rn.PARK_QUEUE_ENV] = old_env
        self.assertGreaterEqual(len(seen), 2,
                                "没重开第二局（传输死局没触发重试）——考卷前提不成立")
        self.assertEqual(seen[0].get("from_sid"), "sOLD")
        # **第二轮必须拿到新载荷**（不是循环外取一次的旧载荷）。
        self.assertEqual(seen[1].get("from_sid"), "sNEW",
                         "第二轮还在用旧遗产——park_legacy 没每轮刷新")


class ParkReopenFreezeSplitWiring(unittest.TestCase):
    """④ 接线面：第二个生产入口（冻笔拆批档 `run_real_freeze_split`）也喂遗产。"""

    def test_40_freeze_split_wires_park_legacy(self):
        """`run_real_freeze_split` 的 `_one` 真把 `park_legacy` 喂给 `run_real`。"""
        seen: dict = {}

        def _fake_run_real(bank, qid, **kw):
            seen.update(kw)
            return {"verdict": "pass", "status": "completed", "reason": "ok",
                    "session_dir": "", "diff": "", "judged": {}}

        old_env = os.environ.get(rn.PARK_QUEUE_ENV)
        old_root = os.environ.get(rn.ROOT_ENV)
        with tempfile.TemporaryDirectory() as td:
            os.environ[rn.PARK_QUEUE_ENV] = str(Path(td) / "pq.ndjson")
            os.environ[rn.ROOT_ENV] = str(Path(td) / "bench")
            rn.park_enqueue({"qid": "q2", "sid": "sFS", "reason": "r",
                             "legacy": {"from_sid": "sFS",
                                        "f_traj": [{"face": "fail", "n": 1,
                                                    "digest": "d", "f": []}],
                                        "window": 1,
                                        "best_ref": "artifact:abc.json",
                                        "best_n": 1, "conclusions": "拆批局遗产"}})
            try:
                import unittest.mock as mock

                class _Q:
                    judge = {"fail_to_pass": []}

                class _Bank:
                    def question(self, qid):
                        return _Q()

                with mock.patch.object(rn, "run_real", _fake_run_real), \
                        mock.patch.object(rn, "recheck_port",
                                          lambda *a, **k: {"dead": False}), \
                        mock.patch.object(rn, "stall_fact",
                                          lambda *a, **k: None), \
                        mock.patch.object(rn, "cancel_requested",
                                          lambda: False):
                    rn.run_real_freeze_split(_Bank(), "q2", provider="demo",
                                             ctx=True)
            finally:
                if old_env is None:
                    os.environ.pop(rn.PARK_QUEUE_ENV, None)
                else:
                    os.environ[rn.PARK_QUEUE_ENV] = old_env
                if old_root is None:
                    os.environ.pop(rn.ROOT_ENV, None)
                else:
                    os.environ[rn.ROOT_ENV] = old_root
        self.assertIsNotNone(seen.get("park_legacy"),
                             "run_real_freeze_split 没把 park_legacy 喂给 run_real")
        self.assertEqual(seen["park_legacy"].get("from_sid"), "sFS")


class CarryArtifactsHandleHygiene(unittest.TestCase):
    """⑤ 句柄面：`_carry_park_artifacts` 的工件库句柄成功/失败路径都 close（不泄漏）。

    判据**不看 close() 被调了几次**（`Artifacts.__del__` 也会调 close——GC 收尾
    冒充不了「函数内显式收口」）。改看**句柄的活状态**：显式 close() 后
    `Artifacts._blobs` 归 None（连接已收）；没收口则 `_blobs` 仍是活的
    BlobStore 实例。测试**强引用住**每个实例（不让 GC 提前收尾），当场查。
    """

    def _engine(self, td: Path):
        agents, plan = _write_policy(td)
        repo = td / "repo"
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "mod.py").write_text("def normalize(t):\n    return t.strip()\n",
                                     encoding="utf-8")
        return Engine(td / "run", agents_path=agents, plans_path=plan,
                      demo_src=repo)

    def _create(self, eng, **kw):
        wl = _whitelist(TASK, Path(eng.root).parent)
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {"SIH_WO_LEGACY_WHITELIST": str(wl)}):
            return eng.create(TASK, plan_id="p", arm="C", **kw)

    def _tracked(self):
        """把 `Artifacts` 换成记账版——**留住每个实例**（防 GC 冒充收口）。"""
        import unittest.mock as mock
        real = engine_mod.Artifacts
        made: list = []

        class _Tracked(real):
            def __init__(self, root, blob_root=None):
                super().__init__(root, blob_root)
                made.append(self)

        return mock.patch.object(engine_mod, "Artifacts", _Tracked), made

    def _live_handles(self, made: list) -> list:
        """还活着的句柄（`_blobs` 未收口）——每个都代表一个泄漏的 SQLite 连接。"""
        return [h for h in made if getattr(h, "_blobs", None) is not None]

    def test_50_success_path_closes_handles(self):
        """成功路径：源库与目标库两个句柄都 close（开了就关，不泄漏）。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            eng = self._engine(td)
            sid_old = self._create(eng, ctx=True)
            digest = eng.session(sid_old).artifacts.put(
                {"kind": "conv_best_snapshot", "diff": "PATCH",
                 "f": ["t/a.py::t1"], "n_pass": 0, "n_fail": 1})
            legacy = {"from_sid": sid_old,
                      "f_traj": [{"face": "fail", "n": 1, "digest": "d",
                                  "f": ["t/a.py::t1"]}],
                      "window": 1, "best_ref": f"artifact:{digest}.json",
                      "best_n": 1, "conclusions": "上轮已定位"}
            target = eng.sessions_dir / "sNEW"
            patcher, made = self._tracked()
            with patcher:
                carried = eng._carry_park_artifacts(target, dict(legacy))
            # 继承真成了（读数不为空）。
            self.assertEqual(carried, [digest])
            # 句柄：开了就关——**当场**查活状态（GC 没跑，收口只能来自函数内）。
            self.assertGreaterEqual(len(made), 2,
                                    "没开工件库句柄——拷贝没真走")
            self.assertEqual(self._live_handles(made), [],
                             f"工件库句柄泄漏：{len(self._live_handles(made))} 个还活着")

    def test_51_failure_path_closes_handles(self):
        """失败路径（源库读不出）：源库句柄照样 close（异常路径不漏）。"""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            eng = self._engine(td)
            # 源会话在、但工件不在 ⇒ `get` 抛错 ⇒ 失败路径。
            sid_old = self._create(eng, ctx=True)
            legacy = {"from_sid": sid_old,
                      "f_traj": [{"face": "fail", "n": 1, "digest": "d", "f": []}],
                      "window": 1, "best_ref": "artifact:0123456789abcdef.json",
                      "best_n": 1, "conclusions": ""}
            target = eng.sessions_dir / "sNEW"
            patcher, made = self._tracked()
            with patcher:
                carried = eng._carry_park_artifacts(target, dict(legacy))
            self.assertEqual(carried, [])
            self.assertGreaterEqual(len(made), 1, "源库句柄没开过——路径没走到")
            self.assertEqual(self._live_handles(made), [],
                             f"失败路径漏句柄：{len(self._live_handles(made))} 个还活着")


if __name__ == "__main__":
    unittest.main()
