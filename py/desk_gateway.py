"""desk_gateway —— 仓务总台（薄壳）：单子进、信封出；两副面孔（API／命令行）。

定位（搬后布局）：本件住 ``py/``，与引导件 ``boot.py`` 同目录——引导件旁是**唯一**能
在导入面建好之前被 import 的位置（导入面靠 ``boot.import_surface_dirs()`` 才有）。
总台自己定位仓根也只有这一条路；全仓唯一字面锚仍只住在 ``boot.py`` 的
``ROOT_DEVICE_ENTRY_REL``。

搬运后它要干的三件事（R165）：
  1. 收单验形（五键；定死文案）；
  2. 查名册（``core/law/cli-registry.toml``，经 ``cli_registry``）并按名取件；
  3. 转手：``face=cli`` 起进程；``face=api`` 同进程 import 入口函数（名册有
     ``import_name``／``entry`` 两栏才可用；缺栏＝按定死文案拒，**不私设**）。

另有一面：**器件子进程面**（:func:`spawn`）——测试件起器件子进程的**唯一**正规起法。
唤醒上下文是进程内状态、不随环境继承，所以子进程必须由总台现建唤醒上下文再跑
（``_WAKE_BOOTSTRAP``）；本面提供按名册名／按件位／按模块／按源码四种起法，
调用方不拼环境、不塞 ``sys.path``、不自己找仓根（仓根只从唤醒上下文取）。

信封：``tool/version/status/device/device_envelope/device_exit_code/route/detail/reason``
＋ ``observe_duration``／``observe_timed_out``／``observe_stdout_tail``／``observe_stderr_tail``
（外加过渡键 ``streams``，仅在 ``payload.return_streams`` 时出现；argv 恰为
``--help``／``-h`` 时另加固定键 ``help``＝设备用法文本原样，退码按 0 报）。
退码域 {0,1,2,3}：0 转成且设备成／1 设备闸类拒透传／2 总台自身错／3 设备侧错透传。
"""
from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

TOOL = "desk-gateway"
VERSION = "desk-gateway@v4-moved-2026-12-09"

FACE_VALUES = ("api", "cli", "auto")
#: 总台的**超时上限**（R217）：门跑测器明写 1800 秒——上限不得低于它，
#: 否则总台会**悄悄截住**调用方的意图（旧口径 300 就是这么截的）。
TIMEOUT_CAP = 1800.0
TAIL_BYTES = 2000

# ---- 作业位（R40-W5-deskb 一期）----
#
# 总台起的每个子进程＝一个**作业**：占一个名额、登一行台账（py/desk_jobs.py）、
# 自成进程组（``start_new_session``）、超时／掐一律按**组**杀、收尾回收整组。
# 名额用现成件（``sihruntime.concurrency`` 的 flock 名额），泳道与工具面
# ``invoke_device_limited``、taskbook dispatch 同一把尺（construction）。
JOB_LANE = "construction"
#: 继承来的名额（``lane:index:fd``）／父作业号——作业里再经总台调设备时**不重复占位**：
#: 名额锁 fd 随 ``pass_fds`` 递下去（与 taskbook dispatch 把槽 fd 交给子进程同形）。
JOB_ENV_SLOT = "SIH_DESK_JOB_SLOT"
JOB_ENV_ID = "SIH_DESK_JOB_ID"
#: 排队等位：满位不立刻拒，最短隔这么久探一次。
SLOT_POLL_INTERVAL = 0.2
#: 调用单没给 timeout 时的等位上限（秒；给了 timeout 就等不超过它——见 ``_wait_budget``）。
SLOT_WAIT_DEFAULT = 60.0
#: 掐组宽限（秒）：先 TERM，宽限后 KILL。
KILL_GRACE = 2.0
MSG_SLOT_REFUSED = ("名额满：泳道 %s 上限 %s 个位，等了 %ss 仍无空位——"
                    "拒执行（排队不抢跑、不静默超限）")
MSG_JOB_TABLE = "作业表不可用：%s"

MSG_SPEC_NOT_DICT = ("调用单须为 dict（五键 tool／payload／face／registry／cli，"
                     "后三可选），实得 %s")
MSG_TOOL_MISSING = "调用单缺必填键 tool 或值非 str：tool 须为非空 str（要调的设备名）"
MSG_PAYLOAD_MISSING = ("调用单缺必填键 payload 或值非 dict："
                       "payload 须为 dict（交给设备的入参，原文直传）")
MSG_FACE_BAD = "face 给了不认识的值：%r——只认 api／cli／auto（缺省 auto）"
MSG_CLI_NOT_DICT = "cli 须为 dict（argv／env／timeout），实得 %s"
MSG_CLI_ARGV_BAD = "cli.argv 须为 list[str]（子进程令牌表，接在命令件之后；可为空＝无参）"
MSG_CLI_MISSING = "face=cli 而无 cli.argv——直调面须给 argv（非空 list[str]）"
MSG_CLI_ENV_BAD = "cli.env 须为 dict[str, str]（沙盒约定随调用传：会话票／页根／库位）"
MSG_CLI_TIMEOUT_BAD = "cli.timeout 须为正数（秒；上限 1800）"
MSG_TIMEOUT_OVER_CAP = ("超时请求超过总台上限：请求 %ss＞上限 %ss——不悄悄截"
                       "（要更长的上限请改总台合同）")
MSG_REGISTRY_BAD = "registry 须为非空 str（名册件路径覆写）"
MSG_PROJDIR_MISSING = ("调用单缺 payload.project_dir："
                       "项目目录由调用方给（设备不自己找仓根）")
MSG_NO_ROSTER = "台账无名册：%s——先点名"
MSG_DEVICE_MISSING = "设备未装：%s——名册登记位在盘上缺席"
MSG_ROSTER_BAD = "名册不合写法：%s"
MSG_API_IMPORT = "设备 %s 的包名 %r 导不进来（导入面缺位）：%s"
MSG_API_UNSUPPORTED = ("设备 %s 名册缺 import_name／entry 栏"
                       "——face=api 不可用（先补栏再调）")
MSG_TIMEOUT = "超时（%ss）：设备进程被停"
MSG_HELP_EMPTY = "设备答 --help／-h 却没有任何输出：不把空回当成功"

