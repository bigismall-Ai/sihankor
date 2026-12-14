"""硬编码拦截器自测（每类一正一负；负例故意含违规写法——本件逐件登记豁免）。

跑法（导入环境由命令给，不在本文件改 sys.path）：
    env PYTHONPATH=py python3 -m unittest discover -s toolkit/devices/hardcoding-guard/tests -p test_hardcoding_guard.py -v

本件自测只跑纯函数面（不碰生产、不写账、不改法源）：造小树、走判据函数、比对类计数。
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parent.parent / "src" / "hardcoding_guard.py"
_spec = importlib.util.spec_from_file_location("hardcoding_guard", SRC)
hg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hg)

#: 仓根与页账共享库位（签核判据自测用；本件整件在豁免表内，自带路径不算新债）。
REPO = Path(__file__).resolve().parents[4]
_PY = REPO / "py"
_LEDGER_SRC = REPO / "toolkit" / "devices" / "ledger" / "src"
POLICY_PATH = REPO / "core" / "law" / "ledger-policy.toml"
for _p in (str(_LEDGER_SRC), str(_PY)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _wake_for_ledger() -> None:
    """唤醒本进程给页账共享库（``page_ledger.policy`` import 期要 ``desk_wake`` 上下文）。

    只读：paths provider 按仓内 ``core/paths.toml`` 键表现算，不写任何东西；
    唤醒上下文只在本测试进程内，不落盘、不影响生产。
    """
    try:
        import tomllib
        import desk_wake as _wake
    except Exception:
        return
    if _wake.is_awake():
        return
    rows = {}
    try:
        doc = tomllib.loads((REPO / "core" / "paths.toml").read_text(encoding="utf-8"))
        rows = {str(r["id"]): r for r in doc.get("paths") or []
                if isinstance(r, dict) and r.get("id")}
    except Exception:
        rows = {}

    class _Provider:
        def __init__(self, root, rows):
            self.root = root
            self.rows = rows

        def _cur(self, key):
            cur = str((self.rows.get(key) or {}).get("current") or "")
            return self.root / cur if cur else self.root

        def get(self, key):
            return self._cur(key)

        def path(self, key):
            return self._cur(key)

        def join(self, key, *parts):
            return self._cur(key).joinpath(*parts)

        def optional(self, key):
            p = self._cur(key)
            return p if p.exists() else None

        def rel(self, key, *parts):
            cur = str((self.rows.get(key) or {}).get("current") or "")
            return "/".join([x for x in [cur, *parts] if x])

        def resolve_rel(self, text):
            return self.root / text

        def resolve_declared(self, text):
            return self.root / text

        def exceptions(self):
            return {}

        def is_exception(self, text):
            return False

        @property
        def registry_path(self):
            return self.root / "core" / "paths.toml"

    _wake.wake(project_dir=REPO, paths=_Provider(REPO, rows))


_wake_for_ledger()


# —— 夹具帮手（临时 git 仓；一次性，造完即删；不碰生产仓）——

def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 失败：{proc.stderr[:300]}")
    return proc.stdout.strip()


def _init_repo(root: Path) -> None:
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "fixture@example.invalid")
    _git(root, "config", "user.name", "fixture")
    _git(root, "config", "commit.gpgsign", "false")


def _commit(root: Path, files: dict[str, str], message: str) -> str:
    """写件并逐件 ``git add``（不用 ``add -A``）→ 提交 → 返 commit sha。"""
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        _git(root, "add", rel)
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


#: 夹具最小键表：只给生成面键（基线件落位由它派生）；拦截器直读 core/paths.toml。
KEY_TABLE_MIN = """\
# 夹具键表（最小面）：生成面键，供基线件落位派生。
[[paths]]
id = "generated"
current = "generated"
target = "generated"
kind = "directory"
"""


def _seed_key_table(root: Path) -> None:
    """给夹具仓落最小键表并提交（拦截器主干可跑口径：直读 core/paths.toml）。"""
    path = root / "core" / "paths.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(KEY_TABLE_MIN, encoding="utf-8")
    _git(root, "add", "core/paths.toml")
    _git(root, "commit", "-q", "-m", "夹具键表")


def _run_main(root: Path, *args, block: bool = False, signoff="skip"):
    """起一遍设备入口（进程环境里的模式旗按需给；stdout 只留末行 JSON）。

    ``signoff`` 缺省＝``"skip"``（自测注入跳过签核判据——本组用例只测计数／字面语义）；
    签核用例另给注入上下文（见 :class:`BaselineSignoffTest`）。
    """
    env = dict(os.environ)
    if block:
        env["SIH_HARDCODING_GUARD_MODE"] = "block"
    else:
        env.pop("SIH_HARDCODING_GUARD_MODE", None)
    signoff_arg = False if signoff == "skip" else signoff
    buf = io.StringIO()
    with mock.patch.dict(os.environ, env, clear=True):
        with contextlib.redirect_stdout(buf):
            code = hg.main(["guard", *args], root=root, signoff=signoff_arg)
    lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
    out = json.loads(lines[-1])
    return code, out


def _run_text(root: Path, *args, block: bool = False, signoff=False) -> tuple[int, str]:
    """起一遍设备入口并返回（退出码，完整 stdout 文本）——影子态明报断言用。"""
    env = dict(os.environ)
    if block:
        env["SIH_HARDCODING_GUARD_MODE"] = "block"
    else:
        env.pop("SIH_HARDCODING_GUARD_MODE", None)
    buf = io.StringIO()
    with mock.patch.dict(os.environ, env, clear=True):
        with contextlib.redirect_stdout(buf):
            code = hg.main(["guard", *args], root=root,
                           signoff=(False if signoff is False else signoff))
    return code, buf.getvalue()


def _write_baseline_file(root: Path, rev: str, counts=None, files=None,
                         tamper=None, *, lits=None, schema=None) -> Path:
    """写基线件（键表派生落位：生成面键＋伴生相对名）。

    缺省按 ``rev`` 现算计数与字面并写 ``@2`` 版式；``schema`` 可强制（造旧版式 @1 用）。
    """
    ctx = hg.Ctx(root)
    per_lits: dict = {}
    if counts is None or files is None:
        try:
            totals, per_file, _lines, _exempt, per_lits = hg.scan_tree(
                ctx, hg.tree_files(root, rev))
        except Exception:
            totals, per_file, per_lits = {}, {}, {}
        counts = totals if counts is None else counts
        files = per_file if files is None else files
        if lits is None:
            lits = per_lits
    if lits is None:
        lits = {}
    payload = {"schema": schema or hg.BASELINE_SCHEMA, "rev": rev,
               "counts": counts, "files": files, "classes": list(hg.CLASSES),
               "lits": lits, "reason": "夹具基线"}
    if tamper:
        tamper(payload)
    payload["digest"] = hg.baseline_digest(payload)
    path = root / "generated" / "enforcement" / "hardcode-baseline.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    return path


def _ctx(rows: dict[str, dict], exceptions: dict[str, dict] | None = None) -> "hg.Ctx":
    """造判据上下文（不读真仓、不写盘）。"""
    ctx = object.__new__(hg.Ctx)
    ctx.root = Path(tempfile.gettempdir())
    ctx.rows = rows
    ctx.exceptions = exceptions or {}
    ctx.segments = tuple(sorted({str(r.get("current") or "").split("/", 1)[0]
                                 for r in rows.values()
                                 if str(r.get("current") or "") not in ("", ".")}))
    ctx.law_prefixes = ()
    ctx.tree_files = frozenset()
    ctx.relocations = [(str(r.get("current")), str(r.get("target")))
                       for r in rows.values()
                       if str(r.get("current") or "") != str(r.get("target") or "")
                       and str(r.get("current") or "")]
    ctx.dir_relocations = hg._derive_dir_relocations(rows)
    return ctx


def _counts(src: str, ctx: "hg.Ctx") -> dict[str, int]:
    hits = hg.scan_python("sample.py", src, ctx)
    counts: dict[str, int] = {}
    for cls, items in hits.items():
        counts[cls] = counts.get(cls, 0) + len(items)
    return counts


class LevelCountTest(unittest.TestCase):
    """类一：数层级换写法。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_parents_and_parent_chain(self):
        src = "from pathlib import Path\nX = Path(__file__).resolve().parent.parent / 'x'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("level_count", 0), 1)

    def test_positive_dirname_nested(self):
        src = "import os\nX = os.path.dirname(os.path.dirname(__file__))\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("level_count", 0), 1)

    def test_negative_no_level_count(self):
        src = "from pathlib import Path\nX = Path(__file__).resolve()\nY = Path('a').parent\n"
        self.assertEqual(_counts(src, self.ctx).get("level_count", 0), 0)


