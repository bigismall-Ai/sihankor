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

**批⑲丙：官方环境前置**：官方 `eval_script` 除测试命令外还有一段**环境前置**
（locale 生成＋`export LANG/LANGUAGE/LC_ALL`＋激活序）。卷面带
`[material].judge_env_prelude` 时，容器内命令整条＝`bash -lc "<前置> && <命令>"`
（前置自带激活序与 cd，**不再另拼**激活段）；卷面**没带** → 照现路
（**逐字节不变**）。

**批⑲己：判卷前恢复测试文件基座态**：官方 `eval_script` 在跑测试**前**会把
**测试文件**恢复基座态（`git checkout <base> -- <test files>`）——**工人补丁可能
改了测试文件**（真机实锤：某实例的工人补丁动了测试文件 → 判卷器打测试补丁时
`patch failed: <test file>:<行号>` → 整局判不了）。判卷容器 HEAD 即基座提交、
索引未动 → 工作区恢复即基座内容。故：打**测试补丁之前**，从测试补丁原文抽
`^diff --git a/(.+?) b/(.+?)$` 的目标路径，**逐个**
`docker exec <容器> git -C /testbed checkout -- <路径>`。**新增文件**（基座里
没有）checkout 会失败——**容忍**（新增文件与工人补丁不冲突，不因它中止整局）。
其余流程**逐字节不变**（工人补丁打不上仍是 fail 不冒充；测试补丁打不上仍
JudgeError）。

**批⑲庚：判卷解析剥 pytest 摘要行的异常尾巴**：官方 pytest `-rA` 摘要行的
FAILED／ERROR／XFAIL／SKIPPED 行**带异常尾巴**（真容）：

    FAILED xarray/tests/test_dataset.py::test_integrate[True] - TypeError: DataArray.__array_function__ not implemented

尾巴并进 nodeid → 与卷面节点名对不上 → 判卷报 `not_found`（节点明明 failed
却记 not_found；打回循环的证据——异常类型与消息——也被剥掉，工人只看到
not_found）。治法：模块级加 `_strip_exception_suffix(nodeid)`——**只在括号
深度 0 的第一个 ` - ` 处剥**（参数化 id 里可以有 ` - `，如 `test_bar[x - y]`，
深度 > 0 不许误剥）；两个 pytest 分支（状态词在前／在后）抽出 nodeid 后
**先剥尾巴再拆 module/name**。unittest／sympy 两分支与 `match_node` 匹配
逻辑**逐字节不变**。

**批⑳丁：判卷证据的「现场」（管道通了，证据还浅）**：官方命令路
（`_judge_docker_by_official_cmd`）的节点行以前只带**摘要行**
（`FAILED <nodeid> - 异常类型: 消息`）——那条尾巴是 pytest 自己截的，**真正的
traceback 块就在判卷输出里**（`output` 全文在场），却没被**按节点**提取；
`not_found` 行更是零现场（只有一句「没有结果行」）——工人拿到也不知道往哪查
（真机实锤：某实例第一局工人补丁引发**收集崩**（ImportError），崩溃尾巴就在
output 里，证据却只有一句「官方命令输出里没有这个节点的结果行」）。

治法（**形制通用，零题目知识**——按分隔线形制定位，不写任何仓库名）：
  * 节点 status=failed／error → 从 `output` 里提取**该节点**的失败块，写进该行
    的 `failure_excerpt`：pytest 形＝`_` 分隔线（`____ 节点名 ____`）之间的块；
    unittest 形＝`FAIL:`／`ERROR:` 开头的块；上限 4000 字符（**超出取尾部**
    ——现场在尾部：异常类型与消息都在尾上）；
  * 节点 not_found → `failure_excerpt`＝**判卷输出尾部**（最后 40 行——收集崩／
    环境崩的 ImportError 就在那里），summary 原句后缀「（输出尾部已附）」；
  * passed 节点 → `failure_excerpt` **照旧空串**（回归）。
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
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


def judge(question, work_dir: Path | None = None, *, python: str | None = None,
          timeout: int = DEFAULT_TIMEOUT, patch_text: str | None = None,
          patch_path: str | Path | None = None, session_id: str = "") -> dict:
    """按题目的判据判卷（gate 名决定判法；参数现读题目册）。

    分派＝**环境形 × 闸名**（环境形现读卷面 env.form）：

      * local-venv ＋ nodes_pass／command → 既有本地路径（逐字节不变）；
      * remote-docker ＋ nodes_pass → **容器路径**（真 SWE-bench 官方口径，
        见 `judge_docker_nodes`）：补丁与测试补丁打进容器内 /testbed 再逐节点跑；
      * remote-docker ＋ command → 既有命令路径（terminal-bench 先例，不动）。

    容器路径要补丁（工人的 diff）；`patch_text`／`patch_path` 给其一即可
    （都空＝「无补丁」臂——金标自验的对账用）。
    """
    judge_spec = _judge_field(question)
    gate = str(judge_spec.get("gate") or "")
    form = str(_question_env(question).get("form") or "")
    if form == "remote-docker" and gate == "nodes_pass":
        out = judge_docker_nodes(question, patch_text=patch_text,
                                 patch_path=patch_path, session_id=session_id)
        out["gate"] = gate
        return out
    work = Path(work_dir).resolve() if work_dir is not None else None
    if work is None:
        raise JudgeError("靶场不在：None")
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


# ══════════════════════════════════════════════════════════════════════
# 真 SWE-bench 判卷（remote-docker ＋ nodes_pass）——官方 harness 口径
# ══════════════════════════════════════════════════════════════════════
#
# 官方口径出处（上游 SWE-bench harness，本件**只抄口径，不抄题目知识**）：
#   * `swebench/harness/run_evaluation.py` —— 容器起停（`run -d … sleep infinity`
#     挂住）、补丁打进 `/testbed` 的 git 工作树（`git apply`）、逐节点 pytest、
#     判完拆容器（不留活容器）；
#   * `swebench/harness/constants.py`      —— FAIL_TO_PASS／PASS_TO_PASS
#     两清单（判卷契约）；
#   * `swebench/harness/test_spec/python.py` —— PASS_TO_PASS 只在 FAIL_TO_PASS
#     全过时才算数（官方：本实例过了才谈回归没坏）。
#
# 一局的判卷（顺序照官方）：
#   1. 起容器：`docker run -d --name <名> <image> sleep infinity`
#   2. 打补丁：**先工人的 diff、后测试补丁**（官方 harness 的顺序）——各走
#      `docker cp` 进容器，再 `git -C /testbed apply`；两次 apply **之间**先把
#      测试文件**恢复基座态**（`git -C /testbed checkout -- <路径>`，官方
#      eval_script 同款动作——工人补丁可能改了测试文件）
#   3. 跑节点：FAIL_TO_PASS 清单逐节点 pytest（容器内 /testbed，官方镜像里
#      配好的 python），逐节点收退出码与摘要
#   4. 判：F2P 全过＝pass（一败即 fail）；PASS_TO_PASS 抽验——有败则 fail
#      （如实记哪个节点败）
#   5. 拆容器：`docker rm --force`（判后不留活容器）
#
# docker CLI 全走 subprocess（不引 docker SDK 依赖）。

