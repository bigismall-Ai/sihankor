"""手册投影：预算册进指纹（pre-commit 续鲜批随钩子退役后留下的那半）。

钉三件事：
  一 budget-policy.toml 在册（FIXED_INPUTS＋input_files 实点）——inputs_sha 绑真实输入；
  二 改预算册一字，inputs_sha 必换（漏绑＝改册不换指纹的红，修复面盯死）;
  三 预算册经 budget_pointer 真进正文（改数即换投影——依赖是真的，不只是挂在册上）。

考法：投影与指纹用真 sihruntime.handbook 求值（夹具在临时目录现造，不碰仓内真件）。
钩子面（pre-commit）手册续鲜（2026-12-11 R36-M 恢复批回填，钩子经总台起 `python3 sih <设备>`）：
  四 钩子面手册续鲜步在位：门照跑在前，续鲜居尾；
  五 手册过期时，钩子重算并只暂存 generated/handbook/HANDBOOK.md（不扫别的脏面），门照过、提交继续；
  六 手册新鲜时，钩子对盘零动作（不重渲不暂存）；
  七 重算本身红（输入坏册）＝失败关闭拦下；门红照旧拦（续鲜不代门放行）。
原钉的「钩子先取页根（tools/ledger_page_root.sh）」两件**不成立**：该 sh 壳已随 36376f2a
删除、不复活（页根注入改住提交门设备 hookgate），故本件不再恢复那两例——归报告。
"""
from __future__ import annotations

import desk_wake as _wake
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath
REPO = _wake.project_dir(Path(__file__))
RUNTIME = _wake.path('engine_runtime')
from sihruntime import handbook
HOOK = _wake.path('file_py_hooks_pre_commit')
CAPABILITIES = '\n[capability.builder]\ncharter = "构建工（fixture）"\nprovider = "p"\nmodel = "m"\ntools = ["read_file"]\nbudget_pointer = "budget-policy:agent.builder"\nmax_turns = 3\n'
BUDGETPOL = '\n[meta]\nruling_date = "2026-12-01"\nruling_quotes = ["fixture 拍数，非真裁定。"]\ncalibration = "fixture 未校准"\nzero_semantics = "0＝不设（fixture 同口径）"\n\n[[agent]]\nname = "builder"\nbudget = { calls = 7, tokens = 70, context_tokens = 700 }\n'
PLAN = '\n[plan.p]\ndescription = "fixture 计划"\n\n[[plan.p.step]]\nid = "s"\ncapability = "builder"\nneeds = []\n'
TASKS = '\n[task.t]\ndescription = "fixture 任务"\nplan = "p"\nprofile = "bugfix"\ngate = "tests_pass"\n'
RENDER = '\n[[slot]]\nkind = "task"\nto = "user"\norder = 10\n'
CONTEXT = '\n[model]\nname = "context"\n\n[[formula]]\nfact_id = "CTX-01"\nsemantic_label = "上下文分节装配"\n'
BLOB = '\n[model]\nname = "blobstore"\n\n[[formula]]\nfact_id = "BLOB-01"\nsemantic_label = "往返恒等"\n'
SIGNPOL = '\n[packet]\nstore = "generated/model/signoff-packets"\n'
BANK = '\n[bank]\nid = "probe-bank"\n\n[run]\nmax_tokens = 1\nmax_rounds = 1\n\n[[question]]\nid = "probe/one"\nbook = "questions/probe.toml"\n'
QUESTION = '\n[question]\nid = "probe/one"\ncategory = "bugfix"\nenabled = true\n\n[question.source]\norigin = "self:probe"\n\n[question.env]\nform = "local-venv"\n'
POLICY_STUB = 'def canonical_capability(name: str) -> str:\n    """fixture 同形映射：能力面名原样返回。"""\n    return str(name)\n'
GATE_STUBS = (('signoff', 'stub-signoff'), ('lean-sketch', 'stub-lean'), ('tide-poc', 'stub-tide'), ('plate-map', 'stub-platec'), ('enforcement-registry', 'stub-enforcement'))
MARKERS = dict(GATE_STUBS)

