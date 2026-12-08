#!/usr/bin/env python3
"""方向受理（direction）——人一句话不是公理：原文留存→拆条款→五闸→冻结→人签。

用法：
    python3 direction.py intake --id <id> --text "<逐字原文>" --source "<谁+时间+出处>" [--goal <goal_id>]
    python3 direction.py decompose --id <id> --file <clauses.toml>
    python3 direction.py check --id <id>
    python3 direction.py freeze --id <id>
    python3 direction.py sign --id <id> --by moc
    python3 direction.py list
    python3 direction.py show --id <id> [--check]
    python3 direction.py gate            # 新裁定必须指到已签方向（历史不追溯）
    python3 direction.py probe <name>    # 负例夹具（真跑真红；1＝闸已红，0＝没杀红）
退出码：0＝绿/成功；1＝红/违例；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据全部住 direction-law.toml（core_law 键）（数据），代码只求值。记录只追加：
每方向一件 directions/（core_law 键下）<id>.ndjson，逐行 prev/hash 哈希链；原文以
base64 字节面＋sha256 双封。五闸：G1 原文留存／G2 条款可判定／G3 冲突对表／
G4 目标偏移／G5 闸可杀。未过五闸的方向只能记为草稿，不得当判据用；方向签
只许 --by moc（机器只能代录，不能代签）。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（沙箱根也经它取键）

TOOL = "direction"
#: 记录件后缀（与在册账本同后缀，从文件键派生；本件不写布局字面）。
RECORD_SUFFIX = os.path.splitext(PATHS.rel("gate_ledger"))[1]


def _self_rel() -> str:
    """本件相对串：新键 direction_src 未登记（旧树）时按 toolkit_devices＋direction.py 兜底。"""
    try:
        return PATHS.rel("direction_src")
    except pathreg.PathregError:
        return PATHS.rel("toolkit_devices", "direction.py")

#: 负例夹具的自跑命令前缀（本件落点由模块键给出；值仍是 run:<本件路径>::probe）。
RUN_PREFIX = "run:" + _self_rel() + "::probe "


def _paths_for(root: Path = ROOT):
    """按根取逻辑句柄：生产根用本件句柄；沙箱根复用真注册表（R77.1-3）。"""
    root = Path(root).resolve()
    if root == ROOT:
        return PATHS
    return pathreg.Registry(root, registry_path=PATHS.registry_path)


class DirectionError(Exception):
    """方向受理面的红（失败关闭，不猜、不默认）。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


# ==========================================================================
# 基础：规范化序列化与哈希
# ==========================================================================
def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def row_hash(body: dict, prev: str) -> str:
    core = {k: v for k, v in body.items() if k not in ("prev", "hash")}
    return sha256_text(prev + "|" + canon(core))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ==========================================================================
# 判据装载（失败关闭）
# ==========================================================================
def policy_path(root: Path = ROOT) -> Path:
    return _paths_for(root).join("core_law", "direction-law.toml")


def load_policy(path: Path | None = None) -> dict:
    path = Path(path or policy_path())
    if not path.is_file():
        raise DirectionError(f"判据件缺件：{path}（fail-closed）")
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise DirectionError(f"判据件解析失败：{exc}") from exc
    for section in ("registry", "schema", "store", "gates", "acceptance",
                    "negative", "conflict", "target", "signing", "gate"):
        if not isinstance(doc.get(section), dict):
            raise DirectionError(f"判据件缺 [{section}] 段（fail-closed）")
    schema = doc["schema"]
    events = schema.get("events")
    fields = schema.get("clause_fields")
    if not isinstance(events, list) or len(set(events)) != len(events) or not events:
        raise DirectionError("判据件 [schema].events 不合法")
    if not isinstance(fields, list) or len(set(fields)) != len(fields) or not fields:
        raise DirectionError("判据件 [schema].clause_fields 不合法")
    if doc["signing"].get("signer") != "moc":
        raise DirectionError("判据件 [signing].signer 必须为 moc（方向签只许人）")
    if doc["negative"].get("expected_exit") != 1:
        raise DirectionError("判据件 [negative].expected_exit 必须为 1")
    return doc


# ==========================================================================
# 目标册
# ==========================================================================
def load_goals(root: Path = ROOT, policy: dict | None = None) -> tuple[dict, list[str]]:
    policy = policy or load_policy(policy_path(root))
    path = _paths_for(root).resolve_declared(policy["store"]["goals"])
    problems: list[str] = []
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return {}, [f"目标册读不了（fail-closed）：{exc}"]
    goals: dict[str, dict] = {}
    rows = doc.get("goal")
    if not isinstance(rows, list) or not rows:
        return {}, ["目标册无 [[goal]] 行"]
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            problems.append(f"目标册第 {i} 行不是表")
            continue
        gid = row.get("goal_id")
        if not isinstance(gid, str) or not gid.strip():
            problems.append(f"目标册第 {i} 行缺 goal_id")
            continue
        if gid in goals:
            problems.append(f"目标册 goal_id 重复：{gid}")
        if not isinstance(row.get("statement"), str) or not row["statement"].strip():
            problems.append(f"目标 {gid} 缺 statement")
        if row.get("status") not in ("proposed", "confirmed"):
            problems.append(f"目标 {gid} status 越闭集（proposed/confirmed）")
        goals[gid] = row
    return goals, problems


# ==========================================================================
# 记录：只追加 + 哈希链
# ==========================================================================
def directions_dir(root: Path, policy: dict) -> Path:
    return _paths_for(root).resolve_declared(policy["store"]["dir"])


def record_path(did: str, root: Path = ROOT, policy: dict | None = None) -> Path:
    policy = policy or load_policy(policy_path(root))
    return directions_dir(root, policy) / f"{did}{RECORD_SUFFIX}"


