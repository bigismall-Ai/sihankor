"""作业位（desk-jobs）——总台起的每个子进程：一个名额、一行台账、能查能掐、不成孤儿。

落位：``<项目目录>/.sia/desk-jobs/jobs.ndjson``（只追加；**不进 records/**、不是账本流、不进 git）。
依据两条（都现读、不抄数值）：
  * ``.gitignore`` 第 14 行 ``.sia/``——运行态不入 git；
  * ``core/paths.toml`` 把 ``.sia``／``.sih`` 登记为**仓外机器本地接入段**（declared_exception，
    owner=state/config：「由消费件自解析，不作仓根相对键」）——与存活线取消标记
    ``.sia/cancel-run``（``core/law/liveness-policy.toml`` 的 ``[cancel].cancel_marker``）
    同一落位族：消费件自解析，不进位置键表。

进程表与组合计**不复制**：直接 import 沙箱件的 ``group_stats``／``_proc_table``
（``engine/runtime/sihruntime/shell_sandbox.py``）。位置按**导入面装配**取
（``boot.import_surface_dirs``，登记面给 engine/runtime 这一键），本件不写位置字面。

台账字段（每行全量，只追加；同一 ``job_id`` 的最后一行即该作业的最新态）：
  job_id／tool／lane／slot／pid／pgid／started_at／ended_at／state／exit_code／
  killed_by／mem_free_pct
state 闭集：running／done／killed／lost（lost＝台账说在跑、``ps`` 里该组已无成员）。
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

#: 作业表落位（相对项目目录；.sia 是机器本地接入段，由本件自解析）。
JOBS_REL = ".sia/desk-jobs/jobs.ndjson"

#: 台账字段闭集（顺序＝落盘顺序；装载即验，缺键即拒）。
JOB_FIELDS = ("job_id", "tool", "lane", "slot", "pid", "pgid", "started_at",
              "ended_at", "state", "exit_code", "killed_by", "mem_free_pct")

#: 作业态闭集。
JOB_STATES = ("running", "done", "killed", "lost")

#: 掐组宽限（秒）：先 TERM，宽限内不退再 KILL。
KILL_GRACE = 2.0


class JobTableError(Exception):
    """作业表读写错（失败关闭：表不可信即不猜）。"""


# ---------------------------------------------------------------- 导入面与沙箱件

def _ensure_import_surface(project_dir) -> None:
    """把导入面（登记面装配出的目录集）补进 ``sys.path``——只为 import 现成件，不找仓根。"""
    try:
        import sihruntime.shell_sandbox  # noqa: F401,PLC0415
        return
    except ImportError:
        pass
    import boot  # noqa: PLC0415 引导件唯一出处
    for path in boot.import_surface_dirs(Path(project_dir)):
        if path not in sys.path:
            sys.path.insert(0, path)


def _sandbox(project_dir):
    _ensure_import_surface(project_dir)
    from sihruntime import shell_sandbox  # noqa: PLC0415 现成件（不复制）
    return shell_sandbox


# ---------------------------------------------------------------- 台账

def table_path(project_dir) -> Path:
    return Path(project_dir, JOBS_REL)


def now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_job_id() -> str:
    return "job-%s-%d-%s" % (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()),
                             os.getpid(), uuid.uuid4().hex[:6])


def mem_free_pct():
    """系统内存空闲百分比：macOS 解析 ``memory_pressure`` 的 free percentage；取不到回 ``None``（不报错）。"""
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["memory_pressure"], capture_output=True, text=True,
                             timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"free percentage:\s*(\d+)%", out.stdout or "")
    return int(match.group(1)) if match else None


def append(project_dir, record: dict) -> dict:
    """追加一行台账（只追加；缺键即拒——表是审计面，不写半行）。"""
    missing = [key for key in JOB_FIELDS if key not in record]
    if missing:
        raise JobTableError("作业表行缺键：%s" % ", ".join(missing))
    path = table_path(project_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({key: record[key] for key in JOB_FIELDS},
                                    ensure_ascii=False) + "\n")
    except OSError as exc:
        raise JobTableError("作业表写不上：%s（%s）" % (path, exc)) from None
    return record


def read(project_dir) -> list[dict]:
    """读全表（坏行如实报，不静默跳过：末行可能是一笔未写完的追加，只容忍最后一行）。"""
    path = table_path(project_dir)
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise JobTableError("作业表读不上：%s（%s）" % (path, exc)) from None
    rows: list[dict] = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            if index == len(lines) - 1:
                continue                      # 正在写的那一行
            raise JobTableError("作业表坏行（第 %d 行）：%s" % (index + 1, path)) from None
    return rows


def latest(project_dir) -> dict[str, dict]:
    """按 ``job_id`` 折叠：只追加表的读面——同一作业最后一行即最新态。"""
    folded: dict[str, dict] = {}
    for row in read(project_dir):
        job_id = str(row.get("job_id") or "")
        if job_id:
            folded[job_id] = row
    return folded


def running(project_dir) -> list[dict]:
    return [row for row in latest(project_dir).values() if row.get("state") == "running"]


# ---------------------------------------------------------------- 进程组（复用沙箱件）

def group_stats(project_dir, pgid: int):
    """(活进程数, 合计占用字节)——沙箱件的现成函数（不复制）。"""
    return _sandbox(project_dir).group_stats(int(pgid))


def group_alive(project_dir, pgid: int) -> bool:
    try:
        return group_stats(project_dir, pgid)[0] > 0
    except Exception:                        # noqa: BLE001 读不到＝不判「活着」（由 sweep 判 lost）
        return False


def kill_group(pgid: int) -> None:
    """按**进程组**杀：先 TERM，宽限后 KILL（作业自成进程组才杀得干净、不误伤调用者）。"""
    for sig, wait in ((signal.SIGTERM, KILL_GRACE), (signal.SIGKILL, 0.0)):
        try:
            os.killpg(int(pgid), sig)
        except (OSError, ProcessLookupError):
            return
        deadline = time.monotonic() + wait
        while wait and time.monotonic() < deadline:
            time.sleep(0.05)
            try:
                os.killpg(int(pgid), 0)
            except OSError:
                return


# ---------------------------------------------------------------- 查／掐／扫场

def kill(project_dir, job_id: str, *, by: str = "jobs-kill") -> dict:
    """按作业号取 pgid → 按组杀 → 追加 ``killed`` 行。"""
    row = latest(project_dir).get(str(job_id))
    if row is None:
        raise JobTableError("作业表无此作业号：%s" % job_id)
    pgid = row.get("pgid")
    alive = bool(pgid) and group_alive(project_dir, int(pgid))
    if alive:
        kill_group(int(pgid))
    return append(project_dir, {
        "job_id": row.get("job_id"), "tool": row.get("tool"), "lane": row.get("lane"),
        "slot": row.get("slot"), "pid": row.get("pid"), "pgid": pgid,
        "started_at": row.get("started_at"), "ended_at": now_utc(), "state": "killed",
        "exit_code": row.get("exit_code"), "killed_by": by,
        "mem_free_pct": row.get("mem_free_pct"),
    })


def sweep(project_dir) -> list[dict]:
    """台账说 running 而 ``ps`` 里该组已无成员 → 追加 ``lost`` 行（总台每次启动跑一次）。"""
    lost: list[dict] = []
    for row in running(project_dir):
        pgid = row.get("pgid")
        if pgid and group_alive(project_dir, int(pgid)):
            continue
        lost.append(append(project_dir, {
            "job_id": row.get("job_id"), "tool": row.get("tool"), "lane": row.get("lane"),
            "slot": row.get("slot"), "pid": row.get("pid"), "pgid": pgid,
            "started_at": row.get("started_at"), "ended_at": now_utc(), "state": "lost",
            "exit_code": None, "killed_by": "",
            "mem_free_pct": row.get("mem_free_pct"),
        }))
    return lost


def list_rows(project_dir) -> list[dict]:
    """在跑作业的现算读数：台台账字段＋活进程数／合计占用。"""
    out: list[dict] = []
    for row in running(project_dir):
        pgid = row.get("pgid")
        count, bytes_ = (0, 0)
        if pgid:
            try:
                count, bytes_ = group_stats(project_dir, int(pgid))
            except Exception:                # noqa: BLE001 读不到如实记 0／0
                count, bytes_ = 0, 0
        item = dict(row)
        item["procs"] = count
        item["bytes"] = bytes_
        out.append(item)
    return out


# ---------------------------------------------------------------- 命令行面

def _render(row: dict) -> str:
    return ("%s  tool=%s lane=%s slot=%s pgid=%s procs=%s rss=%.1fMB mem_free=%s%%"
            % (row.get("job_id"), row.get("tool"), row.get("lane"), row.get("slot"),
               row.get("pgid"), row.get("procs"),
               (row.get("bytes") or 0) / (1024.0 * 1024.0),
               row.get("mem_free_pct")))


def main(project_dir, argv: list[str]) -> int:
    args = [str(a) for a in argv]
    action = args[0] if args else "list"
    try:
        if action == "list":
            rows = list_rows(project_dir)
            for row in rows:
                print(_render(row))
            print(json.dumps({"tool": "desk-jobs", "status": "ok", "action": "list",
                              "running": len(rows)}, ensure_ascii=False))
            return 0
        if action == "kill":
            if len(args) != 2:
                raise JobTableError("用法：jobs kill <job_id>")
            row = kill(project_dir, args[1])
            print(_render({**row, "procs": 0, "bytes": 0}))
            print(json.dumps({"tool": "desk-jobs", "status": "ok", "action": "kill",
                              "job_id": row["job_id"]}, ensure_ascii=False))
            return 0
        if action == "sweep":
            lost = sweep(project_dir)
            for row in lost:
                print("lost %s pgid=%s" % (row.get("job_id"), row.get("pgid")))
            print(json.dumps({"tool": "desk-jobs", "status": "ok", "action": "sweep",
                              "lost": len(lost)}, ensure_ascii=False))
            return 0
    except JobTableError as exc:
        print(str(exc), file=sys.stderr)
        print(json.dumps({"tool": "desk-jobs", "status": "reject",
                          "detail": str(exc)}, ensure_ascii=False))
        return 2
    print("用法：jobs list｜jobs kill <job_id>｜jobs sweep", file=sys.stderr)
    return 2
