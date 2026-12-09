"""P0-4 任务有效性闸（law/p0-task-validity）：spec 验收子句→accept 断言覆盖表。

病根＝验收命令真跑过、但没测 spec 要求的那件事（命令级通过≠任务有效）。
判据住 core/law/workorder-policy.toml [workorder.task_validity]
（执法面 runtime/sihruntime/workorder.py 只求值；测试期望值全部从政策件现读，
不抄判据进断言字面量）。

口径四条（本件逐条配正例负例）：
  ① 子句带稳定 id（形状照政策件 clause_id_pattern 整串匹配、唯一）；
  ② 每条 accept_cmd 必须声明 covers（覆盖的子句 id 清单；非空、无重、逐个 id
     在子句表内——引未声明 id＝伪覆盖）；
  ③ 封口时每个子句至少被一条 accept_cmd 覆盖——缺覆盖即拒封口；
  ④ 封口与读取分治（P0-4 收口，堵「两格都不带即永久豁免」的绕闸口）：
     新封口必须钉 policy_fp＝现行法版＋带覆盖表＋每条命令 covers（三缺一即拒，
     钉了修订链旧版同拒）；无钉版的既存旧账只在覆盖豁免白名单
     （SIH_WO_COVERAGE_WHITELIST，[[exempt]] sealed_hash＋why＋signed_by，
     fail-closed）逐条登记后才许封口／续跑——豁免判据＝登记在册的封口哈希，
     不是「两格都不带」的形状推断；读取面（批次对表重算哈希、判卷收口）不重验
     封口口径，既存旧账照 AGT-18 冻结面照旧可读可判。

变异反证（考题：闸红必须红在覆盖闸上，不是别的检查顺带红）：
  - 配对探针：同一包线只差一条 covers 映射——补上映射即绿、缺它即红；
  - 跨法探针：同一旧形包线在 P0-4 前口径（政策件摘掉闸段与两格）下合法、
    在现行口径下带覆盖表才合法——红面恰好换在法的版本上。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


import _control_env  # noqa: F401,E402  对照名单＋旧任务白名单（import 即生效）
from sihruntime import workorder as womod  # noqa: E402
from sihruntime.canon import canonical_json, sha16  # noqa: E402
from sihruntime.engine import Engine, EngineError  # noqa: E402
from sihruntime.artifacts import Artifacts  # noqa: E402
from sihruntime.ledger import Ledger  # noqa: E402
from sihruntime.providers import PROVIDERS  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
REPO = boot.repo_root(Path(__file__))
PATHS = boot.paths(REPO)
RUNTIME = PATHS.get("engine_runtime")

BASE = "old content\n"
INTENT_TRANSITIONED = "intent.hypothesis.transitioned"


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "fixture")
    _git(repo, "config", "user.email", "fixture@localhost")
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    (repo / "calc.py").write_text(
        "def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n",
        encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "import unittest\n\nfrom calc import add, sub\n\n\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n"
        "    def test_sub(self):\n        self.assertEqual(sub(5, 3), 2)\n\n\n"
        "if __name__ == '__main__':\n    unittest.main()\n",
        encoding="utf-8")
    (repo / "out.txt").write_text(BASE, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "初始版本")
    return repo


def _seed_intents(path: Path, rows: list[tuple[str, dict]]) -> None:
    """造意图事件账（与 py/intent_events.py 同链式：sha16(prev|type|canon(payload))）。"""
    prev = "0" * 16
    lines: list[str] = []
    for type_, payload in rows:
        body = canonical_json(payload)
        digest = hashlib.sha256((prev + "|" + type_ + "|" + body)
                                .encode("utf-8")).hexdigest()[:16]
        lines.append(canonical_json({"type": type_, "payload": payload,
                                     "t": len(lines), "prev": prev, "hash": digest}))
        prev = digest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _kinds() -> dict[str, str]:
    return womod.event_kinds(womod.load_policy())


def _tv(policy: dict | None = None) -> dict:
    """政策件 [workorder.task_validity] 现读（判据不住测试字面量）。"""
    tv = womod.task_validity(policy or womod.load_policy())
    assert tv, "政策件缺 [workorder.task_validity] 段（闸未立——本件考题全废）"
    return tv


def _clauses(*ids: str) -> list[dict]:
    tv = _tv()
    content = [f for f in tv["clause_fields"] if f != tv["clause_id_field"]]
    rows: list[dict] = []
    for cid in ids:
        row = {tv["clause_id_field"]: cid}
        for f in content:
            row[f] = f"验收要求 {cid}：{f} 在场且非空"
        rows.append(row)
    return rows


def _wo_cov(cmds=None, clauses="default", h: str = "h1", kappa: float = 1.0,
            with_clauses: bool = True, with_fp: bool = True) -> dict:
    """带覆盖表的包线（clauses="default"＝两子句 C1/C2 由两命令各覆盖一条；
    with_fp＝钉现行法版 policy_fp——P0-4 收口后的合法封口形）。"""
    policy = womod.load_policy()
    tv = _tv(policy)
    if clauses == "default":
        clauses = _clauses("C1", "C2")
    if cmds is None:
        cmds = [
            {"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]},
            {"cmd": "true", "provenance": "user", tv["covers_field"]: ["C2"]},
        ]
    envelope = {
        "source_hyp": h,
        "kappa_at_seal": kappa,
        "accept_cmds": cmds,
        "output_schema": {"targets": ["out.txt"]},
    }
    if with_clauses and clauses is not None:
        envelope[tv["clauses_field"]] = clauses
    if with_fp:
        envelope[tv["law_fp_field"]] = policy["policy_version"]
    envelope["sealed_hash"] = womod.envelope_sha16(envelope)
    return envelope


def _wo_legacy(cmds=None, h: str = "h1", kappa: float = 1.0,
               with_fp: bool = False) -> dict:
    """旧形包线（P0-4 前口径）：五格、命令行恰 {cmd, provenance}、无覆盖表；
    with_fp=True＝仅钉版（「有版无表」的半新半旧形考题用）。"""
    policy = womod.load_policy()
    envelope = {
        "source_hyp": h,
        "kappa_at_seal": kappa,
        "accept_cmds": cmds if cmds is not None else [{"cmd": "true",
                                                       "provenance": "user"}],
        "output_schema": {"targets": ["out.txt"]},
    }
    if with_fp:
        envelope[_tv(policy)["law_fp_field"]] = policy["policy_version"]
    envelope["sealed_hash"] = womod.envelope_sha16(envelope)
    return envelope


def _write_whitelist(test: unittest.TestCase, entries: list[tuple[str, str, str]]) -> Path:
    """写覆盖豁免名单（[[exempt]] sealed_hash＋why＋signed_by）并指环境变量。"""
    path = test.tmp / "coverage-whitelist.toml"
    lines = ["# 测试豁免名单\n"]
    for digest, why, by in entries:
        lines += ['[[exempt]]\n', f'sealed_hash = "{digest}"\n',
                  f'why = "{why}"\n', f'signed_by = "{by}"\n\n']
    path.write_text("".join(lines), encoding="utf-8")
    _Env(test, SIH_WO_COVERAGE_WHITELIST=str(path))
    return path


def _policy_pre_p04() -> dict:
    """P0-4 前口径（考题用）：现行政策摘掉闸段＋摘掉子句表可选格——其余逐键同源。"""
    tv = _tv()
    policy = dict(womod.load_policy())
    policy["task_validity"] = {}
    policy["envelope_fields_optional"] = {
        k: v for k, v in policy["envelope_fields_optional"].items()
        if k != tv["clauses_field"]}
    return policy


class _Env:
    """测试内临时环境变量（addCleanup 自动还原）。"""

    def __init__(self, test: unittest.TestCase, **kv):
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


class _TempCase(unittest.TestCase):
    """公共起落：临时目录＋夹具仓＋意图账（认准态）。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = _repo(self.tmp)
        self.intents = self.tmp / "intent-events.ndjson"
        _Env(self, SIH_INTENT_EVENTS=str(self.intents))
        _seed_intents(self.intents, [
            (INTENT_TRANSITIONED, {"h": "h1", "kappa": "1", "state": "C"}),
        ])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", demo_src=self.repo)


