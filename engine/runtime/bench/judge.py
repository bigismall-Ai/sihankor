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

**批㉛：机器故障探针（docker 层的失败不算模型头上）**

**出处（用户 2026-11-25 原话）**：「这都是机器故障，加一个探针检测就好了啊。」
（监工回报批㉗返工时列的两条没覆盖场景：B「docker 执行本身没起来，仍被当成真判
——返工前后都这样」、C「容器中途死、节点被杀，落在「找不到」——机器故障还算在
模型头上」。）

判卷器拿到 `_docker()` 的返回值后**没看退出码**，直接去解析输出——于是 docker
这一层自己的失败被当成「断言没过」（输出里有 "failed" 字样）或者「找不到」。
治法＝**探针**（**只做识别与分类**：不加重试、不自动重启容器、不换镜像）：

  * **判据来源优先级：先看结构（退出码／超时标志），后看文本**（守护进程错误
    形制）——退出码比输出里的字样可靠：字样会被测试内容污染，退出码不会；
  * 退出码的取值、守护进程形制、人话说明**住数据件**
    （`failure-class.toml` 的 `[machine]` 节）——**码里零字面量**；
  * **不许误伤**：容器里的**测试进程**自己 exit 1（pytest 的「有失败」）＝题没做对，
    **不是**机器故障——只有 **docker 这一层**的失败码才算；
  * 分类名闭集里追加 `machine`（**追加在末尾**，前四类的名字／顺序／标签不动）；
    它 `counts_as_failed`＝**假**——机器故障**不计入「验收节点没过」**（理由同
    环境类：「判卷没发生」不是「题没做对」）；
  * 本地路没有 docker——**探针不适用，行为逐字节不变**。
"""
from __future__ import annotations

import hashlib
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

import desk_wake as _wake

#: 判卷供应链身份（P0-6）：tag → digest 解析＋钉住账漂移闸的执法件（同包，
#: 判据住 core/law/judge-supply-chain.toml）。docker 调用缝把自己的 `_docker`
#: 递过去——身份与判卷用同一 daemon、考题替身照常拦得住。
from . import supplychain as supplychainmod

#: 判卷容器网络政策（用户裁定 2026-12-04：容器走现有代理通道＋国内 pypi 镜像；
#: 判据住 bench/judge-network.toml）。判卷容器创建点经它注入 proxy/pip env——
#: 只动容器 argv，判卷语义零接触。
from . import netpolicy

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
    outputs: list[str] = []
    for node in nodes:
        argv = [interp, "-m", "pytest", "-q", "-p", "no:cacheprovider", node]
        result = _run(argv, work, timeout)
        outputs.append(str(result.get("output") or ""))
        rows.append({"node": node, "returncode": result["returncode"],
                     "status": node_status(result["returncode"], result["output"]),
                     "timed_out": result["timed_out"], "summary": result["summary"]})
    # 批㉝④：**被跳过的节点不得计「过」**——跳过＝这一题那个节点压根没被验，
    # 不算「过」（原来 rc==0 就计过 → 判定是「过」、理由却写「没过」）。
    # 整体判定按**剩余节点**如实算：剩下的全过且至少剩一个 → 过；一个都没剩
    # （全跳过）→ 判不过（fail-closed，不假装验过了）。
    skipped = [r for r in rows if str(r.get("status")) == "skipped"]
    ran = [r for r in rows if str(r.get("status")) != "skipped"]
    passed = bool(ran) and all(r["returncode"] == 0 for r in ran)
    out = {"verdict": "pass" if passed else "fail", "nodes": rows,
           "passed": sum(1 for r in rows if str(r.get("status")) == "passed"),
           "failed": sum(1 for r in rows if r["status"] == "failed"),
           "errored": sum(1 for r in rows if r["status"] == "error"),
           "skipped": len(skipped),
           "total": len(rows),
           # 批㊷ G6：本地逐节点路**没有**整体墙钟——这里的超时是**命令级**
           # 墙钟耗尽（`timeout` 参数）；事实照样标键（整题层看得见「判卷超时」
           # → 按机器故障类出分类行），**既有分类口径一个字不动**。
           WALL_CLOCK_TIMEOUT_KEY: any(bool(r.get("timed_out")) for r in rows)}
    # 批㉗：失败分类（结构优先——本地路的 error＝模块导不进来那类，不算跑到）。
    spec = load_failure_class_spec()
    classes = classify_judge_failure(rows, "\n".join(outputs), spec,
                                     ran_statuses=("passed", "failed", "skipped"))
    for row in rows:
        row["failure_class"] = classes["nodes"].get(
            str(row.get("node") or ""), spec["catch_all"])
    out["failure_class"] = classes["class"]
    # 批㉗补：理由带分类标签（本地路原来**没有** reason 字段——跑批面自己拼的
    # 「节点没过：…」不带分类，机器没法分桶；带标签后与另三条路同形）。
    # 批㉝④：**判定与理由必须一致**——跳过的节点单列（不计过），不写进「没过」。
    bad = [r for r in ran if str(r.get("status")) != "passed"]
    if not ran:
        body = "验收节点全被跳过（没有节点真正跑起来）"
    elif bad:
        body = ("验收节点没过：" + "；".join(
            f"{r['node']}={r['status']}" for r in bad)[:500])
    else:
        body = "验收节点全过"
    if skipped:
        body += f"（另 {len(skipped)} 个节点被跳过，不计过）"[:500]
    out["reason"] = _class_reason(spec, classes["class"], classes["detail"], body)
    return out


def judge_commands(work_dir: Path, cmds: list[str], *,
                   timeout: int = DEFAULT_TIMEOUT,
                   python: str | None = None) -> dict:
    """按验收命令判卷（shell；逐条退出码）。"""
    work = Path(work_dir).resolve()
    interp = python or sys.executable
    rows = []
    outputs: list[str] = []
    for cmd in cmds:
        real = str(cmd).replace("{python}", interp)
        result = _run(["/bin/sh", "-c", real], work, timeout, python=interp)
        outputs.append(str(result.get("output") or ""))
        rows.append({"cmd": real, "returncode": result["returncode"],
                     "status": "passed" if result["returncode"] == 0 else "failed",
                     "timed_out": result["timed_out"], "summary": result["summary"]})
    passed = bool(rows) and all(r["returncode"] == 0 for r in rows)
    out = {"verdict": "pass" if passed else "fail", "commands": rows,
           "passed": sum(1 for r in rows if r["returncode"] == 0),
           "total": len(rows),
           # 批㊷ G6：同本地逐节点路——命令级墙钟耗尽的事实标键（**键永远
           # 在场**）；既有分类口径不动。
           WALL_CLOCK_TIMEOUT_KEY: any(bool(r.get("timed_out")) for r in rows)}
    # 批㉗：失败分类（命令形没有节点——按输出形制判；全过＝真判）。
    spec = load_failure_class_spec()
    classes = classify_judge_failure([], "\n".join(outputs), spec)
    if passed:
        classes["class"] = spec["ran"]
    out["failure_class"] = classes["class"]
    # 批㉗补：理由带分类标签（命令形原来也没有 reason 字段——同本地逐节点路）。
    bad = [c for c in rows if int(c.get("returncode") or 0) != 0]
    body = ("验收命令没过：" + "；".join(
        f"{c['cmd']}（退出码 {c['returncode']}）" for c in bad)[:500]) if bad \
        else "验收命令全过"
    out["reason"] = _class_reason(spec, classes["class"], classes["detail"], body)
    return out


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
#: **批㉕**：这是**官方路径**（探测不到时的缺省）；镜像里只有 /opt/conda 时
#: 由 `probe_container_conda` 探出 `/opt/conda/envs/testbed/bin/python`。
DOCKER_CONDA_PYTHON = "/opt/miniconda3/envs/testbed/bin/python"

#: 节点级超时（秒）——缺省 300s/节点；卷面 env.judge_node_timeout_s 可覆盖。
DEFAULT_NODE_TIMEOUT = 300

#: 判卷整体墙钟（秒）——整局判卷的墙钟上限（超时后余下节点不再跑）。
DEFAULT_DOCKER_WALL = 1800

#: 卷面 env 里覆盖节点超时的键名（缺省＝上面的缺省值；键不在即统一 300s）。
NODE_TIMEOUT_ENV_KEY = "judge_node_timeout_s"

#: **判卷整体墙钟耗尽**的标记键（批㊷ 探活第一期·G6）——判卷结果里**键永远
#: 在场**；值为真＝这一局的判卷**整体墙钟**耗尽了（判卷没发生完——那不是「题
#: 没做对」，是机器这头的事）。runner 侧整题层现读这个键出分类行。
WALL_CLOCK_TIMEOUT_KEY = "wall_clock_timed_out"

#: **节点匹配方向**（卷面 `[question.judge].match` 声明；缺省 `exact`）。
#:
#: * `exact`（**缺省**）＝逐字相同才算命中——**现状逐字节不变**；
#: * `prefix`＝逐字不中时**前缀回退**：卷面 id 当作真实测试节点的**前缀**，
#:   **唯一命中（唯一函数组）才判**；跨 ≥2 个函数组＝**歧义**（not_found ＋
#:   歧义标记，**不新增闭集值**，不许猜）；同函数的参数化实例组＝**组判定**
#:   （全过才过，fail-closed）。
#:
#: **只有显式声明 `prefix` 的卷面才启用前缀路**——不做全局行为变化。
MATCH_MODE_KEY = "match"
MATCH_MODE_EXACT = "exact"
MATCH_MODE_PREFIX = "prefix"
MATCH_MODES = (MATCH_MODE_EXACT, MATCH_MODE_PREFIX)


def wall_clock_timed_out(result: dict) -> bool:
    """判卷结果里「整体墙钟耗尽」这一事实（**纯函数**——缺键＝没耗尽）。

    判卷侧各出口按 `WALL_CLOCK_TIMEOUT_KEY` 标键；runner 侧与探活器用这个纯
    函数读数（**键永远在场**，读法只有一处）。
    """
    return bool((result or {}).get(WALL_CLOCK_TIMEOUT_KEY))


#: 容器里两个补丁件的落点（官方 harness 把补丁喂给 git apply；这里先落地再打）。
_DOCKER_WORKER_PATCH = "/tmp/sih_worker.diff"
_DOCKER_TEST_PATCH = "/tmp/sih_test.patch"

#: 结构化前置事实名：工人补丁在判卷容器里打不上（预演／应用）——覆盖类别现读册子
#: `[coverage].structural` 的同名条目（patch_error；不算分子）。判卷器把它写进
#: `coverage_structural`，跑批面按册子映射成覆盖类，不落残差类 not_found。
STRUCTURAL_PATCH_APPLY_ERROR = "patch_apply_error"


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
                          prelude: str = "", conda: dict | None = None) -> str:
    """容器内跑一个 pytest 节点的命令（官方 python 版本；官方 harness 口径）。

    官方 sweb.eval 镜像把 conda 环境装在 /opt/miniconda3/envs/testbed，
    官方 harness 用那个环境里的 python 跑 pytest；路径不在（别的镜像）就退回
    PATH 上的 python——不猜版本、不装东西、不激活 conda（激活会改 PATH 与环境，
    官方 pytest 调用不需要）。

    批⑲丙：卷面带**环境前置** → 整条＝`<前置> && <逐节点 pytest 命令>`
    （前置自带激活序与 cd）；卷面**没带** → **逐字节不变**。

    **批㉕**：python 路径**探测**（`conda` 布局里有就用它，没有＝官方路径
    常量）——镜像里只有 /opt/conda 时探出 `/opt/conda/envs/testbed/bin/python`；
    探到的仍是官方路径 ⇒ 本命令与改前**逐字节相同**（Verified 回归）。
    「再不在退 PATH」那一级退路是**既有**的 `[ -x "$P" ] ||` 逻辑（不重复造）。
    """
    python = str((conda or {}).get("python") or DOCKER_CONDA_PYTHON)
    cmd = (f'P={python}; [ -x "$P" ] || P="$(command -v python)"; '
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


def _container_git_apply_check_cmd(remote_path: str, repo_dir: str = DOCKER_REPO_DIR) -> str:
    """容器内**预演**补丁的命令（`git apply --check`：只验打不打得上，不动工作树）。

    与 `_container_git_apply_cmd` 同一基底、同一补丁件、同一 `--whitespace` 档——
    预演读数即应用读数（起测前拦下打不上的补丁，不把它记成残差类）。
    """
    return (f'cd {shlex.quote(repo_dir)} && '
            f'git apply --check --whitespace=nowarn {shlex.quote(remote_path)}')


def _docker_apply_patch(container: str, local_path: Path, remote_path: str,
                         *, repo_dir: str = DOCKER_REPO_DIR, precheck: bool=False) -> dict:
    """把补丁件 cp 进容器并 git apply（官方 harness 口径：补丁打进 /testbed）。

    返回 {"applied": bool, "error": str}——打不上就是打不上（不吞、不糊）。
    **批㉛**：另带机器故障读数（`machine_fault`／`machine_reason`）——容器死了／
    docker 没起来时，「补丁打不上」的真因是机器故障，不是「没交卷」。
    **bench-feedback-fix**：`precheck`＝应用前先 `git apply --check` 预演（同一容器、
    同一基底、同一补丁件）——预演打不上就不应用，返回带 `precheck_failed`（非机器
    故障）；另回传 `sha256`＝**实际 cp 进容器的补丁件字节**指纹（判卷器读入对账）。
    """
    cp = _docker(["cp", str(local_path), f"{container}:{remote_path}"], timeout=300)
    if cp["returncode"] != 0:
        fault, detail = machine_fault(cp)
        return {"applied": False, "error": (cp["output"] or "").strip()[-400:],
                "machine_fault": fault, "machine_reason": detail, "sha256": _file_sha256(local_path)}
    if precheck:
        pre = _docker(["exec", container, "bash", "-lc",
                       _container_git_apply_check_cmd(remote_path, repo_dir)], timeout=300)
        if pre["returncode"] != 0:
            fault, detail = machine_fault(pre)
            return {"applied": False, "error": (pre["output"] or "").strip()[-400:],
                    "machine_fault": fault, "machine_reason": detail,
                    "precheck_failed": not fault, "sha256": _file_sha256(local_path)}
    res = _docker(["exec", container, "bash", "-lc",
                   _container_git_apply_cmd(remote_path, repo_dir)], timeout=300)
    if res["returncode"] == 0:
        return {"applied": True, "error": "", "machine_fault": False,
                "machine_reason": "", "sha256": _file_sha256(local_path)}
    fault, detail = machine_fault(res)
    return {"applied": False, "error": (res["output"] or "").strip()[-400:],
            "machine_fault": fault, "machine_reason": detail,
            "sha256": _file_sha256(local_path)}


def _file_sha256(path: Path) -> str:
    """补丁件字节的 sha256（读不到＝空串——指纹缺席如实留空，不猜）。"""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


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
    **批㉛**：另带机器故障读数（`machine_fault`／`machine_reason`）——容器中途
    死了的时候，恢复基座态会**每条都失败**（那不是「新增文件」那类容忍）。
    """
    reset: list[str] = []
    failed: list[str] = []
    fault = False
    detail = ""
    for path in paths:
        res = _docker(["exec", container, "git", "-C", repo_dir,
                       "checkout", "--", path], timeout=120)
        if res["returncode"] == 0:
            reset.append(path)
        else:
            failed.append(path)
            hit, why = machine_fault(res)
            if hit and not fault:
                fault, detail = True, why
    return {"reset": reset, "failed": failed,
            "machine_fault": fault, "machine_reason": detail}