def _stub_source(marker: str, code: int) -> str:
    return f"import sys\nopen('gate-log.txt', 'a', encoding='utf-8').write('{marker}\\n')\nprint('{marker}')\nsys.exit({code})\n"

# fixture 的 `sih`（仓根）：按设备名分派——handbook 走真投影，其余设备落 marker 并按
# stub-exits.json 退码。钩子按当前树一律 `python3 sih <设备> …`（核签那一步经账本正门
# `python3 sih ledger-launch --ticket <票> -- signoff check`），故替身必须站在总台位上，
# 并认得正门形：把 `--` 之后的设备名与参数原样转给分派。
STUB_SIH = """#!/usr/bin/env python3
import json, os
import sys as _sys
from pathlib import Path
MARKERS = %(markers)r
argv_all = _sys.argv[1:]
if argv_all[:1] == ["ledger-launch"]:
    # 钩子核签一步经账本正门起（2026-12-12 用户裁定「挂」后的形）：
    # `sih ledger-launch --ticket <票> -- <设备> …`——替身照正门形把 `--` 之后的
    # 设备名与参数原样转给下面的分派（票不参与分派）。
    argv_all = argv_all[argv_all.index("--") + 1:] if "--" in argv_all else []
name = argv_all[0] if argv_all else ""
if name == "handbook":
    # 照真实入口取位（R143.1 树锚前言）：自本件位置上行找 py/boot.py（唯一名锚）喂搜索
    # 路径，找不到即停——不手写位置段。
    for _cand in Path(__file__).resolve().parents:
        if (_cand / "py" / "boot.py").is_file():
            if str(_cand / "py") not in _sys.path:
                _sys.path.insert(0, str(_cand / "py"))
            _root = _cand
            break
    else:
        raise SystemExit("boot_not_found：fixture 未带总台登记面")
    import boot, desk_wake
    desk_wake.wake(project_dir=_root, paths=boot.paths(_root))
    _sys.path.insert(0, str(_root / "runtime"))
    from sihruntime import handbook
    argv = argv_all[1:]
    if argv and argv[0] == "handbook":   # 与 cli 同形：先吃掉子命令再进 handbook.main
        argv = argv[1:]
    _sys.exit(handbook.main(argv))
_sys.path.insert(0, str(Path.cwd()))
marker = MARKERS.get(name, "stub-" + name)
with open("gate-log.txt", "a", encoding="utf-8") as fh:
    fh.write(marker + "\\n")
print(marker)
exits = json.loads(os.environ.get("SIH_STUB_EXITS") or "{}")
_sys.exit(int(exits.get(name, 0)))
""" % {"markers": MARKERS}

def _write_inputs(root: Path) -> None:
    import _face
    _face.stage_host_face(root)
    files = {_wake.rel('runtime_config', 'capabilities.toml'): CAPABILITIES, _wake.rel('runtime_config', 'plan.toml'): PLAN, _wake.rel('runtime_config', 'tasks.toml'): TASKS, _wake.rel('runtime_config', 'render_policy.toml'): RENDER, _wake.rel('core_mathematical_model', 'context.toml'): CONTEXT, _wake.rel('core_mathematical_model', 'blobstore.toml'): BLOB, _wake.rel('signoffs'): '', _wake.rel('core_law', 'signoff-policy.toml'): SIGNPOL, _wake.rel('core_law', 'assets.toml'): '', _wake.rel('core_law', 'budget-policy.toml'): BUDGETPOL, _wake.rel('runtime_sihruntime', 'devices.py'): 'PLATES = {}\n', _wake.rel('runtime_sihruntime', 'gates.py'): 'GATES = {}\n', _wake.rel('bank_assets', 'bank.toml'): BANK, _wake.rel('datasets_bench', 'probe.toml'): QUESTION, '.gitignore': 'gate-log.txt\n'}
    for rel, content in files.items():
        assert not PurePosixPath(rel).is_absolute(), f'夹具写入位必须是仓根相对串，收到绝对路径：{rel}'
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    dst = root / 'runtime' / 'sihruntime'
    dst.mkdir(parents=True, exist_ok=True)
    (dst / '__init__.py').write_text('', encoding='utf-8')
    for name in ('handbook.py', 'canon.py', 'budget_policy.py'):
        shutil.copyfile(RUNTIME / 'sihruntime' / name, dst / name)
    (dst / 'policy.py').write_text(POLICY_STUB, encoding='utf-8')
    sih = root / 'sih'
    sih.write_text(STUB_SIH, encoding='utf-8')
    sih.chmod(493)