class PolicySourced(unittest.TestCase):
    """判据住法源：闸段、可选格与修订链全部从政策件现读并对表。"""

    def test_task_validity_section_installed(self):
        policy = womod.load_policy()
        tv = womod.task_validity(policy)
        self.assertTrue(tv, "P0-4 闸段应在场（闸立）")
        self.assertEqual(tv["clauses_field"], "accept_clauses")
        self.assertIn(tv["covers_field"], ("covers",))
        self.assertIn(tv["clause_id_field"], tv["clause_fields"])
        # 可选格与类型声明交叉在位（装载即验的静态复读；load_policy 返回的
        # envelope_fields_optional 已是「格名→类型」映射）。
        self.assertIn(tv["clauses_field"], policy["envelope_fields_optional"])
        self.assertEqual(policy["envelope_fields_optional"][tv["clauses_field"]],
                         "clause_list")

    def test_superseded_chain_declares_pre_p04_law(self):
        """修订链：两条链上指纹合法且非本版；各条声明的旧口径逐层收窄——

        链序（新→旧）：一审版（有 accept_clauses＋covers，无 policy_fp）→
        原始版（五格，两格皆无）。每条的可选格集都必须是现行集的子集（老法不认
        新格），最旧一条恰＝现行减去 P0-4 全部新格（accept_clauses／covers／
        policy_fp）——「老账按其封口时口径验」的机械对表面。
        """
        policy = womod.load_policy()
        tv = _tv(policy)
        doc_root = womod.policy_path()
        import tomllib
        raw = tomllib.loads(doc_root.read_text(encoding="utf-8"))
        chain = raw.get("superseded") or []
        self.assertTrue(chain, "P0-4 起修订链应有条目（被取代版本入链）")
        current_optional = set(policy["envelope_fields_optional"])
        for i, row in enumerate(chain, 1):
            fp = str(row.get("fingerprint") or "")
            self.assertTrue(re.fullmatch(r"wp:[0-9a-f]{16}", fp),
                            f"链第 {i} 条指纹越形：{fp!r}")
            self.assertNotEqual(fp, policy["policy_version"],
                                f"链第 {i} 条不得声明本版指纹")
            old_optional = set(row.get("envelope_fields_optional") or [])
            self.assertTrue(old_optional < current_optional,
                            f"链第 {i} 条旧口径须是现行可选格集的真子集：{old_optional}")
        # 最旧一条（链尾）＝原始五格口径：恰缺 P0-4 全部新格。
        oldest = chain[-1]
        self.assertEqual(sorted(oldest.get("envelope_fields_optional") or []),
                         sorted(current_optional
                                - {tv["clauses_field"], "policy_fp"}))
        self.assertEqual(oldest.get("accept_cmd_fields_optional"), [])
        # 链首（最近被取代的一审版）：已有 covers（accept_cmd 行可选格）但无钉版格。
        first = chain[0]
        self.assertEqual(first.get("accept_cmd_fields_optional"), [tv["covers_field"]])
        self.assertNotIn("policy_fp", set(first.get("envelope_fields_optional") or []))

    def test_policy_version_is_machine_derived(self):
        text = womod.policy_path().read_text(encoding="utf-8")
        self.assertEqual(womod.policy_version(text),
                         "wp:" + sha16(text))
        self.assertEqual(womod.load_policy()["policy_version"],
                         womod.policy_version(text))

    def test_clause_list_type_evaluator(self):
        check = womod.OPTIONAL_TYPES["clause_list"]
        self.assertTrue(check([{"id": "C1", "text": "…"}]))
        self.assertFalse(check([]))                      # 空表＝假声明（型就不过）
        self.assertFalse(check(["C1"]))                  # 逐条须是表
        self.assertFalse(check("C1"))                    # 须是清单