def _docker_run_node(container: str, node: str, *, timeout: int,
                     prelude: str = "", conda: dict | None = None,
                     prior_results: bool = False) -> dict:
    """容器内跑一个验收节点（pytest；逐节点退出码）。

    批⑲丙：卷面带**环境前置** → 命令整条＝`<前置> && <逐节点 pytest>`。

    **批㉕**：没给 `conda` 布局时**现探一次**（探不到＝官方路径）。

    **批㉛返工**：`prior_results`＝**这一局此前已经有节点出了结果**——判据②
    （半路死）的信号，与官方命令路**同一套探针**（`machine_fault`）。
    """
    layout = conda if conda is not None else probe_container_conda(container)
    res = _docker(["exec", container, "bash", "-lc",
                   _container_pytest_cmd(node, prelude=prelude,
                                         conda=layout)], timeout=timeout)
    output = res["output"] or ""
    # 批㉛：机器故障探针（**先看结构**：退出码／超时标志；后看总结行；再后看文本）
    # ——docker 这一层自己没执行成（daemon 错误／容器不在／被 kill）＝机器故障，
    # 不是「题没做对」。**节点行的 status／returncode 一律不动**（本单只加分类，
    # 不改判定的值）——机器故障由 `machine_fault` 标记单独承载。
    #
    # 批㉝⑥：**本次 exec 输出里已识别的节点结果行算数**——单次 exec 无总结行
    # ＋退出码非 0＋输出内有已识别的节点结果行 → 半路死 → machine（与官方路
    # 跨 exec 的半路死同一个故障形状，口径一致归并；判据①「认得出总结行→永不
    # machine」优先级照旧）。
    in_exec_results = bool(node_result_rows(output))
    fault, machine_detail = machine_fault(
        res, prior_results=bool(prior_results) or in_exec_results)
    if res["timed_out"]:
        # 节点超时＝该节点没过（官方口径同款：跑不完＝没跑过）。
        row = {"node": node, "returncode": -1, "status": "failed",
               "timed_out": True, "summary": [f"超时（>{timeout}s）"],
               "output": output, "failure_excerpt": ""}
        if fault:
            row["machine_fault"] = True
            row["machine_reason"] = machine_detail
        return row
    rc = int(res["returncode"])
    status = node_status(rc, output)
    if status == "error" and re.search(r"\bfailed\b", output, re.IGNORECASE):
        # pytest 的失败明细行是大写 "FAILED"（汇总行才是小写 "1 failed"）——
        # 输出被截断只剩明细行时也得认「真失败」，否则自验会把「题没做对」
        # 误当成「环境坏了」（口径同 local-venv 判卷：小写口径＋大写兜底）。
        status = "failed"
    tail = [ln.strip() for ln in output.splitlines() if ln.strip()][-6:]
    row = {"node": node, "returncode": rc, "status": status, "timed_out": False,
           "summary": tail, "output": output,
           "failure_excerpt": _failure_excerpt(output) if status != "passed" else ""}
    if fault:
        row["machine_fault"] = True
        row["machine_reason"] = machine_detail
    return row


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

# ══════════════════════════════════════════════════════════════════════
# conda 路径探测（批㉕）——官方路径优先，不在则退 /opt/conda
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-25 SWE-rebench 八仓端到端实锤）：判卷命令 **0 秒即死**，
# 输出 `bash: /opt/miniconda3/bin/activate: No such file or directory`
# ——该镜像里**只有 `/opt/conda`**，没有 `/opt/miniconda3`。sqlfluff／xarray
# 镜像能跑是因为它们的 `/opt/miniconda3` 是指向 `/opt/conda` 的**软链接**
# ——「所有镜像都有 /opt/miniconda3」是**错误假设**（swebench-verified 的
# 500 题目前都带 `/opt/miniconda3`，所以那批没踩到；但这是通用问题）。
#
# 治法＝**探测**（不猜、不装、不改卷面）：容器起好后问一次「conda 装在哪」，
# 按「官方路径优先、不在则退 `/opt/conda`」解析出两条路径：
#   * 激活序：`source <根>/bin/activate && conda activate testbed`
#   * python：`<根>/envs/testbed/bin/python`（不在 → 退 PATH 上的 python，
#     这一级退路是**既有**逻辑，见 `_container_pytest_cmd` 的 `[ -x "$P" ]`）。
#
# **探测不到 → 退回官方路径**（激活序与 python 都用上面的官方常量）——
# 那时生成的命令与改前**逐字节相同**（swebench-verified 500 题行为不变）。

#: conda 安装根目录候选（**官方路径优先**，其次 /opt/conda）。
CONDA_ROOT_CANDIDATES = ("/opt/miniconda3", "/opt/conda")

#: 探测命令的标记词（命令里带它 → 测试面一眼认得出「这条 exec 是探测」，
#: 也让探测输出与容器里别的输出**不串**）。
CONDA_PROBE_MARK = "sih-conda-probe"


def conda_probe_cmd(roots: tuple[str, ...] = CONDA_ROOT_CANDIDATES) -> str:
    """容器内的「探测 ＋ 兼容软链」命令（一条；测试面可换根跑**真 shell**验语义）。

    两件事，**顺序不能反**：

    ① **探测**（只读）：官方路径优先、其次 /opt/conda，各打一行标记：
        `sih-conda-probe ROOT=<根>` ／ `sih-conda-probe PY=<python 路径>`；
        探不到就**什么都不打印**（调用方据此退回官方路径）。
    ② **兼容软链**（写一次）：官方路径不在、`/opt/conda` 在 → 铺一条
        `ln -sfn /opt/conda /opt/miniconda3`。

    **为什么要有 ②**：卷面里的 `source /opt/miniconda3/bin/activate` 是**官方
    harness 原文**（本单**不改卷面**），而 astropy 那张镜像**只有** `/opt/conda`
    ——卷面前置照原文跑就是 `bash: /opt/miniconda3/bin/activate: No such file
    or directory`。官方镜像自己就是这个形状（sqlfluff／xarray 镜像的
    `/opt/miniconda3` 指向 `/opt/conda`）——本条就是把那个形状**补出来**，
    让卷面原文一字不改也能跑。铺不上（非 root／/opt 只读）→ `|| true` 略过，
    **不影响**后面按探测结果生成的命令（那是另一条退路）。

    **先探后铺**：探测读到的必须是「真实安装位置」（`/opt/conda`），不是刚
    铺出来的软链——否则探出来的根永远是官方路径，探测就没意义了。
    """
    first = roots[0]
    second = roots[1]
    loop = " ".join(roots)
    return (
        "for r in " + loop + "; do "
        'if [ -e "$r/bin/activate" ]; then '
        'printf "sih-conda-probe ROOT=%s\\n" "$r"; break; fi; done; '
        "for r in " + loop + "; do "
        'if [ -x "$r/envs/testbed/bin/python" ]; then '
        'printf "sih-conda-probe PY=%s\\n" "$r/envs/testbed/bin/python"; break; fi; '
        "done; "
        f'if [ ! -e {first} ] && [ -d {second} ]; then '
        f"ln -sfn {second} {first} 2>/dev/null || true; fi; true"
    )


#: 容器内探测命令（生产用：真镜像的根就是上面的候选）。
CONDA_PROBE_CMD = conda_probe_cmd()

#: 探测的墙钟（秒）——探测是**辅助动作**，不许拖垮判卷（超时即退回官方路径）。
CONDA_PROBE_TIMEOUT = 60

#: 容器名 → 探测到的布局（**只缓存探测成功的**；失败的当场退回官方路径、
#: 不缓存——免得一次偶发失败把整局钉死在旧路径上）。
_CONDA_LAYOUT_CACHE: dict[str, dict] = {}


def default_conda_layout() -> dict:
    """缺省布局＝**官方路径**（探测不到时的退路）。

    退路上的激活序与 python 路径都是上面的官方常量 ⇒ 生成的命令与改前
    **逐字节相同**（swebench-verified 500 题行为不变——这是本批的硬约束）。
    """
    return {"root": "", "activate": DOCKER_CONDA_ACTIVATE,
            "python": DOCKER_CONDA_PYTHON, "probed": False}


def parse_conda_layout(output: str) -> dict:
    """探测输出 → 布局（解析不出来 → 缺省布局＝官方路径）。

    只认本件自己那两行标记（`ROOT=`／`PY=`）——容器里别的输出**不认**
    （不猜、不从任意文本里刨路径）。
    """
    root = ""
    python = ""
    for line in str(output or "").splitlines():
        text = line.strip()
        if text.startswith(CONDA_PROBE_MARK + " ROOT="):
            root = text.split("ROOT=", 1)[1].strip()
        elif text.startswith(CONDA_PROBE_MARK + " PY="):
            python = text.split("PY=", 1)[1].strip()
    if not root and not python:
        return default_conda_layout()
    activate = DOCKER_CONDA_ACTIVATE
    if root:
        activate = f"source {root}/bin/activate && conda activate testbed"
    if not python and root:
        python = f"{root}/envs/testbed/bin/python"
    return {"root": root, "activate": activate,
            "python": python or DOCKER_CONDA_PYTHON, "probed": True}


def probe_container_conda(container: str, *,
                           timeout: int = CONDA_PROBE_TIMEOUT) -> dict:
    """探测容器里 conda 装在哪（官方路径优先，其次 /opt/conda）。

    返回布局 {"root", "activate", "python", "probed"}：
      * 探到 → 激活序与 python 路径按探到的根重写；
      * 探不到（容器没起／docker 跑不起来／输出不像）→ **退回官方路径**
        （与改前逐字节同一条命令）。

    **顺带铺兼容软链**（见 `conda_probe_cmd` ②）：官方路径不在时铺
    `/opt/miniconda3 → /opt/conda`——卷面里的官方原文（不改卷面）照样能跑。

    **不抛**：探测失败不是判卷失败——它只是「没探到」，退路照走。
    """
    name = str(container or "")
    if name:
        cached = _CONDA_LAYOUT_CACHE.get(name)
        if cached is not None:
            return dict(cached)
    try:
        res = _docker(["exec", name, "bash", "-lc", CONDA_PROBE_CMD],
                      timeout=timeout)
    except Exception:                                   # noqa: BLE001——探不到即退路
        return default_conda_layout()
    if int(res.get("returncode") or 0) != 0:
        return default_conda_layout()
    layout = parse_conda_layout(res.get("output") or "")
    if not layout.get("probed"):
        return default_conda_layout()
    if name:
        _CONDA_LAYOUT_CACHE[name] = dict(layout)
    return layout


def clear_conda_layout_cache() -> None:
    """清掉探测缓存（换容器／换镜像后要现探时用；测试面也用它隔断）。"""
    _CONDA_LAYOUT_CACHE.clear()


def forget_conda_layout(container: str) -> None:
    """忘掉某容器的探测结果（**容器被重建／收编后必须忘掉**）。

    容器名是**确定性**的（题号＋会话 id），同名容器会被拆了重起——新容器里
    没有那条兼容软链，缓存还留着＝拿着旧布局去喊新容器（软链没铺、路径也
    没探）。所以容器一重建就忘掉，下一次现探现铺。
    """
    _CONDA_LAYOUT_CACHE.pop(str(container or ""), None)


