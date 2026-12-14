"""真机运行时（runtime-tests）——runtime 侧考题真跑（门「真机运行时」）。

用法：
    runtime-tests          # 门面：照覆盖面册钉面逐件真跑（每件独立进程）
    runtime-tests --stats  # 读数（钉面清单，不跑）
    runtime-tests --gate-delta <行1> <行2>   # 门禁台账任意两行现算
    runtime-tests --gen-manifest [清单件]    # 从归属表生成显式文件清单（无通配）
    runtime-tests --run-manifest <清单件>    # 照清单逐件一进程，输出「测试全名→结果」；--for-diff <基点>..<尖> 按改动挑测试（只读）
退出码：0＝全绿；1＝有红；2＝用法错。

门禁台账现算模式（--gate-delta，行1＝上版／行2＝本次）：
    逐门算三清单——Δ_hurt（上版能过这次改坏）／Δ_gap（两版都不行）／已愈（上版红本次绿）。
    行选择器＝台账行号（1 起）或 commit 前缀。纯报告：只读台账，不改任何状态。
    手册（known-reds.toml）与现算的优先级注记住手册件注释面：
    现算为主（台账里有的红一律现算点名），手册只补账外红（环境类、台账里没有的）。
    现算连续 N 批覆盖同名红 → 该手册条目列「可删候选」（N 住册，不写死在代码里）。

判据住法源侧门接线册（键 core_law／gate-wiring.toml）（[[gate]] name="真机运行时" 的 pin 面＝钉面清单），
代码只求值：一件钉面＝一件 runtime 考题件，门跑的时候就在跑它。
每件独立进程跑（跨件状态不串：runtime 考题多有全局态打桩，串跑会互相污染）。
跑法与测试面既有约定同款：cwd＝运行时树（按归属：键 engine_runtime 的现行位），
PYTHONPATH 指向仓根＋共享库导入面＋清单行 import_keys 指到的目录。
测试解释器需 zstd 后端：第三方 zstandard 或 Python 3.14 标准库 compression.zstd
（无后端时 blobstore／memory 钉面红＝环境红，门 JSON detail 的 python／zstd 两格供分辨）。
"""
from __future__ import annotations
import desk_wake as _wake
import ast
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from boot import import_surface_dirs
ROOT = _wake.project_dir(Path(__file__))
import pathreg
LAW_PATH = _wake.path_join('core_law', 'gate-wiring.toml')
REGISTRY_PATH = _wake.path_join('core_law', 'enforcement-registry.toml')
POLICY_PATH = _wake.path_join('core_law', 'taskbook-policy.toml')
CLI_NAME = 'runtime-tests'
OWNER_TABLE_KEY = 'runtime_tests_config'
OWNER_TABLE_NAME = 'ownership.csv'
MANIFEST = _wake.path_join('generated', 'test-manifest.json')
MANIFEST_SCHEMA = 'sihankor-test-manifest@1'

def owner_table_path() -> Path:
    """归属表位置：设备配置位键＋件名（不拼布局字面）。"""
    return _wake.path_join(OWNER_TABLE_KEY, OWNER_TABLE_NAME)

def _runtime_tree() -> Path:
    """runtime 树＝键 ``engine_runtime`` 的现行位（按键取，不按相邻推目录）。

    该键本批解封、**仅限取位**（导入位／cwd 锚）：runtime 作用域未代裁，
    本键不许当搬迁依据——搬 runtime 下的件仍以 path-map 逐行为准。
    """
    return _wake.path('engine_runtime')

def _test_import_path(import_keys: list[str], start_dir: Path | None=None, rel: str | None=None) -> str:
    """测试进程 PYTHONPATH：仓根＋**导入面目录集**＋固定通道＋按键补目录＋**本家 tests 根**。

    导入面目录集＝装配面（按登记面取）装好的那些目录——设备 ``src/`` 目录与共享夹具
    的家都在里面（R114.2／R125.3）；**不逐键拼、不写死键名**。现布局下它＝``py/``，
    与改前逐字节相同。

    ``start_dir``＝本次 discover 的起点目录（测试件自己的目录；不给＝不做下面这一步）。
    给了才按两个键位补目录（位置一律按键取，B-05 第一段）：

      * ``tests``——测试件自己所在的目录（现布局＝runtime/tests）；
      * ``runtime_tests_fixtures``——跑测器设备自有的测试目录（测试辅助件的家：
        ``_control_env``／``_face``／``_mutation_kit``／``_tb_cli`` 等按搬家表搬去
        那里后，测试件靠**同目录裸导入**找它们；不喂＝搬后 50 余件报
        ``No module named '_control_env'``）。

    ``rel``＝测试件的仓根相对位；给了就把**它自己那个家**的 tests 根目录也装进
    搜索路径（R209：家由**归属表**说了算，不由测试件自己说了算）——本家跨目录取得到，
    别家的取不到（不开跨家的路）。见 :func:`home_tests_roots`。

    **两条不加**（保住现布局子进程 PYTHONPATH 逐字节不变，R129.1／R134.1）：
      ① 不在盘上的不加（现布局夹具目录还没搬、不存在）；
      ② 就是本次 discover 起点目录的不加（unittest discover 本就把起点目录放进
         子进程搜索路径——再加一遍是重复，且会把现布局读数字节改样）。
    """
    parts = [str(ROOT), *import_surface_dirs(ROOT), str(_runtime_tree())]
    if start_dir is not None:
        start = Path(start_dir).resolve()
        for key in ('tests', 'runtime_tests_fixtures'):
            try:
                extra = _wake.path_unchecked(key)
            except Exception:
                continue
            if not extra.is_dir() or extra.resolve() == start:
                continue
            parts.append(str(extra))
    if rel:
        roots, _why = home_tests_roots(rel)
        for root in roots:
            if str(root) not in parts and root.is_dir():
                parts.append(str(root))
    for key in import_keys:
        parts.append(str(_wake.path(key)))
    return os.pathsep.join(parts)

#: 归属表（path→行）缓存；家由归属表说了算（R209）。
_OWNERSHIP: dict[str, dict] | None = None

def ownership_rows() -> dict[str, dict]:
    """归属表（path→行）——读一次缓存（读不出＝空表⇒本件无归属行⇒记红）。"""
    global _OWNERSHIP
    if _OWNERSHIP is None:
        import csv
        try:
            with owner_table_path().open(encoding='utf-8') as fh:
                _OWNERSHIP = {str(row.get('path')): row for row in csv.DictReader(fh)}
        except OSError:
            _OWNERSHIP = {}
    return _OWNERSHIP

def _home_root_of(rel: str) -> Path | None:
    """按路径认「自己那个家」的 tests 根（设备／验收／运行时包三种形）。

    路径片段逐段比（不写 ('键','片段') 形的常量——那是把位置知识写进常量，闸不许）。
    """
    parts = rel.split('/')
    if len(parts) > 3 and parts[0] == 'toolkit' and parts[1] == 'devices' and parts[3] == 'tests':
        return Path(*parts[:4])
    if len(parts) > 2 and parts[0] == 'tests' and parts[1] == 'acceptance':
        return Path(*parts[:3])
    if len(parts) > 2 and parts[0] == 'engine' and parts[1] == 'runtime':
        if len(parts) > 3 and parts[3] == 'tests':
            return Path(*parts[:4])
        if parts[2] == 'tests':
            return Path(*parts[:3])
    return None

