"""live3 包线执法批（2026-11-13 现场裁定，attempt3 证据只读参考）：交卷口机械闸＋配套注入。

现场（live3 attempt3 会话 s6d401cf781）：货好、测试绿、交卷格式对，但交付落点漂到
toolkit/ 下（工单 output_schema.targets 钉 utils.py／test_utils.py），present 畅通无阻、
验收双 fail——写错落点而不报。用户裁定（金标口径）：在交卷口装机械闸，不容写错落点
而不报。

三件（判据住已立机关，代码只求值）：
一 对账闸（承重）：工单会话（开档带 workorder 指纹）在 present 与 task_done 两处
   收口点执法——output_schema.targets 逐件必须出现在交付物 files 清单里；缺即拒
   （present＝DeviceError→tool.rejected（AGT-03 形状）；task_done＝final.rejected
   （MOD-06 面，missing 逐个点名 target:<path>:missing）），拒因逐个点名缺的路径
   （模型读拒因自纠的行为已被三代实证）。判据原料随封口冻结——从账上 sealed 事件
   读（事件名从 workorder-policy.toml 现读，与 fold 同源），不从提示面 parse；
   targets 空表＝空判（旧工单不误伤）；无工单会话行为逐字节不变；开档带指纹但
   封口认不出／政策件读不了＝拒（fail-closed，不静默放行）。
二 包线注入（配套告知）：交付能力面（工牌带 present＋task_done）的输入从开仓起
   每轮带【工单包线】——目标路径逐行＋验收命令逐条原文＋一句「交付物必须落位
   以下路径，否则交卷会被拒」；判据同一份封口冻结（与闸同锚）。无工单／targets
   空／本步无交付能力→不注入。
三 提醒同锚（顺修）：产物截止提醒的「产物齐」判据统一从工单 targets 现算（催交
   提醒上批已接 targets，本批共用同一读法 `_wo_target_rows`）；无 targets 回落
   批 51 任务类别清单（原行为不动）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import workorder as womod  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.devices import DeviceError, present, task_done  # noqa: E402
from sihruntime.engine import Engine, fold  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

INTENT_OPENED = "intent.hypothesis.opened"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=Path(cwd), capture_output=True,
                          text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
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


def _envelope(targets: list[str], cmds: list[dict] | None = None) -> dict:
    """照政策件造合法封口形包线（P0-4 收口：钉现行法版＋子句表逐条对上 covers；
    sealed_hash＝除哈希自身外 canonical JSON 全文哈希）。"""
    policy = womod.load_policy()
    tv = womod.task_validity(policy)
    rows = [dict(r) for r in (cmds if cmds is not None
                              else [{"cmd": "true", "provenance": "user"}])]
    if tv:
        for i, row in enumerate(rows, 1):
            row.setdefault(tv["covers_field"], [f"C{i}"])
    env = {
        "source_hyp": "h1",
        "kappa_at_seal": 1.0,
        "accept_cmds": rows,
        "output_schema": {"targets": targets},
    }
    if tv and rows:
        env[tv["clauses_field"]] = [
            {tv["clause_id_field"]: f"C{i}", "text": f"夹具验收要求 {i}"}
            for i in range(1, len(rows) + 1)]
    if tv:
        env["policy_fp"] = policy["policy_version"]
    env["sealed_hash"] = womod.envelope_sha16(env)
    return env


def _seed_intents(path: Path) -> None:
    """造意图事件账：假设 h1 认准（state=C）——工单开工的前置。"""
    rows = [
        (INTENT_OPENED, {"h": "h1", "kappa": "1/2", "state": "U"}),
        (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1/2", "state": "C"}),
    ]
    prev = "0" * 16
    lines: list[str] = []
    for type_, payload in rows:
        body = canonical_json(payload)
        digest = hashlib.sha256((prev + "|" + type_ + "|" + body)
                                .encode("utf-8")).hexdigest()[:16]
        lines.append(canonical_json({"type": type_, "payload": payload,
                                     "t": len(lines), "prev": prev,
                                     "hash": digest}))
        prev = digest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class _TmpCase(unittest.TestCase):
    """件一设备面夹具：git 仓＋按用例现造的账本（带／不带工单）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _ledger(self, env: dict | None, *, name: str = "ledger.ndjson",
                with_seal: bool = True) -> Ledger:
        """带工单指纹的账本：session.opened 带 workorder 指纹＋账上封口事件。

        事件名用字面量（L1 闭集扫描器盯动态 append 点；批 44／live3 夹具同款做法）
        ——名字本体与 core/law/workorder-policy.toml [events] 一致。env=None＝无
        工单会话；with_seal=False＝抽掉封口事件（fail-closed 负例用）。
        """
        ledger = Ledger(self.tmp / name)
        payload = {
            "task": "包线闸夹具", "plan": "recreate_loop", "source": str(self.repo),
            "base_commit": _git(self.repo, "rev-parse", "HEAD"),
            "branch": "sih/test", "arm": "D", "ctx_schema": "none",
        }
        if env is not None:
            payload["workorder"] = env["sealed_hash"]
        ledger.append("session.opened", payload)
        if env is not None and with_seal:
            sealed = dict(env)
            sealed["snapshot_ref"] = "artifact:0.json"   # 引擎入账同款（闸面不消费）
            ledger.append("workorder.sealed", sealed)
        return ledger

    def _present_fixture(self, ledger: Ledger, files: list[str]) -> None:
        """账面摆一次成功的 present（批 51 夹具同款：闸在 present 执法后，
        task_done 场景的「交付清单只有错落点」状态只能靠摆账构造）。"""
        rows = []
        for rel in files:
            text = (self.repo / rel).read_text(encoding="utf-8")
            rows.append({"path": rel, "kind": "created", "sha": sha16(text)})
        ledger.append("evidence.presented",
                      {"files": rows, "note": "夹具", "proof": "git-verified"})

    def _write(self, rel: str, text: str = "v1\n") -> None:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------------------