# ══════════════════════════════════════════════════════════════════════
# 判卷失败分类（批㉗）——「判卷没发生」与「题没做对」分开记账
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-25 SWE-rebench 首考实锤）：判卷器把「环境起不来／装包超时／
# 收集崩」与「测试跑了没过」记成**同一类 not_found**——SR 首考 126 份判卷里
# 99 份因 `EnvironmentNameNotFound` 测试一条没跑，全被当普通败局记进分母；
# 首考 0/131 那批分数里没有一道读数是「模型没做对」。
#
# 治法＝**分类**（**不加重试、不换离线写法、不改卷面**——只做如实分类）：
# 判卷结果带一个分类字段 `failure_class`；分类名闭集与**形制判据**住数据件
# （`failure-class.toml`；**代码零字面量**——改判据＝改本件，不走改码）；
# 成绩行的 `reason` 带分类词；**环境类与收集类不得计为「验收节点没过」**
# （那两类是「判卷没发生」，不是「题没做对」）。
#
# 口径（**结构优先**——这是「不误判」的根）：先看**节点跑到了没有**
# （passed／failed／error 都算跑到了 → 真判）；一个都没跑到才按**输出形制**
# 判（环境名不在／conda 路径不在／装包失败／网络超时 → 环境类；ImportError／
# conftest 崩 → 收集类；都不是 → 找不到）。收集崩尾巴里的 ImportError 与
# 「节点真跑了、断言里 import 失败」不混（后者是真判）。

#: 失败分类册（数据件；分类名闭集与形制判据都住它）。
FAILURE_CLASS_FILE = _wake.path("bench_config") / "failure-class.toml"   # B-047：政策件按键 bench_config 取

#: 分类册缓存（进程内；换册子用 clear_failure_class_cache() 隔断）。
_FAILURE_CLASS_CACHE: dict[str, dict] = {}


def _parse_failure_class_spec(doc: dict, target: Path) -> dict:
    """验分类册的口径（**逐项对表**：闭集、标签、算法、判据全须现读）。"""
    classes = doc.get("classes")
    if not isinstance(classes, dict):
        raise JudgeError(f"失败分类册缺 [classes] 段：{target}")
    names = classes.get("names")
    if not isinstance(names, list) or not names:
        raise JudgeError(f"失败分类册 [classes].names 缺或不是非空数组"
                         f"（分类闭集须现读）：{target}")
    names = [str(n) for n in names]
    labels = classes.get("labels")
    if not isinstance(labels, dict) or {str(k) for k in labels} != set(names):
        raise JudgeError(f"失败分类册 [classes].labels 与 names 对不上"
                         f"（每个分类名都要有人话标签）：{target}")
    counts = classes.get("counts_as_failed")
    if not isinstance(counts, dict) or {str(k) for k in counts} != set(names):
        raise JudgeError(f"失败分类册 [classes].counts_as_failed 与 names 对不上"
                         f"（每个分类名都要说清算不算验收节点没过）：{target}")
    ran = str(classes.get("ran") or "")
    if ran not in names:
        raise JudgeError(f"失败分类册 [classes].ran={ran!r} 越闭集 {names}：{target}")
    catch_all = str(classes.get("catch_all") or "")
    if catch_all not in names:
        raise JudgeError(f"失败分类册 [classes].catch_all={catch_all!r} 越闭集 "
                         f"{names}：{target}")
    patterns = doc.get("pattern")
    if not isinstance(patterns, list) or not patterns:
        raise JudgeError(f"失败分类册 [pattern] 缺或空（形制判据须现读）：{target}")
    parsed: list[dict] = []
    for entry in patterns:
        if not isinstance(entry, dict):
            raise JudgeError(f"失败分类册 [pattern] 有条目不是表：{target}")
        klass = str(entry.get("class") or "")
        match = str(entry.get("match") or "")
        note = str(entry.get("note") or "")
        if klass not in names:
            raise JudgeError(f"失败分类册 [pattern] 有条目分类 {klass!r} 越闭集 "
                             f"{names}：{target}")
        if not match:
            raise JudgeError(f"失败分类册 [pattern] 有条目没写 match"
                             f"（形制判据不许空）：{target}")
        try:
            regex = re.compile(match, re.IGNORECASE)
        except re.error as exc:
            raise JudgeError(f"失败分类册 [pattern] 有条目的 match 不是合法正则："
                             f"{match!r}：{exc}") from exc
        parsed.append({"class": klass, "match": match, "note": note, "regex": regex})
    # 批㉛：机器故障节（**可选**——册子没带这一节＝这台册子没有机器故障判据；
    # 带了但写坏了＝拒载，不拿兜底闭集冒充）。
    machine = _parse_machine_spec(doc.get("machine"), names, target)
    # 批㉝：安静模式节（①）／前置步节（②）／收集归因节（③）——同样**可选**：
    # 册子没带＝这台册子没有这一类判据（照旧走原口径，不猜）。
    quiet = _parse_quiet_spec(doc.get("quiet"), target)
    preflight = _parse_preflight_spec(doc.get("preflight"), names, target)
    collect = _parse_collect_spec(doc.get("collect"), names, target)
    # 批㉞：覆盖率节（可选）——册子没带＝这台册子没有覆盖率闸（照旧出分）；
    # 带了但写坏了 ⇒ 拒载（fail-closed）。
    coverage = _parse_coverage_spec(doc.get("coverage"), names, target)
    return {"path": str(target), "names": names,
            "labels": {str(k): str(v) for k, v in labels.items()},
            "counts_as_failed": {str(k): bool(v) for k, v in counts.items()},
            "ran": ran, "catch_all": catch_all, "patterns": parsed,
            "machine": machine, "quiet": quiet, "preflight": preflight,
            "collect": collect, "coverage": coverage}


def _parse_coverage_spec(coverage, names: list[str], target: Path) -> dict:
    """验并解析覆盖率节（`[coverage]`）——**判据现读，码里零字面量**。

    本节**可选**：册子没带它 → 空表（这台册子没有覆盖率闸，照旧出分，不猜、
    不默认阈值）；带了但写坏了（阈值缺失／闭集对不上／越集）→ **拒载**。
    """
    if coverage is None:
        return {}
    if not isinstance(coverage, dict):
        raise JudgeError(f"失败分类册 [coverage] 段不是表：{target}")
    ratio = coverage.get("min_ratio")
    if not isinstance(ratio, (int, float)) or isinstance(ratio, bool):
        raise JudgeError(f"失败分类册 [coverage].min_ratio 缺或不是数"
                         f"（覆盖率阈值须现读）：{target}")
    cov_names = coverage.get("names")
    if not isinstance(cov_names, list) or not cov_names:
        raise JudgeError(f"失败分类册 [coverage].names 缺或不是非空数组"
                         f"（覆盖类别闭集须现读）：{target}")
    cov_names = [str(n) for n in cov_names]
    labels = coverage.get("labels")
    if not isinstance(labels, dict) or {str(k) for k in labels} != set(cov_names):
        raise JudgeError(f"失败分类册 [coverage].labels 与 names 对不上"
                         f"（每个覆盖类别都要有人话标签）：{target}")
    counts = coverage.get("counts_as_judged")
    if not isinstance(counts, dict) or {str(k) for k in counts} != set(cov_names):
        raise JudgeError(f"失败分类册 [coverage].counts_as_judged 与 names 对不上"
                         f"（每个覆盖类别都要说清算不算分子）：{target}")
    fmap = coverage.get("from_failure_class")
    if not isinstance(fmap, dict) or not fmap:
        raise JudgeError(f"失败分类册 [coverage].from_failure_class 缺"
                         f"（失败分类→覆盖类别须现读）：{target}")
    for key, value in fmap.items():
        if str(key) not in names:
            raise JudgeError(f"失败分类册 [coverage].from_failure_class 的键 {key!r} "
                             f"越失败分类闭集 {names}：{target}")
        if str(value) not in cov_names:
            raise JudgeError(f"失败分类册 [coverage].from_failure_class 的值 {value!r} "
                             f"越覆盖类别闭集 {cov_names}：{target}")
    struct = coverage.get("structural")
    if not isinstance(struct, dict) or not struct:
        raise JudgeError(f"失败分类册 [coverage].structural 缺"
                         f"（结构化前置事实→覆盖类别须现读）：{target}")
    for value in struct.values():
        if str(value) not in cov_names:
            raise JudgeError(f"失败分类册 [coverage].structural 的值 {value!r} "
                             f"越覆盖类别闭集 {cov_names}：{target}")
    default_class = str(coverage.get("default_class") or "")
    if default_class not in cov_names:
        raise JudgeError(f"失败分类册 [coverage].default_class={default_class!r} "
                         f"越覆盖类别闭集 {cov_names}：{target}")
    # 2026-12 裁定批：**失败分类判定出的**覆盖类别的分子资格表（可选——册子没带
    # ＝空表：分子资格全按 counts_as_judged 走，既有口径照旧）。键＝失败分类名
    # （须 ∈ 失败分类闭集），值＝布尔；带了但写坏了 ⇒ 拒载（fail-closed）。
    raw_fcounts = coverage.get("failure_counts_as_judged")
    fcounts: dict[str, bool] = {}
    if raw_fcounts is not None:
        if not isinstance(raw_fcounts, dict):
            raise JudgeError(f"失败分类册 [coverage].failure_counts_as_judged "
                             f"不是表：{target}")
        for key, value in raw_fcounts.items():
            if str(key) not in names:
                raise JudgeError(f"失败分类册 [coverage].failure_counts_as_judged "
                                 f"的键 {key!r} 越失败分类闭集 {names}：{target}")
            if not isinstance(value, bool):
                raise JudgeError(f"失败分类册 [coverage].failure_counts_as_judged "
                                 f"的键 {key!r} 的值不是布尔：{target}")
            fcounts[str(key)] = bool(value)
    return {"min_ratio": float(ratio), "names": cov_names,
            "labels": {str(k): str(v) for k, v in labels.items()},
            "counts_as_judged": {str(k): bool(v) for k, v in counts.items()},
            "from_failure_class": {str(k): str(v) for k, v in fmap.items()},
            "structural": {str(k): str(v) for k, v in struct.items()},
            "default_class": default_class,
            "failure_counts_as_judged": fcounts}


def _parse_quiet_spec(quiet, target: Path) -> dict:
    """验并解析安静模式节（`[quiet]`）——**判据现读，码里零字面量**。

    本节**可选**：册子没带它 → 空表（这台册子没有安静模式判据，官方命令路照旧
    走「找不到」）。带了但写坏了（形制不是合法正则／缺 summary）→ **拒载**。
    """
    if quiet is None:
        return {}
    if not isinstance(quiet, dict):
        raise JudgeError(f"失败分类册 [quiet] 段不是表：{target}")
    raw_forms = quiet.get("forms")
    if not isinstance(raw_forms, list) or not raw_forms:
        raise JudgeError(f"失败分类册 [quiet].forms 缺或空（安静模式形制表须现读）："
                         f"{target}")
    forms: list[dict] = []
    for item in raw_forms:
        if not isinstance(item, dict):
            raise JudgeError(f"失败分类册 [quiet].forms 有条目不是表：{target}")
        name = str(item.get("name") or "")
        summary = str(item.get("summary") or "")
        if not summary:
            raise JudgeError(f"失败分类册 [quiet].forms（{name!r}）缺 summary：{target}")
        try:
            summary_re = re.compile(summary, re.IGNORECASE | re.MULTILINE)
        except re.error as exc:
            raise JudgeError(f"失败分类册 [quiet].forms（{name!r}）的 summary 不是"
                             f"合法正则：{exc}") from exc
        forms.append({
            "name": name,
            "summary": summary_re,
            "failed": _compile_form_list(item.get("failed"),
                                         f"[quiet].forms.{name}.failed", target),
            "passed": _compile_form_list(item.get("passed"),
                                         f"[quiet].forms.{name}.passed", target),
            "verdict": _compile_form_list(item.get("verdict"),
                                          f"[quiet].forms.{name}.verdict", target),
        })
    return {"forms": forms,
            "note_all_pass": str(quiet.get("note_all_pass") or ""),
            "note_failed": str(quiet.get("note_failed") or "")}


def _parse_preflight_spec(preflight, names: list[str], target: Path) -> dict:
    """验并解析前置步节（`[preflight]`）——起容器／打测试补丁失败时的分类标签。

    本节**可选**：册子没带它 → 空表（照旧抛异常，不假装有标签）。
    带了但写坏了（分类名越闭集）→ **拒载**。
    """
    if preflight is None:
        return {}
    if not isinstance(preflight, dict):
        raise JudgeError(f"失败分类册 [preflight] 段不是表：{target}")
    out: dict[str, dict] = {}
    for key, value in preflight.items():
        if not isinstance(value, dict):
            raise JudgeError(f"失败分类册 [preflight].{key} 不是表：{target}")
        klass = str(value.get("class") or "")
        if klass not in names:
            raise JudgeError(f"失败分类册 [preflight].{key}.class={klass!r} 越闭集 "
                             f"{names}：{target}")
        out[str(key)] = {"class": klass, "note": str(value.get("note") or "")}
    return out


