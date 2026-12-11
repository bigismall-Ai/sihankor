#!/usr/bin/env python3
"""冻结档案读投影（page_ledger.archive_read）——把 cutover 水位内的旧行读回来。

页账只保存冻结后的活动面；冻结时及以前的旧行住在规范 JSONL 档案里。本件按
cutover 页上的 archive_root 在现有候选面定位档案，并按该流的 max_seq 取
``seq <= max_seq`` 的行，投影成与页读法同形的公开行。

失败关闭：档案候选面或档案不可读、候选不是非符号链接普通文件、档案缺席、哈希不符、
行数不符、流水位不符、JSON/UTF-8 不可解析、行形不可读，一律抛 PageLedgerError；
绝不静默退回“只有页”的残缺历史。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path

from .errors import PageLedgerError
from .migrate import cutover_watermarks, latest_cutover
from .policy import load_policy, public_fields
from .store import PageStore
from .writer import STREAM_KINDS

_ARCHIVE_ROOT_RE = re.compile(r"ar:[0-9a-f]{64}")

# archive_read 消费的规范行必需键。prev_hash／legacy_line／dedup_key 等旧账附加列
# 不在本读投影的必需面内；若存在仍按原型校验，避免坏形附加字段被静默带过。
_ARCHIVE_REQUIRED_FIELDS: tuple[str, ...] = (
    "stream", "seq", "kind", "entity_key", "payload", "ts", "origin", "hash",
)


def _validate_archive_record(path: Path, lineno: int, record: dict) -> None:
    """在解析阶段校验单条档案行；任何水位、任何流均不例外。"""
    missing = [key for key in _ARCHIVE_REQUIRED_FIELDS if key not in record]
    if missing:
        raise PageLedgerError(
            f"档案不可解析（{path} 第 {lineno} 行 {missing[0]} 坏："
            f"缺必需键 {missing}）")

    seq = record["seq"]
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        raise PageLedgerError(
            f"档案不可解析（{path} 第 {lineno} 行 seq 坏）：{seq!r}")

    for key in ("stream", "kind", "ts", "origin", "hash"):
        value = record[key]
        if not isinstance(value, str) or not value.strip():
            raise PageLedgerError(
                f"档案不可解析（{path} 第 {lineno} 行 {key} 坏）：{value!r}")

    entity_key = record["entity_key"]
    if not isinstance(entity_key, str):
        raise PageLedgerError(
            f"档案不可解析（{path} 第 {lineno} 行 entity_key 坏）：{entity_key!r}")

    payload = record["payload"]
    if not isinstance(payload, dict):
        raise PageLedgerError(
            f"档案不可解析（{path} 第 {lineno} 行 payload 不是对象）：{payload!r}")
    from .read import OPS_FIELDS  # noqa: PLC0415  运行时晚加载，避免模块期循环
    required_ops, _optional_ops = OPS_FIELDS.get(record["stream"], ((), ()))
    missing_ops = [key for key in required_ops if key not in payload]
    if missing_ops:
        raise PageLedgerError(
            f"档案不可解析（{path} 第 {lineno} 行缺操作字段 {missing_ops}）")

    if "prev_hash" in record:
        prev_hash = record["prev_hash"]
        if not isinstance(prev_hash, str) or not prev_hash.strip():
            raise PageLedgerError(
                f"档案不可解析（{path} 第 {lineno} 行 prev_hash 坏）：{prev_hash!r}")
    if "legacy_line" in record:
        legacy_line = record["legacy_line"]
        if (legacy_line is not None
                and (isinstance(legacy_line, bool)
                     or not isinstance(legacy_line, int)
                     or legacy_line < 0)):
            raise PageLedgerError(
                f"档案不可解析（{path} 第 {lineno} 行 legacy_line 坏）："
                f"{legacy_line!r}")
    if "dedup_key" in record:
        dedup_key = record["dedup_key"]
        if dedup_key is not None and not isinstance(dedup_key, str):
            raise PageLedgerError(
                f"档案不可解析（{path} 第 {lineno} 行 dedup_key 坏）：{dedup_key!r}")
    if "recovery_generation" in record:
        generation = record["recovery_generation"]
        if (isinstance(generation, bool) or not isinstance(generation, int)
                or generation < 0):
            raise PageLedgerError(
                f"档案不可解析（{path} 第 {lineno} 行 recovery_generation 坏）："
                f"{generation!r}")


def _policy_db_path(policy: dict) -> Path | None:
    """从注入政策件的 [db] 段解析库路；不装载生产缺省政策件。"""
    db = policy.get("db") if isinstance(policy, dict) else None
    if not isinstance(db, dict):
        return None
    env_name = db.get("path_env")
    raw = os.environ.get(str(env_name), "").strip() if isinstance(env_name, str) else ""
    if not raw:
        raw = db.get("default_path")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return Path(raw).expanduser()


def _reject_non_regular_candidate(path: Path, mode: int) -> None:
    """候选档案只接受非符号链接普通文件；其余类型一律明确报红。"""
    if stat.S_ISREG(mode):
        return
    if stat.S_ISLNK(mode):
        kind = "符号链接"
    elif stat.S_ISDIR(mode):
        kind = "目录"
    else:
        kind = "特殊文件"
    raise PageLedgerError(
        f"档案候选面不合规（候选 {path} 是{kind}；只接受非符号链接普通文件）")


def _candidate_directories(root: Path, db_path: Path) -> list[Path]:
    """档案候选目录面，顺序即优先级（字符串去重，先到先得）：

    1. 旧库同目录 ``archive/``——冻结前档案（导入源，历史承重面）；
    2. **页根自己的** ``archive/``——生产现行档案正住这里（``<页根>/archive/``）；
    3. 页根上一级 ``archive/``——旧摆法／演练根旁挂的历史候选面。

    第 2 条是 2c 批（B-02）补的：生产摆法是「库位只有旧档案、现行档案在页根里、
    库与页根不同父」，从前只扫 1、3 两条会漏掉现行档案 ⇒ 读投影报「档案缺席」。
    第 3 条保留不删：演练与历史摆法里确有档案放页根上一级的情形，删了就是另一种漏。
    与 ``tools/ledger_production_preflight.py`` 的 master 项同口径（它把
    ``<root>/archive/*.ndjson`` 显式补进候选面）。
    """
    directories: list[Path] = []
    seen: set[str] = set()
    for directory in (db_path.expanduser().parent / "archive",
                      root.expanduser() / "archive",
                      root.expanduser().parent / "archive"):
        raw = str(directory)
        if raw not in seen:
            seen.add(raw)
            directories.append(directory)
    return directories


def _scan_candidate_directory(directory: Path) -> list[str]:
    """扫描一个候选目录；符号链接、目录、特殊文件均拒绝，不跟随、不跳过。"""
    try:
        directory_stat = directory.lstat()
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise PageLedgerError(
            f"档案候选面不可读（候选目录 {directory}）：{exc}") from exc
    if stat.S_ISLNK(directory_stat.st_mode):
        raise PageLedgerError(
            f"档案候选面不合规（候选目录 {directory} 是符号链接；拒绝跟随）")
    if not stat.S_ISDIR(directory_stat.st_mode):
        raise PageLedgerError(
            f"档案候选面不合规（候选目录 {directory} 不是真实目录）")

    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        directory_fd = os.open(directory, flags)
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise PageLedgerError(
            f"档案候选面不可读（候选目录 {directory}）：{exc}") from exc
    try:
        with os.scandir(directory_fd) as entries:
            ordered = sorted(entries, key=lambda item: item.name)
            candidates: list[str] = []
            for entry in ordered:
                path = directory / entry.name
                try:
                    entry_stat = entry.stat(follow_symlinks=False)
                except OSError as exc:
                    raise PageLedgerError(
                        f"档案候选面不可读（候选 {path} 属性不可判定）：{exc}") from exc
                _reject_non_regular_candidate(path, entry_stat.st_mode)
                if entry.name.endswith(".ndjson"):
                    candidates.append(str(path))
            return candidates
    except OSError as exc:
        raise PageLedgerError(
            f"档案候选面不可读（候选目录 {directory}）：{exc}") from exc
    finally:
        os.close(directory_fd)


def _candidate_paths(root: Path, policy: dict) -> list[str]:
    """只扫注入政策件指向的候选面；无 [db] 段时只扫页根旁。"""
    db_path = _policy_db_path(policy)
    if db_path is None:
        db_path = root
    candidates: list[str] = []
    seen: set[str] = set()
    for directory in _candidate_directories(root, db_path):
        for raw in _scan_candidate_directory(directory):
            if raw not in seen:
                seen.add(raw)
                candidates.append(raw)
    return candidates


def _read_candidate_bytes(path: Path) -> bytes:
    """以 O_NOFOLLOW 打开并复核普通文件身份，避免检查后被换成符号链接。"""
    # O_NONBLOCK 对普通文件无影响；若候选在 lstat 后被换成 FIFO，可保证立即返回
    # 并由下面的 fstat 拒绝，而不是卡在 open 等写端。
    flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0))
    file_fd = os.open(path, flags)
    try:
        opened = os.fstat(file_fd)
        _reject_non_regular_candidate(path, opened.st_mode)
        chunks: list[bytes] = []
        while True:
            chunk = os.read(file_fd, 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(file_fd)


def _matching_archive(root: Path, policy: dict, archive_root,
                      cutover_id: str) -> tuple[Path, bytes]:
    """按内容寻址找档案；候选面空＝缺席，有候选但不匹配＝缺席/异字节。"""
    if not isinstance(archive_root, str) or _ARCHIVE_ROOT_RE.fullmatch(archive_root) is None:
        raise PageLedgerError(
            f"档案不可解析（cutover {cutover_id} 的 archive_root 形不合）：{archive_root!r}")
    try:
        candidates = _candidate_paths(root, policy)
    except OSError as exc:
        raise PageLedgerError(
            f"档案候选面不可读（cutover {cutover_id}）：{exc}") from exc
    for raw in candidates:
        path = Path(raw).expanduser()
        try:
            candidate_stat = path.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise PageLedgerError(
                f"档案不可读（cutover {cutover_id}，候选 {path}）：{exc}") from exc
        _reject_non_regular_candidate(path, candidate_stat.st_mode)
        try:
            body = _read_candidate_bytes(path)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise PageLedgerError(
                f"档案不可读（cutover {cutover_id}，候选 {path}）：{exc}") from exc
        if "ar:" + hashlib.sha256(body).hexdigest() == archive_root:
            return path, body
    if not candidates:
        raise PageLedgerError(
            f"档案缺席（cutover {cutover_id} 锚定 {archive_root}，候选面为空）")
    raise PageLedgerError(
        f"档案缺席或哈希不符（cutover {cutover_id} 锚定 {archive_root}，"
        f"候选 {len(candidates)} 份）")


def _parse_records(path: Path, body: bytes) -> list[dict]:
    """规范 JSONL 全量解析；空档案＝零行，空行/坏 JSON/非对象一律红。"""
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PageLedgerError(f"档案不可解析（{path} 不是 UTF-8）：{exc}") from exc
    records: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            raise PageLedgerError(f"档案不可解析（{path} 第 {lineno} 行为空）")
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PageLedgerError(
                f"档案不可解析（{path} 第 {lineno} 行 JSON 坏）：{exc}") from exc
        if not isinstance(record, dict):
            raise PageLedgerError(
                f"档案不可解析（{path} 第 {lineno} 行不是对象）")
        _validate_archive_record(path, lineno, record)
        records.append(record)
    return records


def archive_rows_for_stream(root, stream: str, *, policy=None) -> list[dict]:
    """返回该流在最近 cutover 水位内的档案行；无 cutover＝影子期，返回空列表。"""
    policy = policy if policy is not None else load_policy()
    from .read import OPS_FIELDS, RAW_TEXT_OPS, normalize_stream  # noqa: PLC0415  运行时晚加载

    name = normalize_stream(stream)
    if name not in STREAM_KINDS:
        raise PageLedgerError(f"流越闭集 {sorted(STREAM_KINDS)}：{stream!r}")
    kind = STREAM_KINDS[name]
    root_path = Path(root)
    pages = list(PageStore(root_path, policy=policy).iter_pages())
    cutover = latest_cutover(pages, policy)
    if cutover is None:
        return []
    cutover_id = str(cutover.get("page_id"))
    public = cutover.get("public")
    if not isinstance(public, dict):
        raise PageLedgerError(
            f"档案不可解析（cutover {cutover_id} public 不是对象）")
    archive_count = public.get("archive_page_count")
    if (isinstance(archive_count, bool) or not isinstance(archive_count, int)
            or archive_count < 0):
        raise PageLedgerError(
            f"档案不可解析（cutover {cutover_id} public.archive_page_count "
            f"须为非负整数）：{archive_count!r}")

    marks = cutover_watermarks(cutover, policy)
    if name not in marks:
        raise PageLedgerError(
            f"档案不可解析（cutover {cutover_id} 缺流 {name!r} 水位）")
    max_seq = int(marks[name]["max_seq"])
    archive_path, body = _matching_archive(
        root_path, policy, public.get("archive_root"), cutover_id)
    records = _parse_records(archive_path, body)
    if len(records) != archive_count:
        raise PageLedgerError(
            f"档案行数不符（cutover {cutover_id} public.archive_page_count="
            f"{archive_count}，档案实际 {len(records)} 行）")

    selected: list[tuple[int, int, dict]] = []
    seen_seq: set[int] = set()
    for lineno, record in enumerate(records, start=1):
        if record.get("stream") != name:
            continue
        seq = record["seq"]
        if seq in seen_seq:
            raise PageLedgerError(
                f"档案不可解析（{archive_path} 第 {lineno} 行 seq 重复）：{seq}")
        seen_seq.add(seq)
        if seq <= max_seq:
            selected.append((seq, lineno, record))
    selected.sort(key=lambda item: item[0])

    actual_rows = len(selected)
    actual_legacy_rows = sum(
        1 for _seq, _lineno, record in selected
        if str(record.get("origin")) == "legacy"
    )
    actual_max_seq = selected[-1][0] if selected else 0
    if selected:
        actual_last_hash = selected[-1][2]["hash"]
    else:
        chain = policy.get("chain") if isinstance(policy, dict) else None
        actual_last_hash = chain.get("genesis") if isinstance(chain, dict) else None
        if not isinstance(actual_last_hash, str) or not actual_last_hash.strip():
            raise PageLedgerError(
                f"档案水位不可解析（政策件缺 [chain].genesis，空流 {name!r} "
                "的 last_hash 无从核对）")
    watermark = marks[name]
    mismatches: list[str] = []
    for key, actual in (("rows", actual_rows),
                        ("legacy_rows", actual_legacy_rows),
                        ("max_seq", actual_max_seq),
                        ("last_hash", actual_last_hash)):
        expected = watermark[key]
        if actual != expected:
            mismatches.append(f"{key} 水位 {expected!r} / 档案 {actual!r}")
    if mismatches:
        raise PageLedgerError(
            f"档案水位不符（cutover {cutover_id} 流 {name}："
            + "；".join(mismatches) + "）")

    public_names = public_fields(policy, kind)
    _required, optional = OPS_FIELDS.get(name, ((), ()))
    raw_text = RAW_TEXT_OPS.get(name, frozenset())
    rows: list[dict] = []
    for _seq, _lineno, record in selected:
        payload = record["payload"]
        row = {key: payload[key] for key in public_names if key in payload}
        row["ts"] = payload.get("ts", record.get("ts"))
        # 档案＝旧库冻结史；原文 ops（note／steps）留在档案 payload 里，不入读投影
        # ——合并读投影与旧读法逐行同形（R401）。
        for key in list(_required) + list(optional):
            if key in payload and key not in raw_text:
                row[key] = payload[key]
        rows.append(row)
    return rows
