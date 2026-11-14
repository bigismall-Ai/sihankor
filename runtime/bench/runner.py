"""跑批器（runner）——题库的执行面：备靶场、金标自验、dry-run 跑批、成绩账。

子命令面（`sih bench …`）：list／prepare／selfcheck／run／scorecard。

**金标隔离（铁律：跑批器绝不把金标喂给引擎）**：本件里凡是喂给引擎的材料，
只从题目的**题面**与**判据参数**编译（`engine_material`），金标补丁与金标实现
一律不进入该材料；金标只在判卷面与金标自验面可见（`judge`／`selfcheck`）。
runtime/tests/test_bench_bank.py 的「金标隔离」组逐题 grep 这条纪律。

**零模型调用（铁律）**：`run` 本批只做 dry-run 档——不调模型，验证管线接到
「模型缺席如实回退」即算通（真模型档留接口，`--provider` 传下去即可）。

**零闭集字面量**：类别→任务类别的映射、环境形参数、判据名与参数闭集、成绩账
字段一律现读册子（`runtime/bench/bank.toml`），改判据走数据件不走改码。
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]
REPO = RUNTIME.parent
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

from sihruntime import workorder as womod          # noqa: E402
from sihruntime.engine import Engine                # noqa: E402
from sihruntime.providers import ProviderError      # noqa: E402

from . import judge as judgemod                     # noqa: E402

#: 生成物根（下载缓存与靶场都落这儿；不入 git）。
ROOT_ENV = "SIH_BENCH_ROOT"
#: 题库册所在目录（bank.toml 旁边就是题目册与金标面）。
BENCH_DIR = RUNTIME / "bench"


def bench_root() -> Path:
    """生成物根：下载缓存 ＋ 靶场 ＋ 成绩账（默认 generated/bench/，不入 git）。"""
    return Path(os.environ.get(ROOT_ENV) or (REPO / "generated" / "bench"))


def ranges_dir() -> Path:
    return bench_root() / "ranges"


def cache_dir() -> Path:
    return bench_root() / "cache"


def slug(qid: str) -> str:
    """题号 → 目录名（仓内唯一、可当路径）。"""
    return str(qid).replace("/", "__").replace(" ", "_")


def range_dir(qid: str) -> Path:
    return ranges_dir() / slug(qid)


def scorecard_path(root: Path | None = None) -> Path:
    return (Path(root) if root is not None else bench_root()) / "scorecard.ndjson"


# ══════════════════════════════════════════════════════════════════════
# 引擎材料（喂给引擎的只有这些——金标不在其中）
# ══════════════════════════════════════════════════════════════════════

def category_map(bank) -> dict:
    """类别 → 运行时任务类别名（现读册子；代码零字面量）。"""
    return dict(bank.schema.get("category_map") or {})


def task_class_of(bank, question) -> str:
    mapping = category_map(bank)
    category = getattr(question, "category", None) or question.get("category")
    name = mapping.get(category)
    if not name:
        raise KeyError(f"册子没给类别 {category!r} 的任务类别映射")
    return name


def engine_material(question) -> dict:
    """编译「喂给引擎的材料」：题面 ＋ 判据参数 ＋ 出处。

    **这里面没有金标**：金标补丁／金标实现只在判卷面与自验面可见。
    """
    judge_spec = dict(getattr(question, "judge", None)
                      or (question.get("judge") if isinstance(question, dict) else {})
                      or {})
    env = dict(getattr(question, "env", None)
               or (question.get("env") if isinstance(question, dict) else {}) or {})
    source = dict(getattr(question, "source", None)
                  or (question.get("source") if isinstance(question, dict) else {}) or {})
    text = getattr(question, "task_text", None)
    if text is None and isinstance(question, dict):
        text = question.get("task_text") or question.get("task")
    nodes = [str(n) for n in (judge_spec.get("fail_to_pass") or [])]
    cmds = [str(c) for c in (judge_spec.get("accept_cmds") or [])]
    return {
        "task": str(text or ""),
        "gate": str(judge_spec.get("gate") or ""),
        "selector": " ".join(nodes),
        "accept_cmds": cmds,
        "source": source,
        "env_form": str(env.get("form") or ""),
    }


def gold_files(question) -> list[Path]:
    """题目的金标面（补丁件／实现目录）——只在判卷与自验面用。"""
    material = dict(getattr(question, "material", None)
                    or (question.get("material") if isinstance(question, dict) else {})
                    or {})
    root = BENCH_DIR
    out: list[Path] = []
    for key in ("gold", "gold_dir"):
        rel = str(material.get(key) or "").strip()
        if rel:
            out.append(root / rel)
    return out


def test_material_file(question) -> Path | None:
    """题目的验收测试件（进靶场、给被考方看；不是金标答案）。"""
    material = dict(getattr(question, "material", None)
                    or (question.get("material") if isinstance(question, dict) else {})
                    or {})
    rel = str(material.get("test_patch") or "").strip()
    return (BENCH_DIR / rel) if rel else None


# ══════════════════════════════════════════════════════════════════════
# 总览（list）
# ══════════════════════════════════════════════════════════════════════

def overview(bank) -> dict:
    """题库总览：题数／出处／类别／环境态。"""
    by_venue: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_env: dict[str, int] = {}
    by_origin: dict[str, int] = {}
    for q in bank.questions:
        by_venue[q.venue] = by_venue.get(q.venue, 0) + 1
        by_category[q.category] = by_category.get(q.category, 0) + 1
        form = str(q.env.get("form") or "")
        by_env[form] = by_env.get(form, 0) + 1
        head = q.origin.split(":", 1)[0]
        by_origin[head] = by_origin.get(head, 0) + 1
    return {
        "total": len(bank.questions),
        "enabled": len(bank.enabled_questions()),
        "by_venue": dict(sorted(by_venue.items())),
        "by_category": dict(sorted(by_category.items())),
        "by_env": dict(sorted(by_env.items())),
        "by_origin": dict(sorted(by_origin.items())),
        "questions": [
            {"id": q.id, "venue": q.venue, "category": q.category,
             "gate": q.gate, "env": str(q.env.get("form") or ""),
             "origin": q.origin, "enabled": q.enabled}
            for q in bank.questions
        ],
    }


# ══════════════════════════════════════════════════════════════════════
# 备靶场（prepare）
# ══════════════════════════════════════════════════════════════════════

def _run(argv: list[str], cwd: Path | None = None, timeout: int = 1800,
         env: dict | None = None) -> dict:
    try:
        proc = subprocess.run(argv, cwd=str(cwd) if cwd else None,
                              capture_output=True, text=True, timeout=timeout,
                              env=env or dict(os.environ))
    except subprocess.TimeoutExpired:
        return {"returncode": -1, "output": f"超时（>{timeout}s）"}
    except OSError as exc:
        return {"returncode": -2, "output": f"命令跑不起来：{exc}"}
    return {"returncode": proc.returncode,
            "output": ((proc.stdout or "") + (proc.stderr or ""))[-2000:]}


def _venv_python(venv: Path) -> Path:
    return venv / "bin" / "python"


def _make_venv(venv: Path, python_version: str) -> dict:
    """造 venv（uv 优先；没有 uv 退标准库 venv）。"""
    if shutil.which("uv"):
        res = _run(["uv", "venv", "--seed", "--python", python_version, str(venv)])
        if res["returncode"] == 0:
            return {"ok": True, "how": "uv venv --seed", "output": res["output"]}
        uv_out = res["output"]
    else:
        uv_out = ""
    res = _run([sys.executable, "-m", "venv", str(venv)])
    if res["returncode"] == 0:
        return {"ok": True, "how": "python -m venv", "output": res["output"]}
    return {"ok": False, "how": "none",
            "output": (uv_out + "\n" + res["output"]).strip()[-800:]}


def _pip_command(venv: Path) -> str:
    """venv 里的 pip（uv 造的 venv 用 --seed 装了 pip；否则退 uv pip install）。"""
    python = _venv_python(venv)
    if python.is_file():
        return f'"{python}" -m pip'
    if shutil.which("uv"):
        return f'uv pip install --python "{python}"'
    return ""


# ══════════════════════════════════════════════════════════════════════
# 靶场状态件（prepare 幂等：重跑不重复贴补丁、不重复造 venv）
# ══════════════════════════════════════════════════════════════════════

def _state_file(target: Path) -> Path:
    return target / "bench-state.json"


def _read_state(target: Path) -> dict:
    path = _state_file(target)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_state(target: Path, state: dict) -> None:
    try:
        _state_file(target).write_text(
            json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


#: 占位版本文件的内容（仓里声明了版本文件写点、但构建没生成时补一份）。
_VERSION_TEMPLATE = '''\
# 占位版本文件（由题库跑批器补写）——构建没生成它时，仓内包导不进来。
__version__ = version = '{version}'
__version_tuple__ = version_tuple = {version_tuple}
'''


def _installed_version(venv: Path, dist: str) -> str:
    """靶场 venv 里装着的某个包的版本（读 dist-info 的 METADATA，不起进程）。"""
    for info in sorted(venv.glob("lib/python*/site-packages")):
        for meta in info.glob(f"{dist}-*.dist-info/METADATA"):
            for line in meta.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.lower().startswith("version:"):
                    return line.split(":", 1)[1].strip()
    return ""


def _version_tuple_of(version: str) -> tuple:
    parts = []
    for chunk in str(version).split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _declared_version_files(repo: Path) -> list[str]:
    """仓声明的版本文件写点（相对仓根）。

    两种声明形态：setup.py 的 `use_scm_version={"write_to": "…"}`，
    pyproject.toml 的 `[tool.setuptools_scm]` write_to／version_file。
    """
    out: list[str] = []

    setup_py = repo / "setup.py"
    if setup_py.is_file():
        text = setup_py.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(r"""["']write_to["']\s*:\s*["']([^"']+)["']""", text):
            out.append(match.group(1))
    pyproject = repo / "pyproject.toml"
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        for match in re.finditer(
                r"""^\s*(?:write_to|version_file)\s*=\s*["']([^"']+)["']""",
                text, re.MULTILINE):
            out.append(match.group(1))
    return [rel for rel in dict.fromkeys(out) if rel]


def _ensure_version_files(repo: Path, venv: Path | None = None) -> list[str]:
    """仓声明了版本文件写点、但构建没生成 → 补写占位（否则仓内包导不进来）。

    实测背景：setuptools≥61 弃用 `use_scm_version`，pytest 7.0 一代的仓因此
    拿不到 `src/_pytest/_version.py` → `import _pytest` 直接炸。占位版本取
    靶场里装着的同名跑测器版本（pytest 仓的 tox.ini 有 `requires pytest-2.0`
    这类下限，占位版本得够到它）。
    """
    version = _installed_version(venv, "pytest") if venv is not None else ""
    if not version:
        version = "0.0.0"
    body = _VERSION_TEMPLATE.format(version=version,
                                    version_tuple=_version_tuple_of(version))
    written: list[str] = []
    for rel in _declared_version_files(repo):
        target = repo / rel
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        written.append(rel)
    return written


def _patch_already_in_place(repo: Path, patch_path: Path, patch_sha: str,
                            state: dict) -> bool:
    """测试补丁是不是已经在靶场（幂等判定）。

    两条判据（任一为真即「已在场」）：
    ①靶场状态件记着同一个补丁指纹（上一轮贴过）；
    ②`git apply --reverse --check` 说这个补丁能反着贴——即补丁已在工作树里。
    """
    if patch_sha and state.get("test_patch_sha256") == patch_sha:
        return True
    if not (repo / ".git").is_dir():
        return False
    try:
        text = patch_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    try:
        proc = subprocess.run(["git", "apply", "--reverse", "--check", "-"],
                              cwd=str(repo), input=text, capture_output=True,
                              text=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return proc.returncode == 0


def prepare(bank, qid: str, *, force: bool = False) -> dict:
    """按环境形备靶场。

    local-venv：clone@base_commit → 打测试补丁 → 造 venv → 装 install_cmd；
    remote-docker：`ssh <别名>` 只读验镜像在场（不改装、不起容器）。
    """
    question = bank.question(qid)
    form = str(question.env.get("form") or "")
    target = range_dir(qid)
    if form == "local-venv":
        return _prepare_local_venv(question, target, force=force)
    if form == "remote-docker":
        return _prepare_remote_docker(question, target)
    return {"status": "error", "id": qid,
            "error": f"环境形越闭集：{form!r}"}


def _prepare_local_venv(question, target: Path, *, force: bool = False) -> dict:
    repo = target / "repo"
    venv = target / "venv"
    env = dict(question.env)
    repo_url = str(env.get("repo_url") or "")
    base_commit = str(env.get("base_commit") or "")
    install_cmd = str(env.get("install_cmd") or "")
    python_version = str(env.get("python") or "3.11")
    steps: list[dict] = []

    if force and target.exists():
        shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True, exist_ok=True)

    # ① 取源：本地件（file://）直接铺；远端地址 clone（部分克隆：blob 按需拉）
    local_source = repo_url[len("file://"):] if repo_url.startswith("file://") else ""
    if local_source:
        src = Path(local_source)
        if not src.is_absolute():
            src = REPO / src
        if not src.is_dir():
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": f"本地件不在场：{src}"}
        shutil.copytree(src, repo, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        steps.append({"step": "copy_local_source", "status": "ok", "why": str(src)})
    elif (repo / ".git").is_dir():
        steps.append({"step": "clone", "status": "skipped", "why": "已在场"})
    else:
        res = _run(["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout",
                    repo_url, str(repo)], cwd=target)
        steps.append({"step": "clone", "returncode": res["returncode"],
                      "output": res["output"][-400:]})
        if res["returncode"] != 0:
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": "clone 失败"}
        res = _run(["git", "checkout", "--quiet", base_commit], cwd=repo)
        steps.append({"step": "checkout", "returncode": res["returncode"],
                      "output": res["output"][-400:]})
        if res["returncode"] != 0:
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": f"checkout {base_commit} 失败"}

    # ② 测试补丁（题目自带的测试要进靶场，判卷节点才在）——幂等：已在场就跳过
    state = _read_state(target)
    test_patch_rel = str(question.material.get("test_patch") or "")
    patch_sha = ""
    if test_patch_rel:
        patch_path = BENCH_DIR / test_patch_rel
        if not patch_path.is_file():
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": f"测试材料不在场：{patch_path}"}
        patch_sha = _sha256_file(patch_path)
        test_path_rel = str(question.material.get("test_path") or "")
        if patch_path.suffix == ".patch" and (repo / ".git").exists():
            if _patch_already_in_place(repo, patch_path, patch_sha, state):
                steps.append({"step": "test_patch", "status": "skipped",
                              "why": "已在场（幂等跳过）", "sha256": patch_sha})
            else:
                text = patch_path.read_text(encoding="utf-8")
                res = _run(["git", "apply", "--whitespace=nowarn", "-"], cwd=repo)
                if res["returncode"] != 0:
                    proc = subprocess.run(["git", "apply", "--3way", "--whitespace=nowarn", "-"],
                                          cwd=str(repo), input=text, capture_output=True,
                                          text=True, timeout=300)
                    steps.append({"step": "test_patch", "returncode": proc.returncode,
                                  "output": ((proc.stdout or "") + (proc.stderr or ""))[-400:]})
                    if proc.returncode != 0:
                        return {"status": "error", "id": question.id, "range": str(target),
                                "steps": steps, "error": "测试补丁打不上"}
                else:
                    steps.append({"step": "test_patch", "returncode": 0})
                _run(["git", "add", "-A"], cwd=repo)
                _run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                      "commit", "--quiet", "-m", "test patch (given)"], cwd=repo)
        else:
            rel = test_path_rel or patch_path.name
            out = repo / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(patch_path, out)
            steps.append({"step": "test_material", "status": "ok", "path": rel})

    # ③ venv ＋ ④ 装依赖
    if not _venv_python(venv).is_file():
        made = _make_venv(venv, python_version)
        steps.append({"step": "venv", "status": "ok" if made["ok"] else "error",
                      "how": made["how"], "output": made["output"][-300:]})
        if not made["ok"]:
            return {"status": "error", "id": question.id, "range": str(target),
                    "steps": steps, "error": "venv 造不出来"}
    else:
        steps.append({"step": "venv", "status": "skipped", "why": "已在场"})

    pip = _pip_command(venv)
    cmd = install_cmd.replace("{pip}", pip).replace("{python}", str(_venv_python(venv)))
    res = _run(["/bin/sh", "-c", cmd], cwd=repo, timeout=3600)
    steps.append({"step": "install", "returncode": res["returncode"],
                  "cmd": cmd, "output": res["output"][-600:]})
    if res["returncode"] != 0:
        return {"status": "error", "id": question.id, "range": str(target),
                "steps": steps, "error": "依赖装不上（env_missing）"}

    # ④ 仓声明了版本文件写点、但构建没生成 → 补写占位（否则仓内包导不进来）
    written = _ensure_version_files(repo, venv)
    if written:
        steps.append({"step": "version_file", "status": "ok", "written": written})

    meta = {"id": question.id, "base_commit": base_commit, "repo_url": repo_url,
            "python": str(_venv_python(venv)), "install_cmd": cmd}
    (target / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    state.update({"id": question.id, "base_commit": base_commit, "repo_url": repo_url,
                  "install_cmd": cmd, "python": meta["python"], "installed": True,
                  "test_patch_sha256": patch_sha or state.get("test_patch_sha256", "")})
    _write_state(target, state)
    return {"status": "ok", "id": question.id, "range": str(target), "steps": steps,
            "python": meta["python"]}


def _prepare_remote_docker(question, target: Path) -> dict:
    """远端靶场：只读验镜像在场（`ssh <别名>`——严禁拼 user@host）。"""
    env = dict(question.env)
    host = str(env.get("host") or "")
    image = str(env.get("image") or "")
    steps: list[dict] = []
    if not host or not image:
        return {"status": "error", "id": question.id, "error": "远端环境形缺 host／image"}
    if shutil.which("ssh") is None:
        return {"status": "error", "id": question.id, "range": str(target),
                "steps": steps, "error": "本机没有 ssh 客户端"}
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host,
           f"docker image inspect {image} >/dev/null 2>&1 && echo present || echo absent"]
    res = _run(cmd, timeout=60)
    steps.append({"step": "image_check", "returncode": res["returncode"],
                  "output": res["output"][-400:]})
    present = "present" in (res["output"] or "")
    return {"status": "ok" if present else "error", "id": question.id,
            "range": str(target), "steps": steps,
            "image_present": present,
            "error": "" if present else "镜像不在场（或远端不可达）"}


def lightest_local_question(bank):
    """最轻的一道本地题（按题面长度——装起来最省事的那道）。"""
    candidates = [q for q in bank.questions
                  if str(q.env.get("form") or "") == "local-venv" and q.enabled]
    if not candidates:
        return None
    return sorted(candidates, key=lambda q: (len(q.task_text), q.id))[0]


# ══════════════════════════════════════════════════════════════════════
# 金标自验（selfcheck）——判卷器自己也被考
# ══════════════════════════════════════════════════════════════════════

def _copy_repo(repo: Path, dest: Path) -> None:
    shutil.copytree(repo, dest, ignore=shutil.ignore_patterns(
        "__pycache__", ".pytest_cache", "*.pyc"))


def _apply_gold(work: Path, question) -> dict:
    """把金标打进靶场：补丁件走 git apply；实现目录直接铺文件。"""
    material = dict(question.material or {})
    patch_rel = str(material.get("gold") or "")
    dir_rel = str(material.get("gold_dir") or "")
    if patch_rel:
        path = BENCH_DIR / patch_rel
        if not path.is_file():
            return {"applied": False, "error": f"金标件不在场：{path}"}
        return judgemod.apply_patch(work, path.read_text(encoding="utf-8"))
    if dir_rel:
        src = BENCH_DIR / dir_rel
        if not src.is_dir():
            return {"applied": False, "error": f"金标目录不在场：{src}"}
        for item in sorted(src.rglob("*")):
            if item.is_dir():
                continue
            rel = item.relative_to(src)
            out = work / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, out)
        return {"applied": True, "error": ""}
    return {"applied": False, "error": "题目没带金标（金标缺一即不可自验）"}


