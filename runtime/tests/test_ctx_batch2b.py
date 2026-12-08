"""批 2B：物件库「写入即登记／读取即核对」＋ `ctx@2` 的 HTTP body 面复核。

两件（批令）：
  一 `artifacts.put*` 落盘后立刻向库根 `.inode.ndjson` 追加
     `{"relative_path","dev","ino","sha256","event":"register"}` 一行——与法源侧
     装配器（`py/context_assembler.py::_load_inode_ledger`）逐字段兼容；
  二 `artifacts.get*` 读后核对 `(dev, ino)` 与内容 `sha256` 是否与登记一致，
     不一致即抛（不许静默返回）；未登记老物件按 `event:"legacy"` 补登记**一次**，
     并在 `get(meta=...)`／`self.last_legacy` 标 `legacy: true`；
  三 `verify_session` 对 `ctx@2`：每条 `context.assembled` 必须有同 `(actor,turn)`
     的 `model.rendered`，且 `body_ref` 取回后 sha256 == `body_hash`（对接批 2a）。

负例（每型必须红一次）：
  一 删 body 物件 → 红（重算不了）；
  二 改 body 一个字节 → 红（内容摘要对不上）；
  三 删 `model.rendered`（一条／全删）→ 红（body 面缺席）；
  四 put 后换 inode（同内容 os.replace）→ `get` 拒（TOFU 已根治）；
  五 legacy 补登记只准一次：第二次换 inode 即拒；
  六 正常 `ctx@2`（真渲染器）→ 绿；离线剧本演员（无 body 面）→ 不被误判红。
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RUNTIME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）

from sihruntime import context as ctxmod  # noqa: E402
from sihruntime import engine as engine_mod  # noqa: E402
from sihruntime import providers  # noqa: E402
from sihruntime.artifacts import ArtifactError, Artifacts  # noqa: E402
from sihruntime.canon import canonical_json  # noqa: E402
from sihruntime.engine import Engine  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import (  # noqa: E402
    ScriptedSelf, ScriptedVerifier, ScriptedWriter)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)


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
    """按原序重放账本并落回盘（哈希链自动重算）；mutate 返回 None 即删该事件。"""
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


def _rows(store: Artifacts) -> list[dict]:
    path = store.ledger_path
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _replace_same_bytes(path: Path, data: bytes) -> None:
    """同内容换 inode（temp + os.replace）：内容摘要不变、inode 必变。"""
    tmp = path.with_name(path.name + ".replacement")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class InodeRegister(unittest.TestCase):
    """契约一／二：put 即登记，get 即核对；legacy 只豁免一次。"""

    def test_put_registers_row_and_get_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Artifacts(Path(tmp) / "artifacts")
            digest = store.put({"a": 1, "b": "二字"})
            data = (store.root / f"{digest}.json").read_bytes()
            rows = _rows(store)
            self.assertEqual(len(rows), 1, rows)
            row = rows[0]
            self.assertEqual(row["relative_path"], f"{digest}.json")
            self.assertEqual(row["event"], "register")
            self.assertEqual(row["sha256"], hashlib.sha256(data).hexdigest())
            st = (store.root / f"{digest}.json").stat()
            self.assertEqual((row["dev"], row["ino"]), (st.st_dev, st.st_ino))
            meta: dict = {}
            self.assertEqual(store.get(digest, meta=meta), {"a": 1, "b": "二字"})
            self.assertFalse(meta["legacy"])
            self.assertFalse(store.last_legacy)
            # 同内容重复 put：不重写、不追加（账不长）
            self.assertEqual(store.put({"a": 1, "b": "二字"}), digest)
            self.assertEqual(len(_rows(store)), 1, "同内容重复写不许扩账")

    def test_get_rejects_new_inode_same_content(self):
        """put 后换 inode（同内容）→ get 拒：TOFU 已根治。"""
        with tempfile.TemporaryDirectory() as tmp:
            store = Artifacts(Path(tmp) / "artifacts")
            digest = store.put({"x": [1, 2, 3]})
            path = store.root / f"{digest}.json"
            before = path.stat().st_ino
            _replace_same_bytes(path, path.read_bytes())
            self.assertNotEqual(path.stat().st_ino, before, "夹具须真换 inode")
            with self.assertRaises(ArtifactError) as ctx:
                store.get(digest)
            self.assertIn("inode", str(ctx.exception))

    def test_get_rejects_byte_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Artifacts(Path(tmp) / "artifacts")
            digest = store.put({"text": "原文"})
            path = store.root / f"{digest}.json"
            path.write_text(path.read_text(encoding="utf-8").replace("原文", "改文"),
                            encoding="utf-8")
            with self.assertRaises(ArtifactError):
                store.get(digest)

    def test_legacy_registered_only_once(self):
        """未登记老物件补登记一次；第二次换 inode 即拒（amnesty 只有一次）。"""
        with tempfile.TemporaryDirectory() as tmp:
            store = Artifacts(Path(tmp) / "artifacts")
            store.root.mkdir(parents=True)
            obj = {"legacy": True}
            body = canonical_json(obj)
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
            path = store.root / f"{digest}.json"
            path.write_text(body, encoding="utf-8")          # 无登记（批 2B 之前落的盘）

            meta: dict = {}
            self.assertEqual(store.get(digest, meta=meta), obj)
            self.assertTrue(meta["legacy"])
            self.assertTrue(store.last_legacy)
            rows = _rows(store)
            self.assertEqual([r["event"] for r in rows], ["legacy"])
            self.assertEqual(store.legacy_hits, [f"{digest}.json"])

            # 第二次：同内容换 inode——豁免已用完，必须拒（不是再补一行 legacy）
            _replace_same_bytes(path, path.read_bytes())
            with self.assertRaises(ArtifactError) as ctx:
                store.get(digest)
            self.assertIn("inode", str(ctx.exception))
            self.assertEqual(len(_rows(store)), 1, "不许再补登记")

    def test_ledger_format_loadable_by_assembler(self):
        """登记账能被 `py/context_assembler.py::_load_inode_ledger` 直接读懂。"""
        with tempfile.TemporaryDirectory() as tmp:
            store = Artifacts(Path(tmp) / "artifacts")
            digest = store.put({"k": "v"})
            spec = importlib.util.spec_from_file_location(
                "sih_context_assembler_probe", PATHS.get("file_py_context_assembler_py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            by_path, by_inode = mod._load_inode_ledger(store.root)
            rel = f"{digest}.json"
            self.assertIn(rel, by_path)
            data = (store.root / rel).read_bytes()
            self.assertEqual(by_path[rel]["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(by_inode[by_path[rel]["ident"]], rel)

    def test_put_refuses_tampered_path(self):
        """同名不同内容＝库已损坏：put 拒写，不洗白。"""
        with tempfile.TemporaryDirectory() as tmp:
            store = Artifacts(Path(tmp) / "artifacts")
            digest = store.put({"n": 1})
            path = store.root / f"{digest}.json"
            path.write_text('{"n": 2}', encoding="utf-8")
            with self.assertRaises(ArtifactError):
                store.put({"n": 1})


class RecordingProvider:
    """真渲染器包在剧本演员外面：body 真渲染，行为仍确定性（不接网、不花钱）。"""

    name = "recording@1"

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


INNER = {"scripted-writer": ScriptedWriter, "scripted-verifier": ScriptedVerifier,
         "scripted-self": ScriptedSelf}


def _fake_make(name, **options):
    if name in INNER:
        return RecordingProvider(INNER[name]())
    raise providers.ProviderError(f"夹具不认的端口：{name}")


def _rendered(sess) -> list[dict]:
    return [e for e in sess.ledger.events if e["type"] == "model.rendered"]


def _ctx_events(sess) -> list[dict]:
    return [e for e in sess.ledger.events if e["type"] == "context.assembled"]


class BodyVerify(unittest.TestCase):
    """契约三：ctx@2 的每条 context.assembled 必须有可重算的 body 面。"""

    def _session(self, tmp: Path, record: bool = True):
        eng = Engine(tmp / "run", demo_src=_make_repo(tmp))
        if record:
            with mock.patch.object(engine_mod, "make_provider", _fake_make):
                sid = eng.create("修复 add 函数", arm="C", ctx=True)
        else:
            sid = eng.create("修复 add 函数", arm="C", ctx=True)
        return eng, eng.session(sid)

    def _budgets(self, eng) -> dict[str, int]:
        return {name: int(a["budget"]["tokens"]) for name, a in eng.agents.items()}

    # ---- 正例：真渲染器 + 正常一轮 → 绿 ----
    def test_ctx2_body_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._session(Path(tmp))
            rendered = _rendered(sess)
            self.assertTrue(rendered, "夹具没有 model.rendered 事件")
            self.assertEqual(len(rendered), len(_ctx_events(sess)),
                             "每条装配都要有一条配对 body 账")
            self.assertEqual(ctxmod.verify_session(sess, self._budgets(eng)), [])
            self.assertTrue(eng.replay(sess.dir.name)["ok"])

    # ---- 负例一：删 body 物件 → 红 ----
    def test_body_artifact_deleted_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._session(Path(tmp))
            ref = _rendered(sess)[0]["payload"]["body_ref"]
            (sess.artifacts.root / f"{ref}.json").unlink()
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("取不到原文" in x for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 负例二：改 body 一个字节 → 红 ----
    def test_body_one_char_change_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._session(Path(tmp))
            ref = _rendered(sess)[0]["payload"]["body_ref"]
            path = sess.artifacts.root / f"{ref}.json"
            text = path.read_text(encoding="utf-8")
            changed = text.replace("修复", "修改", 1)
            self.assertNotEqual(changed, text, "夹具须真改一个字符")
            path.write_text(changed, encoding="utf-8")
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("重算不符" in x or "取不到原文" in x or "哈希不符" in x
                                for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 负例三之一：删一条 model.rendered → 红 ----
    def test_single_rendered_event_deleted_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._session(Path(tmp))
            victim = _rendered(sess)[0]["payload"]
            key = (victim["actor"], victim["turn"])

            def mutate(ev):
                if ev["type"] == "model.rendered" and \
                        (ev["payload"].get("actor"), ev["payload"].get("turn")) == key:
                    return None
                return ev

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("缺配对的 model.rendered" in x for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 负例三之二：删光 model.rendered（body 物件还在）→ 红 ----
    def test_all_rendered_events_deleted_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._session(Path(tmp))
            self.assertTrue(_rendered(sess))

            def mutate(ev):
                return None if ev["type"] == "model.rendered" else ev

            _rewrite_ledger(sess, mutate)
            sess = eng.session(sess.dir.name)
            self.assertEqual(_rendered(sess), [])
            problems = ctxmod.verify_session(sess, self._budgets(eng))
            self.assertTrue(any("body 面被删" in x for x in problems), problems)
            self.assertFalse(eng.replay(sess.dir.name)["ok"])

    # ---- 离线面：剧本演员不发 body，不许被误判红 ----
    def test_scripted_session_without_body_not_false_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng, sess = self._session(Path(tmp), record=False)
            self.assertEqual(_rendered(sess), [], "剧本演员不该有 body 账")
            self.assertEqual(ctxmod.verify_session(sess, self._budgets(eng)), [])
            self.assertTrue(eng.replay(sess.dir.name)["ok"])


if __name__ == "__main__":
    unittest.main()