class BudgetPolicyFingerprintTest(unittest.TestCase):
    """预算册是手册真实输入：在册、进指纹、进正文。"""

    def test_budget_policy_is_fixed_input(self):
        self.assertIn(('core_law', 'budget-policy.toml'), handbook.FIXED_INPUTS)
        rels = {path.relative_to(REPO).as_posix() for path in handbook.input_files(REPO)}
        self.assertIn('core/law/budget-policy.toml', rels)

    def test_inputs_sha_binds_budget_policy_content(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_inputs(root)
            before = handbook.inputs_sha(root)
            pol = root / 'core' / 'law' / 'budget-policy.toml'
            pol.write_text(pol.read_text(encoding='utf-8').replace('calls = 7', 'calls = 8'), encoding='utf-8')
            self.assertNotEqual(handbook.inputs_sha(root), before)

    def test_render_reads_budget_policy_through_pointer(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_inputs(root)
            self.assertIn('| builder | 1 | 7/70/700 |', handbook.render(root))
            pol = root / 'core' / 'law' / 'budget-policy.toml'
            pol.write_text(pol.read_text(encoding='utf-8').replace('calls = 7', 'calls = 8'), encoding='utf-8')
            self.assertIn('| builder | 1 | 8/70/700 |', handbook.render(root))


def _git_env(root: Path) -> dict:
    """干净环境：剥 GIT_*（防外仓劫持）；stub bin 排 PATH 最前（lean＋python3 钉死）。"""
    stub_bin = root / 'stub-bin'
    stub_bin.mkdir(exist_ok=True)
    lean = stub_bin / 'lean'
    lean.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    lean.chmod(493)
    python3 = stub_bin / 'python3'
    if not python3.exists():
        python3.symlink_to(sys.executable)
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env['PATH'] = os.pathsep.join([str(stub_bin), env.get('PATH', '')])
    return env


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=str(root), env=_git_env(root), capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stderr}")
    return proc.stdout


def _build_fixture(case: unittest.TestCase) -> Path:
    """fixture 仓：总台替身（handbook 真跑、其余设备落 marker）＋真投影，基线提交里手册新鲜。"""
    # 夹具仓带 .git；macOS 上偶发收尾竞态（objects/info 目录 not empty）会让
    # TemporaryDirectory.cleanup 抛 OSError 把考题记 ERROR——忽略收尾错，不动断言。
    td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    case.addCleanup(td.cleanup)
    root = Path(td.name)
    _write_inputs(root)
    _git(root, 'init')
    _git(root, 'config', 'user.email', 'fixture@example.invalid')
    _git(root, 'config', 'user.name', 'fixture')
    _git(root, 'config', 'commit.gpgsign', 'false')
    empty_hooks = root / 'stub-hooks'
    empty_hooks.mkdir(exist_ok=True)
    _git(root, 'config', 'core.hooksPath', str(empty_hooks))
    proc = subprocess.run(['python3', 'sih', 'handbook'], cwd=str(root), env=_git_env(root), capture_output=True, text=True)
    case.assertEqual(proc.returncode, 0, proc.stderr)
    _git(root, 'add', '-A')
    _git(root, 'commit', '-m', 'fixture baseline', '--no-verify')
    return root


def _porcelain(root: Path) -> list[str]:
    out = _git(root, 'status', '--porcelain')
    return [line for line in out.splitlines() if line.strip()]


class HookAutoRefreshTest(unittest.TestCase):
    """pre-commit 手册续鲜：过期自愈随本笔、新鲜零动作、重算红拦、门红照拦。"""

    def _effective_gate_body(self) -> str:
        """生效的闸正文：pre-commit 若为转调薄壳，顺读到它转调的那一件（2026-12-13 八道判据搬进
        gate-checks.sh，pre-commit 只剩 ``exec sh "$dir/gate-checks.sh"``）。

        「薄壳转调」本身是断言：转调行被删／改指别处，读不出被转调件，测试即红。
        """
        hook = HOOK
        src = hook.read_text(encoding='utf-8')
        m = re.search(r'^\s*exec\s+sh\s+"\$dir/([^"]+)"\s*$', src, re.M)
        self.assertIsNotNone(m, 'pre-commit 必须是转调同目录判据件的薄壳（exec sh "$dir/<件>"）')
        target = hook.parent / m.group(1)
        self.assertTrue(target.is_file(), f'薄壳转调的判据件不在盘：{target}')
        return target.read_text(encoding='utf-8')

    def test_hook_still_runs_gates_and_refresh_is_last(self):
        # 2026-12-13 批：判据搬进同目录 gate-checks.sh，本断言改看**生效的闸正文**
        # （薄壳转调＋被转调件）。原意不丢：既有门必须都在、手册续鲜居各门之后。
        src = self._effective_gate_body()
        # 核签门两种起法都算在位：直驱 `python3 sih signoff check`，或经账本正门
        # `python3 sih ledger-launch --ticket <票> -- signoff check`（2026-12-12 用户裁定「挂」后
        # 钩子取页根只认法源，核签这一步改走正门）。判据仍是「核签门必须在」，不是放宽。
        self.assertTrue('python3 sih signoff check' in src or '-- signoff check' in src, '续鲜批不得动既有门：signoff check（直驱或经账本正门）')
        for needle in ('python3 sih lean-sketch --all --semantic', 'python3 sih tide-poc --hook', 'python3 sih plate-map --staged', 'python3 sih enforcement-registry --staged'):
            self.assertIn(needle, src, f'续鲜批不得动既有门：{needle}')
        self.assertIn('python3 sih handbook --check', src)
        self.assertIn('git add generated/handbook/HANDBOOK.md', src)
        self.assertLess(src.index('python3 sih enforcement-registry --staged'), src.index('python3 sih handbook --check'), '手册续鲜步必须居各门之后（不代门放行）')

    def test_stale_handbook_regenerated_and_staged_only_itself(self):
        root = _build_fixture(self)
        pol_rel = _wake.rel('core_law', 'budget-policy.toml')
        pol = root / pol_rel
        pol.write_text(pol.read_text(encoding='utf-8').replace('calls = 7', 'calls = 8'), encoding='utf-8')
        # 2026-12-14 R40-o4：钩子自 R40-o3 起按**待提交树**（索引导出树）判鲜与重渲——只改工作树、
        # 不暂存则暂存树仍新鲜、钩子不动手册。本例原意「输入过期→自愈且只暂存手册它自己」，故先把
        # 改过的输入暂存，让待提交树真的过期（考卷随口径走，断言不放松）。
        _git(root, 'add', pol_rel)
        proc = subprocess.run(['sh', str(HOOK)], cwd=str(root), env=_git_env(root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('[handbook 续鲜]', proc.stdout)
        self.assertEqual((root / _wake.rel('generated', 'handbook', 'HANDBOOK.md')).read_text(encoding='utf-8'), handbook.render(root))
        staged = _porcelain(root)
        self.assertIn('M  generated/handbook/HANDBOOK.md', staged)
        self.assertIn('M  core/law/budget-policy.toml', staged)
        # 「只暂存手册它自己」：钩子只 git add 手册；预算册是本例自己暂存的，工作树别的脏面一个没被扫进。
        self.assertEqual(sorted(staged), sorted(['M  core/law/budget-policy.toml', 'M  generated/handbook/HANDBOOK.md']))
        log = (root / 'gate-log.txt').read_text(encoding='utf-8')
        for _name, marker in GATE_STUBS:
            self.assertIn(marker, log, f'门没跑：{marker}')

    def test_fresh_handbook_is_noop(self):
        root = _build_fixture(self)
        proc = subprocess.run(['sh', str(HOOK)], cwd=str(root), env=_git_env(root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn('[handbook 续鲜]', proc.stdout)
        self.assertEqual(_porcelain(root), [])
        log = (root / 'gate-log.txt').read_text(encoding='utf-8')
        for _name, marker in GATE_STUBS:
            self.assertIn(marker, log)

    def test_worktree_only_change_does_not_touch_handbook(self):
        # 2026-12-14 R40-o4：钉新口径——钩子按**待提交树**（索引）判鲜与重渲。只改工作树、不暂存
        # 时待提交树仍与基线一致（手册新鲜），钩子对手册零动作：无续鲜行、无暂存手册，其余脏面照留。
        root = _build_fixture(self)
        pol_rel = _wake.rel('core_law', 'budget-policy.toml')
        pol = root / pol_rel
        pol.write_text(pol.read_text(encoding='utf-8').replace('calls = 7', 'calls = 8'), encoding='utf-8')
        # 故意不 git add：工作树变了、待提交树没变——旧闸（按工作树判）会去渲手册并暂存，新闸不会。
        proc = subprocess.run(['sh', str(HOOK)], cwd=str(root), env=_git_env(root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn('[handbook 续鲜]', proc.stdout)
        staged = _porcelain(root)
        self.assertNotIn('M  generated/handbook/HANDBOOK.md', staged)
        self.assertIn(' M core/law/budget-policy.toml', staged)
        log = (root / 'gate-log.txt').read_text(encoding='utf-8')
        for _name, marker in GATE_STUBS:
            self.assertIn(marker, log)

    def test_generation_failure_fails_closed(self):
        root = _build_fixture(self)
        pol_rel = _wake.rel('core_law', 'budget-policy.toml')
        (root / pol_rel).write_text('budget = { calls = }\n', encoding='utf-8')
        # 2026-12-14 R40-o4：同上——钩子按待提交树判与重算，坏输入须先暂存，待提交树的重算才会
        # 真红、失败关闭才被考到（否则暂存树仍是好输入、钩子放行，本例测不到拦）。
        _git(root, 'add', pol_rel)
        proc = subprocess.run(['sh', str(HOOK)], cwd=str(root), env=_git_env(root), capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('[handbook 续鲜拦]', proc.stdout)
        staged = _porcelain(root)
        self.assertNotIn('M  generated/handbook/HANDBOOK.md', staged)
        self.assertIn('M  core/law/budget-policy.toml', staged)

    def test_failing_gate_blocks_despite_fresh_handbook(self):
        root = _build_fixture(self)
        env = _git_env(root)
        env['SIH_STUB_EXITS'] = '{"signoff": 1}'
        proc = subprocess.run(['sh', str(HOOK)], cwd=str(root), env=env, capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('[GRA-14 拦]', proc.stdout)
        self.assertEqual(_porcelain(root), [])
        log = (root / 'gate-log.txt').read_text(encoding='utf-8')
        self.assertIn('stub-signoff', log)
        self.assertNotIn('stub-tide', log)

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
