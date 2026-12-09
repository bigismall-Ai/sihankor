#!/usr/bin/env python3
"""lawcov 页根接线考题（R130.3(2)）——页根只由法源给，直接起 lawcov 也拿得到。

钉住四件：
  一、旧路形态（read=legacy 且 write=legacy_only）⇒ 接线**静默**：不取、不注入、
      不报错（行为与修前逐字相同）；
  二、页账形态、环境无 `SIH_LEDGER_HOME` ⇒ 经注入件取**法源页根**并注入本进程读；
  三、页账形态、环境里另有一个**不一致**的 `SIH_LEDGER_HOME` ⇒ 明报红
      （单行 JSON reject、非零退出）——不许静默二选一；一致 ⇒ 无差别；
  四、端到端（子进程真跑 `python3 py/lawcov.py check`）：零 `SIH_LEDGER_*`、空 HOME
      沙箱、法源页根钉到沙箱克隆 ⇒ 读得到沙箱页并按覆盖出读数（签前红、签后绿、
      环境值不一致红）。

形态判据＝现行同一个解析器（page_ledger.policy.resolve_mode）；本件三态用
`_ledger_mode.mode_policy_doc` 把**带页账形态的法源件文档**注入唯一求值点的装载缝
（与钩子／正门同一条缝，不替身求值函数）。
沙箱全在临时目录，不碰生产（不读 `/Users/moc/.sih/`、不读生产页根）。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lawcov  # noqa: E402
from _ledger_mode import mode_policy_doc  # noqa: E402  装载缝口子（R126.1(b) 同缝）

ENV_KEYS = ("SIH_LEDGER_DB", "SIH_LEDGER_HOME", "SIH_PAGE_LEDGER",
            "SIH_PAGE_LEDGER_READ", "SIH_SIGNOFF_PAGE_LEDGER", "SIH_SIGNOFF_PAGE_READ",
            "SIH_LEDGER_WRITE_AUTHORIZED", "SIH_LEDGER_CUTOVER_AUTHORIZED",
            "SIH_LEDGER_WRITER_REHEARSAL", "SIH_LEDGER_MODE_SESSION")
LAW = REPO / "core" / "law" / "ledger-policy.toml"


def _expand(value: str, home: str) -> str:
    if value == "~":
        return home
    if value.startswith("~/"):
        return str(Path(home) / value[2:])
    return value


def _law_doc(*, read_mode, write_mode, home: str, page_root: str, db_path: str) -> dict:
    """仓内法源件的改形副本（模式＋生产对钉沙箱），装载即验后返回文档。"""
    from page_ledger import policy as page_policy
    text = LAW.read_text(encoding="utf-8")
    text = re.sub(r'(?m)^(\s*)read_mode\s*=.*$',
                  lambda m: f'{m.group(1)}read_mode  = "{read_mode}"', text)
    text = re.sub(r'(?m)^(\s*)write_mode\s*=.*$',
                  lambda m: f'{m.group(1)}write_mode = "{write_mode}"', text)
    text = re.sub(r'(?m)^(\s*)page_root\s*=.*$',
                  lambda m: f'{m.group(1)}page_root = "{page_root}"', text)
    text = re.sub(r'(?m)^(\s*)db_path\s*=.*$',
                  lambda m: f'{m.group(1)}db_path   = "{db_path}"', text)
    text = re.sub(r'(?m)^(\s*)home\s*=.*$',
                  lambda m: f'{m.group(1)}home      = "{home}"', text)
    # 法源自带一致性：[page.production].db_path 与 [db].default_path 须同路径
    text = re.sub(r'(?m)^(\s*)default_path\s*=.*$',
                  lambda m: f'{m.group(1)}default_path = "{_expand(db_path, home)}"', text)
    tmp = Path(tempfile.mkdtemp(prefix="lawcov-wiring-law-"))
    path = tmp / "law.toml"
    path.write_text(text, encoding="utf-8")
    doc = page_policy.load_policy(str(path))   # 装载即验（fail-closed）
    return doc


class WiringBase(unittest.TestCase):
    """沙箱：隔离环境（零 SIH_LEDGER_*）＋临时目录。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="lawcov-wiring-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = {k: os.environ.get(k) for k in ENV_KEYS}
        self.addCleanup(self._restore_env)
        for key in ENV_KEYS:
            os.environ.pop(key, None)

    def _restore_env(self) -> None:
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _sandbox_paths(self) -> dict:
        home = self.tmp / "sandbox"
        home.mkdir()
        return {"home": str(home),
                "page_root": str(home / "page"),
                "db_path": str(home / "db" / "ledger.sqlite")}


