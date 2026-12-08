#!/usr/bin/env python3
"""红蓝对抗编排器（redblue）——同模型红蓝对抗：两席独立会话＋机械差异对表＋实验台账。

用法：
    python3 redblue.py run <红书> <蓝书> --backend mcode-exec --cwd <dir> --out <dir>
    python3 redblue.py diff <红稿> <蓝稿> --out <file>       # 重放差异对表（同两稿逐字节同）
    python3 redblue.py stats [--ledger <path>]               # 累计读数（实验飞轮入口）
    python3 redblue.py templates --out <dir>                # 渲红蓝任务书模板样例
    python3 redblue.py --selftest                            # 负例自检（闸可杀）
退出码：0＝绿/已跑完；1＝有红（缺席行照落账，但本单不算跑成）；2＝用法错。
stdout 末行输出单行 JSON。

判据（住 redblue-tool.toml（core_law 键），本件只求值，代码零私设闭集）：
  · 后端闭集两种（mcode-exec／zcode-prompt）：越型即拒，不许静默降级；两席同模型（同一后端同一模型号）。
  · 独立性写死：两席各起一次独立后端调用（不共享会话、不续跑），任务书零交叉引用（越界即拒），
    工具绝不把一稿内容带进另一会话——对表只在两稿都落盘之后才做。
  · 判卷零 LLM：两稿的「击／论断清单」按行首编号或标题模式机械抽取，差异四类逐字比对。
  · 差异表是两稿的纯函数（不写时间戳、不写任务号）——同两稿重跑逐字节同，可重放。
  · 台账只追加（一行一任务，带哈希链）：字段闭集越型即拒；缺席闭集越型即拒。
  · 缺席闭集（后端不在场／凭证不可用／调用失败／超时）：如实记缺席行，不冒充成功。

边界：真红蓝对垒的任务书内容由主编排另派（本工具只给模板样例）；本件不碰签名面。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
#: 仓根锚＝向路径源要（注册表自带的仓根锚；模块级 ROOT 变量不参与路径拼装）。
REPO_ANCHOR = PATHS.root
POLICY = PATHS.join("core_law", "redblue-tool.toml")
LEDGER = PATHS.path("redblue_runs")
#: 账件后缀＝从在册账本键派生（不写死扩展名）。
LEDGER_SUFFIX = Path(PATHS.rel("redblue_runs")).suffix
TOOL = "redblue"

# 差异四桶的角色名——与政策件 [diff].buckets 的键一一对应。
#   下面这一组是「算法角色 ↔ 桶名」的兼容守卫：政策件改了桶集而本件没跟上 → 装载即拒（失败关闭），
#   不是第二份闭集（闭集的真身住政策件）。
BUCKET_ROLES = ("red_only", "blue_only", "same_divergent", "same_agree")

ABSENT_BACKEND = "后端不在场"
ABSENT_CREDENTIAL = "凭证不可用"
ABSENT_FAILED = "调用失败"
ABSENT_TIMEOUT = "超时"
TIMEOUT_RC = 124


class RedblueError(Exception):
    """不合口径（越型/越闭集/交叉引用）——fail-closed，调用即拒。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 政策面（判据现读）
# ==========================================================================
def load_policy(path: Path = POLICY) -> dict:
    """读政策件并加载即验（失败关闭）：缺闭集/桶集对不上即拒。"""
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise RedblueError(f"政策件读不了：{exc}") from exc
    backend = doc.get("backend", {})
    if not backend.get("kinds"):
        raise RedblueError("政策件缺后端闭集 [backend].kinds")
    for kind in backend["kinds"]:
        spec = backend.get("spec", {}).get(kind)
        if not spec or not spec.get("cmd"):
            raise RedblueError(f"政策件缺后端形状 [backend.spec.{kind}]")
    if not backend.get("probe", {}):
        raise RedblueError("政策件缺后端探活 [backend].probe")
    diff = doc.get("diff", {})
    if tuple(diff.get("buckets", ())) != BUCKET_ROLES:
        raise RedblueError(f"政策件差异桶集与本件算法角色对不上：{diff.get('buckets')}（本件认 {list(BUCKET_ROLES)}）")
    if not diff.get("item_patterns"):
        raise RedblueError("政策件缺 [diff].item_patterns")
    if not doc.get("ledger", {}).get("fields"):
        raise RedblueError("政策件缺台账字段闭集 [ledger].fields")
    if not doc.get("absence", {}).get("reasons"):
        raise RedblueError("政策件缺缺席闭集 [absence].reasons")
    return doc


