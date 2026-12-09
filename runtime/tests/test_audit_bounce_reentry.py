"""审计面小刀修复批考题（bench 终批复核批，2026-12-04）。

三处修（机制修，无题号特判），考题全部合成/剧本夹具（不跑模型、不出网）：

  修 1  trace --grep 对重入 t0 归档请求的索引盲点：apply 拒收打回
        （engine._bounce_apply_rejection）让产提案步**轮号从 0 重来**，同
        (actor, turn) 合法出现两条装配两条请求——trace fold 旧口径按键
        「首件占位」，重入请求被错绑到打回前的旧装配上，归档请求整块漏出
        可搜面（bench 终批 sphinx 局1：拒因串零命中实锤）。修法：请求按
        **账本顺序**绑它前面最近的一条同 actor 装配；归档请求原文本身纳入
        grep 可搜面。
        考题：合成会话含重入 t0 归档请求串（换行＋引号）→ grep 命中；
        真缺失串照旧零命中；链读数逐环钉死（不漂移）。

  修 2  replay 在 apply 拒收打回路径的「双装配双渲染／绑定错位」：verify_session
        与 engine._render_problems 旧口径按 (actor, turn) 一键一件折叠——重入
        形态下第二条装配/渲染错绑第一条的账面（ctx_version／ctx_hash／body
        三面假红，bench 终批 sphinx 局1 恰 10 条实锤）。修法：三面按账本顺序
        配对（ctxmod._pair_ctx_faces，与 engine._render_problems 同源）；
        「一 call 一条」真违规照旧红（同键两条面中间**无**同 actor 请求隔开）。
        考题：剧本演员真跑「apply 拒收→打回重入」全程 → replay 绿；
        body 内容级篡改（物件自洽）→ 照旧红「所见非所记」；
        真双装配／真双渲染（中间无请求）→ 照旧红。

  修 3  trace --deaths 的确定性类桶：新引擎的确定性死（AGT-05＋reason_code=real，
        engine._classify_model_reject 复核签名；runner engine_death 同款）旧判据
        落 other。修法：独立 `deterministic` 桶，传输判据与 runner 同源
        （结构化 transport_kind／契约括号头／旧账启发三道）。
        考题：合成确定性死／真传输死（新形＋旧形）／真判负／其余，桶各就各位。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import engine as engine_mod  # noqa: E402
from sihruntime import providers, trace  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.context import verify_session  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import (  # noqa: E402
    ScriptedSelf, ScriptedVerifier, ScriptedWriter)
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

# ══════════════════════════════════════════════════════════════════════
# 修 1 考题：合成「apply 拒收→打回重入」账，grep 对重入 t0 归档请求串
# ══════════════════════════════════════════════════════════════════════

#: apply 拒因原文（含换行与引号——JSON 转义形照 trace._json_escaped 对照）。
REJECT_DETAIL = '旧文件哈希对不上：\n文件已被改动，"拒绝覆盖"'
#: 打回通知（住在**重入轮**归档请求的 notices 里——修前 grep 对它零命中）。
BOUNCE_NOTICE = (f'【打回·补丁没能落盘】apply_patch 拒收：{REJECT_DETAIL}。'
                 "请按目标文件的当前现状重新 propose_patch。")
#: 真缺失对照串（哪一面都没有——grep 必须零命中）。
MISSING_TEXT = "这串字从未进过任何模型可见面"

WRITER = "writer"
APPLIER = "applier"


def _bounce_ledger(sdir: Path) -> dict:
    """造重入形态的合成会话（sphinx 局1 同形，事件序照抄引擎落账序）：

      装配 A1（t0，无通知）→ 请求 t0 → applier apply_patch 拒收 → final.rejected
      → 装配 A2（t0 **重入**，notices 带打回通知）→ 请求 t0（同键第二条）
      → task.failed。
    """
    sdir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(sdir / "ledger.ndjson")
    arts = Artifacts(sdir / "artifacts")
    ledger.append("session.opened", {"task": "修一个 bug", "plan": "fix_bug_pre",
                                     "arm": "A", "task_class": ""})

    def assemble(archived: dict, sections: list[dict]) -> None:
        blob = {"ctx_version": "ctx@2", "kinds_version": "k@1",
                "estimator": "est:chars4@1", "tokens": 120, "budget": 4000,
                "token_source": "estimate", "foreign_root": False,
                "sections": sections, "dropped": [], "candidates": []}
        ctx_ref = arts.put(blob)
        payload_ref = arts.put(archived)
        ledger.append("context.assembled", {
            "actor": WRITER, "turn": 0, "step": "investigate",
            "ctx_version": blob["ctx_version"], "ctx_ref": ctx_ref,
            "kinds_version": blob["kinds_version"], "estimator": blob["estimator"],
            "tokens": blob["tokens"], "budget": blob["budget"],
            "sections": sections, "dropped": [], "stale": [],
            "plan_ref": ctx_ref, "plan_hash": "0" * 64,
            "payload_hash": sha16(canonical_json(archived)),
            "payload_ref": payload_ref,
        })
        ledger.append("model.requested", {"actor": WRITER, "turn": 0,
                                          "ctx_ref": ctx_ref,
                                          "ctx_version": blob["ctx_version"]})

    def request(notices: list[str]) -> dict:
        return {"agent": WRITER, "charter": "写手工牌", "task": "修一个 bug",
                "turn": 0, "step": "investigate", "session": sdir.name,
                "history": [], "notices": notices}

    # ---- 首入 t0：装配＋请求（无通知）----
    assemble(request([]), [])

    # ---- applier 落盘被拒（拒因工件）→ 打回 ----
    args = {"path": "a.py", "old": "x = 1", "new": "x = 2"}
    rejected = {"error": REJECT_DETAIL, "tool": "apply_patch", "rejected": True}
    rej_hash = arts.put(rejected)
    ledger.append("tool.invoked", {"actor": APPLIER, "tool": "apply_patch",
                                   "args_ref": arts.put(args),
                                   "args_hash": sha16(canonical_json(args)),
                                   "turn": 0, "step": "apply"})
    ledger.append("tool.rejected", {"actor": APPLIER, "tool": "apply_patch",
                                    "args_hash": sha16(canonical_json(args)),
                                    "out_hash": rej_hash, "rule": "AGT-03",
                                    "detail": REJECT_DETAIL, "step": "apply"})
    ledger.append("final.rejected", {"rule": "AGT-03", "actor": WRITER,
                                     "step": "investigate", "notice": BOUNCE_NOTICE})

    # ---- 重入 t0：装配＋请求（notices 带打回通知——同键第二条）----
    assemble(request([BOUNCE_NOTICE]), [])

    ledger.append("task.failed", {"rule": "AGT-03", "reason": "apply 拒收打回用尽（1 次）",
                                  "reason_code": "real"})
    return {"dir": sdir, "rej_hash": rej_hash}


class GrepArchivedReentry(unittest.TestCase):
    """修 1 考题：重入 t0 归档请求串（换行／引号）→ grep 命中；真缺失照旧零命中。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ctx = _bounce_ledger(self.root)
        self.addCleanup(self._tmp.cleanup)

    def test_grep_hits_reentry_t0_archived_request(self):
        st = trace.SessionTrace(self.ctx["dir"])
        report = st.grep(BOUNCE_NOTICE)
        self.assertTrue(report["hits"], report)
        self.assertIn(0, [h["turn"] for h in report["hits"]])
        # 逐行对照：首入 t0 未命中（旧装配没这串），重入 t0 命中。
        t0_rows = [r for r in report["rows"] if r["turn"] == 0
                   and r["actor"] == WRITER]
        self.assertEqual(2, len(t0_rows), t0_rows)      # 同键两条请求都在搜
        self.assertFalse(t0_rows[0]["hit"], t0_rows)
        self.assertTrue(t0_rows[1]["hit"], t0_rows)
        # 拒因原文（换行＋引号）自身也命中——归档请求在可搜面。
        self.assertTrue(st.grep(REJECT_DETAIL)["hits"])

    def test_grep_true_missing_stays_red(self):
        report = trace.SessionTrace(self.ctx["dir"]).grep(MISSING_TEXT)
        self.assertEqual([], report["hits"])

    def test_chain_reading_does_not_drift(self):
        """链读数逐环钉死：applier 拒收药走按账 fold 重建（无下一轮请求），
        环②③过、环④按重建窗口判（重建不含它自己＝④渲染丢失，与旧口径逐字节同）。
        """
        st = trace.SessionTrace(self.ctx["dir"])
        rows = st.chain()
        self.assertEqual(1, len(rows), rows)
        row = rows[0]
        self.assertEqual("rejected", row["kind"])
        self.assertEqual(str(self.ctx["rej_hash"])[:8], row["dose_id"].split("@")[1])
        self.assertFalse(row["delivered"], row)
        self.assertEqual("④渲染丢失", row["break_at"], row)
        rings = {r["ring"]: r["ok"] for r in row["rings"]}
        self.assertTrue(rings[1])                        # ①账本在
        self.assertTrue(rings[2])                        # ②工件在（拒因原文在件里）
        self.assertTrue(rings[3])                        # ③投影透传（rejected 原样）
        self.assertFalse(rings[4])                       # ④重建窗口不含自己＝红
        self.assertIsNone(rings[5])                      # ⑤applier 无装配＝不判