_OK = "ok"
_ERROR = "error"
_VIOLATION = "violation"


class DeskError(Exception):
    def __init__(self, reason: str, *, detail="", timed_out=False,
                 stdout_tail="", stderr_tail="", job_id="", slot=""):
        self.reason = reason
        self.detail = detail
        self.timed_out = timed_out
        self.stdout_tail = stdout_tail
        self.stderr_tail = stderr_tail
        self.job_id = job_id
        self.slot = slot
        super().__init__(reason)


def _tail(text: str) -> str:
    raw = (text or "").encode("utf-8")
    return raw[-TAIL_BYTES:].decode("utf-8", errors="replace")


def _envelope(status, *, device="", route="cli", device_envelope=None,
              device_exit_code=None, detail="", reason=None, duration=0.0,
              timed_out=False, stdout_tail="", stderr_tail="", streams=None,
              job_id=None, slot=None, help_text=None):
    env = {"tool": TOOL, "version": VERSION, "status": status,
           "device": device if isinstance(device, str) else "",
           "route": route if route in ("api", "cli") else "cli",
           "device_exit_code": device_exit_code,
           "device_envelope": device_envelope, "detail": detail}
    if reason is not None:
        env["reason"] = reason
    env["observe_duration"] = round(float(duration), 3)
    env["observe_timed_out"] = bool(timed_out)
    env["observe_stdout_tail"] = stdout_tail
    env["observe_stderr_tail"] = stderr_tail
    if job_id:                       # 只加键：起过子进程才有作业号／名额
        env["job_id"] = str(job_id)
        env["slot"] = str(slot or "")
    if streams is not None:
        env["streams"] = {"stdout": str(streams[0] or ""),
                          "stderr": str(streams[1] or "")}
    if help_text is not None:        # 「问怎么用」归一化：用法文本原样放这一固定键
        env["help"] = str(help_text)
    return env


def _error(reason, *, device="", route="cli", duration=0.0, timed_out=False,
           device_exit_code=None, stdout_tail="", stderr_tail="", detail="",
           job_id="", slot=""):
    return _envelope(_ERROR, device=device, route=route,
                     device_exit_code=device_exit_code, detail=detail,
                     reason=reason, duration=duration, timed_out=timed_out,
                     stdout_tail=stdout_tail, stderr_tail=stderr_tail,
                     job_id=job_id, slot=slot)



def relay_exit(envelope) -> int:
    env = envelope if isinstance(envelope, dict) else {}
    if env.get("status") != _OK:
        return 2
    device = env.get("device_envelope")
    status = device.get("status") if isinstance(device, dict) else None
    if status in (_VIOLATION, "reject"):
        return 1
    code = env.get("device_exit_code")
    if status == "error" or (isinstance(code, int) and code != 0):
        return 3
    return 0


def relay_errmsg(envelope, code=None) -> str:
    env = envelope if isinstance(envelope, dict) else {}
    code = relay_exit(env) if code is None else code
    if code == 0:
        return ""
    if code == 2:
        return _one_line(env.get("reason") or "总台没转成，且信封未带 reason")
    device = env.get("device_envelope")
    device = device if isinstance(device, dict) else {}
    name = env.get("device") or device.get("tool") or "设备"
    lead = "检出违例（reject）" if code == 1 else "用法错或工具异常（usage／error）"
    why = device.get("reason") or device.get("detail") or "设备信封未带 reason"
    return _one_line("设备 %s %s：%s" % (name, lead, why))


def _one_line(text) -> str:
    return " ".join(str(text).split())


# ---- 依赖与导入面（全部惰性；总台自己按登记面建面） ----


def _boot():
    import boot  # noqa: PLC0415 同目录引导件；本件导入期不建面
    return boot


def _surface(project_dir: Path) -> None:
    """按登记面把各设备 src 与共享库喂进 sys.path（R114.2；唯一入口＝登记面）。

    现布局下与 ``py/`` 单目录等价；搬后布局下是 ``toolkit/devices/*/src`` 一簇。
    """
    boot = _boot()
    # 运行时树按键取（不拼布局段）：登记面＋`engine_runtime`／`py_face` 键的现位。
    paths = boot.paths(project_dir)
    runtime_dir = str(paths.get("engine_runtime"))
    py_dir = str(paths.get("py_face"))
    dirs = [py_dir, *boot.import_surface_dirs(project_dir), runtime_dir]
    for d in reversed(dirs):
        if d not in sys.path:
            sys.path.insert(0, d)


def _wake_self(project_dir: Path) -> None:
    """总台给自己也设一次唤醒上下文（它同样是「被调用方唤醒」的那一个）。

    读数：CLI 面直起本件时没有外层唤醒者；不设上下文，被调设备里任何 `_wake.*`
    都会失败关闭。上下文只从调用单的 ``project_dir`` 来（不猜、不读 env）。
    """
    import desk_wake  # noqa: PLC0415 与本件同目录
    if desk_wake.is_awake():
        return
    desk_wake.wake(project_dir=project_dir, paths=_boot().paths(project_dir))


def _cli_registry():
    import cli_registry  # noqa: PLC0415 按登记面已在导入天上
    return cli_registry


# ---- 转手 ----


def _roster_path(spec, project_dir) -> Path | None:
    override = spec.get("registry")
    if override is None:
        return None
    if not isinstance(override, str) or not override:
        raise DeskError(MSG_REGISTRY_BAD)
    return Path(override)


def _load_rows(roster: Path | None, project_dir: Path):
    reg = _cli_registry()
    if roster is None:
        roster = _boot().paths(project_dir).join("core_law", reg.REGISTRY_NAME)
    rows, problems = reg.load(roster)
    if problems:
        raise DeskError(MSG_ROSTER_BAD % "；".join(problems))
    return rows


def _import_name_of(name: str, project_dir: Path, roster: Path | None) -> str:
    """名册行的 ``import_name`` 栏（包式设备起法用；没登／读不出＝空串⇒照旧按文件起）。"""
    try:
        rows = _load_rows(roster, project_dir)
    except DeskError:
        return ""
    row = _cli_registry().find(rows, name)
    return str((row or {}).get("import_name") or "").strip()