#: 官方 sweb.eval 镜像里仓库工作树的位置（官方 harness 的 repo 常量＝/testbed）。
DOCKER_REPO_DIR = "/testbed"

#: 官方镜像里 conda 环境 testbed 的 python（官方 harness 用它跑 pytest；
#: 路径不在（别的镜像）时退回 PATH 上的 python——不猜版本、不装东西）。
DOCKER_CONDA_PYTHON = "/opt/miniconda3/envs/testbed/bin/python"

#: 节点级超时（秒）——缺省 300s/节点；卷面 env.judge_node_timeout_s 可覆盖。
DEFAULT_NODE_TIMEOUT = 300

#: 判卷整体墙钟（秒）——整局判卷的墙钟上限（超时后余下节点不再跑）。
DEFAULT_DOCKER_WALL = 1800

#: 卷面 env 里覆盖节点超时的键名（缺省＝上面的缺省值；键不在即统一 300s）。
NODE_TIMEOUT_ENV_KEY = "judge_node_timeout_s"

#: 容器里两个补丁件的落点（官方 harness 把补丁喂给 git apply；这里先落地再打）。
_DOCKER_WORKER_PATCH = "/tmp/sih_worker.diff"
_DOCKER_TEST_PATCH = "/tmp/sih_test.patch"


def _question_env(question) -> dict:
    """题目的环境形段（env.form／env.image／env.host…）。"""
    env = getattr(question, "env", None)
    if env is None and isinstance(question, dict):
        env = question.get("env")
    return dict(env or {})


def _question_material(question) -> dict:
    """题目的材料段（[material]：金标补丁／测试补丁全文）。"""
    material = getattr(question, "material", None)
    if material is None and isinstance(question, dict):
        material = question.get("material")
    return dict(material or {})


def _question_id(question) -> str:
    qid = getattr(question, "id", None)
    if qid is None and isinstance(question, dict):
        qid = question.get("id")
    return str(qid or "")


def _slug(text: str) -> str:
    """slug（容器名只许 [a-zA-Z0-9_.-]）。"""
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", str(text or "")).strip("-") or "x"


def docker_container_name(question_id: str, session_id: str = "", tag: str = "") -> str:
    """容器名（**确定性**：题号＋会话 id；可重入——同名容器先拆后起）。

    同一局重跑得同一个名字（不含随机量）；名字确定＝崩了重跑不会堆一串
    野容器（拆旧起新）。
    """
    raw = f"sih-judge-{_slug(question_id)}-{_slug(session_id or 'nosession')}"
    if tag:
        raw = f"{raw}-{_slug(tag)}"
    return re.sub(r"[^a-zA-Z0-9_.-]", "-", raw)[:120].strip("-.") or "sih-judge"


def _docker(argv: list[str], *, timeout: int | None = None,
            stdin: str | None = None) -> dict:
    """跑一条 docker CLI 命令（subprocess；不引 docker SDK）。

    返回 {"returncode", "output", "timed_out", "argv"}——退出码非零就是读数，
    不抛（只有 docker 客户端都跑不起来才算环境坏 → JudgeError）。
    """
    cmd = ["docker", *argv]
    kwargs: dict = {"capture_output": True, "text": True}
    if timeout is not None:
        kwargs["timeout"] = timeout
    if stdin is None:
        kwargs["stdin"] = subprocess.DEVNULL
    else:
        kwargs["input"] = stdin
    try:
        proc = subprocess.run(cmd, **kwargs)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        return {"returncode": -1, "timed_out": True, "argv": cmd, "output": out}
    except OSError as exc:
        raise JudgeError(f"docker 跑不起来：{cmd[:2]}：{exc}") from exc
    return {"returncode": int(proc.returncode), "timed_out": False, "argv": cmd,
            "output": (proc.stdout or "") + (proc.stderr or "")}


def _failure_excerpt(output: str) -> str:
    """pytest 输出 → 断言失败段（**口径同引擎面** `sihruntime.devices._failure_excerpt`）。

    引擎面那份是权威口径（批 12 定的行数／字符双帽）——**优先复用**，不另起炉灶。
    """
    try:
        from sihruntime.devices import _failure_excerpt as engine_excerpt
    except Exception:                                   # noqa: BLE001——引擎面缺席即空段
        return ""
    return engine_excerpt(output or "")


def _container_pytest_cmd(node: str, repo_dir: str = DOCKER_REPO_DIR,
                          prelude: str = "") -> str:
    """容器内跑一个 pytest 节点的命令（官方 python 版本；官方 harness 口径）。

    官方 sweb.eval 镜像把 conda 环境装在 /opt/miniconda3/envs/testbed，
    官方 harness 用那个环境里的 python 跑 pytest；路径不在（别的镜像）就退回
    PATH 上的 python——不猜版本、不装东西、不激活 conda（激活会改 PATH 与环境，
    官方 pytest 调用不需要）。

    批⑲丙：卷面带**环境前置** → 整条＝`<前置> && <逐节点 pytest 命令>`
    （前置自带激活序与 cd）；卷面**没带** → **逐字节不变**。
    """
    cmd = (f'P={DOCKER_CONDA_PYTHON}; [ -x "$P" ] || P="$(command -v python)"; '
           f'cd {shlex.quote(repo_dir)} && "$P" -m pytest -q -p no:cacheprovider '
           f'{shlex.quote(node)}')
    pre = str(prelude or "").strip()
    if pre:
        return f"{pre} && {cmd}"
    return cmd


def _container_git_apply_cmd(remote_path: str, repo_dir: str = DOCKER_REPO_DIR) -> str:
    """容器内打补丁的命令（官方 harness 口径：`git apply` 打进工作树）。

    `--whitespace=nowarn`：git 认的动作是 apply／nowarn(nowise)／warn／error
    四档（"nowave" 不是 git 的动作名，照抄会直接 die）——与本仓本地判卷
    （`apply_patch`）同款。
    """
    return (f'cd {shlex.quote(repo_dir)} && '
            f'git apply --whitespace=nowarn {shlex.quote(remote_path)}')


def _docker_apply_patch(container: str, local_path: Path, remote_path: str,
                         *, repo_dir: str = DOCKER_REPO_DIR) -> dict:
    """把补丁件 cp 进容器并 git apply（官方 harness 口径：补丁打进 /testbed）。

    返回 {"applied": bool, "error": str}——打不上就是打不上（不吞、不糊）。
    """
    cp = _docker(["cp", str(local_path), f"{container}:{remote_path}"], timeout=300)
    if cp["returncode"] != 0:
        return {"applied": False, "error": (cp["output"] or "").strip()[-400:]}
    res = _docker(["exec", container, "bash", "-lc",
                   _container_git_apply_cmd(remote_path, repo_dir)], timeout=300)
    if res["returncode"] == 0:
        return {"applied": True, "error": ""}
    return {"applied": False, "error": (res["output"] or "").strip()[-400:]}