# ══════════════════════════════════════════════════════════════════════
# 修 3 考题：--deaths 确定性独立桶（判据与 runner 同源）
# ══════════════════════════════════════════════════════════════════════

def _deaths_session(sdir: Path) -> Path:
    """五种终局一账装：确定性引擎死／新形传输死／旧形传输死／真判负／其余。"""
    sdir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(sdir / "ledger.ndjson")
    ledger.append("session.opened", {"task": "修一个 bug", "plan": "fix_bug_pre",
                                     "arm": "A", "task_class": ""})
    ledger.append("task.failed", {                       # 确定性引擎死（新引擎签名）
        "rule": "AGT-05", "reason_code": "real",
        "reason": "确定性引擎失败（非传输）：渲染政策缺项（gateway 异常型别兜底已复核）"})
    ledger.append("task.failed", {                       # 真传输死（新引擎形：结构化字段）
        "rule": "AGT-05", "reason_code": "network",
        "reason": "模型调用失败：[http] 502 Bad Gateway",
        "transport_kind": "http", "transport_error": "502 Bad Gateway"})
    ledger.append("task.failed", {                       # 真传输死（旧账形：无结构化字段）
        "rule": "AGT-05", "reason_code": "network",
        "reason": "模型调用失败：404 Not Found"})
    ledger.append("task.failed", {"rule": "AGT-08", "reason_code": "real",
                                  "reason": "验收未过（门或证据不是 pass）"})
    ledger.append("task.failed", {"rule": "CTX-18", "reason_code": "real",
                                  "reason": "取数覆盖重试用尽"})
    return sdir