class CoverageGate(_TempCase):
    """闸求值单元面：coverage_table／coverage_problems／validate_envelope。"""

    def test_positive_full_coverage_green(self):
        envelope = _wo_cov()
        self.assertEqual(womod.coverage_problems(envelope, womod.load_policy()), [])
        self.assertEqual(womod.validate_envelope(envelope, womod.load_policy()), [])

    def test_coverage_table_recomputes_mechanically(self):
        tv = _tv()
        envelope = _wo_cov()
        ct = womod.coverage_table(envelope, womod.load_policy())
        self.assertEqual(ct["table"], {"C1": [1], "C2": [2]})
        self.assertEqual(ct["uncovered"], [])
        self.assertEqual(ct["dangling"], [])
        # 复算面与求值面同锚：表上 uncovered/dangling 为空 ⇔ 求值面无覆盖问题。
        self.assertEqual(womod.coverage_problems(envelope, womod.load_policy()), [])

    def test_neg_missing_coverage_red(self):
        """③ 缺覆盖即拒封口：C2 没有任何命令覆盖——点名子句 id。"""
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]},
                {"cmd": "grep -q new out.txt", "provenance": "user",
                 tv["covers_field"]: ["C1"]}]        # 两条都只认 C1——C2 裸奔
        envelope = _wo_cov(cmds=cmds)
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("缺覆盖" in p and "C2" in p for p in problems),
                        problems)
        self.assertTrue(womod.validate_envelope(envelope, womod.load_policy()))

    def test_neg_fake_coverage_dangling_id_red(self):
        """② 伪覆盖：covers 引子句表没声明的 id——覆盖表只认声明过的 id。"""
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user",
                 tv["covers_field"]: ["C1", "C-ghost"]}]
        envelope = _wo_cov(cmds=cmds, clauses=_clauses("C1"))
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("伪覆盖" in p and "C-ghost" in p for p in problems),
                        problems)
        self.assertTrue(womod.validate_envelope(envelope, womod.load_policy()))

    def test_neg_covers_without_clause_table_red(self):
        """④ 半新半旧形＝伪覆盖形：有 covers 无子句表——豁免只认完整旧形。"""
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]}]
        envelope = _wo_cov(cmds=cmds, with_clauses=False)
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("伪覆盖形" in p for p in problems), problems)
        self.assertTrue(womod.validate_envelope(envelope, womod.load_policy()))

    def test_neg_empty_clause_table_red(self):
        tv = _tv()
        envelope = _wo_cov(clauses=[])
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("空表" in p for p in problems), problems)

    def test_neg_duplicate_clause_ids_red(self):
        envelope = _wo_cov(clauses=_clauses("C1", "C1"))
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("重复" in p for p in problems), problems)

    def test_neg_bad_clause_id_shape_red(self):
        tv = _tv()
        envelope = _wo_cov(clauses=_clauses("-x"))   # 政策件形状：字母数字开头
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("越形" in p and "-x" in p for p in problems), problems)
        for bad in ("", "a b", "有汉字", "-x", "." + "x" * 64):
            row = {tv["clause_id_field"]: bad, "text": "…"}
            envelope = _wo_cov(clauses=[row])
            self.assertTrue(womod.coverage_problems(envelope, womod.load_policy()),
                            f"id {bad!r} 必须红")

    def test_neg_clause_row_extra_field_red(self):
        tv = _tv()
        row = dict(_clauses("C1")[0])
        row["extra"] = "越闭集"
        envelope = _wo_cov(clauses=[row])
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("字段不符闭集" in p for p in problems), problems)

    def test_neg_clause_row_empty_content_red(self):
        tv = _tv()
        content = [f for f in tv["clause_fields"] if f != tv["clause_id_field"]][0]
        row = {tv["clause_id_field"]: "C1", content: "   "}
        envelope = _wo_cov(clauses=[row])
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any(f"{content} 为空" in p for p in problems), problems)

    def test_neg_cmd_without_covers_red(self):
        """② 每条 accept_cmd 必须声明 covers——一条不声明即拒。"""
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]},
                {"cmd": "true", "provenance": "user"}]   # 第二条没声明
        envelope = _wo_cov(cmds=cmds)
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("未声明" in p and tv["covers_field"] in p
                            for p in problems), problems)

    def test_neg_empty_covers_red(self):
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user", tv["covers_field"]: []}]
        envelope = _wo_cov(cmds=cmds, clauses=_clauses("C1"))
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("非空 id 清单" in p for p in problems), problems)

    def test_neg_duplicate_covers_in_row_red(self):
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user",
                 tv["covers_field"]: ["C1", "C1"]}]
        envelope = _wo_cov(cmds=cmds, clauses=_clauses("C1"))
        problems = womod.coverage_problems(envelope, womod.load_policy())
        self.assertTrue(any("重复 id" in p for p in problems), problems)

    def test_legacy_shape_has_zero_coverage_problems(self):
        """④ 完整旧形＝版本豁免：无子句表无 covers——覆盖闸零执法。"""
        envelope = _wo_legacy()
        self.assertEqual(womod.coverage_problems(envelope, womod.load_policy()), [])
        self.assertEqual(womod.validate_envelope(envelope, womod.load_policy()), [])

    def test_mutation_probe_paired_envelope(self):
        """变异反证（配对探针）：同一包线只差一条 covers 映射——缺它红、补它绿。

        红面恰好换在覆盖映射上（其余格逐字节同）＝闸杀的恰是「缺映射」这一个缺陷。
        """
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]},
                {"cmd": "true", "provenance": "user",
                 tv["covers_field"]: ["C1"]}]        # 变异：第二条偷懒复指 C1
        red = _wo_cov(cmds=cmds)
        self.assertTrue(any("缺覆盖" in p and "C2" in p for p in
                            womod.coverage_problems(red, womod.load_policy())))
        fixed = _wo_cov(cmds=[
            {"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]},
            {"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1", "C2"]},
        ])
        self.assertEqual(womod.coverage_problems(fixed, womod.load_policy()), [])

    def test_mutation_probe_cross_law(self):
        """变异反证（跨法探针）：红面随法的版本换位——

        同一带覆盖表的包线在 P0-4 前口径下连闸带格都不存在（closed set 拒它），
        同一旧形包线在现行口径下照旧合法——两向都证「执法的正是新法」。
        """
        policy_old = _policy_pre_p04()
        # 新形包线：旧法下因越闭集被拒（accept_clauses／covers 都是旧法外的格）。
        envelope_new = _wo_cov()
        self.assertTrue(womod.validate_envelope(envelope_new, policy_old))
        # 旧形包线：旧法合法，现行法也合法（版本豁免）——同一条旧账跨法不漂。
        envelope_legacy = _wo_legacy()
        self.assertEqual(womod.validate_envelope(envelope_legacy, policy_old), [])
        self.assertEqual(womod.validate_envelope(envelope_legacy,
                                                 womod.load_policy()), [])
        # 闸随法立：同一旧形包线在闸段在场时 coverage_problems 也空（豁免），而
        # 把 covers 偷塞进旧形——只有现行法红（伪覆盖形），旧法看不见 covers。
        tv = _tv()
        smuggled = _wo_legacy()
        smuggled["accept_cmds"][0][tv["covers_field"]] = ["C1"]
        smuggled["sealed_hash"] = womod.envelope_sha16(
            {k: v for k, v in smuggled.items() if k != "sealed_hash"})
        self.assertEqual(womod.coverage_problems(smuggled, policy_old), [])
        self.assertTrue(womod.coverage_problems(smuggled, womod.load_policy()))