class ComposedTest(unittest.TestCase):
    """类二＋四：键＋相对名拼位置；甲／乙严判。"""

    def setUp(self):
        self.rows = {
            "core_law": {"id": "core_law", "current": "core/law", "target": "core/law",
                         "kind": "directory"},
            "generated": {"id": "generated", "current": "generated", "target": "generated",
                          "kind": "directory"},
            "watch_cursor": {"id": "watch_cursor",
                             "current": "generated/evolution/watch-cursor.json",
                             "target": "state/evolution/watch-cursor.json", "kind": "file"},
            "evolution_dir": {"id": "evolution_dir", "current": "generated/evolution",
                              "target": "state/evolution", "kind": "directory"},
        }

    def test_positive_composed_site_detected(self):
        ctx = _ctx(self.rows)
        src = "PATHS = paths\nX = PATHS.get('core_law') / 'cli-registry.toml'\n"
        self.assertGreaterEqual(_counts(src, ctx).get("key_rel_composed", 0), 1)

    def test_negative_pure_key_no_composed_site(self):
        ctx = _ctx(self.rows)
        src = "PATHS = paths\nX = PATHS.get('core_law')\n"
        self.assertEqual(_counts(src, ctx).get("key_rel_composed", 0), 0)

    def test_positive_jia_moved_prefix(self):
        """甲：搬迁表里前缀被搬走而实去处没跟着变 → 违规。"""
        ctx = _ctx(self.rows)
        src = "PATHS = paths\nX = PATHS.get('generated') / 'evolution/watch-cursor.json'\n"
        hits = hg.scan_python("s.py", src, ctx)
        self.assertGreaterEqual(len(hits.get("key_rel_composed", [])), 1)
        key, _, parts = hits["key_rel_composed"][0][1].partition("+")
        verdict = hg.judge_composed(key, tuple(p for p in parts.split("/") if p), ctx)
        self.assertIsNotNone(verdict)
        self.assertIn("甲", verdict)

    def test_positive_yi_split_family(self):
        """乙：凑出来的是目录、表上其下的行全被搬走 → 违规。

        键 ``generated`` 自身不搬（甲不触发），但其下登记的行全被搬到别处
        ⇒ 代码还在旧目录写东西＝搬完分家。
        """
        rows = {
            "generated": {"id": "generated", "current": "generated", "target": "generated",
                          "kind": "directory"},
            "dictation": {"id": "dictation",
                          "current": "generated/model/transcribe-drafts/dictation.toml",
                          "target": "state/transcribe-drafts/dictation.toml", "kind": "file"},
        }
        ctx = _ctx(rows)
        src = "PATHS = paths\nX = PATHS.get('generated') / 'model/transcribe-drafts'\n"
        hits = hg.scan_python("s.py", src, ctx)
        self.assertGreaterEqual(len(hits.get("key_rel_composed", [])), 1)
        key, _, parts = hits["key_rel_composed"][0][1].partition("+")
        verdict = hg.judge_composed(key, tuple(p for p in parts.split("/") if p), ctx)
        self.assertIsNotNone(verdict)
        self.assertIn("乙", verdict)

    def test_negative_ji_legal_when_row_stays(self):
        """底下有「留」的行即合法（不判乙）。"""
        rows = {
            "generated": {"id": "generated", "current": "generated", "target": "generated",
                          "kind": "directory"},
            "kept": {"id": "kept", "current": "generated/model/transcribe-drafts/kept.json",
                     "target": "generated/model/transcribe-drafts/kept.json", "kind": "file"},
            "moved": {"id": "moved", "current": "generated/model/transcribe-drafts/moved.json",
                      "target": "state/transcribe-drafts/moved.json", "kind": "file"},
        }
        ctx = _ctx(rows)
        src = "PATHS = paths\nX = PATHS.get('generated') / 'model/transcribe-drafts'\n"
        hits = hg.scan_python("s.py", src, ctx)
        if hits.get("key_rel_composed"):
            key, _, parts = hits["key_rel_composed"][0][1].partition("+")
            verdict = hg.judge_composed(key, tuple(p for p in parts.split("/") if p), ctx)
            self.assertIsNone(verdict)

    def test_positive_module_level_alias_gap(self):
        """模块级别名缺口：GEN = PATHS.join(…) 后 GEN / "x" 也要算。"""
        ctx = _ctx(self.rows)
        src = ("PATHS = paths\n"
               "GEN = PATHS.join('core_law')\n"
               "X = GEN / 'cli-registry.toml'\n")
        self.assertGreaterEqual(_counts(src, ctx).get("key_rel_composed", 0), 1)


class SegmentRebuildTest(unittest.TestCase):
    """类三：拆段重拼。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_concat_segments(self):
        src = "X = 'core' + '/law'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("segment_rebuild", 0), 1)

    def test_positive_path_div_segment(self):
        src = "from pathlib import Path\nX = Path('/tmp') / 'core'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("segment_rebuild", 0), 1)

    def test_negative_bare_segment(self):
        src = "X = 'core'\n"
        self.assertEqual(_counts(src, self.ctx).get("segment_rebuild", 0), 0)


class ResolveRelPinTest(unittest.TestCase):
    """类四：rel() 再 resolve_rel() 钉回老位。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_resolve_rel(self):
        src = "PATHS = paths\nX = PATHS.resolve_rel(PATHS.rel('gates_src'))\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("resolve_rel_pin", 0), 1)

    def test_negative_rel_only(self):
        src = "PATHS = paths\nX = PATHS.rel('gates_src')\n"
        self.assertEqual(_counts(src, self.ctx).get("resolve_rel_pin", 0), 0)


class GetattrFallbackTest(unittest.TestCase):
    """类五：getattr 兜底。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_fallback_is_position(self):
        src = "X = getattr(obj, 'p', 'core/law/a.toml')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("getattr_fallback", 0), 1)

    def test_negative_fallback_none(self):
        src = "X = getattr(obj, 'p', None)\n"
        self.assertEqual(_counts(src, self.ctx).get("getattr_fallback", 0), 0)


class PathregErrorSwallowTest(unittest.TestCase):
    """类六：except PathregError 后换路径或置 None 继续。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_swallow_and_reassign(self):
        src = ("from pathlib import Path\n"
               "try:\n"
               "    p = reg.get('k')\n"
               "except PathregError:\n"
               "    p = Path('core/law/x.toml')\n")
        self.assertGreaterEqual(_counts(src, self.ctx).get("pathreg_error_swallow", 0), 1)

    def test_negative_reraise(self):
        src = ("try:\n"
               "    p = reg.get('k')\n"
               "except PathregError:\n"
               "    raise\n")
        self.assertEqual(_counts(src, self.ctx).get("pathreg_error_swallow", 0), 0)


class PathReadRequiredTest(unittest.TestCase):
    """类七：用 path() 读必需件。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_path_then_read(self):
        src = "PATHS = paths\nX = PATHS.path('core_law').read_text()\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("path_read_required", 0), 1)

    def test_negative_get_then_read(self):
        src = "PATHS = paths\nX = PATHS.get('core_law').read_text()\n"
        self.assertEqual(_counts(src, self.ctx).get("path_read_required", 0), 0)

    def test_negative_path_for_write_target(self):
        src = "PATHS = paths\nX = PATHS.path('generated')\n"
        self.assertEqual(_counts(src, self.ctx).get("path_read_required", 0), 0)


class RootVarConcatTest(unittest.TestCase):
    """类八：仓根变量拼非常量字符串。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_root_plus_variable(self):
        src = "ROOT = None\nrel = 'x'\nX = ROOT / rel\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("root_var_concat", 0), 1)

    def test_negative_root_plus_constant(self):
        src = "ROOT = None\nX = ROOT / 'core'\n"
        self.assertEqual(_counts(src, self.ctx).get("root_var_concat", 0), 0)


class LawPositionTest(unittest.TestCase):
    """类九：法源位置串（对上键／在例外表，没有第三种）。"""

    def setUp(self):
        self.ctx = _ctx(
            {"core_law": {"id": "core_law", "current": "core/law", "target": "core/law",
                          "kind": "directory"},
             "file_py_guide_py": {"id": "file_py_guide_py", "current": "py/guide.py",
                                  "target": "toolkit/devices/guide/src/guide.py",
                                  "kind": "file"}},
            exceptions={"**/tests/**": {"pattern": "**/tests/**", "kind": "glob",
                                         "reason": "r", "owner": "core/law"},
                        "generated/**": {"pattern": "generated/**", "kind": "glob",
                                         "reason": "r", "owner": "core/law"}})

    def test_positive_position_not_on_key_not_in_exception(self):
        self.assertFalse(hg._is_declared_position("py/nope.py", self.ctx))

    def test_negative_position_on_key(self):
        self.assertTrue(hg._is_declared_position("py/guide.py", self.ctx))

    def test_negative_position_under_directory_key(self):
        self.assertTrue(hg._is_declared_position("core/law/whatever.toml", self.ctx))

    def test_negative_exception_exact_match(self):
        self.assertTrue(hg._is_declared_position("**/tests/**", self.ctx))

    def test_negative_glob_does_not_widen(self):
        """R96.2①：glob 条目只豁免它自己那个字面，不放大到别的串。"""
        self.assertFalse(hg._is_declared_position("generated/foo", self.ctx))
        self.assertFalse(hg._is_declared_position("runtime/tests/x.py", self.ctx))


class EnvOverrideTest(unittest.TestCase):
    """类十一：位置覆盖只认登记了的（R96.2③）。"""

    def setUp(self):
        self.ctx = _ctx({"with_env": {"id": "with_env", "current": "x", "target": "x",
                                       "env": "SIH_WITH_ENV", "kind": "directory"}})

    def test_positive_set_sih_for_key_without_env(self):
        rows = {"no_env_key": {"id": "no_env_key", "current": "x", "target": "x",
                               "env": "", "kind": "directory"}}
        ctx = _ctx(rows)
        src = "import os\nos.environ['SIH_NO_ENV_KEY'] = 'x'\n"
        self.assertGreaterEqual(_counts(src, ctx).get("env_override", 0), 1)

    def test_negative_set_sih_for_key_with_env(self):
        self.ctx = _ctx({"with_env": {"id": "with_env", "current": "x", "target": "x",
                                       "env": "SIH_WITH_ENV", "kind": "directory"}})
        src = "import os\nos.environ['SIH_WITH_ENV'] = 'x'\n"
        self.assertEqual(_counts(src, self.ctx).get("env_override", 0), 0)

    def test_negative_set_sih_unrelated_name(self):
        self.ctx = _ctx({"with_env": {"id": "with_env", "current": "x", "target": "x",
                                       "env": "SIH_WITH_ENV", "kind": "directory"}})
        src = "import os\nos.environ['SIH_OTHER_THING'] = 'x'\n"
        self.assertEqual(_counts(src, self.ctx).get("env_override", 0), 0)


class BaselineDigestTest(unittest.TestCase):
    """基线件：内容摘要防手改。"""

    def test_digest_detects_hand_edit(self):
        payload = {"schema": "x", "counts": {"level_count": 1}}
        payload["digest"] = hg.baseline_digest(payload)
        self.assertEqual(payload["digest"], hg.baseline_digest(payload))
        payload["counts"]["level_count"] = 2
        self.assertNotEqual(payload["digest"], hg.baseline_digest(payload))


class ClassGrowthTest(unittest.TestCase):
    """逐类比：任一类涨即红；删行不罚。"""

    def test_growth_only_lists_increases(self):
        out = hg.class_growth({"a": 3, "b": 1}, {"a": 2, "b": 4})
        self.assertEqual(list(out), ["a"])
        self.assertEqual(out["a"]["delta"], 1)

    def test_deletion_not_penalized(self):
        out = hg.class_growth({"a": 1}, {"a": 5})
        self.assertEqual(out, {})