def load_direction(did: str, root: Path = ROOT,
                   policy: dict | None = None) -> tuple[dict | None, list[str]]:
    policy = policy or load_policy(policy_path(root))
    path = record_path(did, root, policy)
    if not path.is_file():
        return None, [f"方向记录不存在：{path.relative_to(root)}"]
    genesis = str(policy["store"]["genesis"])
    events = policy["schema"]["events"]
    problems: list[str] = []
    rows: list[dict] = []
    prev = genesis
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {i} 行不是 JSON（{exc}）")
            continue
        if not isinstance(row, dict):
            problems.append(f"第 {i} 行不是对象")
            continue
        if row.get("id") != did:
            problems.append(f"第 {i} 行 id 与文件名不符（{row.get('id')!r}）")
        if row.get("event") not in events:
            problems.append(f"第 {i} 行事件越闭集 {events}：{row.get('event')!r}")
        if row.get("prev") != prev:
            problems.append(f"第 {i} 行 prev 链断")
        if row.get("hash") != row_hash(row, str(row.get("prev", ""))):
            problems.append(f"第 {i} 行 hash 对不上（记录被改过）")
        prev = str(row.get("hash", prev))
        rows.append(row)

    intakes = [r for r in rows if r.get("event") == "intake"]
    decomposes = [r for r in rows if r.get("event") == "decompose"]
    freezes = [r for r in rows if r.get("event") == "freeze"]
    signs = [r for r in rows if r.get("event") == "sign"]
    if len(intakes) != 1:
        problems.append(f"intake 事件须恰一条（现 {len(intakes)}）")
    if len(intakes) > 1:
        problems.append("同一方向多次 intake 即伪造入口（只追加不许重开）")
    if not decomposes:
        status = "draft"
    elif not freezes:
        status = "decomposed"
    elif not signs:
        status = "frozen"
    else:
        status = "signed"

    rec = {"id": did, "path": path, "events": rows, "status": status,
           "problems": problems}
    if intakes:
        take = intakes[0]
        rec.update({"text": take.get("text"), "text_b64": take.get("text_b64"),
                    "text_sha256": take.get("text_sha256"),
                    "source": take.get("source"), "goal": take.get("goal"),
                    "ts": take.get("ts")})
    if decomposes:
        dec = decomposes[-1]
        rec["clauses"] = dec.get("clauses")
        rec["clauses_sha256"] = dec.get("clauses_sha256")
    if freezes:
        rec["frozen_hash"] = freezes[-1].get("frozen_hash")
        rec["frozen_at"] = freezes[-1].get("ts")
    if signs:
        rec["sign"] = signs[-1]
    return rec, problems


def append_event(did: str, event: str, payload: dict, root: Path = ROOT,
                 policy: dict | None = None) -> dict:
    policy = policy or load_policy(policy_path(root))
    rec, problems = load_direction(did, root, policy)
    if rec is not None and problems:
        raise DirectionError("记录链坏了，拒绝追加：" + "；".join(problems[:3]))
    prev = rec["events"][-1]["hash"] if rec and rec["events"] else \
        str(policy["store"]["genesis"])
    body = {"event": event, "id": did, **payload}
    body["prev"] = prev
    body["hash"] = row_hash(body, prev)
    path = record_path(did, root, policy)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
    return body


# ==========================================================================
# 业务写入口（CLI 与夹具共用）
# ==========================================================================
def do_intake(did: str, text: str, source: str, goal: str | None,
              root: Path = ROOT, policy: dict | None = None) -> dict:
    policy = policy or load_policy(policy_path(root))
    if not re.fullmatch(policy["schema"]["id_re"], did or ""):
        raise DirectionError(f"方向 id 不合 {policy['schema']['id_re']}：{did!r}")
    if not isinstance(text, str) or text == "":
        raise DirectionError("原文不得为空（逐字留档，不许摘要）")
    if not isinstance(source, str) or not source.strip():
        raise DirectionError("source 不得为空（须写谁＋时间＋出处）")
    path = record_path(did, root, policy)
    if path.is_file():
        raise DirectionError(f"方向 {did} 已存在（只追加，不许重开入口）")
    if goal:
        goals, gproblems = load_goals(root, policy)
        if gproblems:
            raise DirectionError("目标册不可用：" + "；".join(gproblems[:2]))
        if goal not in goals:
            raise DirectionError(f"goal 不在目标册：{goal}")
    raw = text.encode("utf-8")
    body = append_event(did, "intake", {
        "text": text,
        "text_b64": base64.b64encode(raw).decode("ascii"),
        "text_sha256": sha256_bytes(raw),
        "source": source,
        "goal": goal or "",
        "ts": _now(),
    }, root, policy)
    return body


def _normalize_clauses(doc: dict, policy: dict) -> list[dict]:
    rows = doc.get("clause")
    if not isinstance(rows, list) or not rows:
        raise DirectionError("条款集须有至少一条 [[clause]]")
    required = list(policy["schema"]["clause_fields"])
    optional = list(policy["schema"].get("clause_optional") or [])
    relations = set(policy["schema"]["relation_values"])
    out: list[dict] = []
    seen: set[str] = set()
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise DirectionError(f"第 {i} 条条款不是表")
        keys = set(row)
        missing = [k for k in required if k not in keys]
        extra = sorted(keys - set(required) - set(optional))
        if missing:
            raise DirectionError(f"第 {i} 条条款缺键 {missing}")
        if extra:
            raise DirectionError(f"第 {i} 条条款多键 {extra}（闭集，防走私）")
        clause = {}
        for key in required:
            value = row.get(key)
            if not isinstance(value, str):
                raise DirectionError(f"第 {i} 条条款 {key} 须是字符串")
            clause[key] = value
        cid = clause["clause_id"].strip()
        if not cid:
            raise DirectionError(f"第 {i} 条条款 clause_id 为空")
        if cid in seen:
            raise DirectionError(f"条款 id 重复：{cid}")
        seen.add(cid)
        conflicts = row.get("conflicts", [])
        if not isinstance(conflicts, list):
            raise DirectionError(f"条款 {cid} 的 conflicts 须是数组")
        norm_conflicts = []
        for j, con in enumerate(conflicts, start=1):
            if not isinstance(con, dict):
                raise DirectionError(f"条款 {cid} conflicts 第 {j} 项不是表")
            if set(con) != {"ref", "relation", "note"}:
                raise DirectionError(f"条款 {cid} conflicts 第 {j} 项键须恰为 ref/relation/note")
            if not all(isinstance(con[k], str) and con[k].strip()
                       for k in ("ref", "relation", "note")):
                raise DirectionError(f"条款 {cid} conflicts 第 {j} 项三键均须非空字符串")
            if con["relation"] not in relations:
                raise DirectionError(f"条款 {cid} conflicts 关系越闭集 {sorted(relations)}")
            norm_conflicts.append({"ref": con["ref"].strip(),
                                   "relation": con["relation"],
                                   "note": con["note"].strip()})
        if norm_conflicts:
            clause["conflicts"] = norm_conflicts
        out.append(clause)
    return out


def do_decompose(did: str, clauses: list[dict], root: Path = ROOT,
                 policy: dict | None = None) -> dict:
    policy = policy or load_policy(policy_path(root))
    rec, problems = load_direction(did, root, policy)
    if rec is None:
        raise DirectionError((problems or ["记录不存在"])[0])
    if problems:
        raise DirectionError("记录链坏了，拒绝追加：" + "；".join(problems[:3]))
    if rec["status"] in ("frozen", "signed"):
        raise DirectionError("已冻结/已签方向不许改条款（条款集变动＝重新走程序）")
    body = append_event(did, "decompose", {
        "clauses": clauses,
        "clauses_sha256": sha256_text(canon(clauses)),
        "ts": _now(),
    }, root, policy)
    return body