class DeathsBuckets(unittest.TestCase):
    """修 3 考题：确定性死有独立桶（不冒标 transport、不混 other），其余各就各位。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.sdir = _deaths_session(Path(self._tmp.name) / "sess")
        self.addCleanup(self._tmp.cleanup)

    def test_buckets_each_in_place(self):
        report = trace.SessionTrace(self.sdir).deaths()
        kinds = [r["kind"] for r in report["deaths"]]
        self.assertEqual(["deterministic", "transport", "transport",
                          "true_negative", "other"], kinds)
        self.assertEqual(2, report["transport"])
        self.assertEqual(1, report["deterministic"])     # 修前落 other
        self.assertEqual(1, report["true_negative"])
        self.assertEqual({"CTX-18": 1}, report["others"])

    def test_deterministic_not_mislabeled_transport(self):
        """确定性死即使 reason 提到「非传输」也不冒传输桶；report 键面在。"""
        report = trace.SessionTrace(self.sdir).deaths()
        det = [r for r in report["deaths"] if r["kind"] == "deterministic"]
        self.assertEqual(1, len(det))
        self.assertEqual("AGT-05", det[0]["rule"])
        self.assertIn("deterministic", report)

    def test_text_face_labels_the_bucket(self):
        out = trace.run(self.sdir, mode="deaths")
        text = "\n".join(out["text"])
        self.assertIn("确定性引擎死", text)
        self.assertIn("确定性引擎死 1", text)
        self.assertIn("deterministic", out["json"]["deaths"])


# ══════════════════════════════════════════════════════════════════════
# 修 2 考题：剧本演员真跑「apply 拒收→打回重入」→ replay 绿；真差异照旧红
# ══════════════════════════════════════════════════════════════════════

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _make_repo(tmp: Path) -> Path:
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
    """两轮写手（sphinx 形态）：提案变旧 → apply 拒收打回 → 按现状重提 → 收口。"""

    name = "audit-bounce-writer@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        notices = list(request.get("notices") or [])
        block_text = "\n".join(str(b.get("text") or "")
                               for b in (request.get("blocks") or []))
        proposed = any(h.get("tool") == "propose_patch" for h in history)
        if not proposed:
            return _tool("propose_patch",
                         {"path": "out.txt", "old": "base", "new": "GOOD"})
        edited = any(h.get("tool") == "edit_file" for h in history)
        if not edited:
            # 提案后自己动文件——把提案的 old_sha 弄旧（apply 必拒）。
            return _tool("edit_file",
                         {"path": "out.txt", "old": "base\n", "new": "base\nTAIL\n"})
        if any("旧文件哈希对不上" in n for n in notices) \
                or "旧文件哈希对不上" in block_text:
            # 打回轮：看见拒因 → 按现状重提（单调用路，工具名走 "tool" 键）。
            return _tool("propose_patch",
                         {"path": "out.txt",
                          "old": "base\nTAIL\n", "new": "GOOD\nTAIL\n"})
        return {"action": "final", "text": "补丁已提交，交卷", "unc": 0.0}


AGENTS = """\
[agent.writer]
charter = "审计修复夹具：写手提补丁。"
provider = "{provider}"
model = "demo"
tools = ["read_file", "propose_patch", "edit_file"]
budget = {{ calls = 20, tokens = 200000, context_tokens = 4000 }}
max_turns = 10