class SealEnforcement(_TempCase):
    """封口执法（engine.create 开仓路径）：缺映射必红、正例封口带覆盖表冻结。"""

    def test_seal_refused_on_missing_coverage(self):
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]}]
        envelope = _wo_cov(cmds=cmds, clauses=_clauses("C1", "C2"))
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("缺覆盖", str(ctx.exception))
        self.assertIn("C2", str(ctx.exception))
        self.assertFalse((self.tmp / "run" / ".sessions").exists(),
                         "开仓前拒——会话目录一个字节不落")

    def test_seal_refused_on_fake_coverage(self):
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user",
                 tv["covers_field"]: ["C1", "C-ghost"]}]
        envelope = _wo_cov(cmds=cmds, clauses=_clauses("C1"))
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("伪覆盖", str(ctx.exception))
        self.assertFalse((self.tmp / "run" / ".sessions").exists())

    def test_seal_refused_on_covers_without_table(self):
        tv = _tv()
        cmds = [{"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1"]}]
        envelope = _wo_cov(cmds=cmds, with_clauses=False)
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("伪覆盖形", str(ctx.exception))

    def test_seal_freezes_clause_table_into_snapshot(self):
        """正例：封口事件与快照物件都带子句表；重算哈希对上（覆盖表进封口哈希）。"""
        eng = self._eng()
        envelope = _wo_cov()
        sid = eng.create("修复 add 函数", arm="D", workorder=dict(envelope))
        sealed = next(e["payload"] for e in eng.session(sid).ledger.events
                      if e["type"] == _kinds()["sealed"])
        tv = _tv()
        self.assertEqual(sealed[tv["clauses_field"]], envelope[tv["clauses_field"]])
        self.assertEqual(sealed["sealed_hash"], envelope["sealed_hash"])
        snapshot = eng.session(sid).artifacts.get(
            sealed["snapshot_ref"][len("artifact:"):-len(".json")])
        self.assertEqual(womod.envelope_sha16(snapshot), snapshot["sealed_hash"])
        # 覆盖表从账上封口事件机械复算＝封口前现算同一张表。
        ct = womod.coverage_table(sealed, womod.load_policy())
        self.assertEqual(ct["table"], {"C1": [1], "C2": [2]})
        self.assertEqual(ct["uncovered"], [])
        # 覆盖表进哈希：表变一字（换 id）＝另一个封口。
        tampered = dict(envelope)
        tampered[tv["clauses_field"]] = _clauses("C1", "C9")
        tampered["sealed_hash"] = womod.envelope_sha16(
            {k: v for k, v in tampered.items() if k != "sealed_hash"})
        self.assertNotEqual(tampered["sealed_hash"], envelope["sealed_hash"])


