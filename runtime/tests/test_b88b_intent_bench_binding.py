#!/usr/bin/env python3
"""批 88b：bench 意图参数现读 ＋ 工单/意图树同会话绑定（两线合流第二批）。

一句话：bench 不再硬编码 κ/认准态（现读 `core/law/intent-chain-params.toml`
[hypothesis] 段）；工单封口后意图树编译结果通过**同会话账**绑定读取，
**绝不改写 sealed_hash**。

考题（先红后绿）：
  ① 改参数夹具 kappa_confirmed/state_confirmed → bench 意图账与包线跟着变
     （不再硬编码）；
  ② 缺参数/坏有理串/空 state → fail-closed 拒跑（不静默兜底）；
  ③ 同会话有 workorder.sealed＋intent.compiled ⇒ 绑定函数返回四件且与账一致；
  ④ 封口后出现 compiled ⇒ 原 workorder 文件与 sealed_hash 逐字节不变；
  ⑤ 无 compiled 的旧会话 ⇒ 无绑定、旧字节不变；
  ⑥ 零回红（b84／b88a／test_workorder 由验收命令跑）；
  ⑦ 审阅修正：绑定**非空才写**进 base ⇒ 无 compiled 的旧会话**不多空键**。

跑法：
  env PYTHONPATH=runtime:py:runtime/tests python3 -m unittest discover \
      -s runtime/tests -p 'test_b88b_intent_bench_binding.py'
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(REPO / "py"))

from bench import runner as runnermod                     # noqa: E402
from sihruntime import workorder as womod                # noqa: E402
from sihruntime.artifacts import Artifacts               # noqa: E402
from sihruntime.ledger import Ledger                     # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

PARAMS_ENV = womod.INTENT_PARAMS_ENV

TREE_SHA = "0123456789abcdef"
PIPE_SHA = "fedcba9876543210"
TREE_REF = "artifact:aaaabbbbccccdddd.json"

BASE_PARAMS = """\
[hypothesis]
source = "hand-authored"
note = "夹具"
kappa_initial = "1/100"
kappa_confirmed = "1"
state_unconfirmed = "U"
state_confirmed = "C"
"""


class _Env:
    """测试内临时环境变量（addCleanup 自动还原）。"""

    def __init__(self, test, **kv):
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


class _FakeQuestion:
    """题面替身（`_workorder_envelope` 只吃题面＋判据参数）。"""

    id = "probe/one"
    judge = {"gate": "command", "accept_cmds": ["python3 -m pytest tests/x.py -q"]}
    env = {"form": "local-venv"}
    source = {"origin": "probe"}
    task_text = "改一下 x.py"


def _write_params(tmp: Path, text: str) -> str:
    p = tmp / "intent-chain-params.toml"
    p.write_text(text, encoding="utf-8")
    return str(p)


# ══════════════════════════════════════════════════════════════════════
# ① 参数现读：改夹具 → bench 意图账与包线跟着变
# ══════════════════════════════════════════════════════════════════════

class ParamsLiveRead(unittest.TestCase):
    """① bench 的 κ/认准态现读法源件——改夹具即改行为（不再硬编码）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _events_payload(self, params_text: str) -> dict:
        env_path = _write_params(self.tmp, params_text)
        _Env(self, **{PARAMS_ENV: env_path})
        events = self.tmp / "intent-events.ndjson"
        runnermod._bench_intent_events(events, "bench:probe/one")
        line = [ln for ln in events.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertEqual(len(line), 1, line)
        return json.loads(line[0])["payload"]

    def test_kappa_and_state_follow_params(self):
        """① 改 kappa_confirmed/state_confirmed → 意图账跟着变。"""
        payload = self._events_payload(
            BASE_PARAMS.replace('kappa_confirmed = "1"', 'kappa_confirmed = "3/4"')
                      .replace('state_confirmed = "C"', 'state_confirmed = "Z"'))
        self.assertEqual(payload["kappa"], "3/4")
        self.assertEqual(payload["state"], "Z")

    def test_default_params_unread_baseline(self):
        """缺省参数件：κ/认准态＝法源件现值（"1"／"C"）——不是硬编码巧合。"""
        payload = self._events_payload(BASE_PARAMS)
        self.assertEqual(payload["kappa"], "1")
        self.assertEqual(payload["state"], "C")
        self.assertEqual(payload["h"], "bench:probe/one")

    def test_envelope_kappa_follows_params(self):
        """① 包线 kappa_at_seal 跟着参数变（有理串 → float 只在封口点）。"""
        env_path = _write_params(
            self.tmp, BASE_PARAMS.replace('kappa_confirmed = "1"', 'kappa_confirmed = "3/4"'))
        _Env(self, **{PARAMS_ENV: env_path})
        envelope = runnermod._workorder_envelope(None, _FakeQuestion())
        self.assertEqual(envelope["kappa_at_seal"], 0.75)
        # 封口哈希重算对得上（包线自洽）
        self.assertEqual(envelope["sealed_hash"], womod.envelope_sha16(envelope))

    def test_envelope_kappa_default_is_one(self):
        """缺省参数件 → kappa_at_seal＝1.0（与改码前读数同值）。"""
        env_path = _write_params(self.tmp, BASE_PARAMS)
        _Env(self, **{PARAMS_ENV: env_path})
        envelope = runnermod._workorder_envelope(None, _FakeQuestion())
        self.assertEqual(envelope["kappa_at_seal"], 1.0)

    def test_bench_reads_same_reader_as_runtime(self):
        """bench 与 runtime 读侧同一份参数件（零私设第二套读法）。"""
        env_path = _write_params(self.tmp, BASE_PARAMS)
        _Env(self, **{PARAMS_ENV: env_path})
        self.assertEqual(runnermod._bench_hypothesis_params(),
                         womod.hypothesis_params())


# ══════════════════════════════════════════════════════════════════════
# ② fail-closed：缺件/坏值 → 拒跑（不静默兜底）
# ══════════════════════════════════════════════════════════════════════

class FailClosed(unittest.TestCase):
    """② 参数件缺件/缺段/缺键/坏值 → 拒跑（fail-closed）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _refuse(self, params_text: str | None):
        if params_text is None:
            env_path = str(self.tmp / "no-such-params.toml")
        else:
            env_path = _write_params(self.tmp, params_text)
        _Env(self, **{PARAMS_ENV: env_path})
        with self.assertRaises(Exception) as ctx:
            runnermod._bench_intent_events(self.tmp / "ev.ndjson", "bench:x")
        return str(ctx.exception)

    def test_missing_params_file_refused(self):
        msg = self._refuse(None)
        self.assertIn("fail-closed", msg)

    def test_missing_section_refused(self):
        msg = self._refuse('[chain]\nid = "x"\n')
        self.assertIn("fail-closed", msg)

    def test_missing_key_refused(self):
        msg = self._refuse(BASE_PARAMS.replace('kappa_confirmed = "1"\n', ""))
        self.assertIn("fail-closed", msg)

    def test_bad_rational_refused(self):
        msg = self._refuse(BASE_PARAMS.replace('kappa_confirmed = "1"',
                                               'kappa_confirmed = "abc"'))
        self.assertIn("fail-closed", msg)

    def test_empty_state_refused(self):
        msg = self._refuse(BASE_PARAMS.replace('state_confirmed = "C"',
                                               'state_confirmed = ""'))
        self.assertIn("fail-closed", msg)

    def test_envelope_also_refused_on_bad_params(self):
        env_path = _write_params(self.tmp, BASE_PARAMS.replace(
            'kappa_confirmed = "1"', 'kappa_confirmed = "abc"'))
        _Env(self, **{PARAMS_ENV: env_path})
        with self.assertRaises(Exception) as ctx:
            runnermod._workorder_envelope(None, _FakeQuestion())
        self.assertIn("fail-closed", str(ctx.exception))


# ══════════════════════════════════════════════════════════════════════
# ③④⑤ 同会话绑定：四件读数／封口后不改写／旧会话无绑定
# ══════════════════════════════════════════════════════════════════════

class BindingReads(unittest.TestCase):
    """③ 同会话账 → 绑定四件；④ 封口后不改写；⑤ 旧会话无绑定。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.session = self.tmp / "sess-1"
        self.session.mkdir(parents=True, exist_ok=True)
        self.ledger = Ledger(self.session / "ledger.ndjson")

    # ---- 夹具 ----
    def _seal(self, envelope: dict) -> str:
        """落一条 workorder.sealed（封口事件）——返回 sealed_hash。"""
        sealed_hash = envelope["sealed_hash"]
        self.ledger.append("workorder.sealed", dict(envelope))
        return sealed_hash

    def _compile(self, **over):
        payload = {"tree_sha16": TREE_SHA, "pipeline_sha": PIPE_SHA, "tree_ref": TREE_REF}
        payload.update(over)
        self.ledger.append("intent.compiled", payload)
        return payload

    def _envelope(self) -> dict:
        env = {
            "source_hyp": "bench:probe/one",
            "kappa_at_seal": 1.0,
            "accept_cmds": [{"cmd": "python3 -m py_compile py/x.py", "provenance": "compiled"}],
            "output_schema": {"targets": ["py/x.py"]},
        }
        env["sealed_hash"] = womod.envelope_sha16(env)
        return env

    # ---- ③ 四件读数 ----
    def test_binding_returns_four_items_consistent_with_ledger(self):
        env = self._envelope()
        sealed_hash = self._seal(env)
        self._compile()
        binding = womod.intent_workorder_binding(self.session)
        self.assertEqual(binding["sealed_hash"], sealed_hash)
        self.assertEqual(binding["tree_sha16"], TREE_SHA)
        self.assertEqual(binding["pipeline_sha"], PIPE_SHA)
        self.assertEqual(binding["tree_ref"], TREE_REF)

    def test_binding_takes_latest_compiled(self):
        env = self._envelope()
        self._seal(env)
        self._compile(tree_sha16="1111111111111111")
        self._compile(tree_sha16="2222222222222222")
        binding = womod.intent_workorder_binding(self.session)
        self.assertEqual(binding["tree_sha16"], "2222222222222222")

    def test_binding_absent_without_sealed_event(self):
        """缺封口事件 ⇒ 无绑定（不猜）。"""
        self._compile()
        self.assertEqual(womod.intent_workorder_binding(self.session), {})

    def test_binding_absent_without_compiled_event(self):
        """缺编译事件 ⇒ 无绑定（不猜）。"""
        env = self._envelope()
        self._seal(env)
        self.assertEqual(womod.intent_workorder_binding(self.session), {})

    def test_binding_absent_for_missing_session_dir(self):
        self.assertEqual(womod.intent_workorder_binding(self.tmp / "nope"), {})

    # ---- ④ 封口后出现 compiled ⇒ 封口哈希逐字节不变 ----
    def test_sealed_hash_unchanged_after_compiled_appears(self):
        env = self._envelope()
        sealed_hash = env["sealed_hash"]
        raw_before = json.dumps(env, ensure_ascii=False, sort_keys=True)
        self._seal(env)
        # 封口后（会话内）才编译意图树——
        self._compile()
        # 包线本体与封口哈希：逐字节不变（**绝不许把树指纹塞回包线**）
        self.assertEqual(env["sealed_hash"], sealed_hash)
        self.assertEqual(json.dumps(env, ensure_ascii=False, sort_keys=True), raw_before)
        self.assertEqual(womod.envelope_sha16(env), sealed_hash)
        # 且包线里没有树指纹格（树只走绑定读侧）
        for cell in ("intent_tree_sha16", "intent_pipeline_sha", "intent_tree_ref"):
            self.assertNotIn(cell, env)
        self.assertNotIn(TREE_SHA, json.dumps(env, ensure_ascii=False))

    def test_binding_does_not_write_to_ledger(self):
        """绑定是读侧派生：不写事件、不写第二本账。"""
        env = self._envelope()
        self._seal(env)
        self._compile()
        before = (self.session / "ledger.ndjson").read_text(encoding="utf-8")
        womod.intent_workorder_binding(self.session)
        after = (self.session / "ledger.ndjson").read_text(encoding="utf-8")
        self.assertEqual(before, after)
        self.assertEqual(sorted(p.name for p in self.session.iterdir()), ["ledger.ndjson"])

    # ---- ⑤ 旧会话（无 compiled）⇒ 无绑定、旧字节不变 ----
    def test_old_session_without_compiled_has_no_binding(self):
        env = self._envelope()
        sealed_hash = env["sealed_hash"]
        self._seal(env)
        binding = womod.intent_workorder_binding(self.session)
        self.assertEqual(binding, {})
        # 旧五格包线逐字节不变（无三格、无新键）
        self.assertEqual(sorted(env), ["accept_cmds", "kappa_at_seal", "output_schema",
                                       "sealed_hash", "source_hyp"])
        self.assertEqual(env["sealed_hash"], sealed_hash)
        self.assertEqual(womod.envelope_sha16(env), sealed_hash)


class BindingKeyPresence(unittest.TestCase):
    """⑦ 审阅修正：绑定**非空才写**进 base——旧会话（无 compiled）底座不多空键。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.session = self.tmp / "sess-1"
        self.session.mkdir(parents=True, exist_ok=True)
        self.ledger = Ledger(self.session / "ledger.ndjson")

    # ---- 夹具（同 BindingReads 那套）----
    def _envelope(self) -> dict:
        env = {
            "source_hyp": "bench:probe/one",
            "kappa_at_seal": 1.0,
            "accept_cmds": [{"cmd": "python3 -m py_compile py/x.py", "provenance": "compiled"}],
            "output_schema": {"targets": ["py/x.py"]},
        }
        env["sealed_hash"] = womod.envelope_sha16(env)
        return env

    def _seal(self, envelope: dict) -> str:
        sealed_hash = envelope["sealed_hash"]
        self.ledger.append("workorder.sealed", dict(envelope))
        return sealed_hash

    def _compile(self, **over) -> None:
        payload = {"tree_sha16": TREE_SHA, "pipeline_sha": PIPE_SHA, "tree_ref": TREE_REF}
        payload.update(over)
        self.ledger.append("intent.compiled", payload)

    # ---- ⑦ 修正：无 compiled ⇒ base 不含 intent_binding ----
    def test_base_without_compiled_has_no_intent_binding_key(self):
        """无 compiled 的旧会话：绑定空表 ⇒ base **没有** intent_binding 键。"""
        self._seal(self._envelope())
        binding = womod.intent_workorder_binding(self.session)
        self.assertEqual(binding, {})                     # 旧会话：无绑定（不猜）
        base = {"id": "probe/one", "mode": "real"}
        runnermod._apply_intent_binding(base, binding)
        self.assertNotIn("intent_binding", base)          # ← 修正点：不多空键
        self.assertEqual(sorted(base), ["id", "mode"])     # 底座逐字节不多键

    def test_base_without_sealed_has_no_intent_binding_key(self):
        """缺封口事件（有 compiled）⇒ 绑定空 ⇒ base 同样不多键。"""
        self._compile()
        binding = womod.intent_workorder_binding(self.session)
        self.assertEqual(binding, {})
        base = {"id": "probe/one", "mode": "real"}
        runnermod._apply_intent_binding(base, binding)
        self.assertNotIn("intent_binding", base)

    def test_base_with_compiled_has_intent_binding_key(self):
        """有 compiled ⇒ 绑定非空 ⇒ base 带 intent_binding（键不吞、值自洽）。"""
        sealed_hash = self._seal(self._envelope())
        self._compile()
        binding = womod.intent_workorder_binding(self.session)
        self.assertTrue(binding)
        base = {"id": "probe/one", "mode": "real"}
        runnermod._apply_intent_binding(base, binding)
        self.assertIn("intent_binding", base)
        self.assertEqual(base["intent_binding"]["sealed_hash"], sealed_hash)
        self.assertEqual(base["intent_binding"]["tree_sha16"], TREE_SHA)
        self.assertEqual(base["intent_binding"]["pipeline_sha"], PIPE_SHA)
        self.assertEqual(base["intent_binding"]["tree_ref"], TREE_REF)

    def test_apply_returns_same_base_object(self):
        """就地写入：返回的就是同一个底座对象（调用点不用换引用语义）。"""
        base = {"id": "probe/one"}
        out = runnermod._apply_intent_binding(base, {"sealed_hash": "x"})
        self.assertIs(out, base)
        self.assertEqual(base["intent_binding"], {"sealed_hash": "x"})

    # ---- 结构核（AST）：`intent_binding` 键只写一处，且写在 `if binding:` 守卫内 ----
    def test_intent_binding_written_only_under_truthy_guard(self):
        """不许回潮成无条件写：全仓 `base["intent_binding"]` 只写一处，且守卫非空。"""
        src = (PATHS.get("runtime_bench") / "runner.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        guarded_hits: list[tuple[str, str]] = []
        unguarded_hits: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for stmt in node.body:
                keys = _assigned_keys([stmt])
                if isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Name):
                    guarded_hits.extend((node.name, k) for k in keys)
                else:
                    unguarded_hits.extend(f"{node.name}:{k}" for k in keys)
        hits = [h for h in guarded_hits if h[1] == "intent_binding"]
        self.assertEqual(len(hits), 1, f"守卫内的 intent_binding 写入处数不对：{hits}")
        self.assertEqual(hits[0][0], "_apply_intent_binding")
        self.assertEqual([h for h in unguarded_hits if h.endswith(":intent_binding")], [],
                         "intent_binding 有无守卫的写入点（回潮了）")

    def test_guard_is_binding_truthiness(self):
        """守卫就是 `if binding:`（空绑定不进键）。"""
        src = (PATHS.get("runtime_bench") / "runner.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef) and n.name == "_apply_intent_binding")
        guards = [s.test.id for s in fn.body
                  if isinstance(s, ast.If) and isinstance(s.test, ast.Name)]
        self.assertIn("binding", guards)


def _assigned_keys(stmts) -> set[str]:
    """语句块里被赋值的**字典字符串键**（`x["k"] = v` 形式）。"""
    keys: set[str] = set()
    for stmt in stmts:
        for node in ast.walk(stmt):
            if not isinstance(node, ast.Assign):
                continue
            for tgt in node.targets:
                if (isinstance(tgt, ast.Subscript)
                        and isinstance(tgt.value, ast.Name)
                        and isinstance(tgt.slice, ast.Constant)
                        and isinstance(tgt.slice.value, str)):
                    keys.add(tgt.slice.value)
    return keys


# ══════════════════════════════════════════════════════════════════════
# N4/N1/N2（out-loop 失效批·缺口 B）：绑定认作废——sealed 后工单被 voided
# ⇒ 旧绑定不许再返回；voided 后再 sealed ⇒ 取新 seal；物证不标废。
# ══════════════════════════════════════════════════════════════════════

class BindingVoidedInvalidation(unittest.TestCase):
    """作废认账（缺口 B）：绑定读侧必须看账上 voided 的**行序**。

    判据（行序，不是数数）：最后一条 sealed 之后出现过 voided（作废后没有
    再封）⇒ 绑定空表；voided 后再 sealed ⇒ 取新 seal（本类红例二钉死实现
    不许过度失效——一刀切「见 voided 即空」会被它红）。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.session = self.tmp / "sess-void"
        self.session.mkdir(parents=True, exist_ok=True)
        self.ledger = Ledger(self.session / "ledger.ndjson")

    # ---- 夹具（照 BindingReads 那套）----
    def _envelope(self, source_hyp: str = "bench:probe/one") -> dict:
        env = {
            "source_hyp": source_hyp,
            "kappa_at_seal": 1.0,
            "accept_cmds": [{"cmd": "python3 -m py_compile py/x.py", "provenance": "compiled"}],
            "output_schema": {"targets": ["py/x.py"]},
        }
        env["sealed_hash"] = womod.envelope_sha16(env)
        return env

    def _seal(self, envelope: dict) -> str:
        sealed_hash = envelope["sealed_hash"]
        self.ledger.append("workorder.sealed", dict(envelope))
        return sealed_hash

    def _compile(self, **over):
        payload = {"tree_sha16": TREE_SHA, "pipeline_sha": PIPE_SHA, "tree_ref": TREE_REF}
        payload.update(over)
        self.ledger.append("intent.compiled", payload)
        return payload

    def _voided(self, **over):
        payload = {"reason": "封口哈希对不上（考题变了；AGT-18 批次对表）"}
        payload.update(over)
        self.ledger.append("workorder.voided", payload)

    # ---- N4 红例一：sealed→compiled→voided ⇒ 绑定空表 ----
    def test_n4_sealed_compiled_then_voided_no_binding(self):
        """作废后没有再封 ⇒ 旧四件不许再当绑定返回（不猜、不装没看见）。"""
        self._seal(self._envelope())
        self._compile()
        self._voided()
        self.assertEqual(womod.intent_workorder_binding(self.session), {})

    # ---- N4 红例二：sealed→voided→再 sealed→compiled ⇒ 取新 seal ----
    def test_n4_resealed_after_voided_takes_new_seal(self):
        """voided 后再 sealed ⇒ 绑定取新 sealed_hash（不许被旧作废连坐）。"""
        old_hash = self._seal(self._envelope())
        self._voided()
        env2 = self._envelope(source_hyp="bench:probe/two")   # 换题 ⇒ 换封口哈希
        self.assertNotEqual(env2["sealed_hash"], old_hash)
        new_hash = self._seal(env2)
        self._compile()
        binding = womod.intent_workorder_binding(self.session)
        self.assertEqual(binding["sealed_hash"], new_hash)
        self.assertNotEqual(binding["sealed_hash"], old_hash)

    # ---- N1 反例：无 voided 的既有会话 ⇒ 四件逐字节与旧版同（回归哨）----
    def test_n1_session_without_voided_binding_byte_identical(self):
        """既有主路（无 voided）⇒ 绑定四件逐字节不变（json 规范形对表）。"""
        sealed_hash = self._seal(self._envelope())
        self._compile()
        binding = womod.intent_workorder_binding(self.session)
        expected = {"sealed_hash": sealed_hash, "tree_sha16": TREE_SHA,
                    "pipeline_sha": PIPE_SHA, "tree_ref": TREE_REF}
        self.assertEqual(json.dumps(binding, ensure_ascii=False, sort_keys=True),
                         json.dumps(expected, ensure_ascii=False, sort_keys=True))

    # ---- N2：sealed→voided 后，旧判卷证据物证仍可从物件库取回（物证不标废）----
    def test_n2_judged_evidence_artifact_survives_voided(self):
        """作废只作废绑定，不动物件库——判卷证据照取回、逐字节同。"""
        store = Artifacts(self.session / "artifacts")
        evidence = {"verdict": "fail", "exit_code": 1, "evidence_ref": "",
                    "summary": ["FAILED test_x.py::t1 - AssertionError"]}
        digest = store.put(evidence)
        sealed_hash = self._seal(self._envelope())
        # 旧判卷批（batch.judged，verdict 三值闭集第三值）挂着证据 ref。
        self.ledger.append("batch.judged", {"verdict": "fail", "exit_code": 1,
                                            "evidence_ref": f"artifact:{digest}",
                                            "sealed_hash": sealed_hash})
        self._voided()
        blob = store.get(digest)
        self.assertEqual(json.dumps(blob, ensure_ascii=False, sort_keys=True),
                         json.dumps(evidence, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