# ==========================================================================
# 五闸：纯判据函数（夹具可直接调，避免负例递归）
# ==========================================================================
def known_sources(root: Path) -> dict[str, set[str]]:
    """在册法源引用面：fact_id／axiom_id／裁定 slug。装载即验，读不了即红。"""
    facts: set[str] = set()
    axioms: set[str] = set()
    rulings: set[str] = set()
    hand = _paths_for(root)
    reg = hand.join("core_law", "enforcement-registry.toml")
    try:
        doc = tomllib.loads(reg.read_text(encoding="utf-8"))
        facts = {str(e.get("fact_id")) for e in doc.get("entry", [])
                 if e.get("fact_id")}
    except (OSError, tomllib.TOMLDecodeError):
        pass
    axi_dir = hand.join("core_law", "axioms")
    for path in sorted(axi_dir.glob("*.toml")):
        try:
            doc = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        for row in doc.get("axiom", []):
            if row.get("axiom_id"):
                axioms.add(str(row["axiom_id"]))
    rul_dir = hand.join("core_law", "rulings")
    rulings = {p.stem for p in rul_dir.glob("*.md")}
    policies = {p.relative_to(root).as_posix()
                for p in sorted(hand.get("core_law").glob("*.toml"))}
    return {"fact": facts, "axiom": axioms, "ruling": rulings,
            "policy": policies}


def detect_refs(text: str, policy: dict, known: dict[str, set[str]]) -> set[str]:
    """从一段文字里抽具名法源引用（只认在册者，避免把普通词当引用）。"""
    refs: set[str] = set()
    for fid in re.findall(policy["conflict"]["fact_re"], text):
        if fid in known["fact"]:
            refs.add(fid)
    for aid in re.findall(policy["conflict"]["axiom_re"], text):
        if aid in known["axiom"]:
            refs.add(aid)
    for slug in re.findall(policy["conflict"]["ruling_re"], text):
        if slug in known["ruling"]:
            refs.add(slug)
    for path in re.findall(rf"({PATHS.rel('core_law')}/[A-Za-z0-9_.-]+\.toml)", text):
        if path in known.get("policy", set()):
            refs.add(path)
    return refs


def _clause_text(clause: dict) -> str:
    return "\n".join(str(clause.get(k, "")) for k in
                     ("statement", "acceptance", "negative", "trace", "rollback"))


def gate_names(root: Path = ROOT) -> set[str]:
    sys.path.insert(0, str(_paths_for(root).get("toolkit_devices")))
    import gates  # 门名真身＝py/gates.py GATES；门跑时即在跑它
    return {name for name, _, _ in gates.GATES}


def _cli_rows(root: Path = ROOT) -> list[dict]:
    hand = _paths_for(root)
    sys.path.insert(0, str(hand.get("toolkit_devices")))
    import cli_registry as cr
    rows, problems = cr.load(hand.join("core_law", "cli-registry.toml"))
    if problems:
        raise DirectionError("CLI 注册表不可载：" + "；".join(problems[:2]))
    return rows


def acceptance_problem(acc: str, policy: dict,
                       run_root: Path = ROOT) -> str | None:
    """验收真能跑；run_root＝工具所在仓（夹具里 store 在临时目录，工具仍在本仓）。"""
    if not acc.strip():
        return "acceptance 为空（条款不可判定）"
    try:
        if acc.startswith("gate:"):
            name = acc[len("gate:"):].strip()
            if name not in gate_names(run_root):
                return f"验收点名不存在的门 {name!r}（门表查无此门）"
            return None
        if acc.startswith("cli:"):
            name = acc[len("cli:"):].strip()
            if name not in {row["name"] for row in _cli_rows(run_root)}:
                return f"验收点名不在册工具 {name!r}（CLI 注册表查无此件）"
            return None
        if acc.startswith("run:"):
            rest = acc[len("run:"):]
            if "::" not in rest:
                return "run: 形须为 run:<相对路径>::<参数>"
            rel, argstr = rest.split("::", 1)
            path = (Path(run_root) / rel).resolve()
            try:
                path.relative_to(Path(run_root).resolve())
            except ValueError:
                return f"run: 路径越出仓根：{rel}"
            if not path.is_file():
                return f"run: 脚本不在盘：{rel}"
            registered = {row["path"] for row in _cli_rows(run_root)}
            if rel not in registered:
                return f"run: 脚本不在 CLI 注册表：{rel}"
            argv = [sys.executable, str(path)]
            argv += list(policy["acceptance"]["dry_run_args"])
            proc = subprocess.run(argv, cwd=str(run_root), capture_output=True,
                                  text=True,
                                  timeout=int(policy["acceptance"]["timeout_s"]))
            if proc.returncode not in policy["acceptance"]["dry_run_ok_exit"]:
                tail = (proc.stderr or proc.stdout).strip().splitlines()
                return (f"验收干跑不通过（{rel} 退出 {proc.returncode}）："
                        f"{tail[-1][:120] if tail else '无输出'}")
            return None
        return f"验收形式不在闭集：{acc!r}（须 gate:/cli:/run:）"
    except subprocess.TimeoutExpired:
        return f"验收干跑超时：{acc[:80]}"
    except (OSError, DirectionError) as exc:
        return f"验收跑不起来：{exc}"


def run_negative(neg: str, policy: dict,
                 run_root: Path = ROOT) -> tuple[bool, str]:
    """负例真跑：退出码恰为 expected_exit(1) 才算「闸可杀」。"""
    if not neg.startswith("run:"):
        return False, f"负例形式不在闭集：{neg!r}（须 run:<相对路径>::<参数>）"
    rest = neg[len("run:"):]
    if "::" not in rest:
        return False, "run: 形须为 run:<相对路径>::<参数>"
    rel, argstr = rest.split("::", 1)
    path = (Path(run_root) / rel).resolve()
    try:
        path.relative_to(Path(run_root).resolve())
    except ValueError:
        return False, f"负例路径越出仓根：{rel}"
    if not path.is_file():
        return False, f"负例脚本不在盘：{rel}"
    try:
        argv = [sys.executable, str(path), *shlex.split(argstr)]
    except ValueError as exc:
        return False, f"负例参数解析失败：{exc}"
    env = dict(os.environ)
    py_dir = str(_paths_for(run_root).get("toolkit_devices"))
    env["PYTHONPATH"] = py_dir + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    try:
        proc = subprocess.run(argv, cwd=str(run_root), env=env, capture_output=True,
                              text=True, timeout=int(policy["negative"]["timeout_s"]))
    except subprocess.TimeoutExpired:
        return False, f"负例超时：{neg[:80]}"
    except OSError as exc:
        return False, f"负例跑不起来：{exc}"
    tail = (proc.stdout + proc.stderr).strip().splitlines()
    expect = int(policy["negative"]["expected_exit"])
    if proc.returncode == expect:
        return True, f"负例真红（退出 {proc.returncode}）"
    if proc.returncode == 0:
        return False, "负例未杀红（退出 0：违反条款时闸没红）"
    return False, (f"负例跑不起来（退出 {proc.returncode}）："
                   f"{tail[-1][:120] if tail else '无输出'}")


