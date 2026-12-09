"""账本 schema 闸（SYNTHESIS2 批 1a）：不认识即红，旧账只认显式白名单。

夹具五型（改前全绿、改后必须红一次）：
  负例一 `session.opened` 缺 `ctx_schema` → 红；
  负例二 `ctx_schema="ctx@9"` → 红（串里要有「不认识」）；
  负例三 `ctx_schema="ctx@9"` 且删掉一条配对事件 → 仍红（证明不是靠后续检查漏掉）：
  正例一 `ctx@2` 完整会话 → 过（批 1b 起新会话落 ctx@2）；
  正例二 白名单命中 → 过；白名单文件不在场 → 红。

批 1b 变更：`ctx@2` 从「不认识」升为已知格式（CTX-17 所见即所哈希），
本件「不认识即红」的夹具改用 `ctx@9`；`ctx@2` 的载荷指纹复核见
`tests/test_ctx_payload_hash.py`。

批 1a 补洞追加负例（§六）：
  删光 `context.assembled`＋抹 `ctx_schema`＋重算链 → `replay` 红；
  `ctx_schema=""`／`0`／`False` → 红；
  白名单 `/tmp`／软链／缺 `why` → 拒；合法命中 → 留痕日志追加一行。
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
from sihruntime.engine import Engine, Session  # noqa: E402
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


class SchemaGate(unittest.TestCase):
    """verify_session 的 schema 闸（正反各一次）。"""

    def _ctx_session(self, tmp: Path):
        eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
        sid = eng.create("修复 add 函数", arm="C", ctx=True)
        return eng, eng.session(sid)

    def _budgets(self, eng) -> dict[str, int]:
        return {name: int(a["budget"]["tokens"]) for name, a in eng.agents.items()}

    def _repo_tmp(self) -> Path:
        """建一个仓内临时目录（白名单路径必须在 sihankor/ 下）；测完清掉。"""
        d = Path(tempfile.mkdtemp(dir=RUNTIME))
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        return d

    def _bad_session(self, tmp: Path):
        """造一条不认识的 schema 坏账（用于白名单正反例）。"""
        eng, sess = self._ctx_session(tmp)

        def mutate(ev):
            if ev["type"] == "session.opened":
                ev = json.loads(json.dumps(ev))
                ev["payload"]["ctx_schema"] = "ctx@9"
                return ev
            return ev

        _rewrite_ledger(sess, mutate)
        return eng, eng.session(sess.dir.name)

    # ---- 负例一：缺 ctx_schema ----
    def test_missing_schema_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._ctx_session(tmp)

            def mutate(ev):
                if ev["type"] == "session.opened":
                    ev = json.loads(json.dumps(ev))
                    ev["payload"].pop("ctx_schema", None)
                    return ev
                return ev

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)          # 重读盘上账本（内存里那份是旧的）
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(problems, "缺 ctx_schema 必须红")
            self.assertTrue(any("不认识" in p for p in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    def test_missing_schema_red_even_without_ctx_events(self):
        """「字段缺失」本身不是白名单：账上零 ctx 事件也照红（直调本函数时）。"""
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "s654321"
            sdir.mkdir()
            led = Ledger(sdir / "ledger.ndjson")
            led.append("session.opened", {"task": "t", "plan": "fix_bug", "arm": "D"})
            sess = Session(sdir, Artifacts(sdir / "artifacts"))
            problems = ctxmod.verify_session(sess, {})
            self.assertTrue(any("不认识" in p for p in problems), problems)

    def test_no_opened_event_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp) / "s000001"
            sdir.mkdir()
            sess = Session(sdir, Artifacts(sdir / "artifacts"))
            problems = ctxmod.verify_session(sess, {})
            self.assertTrue(any("无开启事件" in p for p in problems), problems)

    # ---- 负例二：不认识的 schema ----
    def test_unknown_schema_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._ctx_session(tmp)

            def mutate(ev):
                if ev["type"] == "session.opened":
                    ev = json.loads(json.dumps(ev))
                    ev["payload"]["ctx_schema"] = "ctx@9"
                    return ev
                return ev

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("不认识" in p and "ctx@9" in p for p in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 负例三：不认识的 schema ＋ 断配对 ----
    def test_unknown_schema_with_broken_pairing_still_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._ctx_session(tmp)
            dropped = {"done": False}

            def mutate(ev):
                if ev["type"] == "session.opened":
                    ev = json.loads(json.dumps(ev))
                    ev["payload"]["ctx_schema"] = "ctx@9"
                    return ev
                if ev["type"] == "context.assembled" and not dropped["done"]:
                    dropped["done"] = True
                    return None
                return ev

            _rewrite_ledger(sess, mutate)
            self.assertTrue(dropped["done"], "夹具没删掉事件")
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("不认识" in p for p in problems), problems)

    # ---- 正例一：ctx@2 完整会话全过（批 1b 起新会话落 ctx@2）----
    def test_ctx2_full_session_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._ctx_session(tmp)
            events = sess.ledger.events
            self.assertEqual(events[0]["payload"].get("ctx_schema"), "ctx@2")
            self.assertEqual(ctxmod.verify_session(sess, self._budgets(eng)), [])
            self.assertTrue(eng.replay(sess.dir.name)["ok"])

    # ---- 正例二：白名单命中 / 文件不在场即红 ----
    def test_legacy_whitelist_hit_and_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._ctx_session(tmp)

            def mutate(ev):
                if ev["type"] == "session.opened":
                    ev = json.loads(json.dumps(ev))
                    ev["payload"]["ctx_schema"] = "ctx@9"
                    return ev
                return ev

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            self.assertTrue(ctxmod.verify_session(sess, self._budgets(eng)),
                            "未登记白名单时不认识的 schema 必须红")

            path = sess.ledger.path
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            wldir = self._repo_tmp()
            wl = wldir / "legacy.toml"
            wl.write_text(
                "[[legacy]]\n"
                f'session = "{sess.dir.name}"\n'
                f'ledger_sha256 = "{digest}"\n'
                'why = "夹具：把这条坏账当冻结旧账"\n'
                'signed_by = "fixture"\n', encoding="utf-8")
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(wl)}):
                self.assertEqual(ctxmod.verify_session(sess, self._budgets(eng)), [],
                                 "逐 id ＋ 内容哈希都对时放行")

            # 同一条坏账换个 session id：白名单只认 id，不外溢（BLUE2 N4）
            (tmp / "s999999").mkdir()
            (tmp / "s999999" / "ledger.ndjson").write_bytes(path.read_bytes())
            other = Session(tmp / "s999999", Artifacts(tmp / "artifacts"))
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(wl)}):
                self.assertTrue(ctxmod.verify_session(other, self._budgets(eng)),
                                "换了 id 就不许靠旧白名单放行")

            missing = wldir / "nope.toml"
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(missing)}):
                problems = ctxmod.verify_session(sess, self._budgets(eng))
                self.assertTrue(any("白名单文件不在场" in p for p in problems), problems)


    # ---- 负例四：删光 context.assembled ＋ 抹 ctx_schema ＋ 重算链 → replay 红 ----
    def test_wipe_ctx_events_and_schema_then_replay_red(self):
        """补洞核心负例：伪造「旧臂」必须红（不再按零 ctx 痕迹分流）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._ctx_session(tmp)

            def mutate(ev):
                if ev["type"] == "session.opened":
                    ev = json.loads(json.dumps(ev))
                    ev["payload"].pop("ctx_schema", None)
                    return ev
                if ev["type"] == "context.assembled":
                    return None                       # 全删光
                return ev

            _rewrite_ledger(sess, mutate)             # 哈希链按原序重算
            sess = eng.session(sess.dir.name)
            self.assertFalse(
                any(e["type"] == "context.assembled" for e in sess.ledger.events))
            res = eng.replay(sess.dir.name)
            self.assertFalse(res["ok"], "删光 ctx 痕迹＋抹 schema 后 replay 必须红")
            self.assertTrue(any("不认识" in x for x in res["problems"]), res["problems"])

    # ---- 负例五：schema 用真值判断的逃逸口（""／0／False）----
    def test_falsy_schema_values_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._ctx_session(tmp)
            for bad in ("", 0, False):
                def mutate(ev, bad=bad):
                    if ev["type"] == "session.opened":
                        ev = json.loads(json.dumps(ev))
                        ev["payload"]["ctx_schema"] = bad
                        return ev
                    return ev

                _rewrite_ledger(sess, mutate)
                sess = eng.session(sess.dir.name)
                problems = ctxmod.verify_session(sess, self._budgets(eng))
                self.assertTrue(any("不认识" in p for p in problems), (bad, problems))
                self.assertFalse(eng.replay(sess.dir.name)["ok"], f"schema={bad!r} 必须红")

    # ---- 白名单硬化：越界／软链／缺 why 拒；命中留痕 ----
    def _write_wl(self, wl: Path, sid: str, digest: str, why: str | None = "夹具理由") -> None:
        body = ("[[legacy]]\n"
                f'session = "{sid}"\n'
                f'ledger_sha256 = "{digest}"\n'
                'signed_by = "fixture"\n')
        if why is not None:
            body += f'why = "{why}"\n'
        wl.write_text(body, encoding="utf-8")

    def test_whitelist_outside_repo_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._bad_session(Path(tmp))
            digest = hashlib.sha256(sess.ledger.path.read_bytes()).hexdigest()
            outside = Path(tempfile.mkdtemp(dir="/tmp"))
            self.addCleanup(shutil.rmtree, outside, ignore_errors=True)
            wl = outside / "legacy.toml"
            self._write_wl(wl, sess.dir.name, digest)
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(wl)}):
                problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("越界" in p for p in problems), problems)

    def test_whitelist_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._bad_session(Path(tmp))
            digest = hashlib.sha256(sess.ledger.path.read_bytes()).hexdigest()
            wldir = self._repo_tmp()
            real = wldir / "real.toml"
            self._write_wl(real, sess.dir.name, digest)
            link = wldir / "link.toml"
            link.symlink_to(real)
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(link)}):
                problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("软链" in p for p in problems), problems)

    def test_whitelist_missing_why_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._bad_session(Path(tmp))
            digest = hashlib.sha256(sess.ledger.path.read_bytes()).hexdigest()
            wl = self._repo_tmp() / "legacy.toml"
            self._write_wl(wl, sess.dir.name, digest, why=None)
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(wl)}):
                problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("why" in p for p in problems), problems)

    def test_whitelist_hit_logs_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._bad_session(Path(tmp))
            digest = hashlib.sha256(sess.ledger.path.read_bytes()).hexdigest()
            wl = self._repo_tmp() / "legacy.toml"
            self._write_wl(wl, sess.dir.name, digest)
            log = ctxmod.LEGACY_WHITELIST_LOG
            before = log.read_text(encoding="utf-8").splitlines() if log.is_file() else []
            with mock.patch.dict(os.environ,
                                 {ctxmod.LEGACY_WHITELIST_ENV: str(wl)}):
                self.assertEqual(ctxmod.verify_session(sess, self._budgets(eng)), [])
            after = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(after[:len(before)], before, "日志只许追加")
            self.assertGreater(len(after), len(before), "命中必须落一条")
            row = json.loads(after[-1])
            self.assertEqual(row["session"], sess.dir.name)
            self.assertEqual(row["ledger_sha256"], digest)
            self.assertIn("at_ledger_head", row, "时间由账本头代替，不写系统钟")


if __name__ == "__main__":
    unittest.main()
