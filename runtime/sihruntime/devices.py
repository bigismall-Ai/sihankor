"""工具（设备）实现与铭牌。

铭牌三格照 NPL-01：sig（口）、spec（规格）、effect/risk（性质与风险档）。
实现一律受限在会话工作目录（root）内，越界即拒。

风险档：
  auto   ＝ 沙箱内可逆动作（读、跑测试、打补丁、建分支、暂存、回滚），直接放行；
  packet ＝ 写历史（提交），必须人签后才执行。
  push   ＝ 故意不登记：从制度上就不给运行时推远程的能力（AGT-02 会拒）。
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .canon import sha16

# 批 5：按行取回的单次上界。指针卡让模型知道「有东西没看到」，expand 负责把指定
# 行段拿回来；但取回不许成为绕过上下文预算的后门（CTX-22 展开计费），所以单次
# 取回有硬顶：行数与字符数两头同执，超出即截断并在返回里如实标 `truncated`。
EXPAND_MAX_LINES = 4000
EXPAND_MAX_CHARS = 20000

# 批 8B（CTX-20）：定位卡的来源面。抽帧上限与单条目行段上限照 R3-FINAL §二：
#   MAX_FRAMES＝一次失败最多留几帧；LOCATOR_MAX_ENTRIES＝卡上最多几条；
#   MAX_SPAN_LINES＝单条目行段（end-start+1）不超过 60 行（全文件当卡即拒）。
MAX_FRAMES = 8
LOCATOR_MAX_ENTRIES = 3
MAX_SPAN_LINES = 60

PLATES: dict[str, dict] = {
    "read_file": {
        "sig": "(path, start?, end?) → Text",
        "spec": "读工作目录内一个文本文件；大文件用 1 起始的行号范围只读相关段。只读，不写。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "dump": {
        "sig": "(path) → 全文",
        "spec": "一次读工作目录内一个文本文件的**全文**（不设 start/end，不截行）。大文件也照返："
                "结果过长时装配器会把它压成指针卡，再用 expand 按行取回。只读，不写。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "expand": {
        "sig": "(ref, start?, end?) → 原文行段",
        "spec": "按行取回指针卡（artifact:<sha16>.json）里的原文；1 起行号，可省 end 表示到末尾。"
                "单次最多 4000 行／20000 字符，超出即截断并标 truncated＋实际范围；只读，不写。",
        "effect": False, "risk": "auto", "timeout": 5,
        # 需要会话物件库（store）：网关分发时注入，模型入参里不许自带。
        "store": True,
    },
    "search": {
        "sig": "(pattern, glob) → 命中列表",
        "spec": "在工作目录内按字面找词；只读，不写。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "propose_patch": {
        "sig": "(path, old?, new?, new_content?) → 补丁预览",
        "spec": "生成补丁预览（旧哈希／新哈希／diff），不落盘；优先 old＋new 唯一片段替换，也可 new_content 整文件重写。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "apply_patch": {
        "sig": "(path, expected_old_sha, old?, new?, new_content?) → 落盘回执",
        "spec": "把补丁写进工作目录的当前分支；先验旧哈希。沙箱内可回滚，故自动放行。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "run_tests": {
        "sig": "nil → 测试结果",
        "spec": "跑项目自己的测试（pytest 或 unittest 自动识别），输出归一后入账；"
                "失败时附带失败堆栈涉及的源文件 `stack_files`（相对工作目录，CTX-18 取数口径）。",
        "effect": True, "risk": "auto", "timeout": 180,
    },
    "preflight": {
        "sig": "nil → 预检结果",
        "spec": "零模型预检：跑一次项目测试、抽失败堆栈帧（path／symbol／lineno／行段）、"
                "清 .pytest_cache 与 __pycache__，并断言工作树字节不变；不调模型、不改树。"
                "失败堆栈只喂给装配侧的 builder 面（audience=builder），不进写手的取数差集。",
        "effect": True, "risk": "auto", "timeout": 180,
    },
    "declare_unknown": {
        "sig": "(reason, missing) → 不足声明",
        "spec": "明说「没读全」：reason 必填，missing 必须逐项等于『要求读的减已读的』"
                "（CTX-19 不足必留清单）；差集不符即拒。只记账，不写文件。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "report_verdict": {
        "sig": "(verdict, reason?) → 判定",
        "spec": "验收员提交结构化判定 pass/fail/unknown；不写文件、不改代码。",
        "effect": False, "risk": "auto", "timeout": 5,
    },
    "git_status": {
        "sig": "nil → 分支与脏净",
        "spec": "看当前分支、工作区是否干净；只读。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "git_diff": {
        "sig": "nil → 相对 HEAD 的补丁",
        "spec": "看工作区相对 HEAD 的改动；只读。",
        "effect": False, "risk": "auto", "timeout": 10,
    },
    "git_branch": {
        "sig": "name → 当前分支",
        "spec": "建／切一条沙箱分支；只在会话克隆里动，不碰原仓。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "git_tree": {
        "sig": "nil → 树哈希",
        "spec": "把工作区改动暂存并算出树哈希（提交审批绑的就是它）。",
        "effect": True, "risk": "auto", "timeout": 10,
    },
    "git_commit": {
        "sig": "(message, tree) → 提交回执",
        "spec": "把暂存内容提交到当前分支；先验树哈希，防批完又改；高风险，须人签。",
        "effect": True, "risk": "packet", "timeout": 30,
    },
    "git_rollback": {
        "sig": "target → 回滚回执",
        "spec": "把工作区硬回滚到会话起点（只允许会话自己的 base）；提交历史里留回炉记录。",
        "effect": True, "risk": "auto", "timeout": 30,
    },
}

TEST_PATTERN = "test_*.py"


class DeviceError(Exception):
    pass


def _resolve(root: Path, rel: str) -> Path:
    root = Path(root).resolve()
    path = (root / rel).resolve()
    if path != root and root not in path.parents:
        raise DeviceError(f"越界路径：{rel}")
    return path


# ---------------------------------------------------------------------------
# 文件与测试
# ---------------------------------------------------------------------------
def read_file(root: Path, path: str, start: int | None = None,
              end: int | None = None) -> dict:
    p = _resolve(root, path)
    if not p.is_file():
        raise DeviceError(f"不是文件：{path}")
    text = p.read_text(encoding="utf-8")
    lines = text.splitlines()
    file_sha = sha16(text)
    total = len(lines)
    if start is not None or end is not None:
        first = int(start or 1)
        last = int(end or total)
        if first < 1 or last < first:
            raise DeviceError(f"行号越界：start={first} end={last}")
        last = min(last, total)
        chunk = "\n".join(lines[first - 1:last])
        return {"path": path, "text": chunk, "sha": file_sha,
                "bytes": len(chunk.encode("utf-8")), "total_lines": total,
                "start": first, "end": last, "ranged": True,
                # 批 8B（CTX-21 读数留段）：成功读就留行段与版本指纹；
                # file_sha 是**整份文件** sha16（不是片段的），confirmation 才对得上源。
                "span": {"start": first, "end": last, "total_lines": total,
                         "file_sha": file_sha},
                "span_basis": "ranged"}
    return {"path": path, "text": text, "sha": file_sha,
            "bytes": len(text.encode("utf-8")), "total_lines": total,
            "ranged": False,
            "span": {"start": 1, "end": total, "total_lines": total,
                     "file_sha": file_sha},
            "span_basis": "whole-file"}


def dump(root: Path, path: str) -> dict:
    """读工作目录内一个文件的**全文**（一次全给，不设 start/end）。

    两处用途：
      一 统计类任务（数行、数模式、算全量分布）必须拿全量才能算对，按行读会漏；
      二 **故意制造大结果**——全量进上下文时，超单元预算就被装配器压成指针卡，
        模型只能靠 `expand` 按行取回，用来验证「大结果必转指针」这条链真能救场。
    返回 `{path, text, lines, sha}`：`lines` 与 `expand` 同口径（`splitlines`），
    `sha` 是全文 `sha16`，可核对多次 dump／expand 是否同源。只读，不写。
    批 8B：另带 `span`（整份文件行段＋file_sha），供 CTX-21 读数留段。
    """
    p = _resolve(root, path)
    if not p.is_file():
        raise DeviceError(f"不是文件：{path}")
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise DeviceError(f"不是 UTF-8 文本文件：{path}") from exc
    digest = sha16(text)
    lines = len(text.splitlines())
    return {"path": path, "text": text, "lines": lines, "sha": digest}


def _value_text(value) -> str | None:
    """值 → 可按行切的正文；不是文本（或空文本）就返回 None。

    工具结果里的长内容常见两种装法：一个长字符串（read_file 的 `text`、
    git_diff 的 `diff`），或一串输出行（run_tests 的 `summary`）。两种都按
    `\n` 拼成同一份行文本，行号才对得上人看到的文件行。
    """
    if isinstance(value, str):
        return value or None
    if isinstance(value, list) and value and all(isinstance(x, str) for x in value):
        return "\n".join(value)
    return None


def document_text(obj) -> tuple[str, str]:
    """物件 →（按行可切的正文, 来源字段名）。

    指针卡的「原文」是工具结果物件。真正要按行取回的通常是其中那个长文本字段，
    所以这里机械地挑：字符串物件用它自己；字典挑**最长的文本字段**（平手按字段名
    排序，结果可复现）；没有文本字段才退回规范 JSON。expand 与指针卡的
    `total_lines` 共用本函数——两边口径必须同一份，否则卡上说 200 行、取回却
    越界，模型会以为读完了。
    """
    if isinstance(obj, str):
        return obj, ""
    if isinstance(obj, dict):
        candidates = []
        for key in sorted(obj):
            text = _value_text(obj[key])
            if text is not None:
                candidates.append((len(text), key, text))
        if candidates:
            _, key, text = max(candidates, key=lambda row: (row[0], row[1]))
            return text, key
    return json.dumps(obj, ensure_ascii=False, sort_keys=True), ""


_ARTIFACT_DIGEST_RE = re.compile(r"[0-9a-f]{16}")


def _expand_digest(ref: str) -> str:
    """指针卡 ref → 物件库摘要；形不合即拒（不让 expand 变成任意读文件的口子）。"""
    if not isinstance(ref, str) or not ref.strip():
        raise DeviceError("expand 缺 ref：请把指针卡里的 pointer 值（artifact:<sha16>.json）原样传回")
    head, _, rest = ref.strip().partition(":")
    if head != "artifact":
        raise DeviceError(f"expand 只认 artifact:<sha16>.json（指针卡 pointer），收到 {ref!r}")
    name = rest.strip()
    if name.endswith(".json"):
        name = name[:-5]
    if not _ARTIFACT_DIGEST_RE.fullmatch(name):
        raise DeviceError(f"expand 的 ref 形不合：{ref!r}（摘要须 16 位十六进制）")
    return name


def expand(root: Path, ref: str, start: int = 1, end: int | None = None,
           *, store=None) -> dict:
    """按行取回指针卡指向的原文（1 起行号；end 省略即到末尾）。

    只从**会话物件库**取件（`Artifacts.get` 会重算哈希并核对 inode 登记），不读
    工作区文件、不接受任意路径。单次取回受 `EXPAND_MAX_LINES`／`EXPAND_MAX_CHARS`
    双顶约束；超顶截断，返回里标 `truncated` 与**实际** `start`／`end`，并给
    `next_start` 供续读——取回多少次都要继续走网关、继续记调用与结果物件。
    """
    _ = root  # 统一设备签名：expand 只读物件库，不碰工作目录
    if store is None:
        raise DeviceError("expand 只能在网关内调用（需要会话物件库；无库不取件）")
    digest = _expand_digest(ref)
    obj = store.get(digest)                     # 取不到／被改即抛，错误原文上抛给网关留痕
    doc, field = document_text(obj)
    lines = doc.splitlines()
    total = len(lines)

    if isinstance(start, bool) or not isinstance(start, int):
        try:
            start = int(start)
        except (TypeError, ValueError) as exc:
            raise DeviceError(f"start 须为整数行号（1 起），收到 {start!r}") from exc
    if start < 1:
        raise DeviceError(f"行号越界：start={start}（行号 1 起）")
    if total == 0:
        raise DeviceError(f"原文没有可切的行：{ref!r}（total_lines=0）")
    if start > total:
        raise DeviceError(f"行号越界：start={start}，全文只有 {total} 行（要续读请从 1 起）")
    if end is None:
        end = total
    else:
        if isinstance(end, bool) or not isinstance(end, int):
            try:
                end = int(end)
            except (TypeError, ValueError) as exc:
                raise DeviceError(f"end 须为整数行号，收到 {end!r}") from exc
        if end < start:
            raise DeviceError(f"行号越界：end={end} 小于 start={start}")

    requested_end = min(end, total)
    last = min(requested_end, start + EXPAND_MAX_LINES - 1)
    # 字符顶：逐行累到超顶为止（至少留一行，保证每次都能前进）。
    chars = 0
    cut = start
    for no in range(start, last + 1):
        line = lines[no - 1]
        add = len(line) + (1 if no > start else 0)
        if chars + add > EXPAND_MAX_CHARS and no > start:
            break
        chars += add
        cut = no
    text = "\n".join(lines[start - 1:cut])
    truncated = cut < requested_end
    partial = False
    if len(text) > EXPAND_MAX_CHARS:
        # 单行超顶的兜底：行切片本身守不住字符顶，这里硬截，并标「半行」。
        text = text[:EXPAND_MAX_CHARS]
        truncated, partial = True, True
    result = {
        "ref": ref, "start": start, "end": cut, "total_lines": total,
        "text": text, "sha": sha16(doc), "field": field,
        "bytes": len(text.encode("utf-8")), "truncated": truncated,
        "requested_end": end,
        # 批 8B（CTX-21）：expand 也留段——source_path 由 engine 按 ref 映射回源
        # 文件后补（设备只认物件库，不碰工作区）；file_sha 是**整份原文**的 sha16。
        "span": {"start": start, "end": cut, "total_lines": total,
                 "file_sha": sha16(doc)},
        "span_basis": "artifact-doc",
        "doc_sha": sha16(doc),
    }
    if partial:
        result["truncated_by"] = "chars"
        result["partial_line"] = True
    elif truncated:
        result["truncated_by"] = "chars" if cut < last else "lines"
        result["next_start"] = cut + 1
    return result


def search(root: Path, pattern: str, glob: str = "*.py") -> dict:
    """按正则搜索（非法正则退回字面子串）；`datarow\\(` 这类写法可命中。"""
    root = Path(root).resolve()
    try:
        rx = re.compile(pattern)
    except re.error:
        rx = None
    hits = []
    for p in sorted(root.rglob(glob)):
        if not p.is_file() or "__pycache__" in p.parts or ".git" in p.parts:
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        for no, line in enumerate(lines, 1):
            if (rx.search(line) if rx else pattern in line):
                hits.append({"path": str(p.relative_to(root)), "line": no, "text": line.strip()})
    return {"pattern": pattern, "count": len(hits), "matches": hits[:20]}


def _target_text(root: Path, path: str, new_content: str | None,
                 old: str | None, new: str | None) -> tuple[str, str, str]:
    p = _resolve(root, path)
    if not p.is_file():
        raise DeviceError(f"不是文件：{path}")
    text = p.read_text(encoding="utf-8")
    if new_content is None:
        if old is None or new is None:
            raise DeviceError("要么给 new_content 整文件重写，要么给 old＋new 片段替换")
        count = text.count(old)
        if count != 1:
            raise DeviceError(f"old 片段出现 {count} 次，必须恰好一次")
        return text, text.replace(old, new, 1), "replace"
    return text, new_content, "rewrite"


def propose_patch(root: Path, path: str, new_content: str | None = None,
                  old: str | None = None, new: str | None = None) -> dict:
    text, after, kind = _target_text(root, path, new_content, old, new)
    diff = "".join(difflib.unified_diff(
        text.splitlines(keepends=True), after.splitlines(keepends=True),
        fromfile=f"a/{path}", tofile=f"b/{path}",
    ))
    return {
        "path": path, "kind": kind,
        "old_sha": sha16(text), "new_sha": sha16(after),
        "diff": diff, "new_content": after,
        "old": old, "new": new,
        "changed": text != after,
    }


def apply_patch(root: Path, path: str, expected_old_sha: str,
                new_content: str | None = None,
                old: str | None = None, new: str | None = None) -> dict:
    text, after, kind = _target_text(root, path, new_content, old, new)
    if sha16(text) != expected_old_sha:
        raise DeviceError("旧文件哈希对不上：文件已被改动，拒绝覆盖")
    p = _resolve(root, path)
    p.write_text(after, encoding="utf-8")
    return {"path": path, "kind": kind, "old_sha": expected_old_sha,
            "new_sha": sha16(after), "bytes": len(after.encode("utf-8")),
            "applied": True}


_TIMING_RE = re.compile(r"in \d+\.\d+s")
_TMP_RE = re.compile(r"/[^\s'\"]*?(?:tmp|Temp)[^\s'\"]*")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _normalize_test_output(text: str) -> str:
    text = _ANSI_RE.sub("", text)
    text = _TIMING_RE.sub("in <t>s", text)
    text = _TMP_RE.sub("<tmp>", text)
    return text


def _pytest_configured(root: Path) -> bool:
    for name, marker in (("pytest.ini", "[pytest]"), ("setup.cfg", "[tool:pytest]"),
                         ("tox.ini", "[pytest]")):
        p = root / name
        if p.is_file() and marker in p.read_text(encoding="utf-8", errors="ignore"):
            return True
    p = root / "pyproject.toml"
    return p.is_file() and "[tool.pytest" in p.read_text(encoding="utf-8", errors="ignore")


def _pytest_available() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec("pytest") is not None
    except Exception:  # noqa: BLE001
        return False


_TRACEBACK_FILE_RE = re.compile(r'File "(?P<path>[^"]+)", line \d+')
_PYTEST_FILE_RE = re.compile(r'^\s*(?P<path>[^\s:][^:\n]*?\.py):(?P<line>\d+)(?::|\s|$)', re.M)

# 批 8B（CTX-20）：带函数名的两种堆栈行。unittest 走 `File "...", line N, in f`；
# pytest 走 `path.py:N: in f`。只认有函数名的帧——定位卡条目必须有 symbol 才准入
# （R3-FINAL §四 负例 2：只给 path＋行段 ⇒ 拒装）。
_FRAME_UNITTEST_RE = re.compile(
    r'File "(?P<path>[^"]+)", line (?P<line>\d+), in (?P<func>[^\n]+)')
_FRAME_PYTEST_RE = re.compile(
    r'^\s*(?P<path>[^\s:][^:\n]*?\.py):(?P<line>\d+):'
    r'(?:\s+in\s+(?P<func>[^\n]+))?', re.M)


def _source_rel(raw: str, root: Path) -> str | None:
    """堆栈里的文件路径 → 工作目录内相对路径（posix 斜杠）；越界即丢。"""
    raw = (raw or "").strip().strip('"\'')
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        try:
            p = p.resolve().relative_to(Path(root).resolve())
        except (OSError, ValueError):
            return None
    rel = p.as_posix()
    while rel.startswith("./"):
        rel = rel[2:]
    parts: list[str] = []
    for part in rel.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part)
    rel = "/".join(parts)
    return rel or None


def extract_stack_files(output: str, root: Path) -> list[str]:
    """从测试输出里抽失败堆栈涉及的源文件（去重、保序、折相对路径）。

    认两种写法：
      unittest  ``File "/abs/repo/src/x.py", line 12, in f``
      pytest    ``src/x.py:12: in f``
    只收工作目录内的文件；标准库／site-packages 等越界路径丢弃。原始输出必须先
    于 `_normalize_test_output` 抽取——归一化会把临时目录洗成 ``<tmp>``，路径就没了。
    """
    root = Path(root).resolve()
    seen: list[str] = []
    for match in _TRACEBACK_FILE_RE.finditer(output or ""):
        rel = _source_rel(match.group("path"), root)
        if rel and rel not in seen:
            seen.append(rel)
    for match in _PYTEST_FILE_RE.finditer(output or ""):
        rel = _source_rel(match.group("path"), root)
        if rel and rel not in seen:
            seen.append(rel)
    return seen


def run_tests(root: Path, *, no_cache: bool = False,
              selector: str | None = None) -> dict:
    root = Path(root).resolve()
    # pytest 能跑 unittest.TestCase，也能跑自己的函数式测试；有就优先用。
    use_pytest = _pytest_available() or _pytest_configured(root)
    if use_pytest:
        cmd = [sys.executable, "-m", "pytest", "-q"]
    else:
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", TEST_PATTERN]
    if no_cache and use_pytest:
        # 批 8B preflight：不留 .pytest_cache（工作树字节须与跑前一致）。
        cmd[3:3] = ["-p", "no:cacheprovider"]
    if selector and use_pytest:
        cmd.append(str(selector))
    env = dict(os.environ)
    env.update({"PYTHONPATH": ".", "PYTHONDONTWRITEBYTECODE": "1"})
    pycache_tmp = None
    if no_cache:
        # 字节码也赶到仓外：否则 pytest/unittest 仍可能在源树旁写 __pycache__。
        pycache_tmp = tempfile.mkdtemp(prefix="sih-pycache-")
        env["PYTHONPYCACHEPREFIX"] = pycache_tmp
    try:
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                              timeout=180, env=env)
    finally:
        if pycache_tmp:
            shutil.rmtree(pycache_tmp, ignore_errors=True)
    raw = (proc.stdout or "") + (proc.stderr or "")
    normalized = _normalize_test_output(raw)
    tail = [ln for ln in normalized.strip().splitlines() if ln.strip()][-5:]
    passed = proc.returncode == 0
    return {
        "passed": passed,
        "returncode": proc.returncode,
        "summary": tail,
        # CTX-18：失败的堆栈文件就是「该读的材料」的机器来源；从原始输出抽，
        # 不受临时目录归一化影响。
        "stack_files": [] if passed else extract_stack_files(raw, root),
        # 批 8B（CTX-20）：带函数名与行段的帧（AST 定 start/end），供定位卡现算。
        "frames": [] if passed else extract_frames(raw, root),
        "output_sha": sha16(normalized),
    }


# ---------------------------------------------------------------------------
# 批 8B：失败堆栈 → 帧 → 定位卡（零模型，只由本会话账本事件绑定）
# ---------------------------------------------------------------------------
def _is_test_path(rel: str) -> bool:
    """测试文件判据：定位卡条目不许出现测试名（R3-FINAL §三 工牌／§四 负例）。"""
    parts = rel.split("/")
    name = parts[-1] if parts else rel
    return (name.startswith("test_") or name.endswith("_test.py")
            or name == "conftest.py" or "tests" in parts[:-1]
            or "test" in parts[:-1])


def _symbol_span(root: Path, rel: str, lineno: int) -> tuple[int, int, str] | None:
    """行号 → 所在函数／类的行段（AST 定 start/end；长函数夹到 ≤60 行）。

    CTX-20 要求条目行段落在帧行段之内且不超过 60 行；这里先取最小包围定义，
    再以出错行为中心夹窗，保证 span 含 lineno 且仍在定义体内。
    """
    p = Path(root) / rel
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None
    best: tuple[int, int, str] | None = None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        start = int(getattr(node, "lineno", 0) or 0)
        end = int(getattr(node, "end_lineno", 0) or 0)
        if not (start and end and start <= lineno <= end):
            continue
        if best is None or (end - start) < (best[1] - best[0]):
            best = (start, end, str(getattr(node, "name", "")))
    if best is None:
        return None
    start, end, name = best
    if end - start + 1 > MAX_SPAN_LINES:
        start = max(start, lineno - 2)
        end = min(end, start + MAX_SPAN_LINES - 1)
        if end < lineno:
            end = lineno
            start = max(best[0], end - MAX_SPAN_LINES + 1)
    return start, end, name


def extract_frames(output: str, root: Path) -> list[dict]:
    """失败输出 → 帧表（去重保序，最多 MAX_FRAMES 条）。

    帧＝{path, lineno, symbol, origin, start, end, selectable, rank}：
      - path 折成工作目录内相对路径（越界／标准库即丢）；
      - symbol 取堆栈的 `in f`，AST 能定段就用 AST 的函数名；
      - rank 0/1 只给前两条**非测试**帧（R3-FINAL §六：选择自由度仍留在这里）；
      - 测试帧 selectable=False（条目不许带测试名）。
    """
    root = Path(root).resolve()
    hits: list[dict] = []
    seen: set[tuple[str, int]] = set()

    def add(raw_path: str, raw_line, func: str, origin: str) -> None:
        try:
            lineno = int(raw_line)
        except (TypeError, ValueError):
            return
        rel = _source_rel(raw_path, root)
        if not rel or (rel, lineno) in seen:
            return
        seen.add((rel, lineno))
        span = _symbol_span(root, rel, lineno)
        if span:
            start, end, name = span
        else:
            start = max(1, lineno - 1)
            end = lineno
            name = ""
        symbol = (name or str(func or "").strip() or "?")
        is_test = _is_test_path(rel)
        hits.append({"path": rel, "lineno": lineno, "symbol": symbol,
                     "origin": origin, "start": start, "end": end,
                     "selectable": not is_test})

    for m in _FRAME_UNITTEST_RE.finditer(output or ""):
        add(m.group("path"), m.group("line"), m.group("func"), "unittest")
    for m in _FRAME_PYTEST_RE.finditer(output or ""):
        add(m.group("path"), m.group("line"), m.group("func"), "pytest")

    frames = hits[:MAX_FRAMES]
    rank = 0
    for f in frames:
        if f["selectable"] and rank < 2:
            f["rank"] = rank
            rank += 1
        else:
            f["rank"] = 2
    return frames


def locator_entries(frames: list[dict],
                    limit: int = LOCATOR_MAX_ENTRIES) -> list[dict]:
    """帧表 → 定位卡条目（≤limit 条，{path,symbol,lineno,span,reason}）。

    reason 只写规则 id（堆栈命中／同文件符号／导入邻居），**不写测试名与期望值**：
    卡是方向不是答案。只收可选中（非测试）且 rank∈{0,1} 的帧；行段越界即丢。
    """
    out: list[dict] = []
    for f in frames or []:
        if not f.get("selectable") or f.get("rank") not in (0, 1):
            continue
        start, end = int(f.get("start", 0)), int(f.get("end", 0))
        if start < 1 or end < start or end - start + 1 > MAX_SPAN_LINES:
            continue
        entry = {"path": str(f.get("path", "")), "symbol": str(f.get("symbol", "")),
                 "lineno": int(f.get("lineno", 0)),
                 "span": [start, end], "reason": "堆栈命中"}
        if not (entry["path"] and entry["symbol"] and entry["lineno"]):
            continue
        if entry not in out:
            out.append(entry)
        if len(out) >= limit:
            break
    return out


def _purge_caches(root: Path) -> None:
    """清 .pytest_cache 与所有 __pycache__（preflight 的「不改树」前提）。"""
    root = Path(root)
    shutil.rmtree(root / ".pytest_cache", ignore_errors=True)
    for path in root.rglob("__pycache__"):
        if ".git" in path.parts:
            continue
        shutil.rmtree(path, ignore_errors=True)


def _tree_digest(root: Path) -> str:
    """工作树字节摘要（跳 .git／缓存目录）：preflight 跑前跑后必须同值。"""
    root = Path(root).resolve()
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if ".git" in rel.parts or "__pycache__" in rel.parts \
                or ".pytest_cache" in rel.parts:
            continue
        if p.is_dir():
            continue
        h.update(rel.as_posix().encode("utf-8") + b"\0")
        try:
            h.update(p.read_bytes())
        except OSError:
            h.update(b"<unreadable>")
        h.update(b"\0")
    return h.hexdigest()


def _git_porcelain(root: Path) -> str | None:
    """git 工作区清单；不是 git 仓返回 None（用 _tree_digest 兜底）。"""
    try:
        proc = subprocess.run(["git", "status", "--porcelain"], cwd=Path(root),
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def preflight(root: Path, selector: str | None = None) -> dict:
    """零模型预检（CTX-18／CTX-20 的喂料步）。

    做四件事：
      1. 清缓存后给工作树拍字节快照；
      2. 调 `run_tests(root, no_cache=True)` 真跑一次（-p no:cacheprovider＋
         字节码写到仓外）；
      3. 从原始输出抽失败帧、生成 ≤3 条定位条目；
      4. 再清缓存、再拍快照，**字节一变即 preflight 失败**（不落半个证据）。

    返回 `{passed, returncode, summary, stack, frames, locator, clean, ...}`。
    `stack` 只留 {path,symbol,lineno}（账本用的最小面），`frames`／`locator`
    给装配侧现算。全程不调模型、不写源文件。
    """
    root = Path(root).resolve()
    _purge_caches(root)
    before = _tree_digest(root)
    before_git = _git_porcelain(root)
    run = run_tests(root, no_cache=True, selector=selector)
    _purge_caches(root)
    after = _tree_digest(root)
    after_git = _git_porcelain(root)

    changed: list[str] = []
    if before != after:
        changed.append("tree-bytes")
    if before_git is not None and after_git is not None and before_git != after_git:
        changed.append("git-status")
    if changed:
        raise DeviceError(
            f"preflight 失败：工作树在预检中被改动（{changed}）；"
            f"拒绝把染过的证据交给写手")

    frames = list(run.get("frames") or [])
    stack = [{"path": f["path"], "symbol": f["symbol"], "lineno": f["lineno"]}
             for f in frames]
    return {
        "passed": run["passed"],
        "returncode": run["returncode"],
        "summary": run["summary"],
        "stack": stack,
        "frames": frames,
        "locator": locator_entries(frames),
        "stack_files": list(run.get("stack_files") or []),
        "output_sha": run["output_sha"],
        "clean": True,
        "tree_sha": after,
        "audience": "builder",
    }


def declare_unknown(root: Path, reason: str, missing: list | None = None) -> dict:
    """不足声明（CTX-19）：只做形状校验；差集对不对由运行时按账本判。

    `missing` 必须显式给出（空表也合法，但字段不许缺）——「没说差哪些」不能被
    当成「差集为空」，否则声明就成了一张万能免死牌。
    """
    _ = root  # 统一设备签名
    if not isinstance(reason, str) or not reason.strip():
        raise DeviceError("declare_unknown 缺 reason（必须写清为什么没读全）")
    if missing is None:
        raise DeviceError("declare_unknown 缺 missing（必须列出差哪些材料）")
    if not isinstance(missing, list) or not all(
            isinstance(x, str) and x.strip() for x in missing):
        raise DeviceError("declare_unknown 的 missing 须是字符串数组（空表也须显式给）")
    return {"declared": True, "reason": reason.strip()[:500],
            "missing": [x.strip() for x in missing]}


def report_verdict(root: Path, verdict: str, reason: str = "") -> dict:
    _ = root  # 统一设备签名：纯件也吃 root，但不用它
    if verdict not in ("pass", "fail", "unknown"):
        raise DeviceError(f"判定越界：{verdict}（只许 pass/fail/unknown）")
    return {"verdict": verdict, "reason": reason[:500]}


# ---------------------------------------------------------------------------
# git（只在会话克隆里动，永不 push）
# ---------------------------------------------------------------------------
def _git(root: Path, *args: str) -> str:
    env = dict(os.environ)
    env.update({"GIT_TERMINAL_PROMPT": "0"})
    proc = subprocess.run(["git", *args], cwd=Path(root), capture_output=True,
                          text=True, timeout=30, env=env)
    if proc.returncode != 0:
        raise DeviceError(f"git {' '.join(args)} 失败：{proc.stderr.strip()[:300]}")
    return proc.stdout.strip()


def git_status(root: Path) -> dict:
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    porcelain = _git(root, "status", "--porcelain")
    return {"branch": branch, "clean": not porcelain, "porcelain": porcelain}


def git_diff(root: Path) -> dict:
    diff = _git(root, "diff", "HEAD", "--no-color")
    return {"diff": diff, "empty": not diff.strip()}


def git_branch(root: Path, name: str) -> dict:
    _git(root, "checkout", "-q", "-B", name)
    return {"branch": name}


def snapshot_tree(root: Path) -> str:
    _git(root, "add", "-A")
    return _git(root, "write-tree")


def git_tree(root: Path) -> dict:
    return {"tree": snapshot_tree(root)}


def git_commit(root: Path, message: str, tree: str) -> dict:
    current = snapshot_tree(root)
    if current != tree:
        raise DeviceError("树哈希对不上：批的是上一版，拒绝提交")
    _git(root, "commit", "-q", "-m", message)
    head = _git(root, "rev-parse", "HEAD")
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    return {"commit": head, "branch": branch, "message": message, "tree": tree}


def git_rollback(root: Path, target: str) -> dict:
    _git(root, "reset", "--hard", "-q", target)
    _git(root, "clean", "-fdq")
    return {"reset_to": target, "head": _git(root, "rev-parse", "HEAD")}


IMPL = {
    "read_file": read_file,
    "dump": dump,
    "expand": expand,
    "search": search,
    "propose_patch": propose_patch,
    "apply_patch": apply_patch,
    "run_tests": run_tests,
    "preflight": preflight,
    "declare_unknown": declare_unknown,
    "report_verdict": report_verdict,
    "git_status": git_status,
    "git_diff": git_diff,
    "git_branch": git_branch,
    "git_tree": git_tree,
    "git_commit": git_commit,
    "git_rollback": git_rollback,
}
