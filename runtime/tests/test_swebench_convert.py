"""真 SWE-bench Verified 数据管线（批⑧）——转换器／镜像映射器／冒烟单的考题。

**假数据自造**：本件只用夹具造的 2–3 行假 parquet（**不下载真数据**）；真数据
的转换在 `bench/swebench/convert.py` 的 CLI 面跑（产物落 bench/questions/swebench-verified/）。

六组考题（照工单）：

  ① 字段映射逐项断言：fail_to_pass 的 JSON 串被 parse／pass_to_pass 按字母序截 30／
     镜像名小写化规则（官方 `__`→`_1776_`）。
  ② 判据形制：gate＝nodes_pass／环境形＝remote-docker（host＋image 必带）；
     走真装载器 `bench.bank._load_question` 验「装载即验」，并造缺参负例。
  ③ 金标补丁逐字进卷：`[material].gold_patch`／`test_patch` 与原文**逐字相同**
     （含反斜杠、引号、三引号等刁钻字符——TOML 编码不得改内容）。
  ④ 映射器规则：大小写／特殊字符（`__`／`::`／`.`／`/`）的大小写化与归一。
  ⑤ coverage 三清单划分：有镜像／无镜像／映射歧义（＋未实测：探测不可达不谎报）。
  ⑥ 冒烟单跨度约束：django ≤ 8、≥12 个仓有题、难度三档齐、总数 20。

跑法：python3 -m unittest discover -s tests -p "test_swebench*.py" -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path


from bench import bank as bankmod                     # noqa: E402
from bench.swebench import convert as conv            # noqa: E402
from bench.swebench import image_map as imap         # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
ROOT = PATHS.get("engine_runtime")

SCHEMA = {
    "categories": ["bugfix_nodes", "bugfix", "gui_web", "recreate"],
    "env_forms": ["local-venv", "remote-docker"],
    "gates": ["nodes_pass", "command"],
    "source_fields": ["origin", "license", "fingerprint"],
    "gate_params": {"nodes_pass": ["fail_to_pass"], "command": ["accept_cmds"]},
    "env_params": {"local-venv": ["repo_url", "base_commit", "install_cmd"],
                   "remote-docker": ["host", "image"]},
}

#: 刁钻金标：反斜杠、单双引号、三引号、Unicode——TOML 编码不得改内容。
TRICKY_PATCH = (
    'diff --git a/x.py b/x.py\n'
    '--- a/x.py\n'
    '+++ b/x.py\n'
    '@@ -1,3 +1,4 @@\n'
    '+    s = "a\\tb\\n"\n'
    "+    t = 'single'\n"
    '+    u = """triple"""\n'
    '+    v = "中文注释"\n'
)
TRICKY_TEST_PATCH = (
    'diff --git a/tests/test_x.py b/tests/test_x.py\n'
    '@@ -0,0 +1,2 @@\n'
    '+def test_x():\n'
    '+    assert "\\n" in "\\n"\n'
)


def _row(instance_id: str, repo: str, *, f2p: list[str], p2p: list[str],
         difficulty: str = "<15 min fix") -> dict:
    return {
        "repo": repo,
        "instance_id": instance_id,
        "base_commit": "basecommit0123456789abcdef",
        "patch": TRICKY_PATCH,
        "test_patch": TRICKY_TEST_PATCH,
        "problem_statement": f"issue body for {instance_id}\n\n```python\nx = 1\n```",
        "hints_text": f"hints for {instance_id}",
        "created_at": "2022-03-04 12:00:00",
        "version": "1.2.3",
        "FAIL_TO_PASS": json.dumps(f2p),
        "PASS_TO_PASS": json.dumps(p2p),
        "environment_setup_commit": "envcommit0123456789abcdef",
        "difficulty": difficulty,
    }


def _fake_parquet(rows: list[dict], path: Path) -> Path:
    """夹具造 parquet（pyarrow；本机没装就 pip install pyarrow，不写进依赖）。"""
    import pyarrow as pa
    import pyarrow.parquet as pq
    table = pa.Table.from_pylist(rows)
    pq.write_table(table, str(path))
    return path


class FakeParquetMixin:
    """2–3 行假 parquet 的公共夹具。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rows = [
            _row("Foo__Bar-1", "foo/bar",
                 f2p=["tests/test_x.py::test_a", "tests/test_x.py::test_b"],
                 p2p=[f"tests/test_x.py::test_p{i:02d}" for i in range(50)]),
            _row("django__django-11099", "django/django",
                 f2p=["tests/test_y.py::test_c"],
                 p2p=["tests/test_y.py::test_q0"], difficulty="1-4 hours"),
            _row("sympy__sympy-20590", "sympy/sympy",
                 f2p=["sympy/test_z.py::test_d"],
                 p2p=["sympy/test_z.py::test_r0"], difficulty="15 min - 1 hour"),
        ]
        self.parquet = _fake_parquet(self.rows, self.tmp / "fake.parquet")
        self.out_dir = self.tmp / "questions"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def books(self) -> list[Path]:
        return sorted(self.out_dir.glob("*.toml"))