def sha16(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def row_hash(body: dict, prev: str) -> str:
    b = {k: v for k, v in body.items() if k not in ("prev", "hash")}
    return sha16(prev + "|" + str(b.get("task", "")) + "|" + canon(b))


# ==========================================================================
# 判卷面：机械抽取＋机械对表（零 LLM）
# ==========================================================================
def normalize_id(raw: str, policy: dict) -> str:
    """击号归一：去空白＋大写；纯数字去前导零；「字母-数字」形去数字段前导零（R-01 ≡ R-1）。"""
    s = str(raw).strip().upper()
    if policy.get("diff", {}).get("id_normalize") != "upper_zeros":
        return s
    if s.isdigit():
        return str(int(s))
    m = re.match(r"^([A-Z]+)-(\d+)$", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2))}"
    return s


def extract_items(text: str, policy: dict) -> list[dict]:
    """按行首编号或标题模式机械抽「击／论断清单」——不上 LLM 抽取。

    同击号重复时的取法照政策件 [diff].duplicate_id（先到先得）。
    """
    patterns = [re.compile(p) for p in policy["diff"]["item_patterns"]]
    out: list[dict] = []
    seen: set[str] = set()
    for line in text.splitlines():
        for rx in patterns:
            m = rx.match(line)
            if not m:
                continue
            iid = normalize_id(m.group(1), policy)
            body = m.group(2).strip()
            if iid not in seen:
                seen.add(iid)
                out.append({"id": iid, "text": body})
            break
    return out


def _sort_key(iid: str) -> tuple:
    m = re.match(r"^([A-Z]*)-?(\d+)$", iid)
    if m:
        return (m.group(1), int(m.group(2)), "")
    return (iid, 0, iid)


def diff_tables(red_text: str, blue_text: str, policy: dict) -> dict:
    """两稿对表：差异四类（红独有／蓝独有／同题分歧／同题同判）——机械比对，不判语义。"""
    red = {it["id"]: it for it in extract_items(red_text, policy)}
    blue = {it["id"]: it for it in extract_items(blue_text, policy)}
    tables: dict[str, list] = {name: [] for name in BUCKET_ROLES}
    for iid in sorted(red, key=_sort_key):
        if iid not in blue:
            tables["red_only"].append(red[iid])
        elif red[iid]["text"] != blue[iid]["text"]:
            tables["same_divergent"].append({"id": iid, "red": red[iid]["text"],
                                            "blue": blue[iid]["text"]})
        else:
            tables["same_agree"].append({"id": iid, "text": red[iid]["text"]})
    for iid in sorted(blue, key=_sort_key):
        if iid not in red:
            tables["blue_only"].append(blue[iid])
    return tables


def counts_of(tables: dict) -> dict:
    return {name: len(tables.get(name, [])) for name in BUCKET_ROLES}


def render_diff_table(tables: dict, policy: dict) -> str:
    """渲差异表——两稿的纯函数（不写时间戳、不写任务号：同两稿逐字节同）。"""
    diff = policy["diff"]
    counts = counts_of(tables)
    red_n = sum(len(tables.get(b, [])) for b in ("red_only", "same_divergent", "same_agree"))
    blue_n = sum(len(tables.get(b, [])) for b in ("blue_only", "same_divergent", "same_agree"))
    lines = ["# 红蓝差异表", ""]
    lines.append(f"- 红稿论断数：{red_n}｜蓝稿论断数：{blue_n}")
    lines.append("- 差异计数：" + "｜".join(
        f"{diff['labels'][b]} {counts[b]}" for b in diff["buckets"]))
    lines.append("")
    for bucket in diff["buckets"]:
        cols = diff["columns"][bucket]
        lines.append(f"## {diff['labels'][bucket]}")
        lines.append("")
        lines.append("| " + " | ".join(cols) + " |")
        lines.append("| " + " | ".join("---" for _ in cols) + " |")
        for row in tables.get(bucket, []):
            if bucket == "same_divergent":
                cells = [row["id"], row["red"], row["blue"]]
            elif bucket == "same_agree":
                cells = [row["id"], row["text"]]
            else:
                cells = [row["id"], row["text"]]
            lines.append("| " + " | ".join(str(c).replace("|", "\\|") for c in cells) + " |")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


