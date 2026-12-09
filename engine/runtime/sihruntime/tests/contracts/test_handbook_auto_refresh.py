"""手册投影：预算册进指纹（pre-commit 续鲜批随钩子退役后留下的那半）。

钉三件事：
  一 budget-policy.toml 在册（FIXED_INPUTS＋input_files 实点）——inputs_sha 绑真实输入；
  二 改预算册一字，inputs_sha 必换（漏绑＝改册不换指纹的红，修复面盯死）;
  三 预算册经 budget_pointer 真进正文（改数即换投影——依赖是真的，不只是挂在册上）。

考法：投影与指纹用真 sihruntime.handbook 求值（夹具在临时目录现造，不碰仓内真件）。
（原钉的「钩子面手册续鲜」四/五/六/七件随旧提交钩子退役——2026-12-09 用户令；
钩子面（pre-commit）的两件连同「提交门」设备一并退役，见 REPORT-zc-b089-hooks-retire.md。）
"""
from __future__ import annotations

import unittest as _unittest

# B-056 止损：本件在搬后树里会把真仓文件当沙箱写（实测：engine/runtime/sihruntime/
# devices.py、gates.py、records/ledger/signoffs-legacy/signoffs.ndjson 被改）。
# 待沙箱经总台给（fixture 仓不再以真仓件冒充）后再启用；只加跳过，不改测试逻辑。
raise _unittest.SkipTest("B-055b 止损：本件会把真仓文件当沙箱写（搬后实测），待沙箱经总台给后再启用")
import desk_wake as _wake
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / 'py'))
sys.path.insert(0, str(RUNTIME))
from sihruntime import handbook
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
SIH_WRAPPER = '#!/usr/bin/env python3\n"""fixture sih：直连真 handbook（只绕过 cli 大门——本考盯投影，不盯 cli）。"""\nimport sys as _sys\nfrom pathlib import Path as _Path\n\n# 树锚前言（R143.1 同款习语）：fixture 仓自带总台登记面（_face.stage_host_face\n# 搬入），自本件位置上行找 py/boot.py（唯一名锚）喂搜索路径；找不到即停。\nfor _cand in _Path(__file__).resolve().parents:\n    if (_cand / "py" / "boot.py").is_file():\n        if str(_cand / "py") not in _sys.path:\n            _sys.path.insert(0, str(_cand / "py"))\n        break\nelse:\n    raise SystemExit("boot_not_found：fixture 未带总台登记面")\n_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))\nfrom sihruntime import handbook  # noqa: E402\nargv = _sys.argv[1:]\nif argv and argv[0] == "handbook":   # 与 cli 同形：先吃掉子命令再进 handbook.main\n    argv = argv[1:]\n_sys.exit(handbook.main(argv))\n'
GATE_STUBS = ((_wake.rel('py_face', 'signoff.py'), 'stub-signoff'), (_wake.rel('py_face', 'lean_sketch.py'), 'stub-lean'), (_wake.rel('py_face', 'tide_poc.py'), 'stub-tide'), (_wake.rel('py_face', 'platec.py'), 'stub-platec'), (_wake.rel('py_face', 'enforcement_registry.py'), 'stub-enforcement'))

def _stub_source(marker: str, code: int) -> str:
    return f"import sys\nopen('gate-log.txt', 'a', encoding='utf-8').write('{marker}\\n')\nprint('{marker}')\nsys.exit({code})\n"
PAGE_ROOT_STUB = "#!/bin/sh\n# 夹具替身：页根注入件（旧路形态静默——stdout/stderr 空、退出码 0）。\nprintf '%s\\n' 'stub-page-root' >> gate-log.txt\nexit 0\n"

def _write_inputs(root: Path) -> None:
    import _face
    _face.stage_host_face(root)
    files = {_wake.rel('runtime_config', 'capabilities.toml'): CAPABILITIES, _wake.rel('runtime_config', 'plan.toml'): PLAN, _wake.rel('runtime_config', 'tasks.toml'): TASKS, _wake.rel('runtime_config', 'render_policy.toml'): RENDER, _wake.rel('core_mathematical_model', 'context.toml'): CONTEXT, _wake.rel('core_mathematical_model', 'blobstore.toml'): BLOB, _wake.rel('core_law', 'signoffs.ndjson'): '', _wake.rel('core_law', 'signoff-policy.toml'): SIGNPOL, _wake.rel('core_law', 'assets.toml'): '', _wake.rel('core_law', 'budget-policy.toml'): BUDGETPOL, _wake.rel('runtime_sihruntime', 'devices.py'): 'PLATES = {}\n', _wake.rel('runtime_sihruntime', 'gates.py'): 'GATES = {}\n', _wake.rel('bank_assets', 'bank.toml'): BANK, _wake.rel('datasets_bench', 'probe.toml'): QUESTION, '.gitignore': 'gate-log.txt\n'}
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    dst = root / 'runtime' / 'sihruntime'
    dst.mkdir(parents=True, exist_ok=True)
    (dst / '__init__.py').write_text('', encoding='utf-8')
    for name in ('handbook.py', 'canon.py', 'budget_policy.py'):
        shutil.copyfile(RUNTIME / 'sihruntime' / name, dst / name)
    (dst / 'policy.py').write_text(POLICY_STUB, encoding='utf-8')
    sih = root / 'runtime' / 'bin' / 'sih'
    sih.parent.mkdir(parents=True, exist_ok=True)
    sih.write_text(SIH_WRAPPER, encoding='utf-8')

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

if __name__ == '__main__':
    unittest.main()
__wake__ = {'tool': 'runtime-tests', 'env': {}, 'ledger': 'sandbox'}