def _parse_collect_spec(collect, names: list[str], target: Path) -> dict:
    """验并解析收集归因节（`[collect]` ＋ `[collect.attribution]`）。

    本节**可选**：册子没带它 → 空表（收集崩照旧归收集类，不改判）。
    """
    if collect is None:
        return {}
    if not isinstance(collect, dict):
        raise JudgeError(f"失败分类册 [collect] 段不是表：{target}")
    base = str(collect.get("class") or "")
    if base not in names:
        raise JudgeError(f"失败分类册 [collect].class={base!r} 越闭集 {names}：{target}")
    attribution = collect.get("attribution")
    if attribution is None:
        return {"class": base}
    if not isinstance(attribution, dict):
        raise JudgeError(f"失败分类册 [collect.attribution] 不是表：{target}")
    klass = str(attribution.get("class") or "")
    if klass not in names:
        raise JudgeError(f"失败分类册 [collect.attribution].class={klass!r} 越闭集 "
                         f"{names}：{target}")
    return {"class": base,
            "attribution": {
                "class": klass,
                "note": str(attribution.get("note") or ""),
                "missing_forms": _compile_form_list(
                    attribution.get("missing_forms"),
                    "[collect.attribution].missing_forms", target),
                "path_forms": _compile_form_list(
                    attribution.get("path_forms"),
                    "[collect.attribution].path_forms", target),
            }}


def _parse_machine_spec(machine, names: list[str], target: Path) -> dict:
    """验并解析机器故障节（`[machine]`）——**判据现读，码里零字面量**。

    本节**可选**：册子没带它 → 返回空表（这台册子没有机器故障判据，探针不生效）。
    带了但写坏了（类名越闭集／退出码不是整数数组／形制不是合法正则）→ **拒载**
    （fail-closed——不默认、不猜）。
    """
    if machine is None:
        return {}
    if not isinstance(machine, dict):
        raise JudgeError(f"失败分类册 [machine] 段不是表：{target}")
    klass = str(machine.get("class") or "")
    if klass not in names:
        raise JudgeError(f"失败分类册 [machine].class={klass!r} 越闭集 {names}："
                         f"{target}")
    codes: dict[str, list[int]] = {}
    for key in ("docker_client_codes", "killed_codes"):
        value = machine.get(key)
        if not isinstance(value, list) or not value:
            raise JudgeError(f"失败分类册 [machine].{key} 缺或不是非空数组："
                             f"{target}")
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int):
                raise JudgeError(f"失败分类册 [machine].{key} 有条目不是整数："
                                 f"{item!r}：{target}")
        codes[key] = [int(item) for item in value]
    raw_patterns = machine.get("daemon_patterns")
    if not isinstance(raw_patterns, list) or not raw_patterns:
        raise JudgeError(f"失败分类册 [machine].daemon_patterns 缺或空：{target}")
    patterns = []
    for item in raw_patterns:
        match = str(item or "")
        if not match:
            raise JudgeError(f"失败分类册 [machine].daemon_patterns 有条目为空："
                             f"{target}")
        try:
            patterns.append(re.compile(match, re.IGNORECASE | re.MULTILINE))
        except re.error as exc:
            raise JudgeError(f"失败分类册 [machine].daemon_patterns 有条目不是"
                             f"合法正则：{match!r}：{exc}") from exc
    # 批㉛返工：容器内层的「命令找不到」形制（退出码 127／126 两层共用——按输出
    # 分流文案；分类两层同归 machine）。
    internal = _compile_form_list(machine.get("container_internal_patterns"),
                                  "[machine].container_internal_patterns", target)
    # 批㉛返工：**总结行形制表**（三种形制）——「认得出总结行 → 永不 machine」。
    raw_summary = machine.get("summary")
    if not isinstance(raw_summary, dict) or not raw_summary:
        raise JudgeError(f"失败分类册 [machine].summary 缺或空（总结行形制表须现读）："
                         f"{target}")
    summary: dict[str, list] = {}
    for form, items in raw_summary.items():
        if not isinstance(items, list) or not items:
            raise JudgeError(f"失败分类册 [machine].summary.{form} 缺或为空：{target}")
        summary[str(form)] = _compile_form_list(
            items, f"[machine].summary.{form}", target)
    notes = machine.get("notes") or {}
    if not isinstance(notes, dict):
        raise JudgeError(f"失败分类册 [machine].notes 不是表：{target}")
    # 批㉝⑥：「已识别的**节点**结果行」的判据（pytest 形必须是真 nodeid——
    # `ERROR collecting <file>` 那类收集错不是节点结果行）。
    node_result = machine.get("node_result") or {}
    if not isinstance(node_result, dict):
        raise JudgeError(f"失败分类册 [machine].node_result 不是表：{target}")
    return {"class": klass,
            "reason_prefix": str(machine.get("reason_prefix") or ""),
            "docker_client_codes": codes["docker_client_codes"],
            "killed_codes": codes["killed_codes"],
            "daemon_patterns": patterns,
            "container_internal_patterns": internal,
            "summary": summary,
            "node_result": {"nodeid_separator": str(
                node_result.get("nodeid_separator") or "")},
            "notes": {str(k): str(v) for k, v in notes.items()}}


def _compile_form_list(items, where: str, target: Path) -> list:
    """一组形制正则 → 编译好的列表（**行首锚点要按行算**——MULTILINE）。

    缺件／坏件即红（fail-closed——不默认、不猜）：形制判据必须住数据件。
    """
    if items is None:
        return []
    if not isinstance(items, list):
        raise JudgeError(f"失败分类册 {where} 不是数组：{target}")
    compiled: list = []
    for item in items:
        match = str(item or "")
        if not match:
            raise JudgeError(f"失败分类册 {where} 有条目为空：{target}")
        try:
            compiled.append(re.compile(match, re.IGNORECASE | re.MULTILINE))
        except re.error as exc:
            raise JudgeError(f"失败分类册 {where} 有条目不是合法正则："
                             f"{match!r}：{exc}") from exc
    return compiled


def load_failure_class_spec(path: Path | str | None = None) -> dict:
    """装载失败分类册（**fail-closed**：缺件／坏件即抛——不默认、不猜）。

    缺件＝判卷判不了（分类闭集没了就分不出「判卷没发生」与「题没做对」）——
    抛 JudgeError，不拿兜底闭集冒充。
    """
    target = Path(path) if path is not None else FAILURE_CLASS_FILE
    key = str(target)
    cached = _FAILURE_CLASS_CACHE.get(key)
    if cached is not None:
        return cached
    if not target.is_file():
        raise JudgeError(f"失败分类册不在场：{target}（分类闭集与形制判据住数据件，"
                         "缺件即红——不默认、不猜）")
    try:
        with target.open("rb") as handle:
            doc = tomllib.load(handle)
    except Exception as exc:                       # noqa: BLE001——坏件即红
        raise JudgeError(f"失败分类册读不出来：{target}：{exc}") from exc
    spec = _parse_failure_class_spec(doc, target)
    _FAILURE_CLASS_CACHE[key] = spec
    return spec


def clear_failure_class_cache() -> None:
    """清掉分类册缓存（换册子时用；测试面也用它隔断）。"""
    _FAILURE_CLASS_CACHE.clear()


def _matched_line(body: str, match) -> str:
    """命中那一行（证据带行，超长截断）。"""
    token = match.group(0) or ""
    for line in body.splitlines():
        if token and token in line:
            return line.strip()[:200]
    return token[:200]


def classify_failure_output(text: str, spec: dict | None = None) -> tuple[str, str]:
    """按输出**形制**判类别 → (分类名, 证据)。

    零题目知识、零仓名：只认输出的通用形状。**顺序匹配**（先命中先算）——
    册子里的顺序即优先级（环境类在前：环境没起来时不会有收集崩）。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    body = str(text or "")
    for entry in spec["patterns"]:
        hit = entry["regex"].search(body)
        if hit:
            note = entry["note"] or entry["match"]
            line = _matched_line(body, hit)
            return entry["class"], (f"{note}｜{line}" if line else note)
    return spec["catch_all"], ""


def _count_from(line: str, regexes: list) -> int:
    """一行里按形制抽计数（捕获组 1＝数；多处命中求和）。

    形制表住数据件（`[quiet].forms.*.failed`／`.passed`）——码里零字面量。
    """
    total = 0
    for regex in regexes or []:
        for hit in regex.finditer(str(line or "")):
            try:
                total += int(hit.group(1))
            except (IndexError, TypeError, ValueError):
                continue
    return total


def quiet_reading(output: str, spec: dict | None = None) -> dict | None:
    """安静模式读数：**没有节点行但认得出总结行** → 这一趟跑完了、只是没报节点。

    返回 `{"family", "failed", "passed", "line"}`；不是安静模式 → None。

    口径（判据住数据件 `[quiet]`）：
      * 逐族找「总结行」（`summary` 形制）——认不出就换下一族；
      * 该族若另需「判定行」（`verdict` 形制），没有 → 这一趟被截断，**不算安静
        模式**（照旧走原分类，不假装知道失败数）；
      * 失败数＝总结行里抽到的失败计数之和（`failed` 形制）。

    **只在「输出里没有节点行」时用**（调用方判）——有节点行的一律走逐节点解析。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    quiet = spec.get("quiet") or {}
    forms = quiet.get("forms") or []
    text = str(output or "")
    if not forms or not text:
        return None
    lines = text.splitlines()
    for fam in forms:
        summary = fam.get("summary")
        if summary is None:
            continue
        line = ""
        for candidate in lines:
            if summary.search(candidate):
                line = candidate
                break
        if not line:
            continue
        verdicts = fam.get("verdict") or []
        if verdicts and not any(regex.search(text) for regex in verdicts):
            continue                      # 这一趟被截断——不知道失败数，不猜
        return {"family": str(fam.get("name") or ""),
                "failed": _count_from(line, fam.get("failed") or []),
                "passed": _count_from(line, fam.get("passed") or []),
                "line": line.strip()}
    return None


def patch_attribution(patch_text: str) -> dict:
    """工人补丁 → 归因素材：动过的文件、文件词干、**删掉的符号**。

    **机械、零 LLM**：只认统一 diff 的形状——
      * `diff --git a/X b/Y` 头 → 动过的文件（b 侧路径）；
      * `-` 行里的 `def`／`class` 定义 → 删掉的符号。

    判据住数据件的是「拿这些素材怎么比」（`[collect.attribution]`）；本函数只
    如实抽素材。
    """
    files: list[str] = []
    symbols: list[str] = []
    for line in str(patch_text or "").splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                rel = parts[3][2:] if parts[3].startswith("b/") else parts[3]
                if rel and rel not in files:
                    files.append(rel)
            continue
        if line.startswith("-") and not line.startswith("---"):
            hit = re.match(r"^-\s*(?:async\s+)?(?:def|class)\s+"
                           r"([A-Za-z_][A-Za-z0-9_]*)", line)
            if hit and hit.group(1) not in symbols:
                symbols.append(hit.group(1))
    stems: list[str] = []
    for rel in files:
        stem = rel.rsplit("/", 1)[-1]
        if stem.endswith(".py"):
            stem = stem[:-3]
        if stem and stem not in stems:
            stems.append(stem)
    return {"files": files, "stems": stems, "symbols": symbols}


def collect_patch_attribution(output: str, attrib: dict | None,
                               spec: dict | None = None) -> tuple[bool, str]:
    """收集崩**是不是工人补丁造成的** → (是?, 人话理由)。

    机械判据（形制住数据件 `[collect.attribution]`，码里零字面量）：
      * 崩溃现场的文件路径落在**补丁动过的文件**上——路径形制三形现读册子：
        CPython 形（`File "…"`）、pytest 形帧（`path:line: in func`）、pytest 形
        E 帧（`path:line: 异常类型: …`——异常名只是崩点行的形制标记，**不是**
        归因判据：归属仍须路径命中补丁清单）；
      * 缺模块的末段（`No module named 'a.b'` → `b`）落在**补丁动过的文件词干**上；
      * 缺符号（`cannot import name 'X'`）在**补丁删掉的符号表**里。

    三条都不命中 → 不是补丁造成的（环境真缺包／卷面坏了）→ 照旧原分类。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    collect = spec.get("collect") or {}
    rule = collect.get("attribution") or {}
    if not rule or not attrib:
        return False, ""
    files = [str(f) for f in (attrib.get("files") or [])]
    stems = [str(s) for s in (attrib.get("stems") or [])]
    symbols = [str(s) for s in (attrib.get("symbols") or [])]
    if not (files or stems or symbols):
        return False, ""
    body = str(output or "")
    note = str(rule.get("note") or "")
    for regex in rule.get("path_forms") or []:
        for hit in regex.finditer(body):
            path = str(hit.group(1) or "")
            for rel in files:
                if path.endswith(rel) or path.endswith("/" + rel):
                    return True, note
    for regex in rule.get("missing_forms") or []:
        for hit in regex.finditer(body):
            groups = hit.groupdict()
            module = str(groups.get("module") or "")
            symbol = str(groups.get("symbol") or "")
            tail = module.rsplit(".", 1)[-1] if module else ""
            if tail and tail in stems:
                return True, note
            if symbol and symbol in symbols:
                return True, note
    return False, ""


def node_result_rows(output: str, spec: dict | None = None) -> list[dict]:
    """输出里**已识别的节点结果行**（判据②「已有节点出了结果」的信号；批㉝⑥）。

    「节点结果行」＝**指到具体用例**的结果行：pytest 形必须是真 nodeid（含
    `::`）——`ERROR collecting <file>`／`ERROR <file>` 那类**收集错**不算（收集崩
    归收集类，**不许**被当「半路死」抢成机器故障）；unittest／sympy 形自带用例名，
    算。

    判据住数据件（`[machine].node_result.nodeid_separator`）——码里零字面量。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    machine = spec.get("machine") or {}
    separator = str((machine.get("node_result") or {}).get("nodeid_separator") or "")
    out: list[dict] = []
    for row in parse_test_results(output):
        if str(row.get("kind")) == "pytest" and separator \
                and separator not in str(row.get("nodeid") or ""):
            continue                       # 收集错（ERROR collecting <file>）——不是节点结果行
        out.append(row)
    return out


