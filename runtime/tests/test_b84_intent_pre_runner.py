"""批 84：原生意图管线按声明选路＋生产金标端到端（P-214）。

考题（照工单七条，一一对应本文件的测试组）：

  ① 缺省回归——没声明计划时走现行缺省（bugfix_nodes→fix_bug_pre），旧面不变；
  ② 类别声明——册子 [schema].plan_map 声明某类别走 intent_pre，未声明类别不变；
  ③ 显式覆盖——单次声明优先；未知计划／坏映射＝拒载／拒跑（不静默回退）；
  ④ 生产端到端——真 Engine＋可回放端口走完整 intent_pre：intent.compiled／
     external.requested／external.called／token／pipeline_sha 在账，
     最终请求里有 intent-tree；
  ⑤ 失败臂——上游缺席／坏树＝intent.degraded＋task.failed，不降级、不交空树；
  ⑥ 金标隔离——生产材料不含金标；判卷零 LLM；
  ⑦ 回归——旧考卷零回红（由验收命令跑，本文件只钉本批不碰旧面）。

判据住法源侧数据件（计划册 runtime/agents/plan.toml、席卡 providers.toml、
题库册 bank.toml）；码里零题号、零模型名、零仓库名。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
for _p in (str(RUNTIME), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sihruntime import engine as engine_mod                     # noqa: E402
from sihruntime import providers as providers_mod               # noqa: E402
from sihruntime.engine import Engine                            # noqa: E402
from bench import bank as bankmod                               # noqa: E402
from bench import runner as runnermod                           # noqa: E402
from bench import cli as climod                                 # noqa: E402
import _control_env  # noqa: E402,F401——旧 str 任务白名单（AGT-17 过渡豁免面）
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


# ══════════════════════════════════════════════════════════════════════
# 夹具：一份最小题库册（题面件＋册子一起）
# ══════════════════════════════════════════════════════════════════════

BANK_HEAD = """\
[bank]
id = "b84-probe-bank"
ruling = "bench-law"

[schema]
categories = ["bugfix_nodes", "bugfix", "gui_web", "recreate"]
env_forms = ["local-venv", "remote-docker"]
gates = ["nodes_pass", "command"]
source_fields = ["origin", "license", "fingerprint"]
gate_params = { nodes_pass = ["fail_to_pass"], command = ["accept_cmds"] }
env_params = { local-venv = ["repo_url", "base_commit", "install_cmd"], remote-docker = ["host", "image"] }
category_map = { bugfix_nodes = "bugfix_nodes", bugfix = "bugfix", gui_web = "gui_web", recreate = "task.recreate" }
"""

BANK_TAIL = """
[run]
max_tokens = 0
max_rounds = 0
scorecard_fields = ["question", "round", "tokens", "tokens_in", "tokens_out", "verdict", "source", "wall_seconds", "session_id", "diff", "reason", "abort_kind", "ts"]
abort_kinds = ["crash", "guardrail", "copy_pollution"]
skip_terminals = ["pending", "awaiting_input"]
verdicts = ["pass", "fail", "aborted", "rejected", "pending", "awaiting_input"]

[terminals]
states = { pending = "pending", awaiting_input = "pending_input" }
"""

QUESTION = """\
[question]
id = "probe/one"
source = { origin = "self:probe", license = "MIT", fingerprint = "sha256:deadbeef" }
category = "bugfix_nodes"
enabled = true

[question.judge]
gate = "nodes_pass"
fail_to_pass = ["tests/test_probe.py::test_ok"]

[question.env]
form = "local-venv"
repo_url = "https://github.com/example/probe.git"
base_commit = "0000000000000000000000000000000000000000"
install_cmd = "pip install -e ."

[task]
text = "探针题面：修一个超时回退路径"