#: cross-context 行写两个家时，那两个家的 tests 根（按家名认；盘上不在则不加）。
_CROSS_HOME_ROOT = {
    'runtime': Path(_wake.rel('tests')),
    'bench': Path(_wake.rel('runtime_bench', 'tests')),
    'chat': Path(_wake.rel('toolkit_devices', 'chat-entry', 'tests')),
    'taskbook': Path(_wake.rel('toolkit_devices', 'taskbook', 'tests')),
}

def home_tests_roots(rel: str) -> tuple[list[Path], str]:
    """这件测试**自己那个家**（含 cross-context 的两个家）的 tests 根目录。

    认家按**归属表行**（R209：家由归属表说了算）：
      设备测试件＝``toolkit/devices/<名>/tests``；验收件＝``tests/acceptance/<名>``；
      ``engine/runtime/<名>/tests``；归属表写两个家（``cross-context:A+B``）的两个都加。
    **无归属行 ⇒ 不加（并记红：家不许测试件自报）**。
    """
    row = ownership_rows().get(rel)
    if row is None:
        return ([], '违例：测试件不在归属表（无归属行）——家由归属表说了算，不许测试件自报')
    owner = str(row.get('owner') or '')
    if owner.startswith('cross-context:'):
        roots: list[Path] = []
        for name in owner.split(':', 1)[1].split('+'):
            candidate = _CROSS_HOME_ROOT.get(name.strip())
            if candidate is not None and candidate.is_dir() and candidate not in roots:
                roots.append(candidate)
        return (roots, '')
    root = _home_root_of(rel)
    return ([root] if root is not None else [], '')

def _known_red_file(rel_in_runtime: str) -> Path:
    """红名单条目的件路径：仓根相对串先按键解析；``tests/…`` 形经 ``tests`` 键组合（旧形照旧）。"""
    try:
        candidate = _wake.resolve_declared(rel_in_runtime)
    except pathreg.PathregError:
        return _known_red_file_by_tests_key(rel_in_runtime)
    if candidate.is_file():
        return candidate
    return _known_red_file_by_tests_key(rel_in_runtime)

def _known_red_file_by_tests_key(rel_in_runtime: str) -> Path:
    """旧形（原 ``_known_red_file`` 的 ``tests/…`` 分支，一字不改）。"""
    head, _, tail = rel_in_runtime.partition('/')
    if head == 'tests' and tail:
        return _wake.path_join('tests', *tail.split('/'))
    return _wake.path('tests') / rel_in_runtime

def ledger_path() -> Path:
    """门禁台账路径（判据住法源侧政策件 [close].ledger_path，不写死）。

    注册表登记的是仓根相对串：按 ``PATHS.resolve_declared`` 归到键解析（路 A 更正 API）。
    """
    try:
        doc = tomllib.loads(POLICY_PATH.read_text(encoding='utf-8'))
        rel = str((doc.get('close') or {}).get('ledger_path') or '').strip()
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        rel = ''
    if not rel:
        return _wake.path_unchecked('gate_ledger')
    return _wake.resolve_declared(rel)

def load_ledger_rows(path: Path) -> list[dict]:
    """读台账行（只读；坏行跳过不猜——行序即批次序）。"""
    rows: list[dict] = []
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return rows
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            rows.append(data)
    return rows

