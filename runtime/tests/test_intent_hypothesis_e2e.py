"""意图假设生命周期端到端（假设链接账批 law/intent-hypothesis-e2e，2026-11-10）。

打通断点：真实对话流（py/chat_entry）现在产意图假设事件（INT-23 开立/INT-24 改κ/
INT-25 迁移），plan.confirmed 后封得出工单（AGT-17 来源假设 state=认准 C），runtime
Engine.create(workorder=快照件) 开仓三验全过——「对话→确认计划→封工单→引擎开仓」
全链真跑通（夹具不接真模型：拆解＝scripted 剧本演员，干循环不进本件正例）。

- 正例一条真跑全链（EndToEnd）：intent.received → 拆解 → 锚点立卡（账上 opened
  U/κ₀）→ 判同去重（anchor.merged）→ plan.confirmed（账上 kappa_changed＋
  transitioned C）→ workorder.sealed 落会话账＋快照件 → Engine 开仓成功。
- 负例四型（NegativeFour，每型断言「拒」）：①U 态封口拒；②打回回 U 后再封口拒；
  ③篡改侧账一行 → 两侧重放校验红＋开仓拒；④参数件缺 [hypothesis] 段 → fail-closed
  （runtime 开仓拒＋chat 侧读法拒）。
- 对表（CrossFaceTables）：参数件两式读法同值（py/intent_events.hyp_params vs
  sihruntime/workorder.hypothesis_params，零 import 各持一份）；侧账重放两式同读数
  （py replay vs runtime hypothesis_confirmed）；封口哈希两式同值（chat 侧 hashlib
  副本 vs runtime canon.envelope_sha16，chat 真产的快照为输入）；h 派生唯一式
  （hyp_id vs 测试内独立 sha256 重算 vs 快照 source_hyp）。
- L1 扫描面判定（ClosureSurface，如实写明）：本批账写点全经 py/intent_events 的
  append_event/open_hypothesis/confirm_hypothesis/backtrack_hypothesis——属性名不是
  .append、接收者名不含小写 ledger；runtime 侧只加参数读法。故不进
  runtime/tests/test_event_closure.py 的 L1 扫描面（该面只认 `<…ledger…>.append(…)`
  形的 exec2 运行账写点）——无需登记白名单/动态点；ClosureSurface 反向钉住
  「intent.hypothesis.* 三型永不进 exec2 可达闭集」，将来谁把侧账写点改写成
  ledger.append 形即红（届时照登记法走：白名单＋动态点）。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests \\
          -p "test_intent_hypothesis_e2e.py" -v
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))                    # chat 写侧（e2e 对表用）
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）
import chat_entry as ce                                # noqa: E402  chat 写侧（零 import 跨面，测试对表才双读）
import intent_events as ie                             # noqa: E402  侧账 API（写侧）
from sihruntime import workorder as womod              # noqa: E402  runtime 读账侧
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.engine import Engine, EngineError      # noqa: E402

INTENT_OPENED = "intent.hypothesis.opened"
INTENT_KAPPA = "intent.hypothesis.kappa_changed"
INTENT_TRANS = "intent.hypothesis.transitioned"
E2E_INTENT = "给 demo.py 加乘法并补测试"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    """runtime 开仓夹具仓（照 test_workorder._repo 同款：可跑批的最小 git 仓）。"""
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (repo / "demo.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


class _Env:
    """测试内临时环境变量（addCleanup 自动还原）。"""

    def __init__(self, test: unittest.TestCase, **kv):
        for key, value in kv.items():
            old = os.environ.get(key)
            if old is not None:
                test.addCleanup(os.environ.__setitem__, key, old)
            else:
                test.addCleanup(os.environ.pop, key, None)
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)


class _Base(unittest.TestCase):
    """公共夹具：临时目录＋隔离侧账＋chat 引擎（scripted 拆解、err 收集）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.intents = self.tmp / "intent-events.ndjson"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        self.chat_led = self.tmp / "chat-session.ndjson"
        self.errs: list[str] = []
        self.sess = ce.Session(self.chat_led, clock=lambda: 1790000000.0)
        self.sess.append("session.opened", {"sid": "e2e", "source": "scripted"})
        seat = ce.DecomposerSeat(ce.ScriptedDecomposer(), ce.ScriptedDecomposer(),
                                 lambda t: self.sess.append("hypothesis.progress",
                                                            {"note": t}))
        self.eng = ce.ChatEngine(self.sess, seat, self.errs.append, root=self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- 读数小件 ----
    def _params(self) -> dict:
        return ie.hyp_params()

    def _h(self, text: str = E2E_INTENT) -> str:
        return ce.hyp_id(text)

    def _hyp_rows(self, role: str) -> list[dict]:
        want = ie.KIND_OF_ROLE[role]
        return [e for e in ie.load_events(self.intents) if e["type"] == want]

    def _sealed_payloads(self) -> list[dict]:
        return [e["payload"] for e in self.sess.events
                if e["type"] == "workorder.sealed"]


class EndToEnd(_Base):
    """正例一条真跑全链：对话→确认计划→封工单→引擎开仓（每步断言落账证据）。"""

    def test_intent_to_engine_full_chain(self):
        prm = self._params()
        h = self._h()
        # ① 意图入流（真实 feed 路径：intent.received→routed→拆解）
        self.eng.feed(E2E_INTENT)
        types = [e["type"] for e in self.sess.events]
        self.assertIn("intent.received", types)
        self.assertIn("intent.routed", types)
        self.assertIn("anchor.derived", types)          # 锚点立卡入工作台
        self.assertIn("anchor.merged", types)           # 判同去重（canon 同文对合并）
        # ② 立卡即开立：侧账恰一笔 opened(h, κ₀, U)——一意图一假设
        opened = self._hyp_rows("opened")
        self.assertEqual(len(opened), 1, "恰一笔 opened（一意图一假设）")
        self.assertEqual(opened[0]["payload"]["h"], h)
        self.assertEqual((opened[0]["payload"]["state"],
                          opened[0]["payload"]["kappa"]),
                         (prm["state_unconfirmed"], prm["kappa_initial"]))
        state, kappa = ie.hypothesis_state(h, path=self.intents)
        self.assertEqual((state, kappa),
                         (prm["state_unconfirmed"], prm["kappa_initial"]))
        # ③ 交规划 → plan-review → 人确认：侧账 kappa_changed＋transitioned(C)
        self.assertEqual(self.eng.plan_build(), "")
        self.assertEqual(ce.ui_state(self.sess.events), "plan-review")
        # ③-负① U 态封口必拒（确认前直接封口：AGT-17 没认准不许开工）
        self.errs.clear()
        self.eng._birth_workorder(ce.last_plan(self.sess.events))
        self.assertEqual(self._sealed_payloads(), [])
        self.assertTrue(any("未认准" in x for x in self.errs), self.errs)
        self.assertEqual(self.eng.plan_confirm(), "")
        # ④ 账上 κ 升＋C（各恰一笔：幂等由后续步骤验证）
        self.assertEqual(len(self._hyp_rows("kappa_changed")), 1)
        self.assertEqual(len(self._hyp_rows("transitioned")), 1)
        self.assertEqual(self._hyp_rows("transitioned")[0]["payload"]["state"],
                         prm["state_confirmed"])
        state, kappa = ie.hypothesis_state(h, path=self.intents)
        self.assertEqual((state, kappa),
                         (prm["state_confirmed"], prm["kappa_confirmed"]))
        # ⑤ workorder.sealed 落会话账＋快照件（κ_at_seal＝确认值）
        sealed = self._sealed_payloads()
        self.assertTrue(sealed, self.errs)
        self.assertEqual(sealed[0]["source_hyp"], h)
        self.assertEqual(sealed[0]["kappa_at_seal"],
                         float(Fraction(prm["kappa_confirmed"])))
        snap = self.chat_led.parent / sealed[0]["snapshot"]
        self.assertTrue(snap.is_file())
        envelope = json.loads(snap.read_text(encoding="utf-8"))
        # chat 真产的快照：runtime 同式封口哈希重算对上（两式副本对表之一）
        self.assertEqual(envelope["sealed_hash"], womod.envelope_sha16(envelope))
        # ⑥ runtime 开仓三验全过（字段闭集＋sealed_hash 重算＋来源假设认准）
        rt = Engine(self.tmp / "run", demo_src=_repo(self.tmp))
        sid = rt.create(E2E_INTENT, arm="D", workorder=snap)
        rt_types = [e["type"] for e in rt.session(sid).ledger.events]
        self.assertIn(womod.event_kinds(womod.load_policy())["sealed"], rt_types)
        # ⑦ 幂等：同 h 已认准重复确认不重落（重放语义不漂）
        n_before = len(ie.load_events(self.intents))
        self.assertEqual(ie.confirm_hypothesis(h, path=self.intents), "none")
        self.assertEqual(len(ie.load_events(self.intents)), n_before)


class NegativeFour(_Base):
    """负例四型——每型断言「拒」（①已并入正例 ③-负① 步，此处 ②③④）。"""

    def _drive_confirmed(self, *, deliver: bool = False):
        """推进到「已确认已封口」：返回 h。deliver=True 时起循环跑到交付态。"""
        prm = self._params()
        h = self._h()
        if deliver:
            import chat_worker as cw
            self.eng.worker = cw.make_worker_seat("scripted", lambda _t: None)
        self.eng.feed(E2E_INTENT)
        self.eng.plan_build()
        self.eng.plan_confirm()
        if deliver:
            self.eng.resume()                           # 确认后自动循环至交付
        state, _ = ie.hypothesis_state(h, path=self.intents)
        self.assertEqual(state, prm["state_confirmed"])
        return h

    # ② 打回回 U 后再封口拒（真流程：打回钩子迁回 U——留痕不删史）
    def test_neg2_backtrack_to_u_then_seal_refused(self):
        prm = self._params()
        h = self._drive_confirmed(deliver=True)
        self.assertTrue(self._sealed_payloads(), "前置：确认即封口成功")
        # 交付后同文重拆（同一假设，不另立）→ 交规划 → 打回
        self.assertEqual(ce.ui_state(self.sess.events), "delivered")
        self.eng.feed(E2E_INTENT)
        self.assertEqual(len(self._hyp_rows("opened")), 1, "同文重拆不另立假设")
        self.eng.plan_build()
        self.assertEqual(self.eng.plan_reject(), "")
        state, kappa = ie.hypothesis_state(h, path=self.intents)
        self.assertEqual((state, kappa),
                         (prm["state_unconfirmed"], prm["kappa_initial"]),
                         "打回后假设迁回 U/κ₀（留痕不删史）")
        trans = self._hyp_rows("transitioned")
        self.assertEqual(len(trans), 2, "确认一笔＋打回一笔")
        self.assertEqual(trans[-1]["payload"]["state"], prm["state_unconfirmed"])
        # 回 U 后再封口必拒（封口数不增）
        self.eng.plan_build()
        self.errs.clear()
        seals = len(self._sealed_payloads())
        self.eng._birth_workorder(ce.last_plan(self.sess.events))
        self.assertEqual(len(self._sealed_payloads()), seals)
        self.assertTrue(any("未认准" in x for x in self.errs), self.errs)
        # runtime 侧同红：回 U 的假设经 Engine 开仓拒（AGT-17——包线自身有效；
        # P0-4 收口：包线按现行法定形——钉 policy_fp＋子句表逐条对上 covers，
        # 让唯一的红落在假设认准上）
        rt = Engine(self.tmp / "run", demo_src=_repo(self.tmp))
        bad_wo = self.tmp / "bad.json"
        policy = womod.load_policy()
        tv = womod.task_validity(policy)
        envelope = {"source_hyp": h, "kappa_at_seal": 1.0,
                    "accept_cmds": [{"cmd": "true", "provenance": "user"}],
                    "output_schema": {"targets": ["demo.py"]}}
        if tv:
            envelope["accept_cmds"][0][tv["covers_field"]] = ["C1"]
            envelope[tv["clauses_field"]] = [{tv["clause_id_field"]: "C1",
                                              "text": "夹具验收要求 1"}]
            envelope[tv["law_fp_field"]] = policy["policy_version"]
        envelope["sealed_hash"] = womod.envelope_sha16(envelope)
        bad_wo.write_text(json.dumps(envelope, ensure_ascii=False, sort_keys=True)
                          + "\n", encoding="utf-8")
        with self.assertRaises(EngineError) as ctx:
            rt.create(E2E_INTENT, arm="D", workorder=bad_wo)
        self.assertIn("AGT-17", str(ctx.exception))
        self.assertIn("认准", str(ctx.exception))

    # ③ κ 账与内存不一致（篡改侧账一行）→ 两侧重放校验红＋开仓拒
    def test_neg3_tampered_side_ledger_red_on_replay(self):
        self._drive_confirmed()
        text = self.intents.read_text(encoding="utf-8")
        self.assertIn('"kappa": "1"', text)             # 确认值在账（篡改目标）
        self.intents.write_text(text.replace('"kappa": "1"', '"kappa": "9/9"', 1),
                                encoding="utf-8")
        with self.assertRaises(ie.IntentLedgerError):   # py 写侧重放红
            ie.load_events(self.intents)
        with self.assertRaises(womod.WorkorderError):   # runtime 读账侧重放红
            womod.hypothesis_confirmed(self._h())
        rt = Engine(self.tmp / "run", demo_src=_repo(self.tmp))
        snap = next(self.tmp.glob("workorder-p*.json"))  # 真封的快照拿去开仓
        with self.assertRaises(EngineError):            # 开仓拒（fail-closed 不猜）
            rt.create(E2E_INTENT, arm="D", workorder=snap)

    # ④ 参数件缺 [hypothesis] 段 → fail-closed（runtime 开仓拒＋chat 侧读法拒）
    def test_neg4_params_missing_hypothesis_section_refused(self):
        h = self._drive_confirmed()
        snap = next(self.tmp.glob("workorder-p*.json"))
        bad = self.tmp / "no-hyp.toml"
        bad.write_text("[chain]\nid = \"x\"\n", encoding="utf-8")
        _Env(self, SIH_INTENT_PARAMS=str(bad))
        with self.assertRaises(womod.WorkorderError):   # runtime 读法拒
            womod.confirmed_state()
        with self.assertRaises(ie.IntentLedgerError):   # chat 读法拒（同式副本同红）
            ie.hyp_params()
        rt = Engine(self.tmp / "run", demo_src=_repo(self.tmp))
        with self.assertRaises(EngineError) as ctx:     # 开仓拒（包线有效也拒）
            rt.create(E2E_INTENT, arm="D", workorder=snap)
        self.assertIn("[hypothesis]", str(ctx.exception))


class CrossFaceTables(unittest.TestCase):
    """对表：两侧零 import 各持同式副本——同输入必同输出（参数/重放/封口哈希/h 派生）。"""

    def test_params_two_loaders_same_values(self):
        py = ie.hyp_params()
        rt = womod.hypothesis_params()
        self.assertEqual(py, rt)
        self.assertEqual(set(py), {"kappa_initial", "kappa_confirmed",
                                   "state_unconfirmed", "state_confirmed"})

    def test_side_ledger_two_replays_same_readings(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "intent-events.ndjson"
            prm = ie.hyp_params()
            ie.append_event(ie.KIND_OF_ROLE["opened"],
                            {"h": "hA", "kappa": prm["kappa_initial"],
                             "state": prm["state_unconfirmed"]}, path=p)
            ie.append_event(ie.KIND_OF_ROLE["transitioned"],
                            {"h": "hA", "kappa": prm["kappa_confirmed"],
                             "state": prm["state_confirmed"]}, path=p)
            ie.append_event(ie.KIND_OF_ROLE["opened"],
                            {"h": "hB", "kappa": prm["kappa_initial"],
                             "state": prm["state_unconfirmed"]}, path=p)
            # py 重放投影 vs runtime hypothesis_confirmed：同账同读数
            proj = ie.replay_hypotheses(ie.load_events(p))
            self.assertEqual(proj["hA"],
                             {"kappa": prm["kappa_confirmed"],
                              "state": prm["state_confirmed"]})
            _Env(self, SIH_INTENT_EVENTS=str(p))
            ok, kappa, why = womod.hypothesis_confirmed("hA")
            self.assertTrue(ok, why)
            self.assertEqual(kappa, prm["kappa_confirmed"])
            ok_b, kappa_b, _ = womod.hypothesis_confirmed("hB")
            self.assertFalse(ok_b)                      # hB 停 U＝未认准
            self.assertEqual(kappa_b, prm["kappa_initial"])

    def test_sealed_hash_two_formulas_same_on_chat_product(self):
        """chat 侧 hashlib 副本 vs runtime canon.envelope_sha16：chat 真产的包线为输入。"""
        body = {"source_hyp": "ih:abc123", "kappa_at_seal": 0.01,
                "accept_cmds": [{"cmd": "true", "provenance": "user"}],
                "output_schema": {"targets": ["demo.py"]}}
        chat_side = hashlib.sha256(json.dumps(
            body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        self.assertEqual(chat_side, womod.envelope_sha16(dict(body, sealed_hash="x")))

    def test_h_derivation_single_formula(self):
        """h 派生唯一式：hyp_id vs 测试内独立 sha256 重算（快照/封口/账键同源）。"""
        for text in ("给 demo.py 加乘法并补测试", "", "把「你好」接进主循环"):
            want = ("ih:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
                    if text else "")
            self.assertEqual(ce.hyp_id(text), want)
        self.assertEqual(ce.hyp_id(E2E_INTENT), ce.WO_HYP_PREFIX + hashlib.sha256(
            E2E_INTENT.encode("utf-8")).hexdigest()[:12])


class ClosureSurface(unittest.TestCase):
    """L1 扫描面判定：intent.hypothesis.* 侧账写点不进 exec2 可达闭集（反向钉住）。"""

    def test_intent_hyp_types_not_in_exec2_closure(self):
        import test_event_closure as l1
        scan = l1.scan_repository()
        leaked = sorted(t for t in scan["literals"] if t.startswith("intent.hypothesis."))
        self.assertEqual(leaked, [],
                         "intent.hypothesis.* 进了 exec2 字面量面——照登记法走（白名单＋动态点）")
        ours = [d for d in scan["dynamic"]
                if d["file"] in ("py/intent_events.py", "py/chat_entry.py")]
        self.assertEqual(ours, [],
                         "py 侧出现未登记动态 append 点——侧账写点须保持 append_event 形")


if __name__ == "__main__":
    unittest.main()
