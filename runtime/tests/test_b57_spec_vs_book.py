#!/usr/bin/env python3
"""批57 spec↔册 对表考题——⑤（停滞判据＋不收敛收口）入册后，册与 spec 任一侧改动即红。

形制照批51 先例（runtime/tests/test_b51_formal_spec.py 的 check_spec_vs_code）：
正臂＝现状绿；负臂两改各一——改册（agent-runtime.toml 的 ⑤ 条语义锚）→红、
改 spec／政策件（liveness-policy.toml 的判据键）→红。负例一律走夹具副本，
不许真改册本位。

三方锚（锚形一字不动）：
  ① 册侧＝core/mathematical-model/agent-runtime.toml 的 AGT-36（停滞判据）与
     AGT-37（不收敛收口）两条——册条必须在场且其表达式带住语义锚符号；
  ② 政策侧＝core/law/liveness-policy.toml——[liveness] 的各层停滞判据键与
     [nonconvergence] 的催办／收口阈键必须在场（阈值数值住政策件，册内零数值）；
  ③ spec 侧＝core/formal/closure-gate.tla——棋规里的 StallAfter／NonconvAfter
     常量与 LIV 规则码必须与政策侧同形（跨侧锚）。

任一侧动了锚（册条改名／符号换掉／判据键改名／棋规常量改名）→ 对表红。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(REPO / "py"))
import sys
import boot  # noqa: E402  唯一引导件（根与逻辑键的唯一通道）
PATHS = boot.paths(REPO)
BOOK = PATHS.get("core_mathematical_model") / "agent-runtime.toml"
POLICY = PATHS.get("core_law") / "liveness-policy.toml"
SPEC = PATHS.get("core_formal") / "closure-gate.tla"

# 册侧：fact_id → 该条必须带住的语义锚（表达式里必须出现的符号/键）
BOOK_ANCHORS = {
    "AGT-36": ("stall_threshold", "last_progress", "advanced"),
    "AGT-37": ("nudge_after", "close_after", "same_result_count", "nudged", "finalized"),
}
# 政策侧：判据键（数值住政策件，册内零数值）
POLICY_ANCHORS = ("job_stall_s", "seat_stall_s", "batch_stall_s", "round_stall_s",
                  "nudge_after", "close_after")
# spec 侧：棋规常量与规则码（跨侧锚，与政策侧同形）
SPEC_ANCHORS = ("StallAfter", "NonconvAfter", "LIV-04", "LIV-02")


def _formula_block(book_text: str, fact_id: str) -> str | None:
    """取册内某条的 [[formula]] 块全文（取到下一条 [[formula]] 为止）。"""
    marker = f'fact_id = "{fact_id}"'
    if marker not in book_text:
        return None
    start = book_text.rfind("[[formula]]", 0, book_text.index(marker))
    nxt = book_text.find("[[formula]]", book_text.index(marker))
    return book_text[start:] if nxt == -1 else book_text[start:nxt]


def check_spec_vs_book(book_text: str, policy_text: str, spec_text: str) -> list[str]:
    """三方对表：册↔政策↔spec。返回红清单（空＝绿）。"""
    reds: list[str] = []
    for fid, anchors in BOOK_ANCHORS.items():
        block = _formula_block(book_text, fid)
        if block is None:
            reds.append(f"册内缺 {fid}（⑤ 收编条不在册）")
            continue
        expr = ""
        m = re.search(r'^expression = "(.*)"$', block, re.M)
        if m:
            expr = m.group(1)
        for a in anchors:
            if a not in expr:
                reds.append(f"{fid} 语义锚缺失：{a}")
    for a in POLICY_ANCHORS:
        if not re.search(rf"^\s*{re.escape(a)}\s*=", policy_text, re.M):
            reds.append(f"政策件判据键缺失：{a}")
    for a in SPEC_ANCHORS:
        if a not in spec_text:
            reds.append(f"spec 侧锚缺失：{a}")
    return reds


def _real_inputs() -> tuple[str, str, str]:
    return (BOOK.read_text(encoding="utf-8"),
            POLICY.read_text(encoding="utf-8"),
            SPEC.read_text(encoding="utf-8"))


class TestSpecVsBook(unittest.TestCase):
    """spec↔册 对表（⑤ 收编后）。"""

    def test_positive_arm_current_state_is_green(self):
        """正臂：现状绿（册条在位、政策判据键在位、棋规锚在位）。"""
        book, policy, spec = _real_inputs()
        reds = check_spec_vs_book(book, policy, spec)
        self.assertEqual(reds, [], f"现状竟然红：{reds}")

    def test_red_when_book_anchor_changes(self):
        """负臂一：改册（AGT-36 的语义锚符号被换掉）→ 红。"""
        book, policy, spec = _real_inputs()
        broken = book.replace("stall_threshold", "stall_budget")
        self.assertNotEqual(broken, book, "负例夹具没改到东西")
        reds = check_spec_vs_book(broken, policy, spec)
        self.assertTrue(reds, "改册竟然没红（闸没牙）")

    def test_red_when_book_entry_removed(self):
        """负臂一之二：册内 AGT-37 条被删 → 红。"""
        book, policy, spec = _real_inputs()
        block = _formula_block(book, "AGT-37")
        self.assertIsNotNone(block)
        broken = book.replace(block, "")
        self.assertNotEqual(broken, book, "负例夹具没改到东西")
        reds = check_spec_vs_book(broken, policy, spec)
        self.assertTrue(reds, "删册条竟然没红（闸没牙）")

    def test_red_when_policy_key_changes(self):
        """负臂二：改政策件判据键（nudge_after 改名）→ 红。"""
        book, policy, spec = _real_inputs()
        broken = policy.replace("nudge_after", "nudge_limit")
        self.assertNotEqual(broken, policy, "负例夹具没改到东西")
        reds = check_spec_vs_book(book, broken, spec)
        self.assertTrue(reds, "改政策件竟然没红（闸没牙）")

    def test_red_when_spec_anchor_changes(self):
        """负臂三：改 spec（棋规常量改名）→ 红。"""
        book, policy, spec = _real_inputs()
        broken = spec.replace("StallAfter", "StallBudget")
        self.assertNotEqual(broken, spec, "负例夹具没改到东西")
        reds = check_spec_vs_book(book, policy, broken)
        self.assertTrue(reds, "改 spec 竟然没红（闸没牙）")


if __name__ == "__main__":
    unittest.main()