class WiringStateTests(WiringBase):
    """一、二、三：三态接线（进程内，装载缝注法源件文档）。"""

    def _wire(self, **kw) -> None:
        doc = _law_doc(home=kw.pop("home"), page_root=kw.pop("page_root"),
                       db_path=kw.pop("db_path"), **kw)
        with mode_policy_doc(doc):
            lawcov._wire_page_root()

    def test_legacy_form_is_silent(self) -> None:
        """旧路形态 ⇒ 静默：不注入、不报错（环境保持零 SIH_LEDGER_HOME）。"""
        p = self._sandbox_paths()
        self._wire(read_mode="legacy", write_mode="legacy_only", **p)
        self.assertIsNone(os.environ.get("SIH_LEDGER_HOME"))

    def test_page_form_without_env_injects_law_root(self) -> None:
        """页账形态、环境无页根 ⇒ 注入法源页根（按声明 home 展开的值）。"""
        p = self._sandbox_paths()
        self._wire(read_mode="page_ledger", write_mode="page_ledger_only", **p)
        self.assertEqual(os.environ.get("SIH_LEDGER_HOME"), p["page_root"])

    def test_page_form_with_consistent_env_is_accepted(self) -> None:
        """页账形态、环境值与法源一致 ⇒ 无差别（不报红）。"""
        p = self._sandbox_paths()
        Path(p["page_root"]).mkdir(parents=True)
        os.environ["SIH_LEDGER_HOME"] = p["page_root"]
        self._wire(read_mode="page_ledger", write_mode="page_ledger_only", **p)
        self.assertEqual(os.environ.get("SIH_LEDGER_HOME"), p["page_root"])

    def test_page_form_with_inconsistent_env_is_red(self) -> None:
        """页账形态、环境值与法源不一致 ⇒ 明报红（LawcovError → reject 退 1）。"""
        p = self._sandbox_paths()
        os.environ["SIH_LEDGER_HOME"] = str(self.tmp / "elsewhere")
        with self.assertRaises(lawcov.LawcovError) as ctx:
            self._wire(read_mode="page_ledger", write_mode="page_ledger_only", **p)
        self.assertIn("不一致", str(ctx.exception))
        # 红时不注入：环境里那个不一致值保持原样（不被悄悄改写）。
        self.assertEqual(os.environ["SIH_LEDGER_HOME"], str(self.tmp / "elsewhere"))

    def test_page_form_without_production_is_red(self) -> None:
        """页账形态下页根取不到 ⇒ 明报红（不退旧面）。"""
        p = self._sandbox_paths()
        doc = _law_doc(read_mode="page_ledger", write_mode="page_ledger_only", **p)
        doc["page"].pop("production")
        with mode_policy_doc(doc):
            with self.assertRaises(lawcov.LawcovError) as ctx:
                lawcov._wire_page_root()
        self.assertIn("页根取不到", str(ctx.exception))