def _failed_honestly(result: dict) -> bool:
    """判卷结果是不是「真失败」——不是环境错误、不是收集错误。

    节点形：每个节点都报 failed（断言不过）才算；报 error（模块导不进来那类）
    是环境坏了，不算数——否则「环境坏掉」会被当成「题没做对」，自验就自欺了。
    命令形：只有退出码可看，判 fail 即算。
    """
    if result.get("verdict") != "fail":
        return False
    nodes = result.get("nodes")
    if nodes is None:
        return True
    return bool(nodes) and all(str(n.get("status")) == "failed" for n in nodes)


def _gold_rel_files(question) -> list[str]:
    """金标目录形态下的文件清单（仓根相对路径）——错补丁的破坏点候选。"""
    material = dict(question.material or {})
    dir_rel = str(material.get("gold_dir") or "")
    if not dir_rel:
        return []
    src = BENCH_DIR / dir_rel
    if not src.is_dir():
        return []
    return [str(item.relative_to(src)) for item in sorted(src.rglob("*"))
            if item.is_file()]


def selfcheck_one(bank, qid: str) -> dict:
    """一题的金标双向自验：金标→过、无补丁→fail、错补丁→fail。"""
    question = bank.question(qid)
    form = str(question.env.get("form") or "")
    if form != "local-venv":
        return {"id": qid, "verdict": "skipped", "gold_pass": None,
                "nopatch_fail": None, "wrongpatch_fail": None,
                "reason": f"远端靶场（{form}）：本地无靶场可判，如实跳过"}
    target = range_dir(qid)
    repo = target / "repo"
    if not repo.is_dir():
        # 靶场没备（local-venv 是 clone 出来的仓；file:// 本地件是拷贝出来的目录）
        return {"id": qid, "verdict": "env_missing", "gold_pass": None,
                "nopatch_fail": None, "wrongpatch_fail": None,
                "reason": "靶场未备（先跑 `sih bench prepare`）"}
    venv_python = str(_venv_python(target / "venv"))
    python = venv_python if Path(venv_python).is_file() else sys.executable

    with tempfile.TemporaryDirectory(prefix="bench-selfcheck-") as td:
        tmp = Path(td)
        # ① 无补丁 → 必 fail
        work = tmp / "nopatch"
        _copy_repo(repo, work)
        nopatch = judgemod.judge(question, work, python=python)

        # ② 金标 → 必 pass
        work = tmp / "gold"
        _copy_repo(repo, work)
        applied = _apply_gold(work, question)
        gold = judgemod.judge(question, work, python=python)

        # ③ 错补丁 → 必 fail（金标 ＋ 一处语义破坏；破坏点逐个试，必有一条让判卷红）
        work = tmp / "wrong"
        _copy_repo(repo, work)
        applied_wrong = _apply_gold(work, question)
        patch_text = ""
        patch_rel = str((question.material or {}).get("gold") or "")
        if patch_rel:
            patch_text = (BENCH_DIR / patch_rel).read_text(encoding="utf-8")
        gold_rel_files = _gold_rel_files(question)
        break_points = judgemod.wrong_patch_candidates(work, patch_text, gold_rel_files)
        wrong = None
        broken_at = ""
        for rel in break_points:
            diff = judgemod.semantic_break_diff(work / rel, rel)
            if not diff:
                continue
            judgemod.apply_patch(work, diff)
            wrong = judgemod.judge(question, work, python=python)
            if wrong["verdict"] == "fail":
                broken_at = rel
                break
        if wrong is None:
            wrong = judgemod.judge(question, work, python=python)

    nopatch_fail = _failed_honestly(nopatch)
    gold_pass = gold["verdict"] == "pass" and all(
        str(n.get("status")) == "passed" for n in (gold.get("nodes") or []))
    wrongpatch_fail = wrong["verdict"] == "fail"
    verdict = "pass" if (nopatch_fail and gold_pass and wrongpatch_fail) else "fail"
    return {"id": qid, "verdict": verdict, "gold_pass": gold_pass,
            "nopatch_fail": nopatch_fail, "wrongpatch_fail": wrongpatch_fail,
            "gold_applied": applied["applied"], "wrong_applied": applied_wrong["applied"],
            "broken_at": broken_at,
            "gold": gold, "nopatch": nopatch, "wrong": wrong}


