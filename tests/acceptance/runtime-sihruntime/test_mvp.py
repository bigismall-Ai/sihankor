"""最小切片的负例与正例（跑法见 runtime/README.md）。

正例：写手提补丁 → 打进会话分支 → 独立验收 → 人签提交 → 可重放、可回滚。
负例：未登记工具（含 push）、越权落盘、自证、预算越界、批完又改树、
账本篡改、物件篡改、验收不过仍想提交、计划成环——每条都必须红。
"""
from __future__ import annotations
import desk_wake as _wake
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from _control_env import CONTROL_ID
from sihruntime import context as ctxmod
from sihruntime.artifacts import Artifacts
from sihruntime.canon import canonical_json
from sihruntime.devices import PLATES
from sihruntime.engine import Engine, EngineError
from sihruntime.tools import ApprovalRequired, Tools, Reject
from sihruntime.ledger import Ledger, LedgerError
from sihruntime.policy import PolicyError, load_agents, load_plan
from sihruntime.providers import OpenAICompatible
from _approval_keys import install_keyring, sign_for
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
AGENTS = {'writer': {'id': 'writer', 'charter': '写手', 'provider': 'scripted-writer', 'model': 'demo', 'tools': ['read_file', 'propose_patch'], 'budget': {'calls': 10, 'tokens': 8000, 'context_tokens': 4000}, 'max_turns': 4}, 'verifier': {'id': 'verifier', 'charter': '验收员', 'provider': 'scripted-verifier', 'model': 'demo', 'tools': ['read_file', 'run_tests'], 'budget': {'calls': 10, 'tokens': 8000, 'context_tokens': 4000}, 'max_turns': 4}, 'applier': {'id': 'applier', 'charter': '落盘员', 'provider': 'scripted-writer', 'model': 'demo', 'tools': ['apply_patch', 'git_tree', 'git_commit', 'git_rollback'], 'budget': {'calls': 6, 'tokens': 100, 'context_tokens': 500}, 'max_turns': 1}}

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()