#: 测试补丁的头（`diff --git a/<路径> b/<路径>`）——**目标路径**（b 侧）就是
#: 官方 eval_script 里「要恢复基座态的测试文件」清单的形状来源。
_TEST_PATCH_HEAD_RE = re.compile(r"^diff --git a/(.+?) b/(.+?)$")


def test_patch_paths(test_patch: str) -> list[str]:
    """从测试补丁原文抽它动过的**目标路径**（`diff --git a/X b/X` 的 b 侧）。

    去重、保序。**只认补丁头的路径形状**——不认任何仓名／实例名／题目内容
    （零题目知识：这是判卷通用动作）。
    """
    out: list[str] = []
    for line in str(test_patch or "").splitlines():
        m = _TEST_PATCH_HEAD_RE.match(line)
        if not m:
            continue
        path = m.group(2).strip()
        if path and path not in out:
            out.append(path)
    return out


def _docker_reset_test_files(container: str, paths: list[str], *,
                              repo_dir: str = DOCKER_REPO_DIR) -> dict:
    """把测试文件**恢复基座态**（官方 harness 口径；打测试补丁之前调）。

    官方 `eval_script` 在跑测试前 `git checkout <base> -- <test files>`——
    **工人补丁可能改了测试文件**（真机实锤：工人补丁动了测试文件 → 判卷器打
    测试补丁时 `patch failed` → 整局判不了）。判卷容器 HEAD 即基座提交、索引
    未动（补丁只动工作树）→ `git checkout -- <路径>` 把**工作区**恢复成基座内容。

    **新增文件**（基座里没有）checkout 会失败（pathspec 不匹配）——**容忍**：
    新增文件与工人补丁不冲突，不因它中止整局（记下来，不当败）。

    返回 {"reset": [恢复成功的路径], "failed": [恢复失败的路径]}。
    """
    reset: list[str] = []
    failed: list[str] = []
    for path in paths:
        res = _docker(["exec", container, "git", "-C", repo_dir,
                       "checkout", "--", path], timeout=120)
        if res["returncode"] == 0:
            reset.append(path)
        else:
            failed.append(path)
    return {"reset": reset, "failed": failed}


def _docker_run_node(container: str, node: str, *, timeout: int,
                     prelude: str = "") -> dict:
    """容器内跑一个验收节点（pytest；逐节点退出码）。

    批⑲丙：卷面带**环境前置** → 命令整条＝`<前置> && <逐节点 pytest>`。
    """
    res = _docker(["exec", container, "bash", "-lc",
                   _container_pytest_cmd(node, prelude=prelude)], timeout=timeout)
    output = res["output"] or ""
    if res["timed_out"]:
        # 节点超时＝该节点没过（官方口径同款：跑不完＝没跑过）。
        return {"node": node, "returncode": -1, "status": "failed",
                "timed_out": True, "summary": [f"超时（>{timeout}s）"],
                "output": output, "failure_excerpt": ""}
    rc = int(res["returncode"])
    status = node_status(rc, output)
    if status == "error" and re.search(r"\bfailed\b", output, re.IGNORECASE):
        # pytest 的失败明细行是大写 "FAILED"（汇总行才是小写 "1 failed"）——
        # 输出被截断只剩明细行时也得认「真失败」，否则自验会把「题没做对」
        # 误当成「环境坏了」（口径同 local-venv 判卷：小写口径＋大写兜底）。
        status = "failed"
    tail = [ln.strip() for ln in output.splitlines() if ln.strip()][-6:]
    return {"node": node, "returncode": rc, "status": status, "timed_out": False,
            "summary": tail, "output": output,
            "failure_excerpt": _failure_excerpt(output) if status != "passed" else ""}


# ══════════════════════════════════════════════════════════════════════
# 官方跑测命令判卷（批⑰）——卷面带 judge_test_cmd 时按官方命令判
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-20 真机烟考逐局验实）：判卷一律裸 pytest →
#   * django 类仓库：`ImproperlyConfigured` **先天起不来**（django 三题结构性不可解）；
#   * sympy：官方命令是 `bin/test -C --verbose …`（**不走 pytest**）——裸 pytest
#     跑错道（内判 error、官方 resolved——模型补丁其实是对的）。
#
# 治法（**数据驱动，零题目知识**）：官方每个实例的 `eval_script` 自带精确跑测命令，
# 转换器把它抽出来落进卷面 `[material].judge_test_cmd`（见 `bench/swebench/convert.py`）。
# 判卷时：**整模块跑一次**官方命令 → 从输出**逐节点判**（三种输出格式各一个解析器：
# pytest `-rA` 形／unittest verbose 形／`bin/test --verbose` 形）。
#
# 卷面没这个键 → 照现路逐节点 pytest（**逐字节不变**）。

#: 官方 eval_script 的环境激活序（批⑰；照官方 eval_script 原文的先后）。
DOCKER_CONDA_ACTIVATE = "source /opt/miniconda3/bin/activate && conda activate testbed"

#: 卷面里「官方跑测命令」的键名（material／judge／env 三处都认，material 优先）。
JUDGE_TEST_CMD_KEY = "judge_test_cmd"

#: 卷面里「官方环境前置」的键名（批⑲丙；查找顺序同 `judge_test_cmd`）。
JUDGE_ENV_PRELUDE_KEY = "judge_env_prelude"

#: ANSI 颜色码（批⑲）——官方 sweb.eval 镜像里 pytest `-rA` 的输出**带色码**
#: （真容：`\x1b[32mPASSED\x1b[0m astropy/io/fits/tests/test_connect.py::`
#: `\x1b[1mtest_is_fits_gh_14305\x1b[0m`）。色码粘在状态词上 → 按**裸状态词**
#: 匹配的解析器一个都认不出 → F2P 全判 `not_found`（真机铁证：同一容器同一条
#: 命令，节点实际 PASSED，判卷器却报 not_found——批⑯前逐节点路只看退出码，
#: 所以从没现形）。引擎面同款口径见 `sihruntime/devices.py` 的 `_ANSI_RE`。
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

#: 官方输出里 pytest `-rA` 摘要行的状态词 → 本件口径。
_PYTEST_STATUS_MAP = {
    "PASSED": "passed",
    "FAILED": "failed",
    "ERROR": "error",
    "SKIPPED": "skipped",
    "XFAIL": "skipped",
    "XPASS": "passed",
}

#: 官方输出里 unittest verbose 行的状态词 → 本件口径（`test_x (...) ... ok`）。
_UNITTEST_STATUS_MAP = {
    "ok": "passed",
    "FAIL": "failed",
    "ERROR": "error",
    "skipped": "skipped",
    "expected failure": "skipped",
    "unexpected success": "passed",
}

#: unittest verbose 行：`名字 (模块.类.方法) ... 结果`。
_UNITTEST_LINE_RE = re.compile(
    r"^(?P<name>[^\s(]+)\s+\((?P<module>[^)]+)\)\s+\.\.\.\s+"
    r"(?P<status>ok|FAIL|ERROR|skipped.*|expected failure|unexpected success)\s*$")

