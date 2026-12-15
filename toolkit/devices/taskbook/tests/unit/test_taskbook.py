"""任务书闸执法面（任务书流程一期批，分支 law/taskbook）：考题七型——纯机械面。

法源：core/law/taskbook-policy.toml（骨架槽位闭集／三型分型／反模式四条／人判清单／收口检查项闭集）；
判据全从政策件现读，测试里不抄闭集进断言字面量。

考题七型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① lint 正样本全绿：正样本书（语料真本复制进夹具）零红；
  ② lint 负样本逐条红：缺节／缺裁定标注／唠叨词／考题无先红／无受阻协议——各一条最小夹具，逐条点名；
  ③ 三型分型：调研型书缺施工型节不算缺（节差异合法，不误报）；
  ④ close 正例：临时 worktree 复算五项全绿；
  ⑤ close 负例：未完工状态逐项点名（无考题件／考题红／补笔未做）；
  ⑥ 政策件缺段／越闭集拒载；
  ⑦ 人判清单存在性断言：人判项不许进机械面（塞了就红）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）


诚实面（前置说明，不藏）：close 第三项里的 gates 两趟在单测里用**替身命令**跑逻辑对照
（基线从台账读、两趟比不劣于）——真 gates 两趟要编 Rust 核心与 Lean 证书链，不宜进单测；
真 gates 两趟在批次验收段实跑，实跑读数见交付报告⑤。替身命令与真 gates 出同形末行 JSON
（tool/status/detail.failed），走的判定代码是同一条。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import taskbook
from tests._tb_cli import tb_cli
REPO_ROOT = _wake.project_dir(Path(__file__))
REPO = REPO_ROOT
POLICY_PATH = _wake.path('core_law') / 'taskbook-policy.toml'
POSITIVE_BOOK = '# 预算零值批 · 施工图（mcode 任务书，2026-11-14）\n\n> 你在 /Users/moc/workspaces/SiAgent/sihankor-wt-budget（git worktree，基线 2511cf4，分支 law/budget-zero）干活。\n> 一句话目标：**立「budget 数值 0＝不设预算」语义（AGT-06 该档不执法），并把 bench 跑题场景的内层写作预算掐掉（0 化，外层护栏 150 万字/60 轮独扛收口）。**\n> 用户裁定原话（2026-11-14）：「预算不可越的数值可以改成 0，就是不设预算。」\n> 先读：runtime/sihruntime/tools.py:234 _spent_tokens、runtime/bench/bank.toml [run]、runtime/bench/runner.py run_real 的外层护栏面。\n\n## 设计（定死，别另起）\n\n1. **语义立法**：工牌 budget 任一档数值 **0＝该档不设**；正值行为逐字节不变。\n2. **gateway 两处短路**：tokens 判定与 calls 判定改 0 值不执法。\n\n## 执行受阻协议\n\n宿主闸挡解释器时：静态施工＋考题齐交付＋标注预期红绿点，验证归主编排补跑；绕行命令\n`uv run --no-project --python-preference only-system python3` 优先用。\n\n## 考题（先红后绿，新测试件 runtime/tests/test_budget_zero.py）\n\n①tokens=0：全程无 AGT-06 拒；\n②calls=0：同理调用次数不拒；\n③正值行为逐字节不变。\n\n## 验收（照抄进报告）\n\n先红后绿双阶段；`cd runtime && env PYTHONPATH=.. python3 -m unittest discover -s tests`；仓根 `python3 py/gates.py` 对照零回归；AGENTS/HANDBOOK 重渲有 diff 补笔提交（最终提交之后跑）。\n\n## 边界\n\n不 push、不合并、不 sign；不动 _spent_tokens 计数口径。commit（--no-verify）：`feat: 预算零值语义——budget 档 0=不设`\n\n## 报告格式\n\n①先红后绿摘录（文件:行） ②改动清单 ③五考题实跑 ④验收照抄（含补笔证明） ⑤偏差如实 ⑥遗留\n'
SURVEY_BOOK = '# 接入面调研批 · 施工图（mcode 任务书，2026-11-16）\n\n> 你在 /Users/moc/workspaces/SiAgent/sihankor-wt-survey（git worktree，基线 abc1234，分支 law/survey）干活。\n> 一句话目标：**把各家的接入面形态摸清楚，出一份可抄的判读件**。用户裁定（2026-11-16）：「先摸清再动手」。\n> 先读：research/INDEX.md（调研册登记面）、docs/vendor-a.md:12。\n\n## 判读件\n\n逐条出处：docs/vendor-a.md:12 —— 取件级别＝README 级。\n\n## 验收（照抄进报告）\n\n`cd runtime && python3 -m unittest discover -s tests`；仓根 `python3 py/gates.py` 对照零回归。\n\n## 执行受阻协议\n\n受阻就静态交付；绕行命令 `uv run --no-project --python-preference only-system python3`。\n\n## 边界\n\n不 push、不合并、不 sign；不下载不部署。commit（--no-verify）：`docs: 接入面调研批`\n\n## 报告格式\n\n①判读件 ②逐条出处 ③结论三态 ④偏差如实 ⑤遗留\n'
PROBE_GREEN = '"""收口闸探针（close 正例夹具）：一行绿。"""\n\nimport unittest\n\n\nclass TaskbookCloseProbeTest(unittest.TestCase):\n    def test_probe_green(self):\n        self.assertTrue(True)\n'
PROBE_RED = '"""收口闸探针（close 负例夹具）：一行红。"""\n\nimport unittest\n\n\nclass TaskbookCloseProbeTest(unittest.TestCase):\n    def test_probe_red(self):\n        self.fail("探针故意红：考题实跑必须点名红")\n'
PROBE_REL = _wake.rel('toolkit_devices', 'taskbook', 'tests', 'unit', 'test_taskbook_close_probe.py')
GATES_STUB = '#!/usr/bin/env python3\n"""替身 gates（单测用）：出与真 gates 同形的末行 JSON。"""\nimport json\n\nprint("  [stub] gates 替身跑完")\nprint(json.dumps({"tool": "gates", "status": "ok",\n                  "detail": {"failed": []}, "forms_pending": []}, ensure_ascii=False))\n'

def _drop_section(text: str, heading: str) -> str:
    """删掉一个 ## 节（连正文）——造最小负例夹具用。"""
    lines = text.splitlines()
    out: list[str] = []
    skipping = False
    for line in lines:
        if line.startswith('## ') and heading in line:
            skipping = True
            continue
        if skipping:
            if line.startswith('## '):
                skipping = False
            else:
                continue
        out.append(line)
    return '\n'.join(out) + '\n'