# ==========================================================================
# 台账面（只追加＋哈希链＋字段闭集）
# ==========================================================================
def ledger_body_fields(policy: dict) -> list[str]:
    return [f for f in policy["ledger"]["fields"] if f not in ("prev", "hash")]


def load_ledger(path: Path) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    problems: list[str] = []
    if not path.exists():
        return rows, problems
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            problems.append(f"第 {i} 行不是 JSON（{exc}）")
    return rows, problems


def _row_problems(row: dict, policy: dict) -> list[str]:
    fields = list(policy["ledger"]["fields"])
    problems: list[str] = []
    extra = sorted(set(row) - set(fields))
    missing = sorted(set(fields) - set(row))
    if extra:
        problems.append(f"台账行多键 {extra}（字段闭集：{fields}）")
    if missing:
        problems.append(f"台账行缺键 {missing}")
    if problems:
        return problems
    if row["status"] not in policy["ledger"]["statuses"]:
        problems.append(f"台账行 status 越闭集 {policy['ledger']['statuses']}：{row['status']!r}")
    for key in ("red_only", "blue_only", "same_divergent", "same_agree", "elapsed_ms"):
        val = row[key]
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            problems.append(f"台账行 {key} 须是非负整数：{val!r}")
    reasons = policy["absence"]["reasons"]
    if row["status"] == "absent":
        if row["absent_reason"] not in reasons:
            problems.append(f"台账行缺席理由越闭集 {reasons}：{row['absent_reason']!r}")
    elif row["absent_reason"] != "":
        problems.append("台账行是成功行却带缺席理由——缺席不许冒充成功")
    allowed = policy["ledger"].get("peer_visibility", [])
    if allowed and row.get("peer_book_visible") not in allowed:
        problems.append(f"台账行 peer_book_visible 越闭集 {allowed}："
                        f"{row.get('peer_book_visible')!r}")
    return problems


def check_ledger(path: Path, policy: dict) -> list[str]:
    """账本自洽：字段闭集＋prev 链＋hash 重算——返回红单（空＝过）。"""
    rows, problems = load_ledger(path)
    prev = policy["ledger"]["genesis"]
    for i, row in enumerate(rows, start=1):
        problems += [f"第 {i} 行：{p}" for p in _row_problems(row, policy)]
        if row.get("prev") != prev:
            problems.append(f"第 {i} 行 prev 链断（对上条的 hash）")
        if "hash" in row:
            expect = row_hash(row, row.get("prev", ""))
            if row["hash"] != expect:
                problems.append(f"第 {i} 行 hash 对不上（账本被改过）")
        prev = row.get("hash", prev)
    return problems


def append_ledger_row(draft: dict, path: Path, policy: dict) -> dict:
    """追加一行台账（字段闭集越型即拒；prev/hash 由本件补）。"""
    body_fields = ledger_body_fields(policy)
    extra = sorted(set(draft) - set(body_fields))
    missing = sorted(set(body_fields) - set(draft))
    if extra or missing:
        raise RedblueError(f"台账行字段越闭集：多键 {extra}／缺键 {missing}（须 {body_fields}）")
    rows, problems = load_ledger(path)
    if problems:
        raise RedblueError("台账本身坏了：" + "；".join(problems))
    body = dict(draft)
    body["prev"] = rows[-1]["hash"] if rows else policy["ledger"]["genesis"]
    body["hash"] = row_hash(body, body["prev"])
    problems = _row_problems(body, policy)
    if problems:
        raise RedblueError("；".join(problems))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
    return body


# ==========================================================================
# 会话面（两席各自独立）
# ==========================================================================
def cross_reference_problems(book_text: str, seat: str, policy: dict) -> list[str]:
    """任务书零交叉引用：红书里写蓝书（或蓝书写红书）即越界——fail-closed。"""
    marks = policy["independence"]["forbidden_markers"].get(seat, [])
    hits = [m for m in marks if m and m in book_text]
    if hits:
        return [f"{seat} 席任务书出现对方席位标记 {hits}——任务书零交叉引用，越界即拒"]
    return []


def build_prompt(book_text: str, seat: str, policy: dict) -> str:
    """喂给后端的书＝本席任务书全文＋法源侧固定抬头（抬头不含对方任何内容）。"""
    preamble = policy["prompt"]["preamble"].get(seat, "")
    return (preamble + "\n\n" + book_text).strip() + "\n"