class LegacyGuideTest(unittest.TestCase):
    """legacy 引导两行（ZCode 裁的登记在册例外）：每件至多一段、且只有这两行。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_two_legacy_lines_exempt(self):
        """正例：标准 legacy 引导两行 → 豁免（不红）。"""
        src = ('from pathlib import Path\n'
               'import sys\n'
               'REPO = Path(__file__).resolve().parents[2]\n'
               'sys.path.insert(0, str(REPO / "py"))\n'
               'import guide\n')
        counts = _counts(src, self.ctx)
        self.assertEqual(counts.get("level_count", 0), 0, counts)
        self.assertEqual(counts.get("segment_rebuild", 0), 0, counts)

    def test_negative_second_guide_block_is_red(self):
        """负例：同一件里出现第二段引导 → 红（每件至多一段）。"""
        src = ('from pathlib import Path\n'
               'import sys\n'
               'REPO = Path(__file__).resolve().parents[2]\n'
               'sys.path.insert(0, str(REPO / "py"))\n'
               'OTHER = Path(__file__).resolve().parents[2]\n'
               'sys.path.insert(0, str(OTHER / "py"))\n')
        counts = _counts(src, self.ctx)
        self.assertGreater(counts.get("level_count", 0) + counts.get("segment_rebuild", 0), 0,
                           counts)

    def test_negative_third_line_in_guide_block_is_red(self):
        """负例：引导段里多出第三行位置字面 → 红（只有那两行豁免）。"""
        src = ('from pathlib import Path\n'
               'import sys\n'
               'REPO = Path(__file__).resolve().parents[2]\n'
               'sys.path.insert(0, str(REPO / "py"))\n'
               'sys.path.insert(0, str(REPO / "core"))\n')
        counts = _counts(src, self.ctx)
        self.assertGreater(counts.get("segment_rebuild", 0), 0, counts)


class CompareSemanticsTest(unittest.TestCase):
    """更正十二：旧侧口径五型（修前红、修后绿）＋棘轮两型＋判不出＋``--against``。

    夹具＝临时 git 仓（一次性，造完即删；不碰生产仓）。命中源＝``ROOT / 变量``
    （root_var_concat 一类）。
    """

    #: 一处命中（root_var_concat ×1）。
    HIT = "ROOT = Path('/x')\nY = ROOT / name\n"
    #: 两处命中（root_var_concat ×2）。
    HIT2 = "ROOT = Path('/x')\nY = ROOT / name\nZ = ROOT / other\n"
    #: 零命中。
    CLEAN = "X = 1\n"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-fixture-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)

    # —— 夹具帮手 ——

    def _counts_of(self, files: dict[str, str]) -> tuple[dict[str, int], dict[str, dict[str, int]]]:
        ctx = hg.Ctx(self.root)
        return hg.tree_counts(ctx, files)

    def _write_baseline(self, rev: str, counts=None, files=None, tamper=None):
        """写基线件（键表派生落位：生成面键＋伴生相对名）。"""
        return _write_baseline_file(self.root, rev, counts, files, tamper)

    def _commit_baseline(self, rev: str):
        """把基线件入册（棘轮的旧值＝HEAD 里已提交的那一份）。"""
        path = self.root / "generated" / "enforcement" / "hardcode-baseline.json"
        _git(self.root, "add", str(path.relative_to(self.root)))
        _git(self.root, "commit", "-q", "-m", "基线入册")

    def _run(self, *args, block: bool = False):
        return _run_main(self.root, *args, block=block)

    # —— 五型 ——

    def test_a_rev_on_baseline_commit_is_green(self):
        """(a) 在基线版提交上跑 ``--rev`` → 增长 0、新件 0。"""
        rev = _commit(self.root, {"pkg/a.py": self.HIT}, "基线")
        self._write_baseline(rev)
        code, out = self._run("--rev", rev, block=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["detail"]["growth"], {}, out["detail"])
        self.assertEqual(out["detail"]["class_growth"], {}, out["detail"])

    def test_b_staged_restores_cleared_hits_is_red(self):
        """(b) 基线后被清过的件，暂存区加回命中 → 红（0→n 涨）。"""
        rev = _commit(self.root, {"pkg/b.py": self.HIT}, "基线")
        self._write_baseline(rev)
        _commit(self.root, {"pkg/b.py": self.CLEAN}, "清过")
        (self.root / "pkg" / "b.py").write_text(self.HIT, encoding="utf-8")
        _git(self.root, "add", "pkg/b.py")
        code, out = self._run("--staged", block=True)
        self.assertEqual(code, 1, out)
        growth = out["detail"]["growth"]
        self.assertTrue(growth.get("file_growth"), growth)
        item = growth["file_growth"][0]
        self.assertEqual(item["file"], "pkg/b.py")
        self.assertEqual((item["old"], item["new"]), (0, 1), item)

    def test_c_new_file_with_hits_is_red(self):
        """(c) 全新件带命中 → 红（新件零容忍）。"""
        rev = _commit(self.root, {"pkg/keep.py": self.CLEAN}, "基线")
        self._write_baseline(rev)
        (self.root / "pkg" / "new.py").write_text(self.HIT, encoding="utf-8")
        _git(self.root, "add", "pkg/new.py")
        code, out = self._run("--staged", block=True)
        self.assertEqual(code, 1, out)
        hits = out["detail"]["growth"].get("new_file_hits")
        self.assertTrue(hits, out["detail"]["growth"])
        self.assertEqual(hits[0]["file"], "pkg/new.py")

    def test_d_zero_baseline_hits_now_hits_is_growth_not_new_file(self):
        """(d) 基线时 0 命中的老件现在带命中 → 红（按「涨」比，不按「新件」比）。"""
        rev = _commit(self.root, {"pkg/old.py": self.CLEAN}, "基线")
        self._write_baseline(rev)
        _commit(self.root, {"pkg/old.py": self.HIT}, "后来加命中")
        code, out = self._run("--rev", "HEAD", block=True)
        self.assertEqual(code, 1, out)
        growth = out["detail"]["growth"]
        self.assertEqual(growth.get("new_file_hits", []), [], growth)
        self.assertTrue(growth.get("file_growth"), growth)
        item = growth["file_growth"][0]
        self.assertEqual(item["file"], "pkg/old.py")
        self.assertEqual((item["old"], item["new"]), (0, 1), item)

    def test_e_deleted_file_is_not_reported(self):
        """(e) 删掉的件不报（删行不罚）。"""
        rev = _commit(self.root, {"pkg/gone.py": self.HIT}, "基线")
        self._write_baseline(rev)
        (self.root / "pkg" / "gone.py").unlink()
        _git(self.root, "commit", "-q", "-a", "-m", "删件")
        code, out = self._run("--rev", "HEAD", block=True)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["detail"]["growth"], {}, out["detail"])

    # —— 判不出（基线版树取不到）——

    def test_baseline_tree_missing_is_verdict_undetermined_and_nonzero(self):
        """基线版提交的树取不到 → 明报「判不出」并非零退出（不许悄悄当空集）。"""
        rev = _commit(self.root, {"pkg/a.py": self.HIT}, "基线")
        self._write_baseline(rev, tamper=lambda p: p.update({"rev": "0" * 40}))
        code, out = self._run("--rev", "HEAD")
        self.assertNotEqual(code, 0, out)
        self.assertEqual(out["detail"]["verdict"], "判不出", out["detail"])

    # —— --against（逐笔看：X 的树对指定提交的树）——

    def test_against_compares_two_commits(self):
        """``--against``：X 的树对指定提交的树。"""
        rev1 = _commit(self.root, {"pkg/a.py": self.HIT}, "一")
        rev2 = _commit(self.root, {"pkg/a.py": self.CLEAN}, "二")
        code, out = self._run("--rev", rev1, "--against", rev2, block=True)
        self.assertEqual(code, 1, out)
        item = out["detail"]["growth"]["file_growth"][0]
        self.assertEqual((item["old"], item["new"]), (0, 1), item)


class RatchetTest(unittest.TestCase):
    """更正十二：棘轮两型（新债永远进不了基线）＋旧值取 HEAD 不取工作树。"""

    HIT = CompareSemanticsTest.HIT
    HIT2 = CompareSemanticsTest.HIT2
    CLEAN = CompareSemanticsTest.CLEAN

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-ratchet-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)

    def _write_baseline(self, rev: str, counts=None, files=None, tamper=None):
        return _write_baseline_file(self.root, rev, counts, files, tamper)

    def _run(self, *args):
        return _run_main(self.root, *args, block=True)

    def test_r1_delete_old_then_add_new_is_refused(self):
        """棘轮一型：先删旧件再建新件（类合计不变）→ 拒写（新债进不了基线）。"""
        rev = _commit(self.root, {"pkg/old.py": self.HIT}, "基线")
        self._write_baseline(rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        (self.root / "pkg" / "old.py").unlink()
        (self.root / "pkg" / "new.py").write_text(self.HIT, encoding="utf-8")
        _git(self.root, "add", "pkg/new.py")
        _git(self.root, "commit", "-q", "-a", "-m", "平移")
        code, out = self._run("--baseline-update", "--reason", "平移")
        self.assertEqual(code, 1, out)
        self.assertIn("新债", out["detail"]["baseline_update"])

    def test_r2_new_file_with_hits_is_refused(self):
        """棘轮二型：树里有带命中的新件 → 拒写。"""
        rev = _commit(self.root, {"pkg/keep.py": self.CLEAN}, "基线")
        self._write_baseline(rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        (self.root / "pkg" / "new.py").write_text(self.HIT, encoding="utf-8")
        _git(self.root, "add", "pkg/new.py")
        _git(self.root, "commit", "-q", "-m", "加新件")
        code, out = self._run("--baseline-update", "--reason", "加新件")
        self.assertEqual(code, 1, out)
        self.assertIn("不许写基线", out["detail"]["baseline_update"])

    def test_r3_ratchet_old_value_is_head_not_worktree(self):
        """棘轮旧值取 **HEAD 里已提交的基线件**，不取工作树里的件。

        工作树里的基线件被手改抬高上限 → 棘轮仍按 HEAD 那份判 → 拒写。
        """
        rev = _commit(self.root, {"pkg/a.py": self.HIT}, "基线")
        self._write_baseline(rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        _commit(self.root, {"pkg/a.py": self.HIT2}, "再加一处命中")
        # 手改工作树里的基线件：把上限抬到 99（自认为能放行）
        path = self.root / "generated" / "enforcement" / "hardcode-baseline.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["counts"]["root_var_concat"] = 99
        payload["digest"] = hg.baseline_digest(payload)
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                        encoding="utf-8")
        code, out = self._run("--baseline-update", "--reason", "手改基线想放行")
        self.assertEqual(code, 1, out)
        self.assertIn("计数上涨", out["detail"]["baseline_update"])


class RepoRootTest(unittest.TestCase):
    """主干可跑：仓根由 ``--repo-root`` 显式给，或 cwd 的 ``git rev-parse --show-toplevel``。"""

    CLEAN = CompareSemanticsTest.CLEAN

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-root-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)
        rev = _commit(self.root, {"pkg/a.py": self.CLEAN}, "基线树")
        _write_baseline_file(self.root, rev)

    def _cli(self, args, cwd: Path):
        """真起一遍 CLI 子进程（换工作目录；模式旗不给＝影子态）。"""
        env = dict(os.environ)
        env.pop("SIH_HARDCODING_GUARD_MODE", None)
        return subprocess.run([sys.executable, str(SRC), *args], cwd=str(cwd),
                              capture_output=True, text=True, env=env)

    def test_explicit_repo_root_from_other_cwd(self):
        """换一个工作目录、显式给 ``--repo-root`` → 照跑且读数同仓内直跑。"""
        elsewhere = self.root.parent
        proc = self._cli(["--repo-root", str(self.root), "--rev", "HEAD"], elsewhere)
        self.assertEqual(proc.returncode, 0, proc.stderr[-400:])
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["status"], "ok", out)
        proc2 = self._cli(["--rev", "HEAD"], self.root)
        self.assertEqual(proc2.returncode, 0, proc2.stderr[-400:])
        out2 = json.loads(proc2.stdout.strip().splitlines()[-1])
        self.assertEqual(out["detail"]["counts"], out2["detail"]["counts"],
                         "显式仓根与仓内直跑读数不同")

    def test_root_resolved_from_git_toplevel(self):
        """不显式给仓根、在仓内跑 → ``git rev-parse --show-toplevel`` 解析。"""
        proc = self._cli(["--rev", "HEAD"], self.root / "pkg")
        self.assertEqual(proc.returncode, 0, proc.stderr[-400:])
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(out["status"], "ok", out)

    def test_root_unresolvable_outside_repo_is_usage_error(self):
        """不在仓内又不给 ``--repo-root`` → 用法错（退出 2），不猜仓根。"""
        proc = self._cli(["--rev", "HEAD"], self.root.parent)
        self.assertEqual(proc.returncode, 2, proc.stderr[-400:])


class KeyTableAbsentTest(unittest.TestCase):
    """主干可跑：键表缺席 → 依赖键表的八类报「未判」，总判不许是绿。"""

    HIT = CompareSemanticsTest.HIT            # root_var_concat（键面无关类，照常计数）
    LIT = "X = 'core/law/a.toml'\n"           # 布局段字面（键面相关类：无键表无从判）
    # 键面相关类的两种调用形（无键表时不得崩、不计、只报未判）：
    COMPOSED = "PATHS = paths\nX = PATHS.get('core_law') / 'cli-registry.toml'\n"
    ENVOVR = "import os\nos.environ['SIH_CORE_LAW'] = 'x'\n"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-nokey-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)                  # 不落键表
        src = self.HIT + self.LIT + self.COMPOSED + self.ENVOVR
        _commit(self.root, {"pkg/a.py": src}, "无键表仓")

    def _run(self, *args, block: bool = False):
        return _run_main(self.root, *args, block=block)

    def test_block_mode_undetermined_is_nonzero(self):
        """真拦态：总判「未判（键表缺席，8 类未判）」、退出 1、不许当 0 报绿。"""
        code, out = self._run("--rev", "HEAD", block=True)
        self.assertEqual(code, 1, out)
        self.assertTrue(out["detail"]["verdict"].startswith("未判（键表缺席，"), out["detail"])
        self.assertEqual(len(out["detail"]["undetermined_classes"]), 8, out["detail"])
        self.assertEqual(out["detail"]["counts"].get("root_var_concat"), 1, out["detail"])

    def test_shadow_mode_prints_only_exits_zero(self):
        """影子态照旧只印不拦：退出 0、stdout 印「未判」。"""
        code, out = self._run("--rev", "HEAD", block=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["status"], "ok", out)
        self.assertIn("未判", out["detail"]["verdict"], out["detail"])

    def test_baseline_update_refused_without_key_table(self):
        """键表缺席时 ``--baseline-update`` 拒写（基线件落位未定，不猜）。"""
        code, out = self._run("--baseline-update", "--reason", "无键表想建基线", block=True)
        self.assertEqual(code, 1, out)
        self.assertIn("位置未定", out["detail"]["baseline_update"], out["detail"])


class FirstBaselineTest(unittest.TestCase):
    """首建口子：仅 HEAD 里确无已提交基线件时允许 ``--baseline-update``（理由必填、留痕）。"""

    HIT = CompareSemanticsTest.HIT
    HIT2 = CompareSemanticsTest.HIT2
    CLEAN = CompareSemanticsTest.CLEAN

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-firstbase-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)

    def _run(self, *args):
        return _run_main(self.root, *args, block=True)

    def test_first_baseline_created_when_head_has_none(self):
        """首建：HEAD 无基线件 → ``--baseline-update --reason`` 落第一份（reason 留痕）。"""
        _commit(self.root, {"pkg/a.py": self.HIT}, "基线树")
        code, out = self._run("--baseline-update", "--reason", "主干首次建基线（演练）")
        self.assertEqual(code, 0, out)
        path = self.root / "generated" / "enforcement" / "hardcode-baseline.json"
        self.assertTrue(path.is_file(), out)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["reason"], "主干首次建基线（演练）", payload)
        self.assertEqual(payload["counts"].get("root_var_concat"), 1, payload["counts"])

    def test_first_baseline_requires_reason(self):
        """理由必填：缺 ``--reason`` ＝用法错（退出 2）。"""
        _commit(self.root, {"pkg/a.py": self.CLEAN}, "基线树")
        code, out = self._run("--baseline-update")
        self.assertEqual(code, 2, out)

    def test_head_baseline_present_class_growth_still_refused(self):
        """HEAD 已有基线件时行为不变：类合计上涨 → 拒（首建口子不再开）。"""
        rev = _commit(self.root, {"pkg/a.py": self.HIT}, "基线树")
        _write_baseline_file(self.root, rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        _commit(self.root, {"pkg/a.py": self.HIT2}, "涨一处")
        code, out = self._run("--baseline-update", "--reason", "想涨")
        self.assertEqual(code, 1, out)
        self.assertIn("计数上涨", out["detail"]["baseline_update"], out["detail"])

    def test_head_baseline_new_file_with_hits_still_refused(self):
        """HEAD 已有基线件时行为不变：树里带命中的新件 → 拒（类合计持平也拒）。"""
        rev = _commit(self.root, {"pkg/old.py": self.HIT}, "基线树")
        _write_baseline_file(self.root, rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        # 老件清一处、新件带一处：类合计 1→1 持平，专测新件闸。
        (self.root / "pkg" / "old.py").write_text(self.CLEAN, encoding="utf-8")
        _git(self.root, "add", "pkg/old.py")
        _git(self.root, "commit", "-q", "-m", "清老件")
        (self.root / "pkg" / "new.py").write_text(self.HIT, encoding="utf-8")
        _git(self.root, "add", "pkg/new.py")
        _git(self.root, "commit", "-q", "-m", "带命中的新件")
        code, out = self._run("--baseline-update", "--reason", "想带新债")
        self.assertEqual(code, 1, out)
        self.assertIn("新债", out["detail"]["baseline_update"], out["detail"])

    def test_tampered_head_baseline_is_not_first_time(self):
        """HEAD 里的基线件被手改（摘要不符）≠「HEAD 确无基线件」→ 拒写，不开首建口子。"""
        rev = _commit(self.root, {"pkg/a.py": self.HIT}, "基线树")
        path = _write_baseline_file(self.root, rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["counts"]["root_var_concat"] = 99          # 手改、不重算摘要
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                        encoding="utf-8")
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "手改基线并提交")
        code, out = self._run("--baseline-update", "--reason", "手改后想重写")
        self.assertEqual(code, 1, out)
        self.assertIn("手改", out["detail"]["baseline_update"], out["detail"])


class PerFileRatchetTest(unittest.TestCase):
    """逐件逐类只降不涨：甲件 +1、乙件 −1、类合计不变 → 拒写（洗账例）。"""

    HIT = CompareSemanticsTest.HIT          # root_var_concat ×1
    HIT2 = CompareSemanticsTest.HIT2        # ×2
    CLEAN = CompareSemanticsTest.CLEAN

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-perfile-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)

    def _run(self, *args):
        return _run_main(self.root, *args, block=True)

    def test_wash_one_up_one_down_same_total_is_refused(self):
        """洗账例：a 1→2、b 1→0，类合计 2 不变 → 逐件闸拒写。"""
        rev = _commit(self.root, {"pkg/a.py": self.HIT, "pkg/b.py": self.HIT}, "基线")
        _write_baseline_file(self.root, rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        _commit(self.root, {"pkg/a.py": self.HIT2, "pkg/b.py": self.CLEAN}, "洗账")
        code, out = self._run("--baseline-update", "--reason", "此消彼长")
        self.assertEqual(code, 1, out)
        self.assertIn("逐件只降不涨", out["detail"]["baseline_update"], out["detail"])

    def test_per_file_equal_or_lower_is_allowed(self):
        """负例不误伤：同件同数或只降 → 照常可写。"""
        rev = _commit(self.root, {"pkg/a.py": self.HIT, "pkg/b.py": self.HIT}, "基线")
        _write_baseline_file(self.root, rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")
        _commit(self.root, {"pkg/a.py": self.CLEAN, "pkg/b.py": self.HIT}, "清一处")
        code, out = self._run("--baseline-update", "--reason", "真清账")
        self.assertEqual(code, 0, out)


class WakeCallTest(unittest.TestCase):
    """类十四＋新写法明文口径：唤醒面取位调用的实参不是位置字面；含「/」的另计。

    背景（B-28a）：`_wake.path('键')`／`_wake.path_join('键','片段',…)`／`_wake.rel('键','片段')`
    是**按键取的新写法**——键与片段都不是仓位置字面，不该计入任何既有类；
    但**多段写进单参**（`_wake.path_join('键','a/b')`）运行时 pathreg 必拒（「非法路径片段」），
    静态面原先无人报 ⇒ 另立一类 ``wake_segment_slash``。
    """

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_negative_wake_path_is_clean(self):
        """新写法 `_wake.path('键')` → 0 计入（任何类都不计）。"""
        src = "import desk_wake as _wake\nX = _wake.path('core_law')\n"
        self.assertEqual(_counts(src, self.ctx), {})

    def test_negative_wake_path_join_one_segment_each_is_clean(self):
        """新写法 `_wake.path_join('键','a','b')`（一段一个参数）→ 0 计入。"""
        src = "import desk_wake as _wake\nX = _wake.path_join('core_law','a','b')\n"
        self.assertEqual(_counts(src, self.ctx), {})

    def test_negative_wake_rel_is_clean(self):
        """新写法 `_wake.rel('键','片段')` → 0 计入。"""
        src = "import desk_wake as _wake\nX = _wake.rel('core_law','a')\n"
        self.assertEqual(_counts(src, self.ctx), {})

    def test_negative_wake_path_unchecked_is_clean(self):
        """新写法 `_wake.path_unchecked('键')` → 0 计入。"""
        src = "import desk_wake as _wake\nX = _wake.path_unchecked('core_law')\n"
        self.assertEqual(_counts(src, self.ctx), {})

    def test_negative_wake_optional_is_clean(self):
        """新写法 `_wake.optional('键')` → 0 计入。"""
        src = "import desk_wake as _wake\nX = _wake.optional('core_law')\n"
        self.assertEqual(_counts(src, self.ctx), {})

    def test_positive_wake_segment_slash(self):
        """多段写进单参 → 计 `wake_segment_slash`（运行时 pathreg 必拒这种写法）。"""
        src = "import desk_wake as _wake\nX = _wake.path_join('core_law','a/b')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("wake_segment_slash", 0), 1)

    def test_positive_wake_rel_segment_slash(self):
        """`rel` 的实参里含斜杠 → 同样计 `wake_segment_slash`。"""
        src = "import desk_wake as _wake\nX = _wake.rel('core_law','a/b')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("wake_segment_slash", 0), 1)

    def test_negative_wake_single_segment_not_counted(self):
        """一段一个参数 → 不计 `wake_segment_slash`（负例不误伤）。"""
        src = "import desk_wake as _wake\nX = _wake.path_join('core_law','a','b')\n"
        self.assertEqual(_counts(src, self.ctx).get("wake_segment_slash", 0), 0)

    def test_negative_plain_position_literal_still_counted(self):
        """负例不误伤：老写法（位置字面量）照旧计 `position_literal`。"""
        src = "open('core/law/x.toml')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_negative_wake_call_with_layout_prefix_not_position_literal(self):
        """唤醒面实参即便长得像位置串，也不算位置字面（明文口径）。"""
        src = "import desk_wake as _wake\nX = _wake.path('core/law/x.toml')\n"
        self.assertEqual(_counts(src, self.ctx).get("position_literal", 0), 0)


class PositionFlowTest(unittest.TestCase):
    """裁定 §一 第一条：用途判据——流到汇点才计；流不到不计；判不出照旧计。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_literal_flows_to_open(self):
        """正例：字面直接喂 ``open`` → 计（汇点实参）。"""
        src = "open('core/law/x.toml')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_positive_variable_flows_to_path(self):
        """正例：变量流到 ``Path(...)`` 再接读件 → 计。"""
        src = "from pathlib import Path\np = 'core/law/x.toml'\ntext = Path(p).read_text()\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_positive_name_used_as_path_segment(self):
        """正例：变量喂进 ``/`` 拼路径 → 计。"""
        src = "from pathlib import Path\nseg = 'core/law/x.toml'\np = Path('.') / seg\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_negative_message_only_not_counted(self):
        """负例：只进 ``print`` 的报错文案 → 不计。"""
        src = "print('core/law/x.toml 找不到')\n"
        self.assertEqual(_counts(src, self.ctx).get("position_literal", 0), 0)

    def test_unknown_module_constant_unread_still_counted(self):
        """判不出→计：模块级常量件内从不读（可被别的件 import 拿去拼路径）→ 照旧计。"""
        src = "MSG = 'core/law/x.toml 是散文字面'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_negative_local_unread_name_not_counted(self):
        """负例：函数内局部名字赋了从不读（出不了函数）→ 不计。"""
        src = "def f():\n    msg = 'core/law/x.toml 是散文字面'\n"
        self.assertEqual(_counts(src, self.ctx).get("position_literal", 0), 0)

    def test_unknown_module_constant_via_unread_alias_still_counted(self):
        """判不出→计：模块级 ``A`` 只被 ``B = A`` 读过、``B`` 从不读 → 经 B 可达仍计。"""
        src = "A = 'core/law/x.toml'\nB = A\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_unknown_function_still_counted(self):
        """判不出：变量传给未知函数 → 照旧计。"""
        src = "p = 'core/law/x.toml'\nrun(p)\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_return_value_still_counted(self):
        """判不出：字面被 return 出去 → 照旧计。"""
        src = "def f():\n    return 'core/law/x.toml'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_object_attribute_store_still_counted(self):
        """判不出：字面存进对象属性 → 照旧计。"""
        src = "class C:\n    rel = 'core/law/x.toml'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)