class _WoBuilder:
    """真跑一遍：write_file 交付 → present 声明 → task_done 收尾（工单会话）。"""

    name = "wo-builder@1"

    def complete(self, request: dict) -> dict:
        history = request.get("history") or []
        tools = [h.get("tool") for h in history]
        if "write_file" not in tools:
            return {"action": "tool", "tool": "write_file",
                    "args": {"path": "out.txt", "content": "new content\n"},
                    "unc": 0.0}
        if "present" not in tools:
            return {"action": "tool", "tool": "present",
                    "args": {"files": [{"path": "out.txt"}], "note": "交付"},
                    "unc": 0.0}
        if "task_done" not in tools:
            return {"action": "tool", "tool": "task_done",
                    "args": {"summary": "out.txt 已重建"}, "unc": 0.0}
        return {"action": "final", "text": "已完成", "unc": 0.0}


AGENTS = """\
[agent.builder]
charter = "构建工：写文件、present、task_done。"
provider = "wo-builder"
model = "demo"
tools = ["write_file", "present", "task_done"]
budget = { calls = 10, tokens = 10000, context_tokens = 4000 }
max_turns = 5

[agent.writer]
charter = "占位写手（create 记端口三元组用）。"
provider = "wo-builder"
model = "demo"
tools = ["read_file"]
budget = { calls = 2, tokens = 1000, context_tokens = 1000 }
max_turns = 1
"""