def _machine_detail_with_shape(detail: str, output: str, spec: dict,
                                machine_class: str) -> str:
    """机器故障的理由：**两件事都提**（批㉛返工·监工那两条里的第一条）。

    混合局（收集崩＋机器故障）整局判 machine 时，**收集崩的字样不许从理由里
    消失**——「机器故障：…；另：模块导不进来（收集崩）｜…」两件事都在场。

    形状判据按输出形制现读册子（`classify_failure_output`）——**码里零字面量**。
    """
    text = str(detail or "")
    try:
        shape_class, shape_detail = classify_failure_output(output, spec)
    except JudgeError:                       # pragma: no cover——坏件即红（别吞）
        return text
    if not shape_detail or str(shape_class) == str(machine_class):
        return text
    return f"{text}；另：{shape_detail}" if text else str(shape_detail)


def classify_judge_failure(rows: list[dict], output: str,
                           spec: dict | None = None,
                           ran_statuses: tuple[str, ...] = ("passed", "failed", "error"),
                           patch_attrib: dict | None = None,
                           ) -> dict:
    """整局判卷结果的失败分类 → {"class":…, "detail":…, "nodes": {节点: 分类}}。

    口径（**结构优先**）：
      * **有节点跑到了**（状态 ∈ `ran_statuses`）→ 真判（判卷发生了）——没跑到的
        那些节点归残差类（找不到），不拿别的节点的失败形制乱套；
      * **一个节点都没跑到** → 按**输出形制**判：环境类／收集类／找不到。

    `ran_statuses` 两路不同（状态词表各路自己定，闭集不在本件）：
      * 容器官方命令路：passed／failed／error 都算跑到（pytest 报了 ERROR 的
        节点＝节点真被试过，只是 setup 没过）；
      * 本地逐节点路：passed／failed／skipped 算跑到，**error 不算**（本地路
        的 error＝「模块导不进来那类」，那是收集崩，不是真判）。

    **批㉛（机器故障）**：带 `machine_fault` 标记的节点**不算「跑到了」**——
    它压根没跑起来（docker 没执行成／容器死了／节点被杀），那是**机器故障**，
    不是「题没做对」。判类顺序：
      1. 有节点真跑了**并且没过** → 真判（机器故障不夺走真判的读数——模型真的
         做错了的那道题照旧算它的）；那些机器故障节点单列、不计；
      2. 没有真失败、但有节点死在机器上 → **机器故障**；
      3. 其余照旧（有节点跑到＝真判；一个都没跑到＝按输出形制判）。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    ran_class = spec["ran"]
    catch_all = spec["catch_all"]
    machine = spec.get("machine") or {}
    machine_class = str(machine.get("class") or "")
    nodes: dict[str, str] = {}
    machine_detail = ""
    for row in rows or []:
        name = str(row.get("node") or "")
        status = str(row.get("status") or "")
        if machine_class and row.get("machine_fault"):
            nodes[name] = machine_class
            if not machine_detail:
                machine_detail = str(row.get("machine_reason") or "")
        else:
            nodes[name] = ran_class if status in ran_statuses else catch_all
    # ① 真判优先：有节点真跑了**并且没过** → 真判（机器故障的节点不计）。
    for row in rows or []:
        if row.get("machine_fault"):
            continue
        if str(row.get("status") or "") == "failed" \
                and str(row.get("status") or "") in ran_statuses:
            return {"class": ran_class, "detail": machine_detail, "nodes": nodes}
    # ② 没有真失败、但有节点死在机器上 → 机器故障（不算模型头上）。
    if machine_class and any(value == machine_class for value in nodes.values()):
        return {"class": machine_class, "detail": _machine_detail_with_shape(
            machine_detail, output, spec, machine_class), "nodes": nodes}
    if any(value == ran_class for value in nodes.values()):
        return {"class": ran_class, "detail": machine_detail, "nodes": nodes}
    klass, detail = classify_failure_output(output, spec)
    # 批㉝③：收集崩**若归因于工人补丁** → 改判**真判**（计失败：模型的错不许被
    # 「收集类」放过——收集类的 counts_as_failed＝假，出分剔分母时会把模型的错
    # 当环境问题放过）。环境真缺包／卷面坏了 → 三条机械判据都不命中 → 照旧原
    # 分类（**不动全局语义**：环境类／收集类／机器故障照样不计失败）。
    collect = spec.get("collect") or {}
    base_class = str(collect.get("class") or "")
    rule = collect.get("attribution") or {}
    if base_class and klass == base_class and rule:
        attributed, why = collect_patch_attribution(output, patch_attrib, spec)
        if attributed:
            target_class = str(rule.get("class") or klass)
            for name in nodes:
                nodes[name] = target_class
            return {"class": target_class,
                    "detail": why or detail, "nodes": nodes}
    for name in nodes:
        nodes[name] = klass
    return {"class": klass, "detail": detail, "nodes": nodes}


def _stamp_failure_class(out: dict, spec: dict | None = None,
                         klass: str | None = None) -> dict:
    """给判卷结果盖分类（**reason 带分类**——成绩行 reason 是分类的唯一载体）。

    没给分类名＝判卷没发生（补丁没打上／墙钟耗尽）→ 落残差类（找不到）。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    name = str(klass or spec["catch_all"])
    out["failure_class"] = name
    out["reason"] = f"[{name}] {out.get('reason') or ''}".strip()[:500]
    return out


def _class_body(spec: dict, klass: str, detail: str, body: str) -> str:
    """按分类挑理由的「原话」（**判据现读册子**——码里零字面量）。

    口径照官方命令路（判卷没发生 ≠ 题没做对）：
      * **不算「验收节点没过」**的类（环境类／收集类）→ 原话＝
        「<标签>失败：<证据>」——**不写**「验收节点没过」（那两类是判卷没发生，
        不是题没做对）；
      * 其余类（真判／找不到）→ 原话照给（照旧计入验收节点清单）。

    「算不算」与「标签」都**现读册子**（`counts_as_failed`／`labels`）——改判据
    ＝改数据件，不走改码。
    """
    machine = spec.get("machine") or {}
    if machine and str(klass) == str(machine.get("class") or ""):
        # 机器故障（批㉛）：原话走册子里的前缀（「机器故障：<原因>｜<原文摘录>」）
        # ——**不写**「验收节点没过」（判卷没发生，不是题没做对）。
        return _machine_reason_body(spec, detail)
    if not spec["counts_as_failed"].get(str(klass), True):
        label = str(spec["labels"].get(str(klass)) or klass)
        return f"{label}失败：{detail}" if detail else f"{label}失败"
    return str(body or "")


def _class_reason(spec: dict, klass: str, detail: str, body: str) -> str:
    """成绩行理由＝`[<分类名>] <原话>`（分类名与标签现读册子）。

    成绩行的 `reason` 是分类的**唯一载体**——机器按前缀分桶（`[env]`／
    `[collect]`／`[judged]`／`[not_found]`）。所以**每条路**（容器官方命令路／
    容器逐节点路／本地逐节点路／本地命令路）都得带这个前缀：没有前缀的行，
    机器分不出「判卷没发生」与「题没做对」。
    """
    text = _class_body(spec, klass, detail, body)
    return f"[{klass}] {text}".strip()[:500]


# ══════════════════════════════════════════════════════════════════════
# 批㉛：机器故障探针（docker 层的失败不算模型头上）
# ══════════════════════════════════════════════════════════════════════
#
# 病根（2026-11-25 用户裁定原文）：「这都是机器故障，加一个探针检测就好了啊。」
# 判卷器拿到 `_docker()` 的返回值后**没看退出码**，直接去解析输出——于是：
#   * `docker exec` 自己没起来（daemon 没响应／exec 失败／容器不在了）→ 输出里
#     带 "failed" 字样 → 旧分类器把它当成**断言失败** → **真判**（模型头上）；
#   * 容器中途死了（OOM 被杀、exit 137）／节点被杀 → 节点没有结果行 → **找不到**
#     → 计入「验收节点没过」（还是模型头上）。
#
# 治法＝**探针**（**只做识别与分类**：不加重试、不自动重启容器、不换镜像——
# 检测到了如实记，处置是另一回事）。
#
# **判据来源优先级：先看结构（退出码／超时标志），后看文本**：
#   * `docker exec` 的退出码属 docker 客户端层（125／126／127）→ 机器故障；
#   * 退出码属容器进程被杀／崩（137／139）→ 机器故障；
#   * `timed_out` 为真（节点被超时杀）→ 机器故障；
#   * 输出里出现 docker 守护进程的错误形制 → 机器故障（文本兜底）；
#   * 以上都不是 → 照旧走原分类。
#
# 退出码的取值、守护进程形制、人话说明**住数据件**（`failure-class.toml` 的
# `[machine]` 节）——**码里零字面量**（改判据＝改数据件，不走改码）。
#
# **不许误伤**：容器里的**测试进程**自己 exit 1（pytest 的「有失败」）＝题没做对，
# 不是机器故障——只有 **docker 这一层**的失败码才算。所以：
#   * 命令**成功退出**（退出码 0）＝判卷真的发生了 → 不是机器故障；
#   * 退出码 1 ＋ 输出是 pytest 的失败摘要 → 照旧是真判（`judged`）。


def _excerpt_line(text: str, limit: int = 200) -> str:
    """输出的**第一行非空行**（证据摘录；超长截断）。"""
    for line in str(text or "").splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:limit]
    return ""


def _matches_form(output: str, regexes: list) -> bool:
    """输出里命中任一形制正则？（**行首锚点按行算**——MULTILINE 已开）。"""
    text = str(output or "")
    if not text:
        return False
    return any(regex.search(text) for regex in regexes or [])


def _output_has_summary(output: str, machine: dict) -> bool:
    """认不认得出**总结行**（pytest／unittest／sympy 三种形制）——判据住数据件。

    总结行＝测试框架**跑完了**才打印的那一行（`N passed, M failed in Xs`／
    `Ran N tests in Xs`／`===== N tests, M failed, K skipped in Xs =====`）。

    **认得出它 → 永不 machine**（批㉛返工判据①）：正常跑完的输出里不管有什么
    字样（哪怕断言消息里引用了 docker 守护进程的话），都不是机器故障——这一条
    同时治「文本兜底误伤」。
    """
    forms = (machine or {}).get("summary") or {}
    text = str(output or "")
    if not text:
        return False
    for regexes in forms.values():
        if _matches_form(text, regexes):
            return True
    return False