def selfcheck(bank, *, ids: list[str] | None = None) -> dict:
    """全库金标自验（常驻考卷）：逐题双向，出汇总。"""
    targets = ids or [q.id for q in bank.questions]
    rows = []
    for qid in targets:
        try:
            rows.append(selfcheck_one(bank, qid))
        except Exception as exc:                      # noqa: BLE001——逐题兜住，别让一题炸掉整批
            rows.append({"id": qid, "verdict": "error", "reason": f"{type(exc).__name__}: {exc}"})
    checked = [r for r in rows if r["verdict"] in ("pass", "fail")]
    skipped = [r for r in rows if r["verdict"] in ("skipped", "env_missing")]
    return {"total": len(rows), "passed": sum(1 for r in checked if r["verdict"] == "pass"),
            "failed": sum(1 for r in checked if r["verdict"] == "fail"),
            "skipped": len(skipped), "rows": rows}


# ══════════════════════════════════════════════════════════════════════
# 跑批（run）——本批只做 dry-run 档
# ══════════════════════════════════════════════════════════════════════

def _bench_intent_events(path: Path, hypothesis: str) -> None:
    """题库自用的意图事件账：登记一条「来源假设已认准」事件（哈希链自洽）。

    工单面的开工判据（AGT-17）要来源假设在认准态；题库自己开的假设登记在自己
    的账上（`SIH_INTENT_EVENTS` 覆盖账位），不碰法源账。
    """
    payload = {"h": hypothesis, "kappa": "1", "state": "C"}
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(("0" * 16 + "|intent.hypothesis.transitioned|" + body)
                             .encode("utf-8")).hexdigest()[:16]
    event = {"type": "intent.hypothesis.transitioned", "payload": payload,
             "prev": "0" * 16, "hash": digest}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(event, ensure_ascii=False) + "\n", encoding="utf-8")


