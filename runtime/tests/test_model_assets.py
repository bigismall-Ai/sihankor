"""模型资产入仓批（model-assets）——考题先写后码（铁律七）：先落考题、跑红，再写实现。

五组考题＋两处钉面（照施工图 experiments/exp-model-assets-SPEC.md）：

  ① 仓外绝对路径→装载拒载点名（造绝对路径配置/env 负例——env 与接入件两级各一）；
  ② 指纹不符（篡改一件的 sha 或内容）→桥装载拒＋verify 红点名；
  ③ 大件不在 git：git status --porcelain 对 models/ 零输出（.gitignore 生效）；
  ④ 小件在 git：git ls-files models/ 恰列白名单件（与清单 in_git 集对表）；
  ⑤ 缺件→verify 红点名缺哪件（＋桥面装载拒）。

另钉三面：真法源件自洽（core/law/model-assets.toml 结构／大小界／动作闭集现读，
代码零闭集字面量）；py 面 runner 守卫（仓外绝对路径 env→退出码 3＋stderr 点名）；
`sih models` CLI（list／verify 两档；verify 全量对表红点名）。

金标⑥（迁移后 20 题闸读数与迁移前闸账逐字节同）是验收实跑面，不进本考卷——
照施工图验收节由 `runtime/bin/sih bench gate` 全量重跑对 diff。

跑法：cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests -p 'test_model_assets.py'
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(RUNTIME))

from bench import local_bridges as bridges_mod       # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from bench import model_assets as ma                 # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

#: 真法源件落点（判据住数据件——结构／大小界／动作闭集全现读）。
LAW_PATH = PATHS.get("core_law") / "model-assets.toml"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class _CapStderr:
    """stderr 捕获小工具（拒载点名走 stderr，不污 stdout 末行 JSON）。"""

    def __init__(self):
        import contextlib
        import io
        self.buf = io.StringIO()
        self._ctx = contextlib.redirect_stderr(self.buf)
        self.text = ""

    def __enter__(self):
        self._ctx.__enter__()
        return self

    def __exit__(self, *exc):
        self._ctx.__exit__(*exc)
        self.text = self.buf.getvalue()
        return False


# ══════════════════════════════════════════════════════════════════════
# 夹具：微型 models 根＋微缩清单（考卷不依赖真 500MB 大件在盘——便携面）
# ══════════════════════════════════════════════════════════════════════

MINI_LAW = """\
# 微缩清单（考卷夹具）：两件小塔件＋一件填卡件——结构与真件同构。
[model]
root_env = "SIH_MODELS_ROOT"
git_max_bytes = 1024
git_suffixes = [".onnx", ".txt", ".py"]

[guard]
absent_value = "指纹不符"

[verify]
statuses = ["ok", "缺件", "指纹不符"]
ok = "ok"
missing = "缺件"
mismatch = "指纹不符"

[kind]
names = ["file", "dir"]

[faces]
tower = ["tower_onnx", "tower_tok"]
fill = ["fill_wiring", "fill_server", "tower_tok"]

[[asset]]
role = "tower_onnx"
kind = "file"
path = "models/tower/mini-tower.onnx"
bytes = {bytes_onnx}
sha256 = "{sha_onnx}"
in_git = false
frozen = "考卷夹具"
tag = ""

[[asset]]
role = "tower_tok"
kind = "file"
path = "models/fill/mini-pkg/wiring/assets/vocab/vocab.txt"
bytes = {bytes_vocab}
sha256 = "{sha_vocab}"
in_git = true
frozen = "考卷夹具"
tag = ""

[[asset]]
role = "fill_wiring"
kind = "dir"
path = "models/fill/mini-pkg/wiring"
in_git = false
frozen = "考卷夹具"
tag = ""