#: 第三种官方输出形：`bin/test --verbose` 逐测试行（官方镜像容器**实跑真容**，
#: 2026-11-20 烟考 20e 验实）——形如
#:
#:     test_point E
#:     test_point3D ok
#:     test_x [FAIL]
#:
#: 行尾**可带耗时尾巴**：`test_point ok (0.05 seconds)`（尾巴随行剥掉再判态）。
#:
#: 这一形**无括号模块名、无前置状态词**——① pytest `-rA` 形（状态词在前）与
#: ② unittest verbose 形（`test_x (...) ... ok`）**两个解析器一个都不认** →
#: F2P 全判 `not_found`（真机铁证：节点在容器里实际 PASSED，判卷器却报
#: not_found；批⑯前逐节点路只看退出码，所以从没现形）。
#:
#: 行形**最窄**（裸用例名 ＋ 三态词 ＋ 可选耗时尾巴）→ 先判它**不会误吃**别人的行。
_SYMPY_TEST_LINE_RE = re.compile(r"^(?P<name>test_[A-Za-z0-9_]+)\s+(?P<status>ok|E|\[FAIL\])(?:\s+\(\d+[^)]*\))?$")

#: `bin/test` 形的状态词 → 本件口径（键＝状态词**小写**形：真容里 `E`／`[FAIL]`
#: 是大写，查表前统一小写）。
_SYMPY_STATUS_MAP = {
    "ok": "passed",
    "e": "error",
    "[fail]": "failed",
}


def official_test_cmd(question) -> str:
    """卷面给的**官方跑测命令**（没有则空串＝走现路逐节点 pytest）。

    查找顺序（固定、可查）：`[material].judge_test_cmd` → `[question.judge].judge_test_cmd`
    → `[question.env].judge_test_cmd` → `[question.env].test_cmd`。
    """
    for getter in (_question_material, _judge_field, _question_env):
        try:
            section = getter(question)
        except JudgeError:
            section = {}
        value = str((section or {}).get(JUDGE_TEST_CMD_KEY) or "").strip()
        if value:
            return value
    return str(_question_env(question).get("test_cmd") or "").strip()


def env_prelude(question) -> str:
    """卷面给的**官方环境前置**（没有则空串＝现路逐字节不变）。

    批⑲丙：卷面带前置 → 容器内命令整条改成 `bash -lc "<前置> && <命令>"`——
    **前置自带激活序与 cd**（官方环境自己的口径），不再另拼激活段。
    卷面**没带** → 照现路（激活序 → cd → 命令原文，**逐字节不变**）。

    查找顺序（固定、可查）：`[material].judge_env_prelude` →
    `[question.judge].judge_env_prelude` → `[question.env].judge_env_prelude`。
    """
    for getter in (_question_material, _judge_field, _question_env):
        try:
            section = getter(question)
        except JudgeError:
            section = {}
        value = str((section or {}).get(JUDGE_ENV_PRELUDE_KEY) or "").strip()
        if value:
            return value
    return ""


def _container_official_cmd(cmd: str, repo_dir: str = DOCKER_REPO_DIR,
                            prelude: str = "") -> str:
    """容器内跑官方命令的**整条命令**（前置 → 命令原文）。

    批⑲丙：卷面带**环境前置**时——整条＝`<前置> && <命令原文>`；前置自带
    激活序与 cd，**不再另拼**下面那套激活段（官方环境怎么激活就怎么激活）。
    卷面**没带**前置 → 照现路：`source … && conda activate testbed`
    → `cd /testbed` → 命令原文（**逐字节不变**）。
    """
    pre = str(prelude or "").strip()
    if pre:
        return f"{pre} && {cmd}"
    return f"{DOCKER_CONDA_ACTIVATE} && cd {shlex.quote(repo_dir)} && {cmd}"


def _norm_module(text: str) -> str:
    """模块/文件路径归一（`/`→`.`、去 `.py`、去尾点）——跨两种输出写法比对。"""
    out = str(text or "").strip().replace("/", ".")
    if out.endswith(".py"):
        out = out[:-3]
    return out.strip(".")


