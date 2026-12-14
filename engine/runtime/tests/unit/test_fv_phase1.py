"""fv 一期·收缩版＋法码忠实性锚 考题件（分支 fv/phase1-lean，施工图
experiments/exp-fv-phase1-SPEC.md，2026-11-15）。

一句话：**七击便宜治法（R-03 文案／R-04 双数／R-05 实付制／R-06 锁表三病／
R-07 pure 字段／R-08 五本对齐／R-10 rust 域外钉死＋拒重键）＋组二账本两残留
（撕裂行拒写＋窗口读收口）＋组三 C-2 验收面钥匙清洗。**

修前实录（本机 macOS，基线 d63a4a0，探针现跑，见施工图报告①）：
  - R-05：spend_total(100估+40实)＝140（掺估算；实付制期望 40）；
  - R-06：锁表坏 JSON 静默吞——预置纪元 A 被无声抹除、只剩新写的纪元 B；
  - 组二撕裂行：盘尾被截 8 字节后 append 照写成功（t=1 接旧链头），
    重加载即 LedgerError（append 把坏账写更深）；
  - 组二 O(n²)：现行＝锁内整本重读，n=10k/100k/300k 单次 append 0.2/1.0/2.6ms
    线性涨（窗口读收口＋<100ms 量级断言防回归）；
  - C-2：注入 SIH_API_KEY／OPENAI_API_KEY 后验收子进程 env 里双双在场
    （grep 计数各 1）；PATH 在场照旧。
  - R-08：只篡 t 的账，tide_poc.verify_chain 与 ironbird gateway.chain_verify
    双双漏检（返回 True）；rust ledger.rs chain_verify 同病（代码面无 t 检查，
    新考题 chain_tamper_t_only_detected 在修前形态下 FAILED 实录）。

python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

discover -s tests -p "test_fv_phase1.py" -v`；性质锚两件另见
runtime/proofs/（挂 runtime/tests/test_proofs.py 全量跑）。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from multiprocessing import get_context
from pathlib import Path
import _control_env
from sihruntime import workorder as womod
from sihruntime.canon import GENESIS, canonical_json, chain_hash
from sihruntime.engine import Engine, EngineError, _fail_batch_count, spend_total
from sihruntime.exec_audit import verify_chain as audit_verify_chain
from sihruntime.artifacts import Artifacts
from sihruntime.ledger import Ledger, LedgerError
import desk_gateway as _desk
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
JUDGED_KIND = None

def setUpModule():
    global JUDGED_KIND
    JUDGED_KIND = womod.event_kinds(womod.load_policy())['judged']

def _judged_rows(events, kind):
    return [e['payload'] for e in events if e['type'] == kind]

def _judged_groups(events, kind):
    groups, current = ([], [])
    for ev in events:
        if ev['type'] == kind:
            current.append(ev['payload'])
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups

class R03WordingGuard(unittest.TestCase):
    """「连续 fail」措辞全源清零；判据口径改「累计含 fail 批数」＋不变量注释在场。"""

    def test_engine_copy_swapped_and_invariant_noted(self):
        src = (_wake.path('runtime_sihruntime') / 'engine.py').read_text(encoding='utf-8')
        self.assertNotIn('连续 fail', src, 'R-03：旧措辞须清零')
        self.assertIn('累计含 fail 批数', src, 'R-03：新判据口径在场')
        self.assertIn('pass 即收工 ⇒ 累计＝连续', src, 'R-03：不变量注释一行')

class R04ExhaustedReasonTwoCounts(unittest.TestCase):
    """「验收不过：第 N 批含 fail；本轮挂 M 条：…」——N/M 都从账面重算对表。"""

    def _session_with_batches(self, tmp: Path, batch_verdicts):
        """造账：每个批＝一组相邻判卷行，批间夹一条分隔事件（相邻分组口径）。"""
        sdir = tmp / 's'
        (sdir / 'artifacts').mkdir(parents=True)
        led = Ledger(sdir / 'ledger.ndjson')
        led.append('session.opened', {'task': 'fv1'})
        for i, verdicts in enumerate(batch_verdicts):
            if i:
                led.append('model.requested', {'actor': 'builder', 'turn': i})
            for v in verdicts:
                led.append(JUDGED_KIND, {'verdict': v, 'exit_code': 0 if v == 'pass' else 1, 'evidence_ref': '', 'sealed_hash': 'probe'})
        return led

    def test_two_counts_recomputable_from_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            led = self._session_with_batches(tmp, [['fail', 'pass'], ['fail', 'fail']])

            class _S:
                ledger = led
                artifacts = Artifacts(tmp / 's' / 'artifacts')
            eng = Engine(tmp / 'run')
            fail_n = _fail_batch_count(_S)
            last_group = _judged_groups(led.events, JUDGED_KIND)[-1]
            fail_rows = [r for r in last_group if r['verdict'] == 'fail']
            self.assertEqual(fail_n, 2)
            self.assertEqual(len(fail_rows), 2)
            reason = eng._exhausted_reason(_S, fail_n, fail_rows)
            self.assertTrue(reason.startswith('验收不过：第 2 批含 fail；本轮挂 2 条：'), reason)
            m = re.match('验收不过：第 (\\d+) 批含 fail；本轮挂 (\\d+) 条', reason)
            self.assertTrue(m, reason)
            self.assertEqual(int(m.group(1)), _fail_batch_count(_S), '批数可从账重算')
            self.assertEqual(int(m.group(2)), sum((1 for r in _judged_groups(led.events, JUDGED_KIND)[-1] if r['verdict'] == 'fail')), '条数可从账重算（末批 fail 行数）')

class R05SpendActualOnly(unittest.TestCase):
    """实付制：requested 的 input_tokens（估算）不入账；responded/external 照加。"""

    def test_requested_estimate_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            (sdir / 'artifacts').mkdir()
            led = Ledger(sdir / 'ledger.ndjson')
            led.append('model.requested', {'actor': 'w', 'turn': 0, 'input_tokens': 100})
            led.append('model.responded', {'actor': 'w', 'turn': 0, 'tokens': 40, 'output_tokens': 40})

            class _S:
                ledger = led
                artifacts = Artifacts(sdir / 'artifacts')
            self.assertEqual(spend_total(_S), 40)

    def test_external_same_book(self):
        with tempfile.TemporaryDirectory() as tmp:
            sdir = Path(tmp)
            (sdir / 'artifacts').mkdir()
            led = Ledger(sdir / 'ledger.ndjson')
            led.append('model.requested', {'actor': 'w', 'turn': 0, 'input_tokens': 1000})
            led.append('model.responded', {'actor': 'w', 'turn': 0, 'tokens': 40, 'output_tokens': 40})
            led.append('external.called', {'actor': 'w', 'tokens': 7})

            class _S:
                ledger = led
                artifacts = Artifacts(sdir / 'artifacts')
            self.assertEqual(spend_total(_S), 47, '外部调用与模型回同账（B3）')

def _lock_worker(root: str, barrier, tag: str) -> None:
    eng = Engine(Path(root))
    barrier.wait(timeout=60)
    eng._ensure_lock(f'epoch-{tag}')

class R06LockTable(unittest.TestCase):
    """①坏 JSON fail-closed（修前＝静默吞＋纪元被抹）；②双进程各写一纪元不丢；
    ③已存在的纪元一字不改。"""

    def _eng(self, tmp: Path) -> Engine:
        return Engine(tmp / 'run')

    def test_bad_json_raises_and_keeps_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = self._eng(tmp)
            lock = eng.plates_lock
            lock.parent.mkdir(parents=True, exist_ok=True)
            poisoned = '{"epoch-A": {"plate": "a"}}\n{BROKEN'
            lock.write_text(poisoned, encoding='utf-8')
            with self.assertRaises(EngineError) as ctx:
                eng._ensure_lock('epoch-B')
            self.assertIn('坏 JSON', str(ctx.exception))
            self.assertEqual(lock.read_text(encoding='utf-8'), poisoned)

    def test_two_processes_two_epochs_all_survive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'run'
            ctx = get_context('spawn')
            barrier = ctx.Barrier(2)
            procs = [ctx.Process(target=_lock_worker, args=(str(root), barrier, tag)) for tag in ('A', 'B')]
            for p in procs:
                p.start()
            for p in procs:
                p.join(60)
            for p in procs:
                self.assertEqual(p.exitcode, 0)
            # 锁表位由引擎自己说（键表现算——不写死布局段）
            doc = json.loads(Engine(root).plates_lock.read_text(encoding='utf-8'))
            self.assertIn('epoch-A', doc, '并发各写一纪元：A 不许丢')
            self.assertIn('epoch-B', doc, '并发各写一纪元：B 不许丢')

    def test_lock_follows_engine_root_not_wake_tree(self):
        """根与唤醒面不同树：锁表落在**引擎根那棵树**自己的键位（R40-W5-rootfix）。

        另造一棵带标志件的树当引擎根：该树不是唤醒面那棵。按唤醒面判树会把锁表
        拼成该树顶层的错位（旧病），按引擎根判树才对到键位。
        """
        import boot
        marks = boot.markers()
        name = 'target' if 'target' in marks else sorted(marks)[-1]
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp) / 'tree'
            for rel in marks[name]:
                marker = tree / rel
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text('', encoding='utf-8')
            got = Engine(tree).plates_lock
            want = tree.resolve() / _wake.rel('runtime_config', 'plates.lock.json')
            self.assertEqual(got, want, '根与唤醒面不同树时锁表须落引擎根那棵树的键位')

    def test_existing_epoch_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = self._eng(tmp)
            eng._ensure_lock('epoch-X')
            first = eng.plates_lock.read_bytes()
            eng._ensure_lock('epoch-X')
            self.assertEqual(eng.plates_lock.read_bytes(), first, '已存在纪元一字不改')

class R07PureField(unittest.TestCase):
    """封口带 pure（布尔）过闸；缺省（不带）过闸；越型（字符串／整数）拒。"""

    def _envelope(self, **extra):
        env = {'source_hyp': 'h1', 'kappa_at_seal': 0.5, 'accept_cmds': [{'cmd': 'true', 'provenance': 'user'}], 'output_schema': {'targets': ['out.txt']}}
        env.update(extra)
        env['sealed_hash'] = womod.envelope_sha16(env)
        return env

    def test_pure_bool_passes_gate(self):
        policy = womod.load_policy()
        problems = womod.validate_envelope(self._envelope(pure=True), policy)
        self.assertEqual(problems, [])
        problems = womod.validate_envelope(self._envelope(pure=False), policy)
        self.assertEqual(problems, [], 'false＝非幂等声明，同样合法（缓存机制候办）')

    def test_pure_absent_defaults_pass(self):
        policy = womod.load_policy()
        self.assertEqual(womod.validate_envelope(self._envelope(), policy), [])

    def test_pure_wrong_type_rejected(self):
        policy = womod.load_policy()
        problems = womod.validate_envelope(self._envelope(pure='yes'), policy)
        self.assertTrue(problems, '字符串越型必须拒')
        self.assertIn('越型', '；'.join(problems))
        problems = womod.validate_envelope(self._envelope(pure=1), policy)
        self.assertTrue(problems, '整数也不是布尔（bool 是 int 子类，反着判）')

    def test_unknown_extra_field_still_rejected(self):
        policy = womod.load_policy()
        problems = womod.validate_envelope(self._envelope(mystery=1), policy)
        self.assertTrue(problems, '可选小闭集之外的字段照旧拒')
        self.assertIn('包线字段多', '；'.join(problems))

class R08TamperTFiveBooks(unittest.TestCase):
    """python 造篡 t 账 → 五本（runtime ledger／exec_audit／tide_poc／ironbird
    gateway／rust ledger.rs）同答红；未篡的正样本同答绿。"""
    ROWS = [('batch', {'k': 1}), ('dev.record', {'device': 'clock'}), ('gate', {'verdict': 'pass'})]

    def _tide_rows(self, tamper: bool):
        """tide-poc 设备现算三行账（同式同哈希；篡 t＝末行 t 改 99）。"""
        # 器件子进程一律经总台起（唤醒上下文由总台在子进程里现建；导入面由总台备好——本件不塞 sys.path）
        code = f"import copy, json\nimport tide_poc as tp\nimport ironbird.gateway as gw\nrows = {self.ROWS!r}\nsaved = list(tp.LEDGER)\ntp.LEDGER.clear()\nfor ty, pl in rows:\n    tp.append_event(ty, pl)\nevs = list(tp.LEDGER)\nprint(json.dumps({{'tp_ok': tp.verify_chain(), 'gw_ok': gw.chain_verify(evs)}}))\ntam = copy.deepcopy(evs)\ntam[-1]['t'] = 99\ntp.LEDGER[:] = tam\nprint(json.dumps({{'tp_tam': tp.verify_chain(), 'gw_tam': gw.chain_verify(tam)}}))\ntp.LEDGER[:] = saved\n"
        res = _desk.spawn({'code': code, 'timeout': 120})
        stdout = (res.get('streams') or {}).get('stdout', '') or ''
        stderr = (res.get('streams') or {}).get('stderr', '') or ''
        self.assertEqual(res.get('device_exit_code'), 0, stderr[-500:])
        return (json.loads(stdout.splitlines()[-2]), json.loads(stdout.splitlines()[-1]))

    def test_five_books_same_answer_on_tamper_t(self):
        ok, tam = self._tide_rows(True)
        self.assertEqual(ok, {'tp_ok': True, 'gw_ok': True})
        self.assertEqual(tam, {'tp_tam': False, 'gw_tam': False}, '修前实录：两本都返回 True（漏检）')
        with tempfile.TemporaryDirectory() as tmp:
            led = Ledger(Path(tmp) / 'l.ndjson')
            for ty, pl in self.ROWS:
                led.append(ty, pl)
            events = [dict(ev) for ev in led.events]
            self.assertTrue(audit_verify_chain(events))
            self.assertTrue(led.verify())
            bad = [dict(ev) for ev in events]
            bad[-1]['t'] = 99
            self.assertFalse(audit_verify_chain(bad), 'exec_audit 本须红')
            led.events = bad
            self.assertFalse(led.verify(), 'runtime ledger 本须红')
        cargo = shutil.which('cargo')
        if cargo is None:
            self.skipTest('cargo 不在 PATH（rust 本考题跳过，见报告偏差）')
        # 隔离 HOME 里没有 rustup 的默认工具链目录；cargo 二进制所在的家（…/.cargo/bin/cargo）
        # 的兄弟 .rustup 即工具链家——只补未设的两枚变量，不改调用方环境。
        env = dict(os.environ)
        cargo_bin = Path(cargo).resolve().parent
        cargo_home = cargo_bin.parent
        if (cargo_home / 'bin').is_dir() and (cargo_home.parent / '.rustup').is_dir():
            env.setdefault('CARGO_HOME', str(cargo_home))
            env.setdefault('RUSTUP_HOME', str(cargo_home.parent / '.rustup'))
        env['CARGO_NET_OFFLINE'] = 'true'
        with tempfile.TemporaryDirectory(prefix='fv-phase1-cargo-') as _cargo_td:
            env['CARGO_TARGET_DIR'] = _cargo_td   # 构建产物落临时目录，不写 engine/kernel/target
            proc = subprocess.run([cargo, 'test', 'chain_tamper_t_only_detected'], cwd=str(_wake.path('engine_kernel')), env=env, capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout[-800:] + proc.stderr[-500:])

class TornLineRefused(unittest.TestCase):
    """盘尾残缺（末行无换行）→ append 拒写点名「尾行残缺」；盘上一字不动。"""

    def test_torn_tail_append_refused_and_file_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'led.ndjson'
            led = Ledger(p)
            led.append('session.opened', {'task': 't'})
            led.append('model.requested', {'actor': 'b'})
            raw = p.read_bytes()
            p.write_bytes(raw[:-8])
            torn = p.read_bytes()
            with self.assertRaises(LedgerError) as ctx:
                led.append('task.completed', {})
            self.assertIn('尾行残缺', str(ctx.exception))
            self.assertEqual(p.read_bytes(), torn, '拒写＝盘上不落一笔')

    def test_loading_torn_ledger_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'led.ndjson'
            led = Ledger(p)
            led.append('session.opened', {'task': 't'})
            p.write_bytes(p.read_bytes()[:-8])
            with self.assertRaises(LedgerError):
                Ledger(p)

class WindowedTailRead(unittest.TestCase):
    """窗口读（尾 4KB 起步、不足扩窗）：边角全覆盖＋字节 oracle＋量级断言。"""

    def _synth(self, p: Path, n: int) -> str:
        """单遍合成 n 行账（返回末行 hash——oracle 素材）。"""
        prev = GENESIS
        with open(p, 'w', encoding='utf-8') as fh:
            for t in range(n):
                h = chain_hash(prev, 'probe.row', {'i': t})
                fh.write(canonical_json({'type': 'probe.row', 'payload': {'i': t}, 't': t, 'prev': prev, 'hash': h}) + '\n')
                prev = h
        return prev

    def test_empty_and_single_line_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'led.ndjson'
            led = Ledger(p)
            ev = led.append('a', {})
            self.assertEqual(ev['t'], 0)
            led2 = Ledger(p)
            ev2 = led2.append('b', {})
            self.assertEqual(ev2['t'], 1)
            self.assertEqual(ev2['prev'], led.head)
            self.assertTrue(led2.verify())

    def test_line_longer_than_window(self):
        """行长超 4KB（尾窗内见不到上一行尾）→ 扩窗续链，不误判。"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'led.ndjson'
            led = Ledger(p)
            big = led.append('probe.big', {'blob': 'x' * 9000})
            self.assertGreater(len(canonical_json(big)), 4096)
            again = Ledger(p)
            ev = again.append('probe.row', {'i': 1})
            self.assertEqual(ev['t'], 1)
            self.assertEqual(ev['prev'], big['hash'])
            self.assertTrue(again.verify())

    def test_ten_thousand_rows_append_fast(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'led.ndjson'
            self._synth(p, 10000)
            led = Ledger(p)
            t0 = time.perf_counter()
            led.append('probe.row', {'i': 10000})
            dt_ms = (time.perf_counter() - t0) * 1000
            self.assertLess(dt_ms, 100.0, f'1 万条后 append {dt_ms:.1f}ms——量级断言（防整本重读回退）')

    def test_thousand_rows_match_oracle_byte_for_byte(self):
        """千条会话：全链 hash 与 canon 现算 oracle 逐字节同（窗口读不改字节面）。"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'led.ndjson'
            head = self._synth(p, 1000)
            led = Ledger(p)
            self.assertEqual(len(led.events), 1000)
            self.assertEqual(led.head, head)
            self.assertTrue(led.verify())
            prev = head
            for t in range(1000, 1003):
                h = chain_hash(prev, 'probe.row', {'i': t})
                led.append('probe.row', {'i': t})
                prev = h
            lines = p.read_text(encoding='utf-8').splitlines()
            self.assertEqual(len(lines), 1003)
            last = json.loads(lines[-1])
            self.assertEqual(last['hash'], prev)
            self.assertEqual(last['t'], 1002)

class AcceptEnvWhitelist(unittest.TestCase):
    """修前实录：注入 SIH_API_KEY／OPENAI_API_KEY 后验收子进程 env 双双在场；
    修后：白名单外全不在场（含 SIH_*），PATH/LANG/LC_*/工具链变量在场。"""
    KEYS = {'SIH_API_KEY': 'fake-key-PROBE', 'OPENAI_API_KEY': 'sk-fake-PROBE', 'GITHUB_TOKEN': 'ghp-fake-PROBE', 'SIH_INTENT_EVENTS': '/tmp/nowhere.ndjson', 'RANDOM_UNLISTED_VAR': 'leak-me'}
    KEEP = {'LANG': 'C.UTF-8', 'LC_ALL': 'zh_CN.UTF-8', 'PYENV_ROOT': '/tmp/pyenv', 'CARGO_HOME': '/tmp/cargo'}

    def test_accept_face_whitelist_inherits_and_strips_keys(self):
        from sihruntime.devices import shell
        env = {**os.environ, **self.KEYS, **self.KEEP}
        with unittest.mock.patch.dict(os.environ, env, clear=False):
            r = shell(REPO, 'env', inherit_env=True, timeout_s=30)
            expect_path = os.environ.get('PATH', '')
        self.assertEqual(r['exit_code'], 0, r['stderr'][:200])
        child = r['stdout']
        for key, value in self.KEYS.items():
            self.assertNotIn(f'{key}={value}', child, f'C-2：{key} 不得出现在验收子进程 env（修前在场实录）')
        self.assertIn(f'PATH={expect_path}', child)
        for key, value in self.KEEP.items():
            self.assertIn(f'{key}={value}', child, f'白名单成员 {key} 照常继承')

    def test_model_face_clean_env_unchanged(self):
        from sihruntime.devices import shell
        env = {**os.environ, 'SIH_API_KEY': 'fake-key-PROBE'}
        with unittest.mock.patch.dict(os.environ, env, clear=False):
            r = shell(REPO, 'env | grep -c SIH_API_KEY; true', timeout_s=30)
        self.assertEqual(r['stdout'].strip().splitlines()[-1], '0', '模型面清洗（存量行为）照旧：钥匙计数须为 0')
if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