def machine_fault(res: dict, spec: dict | None = None, *,
                  prior_results: bool = False) -> tuple[bool, str]:
    """一条 docker 读数 → **机器故障探针** → (是机器故障吗, 人话证据)。

    `res`＝`_docker()` 的返回值（`{"returncode", "output", "timed_out", "argv"}`）——
    **退出码与超时标志本来就在返回值里**（`_docker()` 的注释写着「退出码非零就是
    读数，不抛」）；探针不是新造检测，是**把已有的读数用上**。

    `prior_results`＝**这一局此前已经有节点出了结果**（逐节点路累积；官方命令路
    ＝本次输出里已有结果行）——判据②的「已有节点出了结果」用它。

    证据形如「<原因>｜<原文摘录>」（与另四类的证据同形——分类面按 `｜` 拆）。

    册子没带 `[machine]` 节 → 探针不生效（返回「不是机器故障」）——不猜。

    **判据（批㉛返工；三条并用）**：

      * **结构判据在最前**（超时标志／退出码表）——批㉛已判 machine 的那几条路
        （容器进程被杀／崩、docker 客户端层失败、带超时标志的半路死）**一个字不许
        动**；
      * ① **认得出总结行 → 永不 machine**（pytest／unittest／sympy 三种形制，
        判据住数据件）——正常跑完的输出里不管有什么字样都不是机器故障；
      * ② **没有总结行、且已有节点出了结果、且退出码非 0 → 半路死 → machine**
        （这是「退出码 1」变体唯一的信号——**退出码 1 本身不是机器故障信号**：
        断言没过也是 1）；
      * ③ **一条结果行都没有时，才用文本兜底**（守护进程自己的错误形制）。

    **不许误伤**：容器里的**测试进程**自己 exit 1（pytest 的「有失败」）＝题没做对，
    不是机器故障——只有 **docker 这一层**的失败码才算。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    machine = spec.get("machine") or {}
    if not machine:
        return False, ""
    res = res or {}
    output = str(res.get("output") or "")
    notes = machine.get("notes") or {}
    excerpt = _excerpt_line(output)

    def detail(note: str) -> str:
        text = str(note or "")
        return f"{text}｜{excerpt}" if excerpt else text

    if res.get("timed_out"):
        # 节点被超时杀——机器故障（不是「题没做对」）。
        return True, detail(notes.get("timeout") or "docker exec 被超时杀")
    rc = int(res.get("returncode") or 0)
    client_codes = [int(c) for c in machine.get("docker_client_codes") or []]
    killed_codes = [int(c) for c in machine.get("killed_codes") or []]
    if rc in client_codes:
        # docker 客户端自己失败：daemon 错误／命令不可执行／容器不在或没在运行。
        # **退出码 127／126 两层共用**（批㉛返工·场景四）：容器内层（容器里的
        # shell 找不到命令——`bash: line 1: xxx: command not found`）分类**同归
        # machine**（两层同账：判卷没发生，不计「验收节点没过」），但**理由文案
        # 按输出分流**——不说「docker 客户端自己失败」，说「解释器不在」。
        if _matches_form(output, machine.get("container_internal_patterns")):
            return True, detail(
                f"{notes.get('container_internal') or '容器里命令找不到（解释器不在）'}"
                f"（退出码 {rc}）")
        return True, detail(f"{notes.get('docker_client') or 'docker 客户端自己失败'}"
                            f"（退出码 {rc}）")
    if rc in killed_codes:
        # 容器里的进程被杀（OOM／被 docker kill）或崩（SIGSEGV）。
        return True, detail(f"{notes.get('killed') or '容器里的进程被杀'}"
                            f"（退出码 {rc}）")
    if rc == 0:
        # 命令成功退出＝判卷真的发生了——不是机器故障（**不许误伤**）。
        return False, ""
    # ① 认得出总结行 → 永不 machine（正常跑完的输出里不管有什么字样）。
    if _output_has_summary(output, machine):
        return False, ""
    # ② 半路死：没有总结行、且已有节点出了结果、且退出码非 0。
    if prior_results:
        return True, detail(notes.get("halfway")
                            or "跑到一半才死（容器被杀／超时——测试没跑完）")
    # ③ 文本兜底（一条结果行都没有时才看——守护进程自己的错误形制）。
    for regex in machine.get("daemon_patterns") or []:
        hit = regex.search(output)
        if hit:
            line = _matched_line(output, hit)
            note = str(notes.get("daemon") or "docker 守护进程报错")
            return True, (f"{note}｜{line}" if line else note)
    return False, ""


def _machine_reason_body(spec: dict, detail: str) -> str:
    """机器故障的原话（「机器故障：<原因>｜<原文摘录>」——前缀现读册子）。

    与另四类**同形**：分类名在前（`[machine]`）、人话在后。判卷**没发生**不是
    「题没做对」——所以原话里**不写**「验收节点没过」。
    """
    spec = spec if spec is not None else load_failure_class_spec()
    machine = spec.get("machine") or {}
    prefix = str(machine.get("reason_prefix") or "")
    if not prefix:
        label = str(spec["labels"].get(str(machine.get("class") or "")) or "")
        prefix = f"{label}：" if label else ""
    text = str(detail or "")
    return f"{prefix}{text}" if text else prefix.rstrip("：")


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
                            prelude: str = "", conda: dict | None = None) -> str:
    """容器内跑官方命令的**整条命令**（前置 → 命令原文）。

    批⑲丙：卷面带**环境前置**时——整条＝`<前置> && <命令原文>`；前置自带
    激活序与 cd，**不再另拼**下面那套激活段（官方环境怎么激活就怎么激活）。
    卷面**没带**前置 → 照现路：`source … && conda activate testbed`
    → `cd /testbed` → 命令原文（**逐字节不变**）。

    **批㉕**：激活序**探测**（`conda` 布局里有就用它，没有＝官方常量）——
    镜像里只有 /opt/conda 时用 `source /opt/conda/bin/activate && …`；
    探到的仍是官方路径 ⇒ 本命令与改前**逐字节相同**（Verified 回归）。
    """
    pre = str(prelude or "").strip()
    if pre:
        return f"{pre} && {cmd}"
    activate = str((conda or {}).get("activate") or DOCKER_CONDA_ACTIVATE)
    return f"{activate} && cd {shlex.quote(repo_dir)} && {cmd}"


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


def _node_function_group(nodeid: str) -> str:
    """nodeid → **函数组标识**（`module::function`；参数化括号不计入组）。

      * `a/b/test_x.py::test_a[p1]` → `a/b/test_x.py::test_a`
      * `a/b/test_x.py::TestC::test_a[p1]` → `a/b/test_x.py::TestC::test_a`
      * 无 `::` 的写法按整串算一组。

    「唯一命中」的口径＝**唯一函数组**（模块＋函数名）：同函数的多个参数化实例
    算**一组**（组判定：全过才过）；跨 ≥2 个函数组＝**歧义**。
    """
    text = str(nodeid or "").strip()
    if "::" not in text:
        return text
    module, _, name = text.rpartition("::")
    base = name.split("[", 1)[0].strip()
    return f"{module}::{base}"


def _prefix_candidate_groups(node: str, results: list[dict]) -> dict[str, list[dict]]:
    """截断 id → **前缀命中的真实节点**（按函数组归并；键＝组标识，值＝组内实例）。

    只认 pytest 形结果（带 `nodeid`）——unittest／sympy 形没有 nodeid，不进前缀域。

    2026-12 修（sphinx-13318 实锤）：**逐字全等优先**——输出里有与卷面 id
    **逐字相同**的结果行时，归属唯一，候选**只收全等行**。病根：卷面同时登记
    一对**前缀重叠**的节点（`…::test_a` 与 `…::test_a_false`）时，前者的前缀
    候选会把 `_false`／`_str` 等兄弟节点也收进来 → 凑成多个函数组 → 误标
    「歧义」→ not_found（fail-closed 永远红——金标明明全过）。全等命中是
    **无歧义的机械判据**（id 全等＝同一节点），不需要任何题号／仓名特判；
    前缀回退只在**逐字不中**时才参与（真截断 id 的口径一字不动）。
    """
    raw = str(node or "").strip()
    out: dict[str, list[dict]] = {}
    if not raw:
        return out
    # 全等优先：id 全等的结果行＝唯一归属（兄弟前缀节点是不同的测试，不构成本
    # 节点的歧义）——组内只放全等行，组判定照旧（fail-closed：全等行有非过即败）。
    exact = [res for res in results
             if res.get("kind") == "pytest"
             and str(res.get("nodeid") or "") == raw]
    if exact:
        return {_node_function_group(raw): exact}
    for res in results:
        if res.get("kind") != "pytest":
            continue
        nodeid = str(res.get("nodeid") or "")
        if not nodeid or not nodeid.startswith(raw):
            continue
        out.setdefault(_node_function_group(nodeid), []).append(res)
    return out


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


def _official_node_row(node: str, results: list[dict], output: str = "",
                       *, match: str = MATCH_MODE_EXACT) -> dict:
    """一个节点在官方命令输出里的判定（**找不到＝not_found**，不猜）。

    批⑮b63：**方向参数** `match`（`exact`｜`prefix`）——`exact`（缺省）走
    **原路逐字不变**；`prefix` 走**前缀回退路**（`_official_node_row_prefix`）。

    批⑳丁：证据带上**现场**——
      * failed／error → `failure_excerpt`＝**该节点的失败块**（从 `output` 按分隔线
        形制提取；找不到块就退回摘要行，不硬凑）；
      * not_found → `failure_excerpt`＝**输出尾部**（收集崩／环境崩的现场就在
        那里），summary 原句后缀「（输出尾部已附）」；
      * passed → `failure_excerpt` **照旧空串**。
    """
    if str(match or MATCH_MODE_EXACT) == MATCH_MODE_PREFIX:
        return _official_node_row_prefix(node, results, output)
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


def _official_node_row_prefix(node: str, results: list[dict],
                              output: str = "") -> dict:
    """**前缀回退路**：截断 id → 真实节点组 → 组判定（**唯一命中才判**）。

    口径（工单 ＋ 探针实证一）：
      * **0 命中** → 照旧 `not_found`（与 exact 路逐字同形，闭集不变）；
      * **命中跨 ≥2 个函数组** → `not_found` ＋「**歧义**」标记（**不新增闭集
        值**，不许猜）；
      * **命中全在同一函数组**（参数化实例组）→ **组判定**：**全过才过**，
        fail-closed（任一实例非过＝该节点 failed）。

    行的 `match_note` 键**只在本题（prefix 路）出现**——exact 路逐字节不变；
    它是「歧义／命中组」的**原因落账**载体（成绩行 reason 里带上它）。
    """
    raw = str(node or "").strip()
    groups = _prefix_candidate_groups(raw, results)
    if not groups:
        # 0 命中 → **照旧 not_found**（与 exact 路逐字同形）。
        tail = _output_tail(output)
        summary = ["官方命令输出里没有这个节点的结果行"]
        if tail:
            summary = ["官方命令输出里没有这个节点的结果行（输出尾部已附）"]
        return {"node": node, "returncode": 1, "status": "not_found",
                "timed_out": False, "summary": summary,
                "output": tail, "failure_excerpt": tail}
    if len(groups) >= 2:
        # **歧义**：命中 ≥2 个函数组 → 不许猜 → not_found ＋ 歧义标记。
        tail = _output_tail(output)
        names = sorted(groups)
        note = ("前缀匹配歧义：命中 %d 个函数组（%s）"
                % (len(names), "；".join(names)))
        summary = ["官方命令输出里没有这个节点的结果行（%s）" % note]
        if tail:
            summary = ["官方命令输出里没有这个节点的结果行（%s；输出尾部已附）"
                       % note]
        return {"node": node, "returncode": 1, "status": "not_found",
                "timed_out": False, "summary": summary,
                "output": tail, "failure_excerpt": tail,
                "match_note": note}
    # 唯一函数组 → **组判定**（全过才过；fail-closed）。
    group_key = next(iter(groups))
    members = groups[group_key]
    lines = [str(m.get("line") or "") for m in members]
    failing = [m for m in members if str(m.get("status") or "") != "passed"]
    status = "passed" if not failing else "failed"
    # 2026-12 修：来源两分如实落账——全等命中（归属唯一，无前缀猜判）与
    # 真前缀命中（截断 id 回退）在 match_note 里分得开（审计不混）。
    if all(str(m.get("nodeid") or "") == raw for m in members):
        note = ("逐字全等命中唯一函数组 %s（%d 个实例，%d 个非过）"
                % (group_key, len(members), len(failing)))
    else:
        note = ("前缀匹配命中唯一函数组 %s（%d 个实例，%d 个非过）"
                % (group_key, len(members), len(failing)))
    excerpt = ""
    if failing:
        # 失败块按**真实实例**的 nodeid 取（证据更准；exact 路不经过这里）。
        excerpt = _failure_block(output, str(failing[0].get("nodeid") or raw))
        if not excerpt:
            excerpt = str(failing[0].get("line") or "")
    return {"node": node, "returncode": 0 if status == "passed" else 1,
            "status": status, "timed_out": False, "summary": lines,
            "output": "\n".join(lines), "failure_excerpt": excerpt,
            "match_note": note}


def _judge_docker_by_official_cmd(container: str, cmd: str, nodes: list[str],
                                  p2p_nodes: list[str], *, timeout: int,
                                  prelude: str = "",
                                  conda: dict | None = None,
                                  patch_attrib: dict | None = None,
                                  match: str = MATCH_MODE_EXACT) -> dict:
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

    **批㉕**：没给 `conda` 布局时**现探一次**（探不到＝官方路径）——这一层
    也被考场机的端到端脚本直接调用（`sr_judge_e2e.py`），所以探测必须落在
    这里，不能只落在 `judge_docker_nodes` 里。
    """
    layout = conda if conda is not None else probe_container_conda(container)
    full = _container_official_cmd(cmd, prelude=prelude, conda=layout)
    res = _docker(["exec", container, "bash", "-lc", full], timeout=timeout)
    output = res["output"] or ""
    results = parse_test_results(output)
    return _official_judge_core(
        output, results, nodes, p2p_nodes, match=match, res=res,
        patch_attrib=patch_attrib,
        meta={"form": "remote-docker", "container": container,
              "official_cmd": cmd, "official_cmd_full": full,
              "env_prelude": str(prelude or ""), "conda_layout": dict(layout)})