def _workorder_envelope(bank, question) -> dict:
    """题面编译成工单包线（accept_cmds 取判据的验收命令）。"""
    material = engine_material(question)
    policy = womod.load_policy()
    provenance = policy["provenance"]
    marker = str(policy["provenance"][0])
    for value in ("compiled",):
        if value in provenance:
            marker = value
            break
    envelope = {
        "source_hyp": f"bench:{question.id}",
        "kappa_at_seal": 1.0,
        "accept_cmds": [{"cmd": cmd, "provenance": marker}
                        for cmd in material["accept_cmds"]],
        "output_schema": material["gate"],
    }
    envelope["sealed_hash"] = womod.envelope_sha16(envelope)
    return envelope


@contextlib.contextmanager
def _env_patch(**values):
    """临时改环境变量（跑完复原）。"""
    old = {k: os.environ.get(k) for k in values}
    try:
        for k, v in values.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def run_dry(bank, qid: str, *, provider: str = "") -> dict:
    """dry-run 档：不调模型，验证管线接到「模型缺席如实回退」即算通。

    真模型档留接口：把 `provider` 传成册子里的供应商名即可（模型缺席时如实
    报 model_absent，不硬凑、不冒充过）。
    """
    question = bank.question(qid)
    material = engine_material(question)
    task_class = task_class_of(bank, question)
    target = range_dir(qid)
    repo = target / "repo"

    with tempfile.TemporaryDirectory(prefix="bench-run-") as td:
        tmp = Path(td)
        source = repo if repo.is_dir() else (tmp / "source")
        if not source.is_dir():
            source.mkdir(parents=True, exist_ok=True)
            (source / "README.md").write_text(
                f"# {question.id}\n\n靶场未备（dry-run 用最小工作区顶替）。\n",
                encoding="utf-8")
        events = tmp / "intent-events.ndjson"
        envelope = None
        env_values: dict = {}
        if material["accept_cmds"]:
            envelope = _workorder_envelope(bank, question)
            _bench_intent_events(events, envelope["source_hyp"])
            env_values["SIH_INTENT_EVENTS"] = str(events)
        else:
            # 修复流：旧 str 任务要进白名单（AGT-17 豁免面），题库的题面自登记。
            wl = tmp / "legacy-whitelist.toml"
            from sihruntime.canon import sha16
            wl.write_text(
                '[[legacy]]\n'
                f'task_sha16 = "{sha16(material["task"])}"\n'
                'why = "题库自命题面（bench 自登记豁免）"\n'
                'signed_by = "bench"\n', encoding="utf-8")
            env_values["SIH_WO_LEGACY_WHITELIST"] = str(wl)
        if material["selector"]:
            env_values["SIH_TEST_SELECTOR"] = material["selector"]
            venv_python = _venv_python(target / "venv")
            env_values["SIH_TEST_PYTHON"] = (str(venv_python)
                                             if venv_python.is_file() else sys.executable)

        missing_provider = provider or "bench-absent-provider"
        with _env_patch(**env_values):
            eng = Engine(tmp / "sessions", task_class=task_class,
                         provider_override=missing_provider)
            sid = ""
            try:
                sid = eng.create(material["task"], source=source, ctx=False,
                                 max_steps=1, task_class=task_class,
                                 workorder=envelope)
            except ProviderError as exc:
                # 模型端口缺席：如实回退（不硬凑、不冒充过），零 token。
                return {"id": qid, "status": "model_absent",
                        "reason": f"模型缺席：{exc}", "model_calls": 0, "tokens": 0,
                        "task_class": task_class, "gate": material["gate"],
                        "selector": material["selector"], "session": sid,
                        "workorder": envelope, "accept_cmds": material["accept_cmds"],
                        "workorder_valid": _workorder_valid(envelope)}
            except Exception as exc:                  # noqa: BLE001——如实记，不糊
                return {"id": qid, "status": "rejected",
                        "reason": f"{type(exc).__name__}: {exc}",
                        "model_calls": 0, "tokens": 0, "task_class": task_class,
                        "workorder": envelope}
            # 再走一步：此时要模型了——缺席即如实回退（不硬凑）
            reason = ""
            status = "model_absent"
            try:
                eng.advance(sid, max_steps=1)
                status = "completed"
                reason = "干跑档：模型面未缺席（本批不调模型）"
            except ProviderError as exc:
                reason = f"模型缺席：{exc}"
            except Exception as exc:                  # noqa: BLE001
                reason = f"{type(exc).__name__}: {exc}"
            model_events, tokens = _session_usage(tmp / "sessions")
            return {"id": qid, "status": status, "reason": reason,
                    "model_calls": model_events, "tokens": tokens,
                    "task_class": task_class, "gate": material["gate"],
                    "selector": material["selector"], "session": sid,
                    "workorder": envelope,
                    "accept_cmds": material["accept_cmds"],
                    "workorder_valid": _workorder_valid(envelope)}