def _slot_ids(policy: dict) -> dict[str, str]:
    """槽位 id→label（从政策件现读，测试不抄闭集字面量）。"""
    return {str(s['id']): str(s.get('label', s['id'])) for s in policy['skeleton']['slots']}

def _ap_id(policy: dict, marker: str) -> str:
    """按 kind 找反模式 id（从政策件现读）。"""
    for ap in policy['antipatterns']:
        if marker in str(ap.get('note', '')) or marker in str(ap.get('id', '')):
            return str(ap['id'])
    raise AssertionError(f'政策件里找不到反模式：{marker}')

def _violations(result: dict) -> list[str]:
    return [str(v['id']) for v in result['violations']]

class LintPositiveTest(unittest.TestCase):
    """考题①：正样本零红。"""

    def setUp(self):
        self.policy = taskbook.load_policy()
        self.result = taskbook.lint(self.policy, POSITIVE_BOOK, None)

    def test_positive_book_zero_violations(self):
        self.assertEqual(_violations(self.result), [], f'正样本不该有红：{_violations(self.result)}')

    def test_positive_book_typed_construction(self):
        self.assertEqual(self.result['type'], '施工')

    def test_positive_book_no_manual_flag(self):
        self.assertEqual(self.result['manual'], [])

    def test_lint_emits_single_json_line_with_op_and_violations(self):
        """末行单行 JSON：tool/op/status/violations 齐。"""
        with tempfile.TemporaryDirectory() as td:
            spec = Path(td) / 'SPEC.md'
            spec.write_text(POSITIVE_BOOK, encoding='utf-8')
            # 设备子进程一律经总台起（唤醒上下文由总台现建；裸起必然 not_woken）。
            data = tb_cli('lint', str(spec))['payload']
        self.assertEqual(data['tool'], 'taskbook')
        self.assertEqual(data['op'], 'lint')
        self.assertIn('status', data)
        self.assertIn('violations', data['detail'])