# 件一（承重）：present 收口点的对账闸——负例①②④⑤＋fail-closed
# ---------------------------------------------------------------------------

class PresentEnvelopeGate(_TmpCase):

    def test_crossed_landing_rejected_and_named(self):
        """负例①（live3 现场形状）：工单钉 utils.py，交付落 toolkit/ 下——present
        拒且拒因逐个点名缺的 utils.py；账上不落 evidence.presented。"""
        ledger = self._ledger(_envelope(["utils.py"]))
        self._write("toolkit/utils.py", "def two():\n    return 2\n")
        with self.assertRaises(DeviceError) as ctx:
            present(self.repo, [{"path": "toolkit/utils.py"}], ledger=ledger)
        text = str(ctx.exception)
        self.assertIn("utils.py", text)
        self.assertIn("工单", text)
        self.assertFalse(any(ev["type"] == "evidence.presented"
                             for ev in ledger.events))

    def test_self_correction_then_present_passes(self):
        """负例②（自纠）：拒后模型把文件挪到工单路径、重新 present→过。"""
        ledger = self._ledger(_envelope(["utils.py"]))
        self._write("toolkit/utils.py")
        with self.assertRaises(DeviceError):
            present(self.repo, [{"path": "toolkit/utils.py"}], ledger=ledger)
        # 自纠：删错落点、写对路径（git 对账面保持只有 utils.py 一个改动）。
        (self.repo / "toolkit" / "utils.py").unlink()
        (self.repo / "toolkit").rmdir()
        self._write("utils.py")
        result = present(self.repo, [{"path": "utils.py"}], ledger=ledger)
        self.assertEqual(result["presented"], 1)
        self.assertEqual(result["files"][0]["path"], "utils.py")
        self.assertTrue(any(ev["type"] == "evidence.presented"
                            for ev in ledger.events))

    def test_empty_targets_old_workorder_untouched(self):
        """负例⑤（present 面）：targets 空表的旧工单不误伤——照旧只按 git 对账。"""
        ledger = self._ledger(_envelope([]))
        self._write("toolkit/x.py", "x\n")
        result = present(self.repo, [{"path": "toolkit/x.py"}], ledger=ledger)
        self.assertEqual(result["presented"], 1)

    def test_no_workorder_session_unchanged(self):
        """负例④（present 面）：无工单会话照旧——present 不问 targets。"""
        ledger = self._ledger(None)
        self._write("toolkit/x.py", "x\n")
        result = present(self.repo, [{"path": "toolkit/x.py"}], ledger=ledger)
        self.assertEqual(result["presented"], 1)

    def test_fail_closed_when_seal_unrecoverable(self):
        """fail-closed：开档带工单指纹但账上认不出封口→拒（不静默按无工单放行）。"""
        env = _envelope(["utils.py"])
        ledger = self._ledger(env, name="stripped.ndjson", with_seal=False)
        self._write("utils.py")
        with self.assertRaises(DeviceError) as ctx:
            present(self.repo, [{"path": "utils.py"}], ledger=ledger)
        self.assertIn("fail-closed", str(ctx.exception))