[[asset]]
role = "fill_server"
kind = "file"
path = "models/fill/mini-pkg/wiring/fill_ort_server.py"
bytes = {bytes_server}
sha256 = "{sha_server}"
in_git = true
frozen = "考卷夹具"
tag = ""
"""


def _build_mini_root(base: Path) -> Path:
    """造微型 models 根（真文件＋清单指纹逐件对应）；返回根目录。"""
    root = base / "root"
    pkg = root / "models" / "fill" / "mini-pkg" / "wiring"
    (pkg / "assets" / "vocab").mkdir(parents=True)
    (root / "models" / "tower").mkdir(parents=True)
    (root / "models" / "tower" / "mini-tower.onnx").write_bytes(b"MINI-TOWER-ONNX" * 4)
    (pkg / "assets" / "vocab" / "vocab.txt").write_text("[PAD]\n[CLS]\n", encoding="utf-8")
    (pkg / "fill_ort_server.py").write_text("# mini fill server\n", encoding="utf-8")
    onnx = root / "models" / "tower" / "mini-tower.onnx"
    vocab = pkg / "assets" / "vocab" / "vocab.txt"
    server = pkg / "fill_ort_server.py"
    law = base / "model-assets.toml"
    law.write_text(MINI_LAW.format(
        bytes_onnx=onnx.stat().st_size, sha_onnx=_sha(onnx),
        bytes_vocab=vocab.stat().st_size, sha_vocab=_sha(vocab),
        bytes_server=server.stat().st_size, sha_server=_sha(server),
    ), encoding="utf-8")
    return root


def _bridge_cfg(law_path: Path) -> dict:
    """塔桥配置（法源 [bridge] 同构——models 段指微缩清单）。"""
    return {
        "tower_runner": "py/chat_tower_runner.py",
        "tower_python_env": "SIH_TOWER_PYTHON",
        "tower_python_default": sys.executable,   # 解释器在场——装载校验面才可达
        "tower_read_timeout": 5,
        "keys_rel": ".sih/keys.toml",
        "tower_files": {"env_onnx": "SIH_CHAT_TOWER_ONNX",
                        "env_vocab": "SIH_CHAT_TOWER_VOCAB",
                        "section": "chat-tower", "onnx": "tower_onnx", "vocab": "tower_tok"},
        "models": {"assets_law": str(law_path), "tower_face": "tower"},
    }


def _fill_cfg(law_path: Path) -> dict:
    """填卡桥配置（法源 [bridge] 同构）。"""
    return {
        "fill_runner": "py/chat_fill_runner.py",
        "fill_python_env": "SIH_CHAT_FILL_PYTHON",
        "fill_python_default": sys.executable,    # 解释器在场——装载校验面才可达
        "fill_read_timeout": 5,
        "keys_rel": ".sih/keys.toml",
        "fill_files": {"env_wiring": "SIH_CHAT_FILL_WIRING",
                       "section": "chat-fill", "wiring": "fill_wiring"},
        "models": {"assets_law": str(law_path), "fill_face": "fill"},
    }


# ══════════════════════════════════════════════════════════════════════
# 真法源件自洽面（结构／大小界／动作闭集住数据件；代码零闭集字面量）
# ══════════════════════════════════════════════════════════════════════

class TestRealLawCoherent(unittest.TestCase):
    """真清单装载＋自洽：角色唯一／路径仓内相对／大小界与 in_git 对表。"""

    def test_loads_with_closed_sets(self):
        law = ma.load_law(LAW_PATH)
        self.assertTrue(law["statuses"])
        self.assertTrue(law["faces"])
        self.assertGreater(len(law["assets"]), 5)

    def test_paths_repo_relative_and_roles_unique(self):
        law = ma.load_law(LAW_PATH)
        roles = [a["role"] for a in law["assets"]]
        self.assertEqual(len(roles), len(set(roles)))
        for asset in law["assets"]:
            rel = asset["path"]
            self.assertFalse(Path(rel).is_absolute(), rel)
            self.assertNotIn("..", Path(rel).parts, rel)

    def test_git_bound_respected(self):
        """大小界住法源：bytes 越界的件 in_git 必须 false；in_git 件后缀在闭集内。"""
        law = ma.load_law(LAW_PATH)
        for asset in law["assets"]:
            if asset["kind"] == "dir":
                self.assertFalse(asset["in_git"], asset["role"])
                continue
            if asset["bytes"] > law["git_max_bytes"]:
                self.assertFalse(asset["in_git"], asset["role"])
            if asset["in_git"]:
                self.assertTrue(any(asset["path"].endswith(sfx)
                                    for sfx in law["git_suffixes"]), asset["path"])

    def test_faces_cover_file_assets(self):
        """消费面角色都能在清单里找到（面→角色→件三线对齐）。"""
        law = ma.load_law(LAW_PATH)
        roles = {a["role"] for a in law["assets"]}
        for face, face_roles in law["faces"].items():
            for role in face_roles:
                self.assertIn(role, roles, f"face {face} 的角色 {role} 不在清单")


# ══════════════════════════════════════════════════════════════════════
# 考题①：仓外绝对路径→装载拒载点名
# ══════════════════════════════════════════════════════════════════════

class TestAbsoluteOutsideRootRefused(unittest.TestCase):
    """env／接入件给出仓外绝对路径→桥装载拒（缺席值「指纹不符」）＋stderr 点名。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = _build_mini_root(self.base)
        self.law_path = self.base / "model-assets.toml"

    def tearDown(self):
        self._tmp.cleanup()

    def test_env_absolute_outside_refused_named(self):
        cfg = _bridge_cfg(self.law_path)
        env = {"SIH_MODELS_ROOT": str(self.root),
               "SIH_CHAT_TOWER_ONNX": "/etc/hosts",          # 仓外绝对路径（负例）
               "SIH_CHAT_TOWER_VOCAB": "models/fill/mini-pkg/wiring/assets/vocab/vocab.txt"}
        bridge = bridges_mod.TowerLinkBridge(cfg, env=env)
        with _CapStderr() as cap:
            with self.assertRaises(bridges_mod.BridgeAbsent) as ctx:
                bridge.scores([("a", "b")])
        self.assertIn("指纹不符", str(ctx.exception))          # 缺席闭集扩值
        self.assertIn("/etc/hosts", cap.text)                 # 拒载点名

    def test_keys_absolute_outside_refused_named(self):
        keys = self.base / "keys.toml"
        keys.write_text(
            '[chat-tower]\nvendor = "Local"\nprotocol = "local-runner"\n'
            'files = { tower_onnx = "/Users/elsewhere/tower.onnx", '
            'tower_tok = "models/fill/mini-pkg/wiring/assets/vocab/vocab.txt" }\n',
            encoding="utf-8")
        cfg = _bridge_cfg(self.law_path)
        cfg["keys_rel"] = str(keys)
        env = {"SIH_MODELS_ROOT": str(self.root)}
        bridge = bridges_mod.TowerLinkBridge(cfg, env=env)
        with _CapStderr() as cap:
            with self.assertRaises(bridges_mod.BridgeAbsent) as ctx:
                bridge.scores([("a", "b")])
        self.assertIn("指纹不符", str(ctx.exception))
        self.assertIn("/Users/elsewhere/tower.onnx", cap.text)

    def test_absolute_under_root_allowed_by_resolver(self):
        """根下绝对路径（SIH_MODELS_ROOT 前缀形）不拒——多 worktree 共享面。"""
        law = ma.load_law(self.law_path)
        resolved, refusal = ma.resolve_asset(
            law, "tower_onnx",
            raw=str(self.root / "models" / "tower" / "mini-tower.onnx"),
            root=self.root)
        self.assertIsNone(refusal)
        self.assertEqual(resolved, self.root / "models" / "tower" / "mini-tower.onnx")