class LintNegativeTest(unittest.TestCase):
    """考题②：五类负样本逐条红（各一条最小夹具）。"""

    def setUp(self):
        self.policy = taskbook.load_policy()
        self.slots = _slot_ids(self.policy)

    def _lint(self, text: str) -> dict:
        return taskbook.lint(self.policy, text, None)

    def test_neg_missing_section_named(self):
        text = _drop_section(POSITIVE_BOOK, '边界')
        result = self._lint(text)
        ids = _violations(result)
        self.assertIn('missing_slot:boundary', ids, f'缺节没点名：{ids}')

    def test_neg_missing_ruling_quote_named(self):
        text = POSITIVE_BOOK.replace('> 用户裁定原话（2026-11-14）：「预算不可越的数值可以改成 0，就是不设预算。」\n', '')
        result = self._lint(text)
        ids = _violations(result)
        self.assertIn('slot_element:goal:ruling_quote', ids, f'缺裁定标注没点名：{ids}')

    def test_neg_nagging_wordlist_named(self):
        text = POSITIVE_BOOK + '\n交付时务必把台账对一遍。\n'
        result = self._lint(text)
        ids = _violations(result)
        self.assertIn(_ap_id(self.policy, '唠叨'), ids, f'唠叨词没点名：{ids}')

    def test_neg_nagging_word_in_bracket_exempt(self):
        """词表自陈豁免：括号里列出词不算唠叨（词表本身不算毛病）。"""
        text = POSITIVE_BOOK + '\n词表自陈：〔务必／千万／切记〕三类词禁用。\n'
        result = self._lint(text)
        self.assertEqual(_violations(result), [], f'括号里的词表不该判红：{_violations(result)}')

    def test_neg_exam_without_red_marker_named(self):
        text = POSITIVE_BOOK.replace('## 考题（先红后绿，新测试件', '## 考题（新测试件')
        result = self._lint(text)
        ids = _violations(result)
        self.assertIn(_ap_id(self.policy, '预期红'), ids, f'考题无先红没点名：{ids}')

    def test_neg_missing_blocked_protocol_named(self):
        text = _drop_section(POSITIVE_BOOK, '执行受阻协议')
        result = self._lint(text)
        ids = _violations(result)
        self.assertIn(_ap_id(self.policy, '受阻协议'), ids, f'缺受阻协议没点名：{ids}')
        self.assertNotIn('missing_slot:blocked_protocol', ids, '缺受阻协议只报一次（反模式代报，不重复计红）')

    def test_neg_lint_exit_code_is_one_and_only_reports(self):
        """红→退出码 1；lint 只报告不拦截（不改任何文件）。"""
        text = _drop_section(POSITIVE_BOOK, '边界')
        with tempfile.TemporaryDirectory() as td:
            spec = Path(td) / 'SPEC.md'
            spec.write_text(text, encoding='utf-8')
            before = spec.read_bytes()
            proc = subprocess.run([sys.executable, str(_wake.path('taskbook_src')), 'lint', str(spec)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertEqual(spec.read_bytes(), before, 'lint 不许改文件')

class TypePartitionTest(unittest.TestCase):
    """考题③：三型分型——调研型的节差异合法，不误报缺施工节。"""

    def setUp(self):
        self.policy = taskbook.load_policy()

    def test_survey_type_detected(self):
        result = taskbook.lint(self.policy, SURVEY_BOOK, None)
        self.assertEqual(result['type'], '调研')

    def test_survey_book_not_flagged_missing_construction_slots(self):
        result = taskbook.lint(self.policy, SURVEY_BOOK, None)
        ids = _violations(result)
        for sid in ('exam', 'design', 'supplement'):
            self.assertNotIn(f'missing_slot:{sid}', ids, f'调研型不该因缺施工型节位被判红：{ids}')

    def test_survey_book_still_checked_on_its_own_slots(self):
        """分型只放宽节位清单，不放宽该型自己的必含要素。"""
        text = _drop_section(SURVEY_BOOK, '边界')
        result = taskbook.lint(self.policy, text, None)
        self.assertIn('missing_slot:boundary', _violations(result))

    def test_type_override_flag(self):
        result = taskbook.lint(self.policy, SURVEY_BOOK, '施工')
        self.assertEqual(result['type'], '施工')
        self.assertIn('missing_slot:exam', _violations(result))

class PolicyLoadTest(unittest.TestCase):
    """考题⑥：政策件缺段／越闭集拒载（fail-closed）。"""

    def setUp(self):
        self.text = POLICY_PATH.read_text(encoding='utf-8')
        self.tmp = tempfile.TemporaryDirectory(prefix='sih-taskbook-policy-')
        self.addCleanup(self.tmp.cleanup)
        self.td = Path(self.tmp.name)

    def _write(self, text: str) -> Path:
        p = self.td / 'policy.toml'
        p.write_text(text, encoding='utf-8')
        return p

    def test_real_policy_loads(self):
        policy = taskbook.load_policy(POLICY_PATH)
        self.assertTrue(policy['skeleton']['slots'])

    def test_neg_missing_manual_only_section_rejected(self):
        text = re.sub('\\n\\[\\[manual_only\\]\\].*?(?=\\n# ={10,})', '\n', self.text, flags=re.S)
        self.assertNotEqual(text, self.text, '夹具自检：manual_only 段没删掉')
        with self.assertRaises(taskbook.PolicyError):
            taskbook.load_policy(self._write(text))

    def test_neg_antipattern_kind_out_of_closed_set_rejected(self):
        text = self.text.replace('kind = "wordlist"', 'kind = "semantic_judge"')
        self.assertNotEqual(text, self.text)
        with self.assertRaises(taskbook.PolicyError):
            taskbook.load_policy(self._write(text))

    def test_neg_slot_without_any_detection_rejected(self):
        text = self.text.replace('content_markers = ["worktree", "你在"]\n', '')
        self.assertNotEqual(text, self.text)
        with self.assertRaises(taskbook.PolicyError):
            taskbook.load_policy(self._write(text))

    def test_neg_type_pointing_unknown_slot_rejected(self):
        text = self.text.replace('"landing", "goal", "read_first", "design"', '"landing", "no_such_slot", "read_first", "design"')
        self.assertNotEqual(text, self.text)
        with self.assertRaises(taskbook.PolicyError):
            taskbook.load_policy(self._write(text))

    def test_neg_close_check_kind_out_of_closed_set_rejected(self):
        text = self.text.replace('kind = "gates_twice"', 'kind = "gates_forever"')
        self.assertNotEqual(text, self.text)
        with self.assertRaises(taskbook.PolicyError):
            taskbook.load_policy(self._write(text))

class ManualOnlyTest(unittest.TestCase):
    """考题⑦：人判清单存在性——人判项不许进机械面（塞了就红）。"""

    def setUp(self):
        self.policy = taskbook.load_policy()
        self.manual = self.policy.get('manual_only', [])
        self.src = _wake.path('taskbook_src').read_text(encoding='utf-8')
        self.policy_text = POLICY_PATH.read_text(encoding='utf-8')

    def test_manual_only_section_exists_and_non_empty(self):
        self.assertTrue(self.manual, '政策件必须自声明人判清单')

    def test_manual_items_carry_id_label_why_judge(self):
        for item in self.manual:
            for key in ('id', 'label', 'why', 'judge'):
                self.assertTrue(str(item.get(key, '')).strip(), f"人判项缺 {key}：{item.get('id')}")

    def test_manual_ids_not_hardcoded_in_mechanical_source(self):
        for item in self.manual:
            self.assertNotIn(str(item['id']), self.src, f"人判项 {item['id']} 被塞进机械面（py/taskbook.py）")

    def test_manual_ids_not_smuggled_into_mechanical_policy_sections(self):
        mechanical = self.policy_text.split('[[manual_only]]')[0]
        for item in self.manual:
            self.assertNotIn(str(item['id']), mechanical, f"人判项 {item['id']} 被塞进机械面（政策件前半段）")

    def test_manual_hint_never_turns_red(self):
        """命中人判提示 ≠ 判红：退出码仍是 0（提示归人判，不进机械面）。"""
        text = POSITIVE_BOOK.replace('## 设计（定死，别另起）', '## 设计（定死，别另起）\n\n背景：我们已有的基建已深，缺的＝运行时代码的性质验证。')
        result = taskbook.lint(self.policy, text, None)
        self.assertTrue(result['manual'], '人判提示该出')
        self.assertEqual(_violations(result), [], f'人判提示不该带红：{_violations(result)}')

class CloseGateTest(unittest.TestCase):
    """考题④⑤：收口闸——正例五项全绿；负例逐项点名。"""

    def setUp(self):
        self.policy = taskbook.load_policy()
        self.tmp = tempfile.TemporaryDirectory(prefix='sih-taskbook-close-')
        self.td = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.stub = self.td / 'gates_stub.py'
        self.stub.write_text(GATES_STUB, encoding='utf-8')
        self._worktrees: list[str] = []
        self._branches: list[str] = []
        self._prune_stale_branches()

    def _prune_stale_branches(self) -> None:
        """清掉上轮遗留的临时分支（只清本测试自己的前缀，不碰别的会话的分支）。"""
        out = subprocess.run(['git', '-C', str(REPO_ROOT), 'branch', '--list', 'test/close_*', 'test/taskbook*'], capture_output=True, text=True).stdout
        for line in out.splitlines():
            name = line.strip().lstrip('* ').strip()
            if name:
                subprocess.run(['git', '-C', str(REPO_ROOT), 'branch', '-D', name], capture_output=True, text=True)

    def tearDown(self):
        for wt in self._worktrees:
            subprocess.run(['git', '-C', str(REPO_ROOT), 'worktree', 'remove', '--force', wt], capture_output=True, text=True)
        for br in self._branches:
            subprocess.run(['git', '-C', str(REPO_ROOT), 'branch', '-D', br], capture_output=True, text=True)
        subprocess.run(['git', '-C', str(REPO_ROOT), 'worktree', 'prune'], capture_output=True, text=True)

    def _base_commit(self) -> str:
        """收口被核对象的基点提交号：**优先本树自身的尖**（HEAD）。

        基点＝被测树自身的尖：收口闸跑的是本树的码，基点须与码同源；master 落后时取
        master 会让手册／AGENTS 的重渲码与基点树错位（补笔第 3 步 handbook --check 误红）。
        取不到 HEAD（空仓）再退回本地 base 分支／远端跟踪引用（detached 克隆缺基线）。
        """
        proc = subprocess.run(['git', '-C', str(REPO_ROOT), 'rev-parse', '--verify', '--quiet', 'HEAD'], capture_output=True, text=True)
        sha = proc.stdout.strip()
        if proc.returncode == 0 and sha:
            return sha
        base = str(self.policy['close']['base_branch'])
        for ref in (base, f'origin/{base}'):
            proc = subprocess.run(['git', '-C', str(REPO_ROOT), 'rev-parse', '--verify', '--quiet', ref], capture_output=True, text=True)
            sha = proc.stdout.strip()
            if proc.returncode == 0 and sha:
                return sha
        raise AssertionError(f'收口基点解析不到：本地 {base} 与 origin/{base} 都不在（detached 克隆缺基线）')

    def _worktree(self, name: str) -> Path:
        """自 base 的基点提交起一个临时 worktree＋新分支（close 的被核对象）。"""
        wt = self.td / name
        subprocess.run(['git', '-C', str(REPO_ROOT), 'worktree', 'add', '--detach', str(wt), self._base_commit()], check=True, capture_output=True, text=True)
        branch = f'test/{name}-{os.getpid()}-{len(self._worktrees)}'
        subprocess.run(['git', '-C', str(wt), 'checkout', '-b', branch], check=True, capture_output=True, text=True)
        self._worktrees.append(str(wt))
        self._branches.append(branch)
        return wt

    def _commit(self, wt: Path, rel_path: str, content: str, message: str) -> None:
        target = wt / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        subprocess.run(['git', '-C', str(wt), 'add', rel_path], check=True, capture_output=True, text=True)
        subprocess.run(['git', '-C', str(wt), 'commit', '-m', message, '--no-verify'], check=True, capture_output=True, text=True)

    def _close(self, wt: Path) -> dict:
        """跑 close（gates 用替身命令；经总台起设备——唤醒上下文由总台建），回末行 JSON。"""
        res = tb_cli('close', '--worktree', str(wt), '--base', self._base_commit(), '--gates-cmd', f'{sys.executable} {self.stub}')
        data = dict(res['payload'])
        data['_stdout'] = res['stdout']
        data['_returncode'] = res['exit']
        return data

    @staticmethod
    def _check(data: dict, cid: str) -> dict:
        for chk in data['detail']['checks']:
            if chk['id'] == cid:
                return chk
        raise AssertionError(f'close 报告里没有检查项 {cid}')

    def test_pos_five_checks_green(self):
        wt = self._worktree('close_pos')
        self._commit(wt, PROBE_REL, PROBE_GREEN, 'feat: taskbook 收口闸探针批（close 正例夹具）')
        data = self._close(wt)
        failed = [c for c in data['detail']['checks'] if not c['ok']]
        self.assertEqual(failed, [], f'正例五项该全绿：{failed}')
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['_returncode'], 0)

    def test_neg_no_exam_file_in_diff_named(self):
        wt = self._worktree('close_noexam')
        self._commit(wt, 'docs/taskbook-note.md', '# 笔记\n\n没有考题件。\n', 'docs: taskbook 笔记批（无考题件）')
        data = self._close(wt)
        chk = self._check(data, 'commits')
        self.assertFalse(chk['ok'], 'diff 里没考题件该红')
        self.assertTrue(chk.get('repro'), '红项要给复现命令')

    def test_neg_exam_red_named(self):
        wt = self._worktree('close_examred')
        self._commit(wt, PROBE_REL, PROBE_RED, 'feat: taskbook 收口闸探针批（故意红）')
        data = self._close(wt)
        chk = self._check(data, 'exam_run')
        self.assertFalse(chk['ok'], '考题红该被点名')
        self.assertTrue(chk.get('repro'))

    def test_neg_supplement_not_done_named(self):
        wt = self._worktree('close_nosup')
        self._commit(wt, PROBE_REL, PROBE_GREEN, 'feat: taskbook 收口闸探针批（补笔未做）')
        agents = wt / 'AGENTS.md'
        agents.write_text(agents.read_text(encoding='utf-8') + '\n<!-- 补笔没做：手工行 -->\n', encoding='utf-8')
        subprocess.run(['git', '-C', str(wt), 'add', 'AGENTS.md'], check=True, capture_output=True, text=True)
        subprocess.run(['git', '-C', str(wt), 'commit', '-m', 'docs: taskbook 补笔未做（陈的 AGENTS）', '--no-verify'], check=True, capture_output=True, text=True)
        data = self._close(wt)
        chk = self._check(data, 'supplement')
        self.assertFalse(chk['ok'], '补笔未做该被点名')

    def test_neg_commit_prefix_named(self):
        wt = self._worktree('close_badprefix')
        self._commit(wt, PROBE_REL, PROBE_GREEN, '随手改点东西（没有规范前缀）')
        data = self._close(wt)
        chk = self._check(data, 'commit_prefix')
        self.assertFalse(chk['ok'], 'commit 前缀不合该被点名')

    def test_runtime_exam_root_hit(self):
        """runtime 分根钉（2026-12-03）：runtime/tests/ 考题命中带 PYTHONPATH 的 -p 形状。

        默认形状（cwd=runtime·-k 词干·无 PYTHONPATH）在全新工地被本机残留 editable
        .pth 劫持包名 tests → from tests.* 全灭；政策件须有 runtime 分根，且旧根不破。
        """
        cfg = self.policy.get('close', {})
        runtime_root_prefix_rel = _wake.rel('toolkit_devices', 'taskbook', 'tests', 'unit', 'test_x.py')
        hit = taskbook.exam_root_for(cfg, runtime_root_prefix_rel)
        self.assertIsNotNone(hit, f'{runtime_root_prefix_rel} 考题未命中任何分根')
        cwd_rel, cmd = hit
        self.assertEqual(cwd_rel, '.', 'runtime 分根 cwd 应为仓根')
        self.assertIn('-p', ' '.join(cmd), 'runtime 分根命令应含 -p 文件名形状')
        exp = taskbook.exam_root_for(cfg, 'experiments/rigs/foo/test_bar.py')
        self.assertIsNotNone(exp, 'experiments 考卷分根被改坏')
        self.assertIn('{exam_dir}', exp[1], 'experiments/ 考题应命中 experiments 分根（-s {exam_dir} 形状）')

class LocalCopyPlanTest(unittest.TestCase):
    """建场拷贝清单（CHAT-2b，2026-12-03）：**排班表不进工区**——工地面必须自足。

    理由（法源侧见 core/law/taskbook-policy.toml [dispatch].copy_local_files 注释）：
    P0-3 路线＝external-own-credentials——钥匙件不拷，**引用接入段的派席表也不拷**；
    排班表入工地＝裸跑时装载即崩（派席表引用的接入段不在接入件在册），
    而真克隆态＝零席位＝如实缺席路径（工具照跑，不瘫工具）。
    """

    def _cfg(self) -> dict:
        policy = taskbook.load_policy()
        return dict(policy.get('dispatch') or {})

    def test_01_seats_registry_not_in_copy_list(self):
        """政策件拷贝清单不含排班表（.sih/seats.toml）。"""
        cfg = self._cfg()
        listed = [str(x) for x in cfg.get('copy_local_files') or []]
        self.assertNotIn('.sih/seats.toml', listed, '拷贝清单又含排班表了——排班表进工地＝裸跑装载即崩')

    def test_02_keys_and_seats_absent_from_plan(self):
        """派单拷贝计划既不含钥匙件，也不含排班表。"""
        cfg = self._cfg()
        plan = taskbook.plan_local_copies(cfg, REPO_ROOT)
        self.assertNotIn('.sih/seats.toml', [str(x) for x in plan], '派单拷贝计划含排班表')
        keys_rel = str((taskbook.load_policy().get('dispatch', {}).get('secret_boundary', {}) or {}).get('deny_copy', [None])[0] or '.sih/keys.toml')
        self.assertNotIn(keys_rel, [str(x) for x in plan], '派单拷贝计划含钥匙件——钥匙不进工区')

    def test_03_copied_worktree_has_no_seats_nor_keys(self):
        """真拷一遍到临时工区：工区里既没有排班表，也没有钥匙文件。"""
        import shutil
        cfg = self._cfg()
        plan = taskbook.plan_local_copies(cfg, REPO_ROOT)
        with tempfile.TemporaryDirectory() as td:
            wt = Path(td) / 'wt'
            wt.mkdir()
            for rel in plan:
                src = REPO_ROOT / rel
                dst = wt / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            self.assertFalse((wt / '.sih' / 'seats.toml').exists(), '工区里落了排班表——裸跑装载即崩（2026-12-03 收稿闸实证）')
            self.assertFalse((wt / '.sih' / 'keys.toml').exists(), '工区里落了钥匙件——钥匙不进工区')

    def test_04_eye_onnx_pointer_still_copied(self):
        """保留件：眼模型本地路径指针仍拷（缺它眼面无模型可载；它不含任何凭据）。"""
        cfg = self._cfg()
        listed = [str(x) for x in cfg.get('copy_local_files') or []]
        self.assertIn('eye-onnx.local.toml', listed, '眼模型路径指针被误删——它不含凭据，不属排班表那一类')
class HelpUsageTest(unittest.TestCase):
    """--help／-h（唯一一个参数）：只回用法文本，不加载政策件、不起子命令、不写任何文件。"""

    def test_help_prints_usage_and_skips_work(self):
        import contextlib
        import io
        from unittest import mock

        def _boom(*_a, **_k):
            raise AssertionError('问用法时起了业务动作')

        for flag in ('--help', '-h'):
            buf = io.StringIO()
            with mock.patch.object(taskbook, 'load_policy', _boom), \
                    mock.patch.object(taskbook, 'cmd_lint', _boom), \
                    mock.patch.object(taskbook, 'cmd_close', _boom), \
                    mock.patch.object(taskbook, 'cmd_dispatch', _boom), \
                    mock.patch.object(taskbook, 'cmd_collect', _boom), \
                    contextlib.redirect_stdout(buf):
                rc = taskbook.main([flag])
            self.assertEqual(rc, 2, flag)
            out = buf.getvalue()
            self.assertIn('用法：', out, flag)
            self.assertEqual(json.loads(out.strip().splitlines()[-1])['status'], 'usage', flag)

    def test_unknown_op_returns_usage_not_typeerror(self):
        """不认的子命令：打用法回执（退 2），emit 参数齐、不得 TypeError。"""
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = taskbook.main(['no-such-op-xyz'])
        self.assertEqual(rc, 2)
        out = buf.getvalue()
        self.assertIn('不认的子命令', out)
        self.assertEqual(json.loads(out.strip().splitlines()[-1])['status'], 'usage')


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
