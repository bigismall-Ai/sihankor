"""批61 件1：验证目标注册表（verify_targets）——考题。

工单件1 口径（终版）：卷面 `[question.judge]` 新增**可选** `verify_targets`
（每道题的验证目标清单：id＋kind）；kind 闭集与「已装」判据住
core/law/judge-adapters.toml（适配器注册表——新语言接入＝加适配器＋注册行，
引擎本体不动）；**注册表缺适配器红**（未注册／注册占位 installed=false 被
引用一律拒载 fail-closed）。13 道截断 id 卷面迁移（批63 前缀匹配成果 →
正确的 target_id 登记＝函数组 `module::function`）：migration 脚本幂等＋
**迁移前后判读一致考题**——同一份测试输出，判卷器前缀路（截断 id）与注册表
路（函数组 target_id）同判。

考题面：
  ① 迁移面：截断检测（方括号不闭合）／函数组派生（批63 口径）／幂等；
  ② 装载面：卷面 verify_targets 验装——未注册 kind 红／未装 kind 红／
    重复 id 红／缺 id 缺 kind 红；缺省不声明＝现状不变；
  ③ 判读一致：1389 卷面真夹具输出——判卷器 `judge_official_output`（match=
    prefix，截断 id）verdict ＝ 注册表路（F∩F2P 函数组＝∅）verdict，
    四种输出形（全绿／F2P 一例红／仅 P2P 红／零命中）逐一同判；
  ④ b63 十三道映射对表：本仓在册卷面（1389）的 verify_targets ＝ 批63
    机械映射（map13 口径）的函数组集。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for p in (str(REPO / "py"), str(REPO / "runtime"), str(Path(__file__).resolve().parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

import failure_set as fs  # noqa: E402
from bench import bank as bankmod  # noqa: E402
# 待开口：bench 的函数级读面（runner／bank／judge／semantic_gate／local_bridges 等）
# 无命令口——CLI 注册表「bench」行只有 list／prepare／selfcheck／gate／run／
# scorecard／report 七口（题库与跑批级），给不出模块级函数；待设备开口
# 「可指定模块与夹具的分命令口」。
from bench import judge as judgemod  # noqa: E402
from bench import verify_targets_migrate as vtm  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

ADAPTERS = PATHS.get("core_law") / "judge-adapters.toml"
Q1389 = REPO / "runtime" / "bench" / "questions" / "swe-rebench" / "sqlfluff__sqlfluff-1389.toml"

#: 批63 机械映射（rig 牙床 map13.json 口径）里 1389 的函数组集（本批迁移的对表锚）。
MAP13_1389_GROUPS = {
    "test/cli/commands_test.py::test__cli__command_fix_stdin",
    "test/cli/commands_test.py::test__cli__command_fix_stdin_error_exit_code",
}


class Migration(unittest.TestCase):
    """① 迁移面：检测／派生／幂等。"""

    def test_01_truncation_detection(self):
        """截断判据＝方括号不闭合；完整 id（含转义形）不误伤。"""
        self.assertTrue(vtm.is_truncated_id(
            "test/cli/commands_test.py::test__cli__command_fix_stdin["))
        self.assertTrue(vtm.is_truncated_id(
            "test/dialects/ansi_test.py::test_x[ExpressionSegment-CAST(ROUND(online_sales"))
        self.assertFalse(vtm.is_truncated_id(
            "test/core/parser/markers_test.py::test_markers__infer_next_position["
            "\\n-start_pos2-end_pos2]"))
        self.assertFalse(vtm.is_truncated_id(
            "tests/test_foo.py::test_plain"))

    def test_02_function_group_derivation(self):
        """函数组派生（批63 口径：参数化括号不计入组；类::方法整链保留）。"""
        self.assertEqual(
            vtm.function_group_of(
                "test/cli/commands_test.py::test__cli__command_fix_stdin[select"),
            "test/cli/commands_test.py::test__cli__command_fix_stdin")
        self.assertEqual(
            vtm.function_group_of(
                "tests/test_fields.py::TestErrorMessages::test_fail[custom-Custom"),
            "tests/test_fields.py::TestErrorMessages::test_fail")

    def test_03_migrate_idempotent(self):
        """迁移幂等：已迁卷面重跑＝跳过零改动（字节不变）。"""
        before = Q1389.read_text(encoding="utf-8")
        out = vtm.migrate_file(Q1389, dry_run=True)
        self.assertEqual(out["action"], "already")
        self.assertEqual(Q1389.read_text(encoding="utf-8"), before)

    def test_04_derive_matches_map13(self):
        """④ 本仓在册 1389 卷面的 verify_targets ＝ 批63 map13 函数组集（机械对表）。"""
        import tomllib
        doc = tomllib.loads(Q1389.read_text(encoding="utf-8"))
        targets = doc["question"]["judge"]["verify_targets"]
        self.assertEqual({t["id"] for t in targets}, MAP13_1389_GROUPS)
        self.assertEqual({t["kind"] for t in targets}, {"pytest-json"})
        self.assertEqual(doc["question"]["judge"].get("match"), "prefix")


class BankLoading(unittest.TestCase):
    """② 装载面：verify_targets 验装（判据住 judge-adapters.toml）。"""

    def _write_question(self, judge_extra: str) -> Path:
        """临时卷面（拷真卷面骨架；judge 段换装——不写真仓）。"""
        base = (REPO / "runtime" / "bench" / "questions" / "swe-lite"
                / "pallets__flask-4045.toml").read_text(encoding="utf-8")
        import re
        # 把 [question.judge] 段整体替换成考题面（tempfile，零真仓写入）。
        out = re.sub(r"(?ms)^\[question\.judge\].*?(?=^\[question\.env\])",
                     "[question.judge]\n" + judge_extra + "\n\n", base)
        tmp = Path(tempfile.mkdtemp(prefix="b61-vt-")) / "q.toml"
        tmp.write_text(out, encoding="utf-8")
        self.addCleanup(shutil.rmtree, tmp.parent, True)
        return tmp

    def _load(self, path: Path):
        doc = bankmod._read_toml(path)
        schema = bankmod.load_bank().schema   # 真册子闭集（categories/gates/params…）
        return bankmod._load_question(path, doc["question"]["id"], schema)

    def test_10_valid_targets_load(self):
        """合法 verify_targets（已装 kind）→ 装载过。"""
        p = self._write_question(
            'gate = "nodes_pass"\n'
            'fail_to_pass = ["tests/test_x.py::test_ok"]\n'
            'match = "prefix"\n'
            'verify_targets = [\n'
            '  { id = "tests/test_x.py::test_ok", kind = "pytest-json" },\n'
            ']\n')
        q = self._load(p)
        self.assertEqual(q.judge["verify_targets"][0]["kind"], "pytest-json")

    def test_11_unregistered_kind_rejected(self):
        """未注册 kind（闭集外）→ 拒载（fail-closed）。"""
        p = self._write_question(
            'gate = "nodes_pass"\n'
            'fail_to_pass = ["tests/test_x.py::test_ok"]\n'
            'verify_targets = [\n'
            '  { id = "tests/test_x.py::test_ok", kind = "junit-xml" },\n'
            ']\n')
        with self.assertRaises(bankmod.BankError):
            self._load(p)

    def test_12_uninstalled_kind_rejected(self):
        """注册占位（installed=false）被引用 → 拒载（考题「注册表缺适配器红」）。"""
        for kind in ("surefire-xml", "test-json", "libtest"):
            p = self._write_question(
                'gate = "nodes_pass"\n'
                'fail_to_pass = ["tests/test_x.py::test_ok"]\n'
                f'verify_targets = [ {{ id = "t::x", kind = "{kind}" }} ]\n')
            with self.assertRaises(bankmod.BankError, msg=kind):
                self._load(p)

    def test_13_bad_shapes_rejected(self):
        """缺 id／缺 kind／重复 id → 一律拒载。

        **批81 两态化**（工单件2：从零面 F 锚点）：**空清单改为合法**——空表＝
        「显式声明本题无验证目标」（从零题：起点零失败是常态不是异常）。
        故本例把空清单从「拒载」族里**移出**，另立 test_13b 钉「空表照载」。
        """
        for extra in (
            'gate = "nodes_pass"\nfail_to_pass = ["t::x"]\n'
            'verify_targets = [ { kind = "pytest-json" } ]\n',
            'gate = "nodes_pass"\nfail_to_pass = ["t::x"]\n'
            'verify_targets = [ { id = "t::x" } ]\n',
            'gate = "nodes_pass"\nfail_to_pass = ["t::x"]\n'
            'verify_targets = [ { id = "t::x", kind = "pytest-json" },'
            ' { id = "t::x", kind = "pytest-json" } ]\n',
        ):
            p = self._write_question(extra)
            with self.assertRaises(bankmod.BankError):
                self._load(p)

    def test_13b_empty_declaration_is_legal(self):
        """**批81**：空表声明**合法**（从零题）——与「缺省不声明」两态并存。

        三态各归其位：
          * 缺省（整段删掉）＝ 不声明——现状逐字节不变；
          * 空表（`verify_targets = []`）＝ **显式声明「本题无验证目标」**——**照载**；
          * 非空表 ＝ 逐条验装（照旧）。
        """
        p = self._write_question(
            'gate = "nodes_pass"\nfail_to_pass = ["t::x"]\nverify_targets = []\n')
        q = self._load(p)
        self.assertEqual(q.judge.get("verify_targets"), [],
                         "空声明应照载（从零题：起点零失败是常态非异常）")
        # 形不对（非表）仍拒——两态化不许把 fail-closed 改成放行一切。
        p2 = self._write_question(
            'gate = "nodes_pass"\nfail_to_pass = ["t::x"]\nverify_targets = "x"\n')
        with self.assertRaises(bankmod.BankError):
            self._load(p2)

    def test_14_real_bank_still_loads(self):
        """真题库全量装载过（8 迁移卷面带 verify_targets 照载）＋缺省卷面不受扰。"""
        b = bankmod.load_bank()
        qs = b.enabled_questions()
        self.assertTrue(qs)
        with_targets = [q for q in qs if q.judge.get("verify_targets")]
        self.assertGreaterEqual(len(with_targets), 8)
        # 没声明 verify_targets 的卷面照旧（可选声明——缺省零变化）。
        plain = [q for q in qs if not q.judge.get("verify_targets")]
        self.assertTrue(plain)
        for q in plain[:5]:
            self.assertNotIn("match", q.judge)


class JudgeConsistency(unittest.TestCase):
    """③ 判读一致：判卷器前缀路（截断 id）＝ 注册表路（函数组 target_id）。"""

    #: 1389 F2P 截断 id（卷面原文）与其函数组（注册表登记）。
    F2P_TRUNC = "test/cli/commands_test.py::test__cli__command_fix_stdin_error_exit_code[select"
    F2P_GROUP = "test/cli/commands_test.py::test__cli__command_fix_stdin_error_exit_code"
    #: 真实实例（批63 map13 可见实例——函数组内的参数化身份）。
    INST_A = ("test/cli/commands_test.py::test__cli__command_fix_stdin_error_exit_code"
              "[select col from a join b using (c)-1--v-Unfixable violations detected.]")
    INST_B = ("test/cli/commands_test.py::test__cli__command_fix_stdin_error_exit_code"
              "[create TABLE a.t (a int)-0--]")
    P2P_INSTANCE = "test/cli/commands_test.py::test__cli__command_lint_parse_with_retcode[command0-1]"
    F2P_GROUP_PASS = "test/cli/commands_test.py::test__cli__command_fix_stdin[select]"

    def _console(self, failed: list[str], passed: list[str]) -> str:
        lines = [f"FAILED {x} - AssertionError: boom" for x in failed]
        lines += [f"PASSED {x}" for x in passed]
        n = len(failed)
        lines.append(f"================= {n} failed, {len(passed)} passed"
                     " in 0.38s =================")
        return "\n".join(lines) + "\n"

    def _judge_path(self, output: str) -> str:
        """判卷器路：F2P 截断 id ＋ match=prefix → verdict（判卷核心真跑）。"""
        res = judgemod.judge_official_output(
            output, [self.F2P_TRUNC], [self.P2P_INSTANCE], match="prefix")
        return str(res.get("verdict"))

    def _registry_path(self, output: str, *, p2p: list[str] | None = None) -> str:
        """注册表路：F 求值 → 声明目标（F2P 组全过才过＋P2P 一败即败）→ verdict。

        判读语义与判卷器同形（判读一致的全部内容）：
          * F2P：截断 id → 函数组（注册表 target_id）；组内**任一实例红＝组红**，
            **零证据＝红**（not_found 不冒充过——fail-closed），组内全绿才绿；
          * P2P：平衡 id 逐字在 F 即红（判卷器抽验同款）；截断 P2P 组同组判定。
        """
        import tomllib
        doc = tomllib.loads(Q1389.read_text(encoding="utf-8"))
        judge = doc["question"]["judge"]
        f = fs.failure_set_console(output, ADAPTERS)
        failed_ids = {
            ln[len("FAILED "):].split(" - ", 1)[0].strip()
            for ln in output.splitlines() if ln.startswith("FAILED ")}
        passed_ids = {
            ln[len("PASSED "):].strip() for ln in output.splitlines()
            if ln.startswith("PASSED ")}

        def group_state(group: str) -> str:
            """组判定：red／green／none（无证据）。"""
            members = [x for x in (f | passed_ids)
                       if vtm.function_group_of(x) == group]
            if not members:
                return "none"
            failing_here = [x for x in members if x in f]
            return "red" if failing_here else "green"

        # F2P：注册表登记的每个目标组都必须有绿证据；红或零证据都 fail。
        for target in (judge.get("verify_targets") or []):
            if group_state(target["id"]) in ("red", "none"):
                return "fail"
        # P2P：与判卷器路同一份显式回归节点；一败即败。
        for tid in (p2p or []):
            if vtm.is_truncated_id(tid):
                if group_state(vtm.function_group_of(tid)) == "red":
                    return "fail"
            elif tid in failed_ids:
                return "fail"
        return "pass"

    def test_20_all_green_same_verdict(self):
        """全绿：两路同判 pass。"""
        out = self._console([], [self.INST_A, self.INST_B, self.P2P_INSTANCE,
                                 self.F2P_GROUP_PASS])
        self.assertEqual(self._judge_path(out), "pass")
        self.assertEqual(self._registry_path(out), "pass")

    def test_21_f2p_red_same_verdict(self):
        """F2P 一例红（组内另一例绿）：两路同判 fail（组判定全过才过）。"""
        out = self._console([self.INST_A], [self.INST_B, self.P2P_INSTANCE,
                                            self.F2P_GROUP_PASS])
        self.assertEqual(self._judge_path(out), "fail")
        self.assertEqual(self._registry_path(out), "fail")

    def test_22_only_p2p_red_same_verdict(self):
        """仅 P2P 红：两路同判 fail（P2P 一败即败——补丁弄坏了存量绿，官方语义）。"""
        out = self._console([self.P2P_INSTANCE], [self.INST_A, self.INST_B,
                                                 self.F2P_GROUP_PASS])
        self.assertEqual(self._judge_path(out), "fail")
        self.assertEqual(self._registry_path(out, p2p=[self.P2P_INSTANCE]), "fail")

    def test_23_no_match_same_verdict(self):
        """零命中（输出没有该组任何身份）：两路同判 fail（not_found 不冒充过）。"""
        out = self._console([], [self.P2P_INSTANCE])
        res = judgemod.judge_official_output(
            out, [self.F2P_TRUNC], [self.P2P_INSTANCE], match="prefix")
        self.assertEqual(str(res.get("verdict")), "fail")
        self.assertEqual(self._registry_path(out), "fail")

    def test_24_registry_universe_bounds_f(self):
        """F ⊆ Tests（CONV-01 前提的卷面侧）：输出身份对函数组归并后 ⊆ 声明集。"""
        import tomllib
        doc = tomllib.loads(Q1389.read_text(encoding="utf-8"))
        declared = {t["id"] for t in doc["question"]["judge"]["verify_targets"]}
        out = self._console([self.INST_A], [self.INST_B, self.P2P_INSTANCE])
        f = fs.failure_set_console(out, ADAPTERS)
        groups = {vtm.function_group_of(x) for x in f}
        self.assertTrue(groups <= declared,
                        f"F 的函数组 {groups} 越声明集 {declared}")


if __name__ == "__main__":
    unittest.main()