[agent.applier]
charter = "审计修复夹具：落盘员。"
provider = "{provider}"
model = "demo"
tools = ["apply_patch", "git_tree", "git_commit", "git_rollback"]
budget = {{ calls = 8, tokens = 1000, context_tokens = 2000 }}
max_turns = 1
"""

PLAN = """\
[plan.prop]
description = "审计修复夹具：写手提补丁 → 落盘员打进分支"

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


class RecordingProvider:
    """把真渲染器包在剧本演员外面（照 test_replay_stream_key 先例）——留 body 账。"""

    name = "audit-bounce-recording@1"

    def __init__(self, inner):
        self.inner = inner
        self.last_body = ""
        self.last_body_hash = ""
        self.renderer_version = ""

    def complete(self, request: dict) -> dict:
        built = providers.render_request(request, "m")
        self.last_body = built["body"]
        self.last_body_hash = built["body_hash"]
        self.renderer_version = built["renderer_version"]
        response = self.inner.complete(request)
        response["dropped_history"] = built["dropped_history"]
        response["history_total"] = built["history_total"]
        response["history_kept"] = built["history_kept"]
        response["reshaped"] = built["reshaped"]
        response["renderer_version"] = built["renderer_version"]
        return response


INNER = {"audit-bounce-writer@1": _StaleProposalWriter,
         "scripted-verifier": ScriptedVerifier,
         "scripted-self": ScriptedSelf}


def _fake_make(name, **options):
    if name in INNER:
        return RecordingProvider(INNER[name]())
    raise providers.ProviderError(f"夹具不认的端口：{name}")


def _rewrite_ledger(sess, mutate) -> None:
    """逐事件改账（照 test_ctx_batch2b 先例：规范渲染整本重写）。"""
    path = sess.dir / "ledger.ndjson"
    tmp = path.with_suffix(".tmp")
    led = Ledger(tmp)
    for old in sess.ledger.events:
        new = mutate(old)
        if new is None:
            continue
        led.append(new["type"], new["payload"])
    tmp.replace(path)


def _run_bounce_session(tmp: Path):
    """剧本演员真跑一局「提案变旧 → apply 拒收 → 打回重入 → 重提收口」。"""
    repo = _make_repo(tmp)
    providers.PROVIDERS.setdefault(_StaleProposalWriter.name, _StaleProposalWriter)
    agents = tmp / "agents.toml"
    agents.write_text(AGENTS.format(provider=_StaleProposalWriter.name),
                      encoding="utf-8")
    plan = tmp / "plan.toml"
    plan.write_text(PLAN, encoding="utf-8")
    eng = Engine(tmp / "run", agents_path=agents, plans_path=plan,
                 demo_src=repo)
    with mock.patch.object(engine_mod, "make_provider", _fake_make):
        sid = eng.create("审计修复夹具单：提案变旧后被拒", plan_id="prop",
                         source=repo, ctx=True)
    st = eng.advance(sid, max_steps=40)
    return eng, sid, st


