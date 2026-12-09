"""适配器双写考题面（test_page_ledger_adapters）——v1 §11 双写面＋v2 §2 脱敏面。

六型：
  一、开关缺省 off：gate/lease/taskbook 三适配器旧行为一字不变（DB 行照落、旧账
      文件字节不变、SIH_LEDGER_HOME 零新页）；
  二、开关 on（SIH_PAGE_LEDGER∈{"1","on","true"}）：三适配器 DB 落行后各双写一页
      （gate_run／lease_event／taskbook_run）——v2 脱敏：页只写公开字段＋refs，
      操作字段进本机工作台 ops，页面零承诺；批键＝业务批（gate 单行批／
      batch:lease:<lid>／batch:run:<run_id>）；gate 行后自动收口落清单；
  三、只读投影 read_pages_for_stream：三流投影键面/值面对表（默认读面不切换）；
  四、整链：双写页＋批清单（gate 行后自动＋lease 终局行后＋run 收口）→ 检查点 →
      verify --require-checkpoint ＋ 影子 reconcile（--db 两本对表）全绿；
  五、失败关闭：缺 SIH_LEDGER_HOME 即抛（DB 行已落——双写失败不许静默吞）；
  六、旧读法零回红：开关 off 下 load_ledger／load_runs 读路径照旧。

跑法：`cd runtime && env PYTHONPATH=.:../py python3.12 -m unittest tests.test_page_ledger_adapters`
库路一律 SIH_LEDGER_DB 指临时库；页根一律临时目录——不写 ~/.sih、不碰生产库、
旧账文件（core/law/*.ndjson）一字不改（只读史）。DB 行数断言一律用「基线＋增量」
（首次触库会自动导入旧 ndjson，绝对数不是常量）。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §11（F 席）→ 本件
→ 用户裁定 2026-12-03「只脱敏，不锁」（v2 §2／§4，A2 席）→ 本件 v2 面。
"""
from __future__ import annotations
import desk_wake as _wake
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
REPO = _wake.project_dir()
# 导入面由跑测器给（装配面＋本家 tests 根）——测试件不往 sys.path 塞目录。
from _shared_lock import shared_test_lock
import enforcement_registry as er
import lease
import ledgerdb
import taskbook
from page_ledger import writer
from page_ledger.errors import PageLedgerError
from page_ledger.migrate import freeze as freeze_old_ledger
from page_ledger.migrate import migrate as migrate_old_ledger
from page_ledger.policy import load_policy
from page_ledger.store import PageStore
from _page_ledger_e2e import run_cli
from tests._ledger_mode import ModeSwitch
# 共用夹具（AdapterBase 全套＋三本账的默认位）已搬进**唯一登记的夹具家**
# （R204：测试件不许 import 别的家的测试件；被多家共用的那部分住夹具家）。
from _page_ledger_adapters import (AdapterBase, DEFAULT_LEDGER_GATE,
                                 DEFAULT_LEDGER_LEASE, DEFAULT_LEDGER_RUNS,
                                 ENV_KEYS, KEY, LEASE_POLICY_PATH,
                                 TASKBOOK_POLICY_PATH)