def _make_repo(tmp: Path, expect: int=5) -> Path:
    repo = tmp / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q', '-b', 'main')
    _git(repo, 'config', 'user.name', 'fixture')
    _git(repo, 'config', 'user.email', 'fixture@localhost')
    (repo / '.gitignore').write_text('__pycache__/\n*.pyc\n', encoding='utf-8')
    (repo / 'calc.py').write_text('def add(a, b):\n    return a - b\n\n\ndef sub(a, b):\n    return a - b\n', encoding='utf-8')
    (repo / 'test_calc.py').write_text(f"import unittest\n\nfrom calc import add, sub\n\n\nclass TestCalc(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), {expect})\n\n    def test_sub(self):\n        self.assertEqual(sub(5, 3), 2)\n\n\nif __name__ == '__main__':\n    unittest.main()\n", encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', '初始版本（含一个回归）')
    return repo

def _engine(tmp: Path, repo: Path) -> Engine:
    return Engine(tmp / 'run', demo_src=repo)

def _gateway(tmp: Path, agents: dict | None=None, allow_self_verify=False, require_approval=True):
    work = tmp / 'work'
    work.mkdir(exist_ok=True)
    (work / 'calc.py').write_text('def add(a, b):\n    return a - b\n', encoding='utf-8')
    ledger = Ledger(tmp / 'ledger.ndjson')
    artifacts = Artifacts(tmp / 'artifacts')
    return (Tools(ledger, artifacts, agents or AGENTS, work, allow_self_verify=allow_self_verify, require_approval=require_approval), ledger)

class HappyPath(unittest.TestCase):

    def test_full_arm_commit_and_replay(self):
        install_keyring(self)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp)
            base = _git(repo, 'rev-parse', 'HEAD')
            eng = _engine(tmp, repo)
            sid = eng.create('修复 add 函数', arm='D', ctx=True)
            st = eng.state(sid)
            self.assertEqual(st['done'], None)
            self.assertIsNotNone(st['pending'])
            self.assertEqual(st['pending']['tool'], 'git_commit')
            self.assertIn('verify', st['done_steps'])
            eng.approve(sid, st['pending']['approval_id'], 'moc', '测试已独立跑过', auth=sign_for(eng.session(sid).ledger, st['pending']['approval_id'], 'moc'))
            st = eng.state(sid)
            self.assertEqual(st['done'], 'completed')
            work = eng.session(sid).work
            self.assertIn('return a + b', (work / 'calc.py').read_text(encoding='utf-8'))
            self.assertNotEqual(_git(work, 'rev-parse', 'HEAD'), base)
            self.assertEqual(_git(work, 'rev-parse', '--abbrev-ref', 'HEAD'), st['branch'])
            self.assertEqual(_git(repo, 'rev-parse', 'HEAD'), base, '原仓不许被碰')
            self.assertTrue(eng.replay(sid)['ok'])

    def test_control_unsigned_auto_commit(self):
        """批 23：对照臂改「跑前冻结名单」——不再有 --arm C 这把免签钥匙。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', mode='control', control_id=CONTROL_ID)
            st = eng.state(sid)
            self.assertEqual(st['done'], 'completed')
            events = [ev['type'] for ev in eng.session(sid).ledger.events]
            self.assertIn('approval.auto_granted', events)
            self.assertNotIn('approval.requested', events)
            ev = next((e for e in st['evidence']))
            self.assertEqual((ev['producer'], ev['subject']), ('verifier', 'writer'))
            audited = [e for e in eng.session(sid).ledger.events if e['type'] == 'exec.audited']
            self.assertEqual(audited[-1]['payload']['verdict'], 'PASS')

    def test_control_id_not_in_roster_is_prod(self):
        """名单外的 id ⇒ 与生产完全一样（停等签字，不放行）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', mode='control', control_id='not-in-roster')
            st = eng.state(sid)
            self.assertIsNotNone(st['pending'])
            self.assertEqual(st['pending']['tool'], 'git_commit')

    def test_arm_b_self_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', plan_id='fix_bug_self', mode='control', control_id=CONTROL_ID, allow_self_verify=True)
            st = eng.state(sid)
            self.assertEqual(st['plan'], 'fix_bug_self')
            self.assertEqual(st['done'], 'completed')
            ev = next((e for e in st['evidence']))
            self.assertEqual(ev['producer'], ev['subject'])
            self.assertEqual(ev['producer'], 'writer_self')

    def test_rollback_to_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', arm='C')
            base = eng.state(sid)['base_commit']
            eng.rollback(sid)
            work = eng.session(sid).work
            self.assertEqual(_git(work, 'rev-parse', 'HEAD'), base)
            self.assertEqual(_git(work, 'status', '--porcelain'), '')
            self.assertIn('session.rolled_back', [ev['type'] for ev in eng.session(sid).ledger.events])

    def test_batch_manifest_fingerprint_in_opened(self):
        """批 23（V8）：批名单指纹冻进 session.opened（会话层分母可对表）。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            manifest = tmp / 'manifest.json'
            manifest.write_text(json.dumps({'epoch': 'batch-1', 'sessions': ['s1', 's2']}), encoding='utf-8')
            sid = eng.create('修复 add 函数', batch_manifest=manifest)
            opened = next((ev['payload'] for ev in eng.session(sid).ledger.events if ev['type'] == 'session.opened'))
            self.assertEqual(opened['batch_manifest_entries'], 2)
            self.assertEqual(len(opened['batch_manifest_sha16']), 16)

    def test_exec_audited_only_at_terminal_and_idempotent(self):
        install_keyring(self)
        '批 23（V6）：挂起判 INCOMPLETE；重复推进不重复记；验收读最后一条。'
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数')
            audited = [ev for ev in eng.session(sid).ledger.events if ev['type'] == 'exec.audited']
            self.assertEqual(len(audited), 1)
            self.assertEqual(audited[0]['payload']['verdict'], 'INCOMPLETE')
            eng.advance(sid)
            eng.advance(sid)
            audited = [ev for ev in eng.session(sid).ledger.events if ev['type'] == 'exec.audited']
            self.assertEqual(len(audited), 1, '同一终局不许重复记（幂等键 sid+terminal_t）')
            st = eng.state(sid)
            eng.approve(sid, st['pending']['approval_id'], 'moc', '签', auth=sign_for(eng.session(sid).ledger, st['pending']['approval_id'], 'moc'))
            audited = [ev for ev in eng.session(sid).ledger.events if ev['type'] == 'exec.audited']
            self.assertEqual(len(audited), 2, '终局变化要留新记录（旧记录不可改）')
            self.assertEqual(audited[-1]['payload']['verdict'], 'PASS')
            self.assertEqual(eng.state(sid)['done'], 'completed')

    def test_verify_failure_blocks_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            repo = _make_repo(tmp, expect=6)
            base = _git(repo, 'rev-parse', 'HEAD')
            eng = _engine(tmp, repo)
            sid = eng.create('修复 add 函数', arm='C')
            st = eng.state(sid)
            self.assertEqual(st['done'], 'failed')
            self.assertEqual(st['gate']['verdict'], 'fail')
            work = eng.session(sid).work
            self.assertEqual(_git(work, 'rev-parse', 'HEAD'), base, '验收不过不许提交')

class Negative(unittest.TestCase):

    def test_push_is_not_registered(self):
        self.assertNotIn('git_push', PLATES)
        with tempfile.TemporaryDirectory() as tmp:
            gw, _ = _gateway(Path(tmp))
            with self.assertRaises(Reject) as ctx:
                gw.invoke('writer', 'git_push', {})
            self.assertEqual(ctx.exception.rule, 'AGT-02')

    def test_device_error_is_returned_not_fatal(self):
        """文件不存在这类设备错要回给模型让它重试，不能一棍子打死整个任务。"""
        with tempfile.TemporaryDirectory() as tmp:
            gw, ledger = _gateway(Path(tmp))
            result = gw.invoke('writer', 'read_file', {'path': 'nope.py'})
            self.assertTrue(result.get('rejected'))
            self.assertIn('不是文件', result['error'])
            self.assertTrue(any((e['type'] == 'tool.rejected' for e in ledger.events)))

    def test_writer_cannot_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw, _ = _gateway(Path(tmp))
            with self.assertRaises(Reject) as ctx:
                gw.invoke('writer', 'git_commit', {'message': 'x', 'tree': 'y'})
            self.assertEqual(ctx.exception.rule, 'AGT-02')

    def test_self_verification_blocked_in_full_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw, _ = _gateway(Path(tmp))
            with self.assertRaises(Reject) as ctx:
                gw.record_evidence('writer', 'tests_pass', 'pass', 'writer', [])
            self.assertEqual(ctx.exception.rule, 'EVI-02')

    def test_self_verification_allowed_in_arm_b(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw, _ = _gateway(Path(tmp), allow_self_verify=True)
            eid = gw.record_evidence('writer', 'tests_pass', 'pass', 'writer', [])
            self.assertTrue(eid.startswith('ev:'))

    def test_budget_exceeded(self):
        with tempfile.TemporaryDirectory() as tmp:
            agents = dict(AGENTS)
            agents['writer'] = dict(AGENTS['writer'], budget={'calls': 1, 'tokens': 1000})
            gw, _ = _gateway(Path(tmp), agents)
            gw.invoke('writer', 'read_file', {'path': 'calc.py'})
            with self.assertRaises(Reject) as ctx:
                gw.invoke('writer', 'read_file', {'path': 'calc.py'})
            self.assertEqual(ctx.exception.rule, 'AGT-06')

    def test_commit_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw, _ = _gateway(Path(tmp))
            with self.assertRaises(ApprovalRequired):
                gw.invoke('applier', 'git_commit', {'message': 'x', 'tree': 'y'})

    def test_approval_binds_tree(self):
        install_keyring(self)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', arm='D')
            st = eng.state(sid)
            aid = st['pending']['approval_id']
            eng.approve(sid, aid, 'moc', '批这一版', resume=False, auth=sign_for(eng.session(sid).ledger, aid, 'moc'))
            work = eng.session(sid).work
            (work / 'calc.py').write_text('def add(a, b):\n    return a * b\n', encoding='utf-8')
            eng.advance(sid)
            st = eng.state(sid)
            self.assertIsNotNone(st['pending'])
            self.assertNotEqual(st['pending']['approval_id'], aid, '换了树就得重新签')

    def test_ledger_tamper_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', arm='C')
            path = eng.session(sid).dir / 'ledger.ndjson'
            lines = path.read_text(encoding='utf-8').splitlines()
            ev = json.loads(lines[3])
            ev['payload']['actor'] = 'hacker'
            lines[3] = canonical_json(ev)
            path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            with self.assertRaises(LedgerError):
                eng.state(sid)

    def test_artifact_tamper_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', arm='C', ctx=True)
            self.assertTrue(eng.replay(sid)['ok'])
            s = eng.session(sid)
            ev = next((e for e in s.ledger.events if e['type'] == 'tool.returned'))
            art = s.dir / 'artifacts' / f"{ev['payload']['out_hash']}.json"
            art.write_text(art.read_text(encoding='utf-8').replace('calc', 'c4lc'), encoding='utf-8')
            self.assertFalse(eng.replay(sid)['ok'])

    def test_plan_cycle_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / 'plan.toml'
            plan.write_text("[plan.bad]\n[[plan.bad.step]]\nid='a'\nagent='writer'\nneeds=['b']\n[[plan.bad.step]]\nid='b'\nagent='writer'\nneeds=['a']\n", encoding='utf-8')
            agents = load_agents(_wake.path_join('runtime_config', 'agents.toml'))
            with self.assertRaises(PolicyError):
                load_plan(plan, agents)

class ProviderPort(unittest.TestCase):

    def test_tool_call_mapping(self):
        seen = {}

        def fake(url, headers, payload, timeout=120):
            seen.update({'url': url, 'headers': headers, 'payload': payload})
            return {'choices': [{'message': {'tool_calls': [{'function': {'name': 'read_file', 'arguments': '{"path": "calc.py"}'}}]}}], 'usage': {'total_tokens': 42}}
        provider = OpenAICompatible('http://x/v1', 'k', 'm', transport=fake)
        resp = provider.complete({'agent': 'writer', 'charter': 'c', 'task': 't', 'history': [], 'tools': ['read_file']})
        self.assertEqual(seen['url'], 'http://x/v1/chat/completions')
        self.assertEqual(seen['headers']['Authorization'], 'Bearer k')
        self.assertEqual(seen['payload']['model'], 'm')
        self.assertIn('tools', seen['payload'])
        self.assertEqual(resp['action'], 'tool')
        self.assertEqual(resp['tool'], 'read_file')
        self.assertEqual(resp['args']['path'], 'calc.py')
        self.assertEqual(resp['usage']['tokens'], 42)

    def test_final_mapping(self):

        def fake(url, headers, payload, timeout=120):
            return {'choices': [{'message': {'content': 'done'}}], 'usage': {'total_tokens': 10}}
        provider = OpenAICompatible('http://x/v1', 'k', 'm', transport=fake)
        resp = provider.complete({'agent': 'w', 'charter': 'c', 'task': 't', 'history': [], 'tools': []})
        self.assertEqual(resp['action'], 'final')
        self.assertEqual(resp['text'], 'done')

    def test_empty_tools_omitted(self):
        seen = {}

        def fake(url, headers, payload, timeout=120):
            seen.update(payload)
            return {'choices': [{'message': {'content': 'ok'}}]}
        provider = OpenAICompatible('http://x/v1', 'k', 'm', transport=fake)
        provider.complete({'agent': 'w', 'charter': 'c', 'task': 't', 'history': [], 'tools': []})
        self.assertNotIn('tools', seen)

class EngineGuards(unittest.TestCase):

    def test_empty_task_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / 'run')
            with self.assertRaises(EngineError):
                eng.create('   ')

    def test_unknown_plan_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / 'run')
            with self.assertRaises(EngineError):
                eng.create('修 bug', plan_id='nope')

    def test_arm_a_not_in_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            eng = Engine(Path(tmp) / 'run')
            with self.assertRaises(EngineError):
                eng.create('修 bug', arm='A')

def _rewrite_ledger(session, mutate):
    """按原序重放账本并落回盘（只供负例夹具改写单条事件，哈希链自动重算）。"""
    path = session.dir / 'ledger.ndjson'
    events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    tmp = session.dir / 'ledger.rewrite'
    tmp.unlink(missing_ok=True)
    led = Ledger(tmp)
    for ev in events:
        new = mutate(ev)
        if new is None:
            continue
        led.append(new['type'], new['payload'])
    tmp.replace(path)

class ContextLedger(unittest.TestCase):
    """上下文入账（RUL context-ledger）：正例一条链，负例五型各红一次。"""

    def _session(self, tmp, tokens_cap: int | None=None):
        eng = _engine(tmp, _make_repo(tmp))
        if tokens_cap is not None:
            for agent in eng.agents.values():
                agent['budget']['tokens'] = int(tokens_cap)
        sid = eng.create('修复 add 函数', arm='C', ctx=True)
        return (eng, eng.session(sid))

    def test_ctx_events_pair_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ctx_evs = [e for e in sess.ledger.events if e['type'] == 'context.assembled']
            reqs = [e for e in sess.ledger.events if e['type'] == 'model.requested']
            self.assertTrue(ctx_evs and len(ctx_evs) == len(reqs))
            for ev in reqs:
                self.assertTrue(ev['payload']['ctx_version'].startswith('ctx:'))
                self.assertTrue(ev['payload']['ctx_ref'])
            blob = sess.artifacts.get(ctx_evs[0]['payload']['ctx_ref'])
            self.assertEqual(blob['ctx_version'], ctx_evs[0]['payload']['ctx_version'])
            spend = sum((e['payload']['input_tokens'] for e in reqs)) + sum((e['payload']['output_tokens'] for e in sess.ledger.events if e['type'] == 'model.responded'))
            self.assertGreater(spend, 0)
            self.assertTrue(eng.replay(sess.dir.name)['ok'])

    def test_default_arm_without_ctx_not_applicable(self):
        """批 4A：显式关 ctx 落 `ctx_schema="none"`——装配面「不适用」判绿。

        与「缺 ctx_schema」分开：故意不用（none）＝有声明、绿；
        记录被抹（缺字段）＝判不了、红。旧口径「零 ctx 痕迹必红」本测试已迁移。
        装配默认开批（2026-11-15 用户裁定「默认应该开」）后，**缺省已翻为 ctx@2**
        （计划册 ctx_default=true，另见 test_ctx_default）——本考题改钉显式关的面
        （create(ctx=False)／CLI --no-ctx 同形）：关了也必须留声明。
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng = _engine(tmp, _make_repo(tmp))
            sid = eng.create('修复 add 函数', arm='C', ctx=False)
            sess = eng.session(sid)
            self.assertEqual(sess.ledger.events[0]['payload'].get('ctx_schema'), 'none', '显式关 ctx 也必须留下开工声明')
            self.assertFalse(any((e['type'] == 'context.assembled' for e in sess.ledger.events)))
            res = eng.replay(sid)
            self.assertTrue(res['ok'], res['problems'])
            self.assertFalse(res['ctx_applicable'])
            self.assertIn('不适用（本单未启用上下文）', res['ctx_note'])

    def test_missing_ctx_event_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            dropped = {'done': False}

            def mutate(ev):
                if ev['type'] == 'context.assembled' and (not dropped['done']):
                    dropped['done'] = True
                    return None
                return ev
            _rewrite_ledger(sess, mutate)
            res = eng.replay(sess.dir.name)
            self.assertFalse(res['ok'])
            self.assertTrue(any(('无配对' in x for x in res['problems'])), res['problems'])

    def test_ctx_ref_tamper_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            sess.artifacts.put

            def mutate(ev):
                if ev['type'] == 'context.assembled':
                    ev = json.loads(json.dumps(ev))
                    ev['payload']['ctx_ref'] = '0' * 16
                    return ev
                return ev
            _rewrite_ledger(sess, mutate)
            res = eng.replay(sess.dir.name)
            self.assertFalse(res['ok'])
            self.assertTrue(any(('ctx_ref' in x for x in res['problems'])), res['problems'])

    def test_undeclared_kind_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = next((e for e in sess.ledger.events if e['type'] == 'context.assembled'))
            blob = sess.artifacts.get(ev['payload']['ctx_ref'])
            blob['sections'][0]['kind'] = 'mystery'
            new_ref = sess.artifacts.put(blob)
            key = (ev['payload']['actor'], ev['payload']['turn'])

            def mutate(e):
                if e['type'] == 'context.assembled' and (e['payload'].get('actor'), e['payload'].get('turn')) == key:
                    e = json.loads(json.dumps(e))
                    e['payload']['ctx_ref'] = new_ref
                return e
            _rewrite_ledger(sess, mutate)
            res = eng.replay(sess.dir.name)
            self.assertFalse(res['ok'])
            self.assertTrue(any(('未在注册表声明' in x for x in res['problems'])), res['problems'])

    def test_drop_without_trace_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp)
            ev = next((e for e in sess.ledger.events if e['type'] == 'context.assembled'))
            blob = sess.artifacts.get(ev['payload']['ctx_ref'])
            blob['candidates'].append('ghost:section')
            new_ref = sess.artifacts.put(blob)
            key = (ev['payload']['actor'], ev['payload']['turn'])

            def mutate(e):
                if e['type'] == 'context.assembled' and (e['payload'].get('actor'), e['payload'].get('turn')) == key:
                    e = json.loads(json.dumps(e))
                    e['payload']['ctx_ref'] = new_ref
                return e
            _rewrite_ledger(sess, mutate)
            res = eng.replay(sess.dir.name)
            self.assertFalse(res['ok'])
            self.assertTrue(any(('既没装也没留痕' in x for x in res['problems'])), res['problems'])

    def test_pointer_conversion_and_failclosed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            art = Artifacts(tmp / 'artifacts')
            big = 'x' * 20000
            out_hash = art.put({'text': big})
            hist = [{'tool': 'read_file', 'args': {'path': 'big.txt'}, 'result': {'text': big}, 'out_hash': out_hash}]
            agent = {'id': 'writer', 'charter': '写手', 'tools': ['read_file'], 'budget': {'calls': 5, 'tokens': 5000, 'context_tokens': 2000}}
            built = ctxmod.assemble_for_turn(agent=agent, task='修 bug', history=hist, session='s', turn=0, step='investigate', artifacts_dir=tmp / 'artifacts', budget=2000)
            ptrs = [s for s in built['blob']['sections'] if s['mode'] == 'pointer']
            self.assertTrue(ptrs, built['blob']['sections'])
            self.assertLess(ptrs[0]['tokens'], 2000)
            self.assertTrue(built['request']['history'][0]['result']['pointer'].startswith('artifact:'))
            with self.assertRaises(ctxmod.ContextError):
                ctxmod.assemble_for_turn(agent={'id': 'w', 'charter': 'c', 'tools': [], 'budget': {'calls': 1, 'tokens': 10}}, task='t', history=[], session='s', turn=0, step='x', artifacts_dir=tmp / 'artifacts', budget=0)

    def test_duplicate_read_dedupes_and_long_result_pointers(self):
        """迁移回归：长结果转指针（预览逐字原文）、重复读同结果去重、短结果内联原文。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            art = Artifacts(tmp / 'artifacts')
            big = 'y' * 20000
            small = {'text': 'def add(a, b):\n    return a - b\n'}
            hb, hs = (art.put({'text': big}), art.put(small))
            hist = [{'tool': 'read_file', 'args': {'path': 'big.txt'}, 'result': {'text': big}, 'out_hash': hb}, {'tool': 'read_file', 'args': {'path': 'big.txt'}, 'result': {'text': big}, 'out_hash': hb}, {'tool': 'read_file', 'args': {'path': 'calc.py'}, 'result': small, 'out_hash': hs}]
            agent = {'id': 'writer', 'charter': '写手', 'tools': ['read_file'], 'budget': {'calls': 5, 'tokens': 5000, 'context_tokens': 4000}}
            built = ctxmod.assemble_for_turn(agent=agent, task='修 bug', history=hist, session='s', turn=1, step='investigate', artifacts_dir=tmp / 'artifacts', budget=4000)
            blob = built['blob']
            ptrs = [s for s in blob['sections'] if s['mode'] == 'pointer']
            self.assertEqual([p['id'] for p in ptrs], [f'tool:{hb[:8]}'])
            self.assertIn(ptrs[0]['id'], [d['id'] for d in blob['dropped'] if d['why'] == 'duplicate-identical'])
            self.assertEqual(built['request']['history'][2]['result'], small, '短结果须内联完整原文，不许压缩成占位串')
            self.assertTrue(blob['foreign_root'], '会话物件库在库根外，须显式标 foreign')

    def test_spend_recompute_red(self):
        """篡改账上估算 token → replay 判红（花费超 token 预算）。

        批㉚（2026-11-25 用户裁定「撤 token 钱包」）后，生产工牌的 tokens 档
        归 0＝该档不设 → **没有上限可比**，「花费超预算」这条审计对 0 档天然
        空洞（cap=0 不判）。本考题考的是**审计机制本身**，故给被测工牌钉一个
        正档上限（与册值解耦）；0 档的空洞另有一道考题（见下一条）。
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp, tokens_cap=12000)

            def mutate(ev):
                if ev['type'] == 'model.requested':
                    ev = json.loads(json.dumps(ev))
                    ev['payload']['input_tokens'] = 10 ** 6
                return ev
            _rewrite_ledger(sess, mutate)
            res = eng.replay(sess.dir.name)
            self.assertFalse(res['ok'])
            self.assertTrue(any(('超 token 预算' in x for x in res['problems'])), res['problems'])

    def test_spend_recompute_vacuous_under_zero_cap(self):
        """0 档（该档不设）下「花费超 token 预算」审计空洞——**如实记，不假装还查得出**。

        批㉚的连带面：撤掉 token 钱包＝撤掉了「拿上限比花费」这个比对对象。
        本条把这个后果钉在册面上（主编排据此决定要不要另立一单换个比对锚）。
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            eng, sess = self._session(tmp, tokens_cap=0)

            def mutate(ev):
                if ev['type'] == 'model.requested':
                    ev = json.loads(json.dumps(ev))
                    ev['payload']['input_tokens'] = 10 ** 6
                return ev
            _rewrite_ledger(sess, mutate)
            res = eng.replay(sess.dir.name)
            self.assertTrue(res['ok'], res['problems'])
            self.assertFalse([x for x in res['problems'] if '超 token 预算' in x], res['problems'])
class RetrievalPins(unittest.TestCase):
    """检索行为钉（RET-01／RET-02／RET-04／RET-05／RET-06／RET-07）。

    每条法条一组机械判据（正负兼有），落在本 pin 面供执法登记册对表：
      * RET-01 检索单元闭形：search／symbol_search 命中行带 path／line_span／file_sha／sha，
        且 file_sha＝整文件 sha16、sha＝原行（含缩进）sha16、行文对得上原文；
      * RET-02 查询规范形：canon_query 幂等＋空白折叠；非法正则显式退形 literal；
      * RET-04 排序确定：score_rows 同分按 url／title／snippet_sha16 升序且与输入顺序无关，
        devices.search 同一临时树连跑两次逐项相同；
      * RET-05 工具截断留痕：search／glob_paths／symbol_search 截断时 total／count／
        omitted／truncated 如实；
      * RET-06 单元唯一：同一 URL（归一后相同）在一次返回里只留首次一条；
      * RET-07 索引可重渲：临时卷 render_index 两次同指纹、verify_index 干净卷 ok、
        手改 docs.title 即 actual≠rendered、卷落在临时仓内即 ok=False。

    全部离线：临时目录夹具＋假 transport＋临时索引卷；不联网、不调真模型、不读密钥、
    不碰生产页根、不碰 records/。只钉机械面，不放宽断言、不表达实现偏差。
    """

    ENV_KEYS = ('SIH_SEARCH_URL', 'SIH_SEARCH_BACKEND', 'SIH_SEARCH_RERANK')

    def setUp(self):
        import os
        self._saved = {key: os.environ.get(key) for key in self.ENV_KEYS}
        for key in self.ENV_KEYS:
            os.environ.pop(key, None)
        os.environ['SIH_SEARCH_URL'] = 'http://localhost:8080'
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        import os
        self._tmp.cleanup()
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def test_ret01_search_unit_carries_closed_form_fields(self):
        """RET-01：search 命中行四元组齐，file_sha＝整文件指纹、sha＝原行（含缩进）指纹。"""
        from sihruntime.canon import sha16
        from sihruntime.devices import search
        src = 'def add(a, b):\n    needle_marker = 1\n    return a + b\n'
        self._write('pkg/unit.py', src)
        raw = '    needle_marker = 1'
        out = search(self.root, 'needle_marker')
        self.assertEqual(out['count'], 1)
        row = out['matches'][0]
        for key in ('path', 'line_span', 'file_sha', 'sha'):
            self.assertIn(key, row)
        self.assertEqual(row['path'], 'pkg/unit.py')
        self.assertEqual(row['file_sha'], sha16(src), 'file_sha 须是整文件 UTF-8 文本的 sha16')
        self.assertEqual(row['sha'], sha16(raw), 'sha 须是原行（保缩进、不含行尾换行）的 sha16')
        self.assertNotEqual(row['sha'], sha16(raw.strip()), 'sha 不许退化成去缩进行文的指纹')
        self.assertEqual(row['text'], raw.strip(), 'text 对得上原文该行')
        span = row['line_span']
        self.assertEqual(span, {'start': 2, 'end': 2})
        self.assertLessEqual(span['start'], row['line'], 'line_span 闭区间须含该行')
        self.assertGreaterEqual(span['end'], row['line'], 'line_span 闭区间须含该行')

    def test_ret01_symbol_search_unit_carries_closed_form_fields(self):
        """RET-01：symbol_search 命中行四元组齐，line_text／sha 对得上源文件该行原文。"""
        from sihruntime.canon import sha16
        from sihruntime.devices import symbol_search
        src = 'class Widget:\n    def beta(self):\n        return 1\n'
        raw = '    def beta(self):'
        self._write('pkg/syms.py', src)
        out = symbol_search(self.root, 'beta', kind='def')
        self.assertGreaterEqual(out['count'], 1)
        row = out['results'][0]
        for key in ('path', 'line_span', 'file_sha', 'sha'):
            self.assertIn(key, row)
        self.assertEqual(row['path'], 'pkg/syms.py')
        self.assertEqual(row['file_sha'], sha16(src))
        self.assertEqual(row['sha'], sha16(raw))
        self.assertNotEqual(row['sha'], sha16(raw.strip()))
        self.assertEqual(row['line_text'], raw.strip())
        span = row['line_span']
        self.assertEqual(span, {'start': 2, 'end': 2})
        self.assertLessEqual(span['start'], row['lineno'])
        self.assertGreaterEqual(span['end'], row['lineno'])

    def test_ret02_canon_query_is_idempotent_and_folds_whitespace(self):
        """RET-02：canon_query 连跑两次相同；空白（含全角空格）折叠成单空格。"""
        from sihruntime import search_backends
        once = search_backends.canon_query('  alpha \t\n  beta   gamma  ')
        self.assertEqual(once, 'alpha beta gamma')
        for text in ('  alpha   beta  ', '检索　模型\t书', '   ', '', 'Hello   WORLD'):
            first = search_backends.canon_query(text)
            second = search_backends.canon_query(first)
            self.assertEqual(second, first, text)
        self.assertEqual(search_backends.canon_query('检索　模型\t书'), '检索 模型 书')
        self.assertEqual(search_backends.canon_query('   '), '')
        self.assertEqual(search_backends.canon_query('Hello   WORLD'), 'Hello WORLD', '不许改写大小写')

    def test_ret02_search_declares_regex_and_literal_fallback(self):
        """RET-02：合法正则 form=regex／fallback=False；非法正则退形 literal／fallback=True 且仍按字面命中。"""
        from sihruntime.devices import search
        self._write('a.py', 'def alpha():\n    return 1\n')
        self._write('b.py', 'items = [1, 2]\n')
        good = search(self.root, r'def \w+')
        self.assertEqual(good['form'], 'regex')
        self.assertIs(good['fallback'], False)
        self.assertTrue(good['matches'], '合法正则须按正则命中')
        bad = search(self.root, '[')
        self.assertEqual(bad['form'], 'literal', '非法正则必须显式声明退成字面')
        self.assertIs(bad['fallback'], True)
        self.assertTrue(bad['matches'], '退回字面后仍须按子串命中')
        self.assertIn('[', bad['matches'][0]['text'])

    def test_ret04_score_rows_tie_break_is_deterministic(self):
        """RET-04：score_rows 同分按 url／title／snippet_sha16 升序，且与输入顺序无关。"""
        from sihruntime import search_backends
        from sihruntime.canon import sha16

        def row(title, url, snippet):
            return {'title': title, 'url': url, 'snippet': snippet,
                    'published': None, 'engine': 't', 'snippet_sha16': sha16(snippet)}
        a = row('same', 'https://a.example/1', 'same snip')
        b = row('same', 'https://b.example/2', 'same snip')
        left = search_backends.score_rows('zzz', [dict(b), dict(a)])
        right = search_backends.score_rows('zzz', [dict(a), dict(b)])
        self.assertEqual(left[0]['rerank_score'], left[1]['rerank_score'], '两条须真同分')
        self.assertEqual([r['url'] for r in left], ['https://a.example/1', 'https://b.example/2'])
        self.assertEqual([r['url'] for r in left], [r['url'] for r in right], '顺序与输入无关')
        t_alpha = row('alpha', 'https://t.example/x', 'same snip')
        t_beta = row('beta', 'https://t.example/x', 'same snip')
        for rows in ([dict(t_beta), dict(t_alpha)], [dict(t_alpha), dict(t_beta)]):
            out = search_backends.score_rows('zzz', rows)
            self.assertEqual([r['title'] for r in out], ['alpha', 'beta'], '同 url 同分按 title 升序')
        s_a = row('same', 'https://t.example/x', 'snip A')
        s_b = row('same', 'https://t.example/x', 'snip B')
        expected = sorted([s_a['snippet_sha16'], s_b['snippet_sha16']])
        for rows in ([dict(s_b), dict(s_a)], [dict(s_a), dict(s_b)]):
            out = search_backends.score_rows('zzz', rows)
            self.assertEqual([r['snippet_sha16'] for r in out], expected, '同 url／title 同分按 snippet_sha16 升序')

    def test_ret04_devices_search_is_stable_on_same_tree(self):
        """RET-04：同一临时树连跑两次 search，返回面逐项相同（不随遍历顺序漂）。"""
        import json
        from sihruntime.devices import search
        for i in range(3):
            self._write(f'd{i}.py', f'needle_marker = {i}\n')
        first = search(self.root, 'needle_marker')
        second = search(self.root, 'needle_marker')
        self.assertEqual(json.dumps(first, sort_keys=True, ensure_ascii=False),
                         json.dumps(second, sort_keys=True, ensure_ascii=False))
        self.assertEqual([r['path'] for r in first['matches']],
                         sorted(r['path'] for r in second['matches']))

    def test_ret05_search_truncation_leaves_trace(self):
        """RET-05：search 超 20 命中时 total＞count、truncated=True、count==len(matches)。"""
        from sihruntime.devices import search
        for i in range(25):
            self._write(f'f{i:02d}.py', f'value = {i}  # needle_marker\n')
        out = search(self.root, 'needle_marker')
        self.assertGreater(out['total'], out['count'], 'total＝全部命中数，须大于返回条数')
        self.assertEqual(out['count'], 20)
        self.assertIs(out['truncated'], True)
        self.assertEqual(out['count'], len(out['matches']))

    def test_ret05_glob_paths_limit_leaves_trace(self):
        """RET-05：glob_paths 带 limit 截断时 total／count／omitted／truncated 如实。"""
        from sihruntime.devices import glob_paths
        for i in range(5):
            self._write(f'g{i}.py', 'x\n')
        out = glob_paths(self.root, '**/*.py', limit=2)
        self.assertEqual(out['total'], 5, 'total＝截断前总数')
        self.assertEqual(out['count'], 2)
        self.assertEqual(out['omitted'], out['total'] - out['count'], 'omitted＝丢掉的条数')
        self.assertIs(out['truncated'], True)
        self.assertEqual(out['limit'], 2)
        self.assertEqual(out['count'], len(out['paths']))

    def test_ret05_symbol_search_k_truncation_leaves_trace(self):
        """RET-05：symbol_search 带 k=1 截断时 total＞count、truncated=True。"""
        from sihruntime.devices import symbol_search
        self._write('syms.py', 'def alpha():\n    return 1\n\ndef alphabet():\n    return 2\n\ndef myalpha():\n    return 3\n')
        out = symbol_search(self.root, 'alpha', kind='def', k=1)
        self.assertEqual(out['count'], 1)
        self.assertGreater(out['total'], out['count'])
        self.assertIs(out['truncated'], True)
        self.assertEqual(out['count'], len(out['results']))

    def test_ret06_search_keeps_one_unit_per_url(self):
        """RET-06：假 transport 回重复 URL（大小写／utm／fragment 归一后同一单元）只留首次一条，dropped_duplicates 如实。"""
        import json
        from sihruntime import search_backends, webindex
        rows = [
            {'title': 'first', 'url': 'https://x.example/a', 'content': 's1', 'publishedDate': '2026-11-01'},
            {'title': 'case', 'url': 'https://X.Example/a#frag', 'content': 's2', 'publishedDate': '2026-11-01'},
            {'title': 'utm', 'url': 'https://x.example/a?utm_source=t', 'content': 's3', 'publishedDate': '2026-11-01'},
            {'title': 'other', 'url': 'https://x.example/b', 'content': 's4', 'publishedDate': '2026-11-01'},
        ]

        def transport(method, url, headers=None, body=None, timeout=None):
            return {'status': 200, 'headers': {'Content-Type': 'application/json'},
                    'body': json.dumps({'results': rows}).encode('utf-8')}
        out = search_backends.search('alpha', k=8, backend='searxng', transport=transport)
        self.assertEqual([r['url'] for r in out['results']],
                         ['https://x.example/a', 'https://x.example/b'])
        self.assertEqual(out['results'][0]['title'], 'first', '须保留首次出现那条')
        self.assertEqual(out['count'], 2)
        self.assertEqual(out['dropped_duplicates'], 2, '丢掉的两条须如实记账')
        keys = [webindex.normalize_url(r['url']) for r in out['results']]
        self.assertEqual(len(keys), len(set(keys)), '同一次返回里同一单元只留一条')

    def _build_volume(self, db: Path) -> Path:
        """RET-07 夹具：临时卷直接走 _connect／_index_doc／rebuild_terms 落语料（不抓网）。"""
        from sihruntime import webindex
        from sihruntime.canon import sha16
        docs = [('https://pin.example/a', '合同与刑法',
                 '本合同自签订之日起生效。刑法第二百六十四条规定盗窃罪的量刑。'),
                ('https://pin.example/b', '算法说明',
                 'graph traversal algorithm and quick_sort implementation notes。')]
        conn, _path = webindex._connect(db, tokenizer='unicode61')
        try:
            with conn:
                for url, title, body in docs:
                    webindex._index_doc(conn, 1, url, title, body,
                                        sha16(f'{title}\n{body}'),
                                        '2026-01-01T00:00:00Z')
        finally:
            conn.close()
        webindex.rebuild_terms(db)
        return db

    def test_ret07_render_index_is_idempotent_and_clean_volume_verifies(self):
        """RET-07：同一临时卷 render_index 两次同指纹；干净卷 verify_index 判一致。"""
        from sihruntime import webindex
        db = self._build_volume(self.root / 'webindex-pin.sqlite')
        first = webindex.render_index(db)
        second = webindex.render_index(db)
        self.assertEqual(first['render_sha16'], second['render_sha16'], '重渲须幂等：两次同指纹')
        self.assertEqual(first['docs'], 2)
        self.assertGreater(first['fts_terms'], 0)
        report = webindex.verify_index(db)
        self.assertIs(report['ok'], True)
        self.assertIs(report['in_repo'], False, '临时卷在仓外')
        self.assertEqual(report['actual_sha16'], first['render_sha16'])

    def test_ret07_hand_edited_title_mismatches_render(self):
        """RET-07：手改 docs.title 后 verify_index 判不一致（ok=False、actual≠rendered）。"""
        import sqlite3
        from sihruntime import webindex
        db = self._build_volume(self.root / 'webindex-edit.sqlite')
        before = webindex.render_index(db)
        conn = sqlite3.connect(str(db))
        try:
            with conn:
                conn.execute('UPDATE docs SET title=? WHERE url=?',
                             ('手改标题（hand edited）', 'https://pin.example/a'))
        finally:
            conn.close()
        report = webindex.verify_index(db)
        self.assertIs(report['ok'], False)
        self.assertNotEqual(report['actual_sha16'], report['rendered_sha16'])
        self.assertNotEqual(report['actual_sha16'], before['render_sha16'])

    def test_ret07_volume_inside_repo_is_not_ok(self):
        """RET-07：卷路径落在（临时）仓内即 in_repo=True、ok=False，虽 actual==rendered。"""
        from sihruntime import webindex
        repo = self.root / 'fake-repo'
        repo.mkdir()
        (repo / '.git').mkdir()
        db = self._build_volume(repo / 'webindex.sqlite')
        report = webindex.verify_index(db)
        self.assertIs(report['in_repo'], True)
        self.assertEqual(report['in_repo_root'], str(repo.resolve()))
        self.assertIs(report['ok'], False)
        self.assertEqual(report['actual_sha16'], report['rendered_sha16'])


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