PLAN = """\
[plan.recreate_loop]
description = "P0-4 夹具：构建工交付并收尾"
profile = "long_horizon_bugfix"

[[plan.recreate_loop.step]]
id = "build"
agent = "builder"
needs = []
"""


class EndToEnd(_TempCase):
    """端到端：带覆盖表的工单真跑真判——验收命令逐条真执行、batch.judged 落账。"""

    def setUp(self):
        super().setUp()
        PROVIDERS.setdefault("wo-builder", _WoBuilder)
        self.agents = self.tmp / "agents.toml"
        self.agents.write_text(AGENTS, encoding="utf-8")
        self.plan = self.tmp / "plan.toml"
        self.plan.write_text(PLAN, encoding="utf-8")
        for key in ("SIH_TASK", "SIH_PLAN", "SIH_TEST_SELECTOR"):
            os.environ.pop(key, None)

    def _eng(self) -> Engine:
        return Engine(self.tmp / "run", agents_path=self.agents,
                      plans_path=self.plan, demo_src=self.repo)

    def test_covered_workorder_runs_and_passes(self):
        tv = _tv()
        cmds = [
            {"cmd": "test -s out.txt", "provenance": "user",
             tv["covers_field"]: ["C1", "C2"]},
        ]
        envelope = _wo_cov(cmds=cmds, clauses=_clauses("C1", "C2"))
        eng = self._eng()
        sid = eng.create("重建 out.txt", plan_id="recreate_loop", source=self.repo,
                         ctx=False, workorder=envelope)
        st = eng.state(sid)
        types = [e["type"] for e in eng.session(sid).ledger.events]
        self.assertEqual(st["done"], "completed", types)
        judged = [e["payload"] for e in eng.session(sid).ledger.events
                  if e["type"] == _kinds()["judged"]]
        self.assertEqual(judged[-1]["verdict"], "pass")
        self.assertEqual(judged[-1]["exit_code"], 0)
        # 覆盖表从账上封口事件复算：两条子句都被同一条真跑过的命令覆盖。
        sealed = next(e["payload"] for e in eng.session(sid).ledger.events
                      if e["type"] == _kinds()["sealed"])
        ct = womod.coverage_table(sealed, womod.load_policy())
        self.assertEqual(ct["table"], {"C1": [1], "C2": [1]})
        self.assertEqual(ct["uncovered"], [])

    def test_legacy_workorder_via_whitelist_still_completes(self):
        """④ 旧账兼容端到端（收口口径）：完整旧形工单在豁免名单**逐条登记**后
        照旧开仓、批次对表照旧过、判卷收工照旧——既存旧账的读取面不受新闸。
        同形旧账不登记即拒（对照组见 SealMandate.test_neg_new_seal_without_table_refused）。
        """
        envelope = _wo_legacy(cmds=[{"cmd": "test -s out.txt", "provenance": "user"}])
        _write_whitelist(self, [(envelope["sealed_hash"],
                                 "既存旧账：P0-4 收口前封口的存量工单，续跑豁免",
                                 "operator")])
        eng = self._eng()
        sid = eng.create("重建 out.txt", plan_id="recreate_loop", source=self.repo,
                         ctx=False, workorder=envelope)
        st = eng.state(sid)
        types = [e["type"] for e in eng.session(sid).ledger.events]
        self.assertEqual(st["done"], "completed", types)
        judged = [e["payload"] for e in eng.session(sid).ledger.events
                  if e["type"] == _kinds()["judged"]]
        self.assertEqual(judged[-1]["verdict"], "pass")
        # 旧形账面不含新格（封口哈希逐字节同旧公式——五格 canonical JSON）。
        sealed = next(e["payload"] for e in eng.session(sid).ledger.events
                      if e["type"] == _kinds()["sealed"])
        tv = _tv()
        self.assertNotIn(tv["clauses_field"], sealed)
        self.assertNotIn(tv["law_fp_field"], sealed)
        body = {k: v for k, v in sealed.items()
                if k not in ("sealed_hash", "snapshot_ref", "wo_ref")}
        self.assertEqual(sealed["sealed_hash"], sha16(canonical_json(body)))