def select_row(rows: list[dict], selector: str) -> int:
    """行选择器＝行号（1 起）或 commit 前缀；命中多行即拒（不猜）。"""
    sel = str(selector).strip()
    if sel.isdigit():
        idx = int(sel) - 1
        if 0 <= idx < len(rows):
            return idx
        raise ValueError(f'台账行号越界：{sel}（台账共 {len(rows)} 行）')
    hits = [i for i, r in enumerate(rows) if str(r.get('commit', '')).startswith(sel)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise ValueError(f'台账里没有匹配 {sel} 的行')
    raise ValueError(f'匹配 {sel} 的行有多条（{len(hits)} 条）——请给更长的 commit 前缀或行号')

def red_set(row: dict) -> set[str]:
    """一行台账里的红门名（状态非 ok 即红）。"""
    gates = row.get('gates')
    if not isinstance(gates, dict):
        return set()
    return {str(k) for k, v in gates.items() if v != 'ok'}

def gate_delta(rows: list[dict], i1: int, i2: int) -> dict:
    """逐门差分三清单（零参数：无锚定假设、不看手册、不看法面——纯台账两行相减）。

    Δ_hurt＝上版能过这次改坏（行1 绿、行2 红）；Δ_gap＝两版都不行；
    已愈＝上版红本次绿。
    """
    r1 = red_set(rows[i1])
    r2 = red_set(rows[i2])
    return {'hurt': sorted(r2 - r1), 'gap': sorted(r1 & r2), 'healed': sorted(r1 - r2)}

def retire_candidates(rows: list[dict], i2: int, known: dict[str, dict], n_batches: int) -> list[str]:
    """手册可删候选：现算连续 N 批覆盖同名红 → 手册条目即可删（人删，工具只点名）。

    「覆盖」＝该红在连续 N 批的两两相邻批里都在册（即持续在册红）。
    """
    out: list[str] = []
    if n_batches < 1 or i2 < n_batches:
        return out
    for name in sorted(known):
        if not name.startswith('gate:'):
            continue
        gate = name[len('gate:'):]
        covered = True
        for k in range(i2 - n_batches, i2 + 1):
            if gate not in red_set(rows[k]):
                covered = False
                break
        if covered:
            out.append(gate)
    return out

def load_pin(path: Path=LAW_PATH) -> tuple[list[str], list[str]]:
    """装载覆盖面册取本门钉面（失败关闭）：段缺／名单缺／件不在盘即红。"""
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return ([], [f'覆盖面册读不了（fail-closed）：{exc}'])
    for g in doc.get('gate') or []:
        if not isinstance(g, dict) or g.get('cli') != CLI_NAME:
            continue
        pin = g.get('pin')
        if not isinstance(pin, list) or not pin:
            return ([], [f"覆盖面册门 {g.get('name')!r} 缺 pin（钉面清单空＝门跑不了任何东西）"])
        for p in pin:
            target = _wake.resolve_declared(p)
            if not Path(target).is_file():
                problems.append(f'钉面件不在盘：{p}')
        return ([str(p) for p in pin], problems)
    return ([], [f'覆盖面册无 cli={CLI_NAME} 的门段（本门判据缺位）'])

LEDGER_ENV_KEYS = ("SIH_LEDGER_HOME", "SIH_LEDGER_DB", "SIH_LEDGER_MODE_SESSION")
WAKE_LEDGER_VALUES = ("sandbox", "none")


#: 跑完是否留沙盒（--keep-sandboxes；排错用）。
KEEP_SANDBOXES = False
_LEDGER_ENV_NAMES: set[str] | None = None
#: 登记面查不到出处、只在代码里读的旗（报告用；照清不误）。
LEDGER_ENV_UNREGISTERED: list[str] = []


class LedgerEnvError(Exception):
    """清洗名单取不出来（登记面读不出）——失败关闭：该件记红，不起测试子进程。"""


def _ledger_env_names() -> set[str]:
    """要清掉的「账本与位置类」环境变量名——**从登记面与设备码取，不手写清单**。

    来源：①``core/paths.toml`` 各键 ``env``／``legacy_env`` 栏里账本／页根／授权类；
          ②账本与签名设备登记的旗常量（``page_ledger.policy``／``ledgerdb``／``signoff``）；
          ③读这些旗的仓内件（路名含 ledger／signoff 的 .py／.sh，正则抽 ``SIH_*``）；
          ④跑测器自己递的 ``SIH_DESK_LEDGER``／``SIH_DESK_TICKET``。
    """
    global _LEDGER_ENV_NAMES
    if _LEDGER_ENV_NAMES is not None:
        return _LEDGER_ENV_NAMES
    import re as _re
    names: set[str] = set()
    kind = _re.compile(r"LEDGER|SIGNOFF|PAGE|CUTOVER|WRITER|AUTHORIZED")
    try:
        doc = tomllib.loads((_wake.path('core_law').parent / 'paths.toml').read_text(encoding='utf-8'))
    except Exception as exc:                                     # noqa: BLE001 登记面读不出＝记违例
        raise LedgerEnvError(f"登记面读不出（core/paths.toml）：{exc}") from None
    for row in doc.get('paths') or []:
        for field in ('env', 'legacy_env'):
            raw = row.get(field)
            values = [raw] if isinstance(raw, str) else list(raw or [])
            for value in values:
                name = str(value or '').strip()
                if name and kind.search(name):
                    names.add(name)
    try:
        import page_ledger.policy as plp
        names.update(str(x) for x in plp.OLD_MODE_ENV_FLAGS)
        names.add(str(plp.SESSION_MODE_ENV))
    except Exception:                                             # noqa: BLE001
        pass
    try:
        import ledgerdb as ldb
        names.add(str(ldb._WRITE_AUTHORIZATION_ENV))              # noqa: SLF001 登记常量
    except Exception:                                             # noqa: BLE001
        pass
    try:
        import signoff as so
        names.add(str(so.SIGNOFF_PAGE_FLAG_ENV))
        names.add(str(so.SIGNOFF_PAGE_READ_ENV))
    except Exception:                                             # noqa: BLE001
        pass
    # ③ 读旗的仓内件（只扫路名含 ledger／signoff 的文本件）
    try:
        listed = subprocess.run(['git', '-C', str(ROOT), 'ls-files'], capture_output=True,
                                text=True).stdout.splitlines()
        for rel in listed:
            if not rel.endswith(('.py', '.sh')):
                continue
            lowered = rel.lower()
            if 'ledger' not in lowered and 'signoff' not in lowered:
                continue
            try:
                text = _wake.path_join('repo_root', *rel.split('/')).read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            for token in _re.findall(r'\bSIH_[A-Z0-9_]+\b', text):
                # 只收**完整**变量名：每段非空（末段不许是残段，如 SIH_LEDGER_）
                if not _re.fullmatch(r'SIH_[A-Z0-9]+(?:_[A-Z0-9]+)*', token):
                    continue
                if kind.search(token):
                    names.add(token)
    except Exception:                                             # noqa: BLE001
        pass
    names.update(('SIH_DESK_LEDGER', 'SIH_DESK_TICKET'))
    disclosed = sorted(set(names))
    _LEDGER_ENV_NAMES = set(disclosed)
    return _LEDGER_ENV_NAMES


def _scrub_ledger_env(env: dict) -> dict:
    """清掉继承来的账本／位置类环境值（只清登记面认得的那一批）。"""
    names = _ledger_env_names()
    return {k: v for k, v in env.items() if k not in names}

def _wake_decl(rel: str) -> tuple[dict | None, str]:
    """读测试件的模块级 ``__wake__``（ast 取字面量；**不 import 测试件**）。"""
    try:
        target = _wake.resolve_declared(rel)
    except pathreg.PathregError as exc:
        return (None, f"违例：件位解析不成（{exc}）")
    if not target.is_file():
        return (None, f"违例：测试件不在盘：{rel}")
    try:
        tree = ast.parse(target.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError as exc:
        return (None, f"违例：测试件语法坏（{exc.lineno}）")
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id == "__wake__":
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                return (None, "违例：__wake__ 不是字面量")
            return (value if isinstance(value, dict) else None,
                    "" if isinstance(value, dict) else "违例：__wake__ 不是 dict")
    return (None, "违例：缺 __wake__（测试参数不自包含）")


def _ledger_child_env(rel: str) -> tuple[dict, str]:
    """按测试件自述给子进程的账本环境。

    返回 ``(env_patch, problem)``：``env_patch`` 里值为 ``None`` 表示**从子进程环境里删掉**
    该变量（``ledger=none`` 的负例要的正是「账本没给」）；``problem`` 非空＝该件违例记红。
    """
    try:
        names = _ledger_env_names()
    except LedgerEnvError as exc:
        return ({}, f"违例：{exc}")
    decl, why = _wake_decl(rel)
    if decl is None:
        return ({}, why or "违例：__wake__ 缺失")
    ledger = str(decl.get("ledger") or "")
    if ledger == "sandbox":
        import desk_gateway  # noqa: PLC0415 经总台建沙盒（总台侧唯一建设点）
        made = desk_gateway.make_test_ledger(ROOT)
        patch = {k: made["env"].get(k) for k in LEDGER_ENV_KEYS}
        patch["SIH_DESK_LEDGER"] = json.dumps(made["ctx"], ensure_ascii=False)
        patch["SIH_DESK_TICKET"] = str(made.get("ticket") or "")   # 只递票的 id 串（整张票走 SIH_LEDGER_MODE_SESSION）
        return (patch, "")
    if ledger == "none":
        patch = {k: None for k in LEDGER_ENV_KEYS}
        patch["SIH_DESK_LEDGER"] = None
        return (patch, "")
    return ({}, f"违例：__wake__.ledger={ledger!r} 不在闭集 {WAKE_LEDGER_VALUES}")


def _apply_patch(env: dict, patch: dict) -> dict:
    out = dict(env)
    for key, value in patch.items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = value
    return out

def run_one(rel: str) -> tuple[bool, str]:
    """一件钉面＝一个独立进程的真跑（cwd＝运行时树，导入环境与 runner 同一套）。"""
    name = Path(rel).name
    env = dict(os.environ)
    env['PYTHONPATH'] = _test_import_path([], start_dir=_wake.path('tests'), rel=rel)
    env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
    argv = ['discover', '-s', str(_wake.path('tests')), '-p', name]
    patch, why = _ledger_child_env(rel)
    if why:
        return (False, why)
    proc = subprocess.run([sys.executable, str(_WAKE_CHILD_FILE), *argv], cwd=str(_runtime_tree()),
                          env=_wake_env(_apply_patch(_scrub_ledger_env(env), patch), ROOT),
                          capture_output=True, text=True, timeout=600)
    tail = [ln for ln in (proc.stdout + proc.stderr).strip().splitlines() if ln.strip()]
    return (proc.returncode == 0, tail[-1][:160] if tail else '')

#: 子进程唤醒引导（R165/R178）：测试件自己不再找根、导入期就要唤醒上下文——
#: 由跑测器（经总台起）在子进程开跑**之前**把上下文建好，再交给 unittest。
#:
#: 形态＝**件**（不是 ``-c`` 字符串）：multiprocessing 的 spawn 子进程会重放主模块
#: （``_fixup_main_from_path``），主模块是件时重放会把唤醒引导在子进程里也跑一遍——
#: 子进程因此也拿到唤醒上下文（否则它 import 产品件即 not_woken）。
#: 引导件自己只做两件事：建上下文＋（仅 ``__main__`` 时）跑 unittest。
_WAKE_CHILD_FILE = Path(__file__).resolve().with_name('_wake_child.py')


def _wake_env(env: dict, root: Path) -> dict:
    out = dict(env)
    out["SIH_DESK_PROJECT_DIR"] = str(root)
    return out

def env_readings() -> dict:
    """门 JSON 的环境两格：解释器版本＋zstd 后端在不在。

    子进程统一用 sys.executable 起，同一门换解释器跑读数不同：门读数必须
    能分辨「代码红」还是「环境红」（无 zstd 后端时 blobstore／memory 钉面红）。
    blobstore 导入失败（路径不通／库坏）＝zstd false，门本身不因此崩。
    """
    out = {'python': sys.version.split()[0], 'zstd': False}
    runtime_dir = str(_runtime_tree())
    inserted = runtime_dir not in sys.path
    if inserted:
        sys.path.insert(0, runtime_dir)
    try:
        from sihruntime import blobstore
        out['zstd'] = bool(blobstore.zstd_available())
    except Exception:
        pass
    finally:
        if inserted:
            try:
                sys.path.remove(runtime_dir)
            except ValueError:
                pass
    return out

def witnessed(rel: str) -> list[str]:
    """一件钉面见证哪些法条（读登记册机核钉面——门读数里带法条 ID＝这条真被执行）。"""
    try:
        doc = tomllib.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    out: list[str] = []
    for row in doc.get('entry') or []:
        if not isinstance(row, dict) or row.get('status') != 'enforced':
            continue
        for t in row.get('tests') or []:
            if not isinstance(t, dict):
                continue
            ref = str(t.get('ref') or '')
            if ref.startswith(rel + '::'):
                out.append(str(row.get('fact_id')))
                break
    return sorted(out)

def _canon(rel: str) -> str:
    """钉面名→红名单册条形（更正二：经 resolve_declared 解析成 tests 键下的件）。

    钉面 relpath 是仓根形，红名单条目是测试面键内形。经 ``resolve_declared`` 把
    钉面名落到 ``tests`` 键下，再取该键内相对名拼回册条形——不剥前缀、不数层级。
    解析不了则原样返回（不猜）。
    """
    tests_dir = _wake.path('tests')
    try:
        resolved = _wake.resolve_declared(rel)
        inner = resolved.relative_to(tests_dir)
    except (pathreg.PathregError, ValueError):
        return rel
    return 'tests/' + inner.as_posix()

def load_known_reds(path: Path) -> tuple[dict[str, dict], list[str]]:
    """已知红名单装载（批61 件7；判据住数据件 known-reds.toml，件位由调用方给）。

    门级条目（gate:前缀）留档不验盘；家族条目验考题件在盘（查无此件＝条目
    腐烂，点名器拒载 fail-closed）。
    """
    import tomllib
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        return ({}, [f'红名单读不了（fail-closed）：{path}：{exc}'])
    if not isinstance(doc.get('registry'), dict):
        return ({}, [f'红名单缺 [registry] 段（fail-closed）：{path}'])
    known: dict[str, dict] = {}
    for row in doc.get('red') or []:
        test = str((row or {}).get('test') or '').strip()
        if not test:
            problems.append(f'红名单条目缺 test：{row!r}')
            continue
        if test.startswith('gate:'):
            known[test] = dict(row)
            continue
        rel = test.split('::', 1)[0]
        if not _known_red_file(rel).is_file():
            problems.append(f'红名单条目腐烂（考题件不在盘）：{test}')
            continue
        known[test] = dict(row)
    return (known, problems)

def known_reds_registry(path: Path) -> dict:
    """读手册件的 [registry] 段（N＝手册退役批数住册，不写死在代码里）。"""
    try:
        doc = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        return {}
    reg = doc.get('registry')
    return dict(reg) if isinstance(reg, dict) else {}

def gate_delta_mode(sel1: str, sel2: str, known_path: str, ledger_override: str='') -> int:
    """门禁台账现算模式（纯报告：不跑考题、不改任何状态）。

    三清单逐门对表：Δ_hurt（上版能过这次改坏）／Δ_gap（两版都不行）／已愈。
    带手册时另给「手册可删候选」（现算连续 N 批覆盖同名红；N 住册）。
    """
    path = Path(ledger_override) if ledger_override else ledger_path()
    rows = load_ledger_rows(path)
    if not rows:
        print(json.dumps({'tool': 'runtime-tests', 'status': 'reject', 'detail': {'gate_delta': f'台账读不到行（{path}）'}, 'forms_pending': []}, ensure_ascii=False))
        return 1
    try:
        i1 = select_row(rows, sel1)
        i2 = select_row(rows, sel2)
    except ValueError as exc:
        print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': {'gate_delta': str(exc)}, 'forms_pending': []}, ensure_ascii=False))
        return 2
    d = gate_delta(rows, i1, i2)
    print(f"  台账行1（{sel1}→#{i1 + 1}）commit={str(rows[i1].get('commit', ''))[:8]} 红 {len(red_set(rows[i1]))} 道；行2（{sel2}→#{i2 + 1}）commit={str(rows[i2].get('commit', ''))[:8]} 红 {len(red_set(rows[i2]))} 道")
    print(f"  Δ_hurt（上版能过这次改坏）{len(d['hurt'])} 道：{'、'.join(d['hurt']) or '无'}")
    print(f"  Δ_gap（两版都不行）{len(d['gap'])} 道：{'、'.join(d['gap']) or '无'}")
    print(f"  已愈（上版红本次绿）{len(d['healed'])} 道：{'、'.join(d['healed']) or '无'}")
    detail: dict = {'row1': i1 + 1, 'row2': i2 + 1, 'commit1': str(rows[i1].get('commit', ''))[:8], 'commit2': str(rows[i2].get('commit', ''))[:8], 'hurt': d['hurt'], 'gap': d['gap'], 'healed': d['healed']}
    if known_path:
        known, problems = load_known_reds(Path(known_path))
        if problems:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'reject', 'detail': {'known_reds': problems}, 'forms_pending': []}, ensure_ascii=False))
            return 1
        reg = known_reds_registry(Path(known_path))
        try:
            n_batches = int(reg.get('retire_after_batches', 0))
        except (TypeError, ValueError):
            n_batches = 0
        if n_batches < 1:
            print('  手册退役批数：册里没写 retire_after_batches（fail-closed——不猜）')
            detail['retire_candidates'] = []
        else:
            cands = retire_candidates(rows, i2, known, n_batches)
            detail['retire_candidates'] = cands
            detail['retire_after_batches'] = n_batches
            print(f"  手册可删候选（现算连续 {n_batches} 批覆盖同名红）：{'、'.join(cands) or '无'}")
        outside = [n[len('gate:'):] for n in sorted(known) if n.startswith('gate:') and n[len('gate:'):] not in red_set(rows[i2])]
        detail['manual_offledger'] = outside
        print(f"  手册账外红（台账里没有、手册在册——环境类）：{'、'.join(outside) or '无'}")
    print(json.dumps({'tool': 'runtime-tests', 'status': 'ok', 'detail': {'gate_delta': detail}, 'forms_pending': []}, ensure_ascii=False))
    return 0