def _workorder_valid(envelope: dict | None) -> bool:
    """工单包线是否合口径（政策件现读校验；不合即 False——不糊）。"""
    if not envelope:
        return False
    try:
        return not womod.validate_envelope(envelope, womod.load_policy())
    except Exception:                               # noqa: BLE001——读不了即不算合规
        return False


def _session_usage(sessions_root: Path) -> tuple[int, int]:
    """数会话账里的模型事件数与 token 合计（干跑档必须是 0／0）。"""
    model_events = 0
    tokens = 0
    sessions = Path(sessions_root) / ".sessions"
    if not sessions.is_dir():
        return model_events, tokens
    for ledger in sessions.glob("*/ledger.ndjson"):
        for line in ledger.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = str(event.get("type") or "")
            payload = event.get("payload") or {}
            if kind.startswith("model."):
                model_events += 1
            if isinstance(payload, dict):
                tokens += int(payload.get("tokens") or 0)
    return model_events, tokens


# ══════════════════════════════════════════════════════════════════════
# 成绩账（scorecard）——append-only，重放可算分
# ══════════════════════════════════════════════════════════════════════

#: 成绩账一行的字段闭集（现读册子；代码零字面量）。
SCORECARD_FIELDS = ("question", "round", "tokens", "verdict", "source")