# ---------------------------------------------------------------------------
# 件一（承重）：task_done 收口点的同闸——负例③④⑤
# ---------------------------------------------------------------------------

class TaskDoneEnvelopeGate(_TmpCase):

    def test_target_missing_rejected_and_named(self):
        """负例③：交付清单只有错落点（toolkit/utils.py）、工单钉 utils.py——
        task_done 拒，missing 逐个点名 target:utils.py:missing。"""
        ledger = self._ledger(_envelope(["utils.py"]))
        self._write("toolkit/utils.py")
        self._present_fixture(ledger, ["toolkit/utils.py"])
        with self.assertRaises(DeviceError):
            task_done(self.repo, "做完了", ledger=ledger,
                      actor="builder", step="build")
        rejected = [ev["payload"] for ev in ledger.events
                    if ev["type"] == "final.rejected"][-1]
        self.assertIn("target:utils.py:missing", rejected["missing"])
        self.assertTrue(any("utils.py" in r and "工单" in r
                            for r in rejected["reasons"]))
        self.assertTrue(rejected["notice"])

    def test_target_in_deliverables_passes(self):
        """对上：交付清单里有工单目标→task_done 过（闸不挡正常交卷）。"""
        ledger = self._ledger(_envelope(["utils.py"]))
        self._write("utils.py")
        self._present_fixture(ledger, ["utils.py"])
        result = task_done(self.repo, "做完了", ledger=ledger,
                           actor="builder", step="build")
        self.assertTrue(result["accepted"])

    def test_empty_targets_task_done_untouched(self):
        """负例⑤（task_done 面）：targets 空表＝空判，照旧过。"""
        ledger = self._ledger(_envelope([]))
        self._write("toolkit/x.py", "x\n")
        self._present_fixture(ledger, ["toolkit/x.py"])
        result = task_done(self.repo, "做完了", ledger=ledger,
                           actor="builder", step="build")
        self.assertTrue(result["accepted"])

    def test_no_workorder_task_done_unchanged(self):
        """负例④（task_done 面）：无工单会话照旧。"""
        ledger = self._ledger(None)
        self._write("new.txt")
        self._present_fixture(ledger, ["new.txt"])
        result = task_done(self.repo, "做完了", ledger=ledger,
                           actor="builder", step="build")
        self.assertTrue(result["accepted"])


# ---------------------------------------------------------------------------
# 件二（配套告知）：包线注入——判据面（条件）与投递面（真会话）
# ---------------------------------------------------------------------------

BUILDER = {"id": "builder", "tools": ["read_file", "write_file", "run_tests",
                                      "present", "task_done"]}
PLAIN_READER = {"id": "reader", "tools": ["read_file", "run_tests"]}


