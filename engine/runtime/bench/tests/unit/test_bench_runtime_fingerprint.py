"""成绩行运行时指纹两列（model_runtime／model_weights_sha256）——考题先写后码。

**病灶（warmup20 两处账面缺陷，发车后复核实锤）**：
  * 5 行 `engine_deploy=null`——补跑驱动漏注 env（缺值没被机械兜住）；
  * `model_root_fingerprint=null`——权重根没挂进成绩面（想追溯「哪份权重」
    追不到）。成绩数据集答不出「哪个运行时＋哪份权重产生的这个数」＝不可追溯。

**裁定（2026-12-11 运行时指纹批）**：成绩账字段闭集末尾追加两列——
`model_runtime`（env `SIH_MODEL_RUNTIME` 现读，人工钉死走
`SIH_MODEL_RUNTIME_OVERRIDE`，优先于派生值）与 `model_weights_sha256`
（env `SIH_MODEL_WEIGHTS_SHA256` 现读）。两 env 都由跑批驱动注入（值由
siinfer 侧 runtime_fingerprint.sh 派生后 export）。**缺值＝null 桶，不编造**
（不许拿席卡缺省值或上批值冒充）；旧行不改史（缺列＝null 读侧兼容照旧）。
同一份权重、不同运行时属于**不同模型身份**——时间线分组按 model_runtime
切片，成绩不得并成一格比。

考题：
  ① 两 env 设了值 → 成绩行两列齐全且值逐字节一致（落账后读回也对）；
  ② env 未设 → 两列为 null（缺值桶，不是编造值）；空串＝未设（同一口径）；
  ③ 册子 [run].scorecard_fields 闭集含这两列、且在**末尾追加**（既有 29 列
     一字不动，29＋2＝31——防以后有人改列名／动顺序把数据面打歪）；
     兜底闭集与册子一致；
  ④ 人工钉死优先：SIH_MODEL_RUNTIME_OVERRIDE ＞ SIH_MODEL_RUNTIME；
     只钉 runtime 不牵连 weights（两列各读各的 env，不交叉冒充）；
  ⑤ 时间线切片：同 engine_version×日期、两个 model_runtime → 分两组各带
     各自指纹（旧行缺列＝null 桶，分组形状与改前一致——向后兼容）；
  ⑥ `sih bench scorecard --timeline`：JSON 末行 question_results／groups
     追加式带出 model_runtime；投影只读（成绩账字节不变）；
  ⑦ 端到端（scripted 夹具真跑一局）：env 设值 → 成绩行两列落真值；
     env 未设 → 成绩行两列 null（不冒充）；
  ⑧ 补活（同批追加式，只新增键不改既有键）：scorecard／report 两处各带
     `missing_model_runtime_rows` 计数（本批 model_runtime 为 null 的行数）——
     有 null 行时计数>0、无 null 行时为 0、旧行缺列同桶。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
import _bench_real as BR
from bench import bank as bankmod
from bench import cli as climod
from bench import runner as runnermod
from bench import supplychain as supplymod
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
RUNTIME_FP = 'llamacpp-1.1.1-dev+13146+ple-gpu+c1048576+np4+q8_0'
WEIGHTS_SHA = '064e8f1ca0dd253ca8e6ee0120824aec43c005163654e69f7f770bf640197dea'
OTHER_FP = 'llamacpp-1.1.1-dev+13145+ple-cpu+c1048576+np4+q8_0'
#: 既有 29 列（运行时指纹批之前的闭集；本批追加两列后册面 29＋2＝31）——钉子：一字不动、顺序不动，新列只许末尾追加。
LEGACY_FIELDS = ('question', 'round', 'tokens', 'tokens_in', 'tokens_out', 'verdict', 'source', 'wall_seconds', 'session_id', 'diff', 'reason', 'abort_kind', 'image_digest', 'bank_sha256', 'gold_e2e', 'ts', 'engine_version', 'engine_deploy', 'provider', 'model', 'ts_start', 'ts_end', 'lineage', 'attempt', 'diff_bytes', 'coverage_class', 'failure_class', 'judged_nodes', 'network_route')
RUNTIME_ENVS = ('SIH_MODEL_RUNTIME', 'SIH_MODEL_RUNTIME_OVERRIDE', 'SIH_MODEL_WEIGHTS_SHA256')


def _scrub_envs():
    """三个指纹 env 全清（考题自带干净起点；旧值收尾照还）。"""
    saved = {name: os.environ.get(name) for name in RUNTIME_ENVS}

    def _restore():
        for name, old in saved.items():
            if old is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = old
    return _restore

class IsolatedRootBase(unittest.TestCase):
    """共同基座：隔离 bench root（成绩账落这儿）＋三个指纹 env 清场。"""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix='bench-fp-'))
        self.root = self.tmp / 'bench'
        self.root.mkdir(parents=True, exist_ok=True)
        self._old_root = os.environ.get(runnermod.ROOT_ENV)
        os.environ[runnermod.ROOT_ENV] = str(self.root)
        self.addCleanup(self._restore)
        self.addCleanup(_scrub_envs())

    def _restore(self) -> None:
        if self._old_root is None:
            os.environ.pop(runnermod.ROOT_ENV, None)
        else:
            os.environ[runnermod.ROOT_ENV] = self._old_root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _names(self) -> tuple[str, ...]:
        return runnermod.scorecard_fields(bankmod.load_bank())

    def _row(self, **over) -> dict:
        """一条成绩行的完整内容（字段闭集现读，缺值 null——与生产同形）。"""
        names = self._names()
        row = {k: None for k in names}
        row.update({'question': 'probe/mini', 'round': 1, 'tokens': 10, 'tokens_in': 4, 'tokens_out': 6, 'verdict': 'fail', 'source': 'self:probe', 'wall_seconds': 1.5, 'session_id': 's1', 'diff': '', 'reason': 'r', 'abort_kind': None, 'ts': '2026-12-11T10:00:00+0800'})
        row.update(over)
        return {k: row.get(k) for k in names}

    def _write_raw(self, row: dict) -> str:
        """原样写一行（**不补键**——模拟真旧行缺新列的形态）。"""
        path = runnermod.scorecard_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + '\n')
        return runnermod.score_ref_of(row)

class RuntimeFingerprintUnit(unittest.TestCase):
    """①②④：env 读法与缺值桶（读数面，不落账）。"""

    def setUp(self):
        self.addCleanup(_scrub_envs())

    def _score_row(self):
        bank = bankmod.load_bank()
        return runnermod._score_row(qid='probe/mini', question=bank.question('self/slugify'), rounds=1, tokens_in=1, tokens_out=0, verdict='pass', sid='a', diff='', reason='r', abort_kind=None, wall=1.0)

    def test_01_envs_set_land_in_score_row(self):
        """① 两 env 设了值 → 成绩行两列齐全且值逐字节一致。"""
        os.environ['SIH_MODEL_RUNTIME'] = RUNTIME_FP
        os.environ['SIH_MODEL_WEIGHTS_SHA256'] = WEIGHTS_SHA
        row = self._score_row()
        self.assertEqual(row['model_runtime'], RUNTIME_FP, row)
        self.assertEqual(row['model_weights_sha256'], WEIGHTS_SHA, row)

    def test_02_envs_unset_fields_are_null(self):
        """② env 未设 → 两列为 null（缺值桶，不是编造值）。"""
        row = self._score_row()
        self.assertIsNone(row['model_runtime'], row)
        self.assertIsNone(row['model_weights_sha256'], row)

    def test_03_empty_env_equals_unset(self):
        """②b 空串＝未设（同一口径——engine_deploy 同款）。"""
        os.environ['SIH_MODEL_RUNTIME'] = ''
        os.environ['SIH_MODEL_WEIGHTS_SHA256'] = ''
        row = self._score_row()
        self.assertIsNone(row['model_runtime'], row)
        self.assertIsNone(row['model_weights_sha256'], row)

    def test_04_override_pins_runtime_over_derived(self):
        """④ 人工钉死优先：OVERRIDE ＞ 派生 env；weights 各读各的不受牵连。"""
        os.environ['SIH_MODEL_RUNTIME'] = RUNTIME_FP
        os.environ['SIH_MODEL_RUNTIME_OVERRIDE'] = 'llamacpp-manual-pin'
        self.assertEqual(runnermod.model_runtime(), 'llamacpp-manual-pin')
        os.environ['SIH_MODEL_WEIGHTS_SHA256'] = WEIGHTS_SHA
        self.assertEqual(runnermod.model_weights_sha256(), WEIGHTS_SHA)
        os.environ.pop('SIH_MODEL_RUNTIME_OVERRIDE')
        self.assertEqual(runnermod.model_runtime(), RUNTIME_FP)

    def test_05_no_cross_fabrication_between_columns(self):
        """④b 只设 runtime 不设 weights → weights 保持 null（不交叉冒充）。"""
        os.environ['SIH_MODEL_RUNTIME'] = RUNTIME_FP
        row = self._score_row()
        self.assertEqual(row['model_runtime'], RUNTIME_FP, row)
        self.assertIsNone(row['model_weights_sha256'], row)

class ClosurePinTest(IsolatedRootBase):
    """③：册子闭集与兜底闭集的钉子（防改列名把数据面打歪）。"""

    def test_10_bank_closure_contains_both_columns(self):
        """③a 册子 [run].scorecard_fields 含 model_runtime／model_weights_sha256。"""
        fields = self._names()
        self.assertIn('model_runtime', fields, fields)
        self.assertIn('model_weights_sha256', fields, fields)

    def test_11_fallback_closure_matches_bank(self):
        """③b 兜底闭集与册子一致（两份闭集不许漂）。"""
        self.assertEqual(runnermod.SCORECARD_FIELDS, self._names())

    def test_12_new_columns_appended_after_intact_legacy(self):
        """③c 既有 29 列一字不动、顺序不动；两新列只在末尾追加（29＋2＝31）。"""
        fields = tuple(self._names())
        self.assertEqual(fields[:len(LEGACY_FIELDS)], LEGACY_FIELDS, fields)
        self.assertEqual(fields[len(LEGACY_FIELDS):], ('model_runtime', 'model_weights_sha256'), fields)

class LedgerAppendTest(IsolatedRootBase):
    """①②（落账面）：append_score 后读回，值在／null 如实。"""

    def _append_and_read(self) -> list[dict]:
        bank = bankmod.load_bank()
        row = runnermod._score_row(qid='probe/mini', question=bank.question('self/slugify'), rounds=1, tokens_in=1, tokens_out=0, verdict='pass', sid='a', diff='', reason='r', abort_kind=None, wall=1.0)
        runnermod.append_score(self.root, row, fields=self._names())
        return bankmod.load_rows(bank, runnermod.scorecard_path(self.root))

    def test_20_envs_set_values_survive_the_ledger(self):
        """①b 两 env 设了值 → 落账后读回两列值一致。"""
        os.environ['SIH_MODEL_RUNTIME'] = RUNTIME_FP
        os.environ['SIH_MODEL_WEIGHTS_SHA256'] = WEIGHTS_SHA
        rows = self._append_and_read()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0].get('model_runtime'), RUNTIME_FP, rows)
        self.assertEqual(rows[0].get('model_weights_sha256'), WEIGHTS_SHA, rows)

    def test_21_envs_unset_ledger_carries_null(self):
        """②c env 未设 → 账面两列 null（如实缺，不编造）。"""
        rows = self._append_and_read()
        self.assertEqual(len(rows), 1, rows)
        self.assertIsNone(rows[0].get('model_runtime'), rows)
        self.assertIsNone(rows[0].get('model_weights_sha256'), rows)

class TimelineSlicingTest(IsolatedRootBase):
    """⑤：时间线按运行时切片；旧行缺列＝null 桶（向后兼容）。"""

    def test_23_groups_split_by_model_runtime(self):
        """⑤a 同 engine_version×日期、两个 model_runtime → 两组各带各的指纹；
        原始尝试数照常归组（raw_by_key 同键）。"""
        self._write_raw(self._row(question='probe/mini', verdict='pass', session_id='a', engine_version='aaaa', model_runtime=RUNTIME_FP, model_weights_sha256=WEIGHTS_SHA, ts='2026-12-11T10:00:00+0800'))
        self._write_raw(self._row(question='probe/other', verdict='fail', session_id='b', engine_version='aaaa', model_runtime=OTHER_FP, model_weights_sha256=WEIGHTS_SHA, ts='2026-12-11T11:00:00+0800'))
        results = {r['question']: r for r in runnermod.question_results(self.root)}
        self.assertEqual(results['probe/mini']['model_runtime'], RUNTIME_FP, results)
        self.assertEqual(results['probe/other']['model_runtime'], OTHER_FP, results)
        timeline = runnermod.score_timeline(self.root)
        groups = timeline['groups']
        self.assertEqual(len(groups), 2, groups)
        by_runtime = {g['model_runtime']: g for g in groups}
        self.assertEqual(by_runtime[RUNTIME_FP]['questions'], 1, groups)
        self.assertEqual(by_runtime[RUNTIME_FP]['passed'], 1, groups)
        self.assertEqual(by_runtime[OTHER_FP]['failed'], 1, groups)
        self.assertEqual(by_runtime[RUNTIME_FP]['attempts'], 1, groups)
        self.assertEqual(by_runtime[OTHER_FP]['attempts'], 1, groups)

    def test_22_old_rows_without_key_read_null_bucket(self):
        """⑤b 旧行缺新列（整键不在）→ 读侧 null 不炸；纯旧数据单组 null 桶
        （分组形状与改前一致——向后兼容）。"""
        raw = {'question': 'probe/mini', 'round': 1, 'tokens': 5, 'tokens_in': 2, 'tokens_out': 3, 'verdict': 'fail', 'source': 'self:probe', 'wall_seconds': 2.0, 'session_id': 'old1', 'diff': '', 'reason': 'old', 'abort_kind': None, 'ts': '2026-12-01T08:00:00+0800'}
        self._write_raw(raw)
        results = runnermod.question_results(self.root)
        self.assertEqual(len(results), 1, results)
        self.assertIsNone(results[0]['model_runtime'], results)
        timeline = runnermod.score_timeline(self.root)
        self.assertEqual(len(timeline['groups']), 1, timeline)
        self.assertIsNone(timeline['groups'][0]['model_runtime'], timeline)
        self.assertEqual(timeline['groups'][0]['attempts'], 1, timeline)

class ScorecardTimelineCliTest(IsolatedRootBase):
    """⑥：`sih bench scorecard --timeline`——追加式带出，只读不改账。"""

    def test_24_cli_timeline_json_carries_model_runtime(self):
        self._write_raw(self._row(question='probe/mini', verdict='pass', session_id='a', engine_version='aaaa', model_runtime=RUNTIME_FP, ts='2026-12-11T10:00:00+0800'))
        ledger_before = runnermod.scorecard_path(self.root).read_bytes()
        lines: list[str] = []
        rc = climod.main(['scorecard', '--timeline', '--root', str(self.root)], out=lines.append)
        self.assertEqual(rc, 0, lines)
        self.assertEqual(runnermod.scorecard_path(self.root).read_bytes(), ledger_before)
        last = json.loads(lines[-1])
        self.assertEqual(last['tool'], 'bench', last)
        detail = last['detail']
        official = [r for r in detail['question_results'] if r['question'] == 'probe/mini'][0]
        self.assertEqual(official['model_runtime'], RUNTIME_FP, official)
        group = detail['groups'][0]
        self.assertEqual(group['model_runtime'], RUNTIME_FP, group)
        self.assertEqual(group['engine_version'], 'aaaa', group)
        self.assertEqual(group['date'], '2026-12-11', group)

class MissingRuntimeCounterTest(IsolatedRootBase):
    """⑧ 补活（2026-12-11）：本批 model_runtime 为 null 的行数——scorecard／report
    两处读数各带同一计数。钉子：有 null 行时计数>0（且逐行点对）；无 null 行时
    为 0；旧行缺列同桶；只新增键、既有键不被动。"""

    def _result(self):
        return runnermod.replay_score(self.root)

    def test_50_counter_positive_when_null_rows_present(self):
        """⑧a 有 null 行 → 计数>0 且逐行点对（两行里只一行缺指纹）。"""
        self._write_raw(self._row(question='probe/mini', verdict='pass', session_id='a', model_runtime=None, model_weights_sha256=None))
        self._write_raw(self._row(question='probe/other', verdict='fail', session_id='b', model_runtime=RUNTIME_FP, model_weights_sha256=WEIGHTS_SHA))
        result = self._result()
        self.assertGreater(result['missing_model_runtime_rows'], 0, result)
        self.assertEqual(result['missing_model_runtime_rows'], 1, result)

    def test_51_counter_zero_when_all_rows_carry_runtime(self):
        """⑧b 无 null 行 → 计数为 0。"""
        self._write_raw(self._row(question='probe/mini', verdict='pass', session_id='a', model_runtime=RUNTIME_FP, model_weights_sha256=WEIGHTS_SHA))
        result = self._result()
        self.assertEqual(result['missing_model_runtime_rows'], 0, result)

    def test_52_old_rows_without_key_count_as_missing(self):
        """⑧c 旧行缺列（整键不在）→ 同 null 桶，计数照点。"""
        raw = {'question': 'probe/mini', 'round': 1, 'tokens': 5, 'tokens_in': 2, 'tokens_out': 3, 'verdict': 'fail', 'source': 'self:probe', 'wall_seconds': 2.0, 'session_id': 'old1', 'diff': '', 'reason': 'old', 'abort_kind': None, 'ts': '2026-12-01T08:00:00+0800'}
        self._write_raw(raw)
        result = self._result()
        self.assertEqual(result['missing_model_runtime_rows'], 1, result)

    def test_53_cli_scorecard_detail_carries_counter_and_keeps_existing_keys(self):
        """⑧d `sih bench scorecard` JSON detail 追加式带计数；既有键一字不缺。"""
        self._write_raw(self._row(question='probe/mini', verdict='pass', session_id='a', model_runtime=None, model_weights_sha256=None, bank_sha256=supplymod.bank_sha256(bankmod.load_bank())))
        lines: list[str] = []
        rc = climod.main(['scorecard', '--root', str(self.root)], out=lines.append)
        self.assertEqual(rc, 0, lines)
        last = json.loads(lines[-1])
        detail = last['detail']
        self.assertEqual(detail['missing_model_runtime_rows'], 1, detail)
        for key in ('total', 'passed', 'failed', 'score', 'rows', 'gold_e2e', 'closeout'):
            self.assertIn(key, detail, detail)
        self.assertIn('supply', detail, detail)

    def test_54_report_scorecard_section_carries_counter(self):
        """⑧e `sih bench report` 成绩账段带同一计数；闸账段不带（只新增不越位）。"""
        from bench import report as reportmod
        self._write_raw(self._row(question='probe/mini', verdict='pass', session_id='a', model_runtime=None, model_weights_sha256=None))
        self._write_raw(self._row(question='probe/other', verdict='fail', session_id='b', model_runtime=RUNTIME_FP, model_weights_sha256=WEIGHTS_SHA))
        rep = reportmod.build_report(self.root)
        self.assertEqual(rep['ledgers']['scorecard']['missing_model_runtime_rows'], 1, rep['ledgers']['scorecard'])
        self.assertNotIn('missing_model_runtime_rows', rep['ledgers']['gate'], rep['ledgers']['gate'])
        text = reportmod.render_text(rep)
        self.assertTrue(any('missing_model_runtime_rows' in line for line in text), text)

    def test_55_report_counter_zero_when_no_null(self):
        """⑧f report 同钉子：无 null 行 → 计数 0。"""
        from bench import report as reportmod
        self._write_raw(self._row(question='probe/mini', verdict='pass', session_id='a', model_runtime=RUNTIME_FP, model_weights_sha256=WEIGHTS_SHA))
        rep = reportmod.build_report(self.root)
        self.assertEqual(rep['ledgers']['scorecard']['missing_model_runtime_rows'], 0, rep['ledgers']['scorecard'])

class EndToEndEnvToRowTest(BR.BenchRealBase):
    """⑦：端到端——scripted 夹具真跑一局，env → 成绩行两列。"""

    def setUp(self):
        super().setUp()
        self.bank.run['scorecard_fields'] = list(runnermod.SCORECARD_FIELDS)
        self.addCleanup(_scrub_envs())

    def test_30_envs_set_real_run_row_carries_values(self):
        """⑦a env 设值真跑一局 → 成绩行两列落真值。"""
        os.environ['SIH_MODEL_RUNTIME'] = RUNTIME_FP
        os.environ['SIH_MODEL_WEIGHTS_SHA256'] = WEIGHTS_SHA
        out = runnermod.run_real(self.bank, self.qid, provider=BR.FIXTURE_PROVIDER)
        self.assertEqual(out['status'], 'completed', out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]['model_runtime'], RUNTIME_FP, rows)
        self.assertEqual(rows[0]['model_weights_sha256'], WEIGHTS_SHA, rows)

    def test_31_envs_unset_real_run_row_is_null(self):
        """⑦b env 未设真跑一局 → 成绩行两列 null（不冒充）。"""
        out = runnermod.run_real(self.bank, self.qid, provider=BR.FIXTURE_PROVIDER)
        self.assertEqual(out['status'], 'completed', out)
        rows = self._rows()
        self.assertEqual(len(rows), 1, rows)
        self.assertIsNone(rows[0]['model_runtime'], rows)
        self.assertIsNone(rows[0]['model_weights_sha256'], rows)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