def _is_package_entry(path: Path) -> bool:
    """入口件是否住在包里（父目录有 ``__init__.py``）——包式设备用相对 import，按文件跑必红。

    判法只看**同目录的件名**（不拼位置串——位置知识不进代码）。
    """
    try:
        return any(child.name == "__init__.py" for child in path.parent.iterdir())
    except OSError:
        return False


def _locate(name: str, project_dir: Path, roster: Path | None):
    reg = _cli_registry()
    if roster is None:
        try:
            handle = reg.locate(name, root=project_dir)
        except SystemExit as exc:
            text = str(exc)
            if "未登记命令" in text:
                raise DeskError(MSG_NO_ROSTER % name, detail=text) from None
            if "命令件缺件" in text:
                raise DeskError(MSG_DEVICE_MISSING % name, detail=text) from None
            raise DeskError(MSG_ROSTER_BAD % text, detail=text) from None
        handle = dict(handle)
        handle["import_name"] = _import_name_of(name, project_dir, roster)
        return handle
    rows = _load_rows(roster, project_dir)
    row = reg.find(rows, name)
    if row is None:
        raise DeskError(MSG_NO_ROSTER % name)
    target = reg.resolve_declared(str(row["path"]), root=project_dir)
    if not target.is_file():
        raise DeskError(MSG_DEVICE_MISSING % name)
    return {"name": name, "rel": str(row["path"]), "path": target,
            "interpreter": sys.executable,
            "import_name": str(row.get("import_name") or "").strip()}


def _load_entry(name: str, row: dict, project_dir: Path):
    """按**文件位置**装载入口件——不走按名 import。

    读数：名册里 ``import_name`` 有重名（``sih`` 两行、``cli`` 两行），按名 import 会
    认错件；按文件位置装载与引导件同款（boot.py 的先例），同名不撞。``import_name``
    只作登记身份（人工可读），不参与装载。
    """
    import_name = str(row.get("import_name") or "").strip()
    entry = str(row.get("entry") or "").strip()
    if not import_name or not entry:
        raise DeskError(MSG_API_UNSUPPORTED % name)
    # 按**包名**导入（R188d）：点号形跟着登记面走，不靠文件位置——入口件里的相对导入
    # （`from . import …`）只有按包导入才成立。
    try:
        module = importlib.import_module(import_name)
    except ImportError as exc:
        raise DeskError(MSG_API_IMPORT % (name, import_name, exc)) from None
    func = getattr(module, entry, None)
    if not callable(func):
        raise DeskError(MSG_API_UNSUPPORTED % name)
    return func


def _call_api(name: str, payload: dict, project_dir: Path, roster: Path | None):
    rows = _load_rows(roster, project_dir)
    row = _cli_registry().find(rows, name)
    if row is None:
        raise DeskError(MSG_NO_ROSTER % name)
    func = _load_entry(name, row, project_dir)
    try:
        result = func(**payload)
    except SystemExit as exc:            # 设备自己 sys.exit(N)：照 CLI 面口径记退码
        return {"__exit__": int(exc.code or 0)}
    return result if isinstance(result, dict) else {"result": result}


#: 子进程唤醒引导：设备侧一行不改——总台起它时先把唤醒上下文建好，再按本件跑。
#:
#: 目标形态三型（``SIH_DESK_SPAWN_MODE``；缺省＝file，与旧路由逐字节同）：
#:   file   —— 按件位跑（``runpy.run_path``；名册路由与按位路由共用此型）
#:   module —— 按模块名跑（``runpy.run_module``；点号形跟着导入面走）
#:   code   —— 按源码串跑（内联码；给测试件起一次性小算子用）
_WAKE_BOOTSTRAP = (
    "import json, os, runpy, sys\n"
    "from pathlib import Path\n"
    "root = Path(os.environ['SIH_DESK_PROJECT_DIR']).resolve()\n"
    "sys.path.insert(0, str(root / 'py'))\n"
    "import boot\n"
    "dirs = [str(root / 'py'), *boot.import_surface_dirs(root), str(root / 'engine' / 'runtime')]\n"
    "for d in reversed(dirs):\n"
    "    if d not in sys.path:\n"
    "        sys.path.insert(0, d)\n"
    "import pathreg, desk_wake\n"
    "desk_wake.wake(project_dir=root, paths=pathreg.Registry(root),\n"
    "               ledger=json.loads(os.environ.get('SIH_DESK_LEDGER') or '{}'),\n"
    "               ticket=os.environ.get('SIH_DESK_TICKET') or None)\n"
    "target = sys.argv[1]\n"
    "mode = os.environ.get('SIH_DESK_SPAWN_MODE') or 'file'\n"
    "if mode == 'module':\n"
    "    sys.argv = [target] + sys.argv[2:]\n"
    "    runpy.run_module(target, run_name='__main__', alter_sys=True)\n"
    "elif mode == 'code':\n"
    "    sys.argv = ['-c'] + sys.argv[2:]\n"
    "    exec(compile(target, '<desk-spawn>', 'exec'),\n"
    "         {'__name__': '__main__', '__file__': '<desk-spawn>'})\n"
    "else:\n"
    "    sys.argv = [target] + sys.argv[2:]\n"
    "    runpy.run_path(target, run_name='__main__')\n"
)


# ---- 作业位：名额／台账／进程组／信号转发（R40-W5-deskb 一期）----


class JobResult:
    """一只作业跑完的读数——形状对齐 ``subprocess.CompletedProcess``，另带作业号／名额。"""

    __slots__ = ("returncode", "stdout", "stderr", "job_id", "slot", "timed_out")

    def __init__(self, returncode, stdout, stderr, job_id, slot, timed_out=False):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.job_id = job_id
        self.slot = slot
        self.timed_out = timed_out


def _jobs():
    """作业位（同仓 py/desk_jobs.py）——台账与进程组读数都归它。"""
    import desk_jobs  # noqa: PLC0415 与本件同级
    return desk_jobs


def _concurrency(project_dir):
    """现成名额件（``sihruntime.concurrency``）：位置按导入面装配取，不复制。"""
    _jobs()._ensure_import_surface(project_dir)
    from sihruntime import concurrency  # noqa: PLC0415
    return concurrency