class TestFieldMapping(FakeParquetMixin, unittest.TestCase):
    """① 字段映射逐项断言。"""

    def test_fail_to_pass_json_string_is_parsed(self) -> None:
        """FAIL_TO_PASS 在 parquet 里是 JSON 串——必须 parse 成节点清单。"""
        raw = self.rows[0]["FAIL_TO_PASS"]
        self.assertIsInstance(raw, str, "夹具前提：parquet 里是 JSON 字符串")
        record = conv.build_record(self.rows[0])
        self.assertEqual(record["judge"]["fail_to_pass"],
                         ["tests/test_x.py::test_a", "tests/test_x.py::test_b"])

    def test_pass_to_pass_truncated_to_30_in_alphabetical_order(self) -> None:
        """pass_to_pass 只取前 30 条——按**字母序**取头，截断事实随卷落账。"""
        record = conv.build_record(self.rows[0])
        kept = record["judge"]["pass_to_pass"]
        self.assertEqual(len(kept), 30, "全量 50 条必须截到 30")
        self.assertEqual(kept, sorted(kept), "必须按字母序取头")
        self.assertEqual(kept, sorted(self.rows[0]["PASS_TO_PASS"] and
                                      json.loads(self.rows[0]["PASS_TO_PASS"]))[:30])
        self.assertEqual(record["judge"]["pass_to_pass_total"], 50)
        self.assertTrue(record["judge"]["pass_to_pass_truncated"])
        self.assertEqual(record["judge"]["pass_to_pass_truncation"], "alphabetical-head-30")

    def test_pass_to_pass_not_truncated_when_short(self) -> None:
        """不足 30 条时不截（截断标记为假）。"""
        record = conv.build_record(self.rows[1])
        self.assertEqual(record["judge"]["pass_to_pass"],
                         ["tests/test_y.py::test_q0"])
        self.assertFalse(record["judge"]["pass_to_pass_truncated"])

    def test_image_name_lowercased_and_official_rule(self) -> None:
        """镜像名：官方规则（`__`→`_1776_`）＋ 全小写。"""
        record = conv.build_record(self.rows[0])          # instance_id 是大写的
        self.assertEqual(record["env"]["image"],
                         "swebench/sweb.eval.x86_64.foo_1776_bar-1:latest")
        self.assertEqual(record["env"]["image"], record["env"]["image"].lower())

    def test_task_text_is_problem_statement_verbatim(self) -> None:
        """题面＝problem_statement 全量（不截断）；hints 默认不进题面但落材料。"""
        record = conv.build_record(self.rows[0])
        self.assertIn(self.rows[0]["problem_statement"], record["task_text"])
        self.assertNotIn(self.rows[0]["hints_text"], record["task_text"])
        self.assertEqual(record["material"]["hints_text"], self.rows[0]["hints_text"])
        with_hints = conv.build_record(self.rows[0], include_hints=True)
        self.assertIn(self.rows[0]["hints_text"], with_hints["task_text"])


