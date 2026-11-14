"""判卷器（judge）——判卷零 LLM：只跑命令、看退出码。

判据两形（与 agents/tasks.toml 的判据注册表同口径）：

  * `nodes_pass`（bugfix_nodes 类）：在靶场逐节点跑 `pytest -q <节点>`，
    **逐节点退出码**——全过＝pass，任一非零＝fail。
  * `command`（recreate／gui_web 类）：按 `accept_cmds` 逐条跑命令（shell），
    退出码全零＝pass。

本件**不调模型、不联网、不写账号**：判卷器只读靶场、只跑进程、只取退出码。
它自己的正确性由金标自验背书（铁律四）：金标→必过、无补丁→必 fail、错补丁→必 fail
（见 `sih bench selfcheck` 与 runtime/tests/test_bench_bank.py）。

判卷面与跑批面严格分离：金标（gold）只在本件与自验面可见，**绝不进跑批器喂给
引擎的材料**（防泄漏考题在 runtime/tests/test_bench_bank.py 的「金标隔离」组）。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

#: 单条判卷命令的墙钟上限（秒）——不让一条挂死命令拖住整批。
DEFAULT_TIMEOUT = 900

#: 判据名 → 判卷形。判据名闭集在册子（bank.toml [schema].gates）现读，此处只给
#: 「判据名怎么判」的形状映射（形状不是闭集，是执法面的实现）。
GATE_SHAPES = ("nodes_pass", "command")


class JudgeError(Exception):
    """判不了（环境问题）——不冒充 pass 也不冒充 fail。"""


def _judge_field(question) -> dict:
    judge = getattr(question, "judge", None)
    if judge is None and isinstance(question, dict):
        judge = question.get("judge")
        if judge is None and "gate" in question:
            judge = question          # 直接给判据段（自带 gate 键）
    if not isinstance(judge, dict):
        raise JudgeError("题目没有 judge 段（判据缺参）")
    return judge


def _run(argv: list[str], cwd: Path, timeout: int,
         python: str | None = None) -> dict:
    """跑一条命令，返回退出码与输出摘要（不抛异常——非零退出码就是读数）。"""
    env = dict(os.environ)
    # PYTHONPATH 压住 venv 里指向别处的 editable 安装（src／lib 布局的仓都排前）。
    paths = [str(cwd)]
    for layout in ("src", "lib"):
        if (cwd / layout).is_dir():
            paths.append(str(cwd / layout))
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTEST_ADDOPTS", None)
    if python:
        # 验收命令里的解释器指向靶场 venv（PATH 也排前，命令里的裸 python 才对）。
        env["PATH"] = os.pathsep.join([str(Path(python).parent), env.get("PATH", "")])
    try:
        proc = subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        return {"returncode": -1, "timed_out": True,
                "summary": [f"超时（>{timeout}s）"], "output": exc.stdout or ""}
    except OSError as exc:
        raise JudgeError(f"命令跑不起来：{argv[:2]}：{exc}") from exc
    raw = (proc.stdout or "") + (proc.stderr or "")
    tail = [ln.strip() for ln in raw.splitlines() if ln.strip()][-6:]
    return {"returncode": int(proc.returncode), "timed_out": False,
            "summary": tail, "output": raw}


def node_status(returncode: int, output: str) -> str:
    """一个节点跑完的态：passed／failed／error／skipped。

    口径（照 pytest 的汇总行）：退出码非零且报 "failed" ＝ 真失败（断言不过）；
    报 "error" ＝ 环境/收集错误（模块导不进来那类）——两者不可混：自验面要能
    分辨「题没做对」与「环境坏了」。
    """
    text = output or ""
    if returncode == 0:
        if re.search(r"\bskipped\b", text) and not re.search(r"\bpassed\b", text):
            return "skipped"
        return "passed"
    if re.search(r"\bfailed\b", text):
        return "failed"
    return "error"


def judge_nodes(work_dir: Path, nodes: list[str], *, python: str | None = None,
                timeout: int = DEFAULT_TIMEOUT) -> dict:
    """逐节点判卷（pytest -q；逐节点退出码）。"""
    work = Path(work_dir).resolve()
    interp = python or sys.executable
    rows = []
    for node in nodes:
        argv = [interp, "-m", "pytest", "-q", "-p", "no:cacheprovider", node]
        result = _run(argv, work, timeout)
        rows.append({"node": node, "returncode": result["returncode"],
                     "status": node_status(result["returncode"], result["output"]),
                     "timed_out": result["timed_out"], "summary": result["summary"]})
    passed = bool(rows) and all(r["returncode"] == 0 for r in rows)
    return {"verdict": "pass" if passed else "fail", "nodes": rows,
            "passed": sum(1 for r in rows if r["returncode"] == 0),
            "failed": sum(1 for r in rows if r["status"] == "failed"),
            "errored": sum(1 for r in rows if r["status"] == "error"),
            "total": len(rows)}


def judge_commands(work_dir: Path, cmds: list[str], *,
                   timeout: int = DEFAULT_TIMEOUT,
                   python: str | None = None) -> dict:
    """按验收命令判卷（shell；逐条退出码）。"""
    work = Path(work_dir).resolve()
    interp = python or sys.executable
    rows = []
    for cmd in cmds:
        real = str(cmd).replace("{python}", interp)
        result = _run(["/bin/sh", "-c", real], work, timeout, python=interp)
        rows.append({"cmd": real, "returncode": result["returncode"],
                     "status": "passed" if result["returncode"] == 0 else "failed",
                     "timed_out": result["timed_out"], "summary": result["summary"]})
    passed = bool(rows) and all(r["returncode"] == 0 for r in rows)
    return {"verdict": "pass" if passed else "fail", "commands": rows,
            "passed": sum(1 for r in rows if r["returncode"] == 0),
            "total": len(rows)}


def judge(question, work_dir: Path, *, python: str | None = None,
          timeout: int = DEFAULT_TIMEOUT) -> dict:
    """按题目的判据判卷（gate 名决定判法；参数现读题目册）。"""
    judge_spec = _judge_field(question)
    gate = str(judge_spec.get("gate") or "")
    work = Path(work_dir).resolve()
    if not work.is_dir():
        raise JudgeError(f"靶场不在：{work}")
    if gate == "nodes_pass":
        nodes = list(judge_spec.get("fail_to_pass") or [])
        if not nodes:
            raise JudgeError("判据 nodes_pass 缺 fail_to_pass 节点清单")
        out = judge_nodes(work, nodes, python=python, timeout=timeout)
    elif gate == "command":
        cmds = list(judge_spec.get("accept_cmds") or [])
        if not cmds:
            raise JudgeError("判据 command 缺 accept_cmds")
        out = judge_commands(work, cmds, timeout=timeout, python=python)
    else:
        raise JudgeError(f"判据名越闭集：{gate!r} ∉ {list(GATE_SHAPES)}")
    out["gate"] = gate
    out["work_dir"] = str(work)
    return out


def apply_patch(work_dir: Path, patch_text: str) -> dict:
    """把一段统一 diff 打进靶场（git apply；非 git 目录退 patch -p1）。

    返回 {"applied": bool, "error": str}：打不上就是打不上——不吞、不糊。
    """
    work = Path(work_dir).resolve()
    if not patch_text.strip():
        return {"applied": False, "error": "补丁为空"}
    if (work / ".git").exists():
        argv = ["git", "apply", "--whitespace=nowarn", "-"]
        fallback = ["git", "apply", "--3way", "--whitespace=nowarn", "-"]
    else:
        # BSD patch 从 stdin 读补丁（不带 "-"：那会被当成待补的文件名）。
        argv = ["patch", "-p1", "--forward", "--batch"]
        fallback = argv
    for cmd in (argv, fallback):
        try:
            proc = subprocess.run(cmd, cwd=str(work), input=patch_text,
                                  capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"applied": False, "error": f"打补丁失败：{exc}"}
        if proc.returncode == 0:
            return {"applied": True, "error": ""}
        err = ((proc.stdout or "") + (proc.stderr or "")).strip()[-400:]
    return {"applied": False, "error": err}


def wrong_patch_candidates(work_dir: Path, patch_text: str,
                           gold_files: list[str] | None = None) -> list[str]:
    """「错补丁」的候选破坏点：金标碰过的 .py 文件。

    金标是补丁形态时，从统一 diff 里抽被改动的 .py；金标是目录形态时（自命题），
    用目录里的非测试 .py 文件（改坏的是「解法」不是「考卷」）。
    """
    out: list[str] = []
    for rel in _touched_py_files(patch_text or ""):
        if rel not in out:
            out.append(rel)
    if not out:
        for rel in (gold_files or []):
            rel = str(rel).replace("\\", "/")
            if not rel.endswith(".py"):
                continue
            name = rel.rsplit("/", 1)[-1]
            if name.startswith("test_") or name.endswith("_test.py"):
                continue
            if rel not in out:
                out.append(rel)
    return out


def semantic_break_diff(path: Path, rel: str | None = None) -> str:
    """在一处「语义破坏」：文件末尾追加一行 `raise AssertionError(...)`。

    模块导入即炸 → 被测节点必红。这是**夹具**（造错补丁用），不是答案面。
    返回统一 diff（空串＝这个文件没法破坏）；diff 里的路径是仓根相对路径。
    """
    import difflib

    path = Path(path)
    if not path.is_file():
        return ""
    before = path.read_text(encoding="utf-8", errors="replace")
    after = before + '\nraise AssertionError("bench: wrong patch fixture")\n'
    name = (rel or path.name).replace("\\", "/")
    return "".join(difflib.unified_diff(
        before.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile=f"a/{name}", tofile=f"b/{name}"))


def _touched_py_files(patch_text: str) -> list[str]:
    """从统一 diff 里抽出被改动的 .py 文件（相对路径）。"""
    out: list[str] = []
    for line in patch_text.splitlines():
        if not line.startswith("diff --git "):
            continue
        parts = line.split()
        if len(parts) < 4:
            continue
        rel = parts[3][2:] if parts[3].startswith("b/") else parts[3]
        if rel.endswith(".py") and rel not in out:
            out.append(rel)
    return out