[material]
gold = "gold/probe/one"
"""


def _write_bank(tmp: Path, *, schema_extra: str = "", index_extra: str = "",
                question_body: str = QUESTION) -> Path:
    """写一份临时题库（schema_extra 进 [schema]，index_extra 进索引行）。"""
    book_dir = tmp / "questions"
    book_dir.mkdir(parents=True, exist_ok=True)
    (book_dir / "probe.toml").write_text(question_body, encoding="utf-8")
    path = tmp / "bank.toml"
    path.write_text(
        BANK_HEAD + schema_extra + BANK_TAIL + "\n[[question]]\n"
        'id = "probe/one"\nbook = "questions/probe.toml"\n' + index_extra,
        encoding="utf-8")
    return path


# ══════════════════════════════════════════════════════════════════════
# 夹具：可回放的填卡端口（假 OpenAI 兼容端点——原生管线的取答面）
# ══════════════════════════════════════════════════════════════════════

def _root_answer(children, *, title="修超时回退路径", covers=None):
    row = {
        "title": title,
        "covers": list(covers if covers is not None else ("goal", "scope", "acceptance")),
        "faces": [f"f{i + 1}" for i in range(len(children))],
        "children": [{"title": t, "face": f"f{i + 1}"}
                     for i, t in enumerate(children)],
        "leaf": False,
    }
    return json.dumps(row, ensure_ascii=False)


def _child_answer(title, *, covers=("deliverable",)):
    row = {"title": title, "covers": list(covers), "faces": [],
           "children": [], "leaf": True}
    return json.dumps(row, ensure_ascii=False)


class _FakeFillHandler(BaseHTTPRequestHandler):
    """假端口：按队列吐填卡答案（原生管线的取答面被真正走一遍）。"""

    answers: list[str] = []
    seen: list[dict] = []

    def do_POST(self):                                   # noqa: N802（http.server 约定）
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            type(self).seen.append(json.loads(raw.decode("utf-8")))
        except Exception:                                # noqa: BLE001——记不下就记不下
            type(self).seen.append({})
        answer = type(self).answers.pop(0) if type(self).answers else "{}"
        body = json.dumps({
            "choices": [{"message": {"content": answer}, "finish_reason": "stop"}],
            "usage": {"tokens": 42, "prompt_tokens": 11, "completion_tokens": 31},
        }, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):                        # noqa: D401——静默
        return


class _FakePort:
    """起一个本地假端口（127.0.0.1:0），退出即收摊。"""

    def __init__(self, answers: list[str]):
        _FakeFillHandler.answers = list(answers)
        _FakeFillHandler.seen = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakeFillHandler)
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()
        return False

    @property
    def seen(self) -> list[dict]:
        return list(_FakeFillHandler.seen)


# ══════════════════════════════════════════════════════════════════════
# 夹具：录请求体的端口包装（证「真实生产请求里有任务树」）
# ══════════════════════════════════════════════════════════════════════

class _RecordingProvider:
    """真渲染器包在剧本演员外面：body 真渲染、行为确定性（离线不花钱）。"""

    bodies: list[str] = []

    def __init__(self, inner):
        self.inner = inner

    def complete(self, request: dict) -> dict:
        built = providers_mod.render_request(request, "m")
        _RecordingProvider.bodies.append(built["body"])
        return self.inner.complete(request)


def _fake_make(name, **options):
    table = {"scripted-writer": providers_mod.ScriptedWriter,
             "scripted-verifier": providers_mod.ScriptedVerifier}
    if name in table:
        return _RecordingProvider(table[name]())
    raise providers_mod.ProviderError(f"夹具不认的端口：{name}")


def _repo(tmp: Path) -> Path:
    """一个最小源码区（引擎要有个源头目录）。"""
    repo = tmp / "repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8")
    return repo


def _events(sess, kind: str) -> list[dict]:
    return [e["payload"] for e in sess.ledger.events if e["type"] == kind]


def _types(sess) -> list[str]:
    return [e["type"] for e in sess.ledger.events]


# ══════════════════════════════════════════════════════════════════════
# ① 缺省回归 ＋ ② 类别声明 ＋ ③ 显式覆盖（选路）
# ══════════════════════════════════════════════════════════════════════

class PlanRoutingTests(unittest.TestCase):
    """选路：显式单次运行声明 > 题目声明 > 类别声明 > 任务类别缺省。"""

    def test_default_no_declaration_keeps_task_class_plan(self):
        """① 缺省回归：没声明＝不覆盖——任务类别的缺省计划照旧。"""
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(Path(td)))
            q = bank.question("probe/one")
            self.assertEqual(runnermod.resolve_plan(bank, q), "")
            # 任务类别的缺省计划＝现行值（一个字节都没动）。
            from sihruntime.policy import load_plan, load_tasks
            agents = load_agents_for_tests()
            plans = load_plan(Path(RUNTIME / "agents" / "plan.toml"), agents)
            tasks = load_tasks(Path(RUNTIME / "agents" / "tasks.toml"), plans,
                               {"long_horizon_bugfix": {"context_tokens": 32000}},
                               {"tests_pass", "nodes_pass", "command"})
            self.assertEqual(tasks["bugfix_nodes"]["plan"], "fix_bug_pre")

    def test_category_declaration_selects_intent_pre(self):
        """② 类别声明：册子 [schema].plan_map 声明某类别走 intent_pre。"""
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(
                Path(td), schema_extra='plan_map = { bugfix_nodes = "intent_pre" }\n'))
            q = bank.question("probe/one")
            self.assertEqual(runnermod.resolve_plan(bank, q), "intent_pre")
            # 未声明的类别不受影响（缺省零变化）。
            other = bankmod.Question(id="x", source={}, category="recreate",
                                      judge={}, env={}, enabled=True, task_text="t")
            self.assertEqual(runnermod.resolve_plan(bank, other), "")

    def test_question_declaration_beats_category_declaration(self):
        """② 题目声明优先于类别声明。"""
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(
                Path(td), schema_extra='plan_map = { bugfix_nodes = "intent_pre" }\n',
                index_extra='plan = "fix_bug_pre"\n'))
            q = bank.question("probe/one")
            self.assertEqual(q.plan, "fix_bug_pre")
            self.assertEqual(runnermod.resolve_plan(bank, q), "fix_bug_pre")

    def test_explicit_declaration_wins(self):
        """③ 显式单次运行声明优先级最高（工单要求的次序）。"""
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(
                Path(td), schema_extra='plan_map = { bugfix_nodes = "intent_pre" }\n',
                index_extra='plan = "fix_bug_pre"\n'))
            q = bank.question("probe/one")
            self.assertEqual(runnermod.resolve_plan(bank, q, explicit="intent_pre"),
                             "intent_pre")

    def test_unknown_plan_refused_not_fallback(self):
        """③ 未知计划＝拒跑（不许静默回退到缺省计划）。"""
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(Path(td)))
            q = bank.question("probe/one")
            with self.assertRaises(bankmod.BankError) as ctx:
                runnermod.resolve_plan(bank, q, explicit="no-such-plan")
            self.assertIn("未注册计划", str(ctx.exception))
            # 类别声明指向未注册计划＝同样拒跑。
            with tempfile.TemporaryDirectory() as td2:
                bank2 = bankmod.load_bank(_write_bank(
                    Path(td2),
                    schema_extra='plan_map = { bugfix_nodes = "ghost_plan" }\n'))
                with self.assertRaises(bankmod.BankError):
                    runnermod.resolve_plan(bank2, bank2.question("probe/one"))

    def test_bad_shapes_refused(self):
        """③ 空值形态不合＝拒载／拒跑。"""
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(Path(td)))
            q = bank.question("probe/one")
            with self.assertRaises(bankmod.BankError) as ctx:
                runnermod.resolve_plan(bank, q, explicit="")
            self.assertIn("空串", str(ctx.exception))
            # 册子面：类别声明值空串＝拒载。
            with self.assertRaises(bankmod.BankError):
                bankmod.load_bank(_write_bank(
                    Path(td), schema_extra='plan_map = { bugfix_nodes = "" }\n'))
            # 册子面：索引行的 plan 空串＝拒载。
            with self.assertRaises(bankmod.BankError):
                bankmod.load_bank(_write_bank(Path(td), index_extra='plan = ""\n'))

    def test_illegal_category_mapping_refused_at_load(self):
        """③ 非法映射（类别不在闭集）＝拒载点名。"""
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(bankmod.BankError) as ctx:
                bankmod.load_bank(_write_bank(
                    Path(td), schema_extra='plan_map = { no_such_cat = "intent_pre" }\n'))
            self.assertIn("非法映射", str(ctx.exception))

    def test_production_bank_has_no_category_plan_switch(self):
        """本批不碰生产册：生产 bank.toml 的类别缺省仍是现行值。"""
        bank = bankmod.load_bank()
        self.assertEqual(runnermod.plan_map(bank), {})
        self.assertEqual(runnermod.resolve_plan(bank, bank.questions[0]), "")


def load_agents_for_tests() -> dict:
    """生产工牌册（现读）。"""
    from sihruntime.policy import load_agents
    return load_agents(Path(RUNTIME / "agents" / "agents.toml"))


# ══════════════════════════════════════════════════════════════════════
# ① 引擎面：缺省走 fix_bug_pre；声明走 intent_pre（开档即记账）
# ══════════════════════════════════════════════════════════════════════

class EnginePlanSelectionTests(unittest.TestCase):
    def _engine(self, tmp: Path) -> Engine:
        return Engine(tmp / "sessions", demo_src=_repo(tmp), task_class="bugfix_nodes")

    def test_default_session_plan_is_fix_bug_pre(self):
        """① 缺省回归：任务类别缺省计划＝fix_bug_pre（逐字节不变）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            eng = self._engine(tmp)
            sid = eng.create("修登录超时的回退路径", source=_repo(tmp), ctx=False,
                             max_steps=1)
            st = eng.session(sid)
            opened = _events(st, "session.opened")
            self.assertTrue(opened)
            self.assertEqual(opened[0].get("plan"), "fix_bug_pre")

    def test_declared_plan_is_used(self):
        """① 声明 intent_pre＝开档即用那张计划（账上看得见）。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            eng = self._engine(tmp)
            sid = eng.create("修登录超时的回退路径", source=_repo(tmp), ctx=False,
                             plan_id="intent_pre", max_steps=1)
            st = eng.session(sid)
            self.assertEqual(_events(st, "session.opened")[0].get("plan"), "intent_pre")

    def test_unknown_plan_refused_by_engine(self):
        """③ 引擎面：未注册计划＝拒载（EngineError），不静默换计划。"""
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            eng = self._engine(tmp)
            with self.assertRaises(Exception):
                eng.create("修登录超时的回退路径", source=_repo(tmp),
                           plan_id="no-such-plan")


# ══════════════════════════════════════════════════════════════════════
# ④ 生产端到端：真 Engine＋可回放端口走完整 intent_pre
# ══════════════════════════════════════════════════════════════════════

class ProductionIntentPipeTests(unittest.TestCase):
    """真接原生 intentpipe：intent_decompose → intent.compiled → intent-tree。"""

    def test_full_intent_pre_pipeline_accounting(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _repo(tmp)
            answers = [_root_answer(["加回退路径"]), _child_answer("加回退路径")]
            with _FakePort(answers) as port:
                eng = Engine(tmp / "sessions", demo_src=repo,
                             task_class="bugfix_nodes")
                _RecordingProvider.bodies.clear()
                env = {"SIH_INTENTPIPE_BASE_URL": port.base_url,
                       "SIH_INTENTPIPE_MODEL": "fixture-model",
                       "SIH_INTENTPIPE_API_KEY": "fixture-key"}
                with mock.patch.dict(os.environ, env, clear=False), \
                        mock.patch.object(engine_mod, "make_provider", _fake_make):
                    sid = eng.create("修登录超时的回退路径", source=repo, ctx=True,
                                     plan_id="intent_pre", max_steps=1)
                    eng.advance(sid, max_steps=2)
                st = eng.session(sid)
                types = _types(st)

                # ④-1：拆解结局在账（intent.compiled ＋ 判据指纹 pipeline_sha）。
                self.assertIn("intent.compiled", types)
                compiled = _events(st, "intent.compiled")[0]
                self.assertTrue(str(compiled.get("pipeline_sha") or ""))
                self.assertGreater(int(compiled.get("tokens") or 0), 0)
                self.assertEqual(int(compiled.get("nodes") or 0) > 0, True)

                # ④-2：外部调用与花费按现有事件面入账。
                self.assertIn("external.requested", types)
                self.assertIn("external.called", types)
                called = _events(st, "external.called")[0]
                self.assertGreater(int(called.get("tokens") or 0), 0)

                # ④-3：真实生产请求里有任务树（intent-tree 小节）。
                bodies = list(_RecordingProvider.bodies)
                self.assertTrue(bodies, "写手这一轮没发出请求")
                self.assertTrue(any("intent-tree:" in body for body in bodies),
                                "请求里没有 intent-tree 小节")

    def test_intentpipe_env_comes_from_seat_card(self):
        """④-4：意图管线的端口＝本局那个模型端口（现读席卡；别名不当 provider 名）。"""
        card = runnermod.seat_card("minimax")
        if not card:                                      # 席卡没这名＝本机没配
            self.skipTest("席卡册里没有这个 provider（本机未配置）")
        env = runnermod.intentpipe_env("minimax")
        self.assertEqual(env.get("SIH_INTENTPIPE_BASE_URL"), card.get("base_url"))
        self.assertEqual(env.get("SIH_INTENTPIPE_MODEL"), card.get("model"))
        # 席卡读不出＝不配（失败关闭，如实记 degraded——不静默造端口）。
        self.assertEqual(runnermod.intentpipe_env("no-such-provider"), {})


# ══════════════════════════════════════════════════════════════════════
# ⑤ 失败臂：上游缺席／坏树＝intent.degraded＋task.failed，不降级、不交空树
# ══════════════════════════════════════════════════════════════════════

class FailureArmTests(unittest.TestCase):
    def test_absent_upstream_degrades_and_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            repo = _repo(tmp)
            eng = Engine(tmp / "sessions", demo_src=repo, task_class="bugfix_nodes")
            _RecordingProvider.bodies.clear()
            env = {"SIH_INTENTPIPE_BASE_URL": "", "SIH_INTENTPIPE_MODEL": "",
                   "SIH_INTENTPIPE_API_KEY": "", "SIH_BASE_URL": "",
                   "SIH_INTENTPIPE_CMD": ""}
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(engine_mod, "make_provider", _fake_make):
                sid = eng.create("修登录超时的回退路径", source=repo, ctx=True,
                                 plan_id="intent_pre", max_steps=1)
                eng.advance(sid, max_steps=2)
            st = eng.session(sid)
            types = _types(st)
            self.assertIn("intent.degraded", types)
            self.assertIn("task.failed", types)
            # 不降级成别的计划（没偷偷换 fix_bug_pre），也不交空树。
            self.assertEqual(_events(st, "session.opened")[0].get("plan"), "intent_pre")
            self.assertNotIn("intent.compiled", types)
            degraded = _events(st, "intent.degraded")[0]
            self.assertTrue(str(degraded.get("reason") or ""))
            bodies = list(_RecordingProvider.bodies)
            self.assertFalse(any("intent-tree:" in body for body in bodies),
                             "失败臂不该交出任务树")


# ══════════════════════════════════════════════════════════════════════
# ⑥ 金标隔离：生产材料不含金标；判卷零 LLM
# ══════════════════════════════════════════════════════════════════════

class GoldIsolationTests(unittest.TestCase):
    def test_engine_material_has_no_gold(self):
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(Path(td)))
            q = bank.question("probe/one")
            material = runnermod.engine_material(q)
            blob = json.dumps(material, ensure_ascii=False)
            self.assertNotIn("gold", blob)
            self.assertNotIn("probe/one", blob)

    def test_judge_is_zero_llm(self):
        src = (PATHS.get("runtime_bench") / "judge.py").read_text(encoding="utf-8")
        self.assertNotIn("sihruntime.providers", src)
        self.assertNotIn("openai", src.lower())


# ══════════════════════════════════════════════════════════════════════
# CLI 面：--plan 是显式单次运行声明；坏计划拒跑
# ══════════════════════════════════════════════════════════════════════

class CliSurfaceTests(unittest.TestCase):
    def test_plan_flag_exists_and_defaults_to_undeclared(self):
        parser = climod.build_parser()
        args = parser.parse_args(["run", "probe/one"])
        self.assertIsNone(args.plan)          # 缺省＝没声明（走缺省选路）
        args2 = parser.parse_args(["run", "probe/one", "--plan", "intent_pre"])
        self.assertEqual(args2.plan, "intent_pre")

    def test_dry_run_with_unknown_plan_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            bank = bankmod.load_bank(_write_bank(Path(td)))
            row = runnermod.run_dry(bank, "probe/one", plan="no-such-plan")
            self.assertEqual(row.get("status"), "rejected")
            self.assertIn("未注册计划", str(row.get("reason") or ""))


if __name__ == "__main__":
    unittest.main()