def g1_problems(rec: dict, load_problems: list[str],
                policy: dict) -> list[str]:
    out = list(load_problems)
    text = rec.get("text")
    b64 = rec.get("text_b64")
    sealed = rec.get("text_sha256")
    if not isinstance(text, str) or text == "":
        return out + ["原文缺失（intake 未落或被人抹掉）"]
    if not isinstance(b64, str) or not b64:
        return out + ["原文字节面 text_b64 缺失"]
    if not isinstance(sealed, str) or not sealed:
        return out + ["原文哈希 text_sha256 缺失"]
    try:
        raw = base64.b64decode(b64, validate=True)
    except (ValueError, TypeError) as exc:
        return out + [f"原文字节面解不开：{exc}"]
    if raw != text.encode("utf-8"):
        out.append("原文文本与字节面不一致（有人改过正文）")
    if sha256_bytes(raw) != sealed:
        out.append("原文字节哈希对不上（原文被改写——逐字留存闸红）")
    if sha256_text(text) != sealed:
        out.append("原文文本哈希对不上（原文被改写——逐字留存闸红）")
    return out


def g2_problems(clauses: list[dict], policy: dict,
                run_root: Path = ROOT) -> list[str]:
    if not clauses:
        return ["条款集为空（decompose 未落或被人抹掉）"]
    out: list[str] = []
    for clause in clauses:
        cid = clause.get("clause_id", "?")
        acc = str(clause.get("acceptance", ""))
        problem = acceptance_problem(acc, policy, run_root)
        if problem:
            out.append(f"{cid}：{problem}")
    return out


def g3_problems(clauses: list[dict], policy: dict,
                known: dict[str, set[str]]) -> list[str]:
    out: list[str] = []
    prefixes = tuple(policy["conflict"].get("ref_prefixes") or ())
    relations = set(policy["schema"]["relation_values"])

    def norm(ref: str) -> str:
        for prefix in prefixes:
            if ref.startswith(prefix):
                return ref[len(prefix):]
        return ref

    all_known = (known["fact"] | known["axiom"] | known["ruling"]
                 | known.get("policy", set()))
    for clause in clauses:
        cid = clause.get("clause_id", "?")
        refs = detect_refs(_clause_text(clause), policy, known)
        declared: dict[str, dict] = {}
        for con in clause.get("conflicts") or []:
            key = norm(con["ref"])
            declared[key] = con
            if con["relation"] not in relations:
                out.append(f"{cid}：对照 {con['ref']} 的关系越闭集")
            if key not in all_known:
                out.append(f"{cid}：对照对象 {con['ref']} 不在册（不造参照物）")
        for ref in sorted(refs):
            if ref not in declared:
                out.append(f"{cid}：点名了在册法源 {ref}，却没有声明 "
                           f"supersedes／consistent 及对照（未声明即红）")
    return out


def _cjk_bigrams(text: str) -> set[str]:
    chars = re.findall(r"[\u4e00-\u9fff]", text)
    if len(chars) < 2:
        return set()
    return {chars[i] + chars[i + 1] for i in range(len(chars) - 1)}


def scope_tokens(statement: str, policy: dict,
                 known: dict[str, set[str]]) -> set[str]:
    """statement 中「不得超出 trace」的具名单元：数字／引号短语／代码词／法源引用。"""
    tokens: set[str] = set()
    patterns = set(policy["target"].get("scope_patterns") or [])
    if "numeric" in patterns:
        tokens |= set(re.findall(r"\d+(?:\.\d+)?", statement))
    if "quoted" in patterns:
        for pat in (r"「([^」]+)」", r"“([^”]+)”", r'"([^"]+)"'):
            tokens |= set(re.findall(pat, statement))
    if "code_token" in patterns:
        tokens |= {t for t in re.findall(r"[A-Za-z_][A-Za-z0-9_.-]{3,}", statement)}
    if "named_ref" in patterns:
        tokens |= detect_refs(statement, policy, known)
    return {t for t in tokens if t.strip()}


def g4_problems(clauses: list[dict], text: str, goals: dict,
                policy: dict, known: dict[str, set[str]]) -> list[str]:
    out: list[str] = []
    min_chars = int(policy["target"]["trace_min_chars"])
    min_ratio = float(policy["target"]["bigram_min_ratio"])
    for clause in clauses:
        cid = clause.get("clause_id", "?")
        trace = str(clause.get("trace", ""))
        statement = str(clause.get("statement", ""))
        rollback = str(clause.get("rollback", ""))
        serves = str(clause.get("serves", ""))
        if not trace.strip():
            out.append(f"{cid}：trace 为空（条款无原文出处）")
            continue
        if trace not in text:
            out.append(f"{cid}：trace 不是原文逐字子串（加料／改写即红）")
            continue
        if len(trace) < min_chars:
            out.append(f"{cid}：trace 过短（{len(trace)} < {min_chars}）")
        if not statement.strip():
            out.append(f"{cid}：statement 为空")
        if not rollback.strip():
            out.append(f"{cid}：rollback 为空（无回退路径的条款不生效）")
        if not serves.strip():
            out.append(f"{cid}：serves 为空")
        elif serves not in goals:
            out.append(f"{cid}：serves 指向不存在的目标 {serves!r}")
        for tok in sorted(scope_tokens(statement, policy, known)):
            if tok not in trace:
                out.append(f"{cid}：statement 里的 {tok!r} 不在 trace 里"
                           f"（超出原文能支撑的范围）")
        bigrams = _cjk_bigrams(statement)
        if bigrams:
            hit = sum(1 for bg in bigrams if bg in trace)
            ratio = hit / len(bigrams)
            if ratio < min_ratio:
                out.append(f"{cid}：statement 的原文覆盖率 {ratio:.2f} < {min_ratio}"
                           f"（疑似加料／改写，trace 只支撑 {hit}/{len(bigrams)} 个二字组）")
    return out


def g5_problems(clauses: list[dict], policy: dict,
                run_root: Path = ROOT) -> list[str]:
    out: list[str] = []
    for clause in clauses:
        cid = clause.get("clause_id", "?")
        neg = str(clause.get("negative", ""))
        if not neg.strip():
            out.append(f"{cid}：negative 为空（只有正例的条款不算条款）")
            continue
        ok, detail = run_negative(neg, policy, run_root)
        if not ok:
            out.append(f"{cid}：{detail}")
    return out


def run_check(did: str, root: Path = ROOT,
              policy: dict | None = None,
              run_root: Path = ROOT) -> dict:
    policy = policy or load_policy(policy_path(root))
    rec, load_problems = load_direction(did, root, policy)
    gates = {gid: {"name": policy["gates"]["names"][gid], "ok": False,
                   "findings": []}
             for gid in policy["gates"]["ids"]}
    if rec is None:
        for gid in gates:
            gates[gid]["findings"] = list(load_problems)
        return {"id": did, "status": "missing", "ok": False, "gates": gates,
                "record": None}
    goals, goal_problems = load_goals(root, policy)
    known = known_sources(run_root)
    clauses = rec.get("clauses") or []
    text = rec.get("text") or ""

    findings = {
        "G1": g1_problems(rec, load_problems, policy),
        "G2": g2_problems(clauses, policy, run_root),
        "G3": g3_problems(clauses, policy, known),
        "G4": g4_problems(clauses, text, goals, policy, known) +
              ([f"目标册不可用：{goal_problems[0]}"] if goal_problems else []),
        "G5": g5_problems(clauses, policy, run_root),
    }
    for gid, problems in findings.items():
        gates[gid]["findings"] = problems
        gates[gid]["ok"] = not problems
    ok = all(g["ok"] for g in gates.values())
    return {"id": did, "status": rec["status"], "ok": ok, "gates": gates,
            "record": rec}


