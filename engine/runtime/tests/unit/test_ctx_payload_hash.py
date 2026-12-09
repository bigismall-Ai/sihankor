"""CTX-17 所见即所哈希（批 1b 执法面）：`ctx@2` 的载荷指纹必须能从物件重算。

正例：正常一轮 → 绿；账上 `payload_hash` ＝ 原文（物件库取回再规范序列化）的
全宽 sha256，且前 16 位等于同一轮 `model.requested.ctx_hash`（网关对同一份
request 的 sha256 截断——同一序列化口径，两个消费者互相对表）。

负例（每型必须红一次）：
  一 原文改一个字（重新入库、事件指向新物件）→ 红（指纹与重算不符）；
  二 原文物件被逐字节改动/删掉 → 红（取不到原文，重算不了）；
  三 事件 `payload_hash` 与物件不符（含伪造 64 位骗过格式检查）→ 红；
  四 `ctx@2` 缺 `payload_hash`／`payload_ref`／指纹不是 64 位十六进制 → 红；
  五 降级 `ctx@1`＋删两字段＋重算链 → 红（批 1b 补洞：旧格式不再「已知即放行」）；
      同一份账登记进旧账白名单（id＋整本账 sha256）→ 绿（白名单是唯一旧账口）；
  六 跨会话整对调包（hash＋ref＋ctx_hash 一起换）→ 红（载荷自证 session 不符）；
  七 删掉 `model.requested.ctx_hash` 见证事件 → 红（见证不许缺席）。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")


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
    (repo / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n",
        encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "import unittest\n\nfrom calc import add, sub\n\n\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n\n"
        "    def test_sub(self):\n"
        "        self.assertEqual(sub(5, 3), 2)\n\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n",
        encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本（含一个回归）")
    return repo


def _rewrite_ledger(session, mutate) -> None:
    """按原序重放账本并落回盘（只供夹具改写单条事件，哈希链自动重算）。"""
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


class PayloadHash(unittest.TestCase):
    """CTX-17／ctx@2：账上指纹＝模型所见原文的哈希，且能重算。"""

    def _session(self, tmp: Path):
        eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
        sid = eng.create("修复 add 函数", arm="C", ctx=True)
        return eng, eng.session(sid)

    def _budgets(self, eng) -> dict[str, int]:
        return {name: int(a["budget"]["tokens"]) for name, a in eng.agents.items()}

    @staticmethod
    def _ctx_events(sess):
        return [e for e in sess.ledger.events if e["type"] == "context.assembled"]

    def _only_ctx_event(self, sess) -> dict:
        events = self._ctx_events(sess)
        self.assertTrue(events, "夹具没有 context.assembled 事件")
        return events[0]

    # ---- 正例：正常一轮全绿，且哈希真能重算 ----
    def test_round_hash_recomputes_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = self._only_ctx_event(sess)
            p = ev["payload"]
            self.assertEqual(len(p["payload_hash"]), 64, p["payload_hash"])
            self.assertTrue(p["payload_ref"], "payload_ref 必须指路原文")
            obj = sess.artifacts.get(p["payload_ref"])
            text = json.dumps(obj, ensure_ascii=False, sort_keys=True)
            self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(),
                             p["payload_hash"], "账上指纹必须等于物件重算")
            req = next(e["payload"] for e in sess.ledger.events
                       if e["type"] == "model.requested")
            self.assertEqual(req["ctx_hash"], p["payload_hash"][:16],
                             "网关 ctx_hash 与 payload_hash 前 16 位须同源同值")
            self.assertEqual(ctxmod.verify_session(sess, self._budgets(eng)), [])
            self.assertTrue(eng.replay(sess.dir.name)["ok"])

    # ---- 负例一：原文改一个字（指纹对不上）----
    def test_one_char_change_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = self._only_ctx_event(sess)
            obj = sess.artifacts.get(ev["payload"]["payload_ref"])
            obj["task"] = obj["task"] + "！"          # 一个字符的改动
            forged_ref = sess.artifacts.put(obj)
            key = (ev["payload"]["actor"], ev["payload"]["turn"])

            def mutate(e):
                if e["type"] == "context.assembled" and \
                        (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                    e = json.loads(json.dumps(e))
                    e["payload"]["payload_ref"] = forged_ref
                return e

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("重算不符" in x for x in problems), problems)
            self.assertTrue(any("CTX-17" in x for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 负例二：物件被逐字节改／被删（重算不了）----
    def test_payload_artifact_tampered_or_deleted_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = self._only_ctx_event(sess)
            ref = ev["payload"]["payload_ref"]
            path = sess.artifacts.root / f"{ref}.json"
            original = path.read_text(encoding="utf-8")

            path.write_text(original.replace("修复", "修改", 1), encoding="utf-8")
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("取不到原文" in x for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

            path.unlink()
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("取不到原文" in x for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 负例三：账上指纹与物件不符（含格式合法的伪造值）----
    def test_event_hash_mismatch_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = self._only_ctx_event(sess)
            key = (ev["payload"]["actor"], ev["payload"]["turn"])

            def mutate(e):
                if e["type"] == "context.assembled" and \
                        (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                    e = json.loads(json.dumps(e))
                    e["payload"]["payload_hash"] = "b" * 64
                return e

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("重算不符" in x for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 负例四：ctx@2 缺字段／格式不合 ----
    def test_ctx2_missing_fields_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for n, (field, bad) in enumerate((("payload_hash", None),
                                             ("payload_hash", "not-a-hash"),
                                             ("payload_ref", None))):
                case = tmp / f"case{n}"
                case.mkdir(parents=True, exist_ok=True)
                eng, sess = self._session(case)
                ev = self._only_ctx_event(sess)
                key = (ev["payload"]["actor"], ev["payload"]["turn"])

                def mutate(e, field=field, bad=bad):
                    if e["type"] == "context.assembled" and \
                            (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                        e = json.loads(json.dumps(e))
                        if bad is None:
                            e["payload"].pop(field, None)
                        else:
                            e["payload"][field] = bad
                    return e

                _rewrite_ledger(sess, mutate)
                sess = eng.session(sess.dir.name)
                problems = ctxmod.verify_session(sess, self._budgets(eng))
                self.assertTrue(any("ctx@2" in x and "CTX-17" in x for x in problems),
                                (field, bad, problems))
                self.assertFalse(eng.replay(sess.dir.name)["ok"], (field, bad))

    # ---- 负例五：降级 ctx@1＋删字段＋重算链 → 红；白名单内旧账 → 绿 ----
    def _repo_tmp(self) -> Path:
        """建一个仓内临时目录（白名单路径必须在 sihankor/ 下）；测完清掉。"""
        d = Path(tempfile.mkdtemp(dir=RUNTIME))
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return d

    def _downgrade_to_ctx1(self, sess) -> None:
        """把 ctx@2 账降级成 ctx@1 并删载荷字段（哈希链按原序重算）。"""
        def mutate(ev):
            if ev["type"] == "session.opened":
                ev = json.loads(json.dumps(ev))
                ev["payload"]["ctx_schema"] = "ctx@1"
                return ev
            if ev["type"] == "context.assembled":
                ev = json.loads(json.dumps(ev))
                ev["payload"].pop("payload_hash", None)
                ev["payload"].pop("payload_ref", None)
                return ev
            return ev

        _rewrite_ledger(sess, mutate)

    def test_downgrade_ctx1_red(self):
        """降级即豁免的漏洞：改回 ctx@1 再重算链，必须红（批 1b 补洞一）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            self._downgrade_to_ctx1(sess)
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("ctx@1" in x and "白名单" in x for x in problems),
                            problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"],
                             "降级改链后 replay 必须红")

    def test_whitelisted_ctx1_green(self):
        """同一份降级账登记进旧账白名单（id＋整本账 sha256）→ 绿（唯一旧账口）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            self._downgrade_to_ctx1(sess)
            sess = eng.session(sess.dir.name)
            self.assertTrue(ctxmod.verify_session(sess, self._budgets(eng)),
                            "未登记白名单时降级账必须红")

            digest = hashlib.sha256(sess.ledger.path.read_bytes()).hexdigest()
            wl = self._repo_tmp() / "legacy.toml"
            wl.write_text(
                "[[legacy]]\n"
                f'session = "{sess.dir.name}"\n'
                f'ledger_sha256 = "{digest}"\n'
                'why = "夹具：登记为冻结旧账（白名单是唯一旧账口）"\n'
                'signed_by = "fixture"\n', encoding="utf-8")
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(wl)}):
                self.assertEqual(ctxmod.verify_session(sess, self._budgets(eng)), [])
                self.assertTrue(eng.replay(sess.dir.name)["ok"])

    # ---- 负例六：跨会话整对调包（hash＋ref＋ctx_hash 一起换）----
    def test_cross_session_pair_swap_red(self):
        """整对调包能过旧检查，是因为载荷从不与事件字段比对（批 1b 补洞二）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
            sid_a = eng.create("修复 add 函数", arm="C", ctx=True)
            sid_b = eng.create("修复 add 函数", arm="C", ctx=True)
            a, b = eng.session(sid_a), eng.session(sid_b)
            ev_a = self._only_ctx_event(a)
            key = (ev_a["payload"]["actor"], ev_a["payload"]["turn"])
            ev_b = next(e for e in self._ctx_events(b)
                        if (e["payload"].get("actor"), e["payload"].get("turn")) == key)
            obj_b = b.artifacts.get(ev_b["payload"]["payload_ref"])
            forged_ref = a.artifacts.put(obj_b)
            stolen = ev_b["payload"]["payload_hash"]

            def mutate(e):
                if e["type"] == "context.assembled" and \
                        (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                    e = json.loads(json.dumps(e))
                    e["payload"]["payload_hash"] = stolen
                    e["payload"]["payload_ref"] = forged_ref
                if e["type"] == "model.requested" and \
                        (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                    e = json.loads(json.dumps(e))
                    e["payload"]["ctx_hash"] = stolen[:16]
                return e

            _rewrite_ledger(a, mutate)
            a = eng.session(sid_a)
            problems = ctxmod.verify_session(a, self._budgets(eng))
            self.assertTrue(any("session" in x and "跨会话" in x for x in problems),
                            problems)
            self.assertFalse(eng.replay(sid_a)["ok"], "跨会话调包必须红")

    # ---- 负例七：删掉 ctx_hash 见证事件 → 红（不许「缺失即跳过」）----
    def test_missing_witness_event_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = self._only_ctx_event(sess)
            key = (ev["payload"]["actor"], ev["payload"]["turn"])

            def mutate(e):
                if e["type"] == "model.requested" and \
                        (e["payload"].get("actor"), e["payload"].get("turn")) == key:
                    return None                     # 见证事件整条删掉
                return e

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("见证" in x and "ctx_hash" in x for x in problems),
                            problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"], "删见证必须红")


if __name__ == "__main__":
    unittest.main()
