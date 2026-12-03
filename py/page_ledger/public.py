#!/usr/bin/env python3
"""活页账公开面拆分与导出扫描（page_ledger.public）——键面闭集与禁词红单，零私设规则。

授权链：experiments/rigs/spec-page-ledger-v1.md §4.3／§10（活页账 v1 施工契约，A2 席）→
        本件 → runtime/tests/test_page_ledger_policy.py（考题面）。

对外接口（spec §4.3）：
    split_public(policy, kind, payload) -> tuple[dict, dict]
        payload 键必须恰为 public_fields ∪ sensitive_fields；多一／少一即拒；
        返回（public, sensitive）两份；敏感面交 Drawer 加密存放，公开面进页文件。
    scan_export(policy, obj) -> list[str]
        递归扫字符串（含字典键），大小写不敏感匹配 [page.export].forbidden_patterns；
        命中即返回红单（空＝过）。红单只报禁词与路径，不回显命中原文（防二次泄露）。

失败语义（fail-closed）：政策件缺段／字段面坏形／payload 键面不合／命中禁词——
一律拒（抛 PageLedgerError 或返回非空红单），不静默补键、不静默放行。
"""
from __future__ import annotations

from collections.abc import Mapping

from .policy import PageLedgerError, _page_section, kind_rule


def split_public(policy: dict, kind: str, payload: dict) -> tuple[dict, dict]:
    """把 payload 拆成（public, sensitive）。

    键面口径：payload 键必须恰为该 kind 的 public_fields ∪ sensitive_fields——多／少即拒。
    投影按政策件声明顺序生成，payload 本身不被改动。
    """
    if not isinstance(payload, Mapping):
        raise PageLedgerError(
            f"payload 不是映射（kind={kind}，实得 {type(payload).__name__}）")
    rule = kind_rule(policy, kind)
    pub_raw = rule.get("public_fields")
    sens_raw = rule.get("sensitive_fields")
    if not isinstance(pub_raw, list) or not isinstance(sens_raw, list):
        raise PageLedgerError(
            f"[page.kinds.{kind}] 的 public_fields／sensitive_fields 缺键或不是列表（fail-closed）")
    public_names = tuple(pub_raw)
    sensitive_names = tuple(sens_raw)
    overlap = set(public_names) & set(sensitive_names)
    if overlap:
        raise PageLedgerError(
            f"政策件字段面交叠（kind={kind}）：{sorted(overlap)}——public 与 sensitive 不得同字段")
    expected = set(public_names) | set(sensitive_names)
    keys = set(payload)
    missing = sorted(expected - keys)
    extra = sorted((k for k in keys - expected), key=str)
    if missing or extra:
        raise PageLedgerError(
            f"payload 键面不合政策件闭集（kind={kind}）：缺 {missing}；多 {extra}"
            f"（应恰为 public_fields ∪ sensitive_fields）")
    public = {name: payload[name] for name in public_names}
    sensitive = {name: payload[name] for name in sensitive_names}
    return public, sensitive


def scan_export(policy: dict, obj) -> list[str]:
    """递归扫 obj 里的字符串（值＋字典键），命中 [page.export].forbidden_patterns 即红。

    匹配口径：大小写不敏感子串（casefold）；返回问题串列表，空＝过。
    红单只写「禁词＋路径」，不写命中原文——扫描报告本身不得成为泄漏面。
    """
    page = _page_section(policy)
    export = page.get("export")
    if not isinstance(export, dict):
        raise PageLedgerError("政策件缺 [page.export] 段（fail-closed）")
    patterns = export.get("forbidden_patterns")
    if not isinstance(patterns, list) or not patterns:
        raise PageLedgerError("[page.export].forbidden_patterns 缺键或为空（fail-closed）")
    normalized: list[tuple[str, str]] = []
    for pattern in patterns:
        if not isinstance(pattern, str) or not pattern:
            raise PageLedgerError(
                f"[page.export].forbidden_patterns 含非字符串或空元素：{pattern!r}")
        normalized.append((pattern, pattern.casefold()))
    problems: list[str] = []
    _scan(obj, "$", normalized, problems, set())
    return sorted(set(problems))


def _scan(value, path: str, patterns: list[tuple[str, str]],
          problems: list[str], seen: set[int]) -> None:
    """深度优先走对象：字符串查禁词，映射查键与值，序列查元素；循环引用只走一次。"""
    if isinstance(value, str):
        folded = value.casefold()
        for original, pattern in patterns:
            if pattern in folded:
                problems.append(f"命中禁词 {original!r}（{path}）")
        return
    if isinstance(value, Mapping):
        if id(value) in seen:
            return
        seen.add(id(value))
        for key, sub in value.items():
            key_path = f"{path}.{key}" if isinstance(key, str) else f"{path}[{key!r}]"
            if isinstance(key, str):
                _scan(key, key_path, patterns, problems, seen)
            _scan(sub, key_path, patterns, problems, seen)
        return
    if isinstance(value, (list, tuple, set, frozenset)):
        if id(value) in seen:
            return
        seen.add(id(value))
        for index, sub in enumerate(value):
            _scan(sub, f"{path}[{index}]", patterns, problems, seen)