def _emit_status(status: str, detail, code: int) -> int:
    print(json.dumps({'tool': 'runtime-tests', 'status': status, 'detail': detail, 'forms_pending': []}, ensure_ascii=False))
    return code

def gen_manifest(owner_table: Path | None=None, out: Path | None=None) -> int:
    """从归属表生成显式文件清单（无通配；按归属表行序；重跑幂等）。"""
    if owner_table:
        table = Path(owner_table)
    else:
        try:
            table = owner_table_path()
        except pathreg.PathregError as exc:
            return _emit_status('reject', {'manifest': f'归属表位置未登记：{exc}'}, 1)
    target = Path(out) if out else MANIFEST
    try:
        table.resolve().relative_to(ROOT)
        table_rel = table.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        table_rel = str(table)
    try:
        text = table.read_text(encoding='utf-8')
    except OSError as exc:
        return _emit_status('reject', {'manifest': f'归属表读不了：{exc}'}, 1)
    try:
        raw_rows = list(csv.reader(text.splitlines()))
    except csv.Error as exc:
        return _emit_status('reject', {'manifest': f'归属表解析失败：{exc}'}, 1)
    if not raw_rows:
        return _emit_status('reject', {'manifest': '归属表空——表头都没有'}, 1)
    header = raw_rows[0]
    width = len(header)
    for lineno, raw in enumerate(raw_rows[1:], start=2):
        if len(raw) != width:
            return _emit_status('reject', {'manifest': f"归属表第 {lineno} 行字段数 {len(raw)} ≠ 表头字段数 {width}（第 {lineno} 行：{(raw[0] if raw else '')}）——列与列错位即红"}, 1)
    # 键面闸（B-055 ③·失败关闭）：import_keys 里的每个记号必须是**键表里登过的键**。
    # 行宽对不代表列对（备注带逗号未加引号时，行宽会被补齐、内容却错位——第 80 行即此）。
    # 键表位置从唤醒面取（不写死布局）；取不到即红，不许跳过。
    try:
        _reg_path = Path(_wake.registry_path())
        _reg_doc = tomllib.loads(_reg_path.read_text(encoding='utf-8'))
        known_keys = {str(r.get('id')) for r in (_reg_doc.get('paths') or [])}
    except Exception as exc:  # noqa: BLE001  取不到键表＝判不了＝红（失败关闭）
        return _emit_status('reject', {'manifest': f'键表取不到，import_keys 无法核：{exc}'}, 1)
    for lineno, row in enumerate(csv.DictReader(text.splitlines()), start=2):
        name = Path(str((row or {}).get('path') or '')).name
        for tok in [k.strip() for k in str((row or {}).get('import_keys') or '').split(',') if k.strip()]:
            if tok not in known_keys:
                return _emit_status('reject', {'manifest': (
                    f"归属表第 {lineno} 行 import_keys 含未登记键 {tok!r}（{name}）——先修表再建清单")}, 1)

    rows = csv.DictReader(text.splitlines())
    files: list[str] = []
    entries: dict[str, dict] = {}
    fixtures: list[str] = []
    for row in rows:
        rel = str((row or {}).get('path') or '').strip()
        if not rel:
            continue
        kind = str((row or {}).get('kind') or '').strip()
        keys = [k.strip() for k in str((row or {}).get('import_keys') or '').split(',') if k.strip()]
        rec = {'owner': str((row or {}).get('owner') or ''), 'kind': kind, 'import_keys': keys, 'dispatch': str((row or {}).get('dispatch') or '')}
        if kind == 'fixture':
            fixtures.append(rel)
        else:
            files.append(rel)
            entries[rel] = rec
    doc = {'schema': MANIFEST_SCHEMA, 'generated_by': 'runtime-tests --gen-manifest', 'owner_table': table_rel, 'owner_table_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(), 'count': len(files), 'files': files, 'entries': entries, 'fixtures': fixtures}
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'  清单生成：{target}（件 {len(files)}＋夹具 {len(fixtures)}）')
    return _emit_status('ok', {'manifest': str(target), 'count': len(files), 'fixtures': len(fixtures)}, 0)