def print_check(result: dict) -> None:
    for gid, gate in result["gates"].items():
        mark = "绿" if gate["ok"] else "红"
        print(f"  [{mark}] {gid} {gate['name']}")
        for finding in gate["findings"]:
            print(f"        - {finding}")


# ==========================================================================
# 冻结与签名
# ==========================================================================
def do_freeze(did: str, root: Path = ROOT,
              policy: dict | None = None) -> dict:
    policy = policy or load_policy(policy_path(root))
    rec, problems = load_direction(did, root, policy)
    if rec is None:
        raise DirectionError((problems or ["记录不存在"])[0])
    if problems:
        raise DirectionError("记录链坏了，拒绝冻结：" + "；".join(problems[:3]))
    if rec["status"] in ("frozen", "signed"):
        want = rec.get("frozen_hash")
        now = sha256_text(canon(rec.get("clauses") or []))
        if want == now:
            return {"id": did, "status": rec["status"], "frozen_hash": want,
                    "note": "已冻结，条款哈希未变"}
        raise DirectionError("已冻结但条款哈希变了（冻结后改条款即红，须重新走程序）")
    result = run_check(did, root, policy)
    if not result["ok"]:
        reds = [gid for gid, g in result["gates"].items() if not g["ok"]]
        print_check(result)
        raise DirectionError(f"五闸未全绿，不许冻结：红 {reds}")
    frozen = sha256_text(canon(rec.get("clauses") or []))
    append_event(did, "freeze", {"frozen_hash": frozen, "ts": _now()}, root, policy)
    return {"id": did, "status": "frozen", "frozen_hash": frozen}


def do_sign(did: str, by: str, root: Path = ROOT,
            policy: dict | None = None) -> dict:
    policy = policy or load_policy(policy_path(root))
    signer = str(policy["signing"]["signer"])
    if by != signer:
        raise DirectionError(f"方向签只许 --by {signer}（收到 {by!r}）；"
                             "机器只能代录，不能代签")
    rec, problems = load_direction(did, root, policy)
    if rec is None:
        raise DirectionError((problems or ["记录不存在"])[0])
    if problems:
        raise DirectionError("记录链坏了，拒绝签名：" + "；".join(problems[:3]))
    if rec["status"] == "signed":
        prior = rec.get("sign") or {}
        if prior.get("by") == by and prior.get("frozen_hash") == rec.get("frozen_hash"):
            return {"id": did, "status": "signed",
                    "frozen_hash": rec.get("frozen_hash"), "note": "已签，幂等"}
        raise DirectionError("已签方向不许改签（条款集变动＝重新走程序）")
    if rec["status"] != "frozen":
        raise DirectionError(f"未冻结不许签（现态 {rec['status']}）")
    current = sha256_text(canon(rec.get("clauses") or []))
    if current != rec.get("frozen_hash"):
        raise DirectionError("条款集与冻结哈希不符（冻结后改过条款，不许签名）")
    result = run_check(did, root, policy)
    if not result["ok"]:
        reds = [gid for gid, g in result["gates"].items() if not g["ok"]]
        print_check(result)
        raise DirectionError(f"五闸未全绿，不许签：红 {reds}")
    append_event(did, "sign", {"by": by, "frozen_hash": rec["frozen_hash"],
                               "ts": _now()}, root, policy)
    return {"id": did, "status": "signed", "frozen_hash": rec["frozen_hash"],
            "by": by}


# ==========================================================================
# 新裁定门：签发日 ≥ since 的已签发裁定须指到已签方向（历史不追溯）
# ==========================================================================
def load_rulings(root: Path = ROOT) -> dict[str, str]:
    out: dict[str, str] = {}
    for path in sorted(_paths_for(root).join("core_law", "rulings").glob("*.md")):
        out[path.stem] = path.read_text(encoding="utf-8")
    return out


def git_issue_date(slug: str, root: Path = ROOT) -> str:
    rel = _paths_for(root).rel("core_law", "rulings", f"{slug}.md")
    try:
        proc = subprocess.run(["git", "-C", str(root), "log", "--format=%aI",
                               "--diff-filter=A", "--", rel],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return date.today().isoformat()
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if proc.returncode != 0 or not lines:
        # 未进 git 的裁定＝在制新件，按今天算（fail-closed：须带方向指针）
        return date.today().isoformat()
    return lines[-1][:10]


def gate_violations(rulings: dict[str, str], issue_dates: dict[str, str],
                    root: Path = ROOT, policy: dict | None = None) -> list[dict]:
    policy = policy or load_policy(policy_path(root))
    since = str(policy["gate"]["since"])
    exempt = set(policy["gate"].get("exempt_rulings") or [])
    pointer_re = re.compile(policy["gate"]["pointer_re"])
    out: list[dict] = []
    for slug in sorted(rulings):
        text = rulings[slug]
        head = next((ln for ln in text.splitlines() if ln.strip()), "")
        if head.endswith("（待签）"):
            continue                       # 草稿不签发，不受门管
        issued = str(issue_dates.get(slug) or date.today().isoformat())
        if issued < since or slug in exempt:
            continue
        hits = pointer_re.findall(text)
        if len(hits) != 1:
            out.append({"ruling": slug, "issued": issued,
                        "problem": "缺方向受理指针或指针不唯一"
                                   "（须「方向受理：<id>@<frozen_hash>」恰一行）"})
            continue
        did, frozen = hits[0]
        rec, problems = load_direction(did, root, policy)
        if rec is None:
            out.append({"ruling": slug, "issued": issued, "direction": did,
                        "problem": "指针指向不存在的方向记录"})
            continue
        if problems:
            out.append({"ruling": slug, "issued": issued, "direction": did,
                        "problem": "方向记录链坏：" + problems[0]})
            continue
        if rec["status"] != "signed":
            out.append({"ruling": slug, "issued": issued, "direction": did,
                        "problem": f"方向未签（现态 {rec['status']}）——未签方向不得当判据"})
            continue
        if rec.get("frozen_hash") != frozen:
            out.append({"ruling": slug, "issued": issued, "direction": did,
                        "problem": "指针冻结哈希与已签方向不符"})
            continue
        if (rec.get("sign") or {}).get("by") != policy["signing"]["signer"]:
            out.append({"ruling": slug, "issued": issued, "direction": did,
                        "problem": "方向签署人不是 moc（方向签只许人）"})
    return out


def gate_selftest(root: Path = ROOT, policy: dict | None = None) -> list[str]:
    """门自证（内存/临时目录坏料）：未签方向被引用必红，签后且哈希对上必绿。

    「闸可杀不是自证」：不构造坏料就不许报绿。
    """
    policy = policy or load_policy(policy_path(root))
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="direction-gate-") as td:
        temp_root = Path(td) / "repo"
        base = _paths_for(temp_root).path("core_law")
        base.mkdir(parents=True)
        (base / "direction-law.toml").write_text(
            policy_path(root).read_text(encoding="utf-8"), encoding="utf-8")
        (base / "goals.toml").write_text(
            _paths_for(root).resolve_declared(policy["store"]["goals"]).read_text(encoding="utf-8"),
            encoding="utf-8")
        pol2 = load_policy(base / "direction-law.toml")
        did = "selftest-gate-direction"
        do_intake(did, "本方向只用于门自证，不改任何法源。",
                  "selftest 2026-12-04 fixtures", "G-MATH-MODEL-PARADIGM",
                  temp_root, pol2)
        clause = {"clause_id": "C1",
                  "statement": "本方向只用于门自证，不改任何法源。",
                  "acceptance": "gate:核签",
                  "negative": RUN_PREFIX + "n2-acceptance-missing",
                  "trace": "本方向只用于门自证，不改任何法源。",
                  "rollback": "删除本条即回到不引用该方向的现状。",
                  "serves": "G-MATH-MODEL-PARADIGM"}
        do_decompose(did, [clause], temp_root, pol2)
        rulings = {"fake-new-ruling": "# 假裁定\n\n方向受理："
                   f"{did}@{'0' * 64}\n\n来源：门自证夹具。\n"}
        dates = {"fake-new-ruling": "2026-12-05"}
        if not gate_violations(rulings, dates, temp_root, pol2):
            problems.append("负例未抓到：未签方向被新裁定引用，门不红")
        do_freeze(did, temp_root, pol2)
        do_sign(did, "moc", temp_root, pol2)
        rec, _ = load_direction(did, temp_root, pol2)
        good = {"fake-new-ruling": "# 假裁定\n\n方向受理："
                f"{did}@{rec['frozen_hash']}\n\n来源：门自证夹具。\n"}
        if gate_violations(good, dates, temp_root, pol2):
            problems.append("正例误杀：已签方向哈希对上却仍红")
        bad = {"fake-new-ruling": "# 假裁定\n\n方向受理："
               f"{did}@{'f' * 64}\n\n来源：门自证夹具。\n"}
        if not gate_violations(bad, dates, temp_root, pol2):
            problems.append("负例未抓到：冻结哈希对不上，门不红")
    return problems