def _policy_path() -> Path:
    """并发政策件位——现成件的唯一出处（自测可替身成临时政策件）。"""
    from sihruntime import concurrency  # noqa: PLC0415
    return Path(concurrency.POLICY)


def _load_policy(project_dir):
    conc = _concurrency(project_dir)
    return conc.load_policy(_policy_path())


def _wait_budget(limit):
    """等位上限：调用单给了 timeout 就等不超过它；没给用缺省上限（秒）。"""
    return SLOT_WAIT_DEFAULT if limit is None else float(limit)


def _inherited_slot(project_dir, policy, env):
    """继承来的名额 ``(lane, index, fd)``——作业里再经总台调设备时**不重复占位**。

    认法：env 里的 ``lane:index:fd`` ＋ 该 fd 现开且 inode 正是那把槽锁文件
    （孙进程里 fd 号可能已被复用——对不上就不认，另占位，宁可多占也不虚占）。
    """
    parts = str(env.get(JOB_ENV_SLOT) or "").split(":")
    if len(parts) != 3:
        return None
    lane, index_text, fd_text = parts
    try:
        index, fd = int(index_text), int(fd_text)
    except ValueError:
        return None
    root = str(policy["slots"]["root_template"]).format(lane=lane)
    name = str(policy["slots"]["file_template"]).format(index=index)
    try:
        opened = os.fstat(fd)
        locked = (Path(project_dir) / root / name).stat()
    except OSError:
        return None
    if (opened.st_dev, opened.st_ino) != (locked.st_dev, locked.st_ino):
        return None
    return lane, index, fd


def _acquire_slot(project_dir, limit):
    """占一个名额：满位**排队等**（隔 ``SLOT_POLL_INTERVAL`` 探一次），等不到再拒。"""
    conc = _concurrency(project_dir)
    policy = _load_policy(project_dir)
    budget = _wait_budget(limit)
    deadline = time.monotonic() + budget
    while True:
        try:
            return conc.acquire(JOB_LANE, Path(project_dir), policy), policy
        except conc.ConcurrencyLimit:
            if time.monotonic() >= deadline:
                raise DeskError(MSG_SLOT_REFUSED % (
                    JOB_LANE, policy["lanes"][JOB_LANE], round(budget, 1))) from None
            time.sleep(SLOT_POLL_INTERVAL)


#: 在跑作业的进程组（job_id → pgid）——信号转发只认这张表。
_RUNNING_JOBS: dict[str, int] = {}
_SIGNAL_HOOKED = False


def _forward_signals(signum, _frame):
    """总台自己收到 SIGINT／SIGTERM：先转发给在跑作业的进程组，再照缺省语义退出。"""
    for pgid in list(_RUNNING_JOBS.values()):
        try:
            os.killpg(int(pgid), signum)
        except OSError:
            pass
    signal.signal(signum, signal.SIG_DFL)
    os.kill(os.getpid(), signum)


def _install_signal_forwarders():
    global _SIGNAL_HOOKED
    if _SIGNAL_HOOKED or threading.current_thread() is not threading.main_thread():
        return
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _forward_signals)
        except (ValueError, OSError):
            return
    _SIGNAL_HOOKED = True


def _job_row(job_id, tool, lane, index, pid, pgid, started_at, state, exit_code,
             killed_by, mem_free_pct, ended_at=""):
    return {"job_id": job_id, "tool": tool, "lane": lane,
            "slot": "%s:%d" % (lane, index), "pid": pid, "pgid": pgid,
            "started_at": started_at, "ended_at": ended_at, "state": state,
            "exit_code": exit_code, "killed_by": killed_by,
            "mem_free_pct": mem_free_pct}


def _run_job(argv, *, cwd, env, limit, project_dir, tool="", stdin=None) -> JobResult:
    """起一只子进程＝一个作业：占名额 → 登 running → 自成进程组 → 等／掐 → 回收整组 → 登终态。

    掐一律按**组**（``os.killpg``）：先 TERM、宽限后 KILL——``subprocess.run`` 的超时
    只杀直接子进程，孙进程会成孤儿（ppid=1 仍在原组里活着），按组杀才杀得干净。
    """
    jobs = _jobs()
    _surface(Path(project_dir))       # 导入面（现成件：名额／进程表都从这儿 import）
    _wake_self(Path(project_dir))     # 唤醒上下文（名额件导入期要仓根）
    policy = _load_policy(project_dir)
    inherited = _inherited_slot(project_dir, policy, env)
    slot = None
    if inherited is not None:
        lane, index, fd = inherited
    else:
        slot, policy = _acquire_slot(project_dir, limit)
        lane, index, fd = slot.lane, slot.index, slot.fd
    job_id = jobs.new_job_id()
    child_env = dict(env)
    child_env[JOB_ENV_ID] = job_id
    child_env[JOB_ENV_SLOT] = "%s:%d:%d" % (lane, index, fd)
    mem_free = jobs.mem_free_pct()
    started_at = jobs.now_utc()
    _install_signal_forwarders()
    try:
        proc = subprocess.Popen(argv, cwd=cwd, env=child_env,
                                stdin=subprocess.PIPE if stdin is not None else None,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, start_new_session=True, pass_fds=(fd,))
    except OSError as exc:
        if slot is not None:
            slot.release()
        raise DeskError("起子进程失败：%s" % exc) from None
    pgid = proc.pid            # start_new_session ⇒ 自成组长，pgid == pid
    if slot is not None:
        slot.detach_to_child()  # 子进程持锁 fd；父副本关掉（父退出不释放仍在跑的作业名额）
    _RUNNING_JOBS[job_id] = pgid
    try:
        jobs.append(project_dir, _job_row(job_id, tool, lane, index, proc.pid, pgid,
                                          started_at, "running", None, "", mem_free))
    except jobs.JobTableError as exc:
        jobs.kill_group(pgid)
        _RUNNING_JOBS.pop(job_id, None)
        raise DeskError(MSG_JOB_TABLE % exc) from None
    timed_out = False
    killed_by = ""
    try:
        out, err = proc.communicate(input=stdin, timeout=limit)
    except subprocess.TimeoutExpired:
        timed_out = True
        killed_by = "timeout"
        jobs.kill_group(pgid)
        try:
            out, err = proc.communicate(timeout=KILL_GRACE * 2)
        except subprocess.TimeoutExpired:
            out, err = "", ""
    finally:
        _RUNNING_JOBS.pop(job_id, None)
        if not timed_out and jobs.group_alive(project_dir, pgid):
            jobs.kill_group(pgid)      # 子进程已退、组里还剩孙进程：收尾回收整组
            killed_by = killed_by or "reap"
        try:
            jobs.append(project_dir, _job_row(
                job_id, tool, lane, index, proc.pid, pgid, started_at,
                "killed" if (timed_out or killed_by) else "done",
                proc.returncode, killed_by, mem_free, ended_at=jobs.now_utc()))
        except jobs.JobTableError as exc:
            sys.stderr.write("作业表收尾行写不上：%s\n" % exc)
    return JobResult(proc.returncode, out or "", err or "", job_id,
                     "%s:%d" % (lane, index), timed_out)