# ── 按改动挑测试（--for-diff，只读）─────────────────────────────────────────
# 规则只有工单第五节那四条（口径即全部，不另立）：
#   R1 改动本身就是归属表里的测试件 → 跑它自己；
#   R2 源件 → ``owner`` 精确行；没有就取最近祖先目录的 ``owner`` 行；
#   R3 夹具 → AST 现算「谁 import 它」的归属表测试件；
#   R4 仍无 → 该设备名下在册件兜底（设备＝改件路径的前三段，与表内行同一口径）；
#   全落空 → 列进 ``unmapped`` 如实报，**不许悄悄丢**。
# 隔离：缺省只打 stdout；``--out`` 才落调用方给的路径（与 --gen-manifest 的清单件同形，
# 现成的 --run-manifest 直接跑得动）。**不写** `generated/test-manifest.json`（MANIFEST 不动）、
# **不写**整套读数的 `rr-*.json` 标签位；gen_manifest／run_manifest／门面 pin 跑法一行不改。

def _changed_files(base: str, tip: str) -> tuple[list[str] | None, str]:
    """``git diff`` 现算改动件表（只取增／改／拷；删件没有可跑的，略过）。

    仓根只借 ``ROOT``（唤醒面给的项目目录），不拼任何位置串；换名件按删一加一算
    （``--no-renames``，免得一处改名把两边都掩盖掉）。返回（件表，报错）。
    """
    try:
        proc = subprocess.run(['git', '-C', str(ROOT), 'diff', '--name-only', '--no-renames', '--diff-filter=ACMR', f'{base}..{tip}'], capture_output=True, text=True)
    except OSError as exc:
        return (None, f'git 起不来：{exc}')
    if proc.returncode != 0:
        return (None, f'git diff 失败（{base}..{tip}）：{(proc.stderr or proc.stdout).strip()}')
    return ([ln.strip() for ln in proc.stdout.splitlines() if ln.strip()], '')

