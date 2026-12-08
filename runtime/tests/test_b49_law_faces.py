"""断链转绿考题（批㊾ 第三件）——「代码已做、考题断链」法条的补考题面。

执法登记册里 40 条 broken 中，21 条是「执法点在盘、门表无考题面」（评估席口径见
experiments/rigs/out-distill-plan.md §2.1）。本件给其中 7 条补考题面（离线端点面：
mock/夹具，零外部依赖、不碰考场机、不碰 docker），每条红蓝两臂：

  AGT-04 上下文钉版   —— turn(a,t) → declared(ctx_version(a,t))：每轮看的东西都有版本号。
  AGT-13 上下文只记引用 —— ctx_recorded(a,t) → resolvable(ref(ctx(a,t)))：引用指得到原文。
  AGT-15 执行面自述   —— 每次动手在账上自报「当时那张铭牌」，事后不许拿今天的码反推。
  AGT-11 提交绑树     —— committed(c) → tree(c) = signed_tree(c)：签的树必须是签的那一版。
  ANC-08 证据分型闭集 —— 证据种类只有 proof/check/trace/stat 四值。
  ANC-09 证据件必带种类 —— 每份证据都标了种类，且在四值闭集里。
  ANC-10 不可信通道收口 —— 出口必为候选对象＋证据草案，碰不到执行面。

跑法：`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p test_b49_law_faces.py`
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

import chat_proposer  # noqa: E402
from sihruntime import context as ctxmod  # noqa: E402
# 待开口：sihruntime 的函数级读面（Engine／Session／Ledger／Gateway／Artifacts／
# devices／providers／context／workorder 等）无命令口——CLI 注册表只有「runtime」
# 行（runtime/bin/sih，总台转发面），没有按设备分列的子命令；待设备开口
# 「可传仓根与账路的分设备命令口」。
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.devices import PLATES, DeviceError, git_commit, snapshot_tree  # noqa: E402
from sihruntime.engine import Engine, Session  # noqa: E402
from sihruntime.gateway import Gateway  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _make_repo(tmp: Path) -> Path:
    """小仓（给上下文装配用）：一个含回归的 calc.py。"""
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


def _rewrite_ledger(session, mutate) -> None:
    """按原序重放账本并落回盘（改写单条事件，哈希链自动重算）。"""
    path = session.dir / "ledger.ndjson"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
              if line.strip()]
    tmp = session.dir / "ledger.rewrite"
    tmp.unlink(missing_ok=True)
    led = Ledger(tmp)
    for ev in events:
        new = mutate(ev)
        if new is None:
            continue
        led.append(new["type"], new["payload"])
    tmp.replace(path)


# ---------------------------------------------------------------------------
# AGT-04／AGT-13：上下文钉版与只记引用（执法点＝context.py 的 verify_session）
# ---------------------------------------------------------------------------
class CtxVersionAndRefTest(unittest.TestCase):
    """AGT-04（版本号声明）＋AGT-13（引用指得到原文）：蓝臂绿、两型红臂红。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.eng = Engine(self.tmp / "run", demo_src=_make_repo(self.tmp))
        sid = self.eng.create("修复 add 函数", arm="C", ctx=True)
        self.sess = self.eng.session(sid)
        self.budgets = {name: int(a["budget"]["tokens"])
                        for name, a in self.eng.agents.items()}

    def _problems(self):
        sess = self.eng.session(self.sess.dir.name)   # 重读盘上账本
        return ctxmod.verify_session(sess, self.budgets)

    def _assembled_payloads(self):
        return [ev["payload"] for ev in self.sess.ledger.events
                if ev["type"] == "context.assembled"]

    # 蓝臂：合规会话过闸，且装配事件带版本号（AGT-04 的声明面）
    def test_ctx_session_green_and_version_declared(self):
        self.assertEqual(self._problems(), [], "合规会话必须过闸")
        payloads = self._assembled_payloads()
        self.assertTrue(payloads, "夹具会话里没有 context.assembled")
        for p in payloads:
            self.assertTrue(str(p.get("ctx_version") or "").strip(),
                            "AGT-04：装配事件必须声明 ctx_version")

    # 红臂一：ctx_ref 指空（引用指不到原文）→ 闸必红
    def test_dangling_ctx_ref_red(self):
        def mutate(ev):
            if ev["type"] == "context.assembled":
                ev = copy.deepcopy(ev)
                ev["payload"]["ctx_ref"] = "sha256:no-such-blob-0000"
            return ev
        _rewrite_ledger(self.sess, mutate)
        problems = self._problems()
        self.assertTrue(problems, "ctx_ref 指空而闸不红＝没牙")
        self.assertTrue(any("ctx_ref 取不到正文" in p or "AGT-13" in p for p in problems),
                        problems)

    # 红臂二：账上版本号与物件里的版本号不符 → 闸必红
    def test_ctx_version_mismatch_red(self):
        def mutate(ev):
            if ev["type"] == "context.assembled":
                ev = copy.deepcopy(ev)
                ev["payload"]["ctx_version"] = "tampered-version"
            return ev
        _rewrite_ledger(self.sess, mutate)
        problems = self._problems()
        self.assertTrue(problems, "版本号对不上而闸不红＝没牙")
        self.assertTrue(any("ctx_version" in p for p in problems), problems)