def _tool_label(handle, target) -> str:
    name = str(handle.get("name") or "").strip()
    return name or Path(str(target)).name


_SWEPT = False


def _startup_sweep(project_dir) -> None:
    """总台每次启动扫一次场：台账说 running 而 ``ps`` 里该组已无成员 → 追 ``lost`` 行。

    进程内只扫一次（首单给的项目目录即扫场根）；扫不上不拦总台，如实报一行。
    """
    global _SWEPT
    if _SWEPT:
        return
    _SWEPT = True
    try:
        _jobs().sweep(project_dir)
    except Exception as exc:  # noqa: BLE001 扫场读不上＝如实报，不改总台行为
        sys.stderr.write("启动扫场跳过：%s\n" % exc)


def _call_cli(handle, cli_pkg, project_dir: Path, ledger=None):
    argv = list(cli_pkg["argv"])
    run_env = dict(os.environ)
    run_env["SIH_DESK_PROJECT_DIR"] = str(project_dir)
    # 包式设备（入口件住在包里、用相对 import）按名册的 import_name 栏用 -m 起
    # （按文件跑必红：相对 import 没有包上下文）；没登 import_name 的照旧按文件起。
    target = str(handle["path"])
    mode = "file"
    import_name = str(handle.get("import_name") or "")
    if import_name and _is_package_entry(Path(target)):
        target = import_name
        mode = "module"
    run_env["SIH_DESK_SPAWN_MODE"] = mode
    if ledger:
        run_env["SIH_DESK_LEDGER"] = json.dumps(ledger, ensure_ascii=False)
        if ledger.get("ticket"):
            run_env["SIH_DESK_TICKET"] = str(ledger.get("ticket") or "")
    run_env.update({str(k): str(v) for k, v in (cli_pkg.get("env") or {}).items()})
    timeout = cli_pkg.get("timeout")
    limit = None if timeout is None else float(timeout)
    if limit is not None and limit > TIMEOUT_CAP:
        raise DeskError(MSG_TIMEOUT_OVER_CAP % (limit, TIMEOUT_CAP))
    res = _run_job([str(handle["interpreter"]), "-c", _WAKE_BOOTSTRAP, target, *argv],
                   cwd=str(project_dir), env=run_env, limit=limit,
                   project_dir=project_dir, tool=_tool_label(handle, target))
    if res.timed_out:
        raise DeskError(MSG_TIMEOUT % limit, timed_out=True,
                        stdout_tail=_tail(res.stdout), stderr_tail=_tail(res.stderr),
                        job_id=res.job_id, slot=res.slot)
    return res


def _validate(spec):
    if not isinstance(spec, dict):
        raise DeskError(MSG_SPEC_NOT_DICT % type(spec).__name__)
    tool = spec.get("tool")
    if not isinstance(tool, str) or not tool:
        raise DeskError(MSG_TOOL_MISSING)
    payload = spec.get("payload")
    if not isinstance(payload, dict):
        raise DeskError(MSG_PAYLOAD_MISSING)
    face = spec.get("face", "auto")
    if face not in FACE_VALUES:
        raise DeskError(MSG_FACE_BAD % (face,))
    cli_pkg = spec.get("cli")
    if cli_pkg is not None and not isinstance(cli_pkg, dict):
        raise DeskError(MSG_CLI_NOT_DICT % type(cli_pkg).__name__)
    if cli_pkg is not None:
        argv = cli_pkg.get("argv")
        if (not isinstance(argv, list) or not all(isinstance(a, str) for a in argv)):
            # 本仓口径：允许空 argv（大量设备无参跑；预研件要求非空——差异列报告）。
            raise DeskError(MSG_CLI_ARGV_BAD)
        env = cli_pkg.get("env")
        if env is not None and (not isinstance(env, dict)
                                or not all(isinstance(k, str) and isinstance(v, str)
                                           for k, v in env.items())):
            raise DeskError(MSG_CLI_ENV_BAD)
        timeout = cli_pkg.get("timeout")
        if timeout is not None and (isinstance(timeout, bool)
                                    or not isinstance(timeout, (int, float))
                                    or timeout <= 0):
            raise DeskError(MSG_CLI_TIMEOUT_BAD)
        if timeout is not None and float(timeout) > TIMEOUT_CAP:
            raise DeskError(MSG_TIMEOUT_OVER_CAP % (float(timeout), TIMEOUT_CAP))
    elif face == "cli":
        raise DeskError(MSG_CLI_MISSING)
    project_dir = payload.get("project_dir")
    if not isinstance(project_dir, str) or not project_dir.strip():
        raise DeskError(MSG_PROJDIR_MISSING)
    return tool, payload, face, cli_pkg, Path(project_dir)


#: 「问怎么用」的调用令牌：argv **恰为**这两个单令牌之一（混参不算）。
HELP_ARGV = (["--help"], ["-h"])


def _is_help_query(cli_pkg, route) -> bool:
    """调用单的 argv 恰为 ``--help``／``-h`` 一个参数＝「问怎么用」（只对命令行面）。"""
    if route != "cli" or not isinstance(cli_pkg, dict):
        return False
    return list(cli_pkg.get("argv") or []) in HELP_ARGV