# ==========================================================================
# 负例夹具（probe）：退出 1＝预期红已观测（可杀）；0＝没杀红；2＝夹具坏
# ==========================================================================
def _fixture_root(td: Path, root: Path, policy: dict) -> tuple[Path, dict]:
    temp_root = td / "repo"
    base = _paths_for(temp_root).path("core_law")
    base.mkdir(parents=True)
    (base / "direction-law.toml").write_text(
        policy_path(root).read_text(encoding="utf-8"), encoding="utf-8")
    (base / "goals.toml").write_text(
        _paths_for(root).resolve_declared(policy["store"]["goals"]).read_text(encoding="utf-8"),
        encoding="utf-8")
    return temp_root, load_policy(base / "direction-law.toml")


def _base_clause(**over) -> dict:
    clause = {"clause_id": "C1",
              "statement": "任何改门的提交必须先跑核签门。",
              "acceptance": "gate:核签",
              "negative": RUN_PREFIX + "exit-one",
              "trace": "任何改门的提交必须先跑核签门",
              "rollback": "撤销后回到不要求改门提交先跑核签门的现状。",
              "serves": "G-MATH-MODEL-PARADIGM"}
    clause.update(over)
    return clause


def _probe_n1(root: Path, policy: dict) -> int:
    with tempfile.TemporaryDirectory(prefix="direction-n1-") as td:
        temp_root, pol2 = _fixture_root(Path(td), root, policy)
        text = "任何改门的提交必须先跑核签门"
        do_intake("n1-direction", text, "n1 夹具", "G-MATH-MODEL-PARADIGM",
                  temp_root, pol2)
        do_decompose("n1-direction", [_base_clause()], temp_root, pol2)
        do_freeze("n1-direction", temp_root, pol2)
        path = record_path("n1-direction", temp_root, pol2)
        rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines()
                if ln.strip()]
        rows[0]["text"] = rows[0]["text"] + "。"
        path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                                for r in rows), encoding="utf-8")
        result = run_check("n1-direction", temp_root, pol2)
        print_check(result)
        if result["gates"]["G1"]["ok"]:
            print("  [夹具失败] 冻结后改原文一字，G1 没红")
            return 0
        print("  [夹具通过] 冻结后改原文一字 → G1 红")
        return 1


def _probe_n2(root: Path, policy: dict) -> int:
    with tempfile.TemporaryDirectory(prefix="direction-n2-") as td:
        temp_root, pol2 = _fixture_root(Path(td), root, policy)
        do_intake("n2-direction", "任何改门的提交必须先跑核签门", "n2 夹具",
                  "G-MATH-MODEL-PARADIGM", temp_root, pol2)
        do_decompose("n2-direction",
                     [_base_clause(acceptance="",
                                   negative=RUN_PREFIX + "exit-one")],
                     temp_root, pol2)
        result = run_check("n2-direction", temp_root, pol2)
        print_check(result)
        if result["gates"]["G2"]["ok"]:
            print("  [夹具失败] acceptance 为空，G2 没红")
            return 0
        print("  [夹具通过] acceptance 为空 → G2 红")
        return 1


def _probe_n3(root: Path, policy: dict) -> int:
    with tempfile.TemporaryDirectory(prefix="direction-n3-") as td:
        temp_root, pol2 = _fixture_root(Path(td), root, policy)
        do_intake("n3-direction", "任何改门的提交必须先跑核签门", "n3 夹具",
                  "G-MATH-MODEL-PARADIGM", temp_root, pol2)
        do_decompose("n3-direction",
                     [_base_clause(trace="原文里根本没有这句话",
                                   negative=RUN_PREFIX + "exit-one")],
                     temp_root, pol2)
        result = run_check("n3-direction", temp_root, pol2)
        print_check(result)
        if result["gates"]["G4"]["ok"]:
            print("  [夹具失败] trace 不是原文子串，G4 没红")
            return 0
        print("  [夹具通过] trace 不是原文子串 → G4 红")
        return 1


def _probe_n4(root: Path, policy: dict) -> int:
    with tempfile.TemporaryDirectory(prefix="direction-n4-") as td:
        temp_root, pol2 = _fixture_root(Path(td), root, policy)
        text = "本方向与 AX-ALPHA 保持一致，不改其语句。"
        do_intake("n4-direction", text, "n4 夹具", "G-MATH-MODEL-PARADIGM",
                  temp_root, pol2)
        do_decompose("n4-direction",
                     [_base_clause(statement=text, trace=text)], temp_root, pol2)
        result = run_check("n4-direction", temp_root, pol2)
        print_check(result)
        if result["gates"]["G3"]["ok"]:
            print("  [夹具失败] 点名 AX-ALPHA 却无声明，G3 没红")
            return 0
        print("  [夹具通过] 点名在册公理未声明 → G3 红")
        return 1