class _SealableSessions(unittest.TestCase):
    """件二／件三共用夹具：空会话目录摆账（不跑模型；批 44 同款）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        intents = self.tmp / "intent-events.ndjson"
        _seed_intents(intents)
        _Env(self, SIH_INTENT_EVENTS=str(intents))
        self.eng = Engine(self.tmp / "run", demo_src=self.repo)
        self._seq = 0

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _session(self, extra_opened: dict | None = None,
                 required: list[dict] | None = None) -> None:
        self._seq += 1
        sdir = self.eng.sessions_dir / f"gate{self._seq}"
        sdir.mkdir(parents=True, exist_ok=True)
        self.sess = self.eng.session(sdir.name)
        self.sess.work.mkdir(parents=True, exist_ok=True)
        opened = {
            "task": "包线注入夹具", "plan": "recreate_loop", "arm": "D",
            "ctx_schema": "none", "base_commit": "0" * 40,
            "branch": "sih/gate",
        }
        if required is not None:
            opened["required_artifacts"] = required
        opened.update(extra_opened or {})
        self.sess.ledger.append("session.opened", opened)

    def _seal(self, targets: list[str], cmds: list[dict] | None = None) -> None:
        env = _envelope(targets, cmds)
        env["snapshot_ref"] = "artifact:0.json"
        self.sess.ledger.append("workorder.sealed", env)


class EnvelopeNoticeConditions(_SealableSessions):
    """件二（判据面）：注入条件逐项求值——带工单且交付能力面才注，其余不注。"""

    def _notice(self, agent: dict = BUILDER):
        return self.eng._envelope_notice(fold(self.sess), agent)

    def test_notice_names_targets_and_cmds_verbatim(self):
        """三要素：目标路径逐行＋验收命令逐条原文＋「否则交卷会被拒」一句。"""
        self._session()
        self._seal(["utils.py", "test_utils.py"],
                   [{"cmd": "python3 -m py_compile utils.py",
                     "provenance": "compiled"}])
        text = self._notice()
        self.assertIsNotNone(text)
        self.assertIn("【工单包线】", text)
        self.assertIn("- utils.py", text)
        self.assertIn("- test_utils.py", text)
        self.assertIn("python3 -m py_compile utils.py", text)
        self.assertIn("否则交卷会被拒", text)

    def test_no_notice_without_workorder(self):
        """无工单会话不注入。"""
        self._session()
        self.assertIsNone(self._notice())

    def test_no_notice_with_empty_targets(self):
        """targets 空表不注入（空判会话没有可告知的落点清单）。"""
        self._session()
        self._seal([])
        self.assertIsNone(self._notice())

    def test_no_notice_for_agent_without_delivery_tools(self):
        """无交付能力面（工牌无 present＋task_done，如验收员）不注入。"""
        self._session()
        self._seal(["utils.py"])
        self.assertIsNone(self._notice(agent=PLAIN_READER))

    def test_no_notice_after_voided(self):
        """工单已作废不注入（会话已死，不再喂判据）。"""
        self._session()
        self._seal(["utils.py"])
        self.sess.ledger.append("workorder.voided", {
            "sealed_hash": "0" * 16, "reason": "夹具作废"})
        self.assertIsNone(self._notice())


class _NoticingProvider:
    """记录每轮 request 的 notices（批 51 同款记录面）。"""

    name = "live3-gate-noticer"

    def complete(self, request: dict) -> dict:
        type(self).calls.append({
            "turn": int(request.get("turn", -1)),
            "notices": list(request.get("notices") or []),
        })
        return {"action": "tool", "tool": "read_file",
                "args": {"path": "base.txt"}, "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "包线闸夹具：只读。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "present", "task_done"]
budget = {{ calls = 100, tokens = 2000000, context_tokens = 8000 }}
max_turns = {max_turns}

[agent.writer]
charter = "占位写手。"
provider = "{provider}"
model = "demo"
tools = ["read_file"]
budget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}
max_turns = 1
"""

PLAN = """\
[plan.loop]
description = "包线闸夹具：单步构建、无门"
profile = "long_horizon_bugfix"

[[plan.loop.step]]
id = "build"
agent = "builder"
needs = []
"""