class TestBookShape(FakeParquetMixin, unittest.TestCase):
    """② 判据形制 ＋ 装载即验（走真执法面 `bench.bank._load_question`）。"""

    def setUp(self) -> None:
        super().setUp()
        conv.convert(self.rows, self.out_dir)

    def _load(self, path: Path):
        return bankmod._load_question(path, f"swebench-verified/{path.stem}", SCHEMA)

    def test_gate_and_env_form_shape(self) -> None:
        """gate＝nodes_pass／环境形＝remote-docker（host＋image 必带）。"""
        book = self._load(self.books()[0])
        self.assertEqual(book.gate, "nodes_pass")
        self.assertEqual(book.category, "bugfix_nodes")
        self.assertEqual(book.env["form"], "remote-docker")
        self.assertEqual(book.env["host"], "siinfer")
        self.assertTrue(str(book.env["image"]).startswith("swebench/sweb.eval."))
        self.assertTrue(book.judge["fail_to_pass"])
        self.assertEqual(book.source["origin"],
                         f"swe-bench-verified:{book.id.split('/', 1)[1]}")

    def test_books_pass_fail_closed_loader(self) -> None:
        """生成的卷必须过真装载器的失败关闭（出处三元组／闭集／必带参数）。"""
        for path in self.books():
            book = self._load(path)
            self.assertEqual(sorted(book.source),
                             ["fingerprint", "license", "origin"])

    def test_missing_fail_to_pass_is_rejected(self) -> None:
        """负例：nodes_pass 少 fail_to_pass 即拒载（判据形制由执法面把关）。"""
        path = self.books()[0]
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
        doc["question"]["judge"].pop("fail_to_pass")
        broken = self.tmp / "broken.toml"
        broken.write_text(tomllib.dumps(doc) if hasattr(tomllib, "dumps") else path.read_text(),
                          encoding="utf-8")
        # tomllib 只读——直接改文件文本更稳：删掉 fail_to_pass 数组
        text = path.read_text(encoding="utf-8")
        start = text.index("fail_to_pass = [")
        end = text.index("]", start) + 1
        broken.write_text(text[:start] + text[end:], encoding="utf-8")
        with self.assertRaises(bankmod.BankError):
            self._load(broken)


class TestVerbatimMaterial(FakeParquetMixin, unittest.TestCase):
    """③ 金标补丁逐字进卷。"""

    def test_gold_and_test_patch_verbatim(self) -> None:
        """`[material].gold_patch`／`test_patch` 与原文逐字相同（含反斜杠/三引号）。"""
        conv.convert(self.rows, self.out_dir)
        for path in self.books():
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
            material = doc["material"]
            self.assertEqual(material["gold_patch"], TRICKY_PATCH,
                             "金标补丁必须逐字进卷（TOML 编码不得改内容）")
            self.assertEqual(material["test_patch"], TRICKY_TEST_PATCH)

    def test_gold_patch_is_not_leaked_into_engine_material(self) -> None:
        """金标不泄漏：引擎材料只由题面＋判据参数编译（bench/runner.py 的纪律）。"""
        from bench import runner as runnermod
        conv.convert(self.rows, self.out_dir)
        book = self._load_book(self.books()[0])
        material = runnermod.engine_material(book)
        blob = json.dumps(material, ensure_ascii=False)
        self.assertNotIn("triple", blob, "金标内容不得出现在喂给引擎的材料里")
        self.assertNotIn("diff --git", blob)
        self.assertIn("issue body for", blob, "题面必须在引擎材料里")

    def _load_book(self, path: Path):
        return bankmod._load_question(path, f"swebench-verified/{path.stem}", SCHEMA)


