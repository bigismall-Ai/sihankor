"""总台作业位（R40-W5-deskb 一期）自测：名额排队／按组掐／扫孤儿／自成进程组／信号转发。

落位：``toolkit/devices/cli/tests/unit/``（与总台薄壳自测同家；归 owner 行见归属表）。
口径：每条都**真起进程**、读真读数（``ps`` 组员数、作业表行），不 mock 进程语义。
"""
from __future__ import annotations

import desk_wake as _wake
import json
import os
import signal
import subprocess
import sys
import threading
import time
import tomllib
import unittest
from pathlib import Path
from unittest import mock

REPO = _wake.project_dir(Path(__file__))
PROJECT = str(REPO)

import desk_gateway as dg          # noqa: E402
import desk_jobs as dj             # noqa: E402
import pathreg                     # noqa: E402


def _policy_with_limit(limit: int, root: str | None = None) -> str:
    """按现政策件造一份临时政策件（只改 construction 的位数目／槽根，其余照抄）。

    ``root`` 给了就把槽根换成这个**绝对**目录（``Path(repo) / 绝对路径``＝绝对路径）：
    测试因此占的是自己的槽，不跟调用方（跑测器所在的作业）抢同一批槽文件。
    """
    import tempfile
    doc = tomllib.loads(Path(_wake.path_join('core_law', 'concurrency-policy.toml'))
                        .read_text(encoding='utf-8'))
    doc['lanes']['construction'] = limit
    root_template = str(doc['slots']['root_template']) if root is None else str(Path(root) / '{lane}')
    text = ['[schema]', 'id = "%s"' % doc['schema']['id'], '',
            '[lanes]', 'construction = %d' % limit,
            'research = %d' % doc['lanes']['research'], '',
            '[aliases]']
    text += ['%s = "%s"' % (k, v) for k, v in doc['aliases'].items()]
    text += ['', '[slots]',
             'root_template = "%s"' % root_template,
             'file_template = "%s"' % doc['slots']['file_template']]
    handle = tempfile.NamedTemporaryFile('w', suffix='.toml', delete=False,
                                         encoding='utf-8')
    handle.write('\n'.join(text) + '\n')
    handle.close()
    return handle.name


def _members(pgid: int) -> list[int]:
    out = subprocess.run(['ps', '-A', '-o', 'pid=', '-o', 'pgid='],
                         capture_output=True, text=True)
    pids: list[int] = []
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] == str(pgid):
            pids.append(int(parts[0]))
    return pids