def _official_judge_core(output: str, results: list[dict], nodes: list[str],
                         p2p_nodes: list[str], *, match: str = MATCH_MODE_EXACT,
                         res: dict | None = None,
                         patch_attrib: dict | None = None,
                         meta: dict | None = None) -> dict:
    """官方命令的**输出** → 逐节点判定 ＋ verdict（**判卷核心，无 docker 依赖**）。

    批⑮b63：从 `_judge_docker_by_official_cmd` **原样搬出**（代码搬移，判定逻辑
    逐字节不变）——docker 那层只管「跑命令拿输出」；本函数只管「吃输出判卷」。
    本地金标复验（无 docker：本地无 docker、考场机不碰）走**同一套代码**
    （`judge_official_output`）。

    `match`＝**节点匹配方向**（`exact`｜`prefix`；卷面 `[question.judge].match`
    声明）——`exact`（缺省）逐字匹配，**现状逐字节不变**。
    """
    meta = meta or {}
    # 批㉝①：**安静模式**（`pytest -q` 这类不报逐节点结果行的形制）——认得出总结
    # 行且**没有节点行**＝这一趟跑完了、只是没报节点。
    #   * 总结失败数＝0 → 正在判的节点（卷面登记集合内）按**全过**判；
    #   * 总结失败数＞0 → **fail-closed 判失败**，理由写明「安静模式无法归节点」
    #     ——不许凭空挑一个节点背锅。
    # 有节点行的现行 `-rA` 路**逐字节不变**（安静模式只在没有节点行时生效）。
    spec = load_failure_class_spec()
    quiet = quiet_reading(output, spec) if not results else None
    rows: list[dict] = []
    p2p_rows: list[dict] = []
    if quiet is not None:
        all_pass = int(quiet.get("failed") or 0) <= 0
        note = str((spec.get("quiet") or {}).get(
            "note_all_pass" if all_pass else "note_failed") or "")
        for node in nodes:
            rows.append({"node": node,
                         "returncode": 0 if all_pass else 1,
                         "status": "passed" if all_pass else "failed",
                         "timed_out": False, "summary": [note],
                         "output": quiet.get("line") or "",
                         "failure_excerpt": "" if all_pass else _output_tail(output)})
        # 回归节点：官方命令通常只覆盖 F2P 那个模块——安静模式**归不到节点**
        # → 照旧记 not_found（不算败，单列在 p2p_not_found 里如实记账）。
        for node in p2p_nodes:
            p2p_rows.append(_official_node_row(node, results, output))
    else:
        rows = [_official_node_row(node, results, output, match=match)
                 for node in nodes]
        p2p_rows = [_official_node_row(node, results, output, match=match)
                    for node in p2p_nodes]
    p2p_failed = [r["node"] for r in p2p_rows
                   if r["status"] not in ("passed", "not_found")]
    p2p_not_found = [r["node"] for r in p2p_rows if r["status"] == "not_found"]

    # 批㉛：机器故障探针（**先看结构**：退出码／超时标志；后看总结行；再后看文本）
    # ——docker 这一层自己没执行成（daemon 错误／exec 失败／容器不在／被 kill）＝
    # 机器故障，不是「题没做对」。官方命令路是**一条 exec 跑全部节点**——exec
    # 死在机器上 ⇒ **所有节点**都是机器故障（没有一条读数是真判）。
    #
    # **批㉛返工**：`prior_results`＝**本次输出里已经有节点出了结果**——判据②
    # （无总结行＋已有结果＋退出码非 0 → 半路死 → machine）的信号。
    prior_results = bool(node_result_rows(output))
    fault, machine_detail = machine_fault(res or {}, prior_results=prior_results)
    if fault:
        for row in rows:
            row["machine_fault"] = True
            row["machine_reason"] = machine_detail
        for row in p2p_rows:
            row["machine_fault"] = True
            row["machine_reason"] = machine_detail

    f2p_failed = [r for r in rows if r["status"] != "passed"]
    out = {
        "verdict": "fail", "form": str(meta.get("form") or "remote-docker"),
        "container": str(meta.get("container") or ""),
        "judge_mode": "official-cmd",
        "official_cmd": str(meta.get("official_cmd") or ""),
        "official_cmd_full": str(meta.get("official_cmd_full") or ""),
        "env_prelude": str(meta.get("env_prelude") or ""),
        "conda_layout": dict(meta.get("conda_layout") or {}),
        "command_returncode": int((res or {}).get("returncode") or 0),
        "command_timed_out": bool((res or {}).get("timed_out")),
        # 批㊷ G6：官方命令那趟 exec 的墙钟**就是判卷整体墙钟的余额**（调用方
        # 传的 timeout＝剩余墙钟）——它被杀＝整体墙钟耗尽。分类**照既有探针**
        # （机器故障探针已经把它归进 machine）——这里只补事实键。
        WALL_CLOCK_TIMEOUT_KEY: bool((res or {}).get("timed_out")),
        "nodes": rows, "pass_to_pass": p2p_rows,
        "p2p_failed": p2p_failed, "p2p_not_found": p2p_not_found,
        "passed": sum(1 for r in rows if r["status"] == "passed"),
        "failed": sum(1 for r in rows if r["status"] == "failed"),
        "errored": sum(1 for r in rows if r["status"] == "error"),
        "not_found": sum(1 for r in rows if r["status"] == "not_found"),
        "total": len(rows), "output": output, "reason": "",
    }
    # 批㉗：整局判卷结果的**失败分类**（结构优先：先看节点跑到了没有，一个都
    # 没跑到才按输出形制判）。分类名闭集与形制判据住数据件（代码零字面量）。
    classes = classify_judge_failure(rows, output, spec,
                                     patch_attrib=patch_attrib)
    for row in rows:
        row["failure_class"] = classes["nodes"].get(
            str(row.get("node") or ""), spec["catch_all"])
    out["failure_class"] = classes["class"]

    # 「验收节点没过」只数**算数**的类——环境类与收集类＝判卷没发生，不算。
    counted = [r for r in f2p_failed
               if spec["counts_as_failed"].get(str(r.get("failure_class")), True)]
    uncounted = [r for r in f2p_failed
                 if not spec["counts_as_failed"].get(str(r.get("failure_class")), True)]
    if counted:
        out["verdict"] = "fail"
        out["reason"] = "验收节点没过：" + "；".join(
            f"{r['node']}={r['status']}"
            + (f"（{r['match_note']}）" if r.get("match_note") else "")
            for r in counted)[:500]
        if quiet is not None and not all_pass:
            # 批㉝①：安静模式且总结行报失败 → 理由写明「安静模式无法归节点」
            # ——不许凭空挑一个节点背锅（节点行只作形状记录）。
            out["reason"] += f"（{note}）"[:500]
        if uncounted:
            out["reason"] += (f"（另 {len(uncounted)} 个节点属非验收类"
                              f"（{classes['class']}），不计）")[:500]
    elif uncounted:
        # 环境类／收集类／**机器故障（批㉛）**：**判卷没发生**（环境没起来／
        # 装包超时／收集崩／docker 没执行成）——不是「验收节点没过」，不得计
        # 进去。原话按分类各自的说法（机器故障走册子里的前缀「机器故障：…」）。
        out["verdict"] = "fail"
        out["reason"] = _class_body(spec, classes["class"],
                                    classes["detail"], "")[:500]
    elif p2p_failed:
        out["verdict"] = "fail"
        out["reason"] = "回归节点没过：" + "；".join(p2p_failed)[:500]
    else:
        out["verdict"] = "pass"
        out["reason"] = "验收节点全过"
    if out.get("command_timed_out") and not fault:
        out["verdict"] = "fail"
        out["reason"] = f"官方命令超时：{out['reason']}"[:500]
    if p2p_not_found and out["verdict"] == "pass":
        out["reason"] += f"（回归面未覆盖：{len(p2p_not_found)} 个回归节点不在官方命令输出里）"
    # 批㉗：reason 带分类（成绩行 reason 是分类的唯一载体——机器按前缀分桶）。
    out["reason"] = f"[{classes['class']}] {out['reason']}"[:500]
    return out