# ══════════════════════════════════════════════════════════════════════
# 考题②：指纹不符（篡改 sha 或内容）→桥装载拒＋verify 红点名
# ══════════════════════════════════════════════════════════════════════

class TestFingerprintMismatch(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = _build_mini_root(self.base)
        self.law_path = self.base / "model-assets.toml"

    def tearDown(self):
        self._tmp.cleanup()

    def test_tampered_content_bridge_refuses(self):
        # 篡改内容（同路径换字节）：塔件被改→桥装载拒（缺席值「指纹不符」）
        tower = self.root / "models" / "tower" / "mini-tower.onnx"
        tower.write_bytes(b"TAMPERED-BYTES" * 4)
        cfg = _bridge_cfg(self.law_path)
        env = {"SIH_MODELS_ROOT": str(self.root)}
        bridge = bridges_mod.TowerLinkBridge(cfg, env=env)
        with _CapStderr() as cap:
            with self.assertRaises(bridges_mod.BridgeAbsent) as ctx:
                bridge.scores([("a", "b")])
        self.assertIn("指纹不符", str(ctx.exception))
        self.assertIn("tower_onnx", cap.text)                  # 点名哪件

    def test_tampered_manifest_sha_bridge_refuses(self):
        # 篡改清单 sha（内容不动·sha 换成别的合法 hex）：装载自洽过、指纹校验红→桥装载拒
        import re
        text = self.law_path.read_text(encoding="utf-8")
        text2 = re.sub(r'sha256 = "([0-9a-f]{64})"',
                       lambda m: 'sha256 = "' + ("0" if m.group(1)[0] != "0" else "1") * 64 + '"',
                       text, count=1)
        self.assertNotEqual(text, text2)
        self.law_path.write_text(text2, encoding="utf-8")
        cfg = _bridge_cfg(self.law_path)
        env = {"SIH_MODELS_ROOT": str(self.root)}
        bridge = bridges_mod.TowerLinkBridge(cfg, env=env)
        with _CapStderr() as cap:
            with self.assertRaises(bridges_mod.BridgeAbsent) as ctx:
                bridge.scores([("a", "b")])
        self.assertIn("指纹不符", str(ctx.exception))
        self.assertIn("tower_onnx", cap.text)

    def test_verify_red_names_mismatched_role(self):
        tower = self.root / "models" / "tower" / "mini-tower.onnx"
        tower.write_bytes(b"TAMPERED-BYTES" * 4)
        law = ma.load_law(self.law_path)
        rows = ma.verify_all(law, root=self.root)
        bad = {r["role"]: r for r in rows if r["status"] != "ok"}
        self.assertEqual(set(bad), {"tower_onnx"})
        self.assertEqual(bad["tower_onnx"]["status"], "指纹不符")

    def test_fill_face_tamper_refuses_fill_bridge(self):
        server = self.root / "models" / "fill" / "mini-pkg" / "wiring" / "fill_ort_server.py"
        server.write_text("# tampered\n", encoding="utf-8")
        cfg = _fill_cfg(self.law_path)
        env = {"SIH_MODELS_ROOT": str(self.root)}
        bridge = bridges_mod.FillCardBridge(cfg, env=env)
        with _CapStderr() as cap:
            with self.assertRaises(bridges_mod.BridgeAbsent) as ctx:
                bridge.generate("prompt")
        self.assertIn("指纹不符", str(ctx.exception))
        self.assertIn("fill_server", cap.text)


# ══════════════════════════════════════════════════════════════════════
# 考题⑤：缺件→verify 红点名缺哪件（＋桥面装载拒）
# ══════════════════════════════════════════════════════════════════════

class TestMissingAsset(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = _build_mini_root(self.base)
        self.law_path = self.base / "model-assets.toml"

    def tearDown(self):
        self._tmp.cleanup()

    def test_verify_red_names_missing_role(self):
        vocab = self.root / "models" / "fill" / "mini-pkg" / "wiring" / "assets" / "vocab" / "vocab.txt"
        vocab.unlink()
        law = ma.load_law(self.law_path)
        rows = ma.verify_all(law, root=self.root)
        bad = {r["role"]: r for r in rows if r["status"] != "ok"}
        # 词表缺件＋其所在目录件连带点名（目录缺成员＝缺件）
        self.assertEqual(set(bad), {"tower_tok", "fill_wiring"})
        self.assertEqual(bad["tower_tok"]["status"], "缺件")
        self.assertEqual(bad["fill_wiring"]["status"], "缺件")

    def test_missing_member_refuses_fill_bridge(self):
        server = self.root / "models" / "fill" / "mini-pkg" / "wiring" / "fill_ort_server.py"
        server.unlink()
        cfg = _fill_cfg(self.law_path)
        env = {"SIH_MODELS_ROOT": str(self.root)}
        bridge = bridges_mod.FillCardBridge(cfg, env=env)
        with self.assertRaises(bridges_mod.BridgeAbsent) as ctx:
            bridge.generate("prompt")
        self.assertIn("指纹不符", str(ctx.exception))

    def test_dir_asset_missing_face_refused(self):
        wiring = self.root / "models" / "fill" / "mini-pkg" / "wiring"
        server = wiring / "fill_ort_server.py"
        server.unlink()
        law = ma.load_law(self.law_path)
        rows = ma.verify_all(law, root=self.root)
        statuses = {r["role"]: r["status"] for r in rows}
        self.assertEqual(statuses["fill_wiring"], "缺件")   # 目录缺成员＝目录缺件
        self.assertEqual(statuses["fill_server"], "缺件")


# ══════════════════════════════════════════════════════════════════════
# 考题③④：git 面（大件不在 git／小件恰在 git）
# ══════════════════════════════════════════════════════════════════════

class TestGitFaces(unittest.TestCase):
    """.gitignore 生效面（真仓跑：worktree 现盘对表——不依赖大件在不在）。"""

    def _git(self, *args: str) -> str:
        proc = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_big_files_not_in_git_status(self):
        """考题③：git status --porcelain 对 models/ 大件零输出（.gitignore 生效）。"""
        porcelain = self._git("status", "--porcelain")
        law = ma.load_law(LAW_PATH)
        big = [a["path"] for a in law["assets"] if not a["in_git"] and a["kind"] == "file"]
        for rel in big:
            self.assertNotIn(rel, porcelain, f"大件 {rel} 漏进 git status（.gitignore 失效）")
        # 大件目录整体也不许以未跟踪目录形冒头（?? models/… 且非白名单件）
        for line in porcelain.splitlines():
            if line.startswith("??") and "models/" in line:
                listed = line[3:].strip().strip('"')
                for rel in big:
                    self.assertFalse(listed == rel or rel.startswith(listed.rstrip("/") + "/"),
                                     f"未跟踪条目 {listed} 盖到大件 {rel}")

    def test_git_ls_files_matches_whitelist(self):
        """考题④：git ls-files models/ 恰列白名单件（与清单 in_git 集对表）。"""
        listed = {l.strip() for l in self._git("ls-files", "models/").splitlines() if l.strip()}
        law = ma.load_law(LAW_PATH)
        expected = {a["path"] for a in law["assets"] if a["in_git"]}
        self.assertEqual(listed, expected,
                         f"git 在册≠清单白名单：多 {listed - expected}／少 {expected - listed}")

    def test_ignored_big_paths_really_ignored(self):
        """清单里 in_git=false 的大件路径真被 ignore（抽查 check-ignore）。"""
        law = ma.load_law(LAW_PATH)
        big = [a["path"] for a in law["assets"]
               if not a["in_git"] and a["kind"] == "file"]
        self.assertTrue(big)
        for rel in big:
            proc = subprocess.run(["git", "check-ignore", "-q", rel],
                                  cwd=REPO, capture_output=True)
            self.assertEqual(proc.returncode, 0, f"{rel} 未被 ignore")


# ══════════════════════════════════════════════════════════════════════
# py 面钉：runner 守卫（仓外绝对路径 env→退出码 3＋stderr 点名）＋镜像模块
# ══════════════════════════════════════════════════════════════════════

class TestPyFaceGuards(unittest.TestCase):
    """py 面三 runner 与 runtime 面同守卫（子进程直跑——协议零改动的守卫面）。"""

    def test_tower_runner_refuses_outside_absolute(self):
        proc = subprocess.run(
            [sys.executable, str(PATHS.get("file_py_chat_tower_runner_py"))],
            env={**os.environ, "SIH_CHAT_TOWER_ONNX": "/etc/hosts",
                 "SIH_CHAT_TOWER_VOCAB": "/etc/hosts"},
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("/etc/hosts", proc.stderr)               # 点名

    def test_fill_runner_refuses_outside_absolute(self):
        proc = subprocess.run(
            [sys.executable, str(PATHS.get("file_py_chat_fill_runner_py"))],
            env={**os.environ, "SIH_CHAT_FILL_WIRING": "/etc"},
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("仓外绝对路径拒载", proc.stdout + proc.stderr)   # 守卫点名
        self.assertIn("/etc", proc.stdout + proc.stderr)

    def test_py_model_assets_mirror_resolves_and_verifies(self):
        """py 面镜像模块（py/model_assets.py）与 runtime 面同读同判（同文持有纪律）。"""
        sys.path.insert(0, str(REPO / "py"))
        try:
            import model_assets as py_ma                     # py 面镜像件
            law = py_ma.load_law(LAW_PATH)
            self.assertEqual(law["statuses"], ma.load_law(LAW_PATH)["statuses"])
            resolved, refusal = py_ma.resolve_asset(
                law, "tower_onnx", raw="models/x.onnx", root=Path("/anywhere"))
            self.assertIsNone(refusal)
            self.assertEqual(resolved, Path("/anywhere") / "models" / "x.onnx")
        finally:
            sys.path.remove(str(PATHS.get("toolkit_devices")))


# ══════════════════════════════════════════════════════════════════════
# CLI 面：sih models list／verify（py/models.py）
# ══════════════════════════════════════════════════════════════════════

class TestModelsCli(unittest.TestCase):
    """`sih models` CLI 面（list／verify 两档）——**经总台跑设备命令面**。

    本件不再 import models（那是一对 cross 对：models CLI 只作参照系、断言的
    被测对象是资产面自己的对表——设计件 device-openings-design.md §3.3 栏三
    第十二对，归 models 自测面）：CLI 面改经 `boot.call("models", …)` 跑
    （命令级断言，回执形状与在进程内直调一致——末行单行 JSON）。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = _build_mini_root(self.base)
        self.law_path = self.base / "model-assets.toml"

    def tearDown(self):
        self._tmp.cleanup()

    def _main(self, *args) -> tuple[int, str]:
        """经总台跑 models 命令面：回（退出码，末行 JSON 前的全文）。"""
        res = boot.call("models", [*args, "--law", str(self.law_path),
                                   "--root", str(self.root)])
        return res["exit"], res["stdout"]

    def test_list_overview(self):
        code, text = self._main("list")
        self.assertEqual(code, 0)
        for role in ("tower_onnx", "tower_tok", "fill_wiring"):
            self.assertIn(role, text)
        last = json.loads(text.splitlines()[-1])
        self.assertEqual(last["tool"], "models")
        self.assertEqual(last["status"], "ok")

    def test_verify_green_then_red_on_tamper(self):
        code, text = self._main("verify")
        self.assertEqual(code, 0, text)
        tower = self.root / "models" / "tower" / "mini-tower.onnx"
        tower.write_bytes(b"TAMPERED" * 8)
        code2, text2 = self._main("verify")
        self.assertEqual(code2, 1)                             # 红＝退出码 1
        self.assertIn("tower_onnx", text2)                     # 红点名
        self.assertIn("指纹不符", text2)


if __name__ == "__main__":
    unittest.main()