class FlagOff(AdapterBase):
    """型一/六：缺省 off——旧行为一字不变、零新页。"""

    def test_10_gate_off_no_pages_and_legacy_file_untouched(self) -> None:
        self.flag_off()
        self.setenv('SIH_LEDGER_HOME', str(self.page_root))
        before_file = DEFAULT_LEDGER_GATE.read_bytes()
        er.load_ledger(er.LEDGER)
        baseline = self.db_count('gate')
        row = er.append_ledger_row({'自检': 'ok', '覆盖': 'ok'})
        self.assertEqual(sorted(row), ['commit', 'dirty', 'gates', 'gates_sha', 'ts'])
        self.assertEqual(DEFAULT_LEDGER_GATE.read_bytes(), before_file, '旧门禁账文件被改（它该是只读史）')
        self.assertEqual(self.page_count(), 0, '开关 off 却写了页')
        self.assertEqual(self.db_count('gate'), baseline + 1, 'DB 行照落')

    def test_11_lease_off_no_pages(self) -> None:
        self.flag_off()
        self.setenv('SIH_LEDGER_HOME', str(self.page_root))
        before = DEFAULT_LEDGER_LEASE.read_bytes()
        row = lease.append_event(self.lease_draft('ls-off-1'), DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row['lease_id'], 'ls-off-1')
        self.assertEqual(DEFAULT_LEDGER_LEASE.read_bytes(), before)
        self.assertEqual(self.page_count(), 0)

    def test_12_taskbook_off_no_pages(self) -> None:
        self.flag_off()
        self.setenv('SIH_LEDGER_HOME', str(self.page_root))
        before = DEFAULT_LEDGER_RUNS.read_bytes()
        row = taskbook.append_run_event(self.run_draft('r-off-1'), DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.assertEqual(row['run_id'], 'r-off-1')
        self.assertEqual(DEFAULT_LEDGER_RUNS.read_bytes(), before)
        self.assertEqual(self.page_count(), 0)

    def test_13_off_read_path_unchanged(self) -> None:
        """旧读法零回红：DB 写入后 load_ledger／load_runs 照旧读回。"""
        self.flag_off()
        er.append_ledger_row({'自检': 'ok'})
        rows = er.load_ledger(er.LEDGER)
        self.assertTrue(any((r.get('gates') == {'自检': 'ok'} for r in rows)))
        lease.append_event(self.lease_draft('ls-off-2'), DEFAULT_LEDGER_LEASE, self.lease_policy)
        lease_rows, problems = lease.load_ledger(DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(problems, [])
        self.assertTrue(any((r.get('lease_id') == 'ls-off-2' for r in lease_rows)))
        taskbook.append_run_event(self.run_draft('r-off-2'), DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        runs, problems = taskbook.load_runs(DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.assertEqual(problems, [])
        self.assertTrue(any((r.get('run_id') == 'r-off-2' for r in runs)))

class FlagOn(AdapterBase):
    """型二/三/四/五：开关 on——脱敏双写（public＋ops）、业务批键、投影、失败关闭。"""

    def test_20_gate_dual_write_and_page_verifiable(self) -> None:
        self.flag_on()
        self.seed_genesis()
        row = er.append_ledger_row({'自检': 'ok', '覆盖': 'ok'})
        self.assertEqual(self.page_count(), 4)
        gate_pages = [p for p in self.all_pages() if p['kind'] == 'gate_run']
        self.assertEqual(len(gate_pages), 1)
        page = gate_pages[0]
        self.assertEqual(page['public']['commit'], row['commit'])
        self.assertEqual(page['public']['gates_sha'], row['gates_sha'])
        self.assertEqual(page['public']['gates'], {'自检': 'ok', '覆盖': 'ok'})
        self.assertEqual(page['batch_id'], er.gate_batch_key(row), 'gate 页批键＝每行一批（ts＋门表指纹＋行指纹）')
        self.assertEqual(page['by'], 'gate')
        self.assertEqual(page['via'], 'gates.py')
        self.assertEqual(sorted(page['refs']), sorted([f"commit:{row['commit']}", f"gates_sha:{row['gates_sha']}"]))
        self.assertNotIn('commitment', page, 'v2 脱敏 ⇒ 页面零承诺')
        manifests = [p for p in self.all_pages() if p['kind'] == 'batch_manifest']
        self.assertEqual(len(manifests), 1, 'gate 行后 close_batch 恰一份清单')
        code, detail = run_cli(['verify-pages', '--root', str(self.page_root)])
        self.assertEqual(code, 0, detail)

    def test_21_lease_dual_write_public_plus_ops(self) -> None:
        self.flag_on()
        self.seed_genesis()
        draft = self.lease_draft('ls-on-1')
        row = lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row['lease_id'], 'ls-on-1')
        page = next((p for p in self.all_pages() if p['kind'] == 'lease_event'))
        self.assertEqual(page['public']['lease_id'], 'ls-on-1')
        self.assertEqual(page['public']['event'], 'sealed')
        self.assertEqual(page['entity_key'], 'ls-on-1')
        self.assertRegex(page['semantic_id'], '^sid:[0-9a-f]{64}$')
        self.assertEqual(sorted(page['public']), sorted(['lease_id', 'event', 'branch', 'base_commit', 'holder', 'run_id']))
        self.assertNotIn('commitment', page)
        self.assertNotIn('content_ref', page)
        self.assertEqual(page['batch_id'], writer.batch_key_lease('ls-on-1'))
        self.assertEqual(writer.read_ops(self.page_root, page['page_id']), {'worktree': '/tmp/wt-adapt', 'sealed_at': '2026-12-03T00:00:00Z', 'note': '适配器考题'})

    def test_22_taskbook_dual_write(self) -> None:
        self.flag_on()
        self.seed_genesis()
        row = taskbook.append_run_event(self.run_draft('r-on-1'), DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        self.assertEqual(row['run_id'], 'r-on-1')
        page = next((p for p in self.all_pages() if p['kind'] == 'taskbook_run'))
        self.assertEqual(page['public']['run_id'], 'r-on-1')
        self.assertEqual(page['public']['seat'], 'G')
        self.assertEqual(sorted(page['refs']), sorted(['run:r-on-1', f"spec:{'f' * 64}"]))
        self.assertEqual(page['by'], 'taskbook')
        self.assertEqual(page['batch_id'], writer.batch_key_run('r-on-1'))
        self.assertEqual(sorted(writer.read_ops(self.page_root, page['page_id'])), sorted(['spec_path', 'worktree', 'output_file', 'session_pid', 'note', 'steps']))
        self.assertEqual(writer.read_ops(self.page_root, page['page_id'])['session_pid'], 424242)

    def test_23_read_pages_for_stream_projections(self) -> None:
        self.flag_on()
        self.seed_genesis()
        gate_row = er.append_ledger_row({'自检': 'ok'})
        lease_row = lease.append_event(self.lease_draft('ls-on-3'), DEFAULT_LEDGER_LEASE, self.lease_policy)
        run_row = taskbook.append_run_event(self.run_draft('r-on-3'), DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        gate_rows = er.read_pages_for_stream('gate')
        self.assertEqual(len(gate_rows), 1)
        self.assertEqual(gate_rows[0]['commit'], gate_row['commit'])
        self.assertEqual(gate_rows[0]['gates_sha'], gate_row['gates_sha'])
        self.assertEqual(gate_rows[0]['ts'], gate_row['ts'])
        self.assertIn('page_id', gate_rows[0])
        lease_rows = lease.read_pages_for_stream('lease')
        self.assertEqual(lease_rows[0]['lease_id'], lease_row['lease_id'])
        self.assertEqual(lease_rows[0]['event'], 'sealed')
        self.assertNotIn('worktree', lease_rows[0], 'public 投影不含操作字段')
        run_rows = taskbook.read_pages_for_stream('taskbook-runs')
        self.assertEqual(run_rows[0]['run_id'], run_row['run_id'])
        with self.assertRaises(PageLedgerError):
            er.read_pages_for_stream('signoffs')

    def test_24_full_chain_manifest_checkpoint_verify_reconcile(self) -> None:
        """双写页＋业务批清单（gate 行后／lease 终局行后／run 收口）→ 检查点 →
        verify --require-checkpoint ＋影子 reconcile（--db 两本对表）全绿。"""
        self.flag_on()
        self.seed_genesis()
        self.freeze_ledger()
        er.append_ledger_row({'自检': 'ok'})
        lid = 'ls-on-4'
        lease.append_event(self.lease_draft(lid), DEFAULT_LEDGER_LEASE, self.lease_policy)
        lease.append_event(self.lease_draft(lid, event='returned'), DEFAULT_LEDGER_LEASE, self.lease_policy)
        taskbook.append_run_event(self.run_draft('r-on-4'), DEFAULT_LEDGER_RUNS, self.taskbook_policy)
        pages = self.all_pages()
        lease_batch = [p for p in pages if p.get('batch_id') == writer.batch_key_lease(lid)]
        self.assertEqual(len(lease_batch), 3, 'sealed＋returned＋清单')
        closed = taskbook._page_ledger_close_run('r-on-4', policy=self.taskbook_policy)
        self.assertIsNotNone(closed['manifest'])
        pages = self.all_pages()
        run_batch = [p for p in pages if p.get('batch_id') == writer.batch_key_run('r-on-4')]
        self.assertEqual(len(run_batch), 2, 'dispatched＋清单')
        batches = {p['batch_id'] for p in pages if p.get('batch_id', '').startswith('batch:') and p.get('batch_id') != 'batch:control'}
        for batch in batches:
            got = [p for p in pages if p.get('batch_id') == batch and p['kind'] == 'batch_manifest']
            self.assertEqual(len(got), 1, f'批 {batch} 恰一份清单')
        code, detail = run_cli(['checkpoint', '--root', str(self.page_root), '--by', 'integrator', '--via', 'page_ledger-adapt'])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(['verify', '--root', str(self.page_root), '--require-checkpoint'])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(['reconcile', '--root', str(self.page_root)])
        self.assertEqual(code, 0, detail)
        code, detail = run_cli(['reconcile', '--root', str(self.page_root), '--db', str(self.db)])
        self.assertEqual(code, 0, detail)

    def test_24b_verify_without_cutover_red(self) -> None:
        """诚实门（W3）：真实双写页账但未 freeze（无 cutover）→ verify 红「尚未切正」。"""
        self.flag_on()
        self.seed_genesis()
        er.append_ledger_row({'自检': 'ok'})
        code, detail = run_cli(['verify', '--root', str(self.page_root), '--require-checkpoint'])
        self.assertEqual(code, 1, detail)
        self.assertIsNone(detail['detail']['cutover'])
        self.assertTrue(any(('尚未切正' in p for p in detail['detail']['problems'])), detail['detail']['problems'])

    def test_25_gate_batch_key_is_business_batch(self) -> None:
        """v2 批键＝业务批（每行一批 batch:gate:<ts>-<sha8>-<行指纹8>）；SIH_BATCH_ID 阴影批
        （batch:shadow:*）自 v2 起只作 writer 兜底面保留，适配器不再使用。"""
        self.flag_on()
        self.seed_genesis()
        row = er.append_ledger_row({'自检': 'ok'})
        batches = {p['batch_id'] for p in self.all_pages() if p['kind'] == 'gate_run'}
        self.assertEqual(batches, {er.gate_batch_key(row)})
        with self.assertRaises(PageLedgerError):
            writer.shadow_batch_id({'SIH_BATCH_ID': 'not-batch-prefixed'})
        self.assertEqual(writer.shadow_batch_id({'SIH_BATCH_ID': 'batch:x'}), 'batch:x')

    def test_26_missing_page_home_fail_closed(self) -> None:
        """页根缺 ⇒ 红停，且**库零行**（R97.5①：半截写老形态已修——闸提到动库之前）。

        旧口径（本条曾钉的）：DB 行已落、随后发页失败 ⇒ 留下「库有行、页没有」的半截。
        新口径：写页前置校验在**动库之前**红停 ⇒ 库行数不增。
        """
        self.flag_on()
        self.setenv('SIH_LEDGER_HOME', None)
        er.load_ledger(er.LEDGER)
        baseline = self.db_count('gate')
        with self.assertRaises(PageLedgerError):
            er.append_ledger_row({'自检': 'ok'})
        self.assertEqual(self.db_count('gate'), baseline, '库零行：前置校验红停时不得动过库（旧口径是 baseline+1 的半截写）')
        self.assertEqual(self.page_count(), 0)

    def test_27_public_only_needs_no_drawer(self) -> None:
        """v2 脱敏后适配器零抽屉依赖：不给抽屉根/钥照常落页（操作字段走 ops）。"""
        self.flag_on()
        self.setenv('SIH_DRAWER_KEY', None)
        self.setenv('SIH_DRAWER_ROOT', None)
        self.seed_genesis()
        draft = self.lease_draft('ls-on-5', note='原文只留租约账')
        row = lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row['lease_id'], 'ls-on-5')
        page = next((p for p in self.all_pages() if p['kind'] == 'lease_event'))
        self.assertNotIn('commitment', page, 'v2 live 页零承诺')
        self.assertNotIn('content_ref', page)
        self.assertNotIn('note', page['public'], 'note 原文不进 public 面')
        self.assertEqual(writer.read_ops(self.page_root, page['page_id']), {'worktree': '/tmp/wt-adapt', 'sealed_at': '2026-12-03T00:00:00Z', 'note': '原文只留租约账'})

    def test_28_ops_carry_empty_operational_values(self) -> None:
        self.flag_on()
        self.seed_genesis()
        draft = self.lease_draft('ls-on-6', worktree='')
        row = lease.append_event(draft, DEFAULT_LEDGER_LEASE, self.lease_policy)
        self.assertEqual(row['lease_id'], 'ls-on-6')
        page = next((p for p in self.all_pages() if p['kind'] == 'lease_event' and p['public']['lease_id'] == 'ls-on-6'))
        self.assertNotIn('commitment', page)
        self.assertNotIn('content_ref', page)
        self.assertEqual(writer.read_ops(self.page_root, page['page_id']), {'worktree': '', 'sealed_at': '2026-12-03T00:00:00Z', 'note': '适配器考题'})

class SameSecondBatchUniqueness(AdapterBase):
    """F5 回归（2026-07 并发真缺陷）：同秒多行必须各自一批。

    缺陷实锤（experiments/rigs/…/BATCH2C/line-b/ROOT-CAUSE.md）：批号原为
    `batch:gate:<ts秒>-<门表指纹8>`，同秒多行必然撞批 ⇒ 15 页挤进一个批，
    先到者收口出清单只盖 3 页，其余 12 页判 grown 永不收口 ⇒ verify 三红。
    """

    def test_29_same_second_rows_get_distinct_batches(self) -> None:
        self.flag_on()
        self.seed_genesis()
        rows = [er.append_ledger_row({f'same-sec-{i}': 'ok'}) for i in range(3)]
        page_batches = [p['batch_id'] for p in self.all_pages() if p['kind'] == 'gate_run']
        self.assertEqual(len(page_batches), 3, '三行三页')
        self.assertEqual(len(set(page_batches)), 3, '同秒三行不得并批')
        for row in rows:
            self.assertIn(er.gate_batch_key(row), page_batches)
        manifests = [p for p in self.all_pages() if p['kind'] == 'batch_manifest' and p['batch_id'].startswith('batch:gate:')]
        self.assertEqual(len(manifests), 3, '每批一份清单')
        for manifest in manifests:
            self.assertEqual(manifest['public']['page_count'], 1, '每行一批：清单只盖自己那一页')
        from page_ledger.manifest import verify_manifest
        from page_ledger.policy import load_policy
        policy = load_policy()
        pages = self.all_pages()
        for manifest in manifests:
            self.assertEqual([p for p in verify_manifest(manifest, pages, policy) if manifest['batch_id'] in p], [])

    def test_30_old_batch_key_shape_still_accepted(self) -> None:
        """兼容面：不给 row_digest 时旧形（ts＋门表指纹）仍合法（历史页号可复算）。"""
        self.assertEqual(writer.batch_key_gate('2026-12-07T11:10:57Z', 'abcd1234ef99'), 'batch:gate:2026-12-07T11:10:57Z-abcd1234')
        for bad in ('ABCD1234', 'abcd123', 'abcd12345', '', None.__class__.__name__):
            with self.subTest(bad=bad):
                with self.assertRaises(PageLedgerError):
                    writer.batch_key_gate('2026-12-07T11:10:57Z', 'abcd1234ef99', bad)
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