def _route(spec, started):
    def elapsed():
        return time.perf_counter() - started

    try:
        tool, payload, face, cli_pkg, project_dir = _validate(spec)
    except DeskError as exc:
        return _error(exc.reason, duration=elapsed(), detail=exc.detail)

    route = "api" if face == "api" else "cli"
    streams = bool(payload.get("return_streams"))
    try:
        _startup_sweep(project_dir)
        _surface(project_dir)
        _wake_self(project_dir)
        roster = _roster_path(spec, project_dir)
        if route == "api":
            body = dict(payload)
            body.pop("project_dir", None)
            body.pop("return_streams", None)
            result = _call_api(tool, body, project_dir, roster)
            code = 0
            if isinstance(result, dict) and "__exit__" in result:
                code = int(result.pop("__exit__"))
                result = None
            return _envelope(_OK, device=tool, route=route, device_envelope=result,
                             device_exit_code=code, duration=elapsed())
        handle = _locate(tool, project_dir, roster)
        proc = _call_cli(handle, cli_pkg, project_dir)
    except DeskError as exc:
        return _error(exc.reason, device=tool, route=route, duration=elapsed(),
                      detail=exc.detail, timed_out=exc.timed_out,
                      stdout_tail=exc.stdout_tail, stderr_tail=exc.stderr_tail,
                      job_id=exc.job_id, slot=exc.slot)

    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    help_text = None
    code = proc.returncode
    if _is_help_query(cli_pkg, route):
        # 各台仍答各家的；总台只在回信时归一化：用法文本（退码 0／2 且有输出）
        # 原样放 help 键、退码按 0 报。真出错（退码既非 0 也非 2，或空输出）
        # 不装成功——退码照实透传，relay 记设备侧错。
        text = stdout if stdout.strip() else stderr
        if code in (0, 2) and text.strip():
            help_text = text
            code = 0
        elif code == 0:
            return _error(MSG_HELP_EMPTY, device=tool, route=route,
                          duration=elapsed(),
                          stdout_tail=_tail(stdout), stderr_tail=_tail(stderr),
                          job_id=getattr(proc, "job_id", ""),
                          slot=getattr(proc, "slot", ""))
    return _envelope(_OK, device=tool, route=route,
                     device_envelope=_last_json(stdout),
                     device_exit_code=code,
                     help_text=help_text,
                     stdout_tail=_tail(stdout), stderr_tail=_tail(stderr),
                     duration=elapsed(), streams=(stdout, stderr) if streams else None,
                     job_id=getattr(proc, "job_id", ""), slot=getattr(proc, "slot", ""))


def _last_json(text: str):
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return None


def call(spec) -> dict:
    """收调用单，回信封——**永不向调用方抛异常**（F-01）。"""
    started = time.perf_counter()
    try:
        return _route(spec, started)
    except Exception as exc:  # noqa: BLE001 末道兜底
        return _error("内部异常：%s: %s" % (type(exc).__name__, exc),
                      duration=time.perf_counter() - started)


def invoke(spec: dict) -> dict:
    """API 面正门（与命令行面同一入口）。"""
    return call(spec)


# ---- 器件子进程面（总台现建唤醒上下文） ----
#
# 为什么有这一面：唤醒上下文是**进程内状态**，不随环境继承。测试件（跑测器已唤醒它）
# 再起器件子进程时，子进程只继承 ``PYTHONPATH``，拿不到唤醒上下文——子进程 import 产品件
# 时，模块级 ``_wake.project_dir(...)`` 即抛 ``not_woken``。此前只有三条路，都绕开总台：
# 手拼 ``PYTHONPATH`` 跑 ``-c``、直接 ``python3 某件.py``、``boot.call``。本面是那三条路的
# 唯一替身：**总台在子进程里现建唤醒上下文**，调用方不碰环境、不碰导入面。
# 规矩：测试件不许自己拼唤醒环境、不许往 ``sys.path`` 塞字面目录、不许自己找仓根。

MSG_SPAWN_SPEC = ("起子进程的调用单须为 dict（tool／file／module／code 恰给一个；"
                   "argv／env／cwd／timeout／project_dir 可选）")
MSG_SPAWN_NO_TARGET = ("起子进程须给一个目标：tool（名册名）／file（件位）／"
                       "module（模块名）／code（源码串）")
MSG_SPAWN_MULTI_TARGET = "起子进程只许给一个目标：tool／file／module／code 四者之一"
MSG_SPAWN_ARGV_BAD = "argv 须为 list[str]（子进程令牌表，接在目标之后）"
MSG_SPAWN_ENV_BAD = "env 须为 dict[str, str]（追加给子进程的环境；值为 None＝从子进程环境里删掉）"
MSG_SPAWN_CWD_BAD = "cwd 须为非空 str（子进程工作目录）"
MSG_SPAWN_TIMEOUT_BAD = "timeout 须为正数（秒；上限 1800）"
MSG_SPAWN_STDIN_BAD = "stdin 须为 str（喂给子进程的标准输入；不给＝空输入）"
MSG_SPAWN_FILE_MISSING = "起子进程的目标件不在盘：%s"
MSG_SPAWN_NOT_AWOKEN = ("本进程未被总台唤醒：起子进程要先有唤醒上下文"
                        "（工具不许自己找仓根——仓根只从唤醒上下文取）")

#: 目标四型（互斥；恰给一个）。
_SPAWN_TARGETS = ("tool", "file", "module", "code")


def _spawn_project_dir(given) -> Path:
    """子进程的项目目录：调用单给了就用；没给就取**本进程的唤醒上下文**。

    没醒即失败关闭——不给「没唤醒也能取仓根」留口子（本件不读环境变量、不扫目录）。
    """
    if isinstance(given, str) and given.strip():
        return Path(given)
    import desk_wake  # noqa: PLC0415 与本件同目录
    if not desk_wake.is_awake():
        raise DeskError(MSG_SPAWN_NOT_AWOKEN)
    return desk_wake.project_dir()


def _wake_ticket_env() -> dict:
    """本进程的唤醒票（账本语境＋票 id）——递给子进程，让子进程拿到同一份账本语境。"""
    import desk_wake  # noqa: PLC0415 与本件同目录
    if not desk_wake.is_awake():
        return {}
    try:
        ticket = desk_wake.ticket_for()
    except Exception:  # noqa: BLE001 票取不出＝不递（子进程没票照样醒）
        return {}
    out: dict = {}
    ledger = ticket.get("ledger")
    if ledger:
        out["SIH_DESK_LEDGER"] = json.dumps(ledger, ensure_ascii=False)
    if ticket.get("ticket"):
        out["SIH_DESK_TICKET"] = str(ticket["ticket"])
    return out


