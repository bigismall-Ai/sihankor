"""共享夹具 `_selfhost_bridge`——自举桥考题的**共用夹具**（三家当夹具用）。

为什么有这一份：自举桥的地盘（夹具仓＋意图事件账＋环境变量帮手＋几档夹具工）
被 engine/runtime/tests 的三件当夹具用——搬后跨家 import 落空。规矩（R204／R209）：
**测试件不许 import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；自举桥的**用例**仍在
``tests/acceptance/runtime-sihruntime/test_selfhost_bridge.py``（用例不许搬家）。

取法：``import _selfhost_bridge as B``（裸名——夹具家本身在搜索路径上，见登记面
``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import hashlib
import os
import subprocess
from pathlib import Path
from sihruntime import workorder as womod
from sihruntime.engine import DEFAULT_TASKS
from sihruntime.providers import PROVIDERS
INTENT_OPENED = 'intent.hypothesis.opened'
INTENT_TRANSITIONED = 'intent.hypothesis.transitioned'

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()

def _seed_intents(path: Path) -> None:
    """造意图事件账（与 py/intent_events.py 同链式）：假设 h1 认准（state=C）。"""
    from sihruntime.canon import canonical_json
    rows = [(INTENT_OPENED, {'h': 'h1', 'kappa': '1/2', 'state': 'U'}), (INTENT_TRANSITIONED, {'h': 'h1', 'kappa': '1/2', 'state': 'C'})]
    prev = '0' * 16
    lines: list[str] = []
    for type_, payload in rows:
        body = canonical_json(payload)
        digest = hashlib.sha256((prev + '|' + type_ + '|' + body).encode('utf-8')).hexdigest()[:16]
        lines.append(canonical_json({'type': type_, 'payload': payload, 't': len(lines), 'prev': prev, 'hash': digest}))
        prev = digest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

def _repo(tmp: Path) -> Path:
    """夹具仓：带验证管线最小布景（runtime/tests＋py/gates.py 桩）＋两件被改件。"""
    repo = tmp / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q', '-b', 'main')
    _git(repo, 'config', 'user.name', 'fixture')
    _git(repo, 'config', 'user.email', 'fixture@localhost')
    (repo / '.gitignore').write_text('__pycache__/\n.pytest_cache/\n', encoding='utf-8')
    (repo / 'out.txt').write_text('old content\n', encoding='utf-8')
    (repo / 'old.txt').write_text('to be deleted\n', encoding='utf-8')
    (repo / 'runtime' / 'tests').mkdir(parents=True)
    (repo / 'runtime' / 'tests' / 'test_pipeline.py').write_text("import unittest\n\n\nclass TestPipeline(unittest.TestCase):\n    def test_green(self):\n        self.assertTrue(True)\n\n\nif __name__ == '__main__':\n    unittest.main()\n", encoding='utf-8')
    (repo / 'py').mkdir()
    (repo / 'py' / 'gates.py').write_text('print("gates ok")\nraise SystemExit(0)\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', '初始版本')
    return repo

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

def _prov(marker: str) -> str:
    """来源标记从政策件闭集现读（不抄字面量）。"""
    policy = womod.load_policy()
    return marker if marker in policy['provenance'] else str(policy['provenance'][0])

def _wo(cmds=None, targets=None, prov: str='user', h: str='h1') -> dict:
    """照政策件造合法封口形包线（P0-4 收口：钉现行法版＋子句表逐条对上 covers——
    夹具关心的是别的闸，覆盖表给最小合法形：每条命令一子句；
    sealed_hash＝除哈希自身外 canonical JSON 全文哈希）。"""
    policy = womod.load_policy()
    tv = womod.task_validity(policy)
    rows = [dict(r) for r in (cmds if cmds is not None else [{'cmd': 'true', 'provenance': _prov(prov)}])]
    if tv:
        for i, row in enumerate(rows, 1):
            row.setdefault(tv['covers_field'], [f'C{i}'])
    envelope = {'source_hyp': h, 'kappa_at_seal': 1.0, 'accept_cmds': rows, 'output_schema': {'targets': list(targets or [])}}
    if tv and rows:
        envelope[tv['clauses_field']] = [{tv['clause_id_field']: f'C{i}', 'text': f'夹具验收要求 {i}'} for i in range(1, len(rows) + 1)]
    if tv:
        envelope['policy_fp'] = policy['policy_version']
    envelope['sealed_hash'] = womod.envelope_sha16(envelope)
    return envelope

AGENTS = '[agent.builder]\ncharter = "施工工：写文件、present、task_done。"\nprovider = "{provider}"\nmodel = "demo"\ntools = ["write_file", "shell", "present", "task_done"]\nbudget = {{ calls = 30, tokens = 20000, context_tokens = 4000 }}\nmax_turns = {max_turns}\n\n[agent.writer]\ncharter = "占位写手（create 记端口三元组用）。"\nprovider = "{provider}"\nmodel = "demo"\ntools = ["read_file"]\nbudget = {{ calls = 2, tokens = 1000, context_tokens = 1000 }}\nmax_turns = 1\n'
PLAN = '[plan.recreate_loop]\ndescription = "自举二批夹具：构建工交付并收尾"\nprofile = "long_horizon_bugfix"\n{retry_line}\n\n[[plan.recreate_loop.step]]\nid = "build"\nagent = "builder"\nneeds = []\n'

def _register(name: str, cls) -> None:
    PROVIDERS.setdefault(name, cls)

def _tool(tool: str, args: dict) -> dict:
    return {'action': 'tool', 'tool': tool, 'args': args, 'unc': 0.0}

class _NeverDeliver:
    """夹具工（考题①）：落盘改动但全程不 present／task_done——轮尽撞 AGT-07。"""
    name = 'selfhost-never-deliver@1'

    def complete(self, request: dict) -> dict:
        history = request.get('history') or []
        written = [(h.get('args') or {}).get('path') for h in history if h.get('tool') == 'write_file']
        if 'deliver.txt' not in written:
            return _tool('write_file', {'path': 'deliver.txt', 'content': '货\n'})
        if 'notes.txt' not in written:
            return _tool('write_file', {'path': 'notes.txt', 'content': '账\n'})
        return _tool('shell', {'cmd': 'true'})
