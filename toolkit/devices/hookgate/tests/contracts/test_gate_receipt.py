"""提交闸回执（2026-12-12 R476 批；2026-12-13 合并过闸批扩）：
过闸写回执、贴进提交信息、推送时逐笔验。

钉这些事（真钩子目录当 core.hooksPath，夹具在临时目录现造，不碰仓内真件与生产页根）：
  ① 普通提交：提交信息带 `Gate-Receipt: tree=<HEAD^{tree}> checks=<16 位十六进制>`；
  ② `git merge` 直出的合并提交：走 pre-merge-commit（与 pre-commit 共用 gate-checks.sh），
     带回执、树对得上，`git push --dry-run <裸仓> main` 通过；
  ③ 判据红时合并提交同样被拦：某道闸退非零，`git merge` 失败、HEAD 不动、无回执；
  ④ `git merge --no-commit` 后再 `git commit`：走 pre-commit，回执同式、树对得上；
  ⑤ 对该合并提交 `git commit --amend --no-edit`：回执仍在、树对得上，dry-run 通过，且不叠行；
  ⑥ `git commit --no-verify` 一笔：无回执，dry-run 被拦；
  ⑦ 豁免：基线先有一笔无回执提交，再有一笔**加入** toolkit/devices/hookgate/hooks/pre-push 的
     提交（boundary）——这两笔及其祖先 dry-run 通过；
  ⑧ 回执不跨树复用：过闸提交之后紧跟一笔 `--no-verify` 且树不同的提交，后者信息里不得有回执；
  ⑨ AGENTS 陈旧自愈：guide --check 红因是「AGENTS.md 陈旧或被手改」→ 钩子当场重渲并随本笔
     提交，提交后 guide --check 绿；
  ⑩ guide 其它红照旧拦：非陈旧红因（以及重渲后仍存在的其它红）一样拦下提交。
  ⑪ 手册按**待提交树**渲（2026-12-13 R40-o3 批）：暂存区只有法源改动、工作树另有一行未暂存
     副产物时，提交进去的手册＝按暂存树渲的结果（旧实现会把工作树副产物渲进手册）；
     工作树与暂存区一致时照常过。
  ⑫ 执法候选面进闸（2026-12-13 R40-o3 批）：暂存候选面与按暂存树现扫不一致即拦；一致即过。

夹具：临时仓＋总台替身 `sih`（认 `ledger-launch --ticket … -- signoff check` 与其余各道；
可配置某道在标记件在场时退非零；guide 子命令按模式模拟绿／陈旧自愈／其它红）＋stub-bin 里的
`lean`／`python3`＋`core.hooksPath` 指真钩子目录的绝对路径。
"""
from __future__ import annotations

import desk_wake as _wake
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = _wake.path('file_py_hooks_pre_commit')
HOOKS = HOOK.parent                      # 真钩子目录的绝对路径（Git 按 core.hooksPath 找钩子件）
PREPUSH_REL = 'toolkit/devices/hookgate/hooks/pre-push'
GATES = ('signoff', 'lean-sketch', 'tide-poc', 'plate-map', 'enforcement-registry', 'handbook')
AGENTS_NAME = _wake.path('file_repo_agents_md').name   # 夹具里同名的 AGENTS 文件（名从键取，不写位置串）

