"""提交闸回执（2026-12-12 R476 批）：过闸写回执、贴进提交信息、推送时逐笔验。

钉六件事（真钩子目录当 core.hooksPath，夹具在临时目录现造，不碰仓内真件与生产页根）：
  ① 普通提交：提交信息带 `Gate-Receipt: tree=<HEAD^{tree}> checks=<16 位十六进制>`；
  ② 侧支过闸后 `--no-ff` 自动合并：合并提交无回执，`git push --dry-run <裸仓> main` 非零且点名它；
  ③ 对该合并提交 `git commit --amend --no-edit`：回执出现、树对得上，dry-run 通过；
  ④ `git commit --no-verify` 一笔：无回执，dry-run 被拦；
  ⑤ 豁免：基线先有一笔无回执提交，再有一笔**加入** toolkit/devices/hookgate/hooks/pre-push 的
     提交（boundary）——这两笔及其祖先 dry-run 通过；
  ⑥ 回执不跨树复用：过闸提交之后紧跟一笔 `--no-verify` 且树不同的提交，后者信息里不得有回执。

夹具：临时仓＋总台替身 `sih`（认 `ledger-launch --ticket … -- signoff check` 与其余五道，一律退 0
并落 marker）＋stub-bin 里的 `lean`／`python3`＋`core.hooksPath` 指真钩子目录的绝对路径。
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
HOOKS = HOOK.parent                      # 真钩子目录的绝对路径（Git 按 core.hooksPath 找三件）
PREPUSH_REL = 'toolkit/devices/hookgate/hooks/pre-push'
GATES = ('signoff', 'lean-sketch', 'tide-poc', 'plate-map', 'enforcement-registry', 'handbook')

# 总台替身：认得账本正门形 `ledger-launch --ticket <票> -- <设备> …`（把 `--` 之后原样转发），
# 各道一律落 marker 并退 0；不读任何真账本。
STUB_SIH = """#!/usr/bin/env python3
import sys
names = %r
argv = sys.argv[1:]
if argv[:1] == ["ledger-launch"]:
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
name = argv[0] if argv else ""
with open("gate-log.txt", "a", encoding="utf-8") as fh:
    fh.write((name or "unknown") + "\\n")
print(name or "unknown")
sys.exit(0)
""" % (GATES,)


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


def _build(case: unittest.TestCase, *, with_boundary: bool=True, with_first_unreceipted: bool=False) -> Path:
    """夹具仓：main 分支、core.hooksPath 指真钩子目录；基线提交一律 --no-verify（闸改前存量）。"""
    td = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    case.addCleanup(td.cleanup)
    root = Path(td.name)
    (root / 'doc.txt').write_text('v0\n', encoding='utf-8')
    (root / '.gitignore').write_text('gate-log.txt\nhome/\nstub-bin/\n', encoding='utf-8')
    sih = root / 'sih'
    sih.write_text(STUB_SIH, encoding='utf-8')
    sih.chmod(0o755)
    _git(root, 'init', '-b', 'main')
    _git(root, 'config', 'user.email', 'fixture@example.invalid')
    _git(root, 'config', 'user.name', 'fixture')
    _git(root, 'config', 'commit.gpgsign', 'false')
    _git(root, 'config', 'core.hooksPath', str(HOOKS))
    if with_first_unreceipted:
        _git(root, 'add', 'doc.txt', '.gitignore', 'sih')
        _git(root, 'commit', '--no-verify', '-m', 'fixture baseline（无回执）')
    if with_boundary:
        pre = root / PREPUSH_REL
        pre.parent.mkdir(parents=True, exist_ok=True)
        pre.write_text((HOOKS / 'pre-push').read_text(encoding='utf-8'), encoding='utf-8')
        pre.chmod(0o755)
        _git(root, 'add', PREPUSH_REL)
        _git(root, 'commit', '--no-verify', '-m', 'fixture boundary（加入 pre-push）')
    return root


def _bare(root: Path) -> Path:
    bare = root / 'remote.git'
    _git(root, 'init', '--bare', str(bare))
    return bare


def _push_dry(root: Path, bare: Path, ref: str='main') -> tuple[int, str]:
    return _git_rc(root, 'push', '--dry-run', str(bare), f'{ref}:refs/heads/{ref}')


RECEIPT_RE = re.compile(r'^Gate-Receipt: tree=([0-9a-f]+) checks=([0-9a-f]{16})$', re.M)


def _receipt(root: Path, rev: str='HEAD') -> re.Match | None:
    return RECEIPT_RE.search(_git(root, 'log', '-1', '--format=%B', rev))


class GateReceiptTest(unittest.TestCase):
    def test_normal_commit_carries_receipt(self):
        root = _build(self)
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '-m', 'normal change')
        m = _receipt(root)
        self.assertIsNotNone(m, _git(root, 'log', '-1', '--format=%B'))
        self.assertEqual(m.group(1), _git(root, 'rev-parse', 'HEAD^{tree}').strip())

    def test_auto_merge_has_no_receipt_and_push_blocked(self):
        root = _build(self)
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '-m', 'main change')
        _git(root, 'checkout', '-b', 'side')
        (root / 'side.txt').write_text('s1\n', encoding='utf-8')
        _git(root, 'add', 'side.txt')
        _git(root, 'commit', '-m', 'side change')
        _git(root, 'checkout', 'main')
        _git(root, 'merge', '--no-ff', 'side', '-m', 'merge side')
        merge = _git(root, 'rev-parse', 'HEAD').strip()
        self.assertIsNone(_receipt(root), '自动合并提交不得带回执')
        rc, out = _push_dry(root, _bare(root))
        self.assertNotEqual(rc, 0, out)
        self.assertIn(merge, out, out)

    def test_amend_merge_gets_receipt_and_push_passes(self):
        root = _build(self)
        (root / 'doc.txt').write_text('v1\n', encoding='utf-8')
        _git(root, 'add', 'doc.txt')
        _git(root, 'commit', '-m', 'main change')
        _git(root, 'checkout', '-b', 'side')
        (root / 'side.txt').write_text('s1\n', encoding='utf-8')
        _git(root, 'add', 'side.txt')
        _git(root, 'commit', '-m', 'side change')
        _git(root, 'checkout', 'main')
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


if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