def _probe_n5(root: Path, policy: dict, negative: str, label: str) -> int:
    with tempfile.TemporaryDirectory(prefix="direction-n5-") as td:
        temp_root, pol2 = _fixture_root(Path(td), root, policy)
        do_intake("n5-direction", "任何改门的提交必须先跑核签门", "n5 夹具",
                  "G-MATH-MODEL-PARADIGM", temp_root, pol2)
        do_decompose("n5-direction", [_base_clause(negative=negative)],
                     temp_root, pol2)
        result = run_check("n5-direction", temp_root, pol2)
        print_check(result)
        if result["gates"]["G5"]["ok"]:
            print(f"  [夹具失败] {label}，G5 没红")
            return 0
        print(f"  [夹具通过] {label} → G5 红")
        return 1


def _probe_n6(root: Path, policy: dict) -> int:
    with tempfile.TemporaryDirectory(prefix="direction-n6-") as td:
        temp_root, pol2 = _fixture_root(Path(td), root, policy)
        do_intake("n6-direction", "任何改门的提交必须先跑核签门", "n6 夹具",
                  "G-MATH-MODEL-PARADIGM", temp_root, pol2)
        do_decompose("n6-direction", [_base_clause()], temp_root, pol2)
        rulings = {"fake-new-ruling": "# 假裁定\n\n方向受理："
                   f"n6-direction@{'0' * 64}\n\n来源：n6 夹具。\n"}
        violations = gate_violations(rulings, {"fake-new-ruling": "2026-12-05"},
                                     temp_root, pol2)
        for v in violations:
            print(f"  [门红] {v['ruling']}：{v['problem']}")
        if not violations:
            print("  [夹具失败] 未签方向被新裁定引用，门没红")
            return 0
        print("  [夹具通过] 未签方向被新裁定引用 → 门红")
        return 1


def _probe_positive(root: Path, policy: dict) -> int:
    with tempfile.TemporaryDirectory(prefix="direction-positive-") as td:
        temp_root, pol2 = _fixture_root(Path(td), root, policy)
        text = "任何改门的提交必须先跑核签门。"
        do_intake("demo-clean-direction", text, "自举正例 2026-12-04 fixtures",
                  "G-MATH-MODEL-PARADIGM", temp_root, pol2)
        do_decompose("demo-clean-direction", [_base_clause(statement=text,
                                                          trace=text)],
                     temp_root, pol2)
        result = run_check("demo-clean-direction", temp_root, pol2)
        print_check(result)
        if not result["ok"]:
            print("  [夹具失败] 干净方向五闸未全绿")
            return 0
        try:
            do_sign("demo-clean-direction", "d", temp_root, pol2)
        except DirectionError:
            print("  [人签纪律] 非 moc 签署被拒（--by d）——方向签只许人")
        else:
            print("  [夹具失败] 非 moc 签署没被拒")
            return 0
        frozen = do_freeze("demo-clean-direction", temp_root, pol2)
        signed = do_sign("demo-clean-direction", "moc", temp_root, pol2)
        if signed["status"] != "signed" or signed["frozen_hash"] != frozen["frozen_hash"]:
            print("  [夹具失败] 冻结后签名未绑定哈希")
            return 0
        print(f"  [夹具通过] 干净方向五闸全绿并签讫（frozen_hash={frozen['frozen_hash']}）")
        return 1


PROBES = {
    "n1-original-edited": lambda root, pol: _probe_n1(root, pol),
    "n2-acceptance-missing": lambda root, pol: _probe_n2(root, pol),
    "n3-trace-not-substring": lambda root, pol: _probe_n3(root, pol),
    "n4-undeclared-ref": lambda root, pol: _probe_n4(root, pol),
    "n5-negative-not-killed": lambda root, pol: _probe_n5(
        root, pol, RUN_PREFIX + "exit-zero", "负例退出 0（没杀红）"),
    "n5-negative-unrunnable": lambda root, pol: _probe_n5(
        root, pol, RUN_PREFIX + "exit-two", "负例退出 2（跑不起来）"),
    "n6-unsigned-reference": lambda root, pol: _probe_n6(root, pol),
    "positive-clean": lambda root, pol: _probe_positive(root, pol),
}