class TestImageMapRules(unittest.TestCase):
    """④ 映射器对大小写／特殊字符的规则。"""

    def test_official_tag_rule(self) -> None:
        self.assertEqual(imap.official_tag("django__django-11099"),
                         "sweb.eval.x86_64.django_1776_django-11099:latest")
        self.assertEqual(imap.official_image("django__django-11099"),
                         "swebench/sweb.eval.x86_64.django_1776_django-11099:latest")

    def test_case_is_normalised(self) -> None:
        """大写 instance_id 一律小写化（官方规则末步 `.lower()`）。"""
        self.assertEqual(imap.official_tag("Django__Django-11099"),
                         "sweb.eval.x86_64.django_1776_django-11099:latest")
        self.assertEqual(imap.official_tag("Foo__Bar-1"),
                         "sweb.eval.x86_64.foo_1776_bar-1:latest")

    def test_candidates_cover_official_and_legacy_spellings(self) -> None:
        """候选拼写：官方 `__`→`_1776_` 首位，另带单下划线／原样两种（供歧义判别）。"""
        cands = imap.candidate_tags("django__django-11099")
        tags = [t for _, t in cands]
        self.assertIn("sweb.eval.x86_64.django_1776_django-11099:latest", tags)
        self.assertIn("sweb.eval.x86_64.django_django-11099:latest", tags)
        self.assertIn("sweb.eval.x86_64.django__django-11099:latest", tags)
        self.assertEqual(cands[0][0], "official", "官方拼写必须排首位")

    def test_special_chars_are_sanitised(self) -> None:
        """特殊字符（`::`／`.`／`/`）在候选拼写里归一为 `_`（镜像名不接受）。"""
        for _, tag in imap.candidate_tags("Org.Name__Proj-1"):
            stem = tag[len("sweb.eval.x86_64."):].split(":")[0]   # 只看实例段
            self.assertNotIn(".", stem)
            self.assertNotIn("/", stem)
            self.assertNotIn(":", stem)


class _StubProber:
    """假探测器：按 tag 名单判定存在与否。"""

    def __init__(self, present: set[str], fail: bool = False) -> None:
        self.present = present
        self.fail = fail

    def endpoint(self) -> str:
        return "stub://probe"

    def exists(self, tag: str) -> bool:
        if self.fail:
            raise OSError("network down")
        return tag in self.present


class TestCoveragePartition(unittest.TestCase):
    """⑤ coverage 三清单的划分。"""

    def _rows(self) -> list[dict]:
        return [{"instance_id": iid} for iid in
                ("a__a-1", "b__b-2", "c__c-3", "d__d-4")]

    def test_three_lists_partition(self) -> None:
        """有镜像／无镜像／映射歧义三张清单互斥且并起来＝总数。"""
        present = {
            "sweb.eval.x86_64.a_1776_a-1:latest",     # 官方拼写命中 → 有镜像
            "sweb.eval.x86_64.b_b-2:latest",           # 单下划线拼写命中 → 歧义
            "sweb.eval.x86_64.b_1776_b-2:latest",
            "sweb.eval.x86_64.d_1776_d-4:latest",
        }
        cov = imap.build_coverage(self._rows(), _StubProber(present))
        self.assertEqual(cov["有镜像"], ["a__a-1", "d__d-4"])
        self.assertEqual(cov["无镜像"], ["c__c-3"])
        self.assertEqual(cov["映射歧义"], ["b__b-2"])
        self.assertEqual(cov["总数"], 4)
        self.assertEqual(cov["可考数"], 3, "有镜像＋歧义都算可考")
        union = sorted(cov["有镜像"] + cov["无镜像"] + cov["映射歧义"]
                       + cov["未实测"])
        self.assertEqual(union, ["a__a-1", "b__b-2", "c__c-3", "d__d-4"])

    def test_unreachable_probe_is_not_reported_as_missing(self) -> None:
        """探测不可达 → 记「未实测」，**不谎报无镜像**。"""
        cov = imap.build_coverage(self._rows(), _StubProber(set(), fail=True))
        self.assertEqual(cov["无镜像"], [])
        self.assertEqual(len(cov["未实测"]), 4)
        self.assertEqual(cov["可考数"], 0)

    def test_coverage_keys_present(self) -> None:
        """coverage.json 的键（工单口径）：有镜像／无镜像／总数／可考数。"""
        cov = imap.build_coverage(self._rows(), _StubProber(set()))
        for key in ("有镜像", "无镜像", "总数", "可考数"):
            self.assertIn(key, cov)


