"""L1 事件闭集扫描器（只读）：可达事件型 − 活跑白名单 == 0。

为什么放在 `runtime/tests/`（而不是 `py/`）：
  - 被扫对象和闭集常量 `exec_audit.EXEC2_EVENT_TYPES` 都属 runtime 包；
  - `unittest discover -s tests` 自动收本件，不新增门禁装配面（不碰 py/gates.py
    的 CLI 注册表——那是法源／命令子系统），符合「只登记＋扫描＋测试」的边界；
  - 本件同时是可直跑的只读盘点脚本：末行一行 JSON，退出码 0＝绿、1＝红。

扫描面（R3-FINAL 待签 #4）：
  一 **字面量**：全仓 `ledger.append("...")`（大小写敏感；`py/tide_poc.py` 的
     `LEDGER` 是另一套普通列表账本，自带 `EVENT_TYPES` 闭集，不归本扫描器管）；
  二 **动态追加**：`ledger.append(<变量>, …)` 这类点必须先在
     `exec_audit.DYNAMIC_LEDGER_SITES` 登记（键＝`<相对路径>::<函数>`），
     未登记即红；登记了但代码里找不到该点也红（防表烂掉）。
  三 断言：`reachable − EXEC2_EVENT_TYPES == 0`；白名单里「预留无产出」的
     三型（RESERVED_EVENT_TYPES）单列点名，不当作漏登。

用法：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

已知边界（写清不扩）：只认直接 `…ledger.append` 调用；若将来出现
`lg = s.ledger; lg.append(…)` 这类别名转发，扫描器看不见——落码时按动态点登记，
或在评审中单列（本轮代码无此形态）。
"""
from __future__ import annotations
import desk_wake as _wake
import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from sihruntime import devices as dev
from sihruntime.exec_audit import DYNAMIC_LEDGER_SITES, EXEC2_EVENT_TYPES, RESERVED_EVENT_TYPES
from _event_closure import BATCH_TYPES, REPO, scan_repository






def check(root: Path | str=REPO, whitelist=None, dynamic_sites=None) -> dict:
    """L1 判决：可达事件型 − 白名单 ＝ 空，且动态点全部登记。"""
    whitelist = set(EXEC2_EVENT_TYPES if whitelist is None else whitelist)
    dynamic_sites = dict(DYNAMIC_LEDGER_SITES if dynamic_sites is None else dynamic_sites)
    scan = scan_repository(root)
    problems: list[str] = []
    reachable = set(scan['literals'])
    sites = sorted({row['site'] for row in scan['dynamic']})
    for site in sites:
        if site not in dynamic_sites:
            rows = [r for r in scan['dynamic'] if r['site'] == site]
            where = ', '.join((f"{r['file']}:{r['lineno']}（{r['expr']}）" for r in rows))
            problems.append(f'未登记动态 append 点：{site} @ {where}——先登记 DYNAMIC_LEDGER_SITES 再落码')
        else:
            reachable |= set(dynamic_sites[site])
    for site in sorted(dynamic_sites):
        if site not in sites:
            problems.append(f'DYNAMIC_LEDGER_SITES 登记了不存在的点：{site}（表已烂）')
    missing = sorted(reachable - whitelist)
    if missing:
        producers = []
        for type_ in missing:
            where = sorted(set(scan['literals'].get(type_, [])))
            if not where:
                where = [s for s, types in dynamic_sites.items() if type_ in types]
            producers.append(f"{type_} ← {', '.join(where) or '动态表'}")
        problems.append(f'可达事件型未登记（{len(missing)} 型）：' + '；'.join(producers))
    reserved_all = sorted(whitelist - reachable)
    lost_reserved = sorted(RESERVED_EVENT_TYPES - whitelist)
    if lost_reserved:
        problems.append(f'预留事件型被删出白名单：{lost_reserved}')
    produced_reserved = sorted(RESERVED_EVENT_TYPES & reachable)
    if produced_reserved:
        problems.append(f'预留事件型已有生产者，请从 RESERVED_EVENT_TYPES 移除：{produced_reserved}')
    return {'ok': not problems, 'root': str(Path(root).resolve()), 'files_scanned': scan['files'], 'reachable_n': len(reachable), 'whitelist_n': len(whitelist), 'missing': missing, 'dynamic_sites': sites, 'reserved': reserved_all, 'reserved_known': sorted(RESERVED_EVENT_TYPES & whitelist), 'declared_not_produced': sorted(set(reserved_all) - set(RESERVED_EVENT_TYPES)), 'problems': problems}

def _constant_from_text(text: str, name: str) -> set[str]:
    """从源码文本里读一个 set-of-str 常量（夹具用来做「删登记副本」）。"""
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    value = ast.literal_eval(node.value)
                    return set(value)
    raise AssertionError(f'源码里找不到常量 {name}')

def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()

def _make_repo(tmp: Path) -> Path:
    repo = tmp / 'repo'
    repo.mkdir()
    _git(repo, 'init', '-q', '-b', 'main')
    _git(repo, 'config', 'user.name', 'fixture')
    _git(repo, 'config', 'user.email', 'fixture@localhost')
    (repo / 'base.py').write_text('def base():\n    return 1\n', encoding='utf-8')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '-q', '-m', 'base')
    return repo

class _CaptureLedger:

    def __init__(self):
        self.types: list[str] = []

    def append(self, type_: str, payload: dict) -> dict:
        self.types.append(type_)
        return {'type': type_, 'payload': payload}