class SealMandate(_TempCase):
    """P0-4 收口：封口强制面——「新封口」与「既存旧账」分治。

    二审口径（判据住政策件 seal_requires_clauses／law_fp_field）：
      * 新封口必须钉 policy_fp＝现行法版＋带 accept_clauses＋每条命令 covers；
      * 无钉版的旧形工单只在覆盖豁免白名单（SIH_WO_COVERAGE_WHITELIST）在册时
        才许封口／续跑——「两格都不带」的形状本身不是豁免判据；
      * 读取面不重验封口口径（既存旧账照 AGT-18 冻结面可读可判）。
    """

    def test_neg_new_seal_without_table_refused(self):
        """新封口缺覆盖表必拒——「两格都不带」不再放行（一审绕闸口已堵）。"""
        _Env(self, SIH_WO_COVERAGE_WHITELIST=None)
        envelope = _wo_legacy()
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        msg = str(ctx.exception)
        self.assertIn("覆盖表", msg)
        self.assertIn("accept_clauses", msg)
        self.assertIn(envelope["sealed_hash"], msg, "拒绝消息须带封口哈希（白名单登记用）")
        self.assertFalse((self.tmp / "run" / ".sessions").exists())

    def test_neg_new_seal_fp_without_table_refused(self):
        """钉了版但没带覆盖表——同拒（三缺一即拒）。"""
        _Env(self, SIH_WO_COVERAGE_WHITELIST=None)
        envelope = _wo_legacy(with_fp=True)
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("覆盖表", str(ctx.exception))

    def test_neg_new_seal_clauses_without_fp_refused(self):
        """带了覆盖表但没钉版——同拒（钉版是新封口的身份判据）。"""
        _Env(self, SIH_WO_COVERAGE_WHITELIST=None)
        envelope = _wo_cov()
        fp_field = _tv()["law_fp_field"]
        envelope.pop(fp_field)
        envelope["sealed_hash"] = womod.envelope_sha16(
            {k: v for k, v in envelope.items() if k != "sealed_hash"})
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        msg = str(ctx.exception)
        self.assertIn(fp_field, msg)
        self.assertIn("钉现行法版", msg)

    def test_neg_seal_fp_stale_refused(self):
        """钉了别版（含修订链上的旧版）——同拒：封口只认现行法。"""
        _Env(self, SIH_WO_COVERAGE_WHITELIST=None)
        envelope = _wo_cov()
        fp_field = _tv()["law_fp_field"]
        stale = "wp:" + "0" * 16
        self.assertNotEqual(stale, womod.load_policy()["policy_version"])
        envelope[fp_field] = stale
        envelope["sealed_hash"] = womod.envelope_sha16(
            {k: v for k, v in envelope.items() if k != "sealed_hash"})
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("不是现行法版", str(ctx.exception))

    def test_neg_seal_missing_covers_row_refused(self):
        """钉版＋带表但有一条命令缺 covers——同拒。"""
        _Env(self, SIH_WO_COVERAGE_WHITELIST=None)
        tv = _tv()
        envelope = _wo_cov(clauses=_clauses("C1", "C2"), cmds=[
            {"cmd": "true", "provenance": "user", tv["covers_field"]: ["C1", "C2"]},
            {"cmd": "true", "provenance": "user"},          # 第二条没声明 covers
        ])
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("未声明 covers", str(ctx.exception))

    def test_neg_seal_fp_stale_refused_even_if_whitelisted(self):
        """白名单豁免的是「旧形」（无钉版格）——钉了错版的包线不因在册而放行。"""
        envelope = _wo_cov()
        fp_field = _tv()["law_fp_field"]
        envelope[fp_field] = "wp:" + "0" * 16
        envelope["sealed_hash"] = womod.envelope_sha16(
            {k: v for k, v in envelope.items() if k != "sealed_hash"})
        _write_whitelist(self, [(envelope["sealed_hash"], "测试登记", "tester")])
        with self.assertRaises(EngineError) as ctx:
            self._eng().create("修复 add 函数", arm="D", workorder=envelope)
        self.assertIn("不是现行法版", str(ctx.exception))

    def test_neg_whitelist_fail_closed(self):
        """白名单 fail-closed：变量不设／文件不在／条目缺 why＝不放行。"""
        digest = _wo_legacy()["sealed_hash"]
        # ① 变量不设＝名单空。
        _Env(self, SIH_WO_COVERAGE_WHITELIST=None)
        ok, why = womod.coverage_exempt(digest)
        self.assertFalse(ok)
        # ② 文件不在场。
        _Env(self, SIH_WO_COVERAGE_WHITELIST=str(self.tmp / "absent.toml"))
        ok, why = womod.coverage_exempt(digest)
        self.assertFalse(ok)
        self.assertIn("不在场", why)
        # ③ 条目缺 why（非空理由必填）＝整册不放行（在册条目也连坐）。
        path = self.tmp / "wl.toml"
        path.write_text(
            '[[exempt]]\n'
            f'sealed_hash = "{digest}"\n'
            'signed_by = "tester"\n', encoding="utf-8")
        _Env(self, SIH_WO_COVERAGE_WHITELIST=str(path))
        ok, why = womod.coverage_exempt(digest)
        self.assertFalse(ok)
        self.assertIn("why", why)
        # ④ 名单合法但哈希没登记＝不放行（另一份旧账，哈希不同）。
        good = _wo_legacy(cmds=[{"cmd": "test -s other.txt", "provenance": "user"}])
        self.assertNotEqual(good["sealed_hash"], digest)
        _write_whitelist(self, [(digest, "别人的旧账", "tester")])
        ok, why = womod.coverage_exempt(good["sealed_hash"])
        self.assertFalse(ok)
        self.assertIn("未登记", why)

    def test_seal_mandate_off_when_gate_absent(self):
        """闸未立（旧政策件无 task_validity 段）＝封口强制面零执法（旧政策件照载）。"""
        envelope = _wo_legacy()
        self.assertEqual(womod.seal_problems(envelope, _policy_pre_p04()), [])