class ReplayBounceReentry(unittest.TestCase):
    """修 2 考题：打回重入形态 replay 绿；内容级真差异／真双面照旧红。"""

    def _fixture(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return _run_bounce_session(Path(tmp.name))

    def test_bounce_shape_is_in_ledger(self):
        """夹具自证：writer t0 同键恰有两条装配两条请求两条渲染（重入形态在场）。

        重入轮在 t0 打回重提案后即被 AGT-07 版数到顶机械收口（第二版提案＝
        机械交卷）——重入恰一轮，碰撞键为 t0（sphinx 局1 的重入走了两轮，
        t0/t1 双双碰撞——同一机制，键数不同）。
        """
        eng, sid, st = self._fixture()
        self.assertEqual("completed", st.get("done"))
        events = eng.session(sid).ledger.events
        for etype in ("context.assembled", "model.requested", "model.rendered"):
            n = sum(1 for e in events if e["type"] == etype
                    and e["payload"].get("actor") == "writer"
                    and e["payload"].get("turn") == 0)
            self.assertEqual(2, n, etype)

    def test_replay_green_after_bounce(self):
        """打回重入形态 replay 绿（修前：同键错绑 ⇒ CTX-17 假红恰 10 条量级）。"""
        eng, sid, _st = self._fixture()
        res = eng.replay(sid)
        self.assertTrue(res["ok"],
                        f"打回重入形态必须绿：{res['problems']}")
        self.assertEqual([], res["problems"])

    def test_rejection_reason_greppable_from_reentry_request(self):
        """修 1 连带：真账上拒因住在重入轮归档请求的 notices——grep 命中 t0。"""
        eng, sid, _st = self._fixture()
        report = trace.SessionTrace(eng.session(sid).dir).grep("旧文件哈希对不上")
        self.assertTrue(report["hits"], report)
        self.assertIn(0, [h["turn"] for h in report["hits"]])

    def test_body_content_change_still_red(self):
        """内容级真差异（物件自洽）→ 照旧红「所见非所记」——配对面修正不放宽比对。"""
        eng, sid, _st = self._fixture()
        sess = eng.session(sid)
        ev = next(e for e in sess.ledger.events if e["type"] == "model.rendered")
        p = ev["payload"]
        obj = sess.artifacts.get(p["body_ref"])
        obj["messages"][1]["content"] += "！"
        forged_ref = sess.artifacts.put(obj)
        forged_hash = hashlib.sha256(
            canonical_json(obj).encode("utf-8")).hexdigest()

        def mutate(e):
            if e["type"] == "model.rendered" and \
                    e["payload"].get("body_ref") == p["body_ref"]:
                e = json.loads(json.dumps(e))
                e["payload"]["body_ref"] = forged_ref
                e["payload"]["body_hash"] = forged_hash
            return e

        _rewrite_ledger(sess, mutate)
        res = eng.replay(sid)
        self.assertFalse(res["ok"], "内容差异必须红")
        self.assertTrue(any("所见非所记" in x for x in res["problems"]),
                        res["problems"])

    def test_true_double_assembly_still_red(self):
        """真双装配（同键两条装配中间**无**同 actor 请求）→ 照旧红——配对面修正
        只放过「有请求隔开」的重入形态，不放过一次调用两条面。"""
        eng, sid, _st = self._fixture()
        sess = eng.session(sid)
        events = sess.ledger.events
        i = next(k for k, e in enumerate(events) if e["type"] == "context.assembled")
        path = sess.dir / "ledger.ndjson"
        tmp = path.with_suffix(".tmp")
        led = Ledger(tmp)
        seen = 0
        for old in events:
            seen += 1
            led.append(old["type"], old["payload"])
            if seen == i + 1:                # 紧跟首条装配插一条同键副本
                dup = json.loads(json.dumps(old))
                led.append(dup["type"], dup["payload"])
        tmp.replace(path)
        problems = verify_session(eng.session(sid),
                                  {name: int(a["budget"]["tokens"])
                                   for name, a in eng.agents.items()})
        self.assertTrue(any("同一轮出现两条 context.assembled" in x for x in problems),
                        problems)

    def test_true_double_render_still_red(self):
        """真双渲染（同键两条渲染中间无同 actor 请求）→ 照旧红。"""
        eng, sid, _st = self._fixture()
        sess = eng.session(sid)
        events = sess.ledger.events
        i = next(k for k, e in enumerate(events) if e["type"] == "model.rendered")
        path = sess.dir / "ledger.ndjson"
        tmp = path.with_suffix(".tmp")
        led = Ledger(tmp)
        seen = 0
        for old in events:
            seen += 1
            led.append(old["type"], old["payload"])
            if seen == i + 1:                # 紧跟首条渲染插一条同键副本
                dup = json.loads(json.dumps(old))
                led.append(dup["type"], dup["payload"])
        tmp.replace(path)
        problems = verify_session(eng.session(sid),
                                  {name: int(a["budget"]["tokens"])
                                   for name, a in eng.agents.items()})
        self.assertTrue(any("同一轮出现两条 model.rendered" in x for x in problems),
                        problems)


if __name__ == "__main__":
    unittest.main()