def _spawn_route(spec, started):
    if not isinstance(spec, dict):
        raise DeskError(MSG_SPAWN_SPEC)
    given = [k for k in _SPAWN_TARGETS if spec.get(k) not in (None, "")]
    if not given:
        raise DeskError(MSG_SPAWN_NO_TARGET)
    if len(given) > 1:
        raise DeskError(MSG_SPAWN_MULTI_TARGET)
    mode = given[0]
    argv = spec.get("argv")
    argv = [] if argv is None else argv
    if not isinstance(argv, list) or not all(isinstance(a, str) for a in argv):
        raise DeskError(MSG_SPAWN_ARGV_BAD)
    env_patch = spec.get("env")
    env_patch = {} if env_patch is None else env_patch
    if not isinstance(env_patch, dict) or not all(
            isinstance(k, str) and (v is None or isinstance(v, str))
            for k, v in env_patch.items()):
        raise DeskError(MSG_SPAWN_ENV_BAD)
    cwd = spec.get("cwd")
    if cwd is not None and (not isinstance(cwd, str) or not cwd.strip()):
        raise DeskError(MSG_SPAWN_CWD_BAD)
    timeout = spec.get("timeout")
    if timeout is not None and (isinstance(timeout, bool)
                                or not isinstance(timeout, (int, float))
                                or timeout <= 0):
        raise DeskError(MSG_SPAWN_TIMEOUT_BAD)
    if timeout is not None and float(timeout) > TIMEOUT_CAP:
        raise DeskError(MSG_TIMEOUT_OVER_CAP % (float(timeout), TIMEOUT_CAP))
    stdin = spec.get("stdin")
    if stdin is not None and not isinstance(stdin, str):
        raise DeskError(MSG_SPAWN_STDIN_BAD)
    project_dir = _spawn_project_dir(spec.get("project_dir"))
    _startup_sweep(project_dir)

    if mode == "tool":
        handle = _locate(str(spec["tool"]), project_dir, None)
        target = str(handle["path"])
        mode = "file"          # 名册行的入口件＝按件位跑（同 _call_cli 的跑法）
    elif mode == "file":
        target = str(spec["file"])
        if not Path(target).is_file():
            raise DeskError(MSG_SPAWN_FILE_MISSING % target)
    else:
        target = str(spec[mode])

    run_env = dict(os.environ)
    run_env["SIH_DESK_PROJECT_DIR"] = str(project_dir)
    run_env["SIH_DESK_SPAWN_MODE"] = mode
    run_env.update(_wake_ticket_env())
    for key, value in env_patch.items():
        if value is None:
            run_env.pop(str(key), None)      # 值为 None＝从子进程环境里删掉
        else:
            run_env[str(key)] = str(value)
    limit = None if timeout is None else float(timeout)
    if limit is not None and limit > TIMEOUT_CAP:
        raise DeskError(MSG_TIMEOUT_OVER_CAP % (limit, TIMEOUT_CAP))
    res = _run_job([sys.executable, "-c", _WAKE_BOOTSTRAP, target, *argv],
                   cwd=str(cwd or project_dir), env=run_env, limit=limit,
                   project_dir=project_dir,
                   tool=str(spec.get("tool") or given[0]),
                   stdin=stdin)
    if res.timed_out:
        raise DeskError(MSG_TIMEOUT % limit, timed_out=True,
                        stdout_tail=_tail(res.stdout), stderr_tail=_tail(res.stderr),
                        job_id=res.job_id, slot=res.slot)
    stdout = res.stdout or ""
    stderr = res.stderr or ""
    return _envelope(_OK, device=target, route="cli",
                     device_envelope=_last_json(stdout),
                     device_exit_code=res.returncode,
                     stdout_tail=_tail(stdout), stderr_tail=_tail(stderr),
                     duration=time.perf_counter() - started,
                     streams=(stdout, stderr),
                     job_id=res.job_id, slot=res.slot)


def spawn(spec: dict) -> dict:
    """起一只**器件子进程**——总台在子进程里现建唤醒上下文；回执＝信封。

    调用单（**不是**名册那五键调用单；名册那套走 :func:`call`）：

      ``tool``   —— 名册名（``core/law/cli-registry.toml`` 有行）；按名册取入口件；
      ``file``   —— 件位（仓内路径）；按件位跑；
      ``module`` —— 模块名（点号形）；按模块跑；
      ``code``   —— 源码串；按源码跑；
      四者恰给一个；另可给 ``argv``（令牌表）／``env``（追加环境；值为 None＝删掉）／
      ``cwd``（工作目录）／``stdin``（喂给子进程的标准输入）／``timeout``（秒，上限 1800）／
      ``project_dir``（缺省取本进程的唤醒上下文）。

    回执＝信封（同 :func:`call` 形状）：``status``／``device_exit_code``／``streams``
    （子进程输出恒在——本面的主读数就是它）／``observe_*``。**永不向调用方抛异常**。

    没有本面之前，测试件起器件子进程只有三条绕开总台的路（手拼 ``PYTHONPATH`` 跑 ``-c``、
    直接 ``python3 某件.py``、``boot.call``），三条都拿不到唤醒上下文。
    """
    started = time.perf_counter()
    try:
        return _spawn_route(spec, started)
    except DeskError as exc:
        return _error(exc.reason, duration=time.perf_counter() - started,
                      detail=exc.detail, timed_out=exc.timed_out,
                      stdout_tail=exc.stdout_tail, stderr_tail=exc.stderr_tail)
    except Exception as exc:  # noqa: BLE001 末道兜底
        return _error("内部异常：%s: %s" % (type(exc).__name__, exc),
                      duration=time.perf_counter() - started)


# ---- 命令行面 ----


