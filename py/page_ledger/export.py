#!/usr/bin/env python3
"""活页账外部导出（page_ledger.export）——整页体外发，敏感原文（抽屉明文）不出门。

按施工契约 §10（D 席）与回炉口径实现 `export_ext(pages, out_dir, policy)`：
  - 写 `<out_dir>/pages.jsonl`（每行一条整页体，canonical_json，按 page_id 排序）；
  - 每行写整页体（页面本身就是公开面＋承诺：v／kind／entity_key／semantic_id／
    decision_hash／public／refs／parents／by／via／ts／origin／batch_id／page_id，
    以及可选的 commitment／content_ref／边／on_behalf_of）——外部可据此重算
    page_id 与 semantic_id，并用 commitment 对抽屉披露的 payload＋salt 复算承诺；
    抽屉里的敏感原文一律不写（本件不读抽屉、不要求抽屉钥）；
  - 每条整页体逐条过 `public.scan_export`；命中政策件 [page.export].forbidden_patterns
    （秘密、绝对路径、抽屉痕迹）即拒导，且整批一条不写（先全验后落盘）。

失败语义（fail-closed）：源页不合规（A1 validate_page 红单）／扫描命中禁词／
page_id 重复——一律 PageLedgerError，不静默跳过、不部分落盘。

授权链：用户裁定 2026-12-02「台账需要优化，并行推进是常态」（活页账 v1）
→ experiments/rigs/spec-page-ledger-v1.md §10 → 本件
→ runtime/tests/test_page_ledger_export.py（考题面）。
"""
from __future__ import annotations

import copy
import os
from collections.abc import Iterable
from pathlib import Path

from .canon import canonical_json
from .errors import PageLedgerError
from .page import PAGE_FIELDS, validate_page
from .public import scan_export

EXPORT_FILENAME = "pages.jsonl"
# 整页体键面＝页字段闭集＋自寻址 page_id；可选字段只在该页实际带该字段时出现。
EXPORT_RECORD_KEYS = PAGE_FIELDS + ("page_id",)


def _export_record(page: dict) -> dict:
    """从合规页提取整页体（深拷贝）；validate_page 已保证无闭集外字段。"""
    return {key: copy.deepcopy(page[key]) for key in EXPORT_RECORD_KEYS
            if key in page}


def _prepare(pages: Iterable[dict], policy: dict) -> list[dict]:
    """全批验页→取整页体→逐条扫描；任一条不合即整批拒（返回待写记录列表）。"""
    if isinstance(pages, (str, bytes, dict)) or not isinstance(pages, Iterable):
        raise PageLedgerError("pages 必须是页对象的可迭代集合")
    records: list[dict] = []
    seen_ids: set[str] = set()
    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            raise PageLedgerError(f"导出红：第 {index} 条页不是 JSON 对象")
        page_id = page.get("page_id")
        label = page_id if isinstance(page_id, str) else f"第 {index} 条"
        problems = validate_page(page, policy)
        if problems:
            raise PageLedgerError(
                f"导出红：源页不合规（{label}）：" + "；".join(problems))
        if page_id in seen_ids:
            raise PageLedgerError(f"导出红：page_id 重复（{page_id}）")
        seen_ids.add(page_id)
        record = _export_record(page)
        hits = scan_export(policy, record)
        if hits:
            raise PageLedgerError(
                f"导出拒：{label} 命中导出禁词——" + "；".join(hits))
        records.append(record)
    # 按 page_id 字典序输出：同输入同字节（外部核对不受传入顺序影响）。
    records.sort(key=lambda item: item["page_id"])
    return records


def _write_atomic(path: Path, data: bytes) -> None:
    """临时文件 fsync 后 os.replace；重导同字节＝幂等覆盖（导出物是派生物，可重建）。"""
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}-{os.urandom(6).hex()}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        raise
    try:
        dir_fd = os.open(path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    except OSError:
        pass
    finally:
        os.close(dir_fd)


def export_ext(pages: Iterable[dict], out_dir, policy: dict) -> Path:
    """把页集合导出为 `<out_dir>/pages.jsonl`（每行一条整页体）；返回写入路径。

    先全批验页与扫描（任一条红即整批拒，一条不写），再原子落盘。
    不读抽屉：导出只带页上的 commitment／content_ref，不含抽屉明文。
    """
    if not isinstance(out_dir, (str, os.PathLike)):
        raise PageLedgerError(f"out_dir 必须是路径（实得 {type(out_dir).__name__}）")
    target_dir = Path(out_dir).expanduser()
    records = _prepare(pages, policy)
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PageLedgerError(f"导出目录不可建（{target_dir}）：{exc}") from exc
    if not target_dir.is_dir():
        raise PageLedgerError(f"导出目录不是目录：{target_dir}")
    body = "".join(
        canonical_json(record) + "\n" for record in records
    ).encode("utf-8")
    path = target_dir / EXPORT_FILENAME
    _write_atomic(path, body)
    return path