# 总台替身：认得账本正门形 `ledger-launch --ticket <票> -- <设备> …`（把 `--` 之后原样转发）；
# 各道按 FAIL 配置退码；guide 子命令按 GUIDE 模式模拟（绿／陈旧自愈／其它红）。不读任何真账本。
STUB_SIH = """#!/usr/bin/env python3
import os
import sys
from pathlib import Path
FAIL = %(fail_gate)r
GUIDE = %(guide_mode)r
LAW = %(law)r
CAND = %(cand)r
FRESH = "agents_fresh.txt"
FAIL_MARKER = "fail-gate-marker"
argv = sys.argv[1:]
if argv[:1] == ["ledger-launch"]:
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
name = argv[0] if argv else ""
def log(line):
    with open("gate-log.txt", "a", encoding="utf-8") as fh:
        fh.write(line + "\\n")
if name == "enforcement-registry" and len(argv) > 1 and argv[1] == "scan":
    src = Path(LAW)
    out = Path(CAND)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(src.read_text(encoding="utf-8") if src.is_file() else "", encoding="utf-8")
    sys.exit(0)
if name == "guide":
    sub = argv[1] if len(argv) > 1 else ""
    if sub == "--agents":
        try:
            fresh = open(FRESH, encoding="utf-8").read()
        except OSError:
            sys.exit(1)
        with open("AGENTS.md", "w", encoding="utf-8") as fh:
            fh.write(fresh)
        print("已渲 AGENTS.md")
        sys.exit(0)
    if sub == "--check":
        log("guide --check")
        try:
            stale = open("AGENTS.md", encoding="utf-8").read() != open(FRESH, encoding="utf-8").read()
        except OSError:
            stale = True
        reds = []
        if GUIDE in ("selfheal", "stale-other") and stale:
            reds.append("AGENTS.md 陈旧或被手改（重渲 diff 非零）——python3 sih guide --agents 重渲；手改即红，改叙述走 core/law/agents-template.toml")
        if GUIDE == "other-red":
            reds.append("注册表对盘对表红：册外 CLI 在盘")
        if GUIDE == "stale-other" and not stale:
            reds.append("注册表对盘对表红：册外 CLI 在盘")
        if reds:
            print("guide --check 红：")
            for r in reds:
                print("  - " + r)
            sys.exit(1)
        print("guide --check 绿")
        sys.exit(0)
    sys.exit(0)
log(name or "unknown")
print(name or "unknown")
if FAIL and name == FAIL and os.path.exists(FAIL_MARKER):
    print("stub gate red: " + name)
    sys.exit(1)
sys.exit(0)
"""


# 待提交树口径夹具的替身（2026-12-13 R40-o3 批）：handbook 的「渲」＝读 signoffs 件写 HANDBOOK
# 件；enforcement-registry scan＝读法源件写候选面件。其余各道一律绿。路径由测试侧经唤醒面取位，
# 传进模板（不在夹具里写位置串）。
STUB_STAGE = """#!/usr/bin/env python3
import sys
from pathlib import Path
SIGNOFFS = %(signoffs)r
HANDBOOK = %(handbook)r
LAW = %(law)r
CAND = %(cand)r
argv = sys.argv[1:]
if argv[:1] == ["ledger-launch"]:
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
name = argv[0] if argv else ""
def _text(path):
    p = Path(path)
    return p.read_text(encoding="utf-8") if p.is_file() else ""
def _write(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
if name == "handbook":
    rendered = _text(SIGNOFFS)
    have = _text(HANDBOOK)
    if "--check" in argv:
        print("一致" if have == rendered else "过期")
        sys.exit(0 if have == rendered else 1)
    _write(HANDBOOK, rendered)
    print("已生成")
    sys.exit(0)
if name == "enforcement-registry" and len(argv) > 1 and argv[1] == "scan":
    _write(CAND, _text(LAW))
    print("已重扫")
    sys.exit(0)
print(name or "unknown")
sys.exit(0)
"""