def _mod_compatible(a: str, b: str) -> bool:
    """两个模块/文件写法**兼容**（相等，或一方是另一方在点边界上的前缀）。"""
    na, nb = _norm_module(a), _norm_module(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    return nb.startswith(na + ".") or na.startswith(nb + ".")


def _split_node(node: str) -> tuple[str, str]:
    """节点名 → （模块/文件部分, 用例名部分）。

    三种写法都认：
      * pytest 形 `path/to/test_x.py::test_a` → （`path/to/test_x.py`, `test_a`）
      * unittest 括号形 `test_a (pkg.mod.TestA.test_a)` → （`pkg.mod.TestA`, `test_a`）
      * 点号形 `pkg.mod.TestA.test_a` → （`pkg.mod.TestA`, `test_a`）
    """
    text = str(node or "").strip()
    if "::" in text:
        head, _, tail = text.partition("::")
        return head, tail
    if "(" in text and text.endswith(")"):
        name, _, module = text.partition("(")
        return module.rstrip(")").strip(), name.strip()
    if "." in text:
        module, _, name = text.rpartition(".")
        return module, name
    return "", text


def _strip_exception_suffix(nodeid: str) -> str:
    """摘要行里的 nodeid → **剥掉 ` - 异常` 尾巴**（只认括号深度 0 的第一个 ` - `）。

    官方 pytest `-rA` 摘要行的 FAILED／ERROR／XFAIL／SKIPPED 行**带异常尾巴**
    （真容，判卷容器实跑 75s 抓获）：

        FAILED xarray/tests/test_dataset.py::test_integrate[True] - TypeError: DataArray.__array_function__ not implemented

    尾巴并进 nodeid → 与卷面节点名**对不上** → 判卷报 `not_found`：①报告失真
    （节点明明是 failed 却记 not_found）；②**打回循环的证据被剥**——工人只看到
    not_found，看不到 TypeError 类型与消息（XFAIL／SKIPPED 行同样带尾巴）。

    口径：**只在括号深度 0 的第一个 ` - ` 处剥**——参数化 id 里可以有 ` - `
    （如 `test_bar[x - y]`），深度 > 0 → 不许误剥；没有 `::` 或没有 ` - `
    → **原样返回**（不猜、不改）。
    """
    text = str(nodeid or "")
    if "::" not in text:
        return text
    depth = 0
    for index, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif depth == 0 and text.startswith(" - ", index):
            return text[:index].rstrip()
    return text


def parse_test_results(output: str) -> list[dict]:
    """官方命令的输出 → **逐节点结果表**（三种格式各一个解析器）。

    ① pytest `-rA` 形：`PASSED path/to/test_x.py::test_a`（状态词在前；
       状态词在后 `path::node PASSED` 也认）——**行尾可带异常尾巴**
       （`path::node - TypeError: …`）→ 抽出 nodeid 后先剥尾巴（批⑲庚）；
    ② unittest verbose 形：`test_a (pkg.mod.TestA.test_a) ... ok`；
    ③ `bin/test --verbose` 形：`test_a ok`／`test_a E`／`test_a [FAIL]`
       （行尾可带耗时尾巴 ` (0.05 seconds)`）——**裸用例名、无模块名**。

    返回的每条：`{kind, name, module, nodeid, status, line}`。
    """
    results: list[dict] = []
    for raw_line in str(output or "").splitlines():
        # 批⑲：先剥 ANSI 色码再解析（官方镜像的 `-rA` 输出带色——色码粘在状态词
        # 上会让「裸状态词匹配」全军覆没 → F2P 全判 not_found）。
        line = _ANSI_RE.sub("", raw_line).strip()
        if not line:
            continue
        # ② unittest verbose 形（**先判它**：`test_x (...) ... ERROR` 的尾巴
        #    也是 pytest 状态词——先判 unittest 才不会被 pytest 分支抢走）
        m = _UNITTEST_LINE_RE.match(line)
        if m:
            raw_status = m.group("status")
            status = _UNITTEST_STATUS_MAP.get(raw_status, "")
            if not status:
                status = _UNITTEST_STATUS_MAP.get(raw_status.split()[0].lower(), "")
            if status:
                results.append({"kind": "unittest", "name": m.group("name"),
                                "module": m.group("module"), "nodeid": "",
                                "status": status, "line": line})
                continue
        # ③ `bin/test --verbose` 形（**先判它**：行形最窄——`test_x ok`／`test_x E`／
        #    `test_x [FAIL]`；无括号模块名、无前置状态词，① ② 两个解析器都不认它，
        #    不先判它 → 这类行会被下面的分支整个漏掉 → F2P 全判 not_found。
        #    耗时尾巴 ` (0.05 seconds)` 由正则的可选组一并吃掉，判定的是**真状态**）
        m = _SYMPY_TEST_LINE_RE.match(line)
        if m:
            status = _SYMPY_STATUS_MAP.get(m.group("status").lower(), "")
            if status:
                results.append({"kind": "sympy", "name": m.group("name"),
                                "module": "", "nodeid": "",
                                "status": status, "line": line})
                continue
        # ① pytest -rA 形：状态词在前
        head = line.split(None, 1)
        if len(head) == 2 and head[0] in _PYTEST_STATUS_MAP:
            # 批⑲庚：摘要行**带异常尾巴**（`…::node - TypeError: …`）→ 先剥尾巴
            # 再拆 module/name（尾巴并进 nodeid 会与卷面节点名对不上 → not_found）。
            nodeid = _strip_exception_suffix(head[1].strip())
            module, _, name = nodeid.rpartition("::")
            results.append({"kind": "pytest", "name": name or nodeid,
                            "module": module, "nodeid": nodeid,
                            "status": _PYTEST_STATUS_MAP[head[0]], "line": line})
            continue
        # ①′ pytest 形（状态词在后）
        tail = line.rsplit(None, 1)
        if len(tail) == 2 and tail[1] in _PYTEST_STATUS_MAP:
            nodeid = _strip_exception_suffix(tail[0].strip())
            module, _, name = nodeid.rpartition("::")
            results.append({"kind": "pytest", "name": name or nodeid,
                            "module": module, "nodeid": nodeid,
                            "status": _PYTEST_STATUS_MAP[tail[1]], "line": line})
            continue
    return results


def match_node(node: str, results: list[dict]) -> dict | None:
    """在结果表里找这个节点的结果行（找不到＝None——**不猜**）。

    匹配口径：
      * pytest 形结果：nodeid **逐字相同**才算（pytest 的 nodeid 本身无歧义，
        不做「同名即算」的宽松匹配——同名不同文件不是同一个节点）；
      * unittest 形结果：用例名相同 ＋ 模块写法**兼容**（相等或点边界前缀）。
    """
    raw = str(node or "").strip()
    node_mod, node_name = _split_node(raw)
    best: dict | None = None
    best_score = 0
    for res in results:
        if res.get("kind") == "pytest":
            if raw and raw == res.get("nodeid"):
                score = 100
            elif (node_name and res.get("name") == node_name
                  and _norm_module(node_mod) == _norm_module(res.get("module"))):
                score = 90
            else:
                score = 0
        else:
            if not node_name or res.get("name") != node_name:
                score = 0
            elif not node_mod or not res.get("module"):
                score = 40
            elif _norm_module(node_mod) == _norm_module(res.get("module")):
                score = 80
            elif _mod_compatible(node_mod, res.get("module")):
                score = 70
            else:
                score = 0
        if score > best_score:
            best, best_score = res, score
    return best if best_score > 0 else None


# ══════════════════════════════════════════════════════════════════════
# 批⑳丁：按节点提取失败块（打回证据的「现场」）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-21 真机复跑第二轮实锤）：管道全通（bench 判回 → retry_evidence.json
# → 下一局 verify-result 段 inline 在场），但**证据内容浅**：
#   * 失败行只有 `-rA` **摘要行**（pytest 自己截的异常尾巴）——**真正的 traceback 块
#     就在判卷输出里**（`output` 全文在场），没被按节点提取；
#   * not_found 行**零现场**（只有一句「没有结果行」）——收集崩的 ImportError 就在
#     output 尾部，工人拿到不知道往哪查。
#
# 治法（**形制通用，零题目知识**——只认分隔线的形状，不认任何仓库名／实例名）：
#   * pytest 形：`_` 分隔线包住的块（`____ 节点名 ____`）；
#   * unittest 形：`FAIL:`／`ERROR:` 开头的块（`====` 分隔段里）。
# 块的结束＝下一个块头／下一个 `=` 分隔横幅／输出末尾。

#: 失败块的提取上限（字符）——超出取**尾部**（现场在尾部：异常类型与消息都在尾上）。
FAILURE_BLOCK_MAX_CHARS = 4000

#: not_found 节点带的**输出尾部**行数（行）——收集崩／环境崩的现场就在那里。
OUTPUT_TAIL_LINES = 40

#: pytest 形失败块头：`_` 分隔线包一个标签（`____ test_name ____`）。
_PYTEST_BLOCK_HEADER_RE = re.compile(r"^_{3,}\s*(?P<label>.+?)\s*_{3,}\s*$")

#: unittest 形失败块头：`FAIL: test_x (mod.Class.test_x)`／`ERROR: …`。
_UNITTEST_BLOCK_HEADER_RE = re.compile(r"^(?:FAIL|ERROR):\s+(?P<label>.+?)\s*$")

#: 段分隔横幅（pytest 的 `=== short test summary info ===`／unittest 的 `====`）。
_BANNER_RE = re.compile(r"^=+.*=+\s*$")


def _leaf_name(text: str) -> str:
    """一个名字（节点名／块头标签）→ **叶名**（最后那一段用例名）。

    认四种写法（都不猜）：
      * `path/to/test_x.py::test_a` → `test_a`；
      * `test_a (pkg.mod.Class.test_a)` → `test_a`；
      * `pkg.mod.Class.test_a` → `test_a`；
      * `TestClass.test_a` → `test_a`。
    """
    raw = str(text or "").strip()
    if not raw:
        return ""
    if "(" in raw and raw.endswith(")"):
        raw = raw.split("(", 1)[0].strip()
    if "::" in raw:
        raw = raw.rsplit("::", 1)[1].strip()
    elif "." in raw:
        raw = raw.rsplit(".", 1)[1].strip()
    return raw


def _node_candidates(node: str) -> list[str]:
    """节点名 → 定位失败块用的候选标签（叶名；再去掉参数化 id 的基名）。"""
    leaf = _leaf_name(node)
    out: list[str] = []
    if leaf:
        out.append(leaf)
        base = leaf.split("[", 1)[0].strip()
        if base and base != leaf:
            out.append(base)
    return out


def _header_matches_node(label: str, node: str) -> int:
    """块头标签 vs 节点名 → **匹配档位**（0＝不匹配；越大越准）。

    档位（先精确后宽松，宁可不准也不串门）：
      * 4＝标签与叶名**逐字**相同；
      * 3＝标签**以叶名开头**（unittest 形 `test_x (mod.Class.test_x)`）／
        无空白标签逐字等于候选（pytest 形 `____ test_x ____`）；
      * 2＝无空白标签等于**基名**（参数化 id 被剥掉的形态）／带空白标签里有 token
        就是叶名（pytest 形 `ERROR at setup of test_x`）；
      * 1＝类限定形 `TestClass.test_x` 的叶名对上／带空白标签的尾 token 是
        `.py` 路径且与节点的模块部分对上（pytest 收集崩那类）。
    """
    leaf = _leaf_name(node)
    if not leaf:
        return 0
    cands = _node_candidates(node)
    if label == leaf:
        return 4
    if label.startswith(leaf) and (len(label) == len(leaf)
                                  or not label[len(leaf)].isalnum()):
        return 3
    if not any(ch.isspace() for ch in label):
        if label in cands:
            return 3 if label == cands[0] else 2
        if "." in label and _leaf_name(label) in cands:
            return 1
        return 0
    # 带空白的标签：某个 token 就是叶名（pytest 的 `ERROR at setup of test_x`）。
    for token in label.split():
        bare = token.strip("(),:;")
        if bare in cands:
            return 2
    # 带空白的标签且尾 token 是 `.py` 路径 → 与节点的模块部分对上（收集崩）。
    token = label.split()[-1].strip("(),:;")
    if token.endswith(".py"):
        module = _norm_module(_split_node(node)[0])
        if module and _norm_module(token) == module:
            return 1
    return 0


def _failure_block(output: str, node: str) -> str:
    """判卷输出 → **这个节点**的失败块（traceback 现场；按分隔线形制提取）。

    定位规则（**形制通用，零题目知识**）：
      * pytest 形：`_` 分隔线包住的块（`____ 节点名 ____`）——标签与节点的叶名
        对上才认（**各取各块，不串门**）；
      * unittest 形：`FAIL:`／`ERROR:` 开头的块（标签＝`名 (限定名)`）。

    块的结束＝下一个块头／下一个 `=` 分隔横幅／输出末尾。上限
    `FAILURE_BLOCK_MAX_CHARS` 字符——**超出取尾部**（现场在尾部）。找不到块 → 空串
    （调用方退回摘要行，不硬凑）。
    """
    text = _ANSI_RE.sub("", str(output or ""))
    if not text.strip() or not _leaf_name(node):
        return ""
    lines = text.splitlines()
    headers: list[tuple[int, str]] = []
    for index, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            continue
        match = _PYTEST_BLOCK_HEADER_RE.match(line)
        if match:
            label = match.group("label").strip()
            # 纯下划线行 → 不是失败块头（那是装饰线）。
            if label and label.strip("_"):
                headers.append((index, label))
                continue
        match = _UNITTEST_BLOCK_HEADER_RE.match(line)
        if match:
            headers.append((index, match.group("label").strip()))
    if not headers:
        return ""
    best_rank = 0
    best_span: tuple[int, int] | None = None
    for pos, (index, label) in enumerate(headers):
        rank = _header_matches_node(label, node)
        if rank <= 0 or rank < best_rank:
            continue
        end = len(lines)
        for next_index, _next_label in headers[pos + 1:]:
            end = next_index
            break
        for probe in range(index + 1, end):
            if _BANNER_RE.match(lines[probe].strip()):
                end = probe
                break
        if rank > best_rank:
            best_rank = rank
            best_span = (index, end)
    if best_span is None:
        return ""
    block = "\n".join(lines[best_span[0]:best_span[1]]).strip()
    if len(block) > FAILURE_BLOCK_MAX_CHARS:
        block = block[-FAILURE_BLOCK_MAX_CHARS:]
    return block


def _output_tail(output: str, lines: int = OUTPUT_TAIL_LINES) -> str:
    """判卷输出的**尾部**（最后 N 行）——收集崩／环境崩的现场就在那里。

    色码**剥掉**（官方镜像的输出带 ANSI——那是显示控制码，不是现场内容）。
    """
    text = _ANSI_RE.sub("", str(output or ""))
    rows = [row for row in text.splitlines() if row.strip()]
    if not rows:
        return ""
    return "\n".join(rows[-lines:])


def _official_node_row(node: str, results: list[dict], output: str = "") -> dict:
    """一个节点在官方命令输出里的判定（**找不到＝not_found**，不猜）。

    批⑳丁：证据带上**现场**——
      * failed／error → `failure_excerpt`＝**该节点的失败块**（从 `output` 按分隔线
        形制提取；找不到块就退回摘要行，不硬凑）；
      * not_found → `failure_excerpt`＝**输出尾部**（收集崩／环境崩的现场就在
        那里），summary 原句后缀「（输出尾部已附）」；
      * passed → `failure_excerpt` **照旧空串**。
    """
    hit = match_node(node, results)
    if hit is None:
        tail = _output_tail(output)
        summary = ["官方命令输出里没有这个节点的结果行"]
        if tail:
            summary = ["官方命令输出里没有这个节点的结果行（输出尾部已附）"]
        return {"node": node, "returncode": 1, "status": "not_found",
                "timed_out": False, "summary": summary,
                "output": tail, "failure_excerpt": tail}
    status = str(hit.get("status") or "error")
    line = str(hit.get("line") or "")
    excerpt = ""
    if status in ("failed", "error"):
        excerpt = _failure_block(output, node)
    if not excerpt:
        excerpt = "" if status == "passed" else line
    return {"node": node, "returncode": 0 if status == "passed" else 1,
            "status": status, "timed_out": False, "summary": [line],
            "output": line,
            "failure_excerpt": excerpt}


def _judge_docker_by_official_cmd(container: str, cmd: str, nodes: list[str],
                                  p2p_nodes: list[str], *, timeout: int,
                                  prelude: str = "") -> dict:
    """按**卷面官方命令**判卷（整模块跑一次 → 逐节点判）。

    返回的形状与逐节点路径**同款**（nodes／pass_to_pass／p2p_failed／passed／
    failed／errored／total／verdict／reason），上层无感知。

    口径：
      * F2P：节点在输出里找不到 → `not_found` → **判 fail**（不猜）；
      * P2P：输出里**有**且没过 → fail 且点名；输出里**没有** → 记 `not_found`
        但**不算败**（官方命令通常只覆盖 F2P 那个模块，回归节点没被跑到＝
        没跑，不等于坏——单列在 `p2p_not_found` 里如实记账）。

    批⑲丙：卷面带**环境前置** → 整条命令＝`<前置> && <命令原文>`（前置自带
    激活序与 cd）；卷面**没带** → 照现路（**逐字节不变**）。

    批⑳丁：节点行带**现场**——failed／error 节点的 `failure_excerpt`＝从 `output`
    按分隔线形制提取的**该节点失败块**；not_found 节点的 `failure_excerpt`＝**输出
    尾部**（收集崩的 ImportError 就在那里）。
    """
    full = _container_official_cmd(cmd, prelude=prelude)
    res = _docker(["exec", container, "bash", "-lc", full], timeout=timeout)
    output = res["output"] or ""
    results = parse_test_results(output)

    rows = [_official_node_row(node, results, output) for node in nodes]
    p2p_rows = [_official_node_row(node, results, output) for node in p2p_nodes]
    p2p_failed = [r["node"] for r in p2p_rows
                   if r["status"] not in ("passed", "not_found")]
    p2p_not_found = [r["node"] for r in p2p_rows if r["status"] == "not_found"]

    f2p_failed = [r for r in rows if r["status"] != "passed"]
    out = {
        "verdict": "fail", "form": "remote-docker", "container": container,
        "judge_mode": "official-cmd", "official_cmd": cmd,
        "official_cmd_full": full, "env_prelude": str(prelude or ""),
        "command_returncode": int(res["returncode"]),
        "command_timed_out": bool(res.get("timed_out")),
        "nodes": rows, "pass_to_pass": p2p_rows,
        "p2p_failed": p2p_failed, "p2p_not_found": p2p_not_found,
        "passed": sum(1 for r in rows if r["status"] == "passed"),
        "failed": sum(1 for r in rows if r["status"] == "failed"),
        "errored": sum(1 for r in rows if r["status"] == "error"),
        "not_found": sum(1 for r in rows if r["status"] == "not_found"),
        "total": len(rows), "output": output, "reason": "",
    }
    if f2p_failed:
        out["verdict"] = "fail"
        out["reason"] = "验收节点没过：" + "；".join(
            f"{r['node']}={r['status']}" for r in f2p_failed)[:500]
    elif p2p_failed:
        out["verdict"] = "fail"
        out["reason"] = "回归节点没过：" + "；".join(p2p_failed)[:500]
    else:
        out["verdict"] = "pass"
        out["reason"] = "验收节点全过"
    if out.get("command_timed_out"):
        out["verdict"] = "fail"
        out["reason"] = f"官方命令超时：{out['reason']}"[:500]
    if p2p_not_found and out["verdict"] == "pass":
        out["reason"] += f"（回归面未覆盖：{len(p2p_not_found)} 个回归节点不在官方命令输出里）"
    return out


def _env_node_timeout(env: dict) -> int:
    """节点级超时（秒）：卷面 env.judge_node_timeout_s 覆盖，缺省 300s。

    卷面闭集里没这个键时——统一 300s（不猜、不私加闭集外的字面量到册子）。
    """
    raw = env.get(NODE_TIMEOUT_ENV_KEY)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_NODE_TIMEOUT
    return value if value > 0 else DEFAULT_NODE_TIMEOUT


def judge_docker_nodes(question, *, patch_text: str | None = None,
                       patch_path: str | Path | None = None,
                       session_id: str = "", node_timeout: int | None = None,
                       wall_timeout: int | None = None) -> dict:
    """容器内判卷（真 SWE-bench 官方口径；remote-docker ＋ nodes_pass）。

    流程（顺序＝官方 harness）：
      起容器 → 打工人补丁 → **恢复测试文件基座态** → 打测试补丁 → 逐节点跑 F2P
      → F2P 全过才抽验 P2P → 拆容器。判：F2P 全过且 P2P 抽验无败＝pass（一败即 fail）。

    批⑲己：打测试补丁**前**把测试文件恢复基座态（工人补丁可能改了测试文件 →
    不恢复就打不上测试补丁 → 整局判不了；官方 eval_script 同款动作）。

    **批⑰：卷面带 `judge_test_cmd` 时**——判卷执行改成**官方命令**（整模块跑一次
    ＋ 从输出逐节点判；见 `_judge_docker_by_official_cmd`）；卷面**没带**该键 →
    照现路逐节点 pytest（**逐字节不变**）。
    """
    spec = _judge_field(question)
    gate = str(spec.get("gate") or "")
    if gate != "nodes_pass":
        raise JudgeError(f"容器判卷只认 nodes_pass 闸（现给 {gate!r}）")
    env = _question_env(question)
    image = str(env.get("image") or "")
    host = str(env.get("host") or "")
    if not image:
        raise JudgeError("容器判卷缺镜像（卷面 env.image 空）")
    nodes = [str(n) for n in (spec.get("fail_to_pass") or [])]
    if not nodes:
        raise JudgeError("判据 nodes_pass 缺 fail_to_pass 节点清单")
    p2p_nodes = [str(n) for n in (spec.get("pass_to_pass") or [])]
    material = _question_material(question)
    test_patch = str(material.get("test_patch") or "")
    if not test_patch.strip():
        raise JudgeError("容器判卷缺测试补丁（卷面 material.test_patch 空）")
    node_to = int(node_timeout) if node_timeout else _env_node_timeout(env)
    wall = int(wall_timeout) if wall_timeout else DEFAULT_DOCKER_WALL
    container = docker_container_name(_question_id(question), session_id)
    # 整体墙钟从**进判卷**起算（起容器／打补丁也算判卷的一部分）。
    deadline = time.monotonic() + wall
    # 批⑰：卷面给的官方跑测命令（有＝走官方命令判；没有＝逐节点 pytest 现路）。
    official_cmd = official_test_cmd(question)
    # 批⑲丙：卷面给的官方**环境前置**（有＝命令整条改成「前置 && 命令」；
    # 没有＝照现路，**逐字节不变**）。
    prelude = env_prelude(question)

    out: dict = {
        "verdict": "fail", "gate": gate, "form": "remote-docker", "image": image,
        "host": host, "container": container, "work_dir": DOCKER_REPO_DIR,
        "nodes": [], "pass_to_pass": [], "p2p_failed": [],
        "passed": 0, "failed": 0, "errored": 0, "total": 0,
        "patch_applied": False, "patch_error": "", "test_patch_applied": False,
        "test_files_reset": [], "test_files_reset_failed": [],
        "node_timeout": node_to, "wall_timeout": wall, "reason": "",
        "env_prelude": prelude,
    }

    with tempfile.TemporaryDirectory(prefix="sih-judge-docker-") as td:
        tmp = Path(td)
        worker_file: Path | None = None
        if patch_path:
            worker_file = Path(patch_path)
            if not worker_file.is_file():
                raise JudgeError(f"补丁件不在场：{worker_file}")
        elif patch_text and patch_text.strip():
            worker_file = tmp / "worker.diff"
            worker_file.write_text(patch_text, encoding="utf-8")
        test_file = tmp / "test.patch"
        test_file.write_text(test_patch, encoding="utf-8")

        # 可重入：同名容器先拆（上一局崩了留下的活容器不挡道，也不堆野容器）。
        _docker(["rm", "--force", container], timeout=120)
        created = _docker(["run", "-d", "--name", container, image,
                           "sleep", "infinity"], timeout=300)
        if created["returncode"] != 0:
            raise JudgeError(f"容器起不来（{image}）："
                             f"{(created['output'] or '').strip()[-400:]}")
        try:
            if worker_file is not None:
                applied = _docker_apply_patch(container, worker_file,
                                              _DOCKER_WORKER_PATCH)
                out["patch_applied"] = applied["applied"]
                out["patch_error"] = applied["error"]
                if not applied["applied"]:
                    # 补丁打不上＝没交卷（与本地判卷同款口径：fail，不冒充环境坏）。
                    out["reason"] = f"补丁打不上：{applied['error']}"
                    return out
            else:
                out["reason"] = "无补丁（对账臂：只打测试补丁）"

            # 批⑲己：打**测试补丁之前**先把测试文件**恢复基座态**（官方 harness
            # 口径）——工人补丁可能改了测试文件，不恢复就打不上测试补丁
            # （真机实锤：工人补丁动了测试文件 → `patch failed` → 整局判不了）。
            # 判卷容器 HEAD 即基座提交、索引未动 → 工作区恢复即基座内容。
            # 新增文件（基座没有）checkout 失败——**容忍**（不因它中止整局）。
            reset = _docker_reset_test_files(container,
                                              test_patch_paths(test_patch))
            out["test_files_reset"] = reset["reset"]
            out["test_files_reset_failed"] = reset["failed"]

            test_applied = _docker_apply_patch(container, test_file,
                                               _DOCKER_TEST_PATCH)
            out["test_patch_applied"] = test_applied["applied"]
            if not test_applied["applied"]:
                # 测试补丁打不上＝环境/卷面坏了——判不了（不冒充 pass 也不冒充 fail）。
                raise JudgeError(f"测试补丁打不上（环境问题）：{test_applied['error']}")

            if official_cmd:
                # 批⑰：卷面带官方跑测命令 → **整模块跑一次**官方命令，再逐节点判
                # （激活序 ＋ cd /testbed ＋ 命令原文；输出逐节点解析）。
                left = deadline - time.monotonic()
                if left <= 0:
                    out["verdict"] = "fail"
                    out["reason"] = "整体墙钟耗尽（未跑官方命令）"
                    out["judge_mode"] = "official-cmd"
                    out["official_cmd"] = official_cmd
                    return out
                cmd_out = _judge_docker_by_official_cmd(
                    container, official_cmd, nodes, p2p_nodes,
                    timeout=int(max(1, left)), prelude=prelude)
                out.update({k: v for k, v in cmd_out.items()
                            if k not in ("form", "container")})
                return out

            rows: list[dict] = []
            for node in nodes:
                left = deadline - time.monotonic()
                if left <= 0:
                    rows.append({"node": node, "returncode": -1, "status": "error",
                                 "timed_out": True,
                                 "summary": ["整体墙钟耗尽（未跑）"], "output": "",
                                 "failure_excerpt": ""})
                    continue
                rows.append(_docker_run_node(container, node,
                                             timeout=int(min(node_to, max(1, left))),
                                             prelude=prelude))
            out["nodes"] = rows

            p2p_rows: list[dict] = []
            if rows and all(int(r["returncode"]) == 0 for r in rows):
                # 官方口径：F2P 全过才谈回归没坏（PASS_TO_PASS）。
                for node in p2p_nodes:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        p2p_rows.append({"node": node, "returncode": -1,
                                         "status": "error", "timed_out": True,
                                         "summary": ["整体墙钟耗尽（未跑）"],
                                         "output": "", "failure_excerpt": ""})
                        continue
                    p2p_rows.append(_docker_run_node(
                        container, node, timeout=int(min(node_to, max(1, left))),
                        prelude=prelude))
            out["pass_to_pass"] = p2p_rows
            out["p2p_failed"] = [r["node"] for r in p2p_rows
                                 if int(r["returncode"]) != 0]

            f2p_failed = [r["node"] for r in rows if int(r["returncode"]) != 0]
            out["passed"] = sum(1 for r in rows if int(r["returncode"]) == 0)
            out["failed"] = sum(1 for r in rows if r["status"] == "failed")
            out["errored"] = sum(1 for r in rows if r["status"] == "error")
            out["total"] = len(rows)
            if f2p_failed:
                out["verdict"] = "fail"
                out["reason"] = "验收节点没过：" + "；".join(
                    f"{r['node']}={r['status']}" for r in rows
                    if int(r["returncode"]) != 0)[:500]
            elif out["p2p_failed"]:
                out["verdict"] = "fail"
                out["reason"] = "回归节点没过：" + "；".join(out["p2p_failed"])[:500]
            else:
                out["verdict"] = "pass"
                out["reason"] = "验收节点全过"
            return out
        finally:
            # 判完拆容器（不留活容器）——异常路径也拆。
            _docker(["rm", "--force", container], timeout=120)


def judge_docker_selfcheck(question, *, session_id: str = "",
                            node_timeout: int | None = None,
                            wall_timeout: int | None = None) -> dict:
    """金标双向自验（容器形）：金标→应 pass；无补丁→应 fail。

    两臂各起各的容器（名字带 arm 标记——确定性、可重入）。离线可跑（考题用
    stub 注入 docker 结果）；真镜像验证交考场机跑（依赖真 sweb.eval 镜像）。
    """
    material = _question_material(question)
    gold = str(material.get("gold_patch") or "")
    if not gold.strip():
        raise JudgeError("题目没带金标补丁（卷面 material.gold_patch 空）")
    gold_out = judge_docker_nodes(question, patch_text=gold,
                                  session_id=f"{session_id}-gold" if session_id else "gold",
                                  node_timeout=node_timeout,
                                  wall_timeout=wall_timeout)
    nopatch_out = judge_docker_nodes(question, patch_text="",
                                     session_id=f"{session_id}-nopatch" if session_id
                                     else "nopatch",
                                     node_timeout=node_timeout,
                                     wall_timeout=wall_timeout)
    gold_pass = gold_out.get("verdict") == "pass"
    nopatch_fail = nopatch_out.get("verdict") == "fail"
    return {"id": _question_id(question),
            "verdict": "pass" if (gold_pass and nopatch_fail) else "fail",
            "gold_pass": gold_pass, "nopatch_fail": nopatch_fail,
            "gold": gold_out, "nopatch": nopatch_out}