def _wait_running(job_id: str, timeout: float = 15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        row = dj.latest(REPO).get(job_id)
        if row and row.get('state') == 'running':
            return row
        time.sleep(0.05)
    return dj.latest(REPO).get(job_id)


def _new_running(before: set, timeout: float = 20.0):
    """等一个**本次测试新起**、且真在跑（ps 里组内有成员）的作业。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        for row in dj.running(REPO):
            if row['job_id'] in before:
                continue
            pgid = int(row.get('pgid') or 0)
            if pgid > 0 and _members(pgid):
                return row
        time.sleep(0.05)
    return None


class SlotQueueTest(unittest.TestCase):
    """① 名额满：第二个作业**排队**；等不到才拒，拒因写清「名额满」。

    语境隔离（2026-12-14 R40-INT5b）：经跑测器跑时，测试进程是**某个作业的子进程**，
    父作业占着 construction 的真实槽、且把 ``SIH_DESK_JOB_SLOT`` 与锁 fd 递了进来
    （``sih`` 薄壳自己就经总台转手）。不隔开的话「自己占一位再验第二位排队」根本起不来：
    真实槽已被父作业占满（``ConcurrencyLimit``），或第二个作业按继承名额不另占位。
    故本类两条测试先把占位语境清干净（摘掉继承的 slot 环境变量）＋用**私有槽根**
    （临时目录），占的才真是自己这一批槽。总台「嵌套不重复占位」的行为本身一字未改
    （见 ``NestedTest`` 与 ``InheritedSlotVisibilityTest``）。
    """

    def setUp(self):
        import shutil
        import tempfile
        self.temp_root = tempfile.mkdtemp(prefix='desk-slots-')
        self.addCleanup(shutil.rmtree, self.temp_root, True)
        self.temp_policy = _policy_with_limit(1, self.temp_root)
        self.addCleanup(lambda: os.unlink(self.temp_policy))
        self._prior_env = {}
        for key in ('SIH_DESK_JOB_SLOT', 'SIH_DESK_JOB_ID'):
            self._prior_env[key] = os.environ.pop(key, None)
        self.addCleanup(self._restore_env)
        patcher = mock.patch.object(dg, '_policy_path', return_value=Path(self.temp_policy))
        patcher.start()
        self.addCleanup(patcher.stop)
        from sihruntime import concurrency
        self.conc = concurrency
        self.policy = concurrency.load_policy(Path(self.temp_policy))

    def _restore_env(self):
        for key, value in self._prior_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_second_job_queues_then_runs(self):
        held = self.conc.acquire('construction', REPO, self.policy)
        box = {}

        def run():
            box['env'] = dg.spawn({'project_dir': PROJECT, 'code': "print('QUEUED-OK')",
                                   'timeout': 30})
        thread = threading.Thread(target=run)
        thread.start()
        time.sleep(1.0)
        self.assertTrue(thread.is_alive(), '满位时应排队等，不是立刻跑')   # 排队证据
        self.assertNotIn('env', box)
        held.release()
        thread.join(timeout=60)
        self.assertFalse(thread.is_alive())
        self.assertEqual(box['env']['status'], 'ok')
        self.assertIn('QUEUED-OK', (box['env'].get('streams') or {}).get('stdout', ''))

    def test_waits_out_then_refused_with_reason(self):
        held = self.conc.acquire('construction', REPO, self.policy)
        self.addCleanup(held.release)
        started = time.time()
        env = dg.spawn({'project_dir': PROJECT, 'code': "print('never')", 'timeout': 0.6})
        elapsed = time.time() - started
        self.assertEqual(env['status'], 'error')
        self.assertIn('名额满', env['reason'])
        self.assertIn('construction', env['reason'])
        self.assertGreaterEqual(elapsed, 0.6)          # 真等过，不是立刻拒


class KillTest(unittest.TestCase):
    """② `jobs kill <job_id>`：按组杀干净（ps 查无组员）＋台账追 killed 行。"""

    def test_kill_reaps_group_and_records_row(self):
        before = set(dj.latest(REPO))
        box = {}

        def run():
            box['env'] = dg.spawn({'project_dir': PROJECT,
                                   'code': 'import time; time.sleep(120)'})
        thread = threading.Thread(target=run)
        thread.start()
        row = _new_running(before)
        self.assertIsNotNone(row, '没看到本次测试起的在跑作业')
        job_id = row['job_id']
        pgid = int(row['pgid'])
        self.assertGreater(len(_members(pgid)), 0)
        killed = dj.kill(REPO, job_id, by='test')
        self.assertEqual(killed['state'], 'killed')
        self.assertEqual(killed['killed_by'], 'test')
        thread.join(timeout=30)
        self.assertFalse(thread.is_alive())
        self.assertEqual(_members(pgid), [])            # 组里查无成员
        self.assertEqual(dj.latest(REPO)[job_id]['state'], 'killed')


class SweepTest(unittest.TestCase):
    """③ 台账说 running 而组已无成员 → sweep 追 lost。"""

    def test_sweep_marks_lost(self):
        job_id = 'job-sweep-test-%d' % os.getpid()
        dj.append(REPO, {'job_id': job_id, 'tool': 'test', 'lane': 'construction',
                         'slot': 'construction:0', 'pid': 999999, 'pgid': 999999,
                         'started_at': dj.now_utc(), 'ended_at': '', 'state': 'running',
                         'exit_code': None, 'killed_by': '', 'mem_free_pct': None})
        lost = [row for row in dj.sweep(REPO) if row['job_id'] == job_id]
        self.assertEqual(len(lost), 1)
        self.assertEqual(lost[0]['state'], 'lost')
        self.assertEqual(dj.latest(REPO)[job_id]['state'], 'lost')


class GroupTest(unittest.TestCase):
    """④ 回归：子进程必自成进程组（pgid == pid，否则按组杀会误伤调用者）。"""

    def test_child_is_own_group_leader(self):
        env = dg.spawn({'project_dir': PROJECT,
                        'code': 'import os\nprint("PGID", os.getpid(), os.getpgrp())'})
        self.assertEqual(env['status'], 'ok', env.get('reason'))
        line = [ln for ln in (env.get('streams') or {}).get('stdout', '').splitlines()
                if ln.startswith('PGID')][0]
        _, pid_text, pgid_text = line.split()
        self.assertEqual(int(pid_text), int(pgid_text))
        row = dj.latest(REPO)[env['job_id']]
        self.assertEqual(int(row['pid']), int(row['pgid']))
        self.assertEqual(env['slot'], row['slot'])


class SignalTest(unittest.TestCase):
    """⑤ 给总台进程发 SIGTERM → 在跑的作业随之消失（转发到作业进程组）。"""

    DRIVER = ('import desk_gateway as dg\n'
              'dg.spawn({"project_dir": %r, "code": "import time; time.sleep(120)"})\n')

    def test_sigterm_kills_running_job(self):
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(str(p) for p in sys.path if p)
        before = set(dj.latest(REPO))
        driver = subprocess.Popen([sys.executable, '-c', self.DRIVER % PROJECT],
                                  cwd=PROJECT, env=env)
        self.addCleanup(lambda: driver.poll() is None and driver.kill())
        row = _new_running(before)
        self.assertIsNotNone(row, '驱动进程没起出在跑作业')
        pgid = int(row['pgid'])
        self.assertGreater(len(_members(pgid)), 0)
        driver.send_signal(signal.SIGTERM)
        driver.wait(timeout=20)
        deadline = time.time() + 10
        while time.time() < deadline and _members(pgid):
            time.sleep(0.05)
        self.assertEqual(_members(pgid), [])


class NestedTest(unittest.TestCase):
    """嵌套调用不重复占位：作业里再经总台调设备——名额随 fd 递下去，不另占一个位。"""

    def test_nested_call_reuses_slot(self):
        code = ("import desk_gateway as dg\n"
                "e = dg.spawn({'project_dir': %r, 'code': 'print(1)'})\n"
                "print('INNER_JOB', e.get('job_id'), e.get('slot'))\n") % PROJECT
        outer = dg.spawn({'project_dir': PROJECT, 'code': code})
        self.assertEqual(outer['status'], 'ok', outer.get('reason'))
        line = [ln for ln in (outer.get('streams') or {}).get('stdout', '').splitlines()
                if ln.startswith('INNER_JOB')][0]
        _, inner_id, inner_slot = line.split()
        self.assertEqual(inner_slot, outer['slot'])          # 同一个名额，不是新占一个
        self.assertEqual(dj.latest(REPO)[inner_id]['slot'], outer['slot'])


class InheritedSlotVisibilityTest(unittest.TestCase):
    """⑥ 回归（R40-INT5b）：带继承来的占位语境起作业，作业表里仍看得见这一行。

    「嵌套不重复占位」只是不另占位，**不等于不登账**：``jobs list`` 的数据面
    （``dj.latest``／``dj.running``）必须仍见到这条作业，否则带作业语境跑起来就丢行。
    槽用私有根（同 SlotQueueTest 的隔离口径），不跟调用方的真实槽抢。
    """

    def setUp(self):
        import shutil
        import tempfile
        self.temp_root = tempfile.mkdtemp(prefix='desk-inherit-')
        self.addCleanup(shutil.rmtree, self.temp_root, True)
        self.temp_policy = _policy_with_limit(1, self.temp_root)
        self.addCleanup(lambda: os.unlink(self.temp_policy))
        patcher = mock.patch.object(dg, '_policy_path', return_value=Path(self.temp_policy))
        patcher.start()
        self.addCleanup(patcher.stop)
        from sihruntime import concurrency
        self.policy = concurrency.load_policy(Path(self.temp_policy))

    def test_jobs_table_sees_inherited_slot_job(self):
        from sihruntime import concurrency
        held = concurrency.acquire('construction', REPO, self.policy)
        self.addCleanup(held.release)
        slot_text = '%s:%d' % (held.lane, held.index)
        env = dg.spawn({'project_dir': PROJECT, 'code': "print('INHERITED-OK')",
                        'env': {'SIH_DESK_JOB_SLOT': '%s:%d' % (slot_text, held.fd)},
                        'timeout': 30})
        self.assertEqual(env['status'], 'ok', env.get('reason'))
        self.assertEqual(env['slot'], slot_text)          # 继承名额，不另占位
        self.assertIn('INHERITED-OK', (env.get('streams') or {}).get('stdout', ''))
        rows = dj.latest(REPO)
        self.assertIn(env['job_id'], rows, '带继承语境起的作业在作业表里看不见（jobs list 漏行）')
        self.assertEqual(rows[env['job_id']]['slot'], slot_text)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