# ==========================================================================
# CLI
# ==========================================================================
def _opts(argv: list[str], known: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in known:
            if i + 1 >= len(argv):
                raise DirectionError(f"{arg} 缺值")
            out[known[arg]] = argv[i + 1]
            i += 2
        elif "=" in arg and arg.split("=", 1)[0] in known:
            key, value = arg.split("=", 1)
            out[known[key]] = value
            i += 1
        elif arg in ("-h", "--help"):
            raise DirectionError("help")
        else:
            raise DirectionError(f"不认得参数 {arg!r}")
    return out


def _print_record(rec: dict) -> None:
    print(f"  方向 {rec['id']}  状态 {rec['status']}  条款 {len(rec.get('clauses') or [])}")
    print(f"  原文哈希 {str(rec.get('text_sha256'))[:16]}  冻结哈希 "
          f"{str(rec.get('frozen_hash'))[:16]}")
    print(f"  来源 {rec.get('source')}")
    if rec.get("goal"):
        print(f"  目标 {rec.get('goal')}")
    for clause in rec.get("clauses") or []:
        print(f"   - {clause.get('clause_id')}  {clause.get('statement')}")


def cmd_intake(argv: list[str]) -> int:
    opts = _opts(argv, {"--id": "id", "--text": "text", "--source": "source",
                        "--goal": "goal"})
    for key in ("id", "text", "source"):
        if key not in opts:
            return emit("usage", f"intake 缺 --{key}", 2)
    body = do_intake(opts["id"], opts["text"], opts["source"], opts.get("goal"))
    print(f"  已录入方向 {opts['id']}（草稿）原文 {len(opts['text'])} 字，逐字留存")
    return emit("ok", {"id": opts["id"], "status": "draft",
                       "text_sha256": body["text_sha256"]}, 0)


def cmd_decompose(argv: list[str]) -> int:
    opts = _opts(argv, {"--id": "id", "--file": "file"})
    for key in ("id", "file"):
        if key not in opts:
            return emit("usage", f"decompose 缺 --{key}", 2)
    policy = load_policy()
    path = Path(opts["file"])
    if not path.is_file():
        return emit("reject", f"条款源件不在盘：{path}", 1)
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        return emit("reject", f"条款源件解析失败：{exc}", 1)
    clauses = _normalize_clauses(doc, policy)
    body = do_decompose(opts["id"], clauses, ROOT, policy)
    print(f"  已拆解方向 {opts['id']}：{len(clauses)} 条条款（条款哈希 "
          f"{body['clauses_sha256'][:16]}）")
    return emit("ok", {"id": opts["id"], "clauses": len(clauses),
                       "clauses_sha256": body["clauses_sha256"]}, 0)


def cmd_check(argv: list[str]) -> int:
    opts = _opts(argv, {"--id": "id"})
    if "id" not in opts:
        return emit("usage", "check 缺 --id", 2)
    result = run_check(opts["id"])
    print_check(result)
    rec = result.get("record")
    if rec:
        print(f"  方向 {result['id']}：{sum(1 for g in result['gates'].values() if g['ok'])}"
              f"/{len(result['gates'])} 闸绿")
    return emit("ok" if result["ok"] else "reject", {
        "id": result["id"], "status": result["status"], "ok": result["ok"],
        "gates": {gid: gate["ok"] for gid, gate in result["gates"].items()},
        "findings": {gid: gate["findings"] for gid, gate in result["gates"].items()
                     if gate["findings"]},
    }, 0 if result["ok"] else 1)


def cmd_freeze(argv: list[str]) -> int:
    opts = _opts(argv, {"--id": "id"})
    if "id" not in opts:
        return emit("usage", "freeze 缺 --id", 2)
    out = do_freeze(opts["id"])
    print(f"  已冻结方向 {opts['id']}：frozen_hash={out['frozen_hash']}")
    return emit("ok", out, 0)


def cmd_sign(argv: list[str]) -> int:
    opts = _opts(argv, {"--id": "id", "--by": "by"})
    for key in ("id", "by"):
        if key not in opts:
            return emit("usage", f"sign 缺 --{key}", 2)
    out = do_sign(opts["id"], opts["by"])
    print(f"  已签方向 {opts['id']}（by {out['by']}，绑定 {out['frozen_hash'][:16]}…）")
    return emit("ok", out, 0)


def cmd_list(argv: list[str]) -> int:
    if argv:
        return emit("usage", "list 不带参数", 2)
    policy = load_policy()
    folder = directions_dir(ROOT, policy)
    rows = []
    for path in sorted(folder.glob("*" + RECORD_SUFFIX)):
        did = path.stem
        rec, problems = load_direction(did, ROOT, policy)
        if rec is None:
            rows.append({"id": did, "status": "corrupt", "problems": problems})
            continue
        rows.append({"id": did, "status": rec["status"],
                     "clauses": len(rec.get("clauses") or []),
                     "frozen_hash": rec.get("frozen_hash"),
                     "signed_by": (rec.get("sign") or {}).get("by"),
                     "problems": problems})
    for row in rows:
        mark = "红" if row.get("problems") else "·"
        print(f"  [{mark}] {row['id']}  {row['status']}  条款 {row.get('clauses', 0)}"
              f"  {str(row.get('frozen_hash') or '')[:12]}")
    print(f"  共 {len(rows)} 条方向")
    return emit("ok", {"directions": rows}, 0)


def cmd_show(argv: list[str]) -> int:
    want_check = "--check" in argv
    argv = [a for a in argv if a != "--check"]
    opts = _opts(argv, {"--id": "id"})
    if "id" not in opts:
        return emit("usage", "show 缺 --id", 2)
    policy = load_policy()
    rec, problems = load_direction(opts["id"], ROOT, policy)
    if rec is None:
        return emit("reject", problems, 1)
    _print_record(rec)
    detail = {"id": rec["id"], "status": rec["status"], "text": rec.get("text"),
              "text_sha256": rec.get("text_sha256"), "source": rec.get("source"),
              "goal": rec.get("goal"), "clauses": rec.get("clauses"),
              "frozen_hash": rec.get("frozen_hash"),
              "signed_by": (rec.get("sign") or {}).get("by"),
              "problems": problems}
    if want_check:
        result = run_check(opts["id"])
        print_check(result)
        detail["check"] = {gid: gate["ok"] for gid, gate in result["gates"].items()}
        detail["findings"] = {gid: gate["findings"] for gid, gate in result["gates"].items()
                              if gate["findings"]}
    return emit("ok", detail, 0)


def cmd_gate(argv: list[str]) -> int:
    if argv:
        return emit("usage", "gate 不带参数", 2)
    policy = load_policy()
    rulings = load_rulings(ROOT)
    dates = {slug: git_issue_date(slug, ROOT) for slug in rulings}
    violations = gate_violations(rulings, dates, ROOT, policy)
    selftest = gate_selftest(ROOT, policy)
    subject = [slug for slug in sorted(rulings)
               if not next((ln for ln in rulings[slug].splitlines() if ln.strip()),
                           "").endswith("（待签）")
               and dates.get(slug, "") >= str(policy["gate"]["since"])
               and slug not in set(policy["gate"].get("exempt_rulings") or [])]
    print(f"  新裁定门：基线 {policy['gate']['since']}（历史不追溯）；"
          f"受管 {len(subject)} 件，违例 {len(violations)}，门自证红 {len(selftest)}")
    for slug in subject:
        print(f"   · 受管裁定 {slug}（{dates.get(slug)}）")
    for v in violations:
        print(f"  [红] {v['ruling']}：{v['problem']}")
    for p in selftest:
        print(f"  [红] 门自证：{p}")
    ok = not violations and not selftest
    return emit("ok" if ok else "reject", {
        "since": policy["gate"]["since"], "subject": subject,
        "violations": violations, "selftest": selftest,
    }, 0 if ok else 1)


def cmd_probe(argv: list[str]) -> int:
    if len(argv) != 1:
        return emit("usage", f"probe <name>；名字见 {_self_rel()} PROBES", 2)
    name = argv[0]
    if name == "exit-one":
        print("  [夹具] 固定退出 1（供其他负例的夹具内层使用，避免负例递归）")
        return 1
    if name == "exit-zero":
        print("  [夹具] 故意退出 0（模拟负例没杀红）")
        return 0
    if name == "exit-two":
        print("  [夹具] 故意退出 2（模拟负例跑不起来）")
        return 2
    handler = PROBES.get(name)
    if handler is None:
        print(f"  [夹具] 不认得负例 {name!r}")
        return 2
    policy = load_policy()
    try:
        code = handler(ROOT, policy)
    except DirectionError as exc:
        print(f"  [夹具坏] {exc}")
        return 2
    return code


def main(argv: list[str]) -> int:
    if not argv:
        return emit("usage", "intake|decompose|check|freeze|sign|list|show|gate|probe", 2)
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "intake":
            return cmd_intake(rest)
        if cmd == "decompose":
            return cmd_decompose(rest)
        if cmd == "check":
            return cmd_check(rest)
        if cmd == "freeze":
            return cmd_freeze(rest)
        if cmd == "sign":
            return cmd_sign(rest)
        if cmd == "list":
            return cmd_list(rest)
        if cmd == "show":
            return cmd_show(rest)
        if cmd == "gate":
            return cmd_gate(rest)
        if cmd == "probe":
            return cmd_probe(rest)
        return emit("usage", f"未知子命令 {cmd}", 2)
    except DirectionError as exc:
        if str(exc) == "help":
            return emit("usage", "intake|decompose|check|freeze|sign|list|show|gate|probe", 2)
        print(f"  [红] {exc}")
        return emit("reject", {"error": str(exc)}, 1)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as exc:
        print(f"  [红] {type(exc).__name__}: {exc}")
        return emit("error", f"{type(exc).__name__}: {exc}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