class TextSinkTest(unittest.TestCase):
    """文本汇点闭集（R40-G1 笔一）：argparse 文案位与打印位里的位置串不计；其余照旧计。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_positive_help_text_not_counted(self):
        """正例：``add_argument(help=…)`` 文案里的仓内位置串不计。"""
        src = ("import argparse\n"
               "p = argparse.ArgumentParser()\n"
               "p.add_argument('--x', help='core/law/x.toml 是缺省落位')\n")
        self.assertEqual(_counts(src, self.ctx).get("position_literal", 0), 0)

    def test_positive_help_absolute_not_counted_but_other_use_counts(self):
        """正例：``description=`` 文案里的仓内绝对路径不计；同一字面在件内别处取位则那一处照计。"""
        only_help = ("import argparse\n"
                     "def main():\n"
                     "    p = argparse.ArgumentParser()\n"
                     "    p.add_argument('--x', help='/srv/repo/core/law/x.toml 缺省位')\n")
        self.assertEqual(_counts(only_help, self.ctx).get("position_literal", 0), 0)
        help_and_open = ("import argparse\n"
                         "A = '/srv/repo/core/law/x.toml'\n"
                         "p = argparse.ArgumentParser()\n"
                         "p.add_argument('--x', help=A)\n"
                         "open(A)\n")
        self.assertGreaterEqual(_counts(help_and_open, self.ctx).get("position_literal", 0), 1)

    def test_positive_print_only_not_counted(self):
        """正例：只被 ``print`` 的位置串不计（内层未知调用的文案同属打印位）。"""
        src = "print('core/law/x.toml')\n"
        self.assertEqual(_counts(src, self.ctx).get("position_literal", 0), 0)
        nested = "import json\nprint(json.dumps({'detail': 'py/guard.py --selftest'}))\n"
        self.assertEqual(_counts(nested, self.ctx).get("position_literal", 0), 0)

    def test_positive_stderr_write_not_counted(self):
        """正例：只被 ``sys.stderr.write`` 的位置串不计。"""
        src = "import sys\nsys.stderr.write('core/law/x.toml 缺件\\n')\n"
        self.assertEqual(_counts(src, self.ctx).get("position_literal", 0), 0)

    def test_negative_print_and_open_counts(self):
        """负例：同一位置串既被 print 又被拿去开文件 → 计。"""
        src = "P = 'core/law/x.toml'\nprint(P)\nopen(P)\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_negative_print_rebound_counts(self):
        """负例：``print`` 在件内被重新绑定 → 不是内建打印位，照旧计。"""
        src = "print = lambda *a: None\nprint('core/law/x.toml')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_negative_unknown_function_counts(self):
        """负例：位置串传给别的未知函数 → 照旧计。"""
        src = "p = 'core/law/x.toml'\nrun(p)\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_negative_module_constant_unread_counts(self):
        """负例：模块级没被读过的位置串常量 → 照旧计（本笔不动这条）。"""
        src = "MSG = 'core/law/x.toml'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)


class TextSinkBindingTest(unittest.TestCase):
    """R40-G2 笔一：「打印位／文案位不计」收紧到拿得准——绑定面全覆盖，只收紧。

    十四个用例即独立验收 R40-v6 的十一条旁路探针＋三条补例（期望「计」＝该位置串要计入）。
    每条「计」用例都在报告里做过反转实验（把绑定拿掉确认它变「不计」，再还原）。
    """

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def _pl(self, src: str) -> int:
        return _counts(src, self.ctx).get("position_literal", 0)

    def test_probe01_print_then_open_counts(self):
        """①同一个位置串先 print 再 open → 计（真汇点优先）。"""
        self.assertGreaterEqual(self._pl("P = 'core/law/x.toml'\nprint(P)\nopen(P)\n"), 1)

    def test_probe02_parameter_named_print_counts(self):
        """②形参名叫 ``print`` → 计（内建被遮住，打印位不成立）。"""
        self.assertGreaterEqual(
            self._pl("def f(print):\n    print('core/law/x.toml')\n"), 1)

    def test_probe03_with_as_print_counts(self):
        """③``with … as print`` → 计。"""
        self.assertGreaterEqual(
            self._pl("with open('x.txt') as print:\n    print('core/law/x.toml')\n"), 1)

    def test_probe04_except_as_print_counts(self):
        """④``except … as print`` → 计。"""
        self.assertGreaterEqual(
            self._pl("try:\n    pass\nexcept Exception as print:\n"
                     "    print('core/law/x.toml')\n"), 1)

    def test_probe05_comprehension_target_print_counts(self):
        """⑤推导式目标叫 ``print`` → 计。"""
        self.assertGreaterEqual(
            self._pl("def f():\n    ys = [print('core/law/x.toml') for print in [1]]\n"), 1)

    def test_probe06_walrus_rebind_counts(self):
        """⑥海象赋值改绑 ``print`` → 计。"""
        self.assertGreaterEqual(
            self._pl("x = (print := lambda *a: None)\nprint('core/law/x.toml')\n"), 1)

    def test_probe07_globals_rebind_counts(self):
        """⑦``globals()['print']`` 改绑 → 计（整件不算有打印位）。"""
        self.assertGreaterEqual(
            self._pl("globals()['print'] = open\nprint('core/law/x.toml')\n"), 1)

    def test_probe08_stdout_assigned_counts(self):
        """⑧``sys.stdout = open(...)`` 之后 ``sys.stdout.write(...)`` → 计。"""
        src = ("import sys\nsys.stdout = open('out.txt', 'w')\n"
               "sys.stdout.write('core/law/x.toml')\n")
        self.assertGreaterEqual(self._pl(src), 1)

    def test_probe09_from_import_add_argument_counts(self):
        """⑨``from foo import add_argument`` 后的 ``add_argument(help=…)`` → 计。"""
        src = ("import argparse\nfrom foo import add_argument\n"
               "add_argument(help='core/law/x.toml')\n")
        self.assertGreaterEqual(self._pl(src), 1)

    def test_probe10_getattr_parser_counts(self):
        """⑩``getattr(argparse, 'ArgumentParser')(...)`` → 计。"""
        src = ("import argparse\n"
               "getattr(argparse, 'ArgumentParser')(description='core/law/x.toml')\n")
        self.assertGreaterEqual(self._pl(src), 1)

    def test_probe11_print_fstring_not_counted(self):
        """⑪``print(f\"{'…'}\")`` → 不计（仍是内建打印位）。"""
        self.assertEqual(self._pl("print(f\"{'core/law/x.toml'}\")\n"), 0)

    def test_probe12_attribute_print_counts(self):
        """⑫属性调用 ``x.print('…')`` → 计（只有裸名字算打印位）。"""
        self.assertGreaterEqual(self._pl("x.print('core/law/x.toml')\n"), 1)

    def test_probe13_from_argparse_parser_not_counted(self):
        """⑬``from argparse import ArgumentParser`` 后的 ``ArgumentParser(description=…)`` → 不计。"""
        src = ("from argparse import ArgumentParser\n"
               "ArgumentParser(description='core/law/x.toml')\n")
        self.assertEqual(self._pl(src), 0)

    def test_probe14_argparse_import_bare_add_argument_not_counted(self):
        """⑭``import argparse`` 后的 ``add_argument(help=…)`` → 不计。"""
        src = "import argparse\nadd_argument(help='core/law/x.toml')\n"
        self.assertEqual(self._pl(src), 0)

    def test_argparse_import_missing_help_counts(self):
        """收紧：件内没有 argparse 的导入 → 文案位不成立，``help=`` 照旧计。"""
        self.assertGreaterEqual(self._pl("p.add_argument(help='core/law/x.toml')\n"), 1)

    def test_sys_not_module_level_import_counts(self):
        """收紧：``sys`` 不是模块级 ``import sys`` 绑的（这里函数内 import）→ 打印位不成立。"""
        src = ("def f():\n    import sys\n    sys.stderr.write('core/law/x.toml')\n")
        self.assertGreaterEqual(self._pl(src), 1)

    def test_class_name_print_counts(self):
        """收紧：``class print`` 也是绑定 → 打印位不成立。"""
        self.assertGreaterEqual(
            self._pl("class print:\n    pass\nprint('core/law/x.toml')\n"), 1)

    def test_global_decl_print_counts(self):
        """收紧：``global print`` 声明也算绑定 → 打印位不成立。"""
        src = ("def f():\n    global print\n    print('core/law/x.toml')\n")
        self.assertGreaterEqual(self._pl(src), 1)



class CleanFileTest(unittest.TestCase):
    """R40-G3 笔一：「干净件」判法——件内出现任一动态写法，整件不算有打印位／文案位。

    十二条用例即复验报告 R40-v6b 的十二条旁路探针（旧判法全「不计」，本笔全应收成「计」），
    另加两条：件内无关的 ``globals()``／``setattr(...)`` 也把整件的打印位／文案位判掉。
    每条「计」用例都在报告里做过反转实验（把动态写法拿掉确认变「不计」，再还原）。
    """

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def _pl(self, src: str) -> int:
        return _counts(src, self.ctx).get("position_literal", 0)

    def test_bypass01_import_builtins_as_alias(self):
        """①``import builtins as b; b.print = open`` → 计。"""
        self.assertGreaterEqual(
            self._pl("import builtins as b\nb.print = open\nprint('core/law/x.toml')\n"), 1)

    def test_bypass02_builtins_dunder_name(self):
        """②``__builtins__['print'] = open`` → 计。"""
        self.assertGreaterEqual(
            self._pl("__builtins__['print'] = open\nprint('core/law/x.toml')\n"), 1)

    def test_bypass03_exec_rebind(self):
        """③``exec("print = open")`` → 计。"""
        self.assertGreaterEqual(
            self._pl('exec("print = open")\nprint(\'core/law/x.toml\')\n'), 1)

    def test_bypass04_globals_update(self):
        """④``globals().update({...})`` → 计。"""
        self.assertGreaterEqual(
            self._pl("globals().update({'print': open})\nprint('core/law/x.toml')\n"), 1)

    def test_bypass05_setattr_builtins_dunder(self):
        """⑤``setattr(__builtins__, ...)`` → 计。"""
        self.assertGreaterEqual(
            self._pl("setattr(__builtins__, 'print', open)\nprint('core/law/x.toml')\n"), 1)

    def test_bypass06_vars_builtins_subscript(self):
        """⑥``vars(__builtins__)[...] =`` → 计。"""
        self.assertGreaterEqual(
            self._pl("vars(__builtins__)['print'] = open\nprint('core/law/x.toml')\n"), 1)

    def test_bypass07_match_capture_print(self):
        """⑦``match v: case print:`` → 计（``match`` 语句出现即算）。"""
        src = "match v:\n    case print:\n        print('core/law/x.toml')\n"
        self.assertGreaterEqual(self._pl(src), 1)

    def test_bypass08_import_builtins_alias_setattr(self):
        """⑧``import builtins as B`` + ``setattr(B, ...)`` → 计。"""
        self.assertGreaterEqual(
            self._pl("import builtins as B\nsetattr(B, 'print', open)\n"
                     "print('core/law/x.toml')\n"), 1)

    def test_bypass09_sys_modules_builtins(self):
        """⑨``sys.modules['builtins'].print =`` → 计。"""
        self.assertGreaterEqual(
            self._pl("import sys\nsys.modules['builtins'].print = open\n"
                     "print('core/law/x.toml')\n"), 1)

    def test_bypass10_locals_subscript(self):
        """⑩``locals()['print'] =`` → 计。"""
        self.assertGreaterEqual(
            self._pl("locals()['print'] = open\nprint('core/law/x.toml')\n"), 1)

    def test_bypass11_builtins_dict_subscript(self):
        """⑪``builtins.__dict__['print'] =`` → 计。"""
        self.assertGreaterEqual(
            self._pl("import builtins\nbuiltins.__dict__['print'] = open\n"
                     "print('core/law/x.toml')\n"), 1)

    def test_bypass12_vars_globals_subscript(self):
        """⑫``vars(globals())[...] =`` → 计。"""
        self.assertGreaterEqual(
            self._pl("vars(globals())['print'] = open\nprint('core/law/x.toml')\n"), 1)

    def test_unrelated_globals_kills_print_sink(self):
        """新例一：件内别处有一个与打印无关的 ``globals()`` → 同件的 ``print`` 也照计。"""
        src = "print('core/law/x.toml')\n\n\ndef f():\n    return globals()\n"
        self.assertGreaterEqual(self._pl(src), 1)

    def test_unrelated_setattr_kills_text_sink(self):
        """新例二：件内有一个无关的 ``setattr(...)`` → 同件的 ``help=`` 文案位也照计。"""
        src = ("import argparse\n"
               "p = argparse.ArgumentParser()\n"
               "p.add_argument('--x', help='core/law/x.toml')\n"
               "setattr(p, 'y', 1)\n")
        self.assertGreaterEqual(self._pl(src), 1)

    def test_clean_file_keeps_sinks(self):
        """对照：干净件里的 ``print``／``help=`` 照旧不计（判法没放宽也没误伤）。"""
        self.assertEqual(self._pl("print('core/law/x.toml')\n"), 0)
        help_src = ("import argparse\n"
                    "p = argparse.ArgumentParser()\n"
                    "p.add_argument('--x', help='core/law/x.toml')\n")
        self.assertEqual(self._pl(help_src), 0)


class ExemptionLiteralPinTest(unittest.TestCase):
    """R40-G2 笔二：逐行豁免钉字面——「件＋类＋行号＋字面」四样都对才豁免。

    实证（R40-v6）：把 ``ruling.py`` 第 36 行换成 ``open('core/law/assets.toml')`` 送判，
    旧判法（件＋类＋行号）仍豁免——件改过之后同行换了别的位置串，就白放过去了。
    """

    FILE = "toolkit/devices/ruling/src/ruling.py"
    LINE = 36
    LIT = "位置串字面量 'docs/[\\\\w./-]*\\\\.md'"

    def test_four_way_match_exempts(self):
        """四样都对 → 豁免。"""
        self.assertIsNotNone(
            hg.exemption_reason(self.FILE, self.LINE, "position_literal", self.LIT))

    def test_same_line_other_literal_counts(self):
        """同行换字面 → 不豁免（照计）：验收方的实证。"""
        self.assertIsNone(hg.exemption_reason(
            self.FILE, self.LINE, "position_literal",
            "位置串字面量 'core/law/assets.toml'"))

    def test_line_drift_counts(self):
        """唯一字面随动仍豁免；重复字面漂了不豁免；未给命中数时保守（R40-W6-exempt）。"""
        self.assertIsNotNone(hg.exemption_reason(
            self.FILE, self.LINE + 1, "position_literal", self.LIT, 1))
        self.assertIsNone(hg.exemption_reason(
            self.FILE, self.LINE + 1, "position_literal", self.LIT, 2))
        self.assertIsNone(hg.exemption_reason(
            self.FILE, self.LINE + 1, "position_literal", self.LIT))

    def test_class_drift_counts(self):
        """类不对 → 不豁免。"""
        self.assertIsNone(hg.exemption_reason(
            self.FILE, self.LINE, "segment_rebuild", self.LIT))

    def test_every_row_pins_lits_as_long_as_lines(self):
        """逐行豁免条目的 ``lits`` 与 ``lines`` 必须等长。"""
        for row in hg.EXEMPTIONS:
            if row.get("lines") is None:
                continue
            with self.subTest(file=row["file"]):
                self.assertEqual(len(row.get("lits") or []), len(row["lines"]))

    def test_whole_file_exemption_still_by_file(self):
        """整件豁免（无 ``lines``）照旧按件认。"""
        self.assertIsNotNone(hg.exemption_reason(
            "toolkit/devices/hardcoding-guard/src/hardcoding_guard.py", 1, "anything", "x"))

    def test_dead_line_never_exempts(self):
        """字面记空（该行现已无命中）的行不再豁免任何字面。"""
        self.assertIsNone(hg.exemption_reason(
            "toolkit/shared/pathreg/src/pathreg/__init__.py", 30, "position_literal",
            "位置串字面量 'core/law/x.toml'"))


class ExemptionLineDriftScanTest(unittest.TestCase):
    """R40-W6-exempt：唯一字面随动仍豁免、重复字面退回精确行号（走 ``file_hits_detail`` 全路径）。"""

    REL = "toolkit/devices/hardcoding-guard/tests/fixture_line_drift.py"

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})
        self.lit = "位置串字面量 'core/law/x.toml'"

    def _scan(self, src: str, rows: list[dict]):
        with mock.patch.object(hg, "EXEMPTIONS", tuple(rows)):
            return hg.file_hits_detail(self.ctx, self.REL, src.encode("utf-8"))

    def _row(self, lines: list[int], lits: list[str],
             cls: str = "position_literal") -> dict:
        return {"file": self.REL, "class": cls, "lines": lines, "lits": lits,
                "reason": "夹具逐行豁免"}

    def test_unique_literal_line_drift_exempts(self):
        """① 豁免行上方插空行 → 字面全件唯一，行号漂了仍豁免（计数 0）。"""
        src = "import x\n\nP = 'core/law/x.toml'\n"
        counts, _lines, exempt, _lits = self._scan(src, [self._row([2], [self.lit])])
        self.assertEqual(counts, {}, counts)
        self.assertEqual(len(exempt), 1, exempt)
        self.assertEqual(exempt[0]["line"], 3)

    def test_second_same_literal_turns_red(self):
        """② 同件加第二次同字面 → 重复即失效：只豁免钉的那行，另一行照计（计数涨）。"""
        src = ("import x\n"
               "A = 'core/law/x.toml'\n"
               "B = 'core/law/x.toml'\n")
        counts, _lines, exempt, _lits = self._scan(src, [self._row([2], [self.lit])])
        self.assertEqual(counts.get("position_literal"), 1, counts)
        self.assertEqual(len(exempt), 1, exempt)
        self.assertEqual(exempt[0]["line"], 2)

    def test_same_line_other_literal_counts_scan(self):
        """③ 同行换字面 → 不豁免（照计）。"""
        src = "import x\nP = 'core/law/y.toml'\n"
        counts, _lines, exempt, _lits = self._scan(src, [self._row([2], [self.lit])])
        self.assertEqual(counts.get("position_literal"), 1, counts)
        self.assertEqual(exempt, [])

    def test_duplicate_literal_line_drift_counts(self):
        """④ 重复字面挪行号 → 不豁免（两处都照计）。"""
        src = ("import x\n"
               "A = 'core/law/x.toml'\n"
               "B = 'core/law/x.toml'\n")
        counts, _lines, exempt, _lits = self._scan(src, [self._row([4], [self.lit])])
        self.assertEqual(counts.get("position_literal"), 2, counts)
        self.assertEqual(exempt, [])

    def test_whole_file_exemption_unaffected(self):
        """⑤ 整件豁免（无 ``lines``）不受影响：照旧按件认。"""
        src = ("import x\n"
               "A = 'core/law/x.toml'\n"
               "B = 'core/law/y.toml'\n")
        counts, _lines, exempt, _lits = self._scan(
            src, [{"file": self.REL, "reason": "夹具整件豁免"}])
        self.assertEqual(counts, {}, counts)
        self.assertEqual(len(exempt), 2, exempt)