def _emit(envelope) -> None:
    sys.stdout.write(json.dumps(envelope, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _emit_err(envelope, code=None) -> int:
    why = relay_errmsg(envelope, code=code)
    if why:
        sys.stderr.write(why + "\n")
        sys.stderr.flush()
    return code if code is not None else relay_exit(envelope)


import atexit as _atexit  # noqa: E402 进程退出兜底清沙盒（含测试子进程）


def _atexit_cleanup() -> None:
    # 进程退出兜底：本函数可能在 `if __name__ == "__main__"` 早退后触发——此时
    # 下方的沙盒定义（_KEEP_SANDBOXES／cleanup_test_ledgers）尚未求值。故一律从
    # globals() 取、取不到即视为「没建过沙盒」跳过，不依赖未定义名（防 NameError）。
    if not globals().get('_KEEP_SANDBOXES', False):
        cleanup = globals().get('cleanup_test_ledgers')
        if cleanup is not None:
            cleanup(keep=False)


_atexit.register(_atexit_cleanup)


def _read_spec(path):
    try:
        with open(path, encoding="utf-8") as fh:
            spec = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, "调用单文件读不上或不是合法 JSON：%s（%s）" % (path, exc)
    if not isinstance(spec, dict):
        return None, "调用单文件顶层须为 dict：%s（实得 %s）" % (path, type(spec).__name__)
    return spec, None


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "call":
        if len(args) != 2:
            bad = _error("call 须恰给一个调用单路径：用法：desk_gateway.py call <spec.json>")
            _emit(bad)
            return _emit_err(bad, 2)
        spec, err = _read_spec(args[1])
        if err is not None:
            bad = _error(err)
            _emit(bad)
            return _emit_err(bad, 2)
        envelope = call(spec)
        _emit(envelope)
        return _emit_err(envelope)
    bad = _error("用法错：没认得的子命令（在册子命令面恰一个：call）")
    _emit(bad)
    return _emit_err(bad, 2)


if __name__ == "__main__":
    sys.exit(main())

# ---------------------------------------------------------------------------
# 测试账本沙盒（R175／A-10 §六；总台侧唯一建设点）


def make_test_ledger(project_dir, *, identity: str = "runner") -> dict:
    """建一个测试账本沙盒，回 ``{"ctx": 四键, "env": 传输形三变量, "root": 沙盒根}``。

    六条硬约束逐条在此落（A-10 §六）：
      ① 沙盒根 ``tempfile.mkdtemp`` 后 ``resolve()``，父链逐层 ``lstat``——有符号链接即拒；
      ② 建前用 ``pairing.production_pair``／``is_production_root``／``is_production_db`` 反查，
         命中生产即抛错（**不落盘**）；
      ③ 页根与库按同一口径配对，且 ``page_root != db_path``；
      ④ **不设** ``SIH_LEDGER_WRITE_AUTHORIZED``；
      ⑤ 页根／库只从本函数产出的账本语境出，不从继承环境出（调用方负责清继承值）；
      ⑥ 测跑身份一律 ``sim-*``（票里的 ``by``／``ticket``）。

    沙盒一律在树外（系统临时目录）；只做身份比对，不读生产件内容。
    """
    import datetime as _dt
    import json as _json
    import shutil as _shutil
    import tempfile as _tempfile
    from pathlib import Path as _Path

    import page_ledger.pairing as pairing  # noqa: PLC0415 惰性：只有真建沙盒才装
    import page_ledger.policy as plp  # noqa: PLC0415

    policy = plp.load_policy()
    base = _Path(_tempfile.mkdtemp(prefix="sih-test-ledger-")).resolve()   # ①
    for node in (base, *base.parents):                                    # ① 父链 lstat
        if node.is_symlink():
            import shutil as _sh
            _sh.rmtree(str(base), ignore_errors=True)
            raise DeskError(f"测试账本沙盒拒建：父链含符号链接 {node}")
    page_root = base / "pages"
    db_path = base / "ledger.sqlite"
    if page_root == db_path:                                              # ③
        raise DeskError("测试账本沙盒拒建：页根与库同一路径")
    try:                                                                  # ②
        if pairing.is_production_root(policy, page_root) or \
                pairing.is_production_db(policy, db_path):
            import shutil as _sh
            _sh.rmtree(str(base), ignore_errors=True)
            raise DeskError("测试账本沙盒拒建：沙盒位命中生产页根／生产库（不落盘）")
    except DeskError:
        raise
    except Exception as exc:                                              # 判据缺件＝fail-closed
        raise DeskError(f"测试账本沙盒拒建：配对护栏判不出（{exc}）") from None
    try:
        page_root.mkdir(parents=True, exist_ok=True)
    except OSError:
        _shutil.rmtree(base, ignore_errors=True)   # 建不成也不留盘
        raise
    ticket = {"read_mode": "page_ledger", "write_mode": "dual_write",
              "ticket": f"sim-{identity}", "by": f"sim-{identity}",
              "at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
    ctx = {"page_root": str(page_root), "db_path": str(db_path),
           "read_mode": ticket["read_mode"], "write_mode": ticket["write_mode"]}
    env = {"SIH_LEDGER_HOME": str(page_root), "SIH_LEDGER_DB": str(db_path),
           "SIH_LEDGER_MODE_SESSION": _json.dumps(ticket, ensure_ascii=False,
                                                 sort_keys=True)}
    env.pop("SIH_LEDGER_WRITE_AUTHORIZED", None)                          # ④
    _TEST_LEDGER_ROOTS.append(base)
    return {"ctx": ctx, "env": env, "root": str(base), "ticket": ticket["ticket"]}


#: 本轮跑测建过的沙盒根（跑完默认清；--keep-sandboxes 留）。
_TEST_LEDGER_ROOTS: list = []
#: 保留开关（cleanup(keep=True) 置真；进程退出钩子照办）。
_KEEP_SANDBOXES = False


def cleanup_test_ledgers(*, keep: bool = False) -> list:
    """清掉本轮建过的测试账本沙盒（异常退出也调）；``keep=True`` 只回清单不清。"""
    global _KEEP_SANDBOXES
    if keep:
        _KEEP_SANDBOXES = True
    import shutil as _shutil
    roots = list(_TEST_LEDGER_ROOTS)
    if not keep:
        for root in roots:
            _shutil.rmtree(str(root), ignore_errors=True)
        _TEST_LEDGER_ROOTS.clear()
    return [str(r) for r in roots]