class TestSmokeSpread(unittest.TestCase):
    """⑥ 冒烟单跨度约束。"""

    def _rows(self) -> list[dict]:
        repos = ["django/django", "sympy/sympy", "sphinx-doc/sphinx",
                 "pytest-dev/pytest", "pylint-dev/pylint", "pallets/flask",
                 "pydata/xarray", "mwaskom/seaborn", "matplotlib/matplotlib",
                 "astropy/astropy", "psf/requests", "scikit-learn/scikit-learn"]
        rows = []
        for repo in repos:
            for i in range(6):
                rows.append({"instance_id": f"{repo.replace('/', '__')}-{i}",
                             "repo": repo,
                             "difficulty": ("<15 min fix", "15 min - 1 hour",
                                            "1-4 hours")[i % 3]})
        return rows

    def test_smoke_constraints(self) -> None:
        """冒烟单：20 题／≥12 仓有题／django ≤ 8／难度三档齐。"""
        rows = self._rows()
        have = [r["instance_id"] for r in rows]
        sel = conv.select_smoke(rows, have)
        picked = sel["picked"]
        self.assertEqual(len(picked), 20)
        self.assertGreaterEqual(len(sel["repos"]), 12, "至少 12 个仓各有 1 题")
        self.assertLessEqual(sel["per_repo"].get("django/django", 0), 8)
        self.assertEqual(sorted(sel["diffs"]), ["easy", "hard", "medium"])

    def test_smoke_only_picks_instances_with_images(self) -> None:
        """冒烟单只从**有镜像**的题里挑。"""
        rows = self._rows()
        have = [r["instance_id"] for r in rows if r["repo"] != "psf/requests"]
        sel = conv.select_smoke(rows, have)
        self.assertTrue(all(e["repo"] != "psf/requests" for e in sel["picked"]))

    def test_difficulty_tier_mapping(self) -> None:
        """难度折档写死：工时标签 → easy/medium/hard（>4 hours 并入 hard）。"""
        self.assertEqual(conv.difficulty_tier("<15 min fix"), "easy")
        self.assertEqual(conv.difficulty_tier("15 min - 1 hour"), "medium")
        self.assertEqual(conv.difficulty_tier("1-4 hours"), "hard")
        self.assertEqual(conv.difficulty_tier(">4 hours"), "hard")
        self.assertEqual(conv.difficulty_tier("???"), "unknown")


class TestDeliveredArtifacts(unittest.TestCase):
    """交付物自检：coverage.json／smoke20.json 在场且合口径（缺件则跳过）。"""

    SWEBENCH_DIR = ROOT / "bench" / "swebench"

    @unittest.skipUnless((SWEBENCH_DIR / "coverage.json").is_file(),
                         "coverage.json 不在场（未跑镜像映射器）")
    def test_coverage_artifact(self) -> None:
        cov = json.loads((self.SWEBENCH_DIR / "coverage.json").read_text(encoding="utf-8"))
        self.assertEqual(cov["总数"], len(cov["有镜像"]) + len(cov["无镜像"])
                         + len(cov["映射歧义"]) + len(cov["未实测"]))
        self.assertEqual(cov["可考数"], len(cov["有镜像"]) + len(cov["映射歧义"]))

    @unittest.skipUnless((SWEBENCH_DIR / "smoke20.json").is_file(),
                         "smoke20.json 不在场（未跑转换器）")
    def test_smoke_artifact(self) -> None:
        smoke = json.loads((self.SWEBENCH_DIR / "smoke20.json").read_text(encoding="utf-8"))
        self.assertEqual(smoke["size"], 20)
        self.assertGreaterEqual(smoke["仓库数"], 12)
        self.assertLessEqual(smoke["各仓题数"].get("django/django", 0), 8)
        self.assertEqual(sorted(smoke["难度档覆盖"]), ["easy", "hard", "medium"])


if __name__ == "__main__":
    unittest.main()