def judge_official_output(output: str, nodes: list[str], p2p_nodes: list[str], *,
                          match: str = MATCH_MODE_EXACT,
                          returncode: int = 0,
                          patch_attrib: dict | None = None) -> dict:
    """官方命令的**输出**（已有）→ 判卷结果（**无 docker**：本地金标复验路）。

    批⑮b63：本地没有 docker（考场机一律不碰）时，**同一套判卷核心**吃真 pytest
    输出——`parse_test_results` → 匹配 → 逐节点行 → verdict，**逐字节同一套
    代码**（`_official_judge_core`）。

    `returncode`＝那条命令的退出码（喂机器故障探针——退出码 1 是「有失败」，
    不是机器故障；探针自己认总结行）。
    """
    results = parse_test_results(output)
    res = {"returncode": int(returncode), "output": output, "timed_out": False}
    return _official_judge_core(output, results, nodes, p2p_nodes, match=match,
                                res=res, patch_attrib=patch_attrib,
                                meta={"form": "official-output", "container": "",
                                      "official_cmd": "",
                                      "official_cmd_full": "",
                                      "env_prelude": "",
                                      "conda_layout": default_conda_layout()})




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
      **镜像 tag → digest（P0-6，判据住 judge-supply-chain.toml；漂移即拒判）** →
      起容器（按 digest 起） → 打工人补丁 → **恢复测试文件基座态** → 打测试补丁
      → 逐节点跑 F2P → F2P 全过才抽验 P2P → 拆容器。判：F2P 全过且 P2P 抽验
      无败＝pass（一败即 fail）。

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
    # ── P0-6 判卷供应链身份：可变 tag → 不可变 digest ─────────────────────
    # * 解析出的 digest 随判卷明细走（成绩行 image_digest 列的读数源）＋落钉住账
    #   （解析／拉取时刻入账）；
    # * 容器**按 digest 起**（判卷环境即钉住账上的那一个，不认 tag 的当下指向）；
    # * tag 漂移（同一 bank 条目钉住账上已钉别的 digest）＝**fail-closed 拒判**
    #   （判据住 core/law/judge-supply-chain.toml [schema].tag_drift）；
    # * 解析不出 digest（docker 不在场／镜像没有 registry 身份）＝缺身份：照旧
    #   判卷但 digest 列留空——重放面照法源件处置（missing_digest＝invalid）
    #   不出有效分，**不伪造身份兜底**。
    image_ref = image                       # 起容器用的引用（digest 优先）
    supply_digest = ""                      # 空串＝身份缺席（重放面 invalid 计）
    supply_at = ""                          # 解析时刻（拉取时刻在钉住账行里）
    if supplychainmod.digest_of_ref(image):
        # 已钉形态（卷面自带 @sha256:）＝身份已在卷面，直接认（不另解析）。
        image_ref = image
        supply_digest = supplychainmod.digest_of_ref(image)
        supply_at = supplychainmod.resolve_image_digest(image, docker=_docker)[
            "resolved_at"]
    else:
        try:
            info = supplychainmod.resolve_image_digest(image, docker=_docker)
            supply_digest = str(info.get("digest") or "")
            supply_at = str(info.get("resolved_at") or "")
            if supply_digest:
                image_ref = f"{image.split('@', 1)[0]}@{supply_digest}"
                supplychainmod.record_resolution(_question_id(question), image,
                                                 info)
        except supplychainmod.TagDriftError as exc:
            raise JudgeError(f"判卷拒判（供应链身份漂移，fail-closed）：{exc}") from exc
        except supplychainmod.SupplyChainError:
            pass                            # 缺身份：不冒充——读数侧会点数（invalid）
    nodes = [str(n) for n in (spec.get("fail_to_pass") or [])]
    if not nodes:
        raise JudgeError("判据 nodes_pass 缺 fail_to_pass 节点清单")
    p2p_nodes = [str(n) for n in (spec.get("pass_to_pass") or [])]
    # 批⑮b63：**节点匹配方向**（卷面 `[question.judge].match`；缺省 exact＝
    # 逐字匹配，**现状逐字节不变**；`prefix`＝前缀回退路：截断 id 当真实
    # 测试节点的前缀，唯一命中（唯一函数组）才判，歧义判 not_found）。
    match = str(spec.get(MATCH_MODE_KEY) or MATCH_MODE_EXACT).strip()
    if match not in MATCH_MODES:
        raise JudgeError("卷面 match 取值不在闭集内：%r（闭集 %s）"
                         % (match, MATCH_MODES))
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
        "image_digest": supply_digest, "image_digest_at": supply_at,
        "host": host, "container": container, "work_dir": DOCKER_REPO_DIR,
        "nodes": [], "pass_to_pass": [], "p2p_failed": [],
        "passed": 0, "failed": 0, "errored": 0, "total": 0,
        "patch_applied": False, "patch_error": "", "test_patch_applied": False,
        "test_files_reset": [], "test_files_reset_failed": [],
        "node_timeout": node_to, "wall_timeout": wall, "reason": "",
        "failure_class": "",
        # 批㊷ G6：**整体墙钟耗尽**的事实标注（键名＝"wall_clock_timed_out"，
        # **永远在场**；缺省＝没耗尽）。各墙钟出口按它标 True。
        WALL_CLOCK_TIMEOUT_KEY: False,
        "env_prelude": prelude, "conda_layout": default_conda_layout(),
        # 容器网络路投影（用户裁定 2026-12-04）：只记路，不改判卷语义；
        # 成绩行 network_route 列的读数源（版本时间线数据集溯源用）。
        "network_route": netpolicy.network_route("judge"),
    }

    with tempfile.TemporaryDirectory(prefix="sih-judge-docker-") as td:
        tmp = Path(td)
        worker_file: Path | None = None
        worker_patch_text = ""
        if patch_path:
            worker_file = Path(patch_path)
            if not worker_file.is_file():
                raise JudgeError(f"补丁件不在场：{worker_file}")
            worker_patch_text = worker_file.read_text(encoding="utf-8",
                                                     errors="replace")
        elif patch_text and patch_text.strip():
            worker_file = tmp / "worker.diff"
            worker_file.write_text(patch_text, encoding="utf-8")
            worker_patch_text = patch_text
        # 批㉝③：工人补丁的**归因素材**（动过的文件／文件词干／删掉的符号）——
        # 收集崩若归因于它 → 改判真判（模型的错不许被「收集类」放过）。
        attrib = patch_attribution(worker_patch_text)
        test_file = tmp / "test.patch"
        test_file.write_text(test_patch, encoding="utf-8")

        # 可重入：同名容器先拆（上一局崩了留下的活容器不挡道，也不堆野容器）。
        # 容器网络政策（用户裁定 2026-12-04）：判卷容器统一注入 proxy/pip env
        # （政策件缺件/坏形＝fail-closed 拒判——不静默回直连慢路）；
        # `docker exec` 继承容器 env，跑测命令零改动。
        _docker(["rm", "--force", container], timeout=120)
        created = _docker(["run", "-d",
                           *netpolicy.docker_run_env_args("judge"),
                           "--name", container, image_ref,
                           "sleep", "infinity"], timeout=300)
        if created["returncode"] != 0:
            # 批㉝②：起容器失败＝**判卷压根没发生**——出**带分类标签的成绩行**，
            # 不再只留一行异常（机器分不出「判卷没发生」与「题没做对」）。
            # 机器故障探针先判（daemon 不通／docker 客户端层失败码 → 机器故障）；
            # 探针不命中 → 册子 `[preflight].container_start` 的条目（环境类：
            # 镜像不在／起容器失败）。
            fault, why = machine_fault(created)
            tail = (created["output"] or "").strip()[-400:]
            fspec = load_failure_class_spec()
            pre = (fspec.get("preflight") or {}).get("container_start") or {}
            out["verdict"] = "fail"
            if fault:
                out["reason"] = _machine_reason_body(fspec, str(why or ""))
                return _stamp_failure_class(
                    out, fspec,
                    str((fspec.get("machine") or {}).get("class") or ""))
            note = str(pre.get("note") or "")
            out["reason"] = (f"{note}：{tail}" if note else tail)[:500]
            return _stamp_failure_class(out, fspec, str(pre.get("class") or ""))
        try:
            # 批㉕：容器起来后**探一次** conda 装在哪（官方路径优先，其次
            # /opt/conda）——探到的布局一路带下去（逐节点路／官方命令路同款）。
            # 同名容器刚被拆了重起 → 旧探测结果作废（现探现铺软链）。
            forget_conda_layout(container)
            conda = probe_container_conda(container)
            out["conda_layout"] = dict(conda)
            if worker_file is not None:
                applied = _docker_apply_patch(container, worker_file,
                                              _DOCKER_WORKER_PATCH, precheck=True)
                out["patch_applied"] = applied["applied"]
                out["patch_error"] = applied["error"]
                if applied.get("sha256"):
                    out["judge_patch_sha256"] = applied["sha256"]
                if not applied["applied"]:
                    # 批㉛：补丁这一步死在**docker 这一层**（容器没了／daemon
                    # 报错）＝机器故障，不是「没交卷」——如实记，不算模型头上。
                    if applied.get("machine_fault"):
                        fspec0 = load_failure_class_spec()
                        mclass = str((fspec0.get("machine") or {}).get("class") or "")
                        out["reason"] = _machine_reason_body(
                            fspec0, str(applied.get("machine_reason") or ""))
                        return _stamp_failure_class(out, fspec0, mclass)
                    # bench-feedback-fix：补丁打不上（预演拦下，或应用时才发现）
                    # ＝**结构化前置事实**（覆盖类走册子 [coverage].structural 的
                    # patch_apply_error），**不落残差类 not_found**——判卷没发生，
                    # 不计「验收节点没过」，不起测；理由仍带「补丁打不上」原话。
                    where = "预演" if applied.get("precheck_failed") else "应用"
                    out["verdict"] = "fail"
                    out["failure_class"] = ""
                    out["coverage_structural"] = STRUCTURAL_PATCH_APPLY_ERROR
                    out["reason"] = f"补丁打不上（{where}）：{applied['error']}"[:500]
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
                # 批㉝②：官方测试补丁打不上＝**判卷没发生**（基座与卷面不符，
                # 不是题没做对）——出**带分类标签的成绩行**，不留异常行。
                # 真因是机器故障（容器中途死了／daemon 报错）→ 机器故障类。
                fspec = load_failure_class_spec()
                pre = (fspec.get("preflight") or {}).get("test_patch") or {}
                out["verdict"] = "fail"
                if test_applied.get("machine_fault"):
                    out["reason"] = _machine_reason_body(
                        fspec, str(test_applied.get("machine_reason") or ""))
                    return _stamp_failure_class(
                        out, fspec,
                        str((fspec.get("machine") or {}).get("class") or ""))
                note = str(pre.get("note") or "")
                detail = str(test_applied.get("error") or "")[:400]
                out["reason"] = (f"{note}：{detail}" if note else detail)[:500]
                return _stamp_failure_class(out, fspec, str(pre.get("class") or ""))

            if official_cmd:
                # 批⑰：卷面带官方跑测命令 → **整模块跑一次**官方命令，再逐节点判
                # （激活序 ＋ cd /testbed ＋ 命令原文；输出逐节点解析）。
                left = deadline - time.monotonic()
                if left <= 0:
                    out["verdict"] = "fail"
                    # 批㊷ G6：整体墙钟耗尽＝**机器故障**（判卷压根没发生完，
                    # 不是「题没做对」）——**照既有机器故障语义挂**：分类名与原话
                    # 前缀现读册子（`[machine] 机器故障：…`），**不新开类、不改
                    # 顺序**；文案原文「整体墙钟耗尽（…）」逐字保留。
                    out[WALL_CLOCK_TIMEOUT_KEY] = True
                    out["reason"] = "整体墙钟耗尽（未跑官方命令）"
                    out["judge_mode"] = "official-cmd"
                    out["official_cmd"] = official_cmd
                    fspec = load_failure_class_spec()
                    out["reason"] = _machine_reason_body(fspec, out["reason"])
                    return _stamp_failure_class(
                        out, fspec,
                        str((fspec.get("machine") or {}).get("class") or ""))
                cmd_out = _judge_docker_by_official_cmd(
                    container, official_cmd, nodes, p2p_nodes,
                    timeout=int(max(1, left)), prelude=prelude, conda=conda,
                    patch_attrib=attrib, match=match)
                out.update({k: v for k, v in cmd_out.items()
                            if k not in ("form", "container")})
                if bool(cmd_out.get("command_timed_out")):
                    # 批㊷ G6：官方命令那趟 exec 的墙钟**就是剩余的整体墙钟**
                    # ——它被杀＝整体墙钟耗尽。分类**照既有探针**（机器故障探针
                    # 已经把它归进 machine）——这里只补事实标注，不重复归类。
                    out[WALL_CLOCK_TIMEOUT_KEY] = True
                return out

            rows: list[dict] = []
            # 批㉛返工：**这一局此前是否有节点出了结果**（判据②的信号——逐节点路
            # 累积；官方命令路是「本次输出里已有结果行」）。
            prior_results = False
            for node in nodes:
                left = deadline - time.monotonic()
                if left <= 0:
                    # 批㊷ G6：整体墙钟耗尽＝**机器故障**——照既有探针的挂法
                    # （节点行带 `machine_fault` 标记 → 分类器照旧把它归机器
                    # 故障、不计「验收节点没过」；真判优先的次序照旧不动）。
                    # 文案原文「整体墙钟耗尽（未跑）」逐字保留。
                    out[WALL_CLOCK_TIMEOUT_KEY] = True
                    rows.append({"node": node, "returncode": -1, "status": "error",
                                 "timed_out": True,
                                 "summary": ["整体墙钟耗尽（未跑）"], "output": "",
                                 "failure_excerpt": "",
                                 "machine_fault": True,
                                 "machine_reason": "整体墙钟耗尽（未跑）"})
                    continue
                rows.append(_docker_run_node(container, node,
                                             timeout=int(min(node_to, max(1, left))),
                                             prelude=prelude, conda=conda,
                                             prior_results=prior_results))
                # 批㉛返工：**这一局此前是否有节点出了结果**（判据②的信号——
                # 逐节点路累积；官方命令路是「本次输出里已有结果行」）。
                if str(rows[-1].get("status") or "") in ("passed", "failed",
                                                        "skipped"):
                    prior_results = True
            out["nodes"] = rows

            p2p_rows: list[dict] = []
            if rows and all(int(r["returncode"]) == 0 for r in rows):
                # 官方口径：F2P 全过才谈回归没坏（PASS_TO_PASS）。
                for node in p2p_nodes:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        # 批㊷ G6：同上——回归节点撞上整体墙钟＝机器故障。
                        out[WALL_CLOCK_TIMEOUT_KEY] = True
                        p2p_rows.append({"node": node, "returncode": -1,
                                         "status": "error", "timed_out": True,
                                         "summary": ["整体墙钟耗尽（未跑）"],
                                         "output": "", "failure_excerpt": "",
                                         "machine_fault": True,
                                         "machine_reason": "整体墙钟耗尽（未跑）"})
                        continue
                    # 批㉛返工·场景三：**回归节点那一次 exec 也接同一套探针**
                    # （不另写一份）——回归节点死在机器上 → 机器故障，不是「回归
                    # 节点没过」。
                    p2p_rows.append(_docker_run_node(
                        container, node, timeout=int(min(node_to, max(1, left))),
                        prelude=prelude, conda=conda,
                        prior_results=prior_results))
            out["pass_to_pass"] = p2p_rows
            out["p2p_failed"] = [r["node"] for r in p2p_rows
                                 if int(r["returncode"]) != 0]

            f2p_failed = [r["node"] for r in rows if int(r["returncode"]) != 0]
            # 批㉝④：被跳过的节点**不计「过」**（与本地路同款口径：跳过＝那个
            # 节点压根没被验，不算过）。
            skipped_rows = [r for r in rows if str(r.get("status")) == "skipped"]
            out["passed"] = sum(1 for r in rows if str(r.get("status")) == "passed")
            out["skipped"] = len(skipped_rows)
            out["failed"] = sum(1 for r in rows if r["status"] == "failed")
            out["errored"] = sum(1 for r in rows if r["status"] == "error")
            out["total"] = len(rows)
            # 批㉗补：逐节点路的失败分类（**逐节点路是「一个节点一次 exec」——
            # 每次执行的真实输出要留给分类器看**：环境类的现场就在那次的 stderr
            # 里——conda 环境名不存在／activate 文件不在／模块导不进来）。
            # 结构优先：**error 不算「节点跑到了」**（与本地逐节点路同款——逐节点
            # 路的 error＝「pytest 压根没跑起来／收集崩」那类，不是真判）。
            #
            # **批㉛返工·场景三**：**回归节点那几行也进分类器**——机器故障发生在
            # 回归节点上时，整局该判机器故障（原来只记「回归节点没过」）。
            fspec = load_failure_class_spec()
            all_rows = list(rows) + list(p2p_rows)
            outputs = [str(r.get("output") or "") for r in all_rows]
            classes = classify_judge_failure(all_rows, "\n".join(outputs), fspec,
                                             ran_statuses=("passed", "failed",
                                                           "skipped"),
                                             patch_attrib=attrib)
            for row in all_rows:
                row["failure_class"] = classes["nodes"].get(
                    str(row.get("node") or ""), fspec["catch_all"])
            out["failure_class"] = classes["class"]
            # 「验收节点没过」只数**算数**的类——环境类与收集类＝判卷没发生，不计
            # （与官方命令路同形）。
            counted = [r for r in rows if int(r["returncode"]) != 0
                       and fspec["counts_as_failed"].get(
                           str(r.get("failure_class")), True)]
            uncounted = [r for r in rows if int(r["returncode"]) != 0
                         and not fspec["counts_as_failed"].get(
                             str(r.get("failure_class")), True)]
            if f2p_failed:
                out["verdict"] = "fail"
                if counted:
                    body = "验收节点没过：" + "；".join(
                        f"{r['node']}={r['status']}" for r in counted)[:500]
                    if uncounted:
                        body += (f"（另 {len(uncounted)} 个节点属非验收类"
                                 f"（{uncounted[0].get('failure_class')}），"
                                 f"不计）")[:500]
                else:
                    # 环境类／收集类／**机器故障（批㉛）**：**判卷没发生**——不是
                    # 「验收节点没过」；原话走分类各自的说法（机器故障走册子里的
                    # 前缀「机器故障：<原因>｜<原文摘录>」，标签现读册子）。
                    body = ""
            elif out["p2p_failed"]:
                out["verdict"] = "fail"
                body = "回归节点没过：" + "；".join(out["p2p_failed"])[:500]
            else:
                out["verdict"] = "pass"
                body = "验收节点全过"
            if skipped_rows:
                body += f"（另 {len(skipped_rows)} 个节点被跳过，不计过）"[:500]
            # 批㉗补：reason 带分类（成绩行 reason 是分类的唯一载体——机器按
            # 前缀分桶）。
            out["reason"] = _class_reason(fspec, classes["class"],
                                          classes["detail"], body)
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
            # 批㊷ G6：两臂任一撞上整体墙钟＝本自验的墙钟耗尽（**键永远
            # 在场**；两臂的明细里也各带一份）。
            WALL_CLOCK_TIMEOUT_KEY: bool(
                wall_clock_timed_out(gold_out) or wall_clock_timed_out(nopatch_out)),
            "gold": gold_out, "nopatch": nopatch_out}
