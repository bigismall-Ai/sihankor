"""红蓝对抗工具执法面（红蓝工具批，分支 law/redblue-tool）：考题六型——纯机械面，**不真调后端**。

法源：core/law/redblue-tool.toml（后端闭集／独立性条款／差异对表口径／台账字段闭集／缺席闭集）；
判据全从政策件现读，测试里不抄闭集进断言字面量。

考题六型（每型必须红得起来——断言「拒」而不是「没发生」）：
  ① 后端闭集越型拒：越出政策件后端闭集的后端名即拒（fail-closed），不许静默降级；
  ② 差异对表恰数：红 3 击蓝 2 击、1 击同题不同判 → 红独有 2／蓝独有 1／同题分歧 1；
  ③ 重放同分：同两稿重跑对表逐字节同（差异表是两稿的纯函数）；
  ④ 独立性：两席各自独立调用＋静态注入检测（任务书流经路径无交叉注入）＋交叉引用书即拒；
  ⑤ 台账字段闭集越型拒：多键少键即拒；只追加、改中间一行即链断；
  ⑥ 后端缺席：探活失败／凭证不可用 → 如实记缺席行（status=absent），不冒充成功。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import ast
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
import redblue
REPO_ROOT = _wake.project_dir(Path(__file__))
REPO = REPO_ROOT
RED_BOOK = '# 红队攻击书 · 夹具\n\n## 三、逐击\n\n1. 机制一：收工闸判的是「有没有任何一条判卷 pass」。\n2. 机制二：锁只护住了写，没护住算 prev/t/hash 这一步。\n3. 机制三：终局 reason 的 N 与列出的命令条数对不上。\n'
BLUE_BOOK = '# 蓝队防守书 · 夹具\n\n## 三、逐条论断\n\n1. 防守论断一：判卷口径与终局 reason 两本账须能机械对表。\n4. 防守论断四：并发写面须有性质测试兜底。\n'

def _runner_for(red_out: str, blue_out: str, calls: list | None=None):
    """假后端：按调用序回话（第一调回红稿话，第二调回蓝稿话），把 argv 记下来。"""
    outs = [red_out, blue_out]
    state = {'n': 0}

    def runner(argv, cwd, timeout):
        if calls is not None:
            calls.append(list(argv))
        n = state['n']
        state['n'] += 1
        return (0, outs[min(n, len(outs) - 1)], '')
    return runner

def _ok_prober(argv):
    return (0, 'stub-version 0.0.0', '')

class RedblueToolTest(unittest.TestCase):
    """红蓝对抗工具的机械执法面。"""

    def setUp(self):
        self.policy = redblue.load_policy()
        self.tmp = tempfile.TemporaryDirectory(prefix='sih-redblue-')
        self.td = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.rec = self.td / 'rec'

    def test_neg_backend_out_of_closed_set_rejected(self):
        """越型后端即拒：函数面抛错，CLI 面退出码非零——不许静默降级成别的后端。"""
        with self.assertRaises(redblue.RedblueError) as ctx:
            redblue.run(self.td / 'r.md', self.td / 'b.md', backend='no-such-backend', cwd=str(self.td), out_dir=str(self.td / 'out'), policy=self.policy, runner=_runner_for('x', 'y'), prober=_ok_prober, ledger_path=self.td / 'ledger.ndjson', recording_dir=self.rec)
        self.assertIn('no-such-backend', str(ctx.exception))
        (self.td / 'r.md').write_text(RED_BOOK, encoding='utf-8')
        (self.td / 'b.md').write_text(BLUE_BOOK, encoding='utf-8')
        code = redblue.main(['run', str(self.td / 'r.md'), str(self.td / 'b.md'), '--backend', 'no-such-backend', '--cwd', str(self.td), '--out', str(self.td / 'out'), '--ledger', str(self.td / 'ledger.ndjson')])
        self.assertNotEqual(code, 0)

    def test_diff_table_counts_exact(self):
        """红 3 击蓝 2 击、1 击同题不同判 → 红独有 2／蓝独有 1／同题分歧 1。"""
        tables = redblue.diff_tables(RED_BOOK, BLUE_BOOK, self.policy)
        counts = redblue.counts_of(tables)
        self.assertEqual(counts['red_only'], 2)
        self.assertEqual(counts['blue_only'], 1)
        self.assertEqual(counts['same_divergent'], 1)
        self.assertEqual(counts['same_agree'], 0)
        div_ids = [row['id'] for row in tables['same_divergent']]
        self.assertEqual(len(div_ids), 1)
        self.assertEqual(div_ids[0], redblue.normalize_id('1', self.policy))
        self.assertEqual([row['id'] for row in tables['red_only']], [redblue.normalize_id('2', self.policy), redblue.normalize_id('3', self.policy)])

    def test_replay_byte_identical(self):
        """差异表是两稿的纯函数：同两稿重跑逐字节同。"""
        first = redblue.render_diff_table(redblue.diff_tables(RED_BOOK, BLUE_BOOK, self.policy), self.policy)
        second = redblue.render_diff_table(redblue.diff_tables(RED_BOOK, BLUE_BOOK, self.policy), self.policy)
        self.assertEqual(first, second)
        p1, p2 = (self.td / 'd1.md', self.td / 'd2.md')
        p1.write_text(first, encoding='utf-8')
        p2.write_text(second, encoding='utf-8')
        self.assertEqual(p1.read_bytes(), p2.read_bytes())
        self.assertNotIn('task', first.lower().split('\n')[0])

    def test_independence_two_isolated_calls(self):
        """两席各自独立调用：红席只收到红书，蓝席只收到蓝书，谁都见不到对方。"""
        (self.td / 'r.md').write_text(RED_BOOK, encoding='utf-8')
        (self.td / 'b.md').write_text(BLUE_BOOK, encoding='utf-8')
        calls: list[list[str]] = []
        runner = _runner_for('1. 红方结论\n', '1. 蓝方结论\n', calls)
        result = redblue.run(self.td / 'r.md', self.td / 'b.md', backend=self.policy['backend']['default'], cwd=str(self.td), out_dir=str(self.td / 'out'), policy=self.policy, runner=runner, prober=_ok_prober, ledger_path=self.td / 'ledger.ndjson', recording_dir=self.rec)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(calls), 2, '两席必须各起一次独立调用（不共享会话）')
        red_prompt = calls[0][-1]
        blue_prompt = calls[1][-1]
        self.assertIn('红队攻击书', red_prompt)
        self.assertNotIn('蓝队防守书', red_prompt)
        self.assertIn('蓝队防守书', blue_prompt)
        self.assertNotIn('红队攻击书', blue_prompt)
        self.assertNotEqual(red_prompt, blue_prompt, '两席的书不许是同一份')

    def test_independence_static_no_cross_injection(self):
        """静态注入检测：喂书路径（会话面）任何一处都不得同时流经红书与蓝书。

        机械口径（ast 解析，不用正则猜）：
          ① 形参里同时出现两本书的函数**有且只有** diff_tables——那是两稿都落盘之后的
             对表步，按裁定本就许它看两稿（工具绝不把一稿带进另一会话，不等于不许对表）；
          ② 编排函数里两次起席的调用各只带一本书，且都在对表之前。
        """
        src = _wake.path('file_py_redblue_py').read_text(encoding='utf-8')
        tree = ast.parse(src)
        both_books = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names = [a.arg for a in node.args.args]
                if 'red_text' in names and 'blue_text' in names:
                    both_books.append(node.name)
        self.assertEqual(both_books, ['diff_tables'], f'除对表步外还有别处同时拿着两本书：{both_books}')
        lines = src.splitlines()
        red_call = next((i for i, ln in enumerate(lines) if "run_seat('red'" in ln))
        blue_call = next((i for i, ln in enumerate(lines) if "run_seat('blue'" in ln))
        diff_call = next((i for i, ln in enumerate(lines) if 'diff_tables(' in ln and 'def ' not in ln))
        self.assertLess(red_call, blue_call, '红席必须先于蓝席起（互不可见，顺序固定）')
        self.assertLess(blue_call, diff_call, '对表必须在两席都交稿之后')
        self.assertIn('red_text', lines[red_call])
        self.assertNotIn('blue_text', lines[red_call])
        self.assertIn('blue_text', lines[blue_call])
        self.assertNotIn('red_text', lines[blue_call])

    def test_cross_referenced_book_rejected(self):
        """任务书零交叉引用：红书里写蓝书（蓝席亦然）即拒——fail-closed。"""
        bad_red = RED_BOOK + '\n附：蓝书在 core/law/redblue-tool.toml。\n'
        (self.td / 'r.md').write_text(bad_red, encoding='utf-8')
        (self.td / 'b.md').write_text(BLUE_BOOK, encoding='utf-8')
        with self.assertRaises(redblue.RedblueError):
            redblue.run(self.td / 'r.md', self.td / 'b.md', backend=self.policy['backend']['default'], cwd=str(self.td), out_dir=str(self.td / 'out'), policy=self.policy, runner=_runner_for('x', 'y'), prober=_ok_prober, ledger_path=self.td / 'ledger.ndjson', recording_dir=self.rec)
        (self.td / 'r.md').write_text(RED_BOOK, encoding='utf-8')
        (self.td / 'b.md').write_text(BLUE_BOOK + '\n附：红书见上。\n', encoding='utf-8')
        with self.assertRaises(redblue.RedblueError):
            redblue.run(self.td / 'r.md', self.td / 'b.md', backend=self.policy['backend']['default'], cwd=str(self.td), out_dir=str(self.td / 'out'), policy=self.policy, runner=_runner_for('x', 'y'), prober=_ok_prober, ledger_path=self.td / 'ledger.ndjson', recording_dir=self.rec)

    def _valid_row(self):
        fields = self.policy['ledger']['fields']
        body = {f: '' for f in fields if f not in ('prev', 'hash')}
        body.update({'task': 't-1', 'status': 'ok', 'backend': 'mcode-exec', 'model': 'stub', 'red_hash': 'a' * 16, 'blue_hash': 'b' * 16, 'red_only': 1, 'blue_only': 0, 'same_divergent': 0, 'same_agree': 0, 'elapsed_ms': 12, 'absent_reason': '', 'peer_book_visible': 'no'})
        return body

    def test_neg_ledger_row_out_of_closed_set_rejected(self):
        """台账字段闭集：多键少键即拒（越型不落盘）。"""
        led = self.td / 'ledger.ndjson'
        extra = self._valid_row()
        extra['rogue_field'] = 'x'
        with self.assertRaises(redblue.RedblueError):
            redblue.append_ledger_row(extra, led, self.policy)
        missing = self._valid_row()
        missing.pop('model')
        with self.assertRaises(redblue.RedblueError):
            redblue.append_ledger_row(missing, led, self.policy)
        self.assertFalse(led.exists(), '越型行不许落盘')
        row = redblue.append_ledger_row(self._valid_row(), led, self.policy)
        self.assertIn('prev', row)
        self.assertIn('hash', row)
        self.assertEqual(len(led.read_text(encoding='utf-8').strip().splitlines()), 1)

    def test_ledger_append_only_chain_detects_tamper(self):
        """只追加：改中间一行即链断（哈希链自洽性）。"""
        led = self.td / 'ledger.ndjson'
        redblue.append_ledger_row(self._valid_row(), led, self.policy)
        second = self._valid_row()
        second['task'] = 't-2'
        redblue.append_ledger_row(second, led, self.policy)
        self.assertEqual(redblue.check_ledger(led, self.policy), [])
        lines = led.read_text(encoding='utf-8').splitlines()
        row = json.loads(lines[0])
        row['task'] = 'tampered'
        lines[0] = json.dumps(row, ensure_ascii=False, sort_keys=True)
        led.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.assertNotEqual(redblue.check_ledger(led, self.policy), [])

    def test_backend_absent_records_absence_row(self):
        """探活失败 → 如实记缺席行：status=absent、缺席理由在闭集内、计数全零、不落空稿。"""
        (self.td / 'r.md').write_text(RED_BOOK, encoding='utf-8')
        (self.td / 'b.md').write_text(BLUE_BOOK, encoding='utf-8')
        led = self.td / 'ledger.ndjson'
        out = self.td / 'out'

        def dead_probe(argv):
            return (1, '', 'zcode: command not found')
        result = redblue.run(self.td / 'r.md', self.td / 'b.md', backend=self.policy['backend']['default'], cwd=str(self.td), out_dir=str(out), policy=self.policy, runner=_runner_for('x', 'y'), prober=dead_probe, ledger_path=led, recording_dir=self.rec)
        self.assertEqual(result['status'], 'absent')
        self.assertIn(result['absent_reason'], self.policy['absence']['reasons'])
        self.assertEqual(result['absent_reason'], '后端不在场')
        rows = [json.loads(ln) for ln in led.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'absent')
        self.assertEqual(rows[0]['absent_reason'], '后端不在场')
        for key in ('red_only', 'blue_only', 'same_divergent', 'same_agree'):
            self.assertEqual(rows[0][key], 0)
        self.assertEqual(rows[0]['red_hash'], '')
        self.assertEqual(rows[0]['blue_hash'], '')
        self.assertFalse((out / 'red.md').exists())
        self.assertFalse((out / 'blue.md').exists())

    def test_credential_failure_recorded_as_absence(self):
        """会话调用撞凭证墙 → 缺席理由判「凭证不可用」（机械甄别，不冒充成功）。"""
        (self.td / 'r.md').write_text(RED_BOOK, encoding='utf-8')
        (self.td / 'b.md').write_text(BLUE_BOOK, encoding='utf-8')
        led = self.td / 'ledger.ndjson'

        def bad_runner(argv, cwd, timeout):
            return (1, '', 'HTTP 401 Unauthorized: invalid api key')
        result = redblue.run(self.td / 'r.md', self.td / 'b.md', backend=self.policy['backend']['default'], cwd=str(self.td), out_dir=str(self.td / 'out'), policy=self.policy, runner=bad_runner, prober=_ok_prober, ledger_path=led, recording_dir=self.rec)
        self.assertEqual(result['status'], 'absent')
        self.assertEqual(result['absent_reason'], '凭证不可用')
        rows = [json.loads(ln) for ln in led.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(rows[0]['status'], 'absent')
        self.assertEqual(rows[0]['absent_reason'], '凭证不可用')

    def test_bold_heading_form_is_extracted(self):
        """回归（冒烟实测反哺）：模型常写 **R-01** · 结论——加粗形须抽得出，否则数字说谎。"""
        bold = '核对了任务书，逐条给出结论：\n\n**R-01** · 若收工闸只认「跑过一条」，带着已挂子项的单子照样拿绿灯。\n\n**R-02** · 若账本链并发算错 prev，整本会话被判不可读。\n'
        items = redblue.extract_items(bold, self.policy)
        self.assertEqual([it['id'] for it in items], ['R-1', 'R-2'])
        self.assertIn('收工闸', items[0]['text'])
        self.assertNotIn('**', items[0]['id'])

    def test_peer_book_visibility_recorded(self):
        """共享 cwd 时对方任务书在盘上可读——这一条须落台账，不记＝账本虚报独立。"""
        self.assertEqual(redblue.peer_book_visible(self.td / 'r.md', self.td / 'b.md', str(self.td)), 'yes')
        self.assertEqual(redblue.peer_book_visible(self.td / 'r.md', self.td / 'b.md', str(self.td / 'elsewhere')), 'no')

    def test_pos_run_writes_three_artifacts_and_ledger_row(self):
        """正例：跑通一单 → 产物三件落盘＋台账一行＋stats 读数现算。"""
        (self.td / 'r.md').write_text(RED_BOOK, encoding='utf-8')
        (self.td / 'b.md').write_text(BLUE_BOOK, encoding='utf-8')
        led = self.td / 'ledger.ndjson'
        out = self.td / 'out'
        runner = _runner_for('1. 机制一复述\n2. 机制二复述\n3. 机制三复述\n', '1. 防守论断一复述\n4. 防守论断四复述\n')
        result = redblue.run(self.td / 'r.md', self.td / 'b.md', backend=self.policy['backend']['default'], cwd=str(self.td), out_dir=str(out), policy=self.policy, runner=runner, prober=_ok_prober, ledger_path=led, recording_dir=self.rec)
        self.assertEqual(result['status'], 'ok')
        for name in ('red.md', 'blue.md', 'diff.md'):
            self.assertTrue((out / name).is_file(), f'产物缺件：{name}')
        self.assertEqual(result['counts']['red_only'], 2)
        self.assertEqual(result['counts']['blue_only'], 1)
        self.assertEqual(result['counts']['same_divergent'], 1)
        recs = sorted(self.rec.glob('*.json')) if self.rec.is_dir() else []
        self.assertEqual(len(recs), 2, f'录音缺件：应有红蓝两份，实得 {recs}')
        for rec_path in recs:
            rec = json.loads(rec_path.read_text(encoding='utf-8'))
            self.assertIn(rec['seat'], ('red', 'blue'))
            self.assertTrue(rec['output_hash'].startswith('sha256:'))
            self.assertTrue(rec['stdout'])
        rows = [json.loads(ln) for ln in led.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'ok')
        self.assertEqual(rows[0]['absent_reason'], '')
        self.assertEqual(rows[0]['red_only'], 2)
        self.assertEqual(rows[0]['blue_only'], 1)
        self.assertEqual(rows[0]['same_divergent'], 1)
        self.assertTrue(rows[0]['red_hash'])
        self.assertTrue(rows[0]['blue_hash'])
        self.assertEqual(rows[0]['peer_book_visible'], 'yes')
        st = redblue.stats(led, self.policy)
        self.assertEqual(st['tasks'], 1)
        self.assertEqual(st['by_status']['ok'], 1)
        self.assertEqual(st['diff_distribution']['red_only'], 2)
        per = st['per_task'][0]
        self.assertEqual(per['red_items'], 3)
        self.assertEqual(per['blue_items'], 2)

    def test_neg_ledger_row_absent_reason_out_of_closed_set(self):
        """缺席理由越闭集即拒（不许自造缺席词）。"""
        led = self.td / 'ledger.ndjson'
        row = self._valid_row()
        row['status'] = 'absent'
        row['absent_reason'] = '机器人不高兴'
        with self.assertRaises(redblue.RedblueError):
            redblue.append_ledger_row(row, led, self.policy)
class BuildArgvShapeTest(unittest.TestCase):
    """argv 构造形态（W71 批）：模型开关须插在「末位提示词参数」之前，不得落到 -p 之后。

    doubao 形（args 末项恰为 `-p`）要求提示词紧跟 `-p`：`--model X` 必须插在 `-p` 之前。
    只按 args 末项形态判断，不按后端名硬编码。
    """

    CWD = '/tmp/w71-cwd'
    MODEL = 'stub-model-x'
    PROMPT = '任务书全文作末位定位参数\n'

    def setUp(self):
        self.policy = redblue.load_policy()

    def _argv(self, spec: dict, *, model: str=None, prompt: str=None) -> list[str]:
        return redblue.build_argv(spec, cwd=self.CWD, model=self.MODEL if model is None else model, timeout=600, prompt=self.PROMPT if prompt is None else prompt, policy=self.policy)

    def _spec_mcode(self) -> dict:
        return {'cmd': 'mcode', 'args': ['exec', '--cwd', '{cwd}', '--permission', '{permission}', '--timeout', '{timeout}'], 'model_flag': '--model'}

    def _spec_opencode(self) -> dict:
        return {'cmd': 'opencode', 'args': ['run', '--format', 'json', '--auto'], 'model_flag': '--model'}

    def _spec_doubao(self) -> dict:
        return {'cmd': 'doubao', 'args': ['-C', '{cwd}', '--permission-mode', 'always_allow', '--output-format', 'stream-json', '-p'], 'model_flag': '--model'}

    def test_mcode_shape_model_before_prompt(self):
        """mcode 形（末项非 -p）：模型开关在 args 之后、prompt 之前——旧行为不回归。"""
        expected = ['mcode', 'exec', '--cwd', self.CWD, '--permission', str(self.policy['backend']['permission']), '--timeout', '600s', '--model', self.MODEL, self.PROMPT]
        self.assertEqual(self._argv(self._spec_mcode()), expected)

    def test_opencode_shape_model_before_prompt(self):
        """opencode 形（末项非 -p）：同上，模型在 prompt 之前。"""
        expected = ['opencode', 'run', '--format', 'json', '--auto', '--model', self.MODEL, self.PROMPT]
        self.assertEqual(self._argv(self._spec_opencode()), expected)

    def test_doubao_shape_model_inserted_before_p(self):
        """doubao 形（末项 -p）：模型开关插在 -p 之前，prompt 仍紧跟 -p 且为末位。"""
        expected = ['doubao', '-C', self.CWD, '--permission-mode', 'always_allow', '--output-format', 'stream-json', '--model', self.MODEL, '-p', self.PROMPT]
        argv = self._argv(self._spec_doubao())
        self.assertEqual(argv, expected)
        self.assertEqual(argv[-2], '-p', '提示词必须紧跟 -p 之后')
        self.assertEqual(argv[-1], self.PROMPT)

    def test_neg_empty_model_inserts_nothing_doubao(self):
        """model 为空：doubao 形 argv 与旧形逐字节同——不得出现 --model。"""
        argv = self._argv(self._spec_doubao(), model='')
        self.assertNotIn('--model', argv)
        self.assertNotIn(self.MODEL, argv)
        self.assertEqual(argv, ['doubao', '-C', self.CWD, '--permission-mode', 'always_allow', '--output-format', 'stream-json', '-p', self.PROMPT])
        self.assertEqual(argv[-1], self.PROMPT)

    def test_neg_empty_model_inserts_nothing_opencode(self):
        """model 为空：非 -p 形同样不插模型参数，prompt 仍末位。"""
        argv = self._argv(self._spec_opencode(), model='')
        self.assertEqual(argv, ['opencode', 'run', '--format', 'json', '--auto', self.PROMPT])
        self.assertNotIn('--model', argv)
        self.assertEqual(argv[-1], self.PROMPT)

    def test_neg_empty_flag_inserts_no_model_name(self):
        """model_flag 为空：即便给了模型 id 也不插任何模型参数（argv 里不得出现模型名）。"""
        for spec in (self._spec_doubao(), self._spec_opencode(), self._spec_mcode()):
            bare = dict(spec)
            bare['model_flag'] = ''
            argv = self._argv(bare)
            self.assertNotIn(self.MODEL, argv, f'{spec["cmd"]}：空 model_flag 却带进了模型名')
            self.assertNotIn('--model', argv)
            self.assertEqual(argv[-1], self.PROMPT, f'{spec["cmd"]}：prompt 须仍是末位')

    def test_run_level_doubao_shape_uses_new_order(self):
        """run 层：席位调用真的用到新顺序（假 runner 捕获 argv，不联网不调真模型）。"""
        policy = copy.deepcopy(self.policy)
        policy['backend']['spec']['mcode-exec'] = self._spec_doubao()
        red = Path(tempfile.mkdtemp(prefix='sih-w71-')) / 'r.md'
        blue = red.with_name('b.md')
        red.write_text(RED_BOOK, encoding='utf-8')
        blue.write_text(BLUE_BOOK, encoding='utf-8')
        calls: list[list[str]] = []
        runner = _runner_for('1. 机制一复述\n2. 机制二复述\n3. 机制三复述\n', '1. 防守论断一复述\n4. 防守论断四复述\n', calls)
        tmp = tempfile.TemporaryDirectory(prefix='sih-w71-run-')
        self.addCleanup(tmp.cleanup)
        result = redblue.run(red, blue, backend='mcode-exec', cwd=str(Path(tmp.name)), model=self.MODEL, out_dir=Path(tmp.name) / 'out', policy=policy, runner=runner, prober=_ok_prober, ledger_path=Path(tmp.name) / 'ledger.ndjson', recording_dir=Path(tmp.name) / 'rec')
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(calls), 2)
        for i, argv in enumerate(calls):
            self.assertEqual(argv[-2], '-p', f'席位调用未按新顺序：{argv}')
            self.assertEqual(argv[-3], self.MODEL, f'模型 id 须紧在 -p 之前：{argv}')
            self.assertEqual(argv[-4], '--model')
            book = '红队攻击书' if i == 0 else '蓝队防守书'
            self.assertIn(book, argv[-1], '末位须仍是本席任务书全文')

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