def _table_rows(table: Path) -> tuple[list[dict] | None, str]:
    """归属表全部行（含夹具行，行序照表）；字段数短于表头＝列错位即红（口径同 gen_manifest）。"""
    try:
        text = table.read_text(encoding='utf-8')
    except OSError as exc:
        return (None, f'归属表读不了：{exc}')
    try:
        rows = list(csv.DictReader(text.splitlines()))
        header = next(csv.reader(text.splitlines()), [])
    except (csv.Error, StopIteration) as exc:
        return (None, f'归属表解析失败：{exc}')
    if not rows or not header:
        return (None, '归属表空——表头都没有')
    for lineno, row in enumerate(rows, start=2):
        if any(value is None for value in row.values()):
            return (None, f'归属表第 {lineno} 行字段数少于表头（列错位即红）')
    return (rows, '')

def _imported_names(tree: ast.AST) -> set[str]:
    """件内 import 到的名字集（模块干名＋``from x import y`` 的 y；相对 import 也算模块名）。"""
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.add(alias.name.split('.', 1)[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                out.add(node.module.split('.', 1)[0])
            for alias in node.names:
                out.add(alias.name)
    return out

def _fixture_importers(stem: str, rows: list[dict]) -> list[str]:
    """R3：AST 现算——归属表里哪些**测试件**（非夹具行）import 了这个夹具（按模块干名认）。

    解析不了的件不算命中（它自己要去跑也跑不动，如实留给 R4／unmapped）。
    """
    out: list[str] = []
    for row in rows:
        rel = str((row or {}).get('path') or '').strip()
        if not rel or str((row or {}).get('kind') or '').strip() == 'fixture':
            continue
        try:
            target = Path(_wake.resolve_declared(rel))
        except Exception:  # noqa: BLE001  认不出位置＝不认命中（不猜）
            continue
        if not target.is_file():
            continue
        try:
            tree = ast.parse(target.read_text(encoding='utf-8'), filename=str(target))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        if stem in _imported_names(tree):
            out.append(rel)
    return sorted(set(out))

def _owners_of(rel: str, rows: list[dict]) -> list[str]:
    """R2：``owner`` 精确行；没有就逐级往上取最近祖先目录的 ``owner`` 行。"""
    tests = [(str((r or {}).get('path') or '').strip(), str((r or {}).get('owner') or '').strip()) for r in rows]
    exact = [p for p, o in tests if p and o == rel]
    if exact:
        return sorted(set(exact))
    parts = rel.split('/')
    for cut in range(len(parts) - 1, 0, -1):
        anc = '/'.join(parts[:cut])
        hit = [p for p, o in tests if p and o == anc]
        if hit:
            return sorted(set(hit))
    return []

def _device_fallback(rel: str, rows: list[dict]) -> list[str]:
    """R4：改件前三段＝哪台设备，就取那台名下在册件（同一口径比段，不拼位置串）。"""
    prefix = rel.split('/')[:3]
    if len(prefix) < 3:
        return []
    return sorted({str((r or {}).get('path') or '').strip() for r in rows
                   if str((r or {}).get('path') or '').strip()
                   and str((r or {}).get('kind') or '').strip() != 'fixture'
                   and str((r or {}).get('path') or '').strip().split('/')[:3] == prefix})

def plan_for(changed: list[str], rows: list[dict]) -> list[tuple[str, str, list[str]]]:
    """纯规划：逐件走 R1→R4，回 ``[(改件, 规则, 挑出的件)]``（落空那件规则＝空串、件表空）。

    规则（工单第五节，四条即全部）：R1 改的就是归属表测试件→它自己；R2 源件→``owner``
    精确行、没有就最近祖先目录的 ``owner`` 行；R3 夹具→AST 现算 import 它的测试件；
    R4 仍无→该设备名下在册件兜底。全落空＝空表（调用方如实记 unmapped，不许悄悄丢）。
    """
    fixtures = {str((r or {}).get('path') or '').strip() for r in rows
                if str((r or {}).get('kind') or '').strip() == 'fixture'}
    known = {str((r or {}).get('path') or '').strip() for r in rows}
    out: list[tuple[str, str, list[str]]] = []
    for rel in changed:
        picked: list[str] = []
        rule = ''
        if rel in fixtures:
            picked, rule = _fixture_importers(Path(rel).stem, rows), 'R3'
        elif rel in known:
            picked, rule = [rel], 'R1'
        else:
            picked = _owners_of(rel, rows)
            rule = 'R2'
        if not picked:
            picked, rule = _device_fallback(rel, rows), 'R4'
        if not picked:
            rule = ''
        out.append((rel, rule, picked))
    return out

def _is_helper(rel: str) -> bool:
    """辅助件（**不当测试件跑**）：名字下划线开头，或不带 ``test`` 前缀。

    归属表里除测试件还有辅助模块（``_face.py`` 这类，kind=fixture）、夹具、数据件；
    R2 的「祖先目录 owner」与 R1 的「改件即测试件」都可能把它们挑进件表。它们进去
    跑不出用例（无用例即 FAIL），读数是假的——所以一件都不许进「要跑」清单。
    """
    name = Path(str(rel)).name
    return name.startswith('_') or not name.startswith('test')

def _partition(items: list[str]) -> tuple[list[str], list[str]]:
    """件表分两列：要跑的测试件／辅助件（去重保序，辅助件如实单列，不悄悄丢）。"""
    plan: list[str] = []
    helpers: list[str] = []
    for item in items:
        bucket = helpers if _is_helper(item) else plan
        if item not in bucket:
            bucket.append(item)
    return plan, helpers

def diff_plan(range_spec: str, owner_table: Path | None=None, with_pin: bool=False, out: Path | None=None) -> int:
    """按改动挑测试（只读）：``<基点>..<尖>`` 逐件走 R1→R4，落空列 unmapped。

    件表只留测试件；辅助件（``_is_helper``）单列进 ``helpers`` 如实报（不进「要跑」清单）。
    """
    base, sep, tip = range_spec.partition('..')
    if not sep or not base or not tip:
        return _emit_status('usage', {'for_diff': f'范围写法是 <基点>..<尖>：{range_spec!r}'}, 2)
    if owner_table:
        table = Path(owner_table)
    else:
        try:
            table = owner_table_path()
        except pathreg.PathregError as exc:
            return _emit_status('reject', {'for_diff': f'归属表位置未登记：{exc}'}, 1)
    rows, why = _table_rows(table)
    if rows is None:
        return _emit_status('reject', {'for_diff': why}, 1)
    changed, why = _changed_files(base, tip)
    if changed is None:
        return _emit_status('reject', {'for_diff': why}, 1)
    picked_all: list[str] = []
    rules: dict[str, str] = {}
    unmapped: list[str] = []
    for rel, rule, picked in plan_for(changed, rows):
        if not picked:
            unmapped.append(rel)
            print(f'  {rel} → unmapped（四条规则全落空，如实报）')
            continue
        rules[rel] = rule
        print(f'  {rel} → {rule}（{len(picked)} 件）')
        for item in picked:
            if item not in picked_all:
                picked_all.append(item)
    if with_pin:
        pin, problems = load_pin()
        if problems:
            for p in problems:
                print(f'    - {p}')
            return _emit_status('reject', {'gate_wiring': problems}, 1)
        added = 0
        for item in pin:
            if item not in picked_all:
                picked_all.append(item)
                added += 1
        print(f'  --with-pin：追加门面 pin {len(pin)} 件（新加 {added} 件）')
    plan, helpers = _partition(picked_all)
    if helpers:
        print(f'  辅助件 {len(helpers)} 件（不当测试件跑，单列如实报）：' + '、'.join(helpers))
    entries: dict[str, dict] = {}
    for rel in plan:
        row = next((r for r in rows if str((r or {}).get('path') or '').strip() == rel), None)
        if row is None:
            entries[rel] = {'owner': '', 'kind': '', 'import_keys': [], 'dispatch': ''}
            continue
        entries[rel] = {'owner': str((row or {}).get('owner') or ''), 'kind': str((row or {}).get('kind') or '').strip(), 'import_keys': [k.strip() for k in str((row or {}).get('import_keys') or '').split(',') if k.strip()], 'dispatch': str((row or {}).get('dispatch') or '')}
    detail = {'base': base, 'tip': tip, 'range': range_spec, 'changed': len(changed), 'count': len(plan), 'unmapped': unmapped, 'rules': rules, 'with_pin': with_pin, 'helpers': helpers}
    print(f'  改动 {len(changed)} 件 → 挑出 {len(plan)} 件；辅助件 {len(helpers)} 件；unmapped {len(unmapped)} 件')
    if out:
        try:
            text = table.read_text(encoding='utf-8')
            table_rel = Path(table).resolve().relative_to(ROOT).as_posix()
        except (OSError, ValueError):
            text, table_rel = '', str(table)
        plan_fixtures = sorted({str((r or {}).get('path') or '').strip() for r in rows
                                if str((r or {}).get('kind') or '').strip() == 'fixture'} & set(changed))
        doc = {'schema': MANIFEST_SCHEMA, 'generated_by': 'runtime-tests --for-diff', 'owner_table': table_rel, 'owner_table_sha256': hashlib.sha256(text.encode('utf-8')).hexdigest(), 'count': len(plan), 'files': plan, 'helpers': helpers, 'entries': entries, 'fixtures': plan_fixtures, 'diff': {'base': base, 'tip': tip}, 'unmapped': unmapped}
        target = Path(out)
        target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        detail['manifest'] = str(target)
        print(f'  计划件落盘：{target}（件 {len(plan)}）')
    return _emit_status('ok', {'for_diff': detail}, 0)
#: 件名行＝「<方法名> (<件全名>)」；件全名必带点（module.Class.method）——
#: 否则 Python 回溯里的「Traceback (most recent call last):」会被当成件名行，
#: 把待判定的例顶掉（判定词随后落到别的 id 上）。
_START_RE = re.compile(r'^\S+ \((?P<fid>[^)]+\.[^)]+)\)')
_RESULT_RE = re.compile(r'\.\.\. (ok|FAIL|ERROR|skipped|expected failure|unexpected success)')
#: 主题色尾随码（unittest 在 TTY 下把判定词包上色码；解析前剥掉）。
_ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')
#: **判定词单独成行**那一行（unittest 的判定只写判定词：ok／FAIL／ERROR／
#: skipped '…'／expected failure／unexpected success）。
_VERDICT_RE = re.compile(r'^(ok|FAIL|ERROR|skipped.*|expected failure.*|unexpected success.*)$')

def _verdict_of(word: str) -> str:
    """判定词→读数（口径照旧：expected failure 记 ok；skipped 记 SKIP；其余 FAIL）。"""
    if word in ('ok', 'expected failure'):
        return 'ok'
    if word == 'skipped' or word.startswith('skipped '):
        return 'SKIP'
    return 'FAIL'

def _parse_verbose(stdout: str) -> list[tuple[str, str]]:
    """解析 unittest -v 输出为「测试全名→ok/FAIL/SKIP」表（不 import 测试件）。

    **判定词可能在「... 」分隔符之后的另一行**：unittest 先写「... 」，测试自己的
    输出（多行 docstring 的余行／引擎日志）插在中间，判定词才落到后面的行上——
    旧口径只认同行，於是这一类件被判成「整件没起来」（0 例解析）。

    故：同行判定照旧认；另认「判定词单独成行」那一行（同一测试块里以最后一个为准
    ——判定是 unittest 写在该测试块末尾的）。真 FAIL／ERROR 照旧记红；解析不出的行
    照旧不记。
    """
    out: list[tuple[str, str]] = []
    pending = ''
    candidate = ''
    for raw in stdout.splitlines():
        line = _ANSI_RE.sub('', raw)
        m = _START_RE.match(line.strip())
        if m:
            if pending and candidate:
                out.append((pending, candidate))
            pending = m.group('fid')
            candidate = ''
        #: 同一行可能出现多个「... 判定词」——docstring 里引用的示例（如「`... ERROR` 行」）
        #: 排在真判定之前；unittest 的真判定写在该行末尾，故取最后一个匹配。
        hits = list(_RESULT_RE.finditer(line))
        r = hits[-1] if hits else None
        if r and pending:
            out.append((pending, _verdict_of(r.group(1))))
            pending = ''
            candidate = ''
            continue
        v = _VERDICT_RE.match(line.strip())
        if v and pending:
            candidate = _verdict_of(v.group(1))
    if pending and candidate:
        out.append((pending, candidate))
    return out

def _run_file_verbose(rel: str, import_keys: list[str]) -> tuple[bool, list[tuple[str, str]], str]:
    """一件测试文件＝一个独立进程（cwd＝仓根，解释器固定，导入环境按键给）。"""
    try:
        target = _wake.resolve_declared(rel)
    except pathreg.PathregError as exc:
        return (False, [], str(exc))
    name = target.name
    env = dict(os.environ)
    env['PATH'] = str(Path(sys.executable).parent) + os.pathsep + env.get('PATH', '')
    start = target.parent if target.is_file() else _wake.path('tests')
    env['PYTHONPATH'] = _test_import_path(import_keys, start_dir=start, rel=rel)
    argv = ['discover', '-s', str(start), '-t', str(start), '-p', name, '-v']
    patch, why = _ledger_child_env(rel)
    if why:
        return (False, [], why)
    _roots, home_why = home_tests_roots(rel)
    if home_why:
        return (False, [], home_why)
    proc = subprocess.run([sys.executable, str(_WAKE_CHILD_FILE), *argv], cwd=str(ROOT),
                          env=_wake_env(_apply_patch(_scrub_ledger_env(env), patch), ROOT),
                          capture_output=True, text=True, timeout=600)
    pairs = _parse_verbose(proc.stdout + '\n' + proc.stderr)
    return (proc.returncode == 0, pairs, (proc.stderr or '').strip())

def run_manifest(path: str) -> int:
    """照清单逐件一进程跑，stdout 输出「测试全名→ok/FAIL」表；末行单行 JSON。"""
    try:
        doc = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        return _emit_status('usage', {'manifest': f'清单读不了：{exc}'}, 2)
    files = doc.get('files')
    if not isinstance(files, list) or not files:
        return _emit_status('usage', {'manifest': '清单无 files[]（显式文件表）'}, 2)
    entries = doc.get('entries') or {}
    rows = 0
    failed: list[str] = []
    for rel in files:
        rec = entries.get(rel) or {}
        keys = rec.get('import_keys') or []
        ok, pairs, err = _run_file_verbose(str(rel), list(keys))
        if not pairs:
            print(f'  {rel} → FAIL')
            failed.append(str(rel))
            continue
        for fid, verdict in pairs:
            rows += 1
            print(f'  {fid} → {verdict}')
            if verdict != 'ok' and verdict != 'SKIP':
                failed.append(fid)
    print(f'  {len(files)} 件清单：{rows} 条用例，失败 {len(failed)}')
    status = 'ok' if not failed else 'reject'
    _emit_status(status, {'manifest': path, 'files': len(files), 'cases': rows, 'failed': failed}, 0 if not failed else 1)
    return 0 if not failed else 1

def main(argv: list[str]) -> int:
    global KEEP_SANDBOXES
    if '--keep-sandboxes' in argv:
        KEEP_SANDBOXES = True
        argv = [a for a in argv if a != '--keep-sandboxes']
    known_path = ''
    ledger_override = ''
    owner_table_override = ''
    if '--owner-table' in argv:
        i = argv.index('--owner-table')
        try:
            owner_table_override = argv[i + 1]
        except IndexError:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': '--owner-table 需要文件路径', 'forms_pending': []}, ensure_ascii=False))
            return 2
        argv = argv[:i] + argv[i + 2:]
    if '--ledger' in argv:
        i = argv.index('--ledger')
        try:
            ledger_override = argv[i + 1]
        except IndexError:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': '--ledger 需要文件路径', 'forms_pending': []}, ensure_ascii=False))
            return 2
        argv = argv[:i] + argv[i + 2:]
    if '--known-reds' in argv:
        i = argv.index('--known-reds')
        try:
            known_path = argv[i + 1]
        except IndexError:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': '--known-reds 需要文件路径', 'forms_pending': []}, ensure_ascii=False))
            return 2
        argv = argv[:i] + argv[i + 2:]
    if '--for-diff' in argv:
        i = argv.index('--for-diff')
        try:
            range_spec = argv[i + 1]
        except IndexError:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': '--for-diff 需要 <基点>..<尖> 范围', 'forms_pending': []}, ensure_ascii=False))
            return 2
        rest = argv[:i] + argv[i + 2:]
        with_pin = '--with-pin' in rest
        rest = [a for a in rest if a != '--with-pin']
        out = ''
        if '--out' in rest:
            j = rest.index('--out')
            try:
                out = rest[j + 1]
            except IndexError:
                print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': '--out 需要清单件落盘路径', 'forms_pending': []}, ensure_ascii=False))
                return 2
            rest = rest[:j] + rest[j + 2:]
        if rest:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': f'--for-diff 只接 --with-pin／--out／--owner-table，多出：{rest}', 'forms_pending': []}, ensure_ascii=False))
            return 2
        return diff_plan(range_spec, owner_table=Path(owner_table_override) if owner_table_override else None, with_pin=with_pin, out=Path(out) if out else None)
    if '--gate-delta' in argv:
        i = argv.index('--gate-delta')
        try:
            sel1, sel2 = (argv[i + 1], argv[i + 2])
        except IndexError:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': '--gate-delta 需要两个行选择器（行号或 commit 前缀）', 'forms_pending': []}, ensure_ascii=False))
            return 2
        return gate_delta_mode(sel1, sel2, known_path, ledger_override)
    if '--gen-manifest' in argv:
        i = argv.index('--gen-manifest')
        out = argv[i + 1] if i + 1 < len(argv) else ''
        return gen_manifest(owner_table=Path(owner_table_override) if owner_table_override else None, out=Path(out) if out else None)
    if '--run-manifest' in argv:
        i = argv.index('--run-manifest')
        try:
            manifest_path = argv[i + 1]
        except IndexError:
            print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': '--run-manifest 需要清单件路径', 'forms_pending': []}, ensure_ascii=False))
            return 2
        return run_manifest(manifest_path)
    if argv not in ([], ['--stats']):
        print(json.dumps({'tool': 'runtime-tests', 'status': 'usage', 'detail': 'runtime_tests.py [--stats] [--known-reds <件>] [--gate-delta <行1> <行2>] [--ledger <件>] [--gen-manifest [清单件]] [--owner-table <件>] [--run-manifest <清单件>] [--for-diff <基点>..<尖> [--with-pin] [--out <件>]]', 'forms_pending': []}, ensure_ascii=False))
        return 2
    pin, problems = load_pin()
    if problems:
        for p in problems:
            print(f'    - {p}')
        print(json.dumps({'tool': 'runtime-tests', 'status': 'reject', 'detail': {'gate_wiring': problems}, 'forms_pending': []}, ensure_ascii=False))
        return 1
    if argv == ['--stats']:
        print(json.dumps({'tool': 'runtime-tests', 'status': 'ok', 'detail': {'pin': pin, 'count': len(pin)}, 'forms_pending': []}, ensure_ascii=False))
        return 0
    known, known_problems = ({}, [])
    if known_path:
        known, known_problems = load_known_reds(Path(known_path))
        if known_problems:
            for p in known_problems:
                print(f'    - {p}')
            print(json.dumps({'tool': 'runtime-tests', 'status': 'reject', 'detail': {'known_reds': known_problems}, 'forms_pending': []}, ensure_ascii=False))
            return 1
    failed: list[str] = []
    new_red: list[str] = []
    known_files = {_canon(name.split('::', 1)[0]) for name in known if not name.startswith('gate:')}
    for rel in pin:
        ok, tail = run_one(rel)
        ids = witnessed(rel)
        tag = f"  ← 见证 {'、'.join(ids)}" if ids else ''
        print(f"  [{('PASS' if ok else 'FAIL')}] {rel}{tag}" + (f'  ← {tail}' if not ok else ''))
        if not ok:
            failed.append(rel)
    if known_path and failed:
        for item in failed:
            norm = _canon(item)
            if norm in known_files:
                hits = sorted((n for n in known if _canon(n.split('::', 1)[0]) == norm))
                print(f"    = 已知红（在册：{'；'.join((h[:64] for h in hits[:2]))}…）{item}")
            else:
                new_red.append(item)
                print(f'    ! 新增红（不在册）：{item}')
    print(f'  {len(pin)} 件钉面：{len(pin) - len(failed)}/{len(pin)} 绿' + (f'（失败 {len(failed)}＝已知 {len(failed) - len(new_red)}／新增 {len(new_red)}）' if known_path and failed else ''))
    print(json.dumps({'tool': 'runtime-tests', 'status': 'ok' if not failed else 'reject', 'detail': {'pin': len(pin), 'failed': failed, **env_readings(), **({'known_reds_new': new_red} if known_path else {})}, 'forms_pending': []}, ensure_ascii=False))
    return 0 if not failed else 1
if __name__ == '__main__':
    try:
        _code = main(sys.argv[1:])
    finally:
        import desk_gateway as _dg  # noqa: PLC0415 同仓总台（清沙盒）
        _dg.cleanup_test_ledgers(keep=KEEP_SANDBOXES)
    sys.exit(_code)
