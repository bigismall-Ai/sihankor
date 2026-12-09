"""判卷供应链身份（supplychain）——「同一题在不同时间跑的是同一判卷环境」的执法面。

判据住法源件 core/law/judge-supply-chain.toml，本件只求值（代码零私设规则）。
P0-6（2026-12-01 施工总单）四件：

  1. **tag → digest**：可变 tag 解析为不可变 digest（docker image inspect 取
     RepoDigests；本地没有就 docker pull 再取——拉取时刻如实记）。卷面镜像名
     本就带 @sha256:（已钉形态）＝直接认，不发 docker 命令。
  2. **钉住账**：解析结果落 image-digests.ndjson（只追加）。同一 bank 条目
     （题号×镜像名）解析出与账上不同的 digest＝**tag 漂移**＝TagDriftError
     （判卷路据此 fail-closed 拒判）。
  3. **bank 身份**：bank.toml＋全部题目册的复合 sha256（bank_sha256）——成绩行
     落这份指纹，重放面现算对表（不符＝bank 变化＝invalid）。
  4. **金标端到端读数**：`sih bench selfcheck` 的每题结果落 gold-e2e.ndjson
     （只追加，**复用既有 selfcheck，不另造第二套判卷**）；成绩行 gold_e2e 列
     现读该账最近一条；查无记录＝如实 unknown。

失败关闭：法源件缺／坏／缺段＝SupplyChainError；解析不出 digest＝SupplyChainError
（判卷路据此把 digest 列留空——重放面按法源件的 missing_digest 处置＝invalid，
不出有效分，不静默）。
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tomllib
from datetime import datetime
from pathlib import Path

import boot  # 唯一引导件（R143.1 登记形）：根与逻辑路径的唯一通道。  # noqa: E402
_PATHS = boot.paths()
RUNTIME = _PATHS.get("engine_runtime")
REPO = boot.repo_root(Path(__file__))

#: 供应链判据件（法源侧；缺件＝fail-closed）。
POLICY_PATH = _PATHS.join("core_law", "judge-supply-chain.toml")

#: 账根环境变量（与 runner.bench_root 同一根纪律：SIH_BENCH_ROOT 优先，
#: 缺省仓根 generated/bench/——生成物面，不入 git）。
ROOT_ENV = "SIH_BENCH_ROOT"
DEFAULT_ROOT = _PATHS.path("bench_generated_compat")


class SupplyChainError(Exception):
    """供应链身份不成立：fail-closed（解析不出／账坏／法源件坏）。"""


class TagDriftError(SupplyChainError):
    """tag 漂移：同一 bank 条目解析出与钉住账不同的 digest（fail-closed 拒判）。"""


def _now_ts() -> str:
    """时戳（本地时区，秒级——与成绩行同形）。"""
    return datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def load_policy() -> dict:
    """供应链判据（现读法源件）——**失败关闭**：缺件／坏件／缺段＝SupplyChainError。

    缺段不许静默关闸（照 runner.coverage_spec 同款纪律：静默返回空表＝闸被
    悄悄关掉）。
    """
    if not POLICY_PATH.is_file():
        raise SupplyChainError(f"供应链判据件缺（fail-closed）：{POLICY_PATH}")
    try:
        doc = tomllib.loads(POLICY_PATH.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SupplyChainError(f"供应链判据件读不出来（fail-closed）：{exc}") from exc
    schema = doc.get("schema")
    if not isinstance(schema, dict) or not schema.get("id"):
        raise SupplyChainError("供应链判据件缺 [schema] 段（fail-closed）")
    for key in ("digest_schemes", "missing_digest", "bank_hash_missing",
                "bank_mismatch", "tag_drift", "digest_required_verdicts",
                "unknown_gold_status"):
        if key not in schema:
            raise SupplyChainError(f"供应链判据件 [schema] 缺 {key!r}（fail-closed）")
    if not isinstance(doc.get("ledgers"), dict) or not doc["ledgers"].get(
            "image_ledger_file") or not doc["ledgers"].get("gold_ledger_file"):
        raise SupplyChainError("供应链判据件缺 [ledgers] 段（账面落点须现读；fail-closed）")
    return doc


def _ledger_root(root: Path | None = None) -> Path:
    """账根（SIH_BENCH_ROOT 优先；与 runner.bench_root 同一根纪律）。"""
    if root is not None:
        return Path(root)
    env = os.environ.get(ROOT_ENV)
    return Path(env) if env else DEFAULT_ROOT


def image_ledger_path(root: Path | None = None) -> Path:
    """镜像 digest 钉住账路径（只追加；文件名现读法源件）。"""
    name = str(load_policy()["ledgers"]["image_ledger_file"])
    return _ledger_root(root) / name


def gold_ledger_path(root: Path | None = None) -> Path:
    """金标端到端自验账路径（只追加；文件名现读法源件）。"""
    name = str(load_policy()["ledgers"]["gold_ledger_file"])
    return _ledger_root(root) / name


def _read_ndjson(path: Path) -> list[dict]:
    """读一本只追加账（坏行＝SupplyChainError——账不认野行，不静默跳）。"""
    if not path.is_file():
        return []
    rows: list[dict] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(),
                                  start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SupplyChainError(f"{path.name} 第 {lineno} 行不是 JSON：{exc}") from exc
        if not isinstance(row, dict):
            raise SupplyChainError(f"{path.name} 第 {lineno} 行不是表（一行一件）")
        rows.append(row)
    return rows


# ══════════════════════════════════════════════════════════════════════
# bank 身份（bank_sha256）——bank.toml＋全部题目册的复合指纹
# ══════════════════════════════════════════════════════════════════════

def bank_sha256(bank) -> str:
    """题库册的**复合指纹**（sha256）——bank.toml＋全部题目册，逐件喂进同一哈希。

    喂入序＝册子本件在前、题目册按卷内相对路径排序（确定性：同内容同指纹，
    与检出位置无关——相对路径一律取 bank.path 的父目录）。重放面现算这份指纹
    与成绩行对表：不符＝bank 变化（法源件处置＝invalid）。
    """
    base = Path(bank.path).parent
    files = [Path(bank.path)]
    books = sorted({Path(q.path) for q in bank.questions if getattr(q, "path", None)},
                   key=lambda p: str(p))
    files.extend(books)
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(base).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


# ══════════════════════════════════════════════════════════════════════
# tag → digest（解析＋拉取时刻）
# ══════════════════════════════════════════════════════════════════════

def _schemes() -> list[str]:
    return [str(s) for s in (load_policy()["schema"]["digest_schemes"] or [])]


def _digest_of_ref(ref: str) -> str:
    """镜像引用里的 digest（形如 repo@sha256:hex → sha256:hex；无 digest＝空串）。"""
    marker = ref.find("@")
    if marker < 0:
        return ""
    candidate = ref[marker + 1:].strip()
    for scheme in _schemes():
        if candidate.startswith(scheme + ":"):
            return candidate
    return ""


#: docker 调用缝（与判卷路 `judge._docker` 同一契约：argv 不带 "docker" 前缀，
#: 返回 {"returncode", "output", "timed_out", "argv"}）——判卷路把自己的
#: `_docker` 缝进来（考题的假 docker 照样拦得住）；独立调用走这份缺省实现
#: （身份与判卷用同一本地 daemon）。
def _docker_cli(argv: list[str], *, timeout: int | None = None,
                stdin: str | None = None) -> dict:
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
        raise SupplyChainError(f"docker 跑不起来：{cmd[:2]}：{exc}") from exc
    return {"returncode": int(proc.returncode), "timed_out": False, "argv": cmd,
            "output": (proc.stdout or "") + (proc.stderr or "")}


def _rc(res: dict) -> int:
    """退出码（防御式读——考题替身的读数缺键＝当失败处理，不猜）。"""
    try:
        return int(res.get("returncode"))
    except (TypeError, ValueError, AttributeError):
        return 1


def _text(res: dict) -> str:
    """输出（防御式读）。"""
    return str(res.get("output") or "") if isinstance(res, dict) else ""


def _inspect_digests(image: str, docker) -> list[str]:
    """本地 daemon 上该镜像的 RepoDigests（sha256 方案的 digest 清单）。"""
    res = docker(["image", "inspect", "--format", "{{json .RepoDigests}}", image],
                 timeout=120)
    if _rc(res) != 0:
        # 镜像不在场＝不是身份缺失，是「还没拉」——交给解析路的 pull 臂。
        raise SupplyChainError(f"docker image inspect 失败：{_text(res).strip()[:200]}")
    text = _text(res).strip()
    if not text:
        return []
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SupplyChainError(f"docker inspect 回包不是 JSON：{exc}") from exc
    schemes = tuple(s + ":" for s in _schemes())
    out = []
    for item in raw if isinstance(raw, list) else []:
        digest = str(item).split("@", 1)[-1]
        if any(digest.startswith(s) for s in schemes):
            out.append(digest)
    return sorted(set(out))


def digest_of_ref(image: str) -> str:
    """镜像引用里的 digest（形如 repo@sha256:hex → sha256:hex；无 digest＝空串）。"""
    return _digest_of_ref(image)


def resolve_image_digest(image: str, *, docker=None) -> dict:
    """镜像引用 → 身份（digest＋解析时刻）。

    * 已钉形态（引用自带 @sha256:）＝直接认（不发 docker 命令——身份已在卷面）；
    * 否则 inspect 本地 daemon；不在场＝docker pull（**拉取时刻如实记**）再取；
    * 两臂都取不到 digest＝SupplyChainError（缺身份——判卷路照法源件处置，
      重放面 invalid；不许伪造身份兜底）。
    `docker`＝调用缝（判卷路传自己的 `_docker`——同一 daemon、考题替身可拦）；
    缺省＝本件实现（同一契约）。
    """
    run_docker = docker if docker is not None else _docker_cli
    policy = load_policy()
    now = _now_ts()
    pinned = _digest_of_ref(image)
    if pinned:
        return {"image": image, "digest": pinned, "resolved_at": now,
                "pulled": False, "pulled_at": ""}
    digests: list[str] = []
    pull_error = ""
    try:
        digests = _inspect_digests(image, run_docker)
    except SupplyChainError as exc:
        pull_error = str(exc)
    pulled = False
    pulled_at = ""
    if not digests:
        # 镜像不在场（或在场但无 RepoDigests）→ 拉一次再取（拉取时刻落账）。
        proc = run_docker(["pull", image], timeout=1800)
        if _rc(proc) != 0:
            raise SupplyChainError(
                f"镜像身份解析不出（inspect：{pull_error or '无 RepoDigests'}；"
                f"pull 失败：{_text(proc).strip()[:200]}）")
        pulled = True
        pulled_at = _now_ts()
        digests = _inspect_digests(image, run_docker)
    if not digests:
        raise SupplyChainError(
            "镜像身份解析不出（拉取后仍无 RepoDigests——镜像没有 registry 身份，"
            "fail-closed 不伪造）")
    return {"image": image, "digest": digests[0], "resolved_at": now,
            "pulled": pulled, "pulled_at": pulled_at}


# ══════════════════════════════════════════════════════════════════════
# 钉住账（image-digests.ndjson）——「同一 bank 条目只能指向固定 digest」
# ══════════════════════════════════════════════════════════════════════

def pinned_digests(question_id: str, image: str,
                   root: Path | None = None) -> set[str]:
    """该 bank 条目（题号×镜像名）在钉住账上的全部 digest（账坏＝SupplyChainError）。"""
    rows = _read_ndjson(image_ledger_path(root))
    return {str(r.get("digest") or "") for r in rows
            if str(r.get("question") or "") == question_id
            and str(r.get("image") or "") == image
            and str(r.get("digest") or "")}


def record_resolution(question_id: str, image: str, info: dict,
                      root: Path | None = None) -> Path:
    """解析结果落钉住账（只追加）＋漂移检查。

    同条目已钉着别的 digest＝**tag 漂移**＝TagDriftError（判卷路据此 fail-closed
    拒判——要换环境须人显式处理钉住账，机器不自旋）。
    """
    digest = str(info.get("digest") or "")
    if not digest:
        raise SupplyChainError("落账缺 digest（不落无身份行）")
    known = pinned_digests(question_id, image, root)
    if known and digest not in known:
        raise TagDriftError(
            f"tag 漂移（fail-closed）：{question_id!r} 的镜像 {image!r} 钉住账上是 "
            f"{sorted(known)}，本次解析出 {digest}——判卷环境变了，拒判"
            "（要换环境须人显式处理钉住账）")
    path = image_ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"ts": _now_ts(), "question": question_id, "image": image,
           "digest": digest,
           "pulled": bool(info.get("pulled")),
           "resolved_at": str(info.get("resolved_at") or ""),
           "pulled_at": str(info.get("pulled_at") or "")}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


# ══════════════════════════════════════════════════════════════════════
# 金标端到端自验账（gold-e2e.ndjson）——读数复用 sih bench selfcheck
# ══════════════════════════════════════════════════════════════════════

def append_gold_results(result: dict, root: Path | None = None) -> Path:
    """把 selfcheck 的汇总结果落自验账（每题一行，只追加；**不判卷，只记账**）。

    入参＝runner.selfcheck() 的返回形（rows 里每题一条）。行级字段照抄
    selfcheck 的读数（verdict／gold_pass／nopatch_fail／wrongpatch_fail）——
    读数的来源是既有金标自验，本件零判卷逻辑。
    """
    path = gold_ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    ts = _now_ts()
    with path.open("a", encoding="utf-8") as handle:
        for row in (result or {}).get("rows") or []:
            entry = {"ts": ts, "question": str(row.get("id") or ""),
                     "verdict": str(row.get("verdict") or ""),
                     "gold_pass": row.get("gold_pass"),
                     "nopatch_fail": row.get("nopatch_fail"),
                     "wrongpatch_fail": row.get("wrongpatch_fail")}
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return path


def latest_gold(question_id: str, root: Path | None = None) -> dict:
    """该题在自验账上的最近一条（查无＝{}——读数侧如实记 unknown）。"""
    rows = _read_ndjson(gold_ledger_path(root))
    for row in reversed(rows):
        if str(row.get("question") or "") == question_id:
            return row
    return {}


def gold_status(question_id: str, root: Path | None = None) -> str:
    """成绩行 gold_e2e 列的值：自验账最近一条的 verdict；查无＝unknown（现读法源件）。"""
    unknown = str(load_policy()["schema"]["unknown_gold_status"])
    row = latest_gold(question_id, root)
    return str(row.get("verdict") or "") or unknown


# ══════════════════════════════════════════════════════════════════════
# 重放面读数（成绩单可复算环境身份）——缺身份＝invalid，不出有效分
# ══════════════════════════════════════════════════════════════════════

def supply_readout(bank, rows: list[dict]) -> dict:
    """成绩账的供应链身份读数（对每行复算身份：digest／bank 哈希／gold 状态）。

    * digest 缺失：digest_required_verdicts 闭集内的终态（判卷真发生了）＋
      remote-docker 题＋行内 image_digest 空 → 缺身份（invalid 计）；
    * bank 缺哈希／bank 变化：行内 bank_sha256 空＝缺；与现算 bank_sha256 不等
      ＝bank 变化（invalid 计）；
    * gold unknown：gold_e2e 列＝unknown（如实点数，不当 invalid——判据只把
      digest 与 bank 哈希列为出分前置）。
    valid＝三类 invalid 全零。处置面（fail-closed／invalid）现读法源件。
    """
    policy = load_policy()
    schema = policy["schema"]
    required = {str(v) for v in (schema["digest_required_verdicts"] or [])}
    bank_now = bank_sha256(bank)
    form_by_qid = {q.id: str((q.env or {}).get("form") or "") for q in bank.questions}
    digest_missing: list[str] = []
    bank_missing: list[str] = []
    bank_mismatch: list[str] = []
    gold_unknown = 0
    for row in rows:
        qid = str(row.get("question") or "")
        verdict = str(row.get("verdict") or "")
        tag = f"{qid}@{row.get('session_id') or ''}/{row.get('ts') or ''}"
        if (verdict in required and form_by_qid.get(qid) == "remote-docker"
                and not str(row.get("image_digest") or "")):
            digest_missing.append(tag)
        row_bank = row.get("bank_sha256")
        if row_bank is None or not str(row_bank):
            bank_missing.append(tag)
        elif str(row_bank) != bank_now:
            bank_mismatch.append(tag)
        if str(row.get("gold_e2e") or "") == str(schema["unknown_gold_status"]):
            gold_unknown += 1
    problems = ([f"缺镜像 digest {len(digest_missing)} 行（判卷真发生却无环境身份）"]
                if digest_missing else []) + \
               ([f"缺 bank 哈希 {len(bank_missing)} 行"] if bank_missing else []) + \
               ([f"bank 变化 {len(bank_mismatch)} 行（现算 {bank_now[:19]}… 与行内不符）"]
                if bank_mismatch else [])
    return {"bank_sha256": bank_now,
            "digest_missing": len(digest_missing),
            "bank_missing": len(bank_missing),
            "bank_mismatch": len(bank_mismatch),
            "gold_unknown": gold_unknown,
            "total": len(rows),
            "valid": not problems,
            "problems": problems,
            "disposition": {"missing_digest": str(schema["missing_digest"]),
                            "bank_hash_missing": str(schema["bank_hash_missing"]),
                            "bank_mismatch": str(schema["bank_mismatch"]),
                            "tag_drift": str(schema["tag_drift"])}}