class EventClosureL1(unittest.TestCase):
    """L1 正反双向：真白名单绿；副本删 3 型即红并指名。"""

    def test_repository_is_green(self):
        result = check()
        self.assertTrue(result['ok'], result['problems'])
        self.assertEqual(result['missing'], [])
        self.assertEqual(result['reachable_n'], 59)

    def test_whitelist_is_63_after_g2_batch(self):
        self.assertEqual(len(EXEC2_EVENT_TYPES), 63)
        self.assertTrue(BATCH_TYPES <= EXEC2_EVENT_TYPES, sorted(BATCH_TYPES - EXEC2_EVENT_TYPES))
        self.assertTrue({'workorder.sealed', 'workorder.voided', 'batch.judged'} <= EXEC2_EVENT_TYPES)
        self.assertTrue({'guard.blocked', 'approval.batch_granted'} <= EXEC2_EVENT_TYPES)
        self.assertTrue({'model.request_started', 'model.request_finished', 'model.request_backoff', 'patch.testfile_blocked'} <= EXEC2_EVENT_TYPES)

    def test_reserved_three_named(self):
        result = check()
        self.assertEqual(result['reserved_known'], sorted({'approval.denied', 'approval.expired', 'plan.started'}))
        self.assertEqual(result['declared_not_produced'], ['patch.testfile_blocked'])
        self.assertFalse({'external.requested', 'external.called', 'intent.budget.exceeded', 'intent.compiled', 'intent.degraded', 'intent.reused'} & set(result['declared_not_produced']))

    def test_dynamic_site_must_be_registered(self):
        result = check(dynamic_sites={})
        self.assertFalse(result['ok'])
        joined = ' '.join(result['problems'])
        self.assertIn('runtime/sihruntime/devices.py::_worktree_log', joined)
        self.assertIn('devices.py:', joined)
        self.assertIn('（event）', joined)
        self.assertIn('DYNAMIC_LEDGER_SITES', joined)

    def test_copy_without_three_worktree_types_is_red(self):
        """夹具：把真文件抄成副本，删掉 3 型 worktree 登记 → 必红并指名。"""
        source = (_wake.path('runtime_sihruntime') / 'exec_audit.py').read_text(encoding='utf-8')
        removed = '    # `worktree.*` 3 型：devices 的 worktree_create／worktree_remove 动态落账。\n    "worktree.created", "worktree.removed", "worktree.force_removed",\n'
        self.assertIn(removed, source)
        copy = source.replace(removed, '')
        mutated = _constant_from_text(copy, 'EXEC2_EVENT_TYPES')
        self.assertEqual(len(mutated), 60)
        result = check(whitelist=mutated)
        self.assertFalse(result['ok'])
        self.assertEqual(result['missing'], ['worktree.created', 'worktree.force_removed', 'worktree.removed'])
        joined = ' '.join(result['problems'])
        for type_ in ('worktree.created', 'worktree.removed', 'worktree.force_removed'):
            self.assertIn(type_, joined)
            self.assertIn('devices.py::_worktree_log', joined)

    def test_real_whitelist_text_extracts_same_set(self):
        """同一夹具的另一半：不删 → 从真文本读出的白名单与导入常量同 → 绿。"""
        source = (_wake.path('runtime_sihruntime') / 'exec_audit.py').read_text(encoding='utf-8')
        parsed = _constant_from_text(source, 'EXEC2_EVENT_TYPES')
        self.assertEqual(parsed, set(EXEC2_EVENT_TYPES))
        self.assertTrue(check(whitelist=parsed)['ok'])

    def test_governance_structure_skip_but_mixed_scan_stays_red(self):
        """I1-only files skip structurally; mixed I1/runtime files still scan."""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / 'governance_only.py').write_text('from governance_ledger import Ledger\ndef f(ledger, request):\n    ledger.append(request)\n', encoding='utf-8')
            self.assertEqual(scan_repository(root)['dynamic'], [])
            self.assertTrue(check(root, dynamic_sites={})['ok'])
            (root / 'mixed.py').write_text('from governance_ledger import Ledger\nfrom sihruntime import exec_audit\ndef f(ledger, request, event):\n    ledger.append(request)\n    ledger.append(event)\n', encoding='utf-8')
            result = check(root, dynamic_sites={})
            self.assertFalse(result['ok'])
            self.assertIn('mixed.py::f', ' '.join(result['problems']))

    def test_worktree_fixture_captures_three_dynamic_names(self):
        """真调 worktree 三件，捕获 3 名，且 3 名都在动态允许表内。"""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            repo = _make_repo(tmp)
            cap = _CaptureLedger()
            created = dev.worktree_create(repo, 'cap1', ledger=cap)
            dev.worktree_remove(repo, created['path'], ledger=cap)
            dirty = dev.worktree_create(repo, 'cap2', ledger=cap)
            (Path(dirty['path']) / 'dirty.txt').write_text('x', encoding='utf-8')
            dev.worktree_remove(repo, dirty['path'], force=True, ledger=cap)
            for path in sorted(tmp.glob('sih-wt-*')):
                subprocess.run(['git', 'worktree', 'remove', '--force', str(path)], cwd=repo, capture_output=True, text=True)
        self.assertEqual(set(cap.types), {'worktree.created', 'worktree.removed', 'worktree.force_removed'})
        allowed = DYNAMIC_LEDGER_SITES['engine/runtime/sihruntime/devices.py::_worktree_log']
        self.assertTrue(set(cap.types) <= allowed)

def main() -> int:
    result = check()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result['ok'] else 1
if __name__ == '__main__':
    raise SystemExit(main())
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
