"""手册续鲜批：预算册进指纹＋pre-commit 普通提交自愈 docs/HANDBOOK.md。

钉七件事：
  一 budget-policy.toml 在册（FIXED_INPUTS＋input_files 实点）——inputs_sha 绑真实输入；
  二 改预算册一字，inputs_sha 必换（漏绑＝改册不换指纹的红，修复面盯死）;
  三 预算册经 budget_pointer 真进正文（改数即换投影——依赖是真的，不只是挂在册上）；
  四 钩子面手册续鲜步在位：五门照跑在后，续鲜居尾；
  五 手册过期时，钩子重算并只暂存 docs/HANDBOOK.md（不扫别的脏面），门照过、提交继续；
  六 手册新鲜时，钩子对盘零动作（不重渲不暂存）；
  七 重算本身红（输入坏册）＝失败关闭拦下；门红照旧拦（续鲜不代门放行）。

考法：钩子行为面在临时 fixture 仓真跑 py/hooks/pre-commit（五门用写日志的 stub，
lean 用 stub、python3 钉到当前解释器）；投影与指纹用真 sihruntime.handbook 求值。

钩子契约的每一步依赖都在 fixture 仓里有替身（真件路径下放 stub——位置惯例）：
五门（py/signoff.py 等）＋**页根注入件**（tools/ledger_page_root.sh，R126.1 起
钩子多的一步依赖）。注入件替身按真件旧路形态口径：**静默**（stdout 空、退出码 0）
——真件在旧路形态（read=legacy／write=legacy_only）下就是静默退 0
（真件唯一实现 py/ledger_page_root.py：形态判据＝法源 [page.mode]，旧路形态不打印、
不注入、不报错）；fixture 仓无 law 件也无 py/ledger_page_root.py，故用 stub 占位。
钩子多一步依赖、fixture 跟着补——不是把断言改弱。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
sys.path.insert(0, str(REPO / "py"))
sys.path.insert(0, str(RUNTIME))

from sihruntime import handbook  # noqa: E402
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)

HOOK = PATHS.get("file_py_hooks_pre_commit")

CAPABILITIES = """
[capability.builder]
charter = "构建工（fixture）"
provider = "p"
model = "m"
tools = ["read_file"]
budget_pointer = "budget-policy:agent.builder"
max_turns = 3
"""

# 预算册 fixture：装载面全验（[meta] 四键＋agent 预算三档，context_tokens 正数）。
BUDGETPOL = """
[meta]
ruling_date = "2026-12-01"
ruling_quotes = ["fixture 拍数，非真裁定。"]
calibration = "fixture 未校准"
zero_semantics = "0＝不设（fixture 同口径）"

[[agent]]
name = "builder"
budget = { calls = 7, tokens = 70, context_tokens = 700 }
"""

PLAN = """
[plan.p]
description = "fixture 计划"

[[plan.p.step]]
id = "s"
capability = "builder"
needs = []
"""

TASKS = """
[task.t]
description = "fixture 任务"
plan = "p"
profile = "bugfix"
gate = "tests_pass"
"""

RENDER = """
[[slot]]
kind = "task"
to = "user"
order = 10
"""

CONTEXT = """
[model]
name = "context"

[[formula]]
fact_id = "CTX-01"
semantic_label = "上下文分节装配"
"""

BLOB = """
[model]
name = "blobstore"

[[formula]]
fact_id = "BLOB-01"
semantic_label = "往返恒等"
"""

SIGNPOL = """
[packet]
store = "generated/model/signoff-packets"
"""

BANK = """
[bank]
id = "probe-bank"

[run]
max_tokens = 1
max_rounds = 1

[[question]]
id = "probe/one"
book = "questions/probe.toml"
"""

QUESTION = """
[question]
id = "probe/one"
category = "bugfix"
enabled = true

[question.source]
origin = "self:probe"