class TempdirBaseTest(unittest.TestCase):
    """裁定 §一 第二条：临时目录派生的拼段不计 ``segment_rebuild``；其余基底照旧计。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_negative_temporary_directory_context(self):
        """负例：``with TemporaryDirectory() as td`` 派生 → 不计。"""
        src = ("import tempfile\nfrom pathlib import Path\n"
               "with tempfile.TemporaryDirectory() as td:\n"
               "    p = Path(td) / 'core'\n")
        self.assertEqual(_counts(src, self.ctx).get("segment_rebuild", 0), 0)

    def test_negative_mkdtemp_one_step_wrap(self):
        """负例：``Path(mkdtemp())`` 一步包装再赋名 → 不计。"""
        src = ("import tempfile\nfrom pathlib import Path\n"
               "td = Path(tempfile.mkdtemp())\np = td / 'core'\n")
        self.assertEqual(_counts(src, self.ctx).get("segment_rebuild", 0), 0)

    def test_positive_repo_root_base(self):
        """正例：基底不是临时目录（仓根变量）→ 照旧计。"""
        src = "from pathlib import Path\nROOT = Path('/srv/r')\np = ROOT / 'core'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("segment_rebuild", 0), 1)

    def test_positive_parameter_base(self):
        """判不出：基底是形参 → 照旧计。"""
        src = "def f(root):\n    return root / 'core'\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("segment_rebuild", 0), 1)


class OutsideRepoAbsoluteTest(unittest.TestCase):
    """裁定 §一 第三条：仓外绝对路径不计 ``position_literal``；仓内绝对路径照旧计。"""

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})
        self.ctx.root = Path("/srv/fixture-repo")

    def test_negative_outside_absolute(self):
        """负例：仓根之外的绝对路径 → 不计。"""
        src = "open('/Users/someone/other-project/.venv/bin/python')\n"
        self.assertEqual(_counts(src, self.ctx).get("position_literal", 0), 0)

    def test_positive_absolute_under_root(self):
        """正例：绝对路径落在本仓根之下 → 照旧计。"""
        src = "open('/srv/fixture-repo/core/law/x.toml')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)

    def test_positive_absolute_with_layout_suffix(self):
        """正例：绝对路径的后缀对上仓内布局段（别的检出／生产路径） → 照旧计。"""
        src = "open('/Users/moc/workspaces/SiAgent/sihankor/core/law/x.toml')\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("position_literal", 0), 1)


class PathReadRequiredWakeTest(unittest.TestCase):
    """「读件前须查件」对唤醒面怎么判（R202）：按类的本意，不整体排除唤醒面。

    类的本意＝读必需件要走**查件**的取法（缺件即抛 missing_path）。
    唤醒面的查件形（path／path_join）接读件＝已走查件取法 ⇒ 不计入；
    唤醒面的不查件形（path_unchecked／optional）接读件 ⇒ 计入；
    登记面（PATHS 之类）path 接读件 ⇒ 照旧计入。
    """

    def setUp(self):
        self.ctx = _ctx({"core_law": {"id": "core_law", "current": "core/law",
                                       "target": "core/law", "kind": "directory"}})

    def test_negative_wake_path_then_read_not_counted(self):
        """唤醒面查件形 path 接读件 → 不计入（已走查件取法）。"""
        src = "import desk_wake as _wake\nX = _wake.path('core_law').read_text()\n"
        self.assertEqual(_counts(src, self.ctx).get("path_read_required", 0), 0)

    def test_negative_wake_path_join_then_read_not_counted(self):
        """唤醒面查件形 path_join 接读件 → 不计入。"""
        src = "import desk_wake as _wake\nX = _wake.path_join('core_law','a').read_text()\n"
        self.assertEqual(_counts(src, self.ctx).get("path_read_required", 0), 0)

    def test_positive_wake_path_unchecked_then_read_counted(self):
        """唤醒面不查件形 path_unchecked 接读件 → 计入（缺件即红的判据被绕开了）。"""
        src = "import desk_wake as _wake\nX = _wake.path_unchecked('core_law').read_text()\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("path_read_required", 0), 1)

    def test_positive_wake_optional_then_read_counted(self):
        """唤醒面不查件形 optional 接读件 → 计入。"""
        src = "import desk_wake as _wake\nX = _wake.optional('core_law').read_text()\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("path_read_required", 0), 1)

    def test_positive_registry_path_then_read_counted(self):
        """登记面 path 接读件 → 照旧计入（这一类的老口径不动）。"""
        src = "PATHS = paths\nX = PATHS.path('core_law').read_text()\n"
        self.assertGreaterEqual(_counts(src, self.ctx).get("path_read_required", 0), 1)

    def test_negative_wake_path_for_write_target_not_counted(self):
        """负例不误伤：唤醒面 path 取写入目标 → 不计入。"""
        src = "import desk_wake as _wake\nX = _wake.path('generated')\n"
        self.assertEqual(_counts(src, self.ctx).get("path_read_required", 0), 0)


class SameCountSwapTest(unittest.TestCase):
    """同数替换（洞一）：同件同类计数持平、字面换一条 → 红；对照三型不误伤。

    命中源＝``position_literal``（布局段字面；夹具键表段＝``generated``）。
    """

    A = "open('generated/a.json')\n"
    B = "open('generated/b.json')\n"
    AB = "open('generated/a.json')\nopen('generated/b.json')\n"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-swap-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)

    def _run(self, *args):
        return _run_main(self.root, *args, block=True)

    def test_same_count_swap_is_red(self):
        """计数 1→1、字面 a→b（旧侧没有的字面冒出来）→ 红，红类含 same_count_swap。"""
        rev = _commit(self.root, {"pkg/a.py": self.A}, "基线")
        _write_baseline_file(self.root, rev)
        _commit(self.root, {"pkg/a.py": self.B}, "换字面")
        code, out = self._run("--rev", "HEAD")
        self.assertEqual(code, 1, out)
        swaps = out["detail"]["growth"].get("same_count_swap", [])
        self.assertTrue(swaps, out["detail"])
        item = swaps[0]
        self.assertEqual(item["file"], "pkg/a.py")
        self.assertEqual(item["class"], "position_literal")
        self.assertTrue(any("generated/b.json" in x for x in item["added"]), item)

    def test_delete_literal_only_is_green(self):
        """对照：只删一条字面（计数降）→ 不红。"""
        rev = _commit(self.root, {"pkg/a.py": self.AB}, "基线")
        _write_baseline_file(self.root, rev)
        _commit(self.root, {"pkg/a.py": self.A}, "删一条字面")
        code, out = self._run("--rev", "HEAD")
        self.assertEqual(code, 0, out)
        self.assertEqual(out["detail"]["growth"], {}, out["detail"])

    def test_count_growth_still_file_growth(self):
        """对照：计数涨仍走 file_growth（不重复记 same_count_swap）。"""
        rev = _commit(self.root, {"pkg/a.py": self.A}, "基线")
        _write_baseline_file(self.root, rev)
        _commit(self.root, {"pkg/a.py": self.AB}, "涨一条")
        code, out = self._run("--rev", "HEAD")
        self.assertEqual(code, 1, out)
        growth = out["detail"]["growth"]
        self.assertTrue(growth.get("file_growth"), growth)
        self.assertFalse(growth.get("same_count_swap"), growth)


class LiteralBaselineTest(unittest.TestCase):
    """字面集进基线（第四闸）与 ``--repin``（人签重钉）。"""

    A = SameCountSwapTest.A
    B = SameCountSwapTest.B

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-lit-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)

    def _run(self, *args):
        return _run_main(self.root, *args, block=True)

    def _baseline_path(self) -> Path:
        return self.root / "generated" / "enforcement" / "hardcode-baseline.json"

    def _seed_baseline_committed(self):
        rev = _commit(self.root, {"pkg/a.py": self.A}, "基线")
        _write_baseline_file(self.root, rev)
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "基线入册")

    def test_new_literal_refused(self):
        """字面进基线被拒：新基线出现旧基线没有的字面（同数）= 拒写。"""
        self._seed_baseline_committed()
        _commit(self.root, {"pkg/a.py": self.B}, "换字面")
        code, out = self._run("--baseline-update", "--reason", "想换字面")
        self.assertEqual(code, 1, out)
        self.assertIn("字面集", out["detail"]["baseline_update"], out["detail"])

    def test_repin_writes_and_marks(self):
        """``--repin`` 可写且写出 ``repin: true``。"""
        self._seed_baseline_committed()
        _commit(self.root, {"pkg/a.py": self.B}, "换字面")
        code, out = self._run("--baseline-update", "--repin", "--reason", "人签重钉")
        self.assertEqual(code, 0, out)
        payload = json.loads(self._baseline_path().read_text(encoding="utf-8"))
        self.assertTrue(payload.get("repin"), payload)
        self.assertEqual(payload.get("schema"), hg.BASELINE_SCHEMA, payload)


class LegacyBaselineV1Test(unittest.TestCase):
    """旧版式（@1 无 lits）：影子态只报、真拦态非零、无 repin 拒写。"""

    A = SameCountSwapTest.A

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-v1-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)
        rev = _commit(self.root, {"pkg/a.py": self.A}, "基线")
        ctx = hg.Ctx(self.root)
        totals, per_file, _l, _e, _lits = hg.scan_tree(ctx, hg.tree_files(self.root, rev))
        payload = {"schema": hg.LEGACY_BASELINE_SCHEMA, "rev": rev, "counts": totals,
                   "files": per_file, "classes": list(hg.CLASSES), "reason": "旧版式夹具"}
        payload["digest"] = hg.baseline_digest(payload)
        path = self.root / "generated" / "enforcement" / "hardcode-baseline.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                        encoding="utf-8")
        _git(self.root, "add", "generated/enforcement/hardcode-baseline.json")
        _git(self.root, "commit", "-q", "-m", "旧版式基线入册")

    def test_shadow_reports_but_exits_zero(self):
        code, text = _run_text(self.root, "--rev", "HEAD", block=False, signoff=False)
        self.assertEqual(code, 0, text)
        self.assertIn("基线旧版式：判不了同数替换", text)

    def test_block_is_fail_closed_nonzero(self):
        code, out = _run_main(self.root, "--rev", "HEAD", block=True)
        self.assertEqual(code, 1, out)
        self.assertIn("旧版式", out["detail"]["baseline_version"], out["detail"])

    def test_update_without_repin_refused(self):
        code, out = _run_main(self.root, "--baseline-update", "--reason", "无重钉")
        self.assertEqual(code, 1, out)
        self.assertIn("旧版式", out["detail"]["baseline_update"], out["detail"])


class BaselineSignoffTest(unittest.TestCase):
    """基线件须有人签（只读判据）：未签红／已签绿／被撤红／声明不符红。

    造页用共享库纯函数 ``build_page``（不写页根、不碰生产）；包仓与声明件住临时目录。
    """

    PH = "ph:" + "f" * 16

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="guard-signoff-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        _init_repo(self.root)
        _seed_key_table(self.root)
        rev = _commit(self.root, {"pkg/a.py": "X = 1\n"}, "基线树")
        self.bpath = _write_baseline_file(self.root, rev)
        self.sha = __import__("hashlib").sha256(self.bpath.read_bytes()).hexdigest()
        self.tmp = Path(tempfile.mkdtemp(prefix="guard-signoff-aux-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.assets = self.tmp / "assets.toml"
        self.pdir = self.tmp / "packets"
        self.pdir.mkdir()
        self._write_assets("sha256:" + self.sha)
        self._write_packet()

    def _write_assets(self, value: str, aid: str = "A9"):
        self.assets.write_text(
            "[[asset]]\n"
            f'id = "{aid}"\n'
            'path = "generated/enforcement/hardcode-baseline.json"\n'
            'pointer = "<whole-file>"\n'
            f'value = "{value}"\n'
            'basis = "夹具：签核判据自测"\n',
            encoding="utf-8")

    def _write_packet(self, aid: str = "A9"):
        doc = {"packet_hash": self.PH, "tier": "D1", "disposition": "packet",
               "changes": [{"fact_id": "assert:" + aid, "kinds": []}],
               "change_detail": [{"fact_id": "assert:" + aid, "kinds": [],
                                  "detail": {"file_sha256": self.sha,
                                             "value": "sha256:" + self.sha,
                                             "path": "generated/enforcement/hardcode-baseline.json",
                                             "pointer": "<whole-file>"}}]}
        (self.pdir / ("assert-%s.json" % aid)).write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def _policy(self):
        try:
            from page_ledger.policy import load_policy
        except Exception as exc:                     # 共享库不可导入 → 跳过（不假绿）
            self.skipTest(f"page_ledger 不可导入：{exc}")
        return load_policy(str(POLICY_PATH))

    def _genesis_page(self, pol):
        """种一张 genesis 页（签收页要求账非空——其余页不得空父）。"""
        from page_ledger.page import build_page
        ar = "ar:" + "0" * 64
        return build_page(kind="genesis", entity_key=ar,
                          semantic_key={"archive_root": ar},
                          decision={"archive_root": ar, "archive_page_count": 0},
                          public={"archive_root": ar, "archive_page_count": 0,
                                  "ledger_version": "page-v1",
                                  "created_at": "2026-12-12T00:00:00Z"},
                          commitment=None, content_ref=None, refs=[f"archive:{ar}"],
                          parents=(), by="moc", via="signoff-pages-test",
                          batch_id="batch:control", ts="2026-12-12T00:00:00Z",
                          policy=pol, origin="live")

    def _human_page(self, pol, parent_pid):
        from page_ledger.page import build_page
        from page_ledger import signoff_pages as SP
        row = {"kind": "human_signed", "packet_hash": self.PH,
               "signer": "moc", "reason": "夹具人签", "prev": "0" * 16}
        draft = SP.event_to_page_draft(
            row=row, source=SP.legacy_line_digest(row), by="moc", via=SP.VIA_SIGNOFF,
            ts="2026-12-12T00:00:00Z", batch_id="batch:test")
        return build_page(kind=draft["kind"], entity_key=draft["entity_key"],
                          semantic_key=draft["semantic_key"], decision=draft["decision"],
                          public=draft["payload"], commitment=None, content_ref=None,
                          refs=draft.get("refs", ()), parents=(parent_pid,),
                          by=draft["by"], via=draft["via"], batch_id=draft["batch_id"],
                          ts=draft["ts"], policy=pol, origin="live")

    def _retract_page(self, pol, target_pid):
        from page_ledger.page import build_page
        from page_ledger import signoff_pages as SP
        row = {"kind": "signoff_retracted", "packet_hash": self.PH,
               "signer": "moc", "reason": "误签撤单", "prev": "0" * 16}
        draft = SP.event_to_page_draft(
            row=row, source=SP.legacy_line_digest(row), by="moc", via=SP.VIA_SIGNOFF,
            ts="2026-12-12T00:00:00Z", batch_id="batch:test", target_page_id=target_pid)
        return build_page(kind=draft["kind"], entity_key=draft["entity_key"],
                          semantic_key=draft["semantic_key"], decision=draft["decision"],
                          public=draft["payload"], commitment=None, content_ref=None,
                          refs=draft.get("refs", ()), parents=(target_pid,),
                          attests=draft.get("attests"),
                          by=draft["by"], via=draft["via"], batch_id=draft["batch_id"],
                          ts=draft["ts"], policy=pol, origin="live")

    def _signed_chain(self, pol):
        g = self._genesis_page(pol)
        h = self._human_page(pol, g["page_id"])
        return g, h

    def _run(self, pages, *, assets=None, pdir=None):
        ctx = {"assets_path": str(assets if assets is not None else self.assets),
               "packets_dir": str(pdir if pdir is not None else self.pdir),
               "pages": pages}
        return _run_main(self.root, "--rev", "HEAD", block=True, signoff=ctx)

    def test_unsigned_is_red(self):
        code, out = self._run([])
        self.assertEqual(code, 1, out)
        self.assertFalse(out["detail"]["baseline_signoff"]["signed"], out["detail"])
        self.assertIn("未签", out["detail"]["baseline_signoff"]["reason"], out["detail"])

    def test_signed_is_green(self):
        pol = self._policy()
        g, human = self._signed_chain(pol)
        code, out = self._run([g, human])
        self.assertEqual(code, 0, out)
        self.assertTrue(out["detail"]["baseline_signoff"]["signed"], out["detail"])

    def test_retracted_is_red(self):
        pol = self._policy()
        g, human = self._signed_chain(pol)
        retract = self._retract_page(pol, human["page_id"])
        code, out = self._run([g, human, retract])
        self.assertEqual(code, 1, out)
        self.assertFalse(out["detail"]["baseline_signoff"]["signed"], out["detail"])

    def test_declaration_value_mismatch_is_red(self):
        pol = self._policy()
        g, human = self._signed_chain(pol)
        self._write_assets("sha256:" + "0" * 64)
        code, out = self._run([g, human])
        self.assertEqual(code, 1, out)
        self.assertIn("不符", out["detail"]["baseline_signoff"]["reason"], out["detail"])

    def test_missing_packet_store_is_red(self):
        pol = self._policy()
        g, human = self._signed_chain(pol)
        missing = self.tmp / "nope"
        code, out = self._run([g, human], pdir=missing)
        self.assertEqual(code, 1, out)
        self.assertIn("包仓", out["detail"]["baseline_signoff"]["reason"], out["detail"])


if __name__ == "__main__":
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