class GatewayRecompute(_TempCase):
    """批次对表（AGT-18 面不回红）：带覆盖表的封口照旧重算对上／篡改照旧作废。"""

    def test_batch_check_ok_with_clause_table(self):
        from sihruntime.gateway import Gateway
        work = self.tmp / "work"
        work.mkdir()
        ledger = Ledger(self.tmp / "ledger.ndjson")
        arts = Artifacts(self.tmp / "artifacts")
        gw = Gateway(ledger, arts, {}, work)
        envelope = _wo_cov()
        sealed = dict(envelope)
        sealed["snapshot_ref"] = "artifact:" + arts.put(dict(envelope)) + ".json"
        gw.check_workorder(sealed)                # 不抛＝对得上（覆盖表进哈希照算）

    def test_batch_check_ok_for_legacy_envelope(self):
        """读取面不重验封口口径：既存旧账（无覆盖表无钉版）照 AGT-18 冻结面照读——
        未登记白名单也不影响读取（白名单只把守封口）。"""
        from sihruntime.gateway import Gateway
        work = self.tmp / "work"
        work.mkdir()
        ledger = Ledger(self.tmp / "ledger.ndjson")
        arts = Artifacts(self.tmp / "artifacts")
        gw = Gateway(ledger, arts, {}, work)
        envelope = _wo_legacy()
        sealed = dict(envelope)
        sealed["snapshot_ref"] = "artifact:" + arts.put(dict(envelope)) + ".json"
        gw.check_workorder(sealed)                # 不抛＝旧账照读

    def test_batch_check_red_when_clause_table_tampered(self):
        """考题变了：封口后换子句表（wo_ref 件内）而封口没重封——重算对不上必作废。"""
        from sihruntime.gateway import Gateway, Reject
        work = self.tmp / "work"
        work.mkdir()
        ledger = Ledger(self.tmp / "ledger.ndjson")
        arts = Artifacts(self.tmp / "artifacts")
        gw = Gateway(ledger, arts, {}, work)
        envelope = _wo_cov()
        wo_file = self.tmp / "wo.json"
        wo_file.write_text(json.dumps(envelope, ensure_ascii=False, sort_keys=True) + "\n",
                           encoding="utf-8")
        gw.check_workorder(dict(envelope), wo_ref=str(wo_file))     # 原样＝对上
        tv = _tv()
        tampered = dict(envelope)
        tampered[tv["clauses_field"]] = _clauses("C1", "C9")        # 考题变了没重封
        wo_file.write_text(json.dumps(tampered, ensure_ascii=False, sort_keys=True) + "\n",
                           encoding="utf-8")
        with self.assertRaises(Reject):
            gw.check_workorder(dict(envelope), wo_ref=str(wo_file))
        self.assertIn(_kinds()["voided"],
                      [ev["type"] for ev in ledger.events])


if __name__ == "__main__":
    unittest.main()