def build_argv(spec: dict, *, cwd: str, model: str, timeout: int, prompt: str,
               policy: dict) -> list[str]:
    """按政策件形状造 argv：占位符代入，任务书全文作末位定位参数。"""
    args: list[str] = []
    for token in spec.get("args", []):
        args.append(token.replace("{cwd}", str(cwd))
                          .replace("{permission}", str(policy["backend"]["permission"]))
                          .replace("{timeout}", f"{int(timeout)}s"))
    flag = str(spec.get("model_flag", "") or "")
    if flag and model:
        args += [flag, model]
    args.append(prompt)
    return [str(spec["cmd"])] + args


def default_runner(argv: list[str], cwd: str, timeout: int) -> tuple[int, str, str]:
    """真跑后端（子进程）：返回 (退出码, stdout, stderr)；超时按 124 记。"""
    try:
        proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True,
                              timeout=timeout)
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        err = exc.stderr or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        if isinstance(err, bytes):
            err = err.decode("utf-8", "replace")
        return TIMEOUT_RC, out, err + "\nTIMEOUT"


def default_prober(argv: list[str]) -> tuple[int, str, str]:
    """探活（零 token 的 CLI 自报调用）。"""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        return proc.returncode, proc.stdout, proc.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, "", str(exc)


def absence_reason_for(rc: int, out: str, err: str, policy: dict) -> str:
    """缺席理由判读（机械甄别）：超时不判凭证，其余按标记分流。"""
    if rc == TIMEOUT_RC:
        return ABSENT_TIMEOUT
    blob = f"{out}\n{err}".lower()
    marks = [str(m).lower() for m in policy["absence"]["credential_markers"]]
    if any(m in blob for m in marks):
        return ABSENT_CREDENTIAL
    return ABSENT_FAILED