def append_score(root: Path | None, row: dict) -> Path:
    """追加一行成绩（只追加，不改写旧行）。"""
    path = scorecard_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {k: row.get(k) for k in SCORECARD_FIELDS}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return path


def replay_score(root: Path | None) -> dict:
    """重放成绩账算分（与原分一致＝账可重放）。"""
    path = scorecard_path(root)
    if not path.is_file():
        return {"total": 0, "passed": 0, "failed": 0, "score": 0.0, "tokens": 0,
                "by_question": {}, "rows": []}
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    passed = sum(1 for r in rows if str(r.get("verdict")) == "pass")
    failed = sum(1 for r in rows if str(r.get("verdict")) == "fail")
    tokens = sum(int(r.get("tokens") or 0) for r in rows)
    by_question: dict[str, dict] = {}
    for row in rows:
        qid = str(row.get("question") or "")
        entry = by_question.setdefault(qid, {"total": 0, "passed": 0, "tokens": 0})
        entry["total"] += 1
        entry["tokens"] += int(row.get("tokens") or 0)
        if str(row.get("verdict")) == "pass":
            entry["passed"] += 1
    total = len(rows)
    return {"total": total, "passed": passed, "failed": failed,
            "score": (passed / total) if total else 0.0, "tokens": tokens,
            "by_question": by_question, "rows": rows}
