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
#      `docker cp` 进容器，再 `git -C /testbed apply`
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


def _container_pytest_cmd(node: str, repo_dir: str = DOCKER_REPO_DIR) -> str:
    """容器内跑一个 pytest 节点的命令（官方 python 版本；官方 harness 口径）。

    官方 sweb.eval 镜像把 conda 环境装在 /opt/miniconda3/envs/testbed，
    官方 harness 用那个环境里的 python 跑 pytest；路径不在（别的镜像）就退回
    PATH 上的 python——不猜版本、不装东西、不激活 conda（激活会改 PATH 与环境，
    官方 pytest 调用不需要）。
    """
    return (f'P={DOCKER_CONDA_PYTHON}; [ -x "$P" ] || P="$(command -v python)"; '
            f'cd {shlex.quote(repo_dir)} && "$P" -m pytest -q -p no:cacheprovider '
            f'{shlex.quote(node)}')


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


def _docker_run_node(container: str, node: str, *, timeout: int) -> dict:
    """容器内跑一个验收节点（pytest；逐节点退出码）。"""
    res = _docker(["exec", container, "bash", "-lc",
                   _container_pytest_cmd(node)], timeout=timeout)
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
      起容器 → 打工人补丁 → 打测试补丁 → 逐节点跑 F2P → F2P 全过才抽验 P2P
      → 拆容器。判：F2P 全过且 P2P 抽验无败＝pass（一败即 fail）。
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

    out: dict = {
        "verdict": "fail", "gate": gate, "form": "remote-docker", "image": image,
        "host": host, "container": container, "work_dir": DOCKER_REPO_DIR,
        "nodes": [], "pass_to_pass": [], "p2p_failed": [],
        "passed": 0, "failed": 0, "errored": 0, "total": 0,
        "patch_applied": False, "patch_error": "", "test_patch_applied": False,
        "node_timeout": node_to, "wall_timeout": wall, "reason": "",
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

            test_applied = _docker_apply_patch(container, test_file,
                                               _DOCKER_TEST_PATCH)
            out["test_patch_applied"] = test_applied["applied"]
            if not test_applied["applied"]:
                # 测试补丁打不上＝环境/卷面坏了——判不了（不冒充 pass 也不冒充 fail）。
                raise JudgeError(f"测试补丁打不上（环境问题）：{test_applied['error']}")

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
                                             timeout=int(min(node_to, max(1, left)))))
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
                        container, node, timeout=int(min(node_to, max(1, left)))))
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