def write_recording(seat: str, backend: str, model: str, task: str, argv: list[str],
                    rc: int, out: str, err: str, policy: dict,
                    recording_dir: Path) -> Path:
    """录音落档（照提案员录音先例）：文件名＝输出哈希，内容确定，同哈希重写逐字节同。"""
    rec = {
        "seat": seat, "backend": backend, "model": model, "task": task,
        "argv_head": argv[:-1], "prompt_sha256": sha256_text(argv[-1]) if argv else "",
        "returncode": rc, "stdout": out, "stderr": err,
        "output_hash": "sha256:" + sha256_text(out),
    }
    recording_dir.mkdir(parents=True, exist_ok=True)
    path = recording_dir / f"{seat}-{sha16(out)}.json"
    path.write_text(json.dumps(rec, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")
    return path


def run_seat(seat: str, book_text: str, *, spec: dict, policy: dict, cwd: str,
             model: str, runner, timeout: int, task: str, backend: str,
             recording_dir: Path) -> dict:
    """起一席独立会话：自己造书、自己调后端、自己落录音——不见对方任何内容。"""
    prompt = build_prompt(book_text, seat, policy)
    argv = build_argv(spec, cwd=cwd, model=model, timeout=timeout, prompt=prompt,
                      policy=policy)
    rc, out, err = runner(argv, cwd, timeout)
    write_recording(seat, backend, model, task, argv, rc, out, err, policy, recording_dir)
    if rc != 0:
        return {"seat": seat, "ok": False, "rc": rc,
                "absent_reason": absence_reason_for(rc, out, err, policy),
                "text": ""}
    if not out.strip():
        return {"seat": seat, "ok": False, "rc": rc, "absent_reason": ABSENT_FAILED,
                "text": ""}
    return {"seat": seat, "ok": True, "rc": rc, "absent_reason": "", "text": out}


# ==========================================================================
# 编排面
# ==========================================================================
def peer_book_visible(red_book: Path, blue_book: Path, cwd: str) -> str:
    """对方任务书是否落在会话工作目录里（共享 cwd 时它在盘上可读——工具自己不注入，但盘上看得见）。

    这一条是本单的实际独立性条件，须落台账：不记＝账本虚报独立。
    """
    try:
        root = Path(cwd).resolve()
    except OSError:
        return "no"
    for peer in (red_book, blue_book):
        try:
            peer_abs = Path(peer).resolve()
        except OSError:
            continue
        if peer_abs == root:
            continue
        try:
            peer_abs.relative_to(root)
        except ValueError:
            continue
        return "yes"
    return "no"


def run(red_book: Path, blue_book: Path, *, backend: str, cwd: str, out_dir: Path,
        model: str = "", policy: dict | None = None, runner=None, prober=None,
        ledger_path: Path | None = None, timeout: int | None = None,
        recording_dir: Path | None = None, task: str | None = None) -> dict:
    """跑一单红蓝对垒：红席→蓝席（互不可见）→机器对表→落账。"""
    policy = policy or load_policy()
    backend = str(backend)
    if backend not in policy["backend"]["kinds"]:
        raise RedblueError(f"后端 {backend!r} 越闭集 {policy['backend']['kinds']}"
                           "（不许静默降级成别的后端）")
    runner = runner or default_runner
    prober = prober or default_prober
    timeout = int(timeout or policy["backend"]["timeout_seconds"])
    model = str(model or policy["backend"].get("model_default", ""))
    ledger_path = (Path(ledger_path) if ledger_path
                     else PATHS.resolve_declared(str(policy["ledger"]["path"])))
    recording_dir = (Path(recording_dir) if recording_dir
                     else PATHS.resolve_declared(str(policy["outputs"]["recording_dir"])))
    out_dir = Path(out_dir)
    task = task or f"{Path(red_book).stem}-vs-{Path(blue_book).stem}"

    red_text = Path(red_book).read_text(encoding="utf-8")
    blue_text = Path(blue_book).read_text(encoding="utf-8")

    problems = cross_reference_problems(red_text, "red", policy)
    problems += cross_reference_problems(blue_text, "blue", policy)
    if problems:
        raise RedblueError("；".join(problems))

    started = time.monotonic()
    spec = policy["backend"]["spec"][backend]
    visible = peer_book_visible(red_book, blue_book, cwd)

    # 探活：失败即「后端不在场」，如实记缺席行——不冒充。
    probe_argv = [str(t) for t in policy["backend"]["probe"][backend]]
    prc, pout, perr = prober(probe_argv)
    if prc != 0:
        reason = ABSENT_BACKEND
        _write_absent_row(ledger_path, policy, task, backend, model, reason,
                          int((time.monotonic() - started) * 1000), visible)
        return {"status": "absent", "task": task, "backend": backend, "model": model,
                "absent_reason": reason, "counts": counts_of({b: [] for b in BUCKET_ROLES}),
                "red_items": 0, "blue_items": 0, "elapsed_ms": int((time.monotonic() - started) * 1000),
                "red_hash": "", "blue_hash": "", "out_dir": str(out_dir)}

    red_result = run_seat("red", red_text, spec=spec, policy=policy, cwd=cwd,
                          model=model, runner=runner, timeout=timeout, task=task,
                          backend=backend, recording_dir=recording_dir)
    if not red_result["ok"]:
        reason = red_result["absent_reason"]
        _write_absent_row(ledger_path, policy, task, backend, model, reason,
                          int((time.monotonic() - started) * 1000), visible)
        return {"status": "absent", "task": task, "backend": backend, "model": model,
                "absent_reason": reason, "counts": counts_of({b: [] for b in BUCKET_ROLES}),
                "red_items": 0, "blue_items": 0, "elapsed_ms": int((time.monotonic() - started) * 1000),
                "red_hash": "", "blue_hash": "", "out_dir": str(out_dir)}

    blue_result = run_seat("blue", blue_text, spec=spec, policy=policy, cwd=cwd,
                           model=model, runner=runner, timeout=timeout, task=task,
                           backend=backend, recording_dir=recording_dir)
    if not blue_result["ok"]:
        reason = blue_result["absent_reason"]
        _write_absent_row(ledger_path, policy, task, backend, model, reason,
                          int((time.monotonic() - started) * 1000), visible)
        return {"status": "absent", "task": task, "backend": backend, "model": model,
                "absent_reason": reason, "counts": counts_of({b: [] for b in BUCKET_ROLES}),
                "red_items": 0, "blue_items": 0, "elapsed_ms": int((time.monotonic() - started) * 1000),
                "red_hash": "", "blue_hash": "", "out_dir": str(out_dir)}

    red_out = red_result["text"]
    blue_out = blue_result["text"]
    tables = diff_tables(red_out, blue_out, policy)
    counts = counts_of(tables)
    red_hash = sha256_text(red_out)
    blue_hash = sha256_text(blue_out)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / policy["outputs"]["red"]).write_text(red_out, encoding="utf-8")
    (out_dir / policy["outputs"]["blue"]).write_text(blue_out, encoding="utf-8")
    (out_dir / policy["outputs"]["diff"]).write_text(
        render_diff_table(tables, policy), encoding="utf-8")

    elapsed = int((time.monotonic() - started) * 1000)
    body = {"task": task, "status": "ok", "backend": backend, "model": model,
            "red_hash": red_hash, "blue_hash": blue_hash,
            "red_only": counts["red_only"], "blue_only": counts["blue_only"],
            "same_divergent": counts["same_divergent"], "same_agree": counts["same_agree"],
            "elapsed_ms": elapsed, "absent_reason": "",
            "peer_book_visible": visible}
    append_ledger_row(body, ledger_path, policy)

    red_items = counts["red_only"] + counts["same_divergent"] + counts["same_agree"]
    blue_items = counts["blue_only"] + counts["same_divergent"] + counts["same_agree"]
    return {"status": "ok", "task": task, "backend": backend, "model": model,
            "absent_reason": "", "counts": counts,
            "red_items": red_items, "blue_items": blue_items, "elapsed_ms": elapsed,
            "red_hash": red_hash, "blue_hash": blue_hash, "out_dir": str(out_dir),
            "diff_path": str(out_dir / policy["outputs"]["diff"])}


def _write_absent_row(ledger_path: Path, policy: dict, task: str, backend: str,
                       model: str, reason: str, elapsed_ms: int,
                       visible: str = "no") -> dict:
    """缺席行照样落台账（缺席也是数据）——计数全零、两稿 hash 空，不许拿空稿当有稿。"""
    body = {"task": task, "status": "absent", "backend": backend, "model": model,
            "red_hash": "", "blue_hash": "",
            "red_only": 0, "blue_only": 0, "same_divergent": 0, "same_agree": 0,
            "elapsed_ms": max(0, int(elapsed_ms)), "absent_reason": reason,
            "peer_book_visible": visible}
    return append_ledger_row(body, ledger_path, policy)


def stats(ledger_path: Path | None = None, policy: dict | None = None) -> dict:
    """累计读数：任务数／差异计数分布／每任务红蓝各自论断数（现算，不抄）。"""
    policy = policy or load_policy()
    path = (Path(ledger_path) if ledger_path
            else PATHS.resolve_declared(str(policy["ledger"]["path"])))
    rows, problems = load_ledger(path)
    buckets = list(policy["diff"]["buckets"])
    by_status: dict[str, int] = {}
    distribution = {b: 0 for b in buckets}
    per_task: list[dict] = []
    for row in rows:
        status = str(row.get("status", ""))
        by_status[status] = by_status.get(status, 0) + 1
        for b in buckets:
            distribution[b] += int(row.get(b, 0) or 0)
        divergent = int(row.get("same_divergent", 0) or 0)
        agree = int(row.get("same_agree", 0) or 0)
        per_task.append({
            "task": str(row.get("task", "")),
            "status": status,
            "backend": str(row.get("backend", "")),
            "model": str(row.get("model", "")),
            "red_items": int(row.get("red_only", 0) or 0) + divergent + agree,
            "blue_items": int(row.get("blue_only", 0) or 0) + divergent + agree,
            "absent_reason": str(row.get("absent_reason", "")),
            "elapsed_ms": int(row.get("elapsed_ms", 0) or 0),
        })
    return {"tasks": len(rows), "by_status": by_status,
            "diff_distribution": distribution, "per_task": per_task,
            "problems": problems}


def render_templates(policy: dict) -> dict[str, str]:
    """渲红蓝任务书模板样例（本批只给样例：真红蓝对垒归主编排另派）。"""
    tpl = policy.get("task_template", {})
    return {"red": str(tpl.get("red", "")), "blue": str(tpl.get("blue", ""))}


# ==========================================================================
# 自检面（--selftest：负例内存自证，闸可杀）
# ==========================================================================
def selftest() -> int:
    problems: list[str] = []
    tally = {"checks": 0, "negatives": 0}

    def rec(name: str, ok: bool, detail: str = "") -> None:
        tally["checks"] += 1
        if not ok:
            problems.append(f"{name}：{detail}")

    def neg(name: str, ok: bool, detail: str = "") -> None:
        tally["negatives"] += 1
        rec(name, ok, detail)

    policy = load_policy()
    with tempfile_dir() as td:
        red = td / "r.md"
        blue = td / "b.md"
        bad = td / "bad.md"
        red.write_text("# 红\n\n1. 甲击。\n2. 乙击。\n3. 丙击。\n", encoding="utf-8")
        blue.write_text("# 蓝\n\n1. 甲论断（异）。\n4. 丁论断。\n", encoding="utf-8")
        bad.write_text("# 红\n\n附：蓝书在别处。\n", encoding="utf-8")
        led = td / ("led" + LEDGER_SUFFIX)

        neg("后端闭集越型即拒",
            _raises(lambda: run(red, blue, backend="nope", cwd=str(td),
                                out_dir=td / "out", policy=policy,
                                ledger_path=led), RedblueError),
            "越型后端没被拒")
        neg("任务书交叉引用即拒",
            _raises(lambda: run(bad, blue, backend=policy["backend"]["default"],
                                cwd=str(td), out_dir=td / "out", policy=policy,
                                ledger_path=led), RedblueError),
            "交叉引用书没被拒")

        tables = diff_tables(red.read_text(encoding="utf-8"),
                             blue.read_text(encoding="utf-8"), policy)
        counts = counts_of(tables)
        rec("差异对表恰数", counts == {"red_only": 2, "blue_only": 1,
                                       "same_divergent": 1, "same_agree": 0},
            f"计数不合：{counts}")
        first = render_diff_table(tables, policy)
        rec("差异表重放同分", first == render_diff_table(tables, policy),
            "同两稿重渲不同")

        body = {f: "" for f in ledger_body_fields(policy)}
        body.update({"task": "t", "status": "ok", "backend": "mcode-exec", "model": "m",
                     "red_hash": "a", "blue_hash": "b", "red_only": 0, "blue_only": 0,
                     "same_divergent": 0, "same_agree": 0, "elapsed_ms": 1,
                     "absent_reason": ""})
        bad = dict(body)
        bad["rogue"] = 1
        neg("台账多键即拒",
            _raises(lambda: append_ledger_row(bad, led, policy), RedblueError),
            "多键行没被拒")
        bad2 = dict(body)
        bad2.pop("model")
        neg("台账缺键即拒",
            _raises(lambda: append_ledger_row(bad2, led, policy), RedblueError),
            "缺键行没被拒")
        bad3 = dict(body)
        bad3["status"] = "absent"
        bad3["absent_reason"] = "瞎编的缺席"
        neg("缺席理由越闭集即拒",
            _raises(lambda: append_ledger_row(bad3, led, policy), RedblueError),
            "越闭集缺席理由没被拒")

    for p in problems:
        print(f"  [RED] {p}")
    if problems:
        return emit("reject", {"problems": problems}, 1)
    print(f"  红蓝自检绿（{tally['checks']} 型自证，其中负例 {tally['negatives']} 型）")
    return emit("ok", {"checks": tally["checks"], "negatives": tally["negatives"]}, 0)


def _raises(fn, exc_type) -> bool:
    try:
        fn()
    except exc_type:
        return True
    except Exception:  # noqa: BLE001  别的异常也算「没按口径拒」
        return False
    return False


class tempfile_dir:
    """最小临时目录上下文（自检面用；不引三方件）。"""

    def __enter__(self) -> Path:
        import tempfile
        self._tmp = tempfile.TemporaryDirectory(prefix="sih-redblue-selftest-")
        return Path(self._tmp.name)

    def __exit__(self, *exc) -> None:
        self._tmp.cleanup()


# ==========================================================================
# 命令面
# ==========================================================================
USAGE = ("redblue run <红书> <蓝书> --backend <名> --cwd <dir> --out <dir>"
         " | redblue diff <红稿> <蓝稿> --out <file> | redblue stats"
         " | redblue templates --out <dir> | redblue --selftest")


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(f"用法：{USAGE}")
        return emit("usage", USAGE, 2)
    cmd, rest = argv[0], list(argv[1:])
    try:
        policy = load_policy()
    except RedblueError as exc:
        return emit("reject", str(exc), 1)

    if cmd == "--selftest":
        return selftest()

    if cmd == "run":
        return _cmd_run(rest, policy)
    if cmd == "diff":
        return _cmd_diff(rest, policy)
    if cmd == "stats":
        return _cmd_stats(rest, policy)
    if cmd == "templates":
        return _cmd_templates(rest, policy)
    print(f"用法：{USAGE}")
    return emit("usage", USAGE, 2)


def _flag(rest: list[str], name: str, default: str | None = None) -> str | None:
    if name in rest:
        i = rest.index(name)
        if i + 1 < len(rest):
            return rest[i + 1]
    return default


def _cmd_run(rest: list[str], policy: dict) -> int:
    positional = [a for a in rest if not a.startswith("--")]
    if len(positional) < 2:
        return emit("usage", "run <红书> <蓝书> …", 2)
    red_book, blue_book = Path(positional[0]), Path(positional[1])
    backend = _flag(rest, "--backend", policy["backend"]["default"])
    cwd = _flag(rest, "--cwd", str(ROOT))
    out_dir = _flag(rest, "--out", str(PATHS.join("generated", "redblue", "out")))
    model = _flag(rest, "--model", "")
    task = _flag(rest, "--task", "")
    timeout = _flag(rest, "--timeout", "")
    ledger = _flag(rest, "--ledger", "")
    try:
        result = run(red_book, blue_book, backend=str(backend), cwd=str(cwd),
                     out_dir=Path(str(out_dir)), model=str(model or ""), policy=policy,
                     ledger_path=Path(str(ledger)) if ledger else None,
                     timeout=int(timeout) if timeout else None,
                     task=str(task) if task else None)
    except (RedblueError, OSError) as exc:
        return emit("reject", str(exc), 1)
    if result["status"] == "absent":
        print(f"  缺席（{result['absent_reason']}）——如实记缺席行，不冒充成功")
        return emit("absent", result, 1)
    print(f"  红蓝一单跑完｜{result['task']}｜{result['backend']}｜模型 {result['model'] or '缺省'}"
          f"｜红独有 {result['counts']['red_only']}／蓝独有 {result['counts']['blue_only']}"
          f"／同题分歧 {result['counts']['same_divergent']}／同题同判 {result['counts']['same_agree']}"
          f"｜{result['elapsed_ms']}ms")
    return emit("ok", result, 0)


def _cmd_diff(rest: list[str], policy: dict) -> int:
    positional = [a for a in rest if not a.startswith("--")]
    if len(positional) < 2:
        return emit("usage", "diff <红稿> <蓝稿> --out <file>", 2)
    red = Path(positional[0]).read_text(encoding="utf-8")
    blue = Path(positional[1]).read_text(encoding="utf-8")
    tables = diff_tables(red, blue, policy)
    text = render_diff_table(tables, policy)
    out = _flag(rest, "--out")
    if out:
        p = Path(out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    else:
        print(text)
    return emit("ok", {"counts": counts_of(tables)}, 0)


def _cmd_stats(rest: list[str], policy: dict) -> int:
    ledger = _flag(rest, "--ledger")
    st = stats(Path(str(ledger)) if ledger else None, policy)
    print(f"  红蓝台账｜任务数 {st['tasks']}｜状态 " +
          "、".join(f"{k} {v}" for k, v in sorted(st["by_status"].items())) +
          "｜差异计数 " + "、".join(f"{k} {v}" for k, v in st["diff_distribution"].items()))
    for row in st["per_task"]:
        print(f"  - {row['task']}｜{row['status']}｜红 {row['red_items']} 击／"
              f"蓝 {row['blue_items']} 条" + (f"｜缺席：{row['absent_reason']}"
                                              if row["absent_reason"] else ""))
    return emit("ok", st, 0)


def _cmd_templates(rest: list[str], policy: dict) -> int:
    out = _flag(rest, "--out")
    tpl = render_templates(policy)
    if not out:
        print(tpl["red"])
        return emit("ok", {"seats": list(tpl)}, 0)
    d = Path(out)
    d.mkdir(parents=True, exist_ok=True)
    (d / "red-task.md").write_text(tpl["red"], encoding="utf-8")
    (d / "blue-task.md").write_text(tpl["blue"], encoding="utf-8")
    print(f"  模板样例已渲：{d}/red-task.md、{d}/blue-task.md")
    return emit("ok", {"out": str(d)}, 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