# ---------------------------------------------------------------------------
# AGT-15：执行面自述（执法点＝gateway.py 的 Gateway.invoke）
# ---------------------------------------------------------------------------
class GatewaySelfReportTest(unittest.TestCase):
    """AGT-15：账上自报「当时那张铭牌」，事后不许拿今天的码反推。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.work = self.tmp / "work"
        self.work.mkdir()
        (self.work / "a.txt").write_text("hello\n", encoding="utf-8")
        self.ledger = Ledger(self.tmp / "ledger.ndjson")
        self.ledger.append("session.opened", {"task": "自述夹具", "plan": "recreate_loop",
                                               "arm": "D", "ctx_schema": "none"})
        self.artifacts = Artifacts(self.tmp / "artifacts")
        self.agents = {"builder": {"id": "builder", "tools": ["read_file"],
                                   "budget": {"calls": 20, "tokens": 100000}}}
        self.plate_backup = copy.deepcopy(PLATES["read_file"])

    def tearDown(self):
        PLATES["read_file"].clear()
        PLATES["read_file"].update(self.plate_backup)

    def _gateway(self) -> Gateway:
        return Gateway(self.ledger, self.artifacts, self.agents, self.work,
                       require_approval=True, session_ctx={"session_dir": str(self.tmp)})

    def _invoked(self) -> dict:
        events = [ev for ev in self.ledger.events if ev["type"] == "tool.invoked"]
        self.assertTrue(events, "账上无 tool.invoked＝设备没动手")
        return events[-1]["payload"]

    # 蓝臂：调用当时自报的三格＝铭牌册当时的三格
    def test_self_report_matches_plate_at_call_time(self):
        gw = self._gateway()
        gw.invoke("builder", "read_file", {"path": "a.txt"}, step="build")
        payload = self._invoked()
        plate = PLATES["read_file"]
        self.assertEqual(bool(payload.get("effect")), bool(plate["effect"]))
        self.assertEqual(str(payload.get("risk")), str(plate["risk"]))
        self.assertTrue(str(payload.get("plate_sha16") or "").strip(),
                        "AGT-15：自述必须带铭牌指纹")
        self.assertEqual(len(str(payload["plate_sha16"])), 16)

    # 红臂：事后改了铭牌册，账面自述不许跟着变（事后不许反推）
    def test_self_report_not_recomputed_afterwards(self):
        gw = self._gateway()
        gw.invoke("builder", "read_file", {"path": "a.txt"}, step="build")
        recorded = self._invoked()
        PLATES["read_file"]["effect"] = not bool(PLATES["read_file"]["effect"])
        PLATES["read_file"]["risk"] = "packet"
        again = self._invoked()
        self.assertEqual(again.get("effect"), recorded.get("effect"),
                         "自述被事后反推了＝破 AGT-15")
        self.assertEqual(again.get("risk"), recorded.get("risk"),
                         "自述被事后反推了＝破 AGT-15")
        self.assertEqual(again.get("plate_sha16"), recorded.get("plate_sha16"),
                         "铭牌指纹被事后反推了＝破 AGT-15")


# ---------------------------------------------------------------------------
# AGT-11：提交绑树（执法点＝devices.py 的 git_commit）
# ---------------------------------------------------------------------------
class CommitTreeBindingTest(unittest.TestCase):
    """AGT-11：签的树必须正是签的那一版（树哈希对不上＝当场拒）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        _git(self.repo, "config", "user.name", "fixture")
        _git(self.repo, "config", "user.email", "fixture@localhost")
        (self.repo / "a.txt").write_text("v1\n", encoding="utf-8")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "初始")

    def test_stale_tree_rejected_and_fresh_tree_accepted(self):
        signed_tree = snapshot_tree(self.repo)
        (self.repo / "a.txt").write_text("v2\n", encoding="utf-8")
        fresh_tree = snapshot_tree(self.repo)
        self.assertNotEqual(signed_tree, fresh_tree, "改文件后树哈希必须变")
        with self.assertRaises(DeviceError) as caught:
            git_commit(self.repo, "批的是上一版", signed_tree)
        self.assertIn("树哈希对不上", str(caught.exception))
        out = git_commit(self.repo, "签的那一版", fresh_tree)
        self.assertEqual(out["tree"], fresh_tree)
        self.assertEqual(_git(self.repo, "rev-parse", "HEAD"), out["commit"])