class EnvelopeInjectionEndToEnd(unittest.TestCase):
    """件二（投递面）：真会话里每轮 request 都带包线注入；无工单会话一轮都不带。"""

    def setUp(self):
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
            os.environ.pop(key, None)

    def _run(self, workorder: dict | None) -> list[dict]:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            if workorder is not None:
                intents = tmp / "intent-events.ndjson"
                _seed_intents(intents)
                _Env(self, SIH_INTENT_EVENTS=str(intents))
            provider = type("GateNoticer", (_NoticingProvider,),
                            {"name": f"gate-noticer-{int(workorder is not None)}",
                             "calls": []})
            PROVIDERS.setdefault(provider.name, provider)
            agents = tmp / "agents.toml"
            agents.write_text(AGENTS.format(provider=provider.name, max_turns=3),
                              encoding="utf-8")
            (tmp / "plan.toml").write_text(PLAN, encoding="utf-8")
            eng = Engine(tmp / "run", agents_path=agents,
                         plans_path=tmp / "plan.toml", demo_src=_repo(tmp))
            if workorder is None:
                # 旧 str 任务须在白名单——白名单扫描器只认源码里的 create("…")
                # 字面量（_control_env），故对照臂的调用在本件写死字面量。
                eng.create("包线闸对照夹具：无工单只读", plan_id="loop", ctx=False)
            else:
                eng.create("包线闸真跑：按工单交付", plan_id="loop", ctx=False,
                           workorder=workorder)
            return provider.calls

    def test_envelope_notice_rides_every_request(self):
        """注入进 model.requested 的输入面：每轮 request 恰一条【工单包线】，
        目标路径逐行、验收命令原文、落位否则拒一句都在。"""
        calls = self._run(
            _envelope(["utils.py", "test_utils.py"],
                      [{"cmd": "python3 -m py_compile utils.py",
                        "provenance": "compiled"}]))
        self.assertGreaterEqual(len(calls), 3)
        for call in calls:
            lines = [n for n in call["notices"] if "【工单包线】" in n]
            self.assertEqual(len(lines), 1,
                             f"第 {call['turn']} 轮注入不是恰一条")
            text = lines[0]
            self.assertIn("- utils.py", text)
            self.assertIn("- test_utils.py", text)
            self.assertIn("python3 -m py_compile utils.py", text)
            self.assertIn("否则交卷会被拒", text)

    def test_no_injection_without_workorder(self):
        """无工单会话（旧 str 任务，测试白名单豁免）一轮都不注入。"""
        calls = self._run(None)
        self.assertGreaterEqual(len(calls), 1)
        for call in calls:
            self.assertFalse(any("【工单包线】" in n
                                 for n in call["notices"]))


# ---------------------------------------------------------------------------
# 件三（顺修）：产物截止提醒按真 targets 锚定（催交提醒上批已接，本批共用读法）
# ---------------------------------------------------------------------------

class ArtifactNoticeAnchor(_SealableSessions):

    def _anchored(self) -> list[dict]:
        return self.eng._anchored_artifacts(fold(self.sess))

    def test_workorder_targets_supersede_task_class_list(self):
        """工单会话：锚＝targets（件一同锚）——任务类别清单不再当锚。

        现场形状：任务类别清单 out.txt 已写齐（批 51 判据下「不缺」），但工单
        targets 的 utils.py 没落——旧行为提醒沉默（锚错），新行为逐个点名。"""
        self._session(required=[{"path": "out.txt", "min_bytes": 1}])
        self._seal(["utils.py"])
        (self.sess.work / "out.txt").write_text("v1\n", encoding="utf-8")
        anchored = self._anchored()
        self.assertEqual(anchored, [{"path": "utils.py", "min_bytes": 0}])
        notice = self.eng._artifact_notice(self.sess, 5, 4, anchored)
        self.assertIsNotNone(notice)
        self.assertIn("utils.py", notice)
        self.assertNotIn("out.txt", notice)

    def test_empty_targets_fall_back_to_task_class_list(self):
        """targets 空表（旧工单）回落批 51 清单——原行为不动。"""
        self._session(required=[{"path": "out.txt", "min_bytes": 1}])
        self._seal([])
        self.assertEqual(self._anchored(),
                         [{"path": "out.txt", "min_bytes": 1}])

    def test_no_workorder_keeps_task_class_list(self):
        """无工单会话照旧（批 51 行为）。"""
        self._session(required=[{"path": "out.txt", "min_bytes": 1}])
        self.assertEqual(self._anchored(),
                         [{"path": "out.txt", "min_bytes": 1}])

    def test_wrapup_notice_shares_the_same_anchor(self):
        """催交提醒与闸同锚（上批已接 targets，本批共用 `_wo_target_rows` 读法）：
        同一会话两提醒取同一份清单。"""
        self._session()
        self._seal(["utils.py", "test_utils.py"])
        self.assertEqual(self.eng._wo_target_rows(fold(self.sess)),
                         [{"path": "utils.py", "min_bytes": 0},
                          {"path": "test_utils.py", "min_bytes": 0}])


if __name__ == "__main__":
    unittest.main()