class SandboxE2ETests(WiringBase):
    """四：端到端——子进程真跑 `python3 py/lawcov.py check`（零 SIH_LEDGER_*）。

    做法：沙箱＝真 git 检出（仓内 py/core 的一份拷贝，含 lawcov 与签收件本体），
    两笔提交（base→flip 改政策件）；法源件工作树改形钉页账形态＋生产对指沙箱
    （未提交——lawcov 的模式判读读工作树法源，覆盖分析读 git 提交，两边各取所需）；
    页账初始化（init→建库→migrate genesis）；给 flip 的变更造包并按页账形态正常签
    （页根显式给＝沙箱页根、写授权旗显式给——sign 自身无注入件，页根走环境）；
    然后 lawcov 子进程在**零 SIH_LEDGER_*、空 HOME** 下跑：页根由接线经注入件取法源值
    ＝沙箱页根 ⇒ 签前红点名 flip、签后 0 红、环境值不一致 reject。

    演练身份登记（夹具专用，与工单 ③ 同法）：实时 human/retract 的签署人归因规则
    （py/page_ledger/migrate_signoffs.py 的 `_attribute`）只认 moc／ZCode／别名——
    沙箱夹具在**提交前**给 `_attribute` 登记一支 `sim-` 前缀演练身份（明标演练签，
    生产仓内代码不含此支）、并在沙箱法源件 `[page]` 的 by_names／human_names 里
    登记同名身份（页模型 by∈human_names 判据照走）。沙箱是一次性夹具，零生产接触。
    """

    def _sh(self, args, cwd, env_extra=None, check=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith("SIH_LEDGER_")}
        env.update({"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                    "HOME": str(self.tmp / "home"), "TMPDIR": str(self.tmp),
                    "PYTHONDONTWRITEBYTECODE": "1", "GIT_OPTIONAL_LOCKS": "0",
                    "PYTHONPATH": "py"})     # 沙箱仓自己的 py（cwd＝沙箱仓根）
        (self.tmp / "home").mkdir(exist_ok=True)
        env.update(env_extra or {})
        proc = subprocess.run(args, cwd=str(cwd), env=env,
                              capture_output=True, text=True)
        if check and proc.returncode != 0:
            raise AssertionError(
                f"沙箱步骤失败：{' '.join(map(str, args))}\nrc={proc.returncode}\n"
                f"stdout={proc.stdout[-600:]}\nstderr={proc.stderr[-600:]}")
        return proc

    def _build_sandbox(self) -> dict:
        s = self.tmp / "repo"
        s.mkdir()
        shutil.copytree(REPO / "py", s / "py",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(REPO / "core", s / "core",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self._register_rehearsal_identity(s)
        self._sh(["git", "init", "-q"], s)
        self._sh(["git", "config", "user.name", "sim-e2e"], s)
        self._sh(["git", "config", "user.email", "sim-e2e@localhost"], s)
        self._sh(["git", "add", "py", "core"], s)
        self._sh(["git", "commit", "-q", "-m", "base"], s)
        base = self._sh(["git", "rev-parse", "HEAD"], s).stdout.strip()
        law = s / "core" / "law" / "ledger-policy.toml"
        law.write_text(law.read_text(encoding="utf-8")
                       + "\n# sim-e2e flip line（政策变更：盖的必须是这一笔内容）\n",
                       encoding="utf-8")
        self._sh(["git", "add", "core/law/ledger-policy.toml"], s)
        self._sh(["git", "commit", "-q", "-m", "flip"], s)
        flip = self._sh(["git", "rev-parse", "HEAD"], s).stdout.strip()
        return {"repo": s, "base": base, "flip": flip}

    def _register_rehearsal_identity(self, s: Path) -> None:
        """夹具专用：给沙箱的 `_attribute` 登记一支 sim- 前缀演练身份（生产仓不含此支）。

        改法与工单 ③ 同一性质（只改一次性沙箱里的件）：实时 human／retract 分支
        各加一支 `sim-` 前缀 → by=签署人、via=signoff（明标演练签）；锚不唯一即拒。
        """
        target = s / "py" / "page_ledger" / "migrate_signoffs.py"
        text = target.read_text(encoding="utf-8")
        human_anchor = (
            '        if signer == "moc":\n'
            '            out["by"], out["via"] = "moc", VIA_SIGNOFF\n'
            '        elif _is_agent_recorded(signer):\n'
            '            out["by"], out["via"] = "moc", LEGACY_AGENT_VIA\n'
            '            if row["kind"] == "signoff_rejected" or retracted:')
        human_patched = (
            '        if isinstance(signer, str) and signer.startswith("sim-"):\n'
            '            # 演练身份登记（R130.3 次序演练夹具专用：sim- 前缀＝明标演练签；\n'
            '            # 生产仓内代码不含本支——见仓内原版 _attribute）\n'
            '            out["by"], out["via"] = signer, VIA_SIGNOFF\n'
            '        elif signer == "moc":\n'
            '            out["by"], out["via"] = "moc", VIA_SIGNOFF\n'
            '        elif _is_agent_recorded(signer):\n'
            '            out["by"], out["via"] = "moc", LEGACY_AGENT_VIA\n'
            '            if row["kind"] == "signoff_rejected" or retracted:')
        self.assertEqual(text.count(human_anchor), 1, "human 锚不唯一，夹具停")
        text = text.replace(human_anchor, human_patched)
        retract_anchor = (
            '        if _is_agent_recorded(signer):\n'
            '            out["by"], out["via"] = "moc", LEGACY_AGENT_VIA\n'
            '            out["legacy_basis"] = LEGACY_BASIS_UNVERIFIED\n'
            '        elif signer == "moc":\n'
            '            out["by"], out["via"] = "moc", VIA_SIGNOFF\n'
            '        else:\n'
            '            raise PageLedgerError(\n'
            '                f"第 {line_no} 行 retract 事件 signer 不在归因规则内：{signer!r}")')
        retract_patched = (
            '        if isinstance(signer, str) and signer.startswith("sim-"):\n'
            '            out["by"], out["via"] = signer, VIA_SIGNOFF   # 演练身份（夹具专用）\n'
            '        elif _is_agent_recorded(signer):\n'
            '            out["by"], out["via"] = "moc", LEGACY_AGENT_VIA\n'
            '            out["legacy_basis"] = LEGACY_BASIS_UNVERIFIED\n'
            '        elif signer == "moc":\n'
            '            out["by"], out["via"] = "moc", VIA_SIGNOFF\n'
            '        else:\n'
            '            raise PageLedgerError(\n'
            '                f"第 {line_no} 行 retract 事件 signer 不在归因规则内：{signer!r}")')
        self.assertEqual(text.count(retract_anchor), 1, "retract 锚不唯一，夹具停")
        text = text.replace(retract_anchor, retract_patched)
        target.write_text(text, encoding="utf-8")

    def _pin_law(self, s: Path) -> None:
        """法源件工作树改形：页账形态＋生产对三处一起指沙箱（法源自带一致性校验）。"""
        page = self.tmp / "page"
        db = self.tmp / "db" / "ledger.sqlite"
        law = s / "core" / "law" / "ledger-policy.toml"
        text = law.read_text(encoding="utf-8")
        text = re.sub(r'(?m)^(\s*)read_mode\s*=.*$',
                      lambda m: f'{m.group(1)}read_mode  = "page_ledger"', text)
        text = re.sub(r'(?m)^(\s*)write_mode\s*=.*$',
                      lambda m: f'{m.group(1)}write_mode = "page_ledger_only"', text)
        text = re.sub(r'(?m)^(\s*)page_root\s*=.*$',
                      lambda m: f'{m.group(1)}page_root = "{page}"', text)
        text = re.sub(r'(?m)^(\s*)db_path\s*=.*$',
                      lambda m: f'{m.group(1)}db_path   = "{db}"', text)
        text = re.sub(r'(?m)^(\s*)home\s*=.*$',
                      lambda m: f'{m.group(1)}home      = "{self.tmp}"', text)
        text = re.sub(r'(?m)^(\s*)default_path\s*=.*$',
                      lambda m: f'{m.group(1)}default_path = "{db}"', text)
        # 演练身份进法源名单（页模型判据 by∈by_names／human_names 照走，不绕）
        self.assertEqual(text.count('by_names = ["moc"'), 1, "by_names 锚不唯一，夹具停")
        self.assertEqual(text.count('human_names = ["moc"]'), 1, "human_names 锚不唯一，夹具停")
        text = text.replace('by_names = ["moc"', 'by_names = ["moc","sim-e2e"', 1)
        text = text.replace('human_names = ["moc"]', 'human_names = ["moc","sim-e2e"]', 1)
        law.write_text(text, encoding="utf-8")

    def _lawcov(self, s: Path, base: str, env_extra=None):
        proc = self._sh([sys.executable, "py/lawcov.py", "check", "--base", base],
                        s, env_extra=env_extra, check=False)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        payload = json.loads(lines[-1]) if lines else {}
        return proc.returncode, payload, proc.stdout

    def test_window_subcommand_lists_per_commit_changes(self) -> None:
        """R130.3(8)：`lawcov.py window <起点> <终点>` 逐笔列变更项（造包的机械取法）。"""
        s = self._build_sandbox()
        proc = self._sh([sys.executable, "py/lawcov.py", "window",
                         s["base"], s["flip"]], s["repo"])
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        payload = json.loads(lines[-1])
        self.assertEqual(payload.get("status"), "ok", payload)
        commits = payload["detail"]["commits"]
        self.assertEqual(len(commits), 1, "窗口内应只有 flip 一笔带变更项")
        self.assertEqual(commits[0]["commit"], s["flip"])
        items = commits[0]["changes"]
        policy_items = [x for x in items
                        if x["fact_id"] == "policy:core/law/ledger-policy.toml"]
        self.assertEqual(len(policy_items), 1, items)
        entry = policy_items[0]
        import hashlib
        parent_text = self._sh(["git", "show", f"{s['base']}:core/law/ledger-policy.toml"],
                               s["repo"]).stdout.encode("utf-8")
        flip_text = self._sh(["git", "show", f"{s['flip']}:core/law/ledger-policy.toml"],
                             s["repo"]).stdout.encode("utf-8")
        self.assertEqual(entry.get("before_sha"),
                         hashlib.sha256(parent_text).hexdigest())
        self.assertEqual(entry.get("after_sha"),
                         hashlib.sha256(flip_text).hexdigest())
        # window 出的是**原始项**（带 detail；经 _hash_bearing_change 才得 detail 摘要
        # ——摘要在造包面由公开函数算，取数面不越权）。
        pd = (entry.get("detail") or {}).get("policy_changed") or {}
        self.assertEqual(pd.get("before"), entry.get("before_sha"))
        self.assertEqual(pd.get("after"), entry.get("after_sha"))

    def test_window_root_commit_in_range_fails_closed(self) -> None:
        """R145-D①：窗口内含无父提交（根提交）⇒ 单行 JSON reject，不裸崩。"""
        s = self._build_sandbox()
        # 造第二棵根（orphan）并并入 ⇒ base..flip 窗口里出现无父提交
        self._sh(["git", "checkout", "-q", "--orphan", "orphan-line"], s["repo"])
        self._sh(["git", "rm", "-rq", "--cached", "."], s["repo"])
        (s["repo"] / "orphan.txt").write_text("orphan root\n", encoding="utf-8")
        # 孤儿根也改一个法源件（否则被 window 的法源面路径过滤掉，触发不了）
        (s["repo"] / "core" / "law" / "terms.toml").write_text(
            "# orphan-root terms\n", encoding="utf-8")
        self._sh(["git", "add", "orphan.txt", "core/law/terms.toml"], s["repo"])
        self._sh(["git", "commit", "-q", "-m", "orphan root"], s["repo"])
        orphan_root = self._sh(["git", "rev-parse", "HEAD"], s["repo"]).stdout.strip()
        self._sh(["git", "checkout", "-q", "-f", "--detach", s["flip"]], s["repo"])
        self._sh(["git", "-c", "user.name=sim-e2e", "-c", "user.email=sim-e2e@localhost",
                  "merge", "-q", "--allow-unrelated-histories", "-X", "ours",
                  orphan_root], s["repo"])
        merged = self._sh(["git", "rev-parse", "HEAD"], s["repo"]).stdout.strip()
        proc = self._sh([sys.executable, "py/lawcov.py", "window", s["base"], merged],
                        s["repo"], check=False)
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        payload = json.loads(lines[-1]) if lines else {}
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(payload.get("status"), "reject", payload)
        self.assertIn("无父提交", str(payload.get("detail")), payload)

    def test_e2e_page_root_wired_from_law_source(self) -> None:
        s = self._build_sandbox()
        self._pin_law(s["repo"])
        page = self.tmp / "page"
        db = self.tmp / "db" / "ledger.sqlite"
        db.parent.mkdir(parents=True, exist_ok=True)
        # 页账初始化：init → 旧库建表 → migrate（genesis 锚；带 CUTOVER 旗）
        self._sh([sys.executable, "-m", "page_ledger.cli", "init", "--root", str(page)],
                 s["repo"])
        self._sh([sys.executable, "-c",
                  "import sqlite3,sys;sys.path.insert(0,'py');import ledgerdb;"
                  f"sqlite3.connect('{db}').close();"          # 先落一个空库文件
                  f"c=ledgerdb.connect('{db}',ledgerdb.load_policy());"
                  "ledgerdb.init_db(c);c.close()"], s["repo"],
                 env_extra={"SIH_LEDGER_WRITE_AUTHORIZED": "1"})
        self._sh([sys.executable, "-m", "page_ledger.cli", "migrate",
                  "--db", str(db), "--root", str(page),
                  "--archive", str(self.tmp / "archive.ndjson")],
                 s["repo"], env_extra={"SIH_LEDGER_CUTOVER_AUTHORIZED": "1",
                                       "SIH_LEDGER_WRITE_AUTHORIZED": "1"})
        # 给 flip 的变更造包（窗口＝base→flip，用沙箱自己的 lawcov.snapshot 现算快照，
        # 变更项内容摘要与覆盖门现算逐字同源）
        proc = self._sh([sys.executable, "-c",
                         "import sys;sys.path.insert(0,'py');"
                         "import lawcov, signoff;"
                         "before = lawcov.snapshot(sys.argv[1]);"
                         "after = lawcov.snapshot(sys.argv[2]);"
                         "pol = signoff.load_policy();"
                         "cls = signoff.classify(before, after, pol);"
                         "packet = signoff.build_packet(before, after, cls, pol);"
                         "signoff.write_packet_file(packet, 'sim-e2e-pageroot', pol);"
                         "print(packet['packet_hash'])",
                         s["base"], s["flip"]], s["repo"])
        packet_hash = proc.stdout.strip().splitlines()[-1]
        self.assertTrue(packet_hash.startswith("ph:"), packet_hash)

        # 签前：lawcov 零旗子进程 ⇒ 页根经注入件取法源值（沙箱页根），flip 无签 ⇒ 红
        code, payload, out = self._lawcov(s["repo"], s["base"])
        self.assertEqual(code, 1, out)
        self.assertEqual(payload.get("status"), "reject", out)
        self.assertEqual(payload["detail"]["red_commits"], [s["flip"]], out)
        self.assertNotIn("无页根", out, "页根应经注入件取到，不许报缺页根")

        # 按页账形态正常签（页根显式给＝沙箱页根、写授权旗显式给；零其余旗）
        proc = self._sh([sys.executable, "py/signoff.py", "sign", packet_hash,
                         "--by", "sim-e2e",
                         "--reason", "明标演练签（R130.3(2) 端到端考题，非真人签）"],
                        s["repo"], env_extra={"SIH_LEDGER_HOME": str(page),
                                              "SIH_LEDGER_WRITE_AUTHORIZED": "1"})
        self.assertIn('"status": "ok"', proc.stdout, proc.stdout[-400:])
        self.assertIn("human_signed", proc.stdout, proc.stdout[-400:])

        # 签后：lawcov 零旗子进程 ⇒ 沙箱页读得到、按内容覆盖 ⇒ 0 红
        code, payload, out = self._lawcov(s["repo"], s["base"])
        self.assertEqual(code, 0, out)
        self.assertEqual(payload.get("status"), "ok", out)
        self.assertEqual(payload["detail"]["red_commits"], [], out)
        self.assertNotIn("无页根", out)

        # 环境里另有一个不一致的页根 ⇒ 单行 JSON reject、非零退出
        code, payload, out = self._lawcov(
            s["repo"], s["base"], env_extra={"SIH_LEDGER_HOME": str(self.tmp / "nope")})
        self.assertEqual(code, 1, out)
        self.assertEqual(payload.get("status"), "reject", out)
        self.assertIn("不一致", out + payload.get("detail", {}).get("error", ""))


if __name__ == "__main__":
    unittest.main()