# ---------------------------------------------------------------------------
# ANC-08／ANC-09／ANC-10：证据分型闭集与不可信通道出口（执法点＝chat_proposer.py）
# ---------------------------------------------------------------------------
class AnchorEvidenceClosedSetTest(unittest.TestCase):
    """ANC-08 四值闭集／ANC-09 证据件必带种类／ANC-10 不可信通道收口。"""

    @staticmethod
    def _raw(**overrides) -> str:
        cand = {"proposal": "把 add 改成加法", "target": "calc.py:add",
                "evidence_kind": "trace", "evidence_note": "读码所见"}
        cand.update(overrides)
        return json.dumps({"candidates": [cand]}, ensure_ascii=False)

    # 蓝臂：合规候选收得下（ANC-08＋ANC-09）
    def test_valid_candidate_accepted(self):
        out = chat_proposer.LlmProposer._parse(self._raw())
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["evidence_kind"], "trace")

    # 红臂：证据种类越闭集 → 整次响应作废（ANC-08）
    def test_evidence_kind_out_of_closed_set_red(self):
        with self.assertRaises(chat_proposer.ProposerAbsent) as caught:
            chat_proposer.LlmProposer._parse(self._raw(evidence_kind="bogus"))
        self.assertEqual(str(caught.exception), "响应不合形")

    # 红臂：证据件没带种类 → 整次响应作废（ANC-09）
    def test_evidence_without_kind_red(self):
        with self.assertRaises(chat_proposer.ProposerAbsent):
            chat_proposer.LlmProposer._parse(self._raw(evidence_kind=""))

    # 蓝臂＋红臂：不可信通道出口只有候选对象＋证据草案，自报 proof/check 必降档
    def test_untrusted_channel_output_is_draft_only(self):
        card = chat_proposer.LlmProposer._card(
            {"proposal": "把 add 改成加法", "target": "calc.py:add",
             "evidence_kind": "proof", "evidence_note": "我保证"})
        self.assertTrue(set(card) <= {"proposal", "contract", "evidence", "llm"},
                        f"出口形带了执行面：{sorted(card)}")
        self.assertEqual(card["evidence"]["kind"], "trace",
                         "自报 proof 必须降档 trace（软证）")
        self.assertEqual(card["evidence"]["verdict"], "unknown")
        trace_card = chat_proposer.LlmProposer._card(
            {"proposal": "把 add 改成加法", "target": "calc.py:add",
             "evidence_kind": "trace", "evidence_note": "读码所见"})
        self.assertEqual(trace_card["evidence"]["kind"], "trace")


if __name__ == "__main__":
    unittest.main()
