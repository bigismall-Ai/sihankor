#!/usr/bin/env python3
"""一次性生成器：签收批准范围白名单 core/law/signoff-approval-scope.toml。

回炉背景（用户 2026-12-03 裁定）：
  用户当时只批准「账本截至第 260 行、live 未撤的 ZCode/别名机器代录 human_signed」共 35 行
  （22 行 ZCode 直签＋13 行别名），记 by=moc、via=ZCode、legacy_basis=user_confirmed_2026-12-03。
  旧实现按**行形状**判：凡机器代录且未撤的人签一律记 user_confirmed——账本后来长出的第
  268 行（human_signed signer=ZCode）就被自动记成「用户批准过」。本生成器把批准范围从
  形状收窄为**点名行指纹白名单**：判据住数据件，migrate_signoffs.py 只查表。

生成口径（确定性、可复跑同字节）：
  - 读 core/law/signoffs.ndjson（只读，原件一字不改）；
  - 取 1..through_line（缺省 260＝用户批准时的账本快照）内的行；
  - 条件＝kind==human_signed、signer 是机器代录形状（ZCode／"moc（用户批准…" 别名）、
    且该行未被任何生效撤单撤过（撤单判定复用 signoff_pages._row_retractions，与迁移同口径）；
  - 行指纹＝page_ledger.signoff_pages.legacy_line_digest（ev:<16hex>，与 migration 同公式）；
  - 顺序按源账行号升序；输出手工渲染的 TOML（固定字段序、固定换行，跑两遍 md5 相同）。

自查（硬断言，不通过即以退出码 1 结束、不写产物）：
  approved_count == 35，其中 ZCode 直签 22＋别名 13；指纹无重复。

用法（仓库根跑）：
  python3 experiments/rigs/gen-signoff-approval-scope.py
  python3 experiments/rigs/gen-signoff-approval-scope.py --through-line 260 --out core/law/signoff-approval-scope.toml

授权链：用户裁定 2026-12-03「35 行历史签收按批准过记」＋2026-12-04 回炉
（批准范围改点名名单制）→ py/page_ledger/migrate_signoffs.py（只查表）→ 本件产物。
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "py"))

from page_ledger.errors import PageLedgerError  # noqa: E402
from page_ledger.signoff_pages import (  # noqa: E402
    _row_retractions, legacy_line_digest,
)

DEFAULT_LEDGER = REPO / "core" / "law" / "signoffs.ndjson"
DEFAULT_OUT = REPO / "core" / "law" / "signoff-approval-scope.toml"
DEFAULT_THROUGH_LINE = 260          # 用户批准时的账本快照行数（2026-12-03）
EXPECTED_TOTAL = 35                 # 批准范围行数（用户裁定原数）
EXPECTED_ZCODE_DIRECT = 22          # 其中 ZCode 直签
EXPECTED_ALIAS = 13                 # 其中 "moc（用户批准…" 别名
ALIAS_PREFIX = "moc（用户批准"
SCOPE_SCHEMA = "signoff-approval-scope-v1"
APPROVED_AT = "2026-12-03"
APPROVED_BASIS = "user_confirmed_2026-12-03"


def _is_agent_recorded(signer) -> bool:
    """机器代录形状（与 migrate_signoffs._is_agent_recorded 同口径）。"""
    return isinstance(signer, str) and (signer == "ZCode"
                                        or signer.startswith(ALIAS_PREFIX))


def _load_rows(path: Path) -> list[dict]:
    import json
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PageLedgerError(f"旧签收台账缺件：{path}（{exc}）") from exc
    rows: list[dict] = []
    for no, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise PageLedgerError(f"旧签收台账第 {no} 行不是合法 JSON：{exc}") from exc
        if not isinstance(row, dict):
            raise PageLedgerError(f"旧签收台账第 {no} 行不是对象")
        rows.append(row)
    return rows


def select_approved(rows: list[dict], through_line: int) -> list[tuple[int, str, str]]:
    """返回（1-based 行号, 行指纹, signer）列表；口径见模块头。"""
    if not 1 <= through_line <= len(rows):
        raise PageLedgerError(
            f"--through-line {through_line} 越界（账本现 {len(rows)} 行）")
    retracted, _source, failed = _row_retractions(rows)
    if failed:
        raise PageLedgerError(
            "旧签收台账撤单面不生效（批准范围判定不可靠，fail-closed）："
            + "；".join(failed[k] for k in sorted(failed)[:5])
        )
    picked: list[tuple[int, str, str]] = []
    for i, row in enumerate(rows[:through_line]):
        if row.get("kind") != "human_signed":
            continue
        signer = row.get("signer")
        if not _is_agent_recorded(signer):
            continue
        if i in retracted:                 # 被撤人签不在批准范围（用户只批 live 未撤）
            continue
        picked.append((i + 1, legacy_line_digest(row), signer))
    return picked


def _render(through_line: int, picked: list[tuple[int, str, str]]) -> bytes:
    direct = sum(1 for _no, _dg, signer in picked if signer == "ZCode")
    alias = len(picked) - direct
    # 硬断言（生成器自查）：数量与拆分不符即拒写。
    if len(picked) != EXPECTED_TOTAL:
        raise PageLedgerError(
            f"批准范围自查失败：应 {EXPECTED_TOTAL} 行，实得 {len(picked)} 行"
            f"（账本历史行被改？改范围须走用户裁定，不许静默换数）")
    if direct != EXPECTED_ZCODE_DIRECT or alias != EXPECTED_ALIAS:
        raise PageLedgerError(
            f"批准范围自查失败：ZCode 直签应 {EXPECTED_ZCODE_DIRECT}／别名应 "
            f"{EXPECTED_ALIAS}，实得 {direct}／{alias}")
    digests = [dg for _no, dg, _signer in picked]
    if len(set(digests)) != len(digests):
        raise PageLedgerError("批准范围自查失败：行指纹重复（同字节重复行不该重复点名）")

    lines: list[str] = [
        "# 签收批准范围（signoff-approval-scope）——用户批准范围的机械判据面。",
        "# 判据住本件：py/page_ledger/migrate_signoffs.py 只查表，不再按行形状推断「用户批准过」。",
        "# 本件由 experiments/rigs/gen-signoff-approval-scope.py 机械生成（勿手改；改范围须改裁定再重生成）。",
        f"# 授权链：用户 2026-12-03 只批准当时账本（截至第 {through_line} 行）live 未撤的机器代录人签",
        f"#   （ZCode／\"moc（用户批准…\" 别名）共 {EXPECTED_TOTAL} 行；账本此后新增的行（含第 268 行",
        "#   human_signed signer=ZCode）不在批准范围，一律 legacy_unverified。",
        "# 范围外一律 legacy_unverified；扩范围须改本件并走用户裁定，不许按形状自动获得 user_confirmed。",
        f"# 生成器自查：approved_count={len(picked)}（ZCode 直签 {direct} ＋ 别名 {alias}）。",
        "# 元数据：approved_at＝用户裁定日；approved_basis＝回填依据标记；",
        "#   approved_through_line＝判定时账本快照行数（名单行必须都在这行之前）。",
        f'schema = "{SCOPE_SCHEMA}"',
        f'approved_at = "{APPROVED_AT}"',
        f"approved_through_line = {through_line}",
        f'approved_basis = "{APPROVED_BASIS}"',
        f"approved_count = {len(picked)}",
        "rows = [",
    ]
    for no, digest, signer in picked:
        if signer == "ZCode":
            label = "ZCode 直签"
        else:
            label = "别名代录"
        lines.append(f'  "{digest}",  # 第 {no} 行 {label}')
    lines.append("]")
    return ("\n".join(lines) + "\n").encode("utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--through-line", type=int, default=DEFAULT_THROUGH_LINE)
    args = parser.parse_args(argv)
    try:
        rows = _load_rows(Path(args.ledger))
        picked = select_approved(rows, args.through_line)
        payload = _render(args.through_line, picked)
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)
        print(f"wrote {target} rows={len(picked)} "
              f"md5={hashlib.md5(payload).hexdigest()}")
    except PageLedgerError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
