"""共享夹具 `_taskbook2.py`——taskbook2 的**沙箱与假后端**（一件当夹具用）（1家当夹具用）。

为什么有这一份：沙箱仓与假后端（替身 guide／gates／sih 桩＋假提交）被 page-ledger 的一件当夹具用——搬后跨家 import 落空。规矩（R204／R209）：**测试件不许
import 别的家的测试件**；被多家共用的那部分抽进**唯一登记的夹具家**
（``toolkit/devices/runtime-tests/tests/``），各家从这儿取。

本件只放**被共用的那部分**；**用例**留在原家（用例不许搬家）。

取法：裸名（夹具家本身在搜索路径上，见登记面 ``[homes] runtime_tests``）。

跑法（导入环境由命令/runner 给，本文件不改 sys.path）：
    python3 py/runtime_tests.py --run-manifest <清单件>（清单 schema sihankor-test-manifest@1，files[] 含本件仓根相对位；cwd＝仓根）

"""
from __future__ import annotations
import json
import subprocess
from pathlib import Path

import desk_wake as _wake

GUIDE_STUB = '#!/usr/bin/env python3\n"""替身 guide（单测用）：渲 AGENTS.md。"""\nfrom pathlib import Path\n\nPath("AGENTS.md").write_text("AGENTS-STUB-CANONICAL\\n", encoding="utf-8")\n'

SIH_STUB = ('#!/usr/bin/env python3\n"""替身 runtime/bin/sih（单测用）：渲 HANDBOOK（--check ＝ 逐字节对表）。"""\nimport sys\nfrom pathlib import Path\n\nCANON = "HANDBOOK-STUB-CANONICAL\\n"\np = Path("' + _wake.rel('generated', 'handbook', 'HANDBOOK.md') + '")\nif "--check" in sys.argv:\n    sys.exit(0 if p.is_file() and p.read_text(encoding="utf-8") == CANON else 1)\np.parent.mkdir(parents=True, exist_ok=True)\np.write_text(CANON, encoding="utf-8")\n')

GATES_STUB = '#!/usr/bin/env python3\n"""替身 gates（单测用）：出与真 gates 同形的末行 JSON。"""\nimport json\n\nprint("  [stub] gates 替身跑完")\nprint(json.dumps({"tool": "gates", "status": "ok",\n                  "detail": {"failed": []}, "forms_pending": []}, ensure_ascii=False))\n'

PROBE_GREEN = '"""收口闸探针（二期面沙箱夹具）：一行绿。"""\n\nimport unittest\n\n\nclass Taskbook2ProbeTest(unittest.TestCase):\n    def test_probe_green(self):\n        self.assertTrue(True)\n'

CANNED_OUTPUT = '假后端产出：一单完工的工作（提交＋考题件＋补笔重渲）。\n'

def _git(repo: Path, *args: str, check: bool=True) -> subprocess.CompletedProcess:
    proc = subprocess.run(['git', *args], cwd=str(repo), capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stdout}{proc.stderr}")
    return proc

def _ledger_row(ts: str, commit: str) -> str:
    return json.dumps({'ts': ts, 'commit': commit, 'dirty': False, 'gates': {'自检': 'ok'}, 'gates_sha': 'stub'}, ensure_ascii=False)

def _sandbox(tmp: Path) -> Path:
    """造沙箱仓：master 分支＋替身件＋基线台账行（够跑 dispatch／collect 与合并收尾）。

    替身件位置按键表现值摆：policy 的命形标记与收稿/补笔命令都指现位
    （toolkit/devices/gates/src/gates.py 等）；老位副本留着不碍事（夹具只多几件）。
    """
    repo = tmp / 'repo'
    (repo / 'py').mkdir(parents=True)
    (repo / 'runtime' / 'bin').mkdir(parents=True)
    (repo / 'core' / 'law').mkdir(parents=True)
    (repo.joinpath('toolkit', 'devices', 'gates', 'src')).mkdir(parents=True)
    (repo.joinpath('toolkit', 'devices', 'guide', 'src')).mkdir(parents=True)
    (repo.joinpath('engine', 'runtime', 'cli')).mkdir(parents=True)
    (repo / 'py' / 'guide.py').write_text(GUIDE_STUB, encoding='utf-8')
    (repo / 'py' / 'gates.py').write_text(GATES_STUB, encoding='utf-8')
    (repo / 'runtime' / 'bin' / 'sih').write_text(SIH_STUB, encoding='utf-8')
    (repo.joinpath('toolkit', 'devices', 'gates', 'src', 'gates.py')).write_text(GATES_STUB, encoding='utf-8')
    (repo.joinpath('toolkit', 'devices', 'guide', 'src', 'guide.py')).write_text(GUIDE_STUB, encoding='utf-8')
    (repo.joinpath('engine', 'runtime', 'cli', 'sih')).write_text(SIH_STUB, encoding='utf-8')
    (repo / 'core' / 'law' / 'gate-ledger.ndjson').write_text(_ledger_row('2026-11-16T00:00:00Z', '0' * 40) + '\n', encoding='utf-8')
    _git(repo, 'init', '-b', 'master')
    _git(repo, 'config', 'user.email', 'tb2@example.com')
    _git(repo, 'config', 'user.name', 'tb2')
    _git(repo, 'add', '-A')
    _git(repo, 'commit', '--no-verify', '-m', 'chore: 沙箱基线')
    return repo

def _fake_prober(argv: list[str]) -> tuple[int, str, str]:
    """替身探活（单测用）：零 token 恒绿。"""
    return (0, 'stub', '')

def _fake_agent(with_commit: bool=True, msg: str='feat: tb2 假后端微批（考题件＋补笔）'):
    """假后端（单测用）：在 worktree 里造一单「完工」的工作，并写会话产物。

    with_commit=False 时不提交——用来造 close 五项有红的场景。
    msg 可换提交信息——造「主题行不合固定模板」的负例（merge-review 件1 接进考题用）。
    """

    def runner(argv: list[str], cwd: Path, out_path: Path, err_path: Path) -> int:
        if with_commit:
            probe = cwd.joinpath('toolkit', 'devices', 'taskbook', 'tests', 'unit')
            probe.mkdir(parents=True, exist_ok=True)
            (probe / 'test_tb2_probe.py').write_text(PROBE_GREEN, encoding='utf-8')
            (cwd / 'AGENTS.md').write_text('AGENTS-STUB-CANONICAL\n', encoding='utf-8')
            (cwd / _wake.rel('generated', 'handbook')).mkdir(parents=True, exist_ok=True)
            (cwd / _wake.rel('generated', 'handbook', 'HANDBOOK.md')).write_text('HANDBOOK-STUB-CANONICAL\n', encoding='utf-8')
            _git(cwd, 'add', '-A')
            _git(cwd, 'commit', '--no-verify', '-m', msg)
        out_path.write_text(CANNED_OUTPUT, encoding='utf-8')
        err_path.write_text('', encoding='utf-8')
        return 0
    return runner
