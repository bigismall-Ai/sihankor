"""硬编码拦截器自测（每类一正一负；负例故意含违规写法——本件逐件登记豁免）。

跑法（导入环境由命令给，不在本文件改 sys.path）：
    env PYTHONPATH=py python3 -m unittest discover -s toolkit/devices/hardcoding-guard/tests -p test_hardcoding_guard.py -v

本件自测只跑纯函数面（不碰生产、不写账、不改法源）：造小树、走判据函数、比对类计数。
"""
from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src" / "hardcoding_guard.py"
_spec = importlib.util.spec_from_file_location("hardcoding_guard", SRC)
hg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hg)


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


if __name__ == "__main__":
    unittest.main()