def _run_sih(root: Path, *args: str) -> tuple[int, str]:
    """裸跑夹具里的总台替身（不碰真 sih、真账本）。"""
    proc = subprocess.run(['python3', 'sih', *args], cwd=str(root), env=_env(root),
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def _env(root: Path) -> dict:
    """干净环境：剥 GIT_*（防外仓劫持）；stub bin 排 PATH 最前（lean 置桩、python3 钉死）；
    HOME／TMPDIR 指夹具内（不碰真 HOME）。"""
    stub_bin = root / 'stub-bin'
    stub_bin.mkdir(exist_ok=True)
    lean = stub_bin / 'lean'
    lean.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    lean.chmod(0o755)
    python3 = stub_bin / 'python3'
    if not python3.exists():
        python3.symlink_to(sys.executable)
    home = root / 'home'
    home.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['PATH'] = os.pathsep.join([str(stub_bin), env.get('PATH', '')])
    env['HOME'] = str(home)
    env['TMPDIR'] = str(home)
    return env


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(['git', *args], cwd=str(root), env=_env(root), capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stderr}")
    return proc.stdout


def _git_rc(root: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(['git', *args], cwd=str(root), env=_env(root), capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def _build(case: unittest.TestCase, *, with_boundary: bool=True, with_first_unreceipted: bool=False,
           fail_gate: str | None=None, guide_mode: str='green') -> Path:
    """夹具仓：main 分支、core.hooksPath 指真钩子目录；基线提交一律 --no-verify（闸改前存量）。

    guide_mode：green＝guide --check 绿；selfheal＝AGENTS.md 陈旧且 --agents 可重渲成新鲜；
    other-red＝非陈旧红因（重渲也不消失）；stale-other＝陈旧＋另一红（重渲后另一红仍在）。
    """
    td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    case.addCleanup(td.cleanup)
    root = Path(td.name)
    (root / 'doc.txt').write_text('v0\n', encoding='utf-8')
    (root / '.gitignore').write_text('gate-log.txt\nhome/\nstub-bin/\nfail-gate-marker\n', encoding='utf-8')
    (root / 'agents_fresh.txt').write_text('v0 fresh\n', encoding='utf-8')
    stale = guide_mode in ('selfheal', 'stale-other')
    (root / AGENTS_NAME).write_text('v0 stale\n' if stale else 'v0 fresh\n', encoding='utf-8')
    law_rel = _wake.rel('core_law', 'terms.toml')
    cand_rel = _wake.rel('generated', 'model', 'enforcement-candidates.tsv')
    for rel, text in ((law_rel, 'L1\n'), (cand_rel, 'L1\n')):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    sih = root / 'sih'
    sih.write_text(STUB_SIH % {'fail_gate': fail_gate, 'guide_mode': guide_mode,
                                'law': law_rel, 'cand': cand_rel}, encoding='utf-8')
    sih.chmod(0o755)
    _git(root, 'init', '-b', 'main')
    _git(root, 'config', 'user.email', 'fixture@example.invalid')
    _git(root, 'config', 'user.name', 'fixture')
    _git(root, 'config', 'commit.gpgsign', 'false')
    _git(root, 'config', 'core.hooksPath', str(HOOKS))
    _git(root, 'add', 'sih', law_rel, cand_rel)   # 钩子替身须入索引（待提交树要跑它）；候选面须在暂存树且新鲜
    if with_first_unreceipted:
        _git(root, 'add', 'doc.txt', '.gitignore', 'sih', 'AGENTS.md', 'agents_fresh.txt')
        _git(root, 'commit', '--no-verify', '-m', 'fixture baseline（无回执）')
    if with_boundary:
        pre = root / PREPUSH_REL
        pre.parent.mkdir(parents=True, exist_ok=True)
        pre.write_text((HOOKS / 'pre-push').read_text(encoding='utf-8'), encoding='utf-8')
        pre.chmod(0o755)
        _git(root, 'add', PREPUSH_REL)
        _git(root, 'commit', '--no-verify', '-m', 'fixture boundary（加入 pre-push）')
    return root


def _build_stage(case: unittest.TestCase) -> tuple[Path, str, str, str, str]:
    """待提交树口径夹具：基线提交含替身 sih、signoffs 件、手册件、法源件、候选面件。

    返回 (root, signoffs_rel, handbook_rel, law_rel, cand_rel)。路径一律经唤醒面取位。
    """
    td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    case.addCleanup(td.cleanup)
    root = Path(td.name)
    signoffs = _wake.rel('signoffs')
    handbook = _wake.rel('generated', 'handbook', 'HANDBOOK.md')
    law = _wake.rel('core_law', 'terms.toml')
    cand = _wake.rel('generated', 'model', 'enforcement-candidates.tsv')
    sih = root / 'sih'
    sih.write_text(STUB_STAGE % {'signoffs': signoffs, 'handbook': handbook,
                                 'law': law, 'cand': cand}, encoding='utf-8')
    sih.chmod(0o755)
    for rel, text in ((signoffs, 'base\n'), (handbook, 'base\n'), (law, 'L1\n'), (cand, 'L1\n')):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')
    _git(root, 'init', '-b', 'main')
    _git(root, 'config', 'user.email', 'fixture@example.invalid')
    _git(root, 'config', 'user.name', 'fixture')
    _git(root, 'config', 'commit.gpgsign', 'false')
    _git(root, 'config', 'core.hooksPath', str(HOOKS))
    _git(root, 'add', 'sih', signoffs, handbook, law, cand)
    _git(root, 'commit', '--no-verify', '-m', 'fixture baseline（待提交树夹具）')
    return root, signoffs, handbook, law, cand


def _bare(root: Path) -> Path:
    bare = root / 'remote.git'
    _git(root, 'init', '--bare', str(bare))
    return bare


def _push_dry(root: Path, bare: Path, ref: str='main') -> tuple[int, str]:
    return _git_rc(root, 'push', '--dry-run', str(bare), f'{ref}:refs/heads/{ref}')


RECEIPT_RE = re.compile(r'^Gate-Receipt: tree=([0-9a-f]+) checks=([0-9a-f]{16})$', re.M)


def _receipt(root: Path, rev: str='HEAD') -> re.Match | None:
    return RECEIPT_RE.search(_git(root, 'log', '-1', '--format=%B', rev))


def _side_commit(root: Path) -> None:
    """在 main 上提交一笔，再从侧支提交一笔后回 main（供合并用例）。"""
    (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
    _git(root, 'add', 'doc.txt')
    _git(root, 'commit', '-m', 'main change')
    _git(root, 'checkout', '-b', 'side')
    (root / 'side.txt').write_text('s1\n', encoding='utf-8')
    _git(root, 'add', 'side.txt')
    _git(root, 'commit', '-m', 'side change')
    _git(root, 'checkout', 'main')


class GateReceiptTest(unittest.TestCase):
    def test_normal_commit_carries_receipt(self):
        root = _build(self)
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '-m', 'normal change')
        m = _receipt(root)
        self.assertIsNotNone(m, _git(root, 'log', '-1', '--format=%B'))
        self.assertEqual(m.group(1), _git(root, 'rev-parse', 'HEAD^{tree}').strip())

    def test_auto_merge_carries_receipt_and_push_passes(self):
        root = _build(self)
        _side_commit(root)
        _git(root, 'merge', '--no-ff', 'side', '-m', 'merge side')
        self.assertEqual(len(_git(root, 'rev-list', '--parents', '-n', '1', 'HEAD').split()), 3,
                         '合并提交应有两个父')
        m = _receipt(root)
        self.assertIsNotNone(m, 'pre-merge-commit 过闸后合并提交必须带回执：' + _git(root, 'log', '-1', '--format=%B'))
        self.assertEqual(m.group(1), _git(root, 'rev-parse', 'HEAD^{tree}').strip())
        rc, out = _push_dry(root, _bare(root))
        self.assertEqual(rc, 0, out)

    def test_merge_blocked_when_gate_red(self):
        root = _build(self, fail_gate='tide-poc')
        _side_commit(root)
        (root / 'fail-gate-marker').write_text('red\n', encoding='utf-8')
        before = _git(root, 'rev-parse', 'HEAD').strip()
        rc, out = _git_rc(root, 'merge', '--no-ff', 'side', '-m', 'merge side')
        self.assertNotEqual(rc, 0, out)
        self.assertEqual(_git(root, 'rev-parse', 'HEAD').strip(), before, '判据红时合并不许落提交')
        self.assertNotEqual(_git_rc(root, 'rev-parse', 'HEAD^2')[0], 0, 'HEAD 不得变成合并提交')
        self.assertFalse((root / '.git' / 'gate-receipt').exists(), '判据红不得留下回执')
        _git_rc(root, 'merge', '--abort')

    def test_merge_no_commit_then_commit_carries_receipt(self):
        root = _build(self)
        _side_commit(root)
        _git(root, 'merge', '--no-ff', '--no-commit', 'side')
        _git(root, 'commit', '-m', 'merge side via commit')
        m = _receipt(root)
        self.assertIsNotNone(m, '--no-commit 后的 git commit 走 pre-commit，必须带回执')
        self.assertEqual(m.group(1), _git(root, 'rev-parse', 'HEAD^{tree}').strip())
        rc, out = _push_dry(root, _bare(root))
        self.assertEqual(rc, 0, out)

    def test_amend_merge_gets_receipt_and_push_passes(self):
        root = _build(self)
        _side_commit(root)
        _git(root, 'merge', '--no-ff', 'side', '-m', 'merge side')
        _git(root, 'commit', '--amend', '--no-edit')
        m = _receipt(root)
        self.assertIsNotNone(m, _git(root, 'log', '-1', '--format=%B'))
        self.assertEqual(m.group(1), _git(root, 'rev-parse', 'HEAD^{tree}').strip())
        self.assertEqual(len(re.findall(r'^Gate-Receipt: ', _git(root, 'log', '-1', '--format=%B'), re.M)), 1, 'amend 不得叠回执行')
        rc, out = _push_dry(root, _bare(root))
        self.assertEqual(rc, 0, out)

    def test_no_verify_commit_blocked_on_push(self):
        root = _build(self)
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '--no-verify', '-m', 'bypass')
        bad = _git(root, 'rev-parse', 'HEAD').strip()
        self.assertIsNone(_receipt(root))
        rc, out = _push_dry(root, _bare(root))
        self.assertNotEqual(rc, 0, out)
        self.assertIn(bad, out, out)

    def test_boundary_and_its_ancestors_exempt(self):
        root = _build(self, with_boundary=True, with_first_unreceipted=True)
        boundary = _git(root, 'rev-parse', 'HEAD').strip()
        self.assertEqual(_git(root, 'log', '-1', '--format=%s').strip(), 'fixture boundary（加入 pre-push）')
        self.assertEqual(_git(root, 'log', '--diff-filter=A', '--format=%H', '-1', 'HEAD', '--', PREPUSH_REL).strip(), boundary)
        rc, out = _push_dry(root, _bare(root))
        self.assertEqual(rc, 0, out)

    def test_receipt_not_reused_across_tree(self):
        root = _build(self)
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '-m', 'gated change')
        self.assertIsNotNone(_receipt(root))
        (root / 'doc.txt').write_text('v2\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '--no-verify', '-m', 'second bypass, tree differs')
        self.assertIsNone(_receipt(root), '回执不得跨树复用')

    def test_agents_stale_is_healed_and_check_green(self):
        root = _build(self, guide_mode='selfheal')
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '-m', 'change with stale AGENTS')
        m = _receipt(root)
        self.assertIsNotNone(m, '自愈后本笔仍须过闸带回执')
        self.assertEqual(m.group(1), _git(root, 'rev-parse', 'HEAD^{tree}').strip())
        self.assertEqual((root / AGENTS_NAME).read_text(encoding='utf-8'), 'v0 fresh\n', '陈旧 AGENTS 应已被重渲')
        rc, out = _run_sih(root, 'guide', '--check')
        self.assertEqual(rc, 0, '自愈后 guide --check 应绿：' + out)

    def test_guide_other_red_blocks_commit(self):
        root = _build(self, guide_mode='other-red')
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        before = _git(root, 'rev-parse', 'HEAD').strip()
        rc, out = _git_rc(root, 'commit', '-m', 'other red must block')
        self.assertNotEqual(rc, 0, out)
        self.assertIn('guide --check 红', out)
        self.assertEqual(_git(root, 'rev-parse', 'HEAD').strip(), before)
        self.assertIsNone(_receipt(root))

    def test_heal_then_remaining_red_blocks_commit(self):
        root = _build(self, guide_mode='stale-other')
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        before = _git(root, 'rev-parse', 'HEAD').strip()
        rc, out = _git_rc(root, 'commit', '-m', 'heal but other red remains')
        self.assertNotEqual(rc, 0, out)
        self.assertIn('guide --check 红', out)
        self.assertEqual((root / AGENTS_NAME).read_text(encoding='utf-8'), 'v0 fresh\n', '陈旧项仍应先重渲')
        self.assertEqual(_git(root, 'rev-parse', 'HEAD').strip(), before)
        self.assertIsNone(_receipt(root))


class StagedTreeFreshnessTest(unittest.TestCase):
    """⑪⑫ 手册与执法候选面按「待提交树」判（2026-12-13 R40-o3 批）。"""

    def test_handbook_renders_from_staged_tree_not_worktree(self):
        root, signoffs, handbook, _law, _cand = _build_stage(self)
        (root / signoffs).write_text('base\nlaw\n', encoding='utf-8')
        _git(root, 'add', signoffs)                       # 暂存区：只有法源改动
        (root / signoffs).write_text('base\nlaw\nEXTRA\n', encoding='utf-8')  # 工作树：未暂存副产物
        _git(root, 'commit', '-m', 'staged law change with worktree byproduct')
        self.assertIsNotNone(_receipt(root), _git(root, 'log', '-1', '--format=%B'))
        self.assertEqual((root / handbook).read_text(encoding='utf-8'), 'base\nlaw\n',
                         '手册必须按暂存树渲：工作树未暂存副产物不得混入')
        # 提交之后在「干净树」（工作树＝暂存区）里再渲一次：逐字节同。
        (root / signoffs).write_text('base\nlaw\n', encoding='utf-8')
        rc, text = _run_sih(root, 'handbook', '--check')
        self.assertEqual(rc, 0, '提交后干净树复渲必须与提交进去的手册逐字节同：' + text)

    def test_handbook_green_when_worktree_matches_index(self):
        root, signoffs, handbook, _law, _cand = _build_stage(self)
        (root / signoffs).write_text('base\nlaw\n', encoding='utf-8')
        (root / handbook).write_text('base\nlaw\n', encoding='utf-8')
        _git(root, 'add', signoffs, handbook)
        _git(root, 'commit', '-m', 'consistent change')
        self.assertIsNotNone(_receipt(root), _git(root, 'log', '-1', '--format=%B'))
        self.assertEqual((root / handbook).read_text(encoding='utf-8'), 'base\nlaw\n')

    def test_stale_candidates_block_commit(self):
        root, _signoffs, _handbook, law, cand = _build_stage(self)
        (root / law).write_text('L1\nL2\n', encoding='utf-8')
        _git(root, 'add', law)                            # 改了法源、候选面没重扫
        before = _git(root, 'rev-parse', 'HEAD').strip()
        rc, out = _git_rc(root, 'commit', '-m', 'stale candidates must block')
        self.assertNotEqual(rc, 0, out)
        self.assertIn('执法候选拦', out)
        self.assertEqual(_git(root, 'rev-parse', 'HEAD').strip(), before, '候选面陈旧时不许落提交')
        self.assertIsNone(_receipt(root))
        self.assertEqual((root / cand).read_text(encoding='utf-8'), 'L1\n')

    def test_fresh_candidates_pass_commit(self):
        root, _signoffs, _handbook, law, cand = _build_stage(self)
        (root / law).write_text('L1\nL2\n', encoding='utf-8')
        (root / cand).write_text('L1\nL2\n', encoding='utf-8')   # 照暂存树现扫的结果
        _git(root, 'add', law, cand)
        _git(root, 'commit', '-m', 'fresh candidates pass')
        self.assertIsNotNone(_receipt(root), _git(root, 'log', '-1', '--format=%B'))
        self.assertEqual((root / cand).read_text(encoding='utf-8'), 'L1\nL2\n')


class HelpUsageTest(unittest.TestCase):
    """--help／-h（唯一一个参数）：只回用法文本，不起在位检查、不写任何文件。"""

    def test_help_prints_usage_and_skips_check(self):
        import contextlib
        import io
        import json
        from unittest import mock
        import hookgate

        def _boom(*_a, **_k):
            raise AssertionError('问用法时起了业务动作')

        for flag in ('--help', '-h'):
            buf = io.StringIO()
            with mock.patch.object(hookgate.subprocess, 'run', _boom), \
                    contextlib.redirect_stdout(buf):
                rc = hookgate.main([flag])
            self.assertEqual(rc, 2, flag)
            payload = json.loads(buf.getvalue().strip())
            self.assertEqual(payload['status'], 'usage', flag)
            self.assertIn('用法', payload['detail'], flag)


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