[question.env]
form = "local-venv"
"""

# 能力面名用 builder（新旧同形）——canonical 映射两侧同值，fixture 的 policy stub
# 不影响投影（真 policy.py 拖真 devices.py，fixture 不需要那副行李）。
POLICY_STUB = '''\
def canonical_capability(name: str) -> str:
    """fixture 同形映射：能力面名原样返回。"""
    return str(name)
'''

SIH_WRAPPER = '''#!/usr/bin/env python3
"""fixture sih：直连真 handbook（只绕过 cli 大门——本考盯钩子与投影，不盯 cli）。"""
import sys as _sys
from pathlib import Path as _Path

# 树锚前言（R143.1 同款习语）：fixture 仓自带总台登记面（_face.stage_host_face
# 搬入），自本件位置上行找 py/boot.py（唯一名锚）喂搜索路径；找不到即停。
for _cand in _Path(__file__).resolve().parents:
    if (_cand / "py" / "boot.py").is_file():
        if str(_cand / "py") not in _sys.path:
            _sys.path.insert(0, str(_cand / "py"))
        break
else:
    raise SystemExit("boot_not_found：fixture 未带总台登记面")
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
from sihruntime import handbook  # noqa: E402
argv = _sys.argv[1:]
if argv and argv[0] == "handbook":   # 与 cli 同形：先吃掉子命令再进 handbook.main
    argv = argv[1:]
_sys.exit(handbook.main(argv))
'''

#: 五门 stub（marker 写进 gate-log.txt——$() 会吞 stdout，日志文件是「门跑过了」的实证）。
GATE_STUBS = (
    ("py/signoff.py", "stub-signoff"),
    ("py/lean_sketch.py", "stub-lean"),
    ("py/tide_poc.py", "stub-tide"),
    ("py/platec.py", "stub-platec"),
    ("py/enforcement_registry.py", "stub-enforcement"),
)


def _stub_source(marker: str, code: int) -> str:
    return ("import sys\n"
            f"open('gate-log.txt', 'a', encoding='utf-8').write('{marker}\\n')\n"
            f"print('{marker}')\n"
            f"sys.exit({code})\n")


#: 页根注入件 stub（R126.1 起钩子多的一步依赖）——真件路径 **tools/ledger_page_root.sh**，
#: 真件是 **sh 壳**（钩子以 `sh tools/ledger_page_root.sh` 调它）⇒ 替身同款是 sh 脚本、
#: 同款落在真件的相对路径下（位置惯例同其余 stub）。
#: 旧路形态口径（真件唯一实现 py/ledger_page_root.py 的旧路分支）：**静默**——
#: stdout 空（钩子把 stdout 当页根收：空即不注入 SIH_LEDGER_HOME；非空即注入假页根，
#: 那是真件旧路形态不会有的行为）、stderr 空、退出码 0（不报错）、stdin 不取。
#: 真件旧路形态即此形状（read=legacy／write=legacy_only ⇒ 不打印、不注入、不报错）。
#: 证据面同其余 stub：marker 写 gate-log.txt（证明这一步真跑了——日志文件不是
#: stdout，钩子不收它，故不破坏上面的 stdout 空口径）。
PAGE_ROOT_STUB = """#!/bin/sh
# 夹具替身：页根注入件（旧路形态静默——stdout/stderr 空、退出码 0）。
printf '%s\\n' 'stub-page-root' >> gate-log.txt
exit 0
"""


def _write_inputs(root: Path) -> None:
    # 总台登记面先行（B023 步2：引导件＋键表＋根设备＋根标记——被测 handbook 链
    # 在夹具仓里 import boot／按键取位的面）。一份实现＝_face.stage_host_face。
    import _face  # noqa: PLC0415  共享搬运件（_mutation_kit._stage 同调它）
    _face.stage_host_face(root)
    files = {
        "runtime/agents/capabilities.toml": CAPABILITIES,
        "runtime/agents/plan.toml": PLAN,
        "runtime/agents/tasks.toml": TASKS,
        "runtime/agents/render_policy.toml": RENDER,
        "core/mathematical-model/context.toml": CONTEXT,
        "core/mathematical-model/blobstore.toml": BLOB,
        "core/law/signoffs.ndjson": "",
        "core/law/signoff-policy.toml": SIGNPOL,
        "core/law/assets.toml": "",
        "core/law/budget-policy.toml": BUDGETPOL,
        "runtime/sihruntime/devices.py": "PLATES = {}\n",
        "runtime/sihruntime/gates.py": "GATES = {}\n",
        "runtime/bench/bank.toml": BANK,
        "runtime/bench/questions/probe.toml": QUESTION,
        # 门 stub 的日志面不进盘面（porcelain 对表只看真改动）。
        ".gitignore": "gate-log.txt\n",
    }
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    # 手册生成器本体真件抄入（canon／budget_policy 是 handbook 的相对 import 依赖）；
    # __init__ 用空壳——fixture 包只装 handbook 一角，不拖整包。
    dst = root / "runtime" / "sihruntime"
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "__init__.py").write_text("", encoding="utf-8")
    for name in ("handbook.py", "canon.py", "budget_policy.py"):
        shutil.copyfile(RUNTIME / "sihruntime" / name, dst / name)
    (dst / "policy.py").write_text(POLICY_STUB, encoding="utf-8")
    sih = root / "runtime" / "bin" / "sih"
    sih.parent.mkdir(parents=True, exist_ok=True)
    sih.write_text(SIH_WRAPPER, encoding="utf-8")


def _write_py_stubs(root: Path, signoff_exit: int) -> None:
    for rel, marker in GATE_STUBS:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        code = signoff_exit if rel == "py/signoff.py" else 0
        path.write_text(_stub_source(marker, code), encoding="utf-8")


def _write_page_root_stub(root: Path) -> None:
    """页根注入件的替身（钩子 R126.1 起多的一步依赖）——落在真件的相对路径下。

    真件 `tools/ledger_page_root.sh` 是 sh 壳（钩子以 `sh tools/ledger_page_root.sh`
    调它），故替身同款是 sh 脚本、写在同一相对路径（位置惯例同其余 stub）。
    形状＝真件旧路形态：静默、不注入、退出码 0（真件在 read=legacy／write=legacy_only
    下正是此形状：不打印、不注入、不报错）。
    """
    path = root / "tools" / "ledger_page_root.sh"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(PAGE_ROOT_STUB, encoding="utf-8")


def _git_env(root: Path) -> dict:
    """干净环境：剥 GIT_*（防外仓劫持）；stub bin 排 PATH 最前（lean＋python3 钉死）。"""
    stub_bin = root / "stub-bin"
    stub_bin.mkdir(exist_ok=True)
    lean = stub_bin / "lean"
    lean.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    lean.chmod(0o755)
    python3 = stub_bin / "python3"
    if not python3.exists():
        python3.symlink_to(sys.executable)
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("GIT_")}
    env["PATH"] = os.pathsep.join([str(stub_bin), env.get("PATH", "")])
    return env


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(root),
                          env=_git_env(root), capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} 红：{proc.stderr}")
    return proc.stdout


def _build_fixture(case: unittest.TestCase, signoff_exit: int = 0) -> Path:
    """fixture 仓：五门 stub＋页根注入件 stub＋真 handbook 投影，基线提交里手册是新鲜投影。"""
    td = tempfile.TemporaryDirectory()
    case.addCleanup(td.cleanup)
    root = Path(td.name)
    _write_inputs(root)
    _write_py_stubs(root, signoff_exit)
    _write_page_root_stub(root)
    _git(root, "init")
    _git(root, "config", "user.email", "fixture@example.invalid")
    _git(root, "config", "user.name", "fixture")
    _git(root, "config", "commit.gpgsign", "false")
    # 钩子隔离：本地 hooksPath 指空目录（防全局/外仓钩子劫持 fixture 提交）。
    empty_hooks = root / "stub-hooks"
    empty_hooks.mkdir(exist_ok=True)
    _git(root, "config", "core.hooksPath", str(empty_hooks))
    proc = subprocess.run(["python3", "runtime/bin/sih", "handbook"], cwd=str(root),
                          env=_git_env(root), capture_output=True, text=True)
    case.assertEqual(proc.returncode, 0, proc.stderr)
    _git(root, "add", "-A")
    _git(root, "commit", "-m", "fixture baseline", "--no-verify")
    return root


def _porcelain(root: Path) -> list[str]:
    out = _git(root, "status", "--porcelain")
    return [line for line in out.splitlines() if line.strip()]


class BudgetPolicyFingerprintTest(unittest.TestCase):
    """预算册是手册真实输入：在册、进指纹、进正文。"""

    def test_budget_policy_is_fixed_input(self):
        # FIXED_INPUTS 的表示形自 B019 起为「(键, 键内相对…)」对——语义不变：
        # 预算册必须在册（键 core_law／budget-policy.toml）且进 input_files 实点。
        self.assertIn(("core_law", "budget-policy.toml"), handbook.FIXED_INPUTS)
        rels = {path.relative_to(REPO).as_posix()
                for path in handbook.input_files(REPO)}
        self.assertIn("core/law/budget-policy.toml", rels)

    def test_inputs_sha_binds_budget_policy_content(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_inputs(root)
            before = handbook.inputs_sha(root)
            pol = root / "core" / "law" / "budget-policy.toml"
            pol.write_text(pol.read_text(encoding="utf-8")
                           .replace("calls = 7", "calls = 8"), encoding="utf-8")
            self.assertNotEqual(handbook.inputs_sha(root), before)

    def test_render_reads_budget_policy_through_pointer(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_inputs(root)
            self.assertIn("| builder | 1 | 7/70/700 |", handbook.render(root))
            pol = root / "core" / "law" / "budget-policy.toml"
            pol.write_text(pol.read_text(encoding="utf-8")
                           .replace("calls = 7", "calls = 8"), encoding="utf-8")
            # 只改 calls 一档：该档换、他档不动——正文真读册，不是抄死值。
            self.assertIn("| builder | 1 | 8/70/700 |", handbook.render(root))


class HookAutoRefreshTest(unittest.TestCase):
    """pre-commit 手册续鲜：过期自愈随本笔、新鲜零动作、重算红拦、门红照拦。"""

    def test_hook_still_runs_gates_and_refresh_is_last(self):
        src = HOOK.read_text(encoding="utf-8")
        for needle in ("py/signoff.py check", "py/lean_sketch.py --all --semantic",
                       "py/tide_poc.py --hook", "py/platec.py --staged",
                       "py/enforcement_registry.py --staged"):
            self.assertIn(needle, src, f"续鲜批不得动既有门：{needle}")
        self.assertIn("runtime/bin/sih handbook --check", src)
        self.assertIn("git add docs/HANDBOOK.md", src)
        self.assertLess(
            src.index("py/enforcement_registry.py --staged"),
            src.index("runtime/bin/sih handbook --check"),
            "手册续鲜步必须居五门之后（不代门放行）")

    def test_hook_depends_on_page_root_injector(self):
        """钩子契约多的一步依赖＝页根注入件（R126.1）——夹具仓跟着补，契约不许悄悄少一步。

        钩子在五门之前先取页根（tools/ledger_page_root.sh）：取不到／环境值与法源
        不一致 ⇒ 明报红、不退旧面。钩子契约多这一步 ⇒ 跑钩子的夹具仓必须备同款替身
        （本件在 fixture 仓的 tools/ledger_page_root.sh 放静默 stub）。
        """
        src = HOOK.read_text(encoding="utf-8")
        self.assertIn("tools/ledger_page_root.sh", src,
                      "钩子契约少了一步依赖：页根注入件")
        self.assertLess(
            src.index("tools/ledger_page_root.sh"),
            src.index("py/signoff.py check"),
            "页根注入件步须在五门之前（页账形态下先给页根再走门）")

    def test_page_root_injector_stub_is_silent_in_legacy_form(self):
        """注入件替身＝真件旧路形态：静默（stdout 空、stderr 空）、退出码 0。

        为什么 stdout 必须空：钩子把注入件的 stdout 当页根收（`page_root="$(sh
        tools/ledger_page_root.sh)"`）——非空即注入一个假页根（真件旧路形态不会
        有这行为）。stderr 空＝不报错；退出码 0＝钩子不放红。
        """
        root = _build_fixture(self)
        proc = subprocess.run(["sh", "tools/ledger_page_root.sh"], cwd=str(root),
                              env=_git_env(root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stdout, "", "注入件替身吐了东西——钩子会把它当页根收")
        self.assertEqual(proc.stderr, "", "注入件替身报了错——真件旧路形态是静默的")

    def test_stale_handbook_regenerated_and_staged_only_itself(self):
        root = _build_fixture(self)
        pol = root / "core" / "law" / "budget-policy.toml"
        pol.write_text(pol.read_text(encoding="utf-8")
                       .replace("calls = 7", "calls = 8"), encoding="utf-8")
        proc = subprocess.run(["sh", str(HOOK)], cwd=str(root),
                              env=_git_env(root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("[handbook 续鲜]", proc.stdout)
        self.assertEqual((root / "docs" / "HANDBOOK.md").read_text(encoding="utf-8"),
                         handbook.render(root))
        staged = _porcelain(root)
        self.assertIn("M  docs/HANDBOOK.md", staged)
        # 只暂存手册本身——预算册的改动留在暂存区外（不扫别的脏面）。
        self.assertIn(" M core/law/budget-policy.toml", staged)
        log = (root / "gate-log.txt").read_text(encoding="utf-8")
        for _rel, marker in GATE_STUBS:
            self.assertIn(marker, log, f"门没跑：{marker}")

    def test_fresh_handbook_is_noop(self):
        root = _build_fixture(self)
        proc = subprocess.run(["sh", str(HOOK)], cwd=str(root),
                              env=_git_env(root), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("[handbook 续鲜]", proc.stdout)
        self.assertEqual(_porcelain(root), [])
        log = (root / "gate-log.txt").read_text(encoding="utf-8")
        for _rel, marker in GATE_STUBS:
            self.assertIn(marker, log)

    def test_generation_failure_fails_closed(self):
        root = _build_fixture(self)
        (root / "core" / "law" / "budget-policy.toml").write_text(
            "budget = { calls = }\n", encoding="utf-8")  # 坏册：check 与重算都红
        proc = subprocess.run(["sh", str(HOOK)], cwd=str(root),
                              env=_git_env(root), capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("[handbook 续鲜拦]", proc.stdout)
        staged = _porcelain(root)
        self.assertNotIn("M  docs/HANDBOOK.md", staged)  # 不落半份手册
        self.assertIn(" M core/law/budget-policy.toml", staged)

    def test_failing_gate_blocks_despite_fresh_handbook(self):
        root = _build_fixture(self, signoff_exit=1)
        proc = subprocess.run(["sh", str(HOOK)], cwd=str(root),
                              env=_git_env(root), capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("[GRA-14 拦]", proc.stdout)
        self.assertEqual(_porcelain(root), [])
        log = (root / "gate-log.txt").read_text(encoding="utf-8")
        self.assertIn("stub-signoff", log)
        self.assertNotIn("stub-tide", log)  # 门红即停，后续门与续鲜步都不该跑


if __name__ == "__main__":
    unittest.main()
