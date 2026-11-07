#!/usr/bin/env python3
"""声明检查登记处（claim-checks）——头注里每条承重声明对应一段可执行判据。

被防漂门 py/header_claims.py 消费：core/law/header-claims.toml 里每条 [[claim]] 的
`check` 必须在这里登记，门每次跑都真执行一遍（不跑＝假门）。

约定：
  - 每个检查返回 `(ok: bool, detail: str)`；detail 在失败时写清「哪条断言没兑现」；
  - 坏料全住 tempfile／内存夹具，不碰盘上法册（跑门不改法）；
  - 检查 id 连字符小写、全局唯一；登记即须被 claim 引用（门查「无人引用即红」）。
"""
from __future__ import annotations

import copy
import tempfile
from pathlib import Path
from typing import Callable

import context_assembler as ca

TOOL = "claim-checks"

# id → (人读说明, 判据函数)。顺序即登记序，便于 --list 与报告抄排。
CHECKS: dict[str, tuple[str, Callable[[], tuple[bool, str]]]] = {}


def machine_check(check_id: str, desc: str):
    """登记一个机器检查（重复 id 直接炸——撞名会让两条 claim 悄悄共用一段判据）。"""
    def deco(fn):
        if check_id in CHECKS:
            raise RuntimeError(f"检查 id 重复：{check_id}")
        CHECKS[check_id] = (desc, fn)
        return fn
    return deco


# ———————————————— 夹具小工具（不落盘法册） ————————————————

def _load_fixture(mutate=None) -> dict:
    doc = ca._fixture_registry()
    if mutate is not None:
        mutate(doc)
    with tempfile.TemporaryDirectory() as tds:
        return ca.load_registry(ca._write_registry(doc, Path(tds)))


def _load_reject(mutate, needle: str) -> tuple[bool, str]:
    try:
        _load_fixture(mutate)
    except ca.AssembleError as e:
        return (needle in str(e), str(e))
    return (False, "没有拒载（声明无实现＝假门）")


def _assemble(extra=None, mutate_reg=None, share_overrides=None,
              budget: int = 100) -> dict:
    doc = ca._fixture_registry()
    if mutate_reg is not None:
        mutate_reg(doc)
    with tempfile.TemporaryDirectory() as tds:
        td = Path(tds)
        art = td / "artifacts"
        art.mkdir()
        (art / "big.txt").write_text("\n".join(f"line {i}" for i in range(1, 41)),
                                     encoding="utf-8")
        reg = ca.load_registry(ca._write_registry(doc, td))
        plan = ca._fixture_plan(budget=budget, extra=extra)
        return ca.assemble(plan, reg, art, allow_foreign=True,
                           share_overrides=share_overrides)


def _assemble_reject(extra, needle: str, share_overrides=None) -> tuple[bool, str]:
    try:
        _assemble(extra=extra, share_overrides=share_overrides)
    except ca.AssembleError as e:
        return (needle in str(e), str(e))
    return (False, "没有拒装（声明无实现＝假门）")


# ———————————————— 六条声明的检查 ————————————————

@machine_check("locator_derived_at_load",
               "id==locator 而 loading≠derived 即整册拒载；保持 derived 则放行")
def locator_derived_at_load() -> tuple[bool, str]:
    def mut(doc):
        next(r for r in doc["kind"] if r["id"] == "locator")["loading"] = "resident"

    ok_neg, detail = _load_reject(mut, "derived")
    try:
        good = _load_fixture()
        ok_pos = good["kinds"]["locator"]["loading"] == "derived"
    except ca.AssembleError as e:                       # 正例被自家人误拒
        return (False, f"正例也被拒：{e}")
    return (ok_neg and ok_pos, f"负例＝{detail}；正例 locator=derived")


@machine_check("registry_full_file_hash",
               "指纹随整份文件字节变：只改注释也换指纹；同文件同文同指纹")
def registry_full_file_hash() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tds:
        path = ca._write_registry(ca._fixture_registry(), Path(tds))
        before = ca.load_registry(path)["version"]
        same = ca.load_registry(path)["version"]
        path.write_text(path.read_text(encoding="utf-8") + "# 只改注释一个字\n",
                        encoding="utf-8")
        after = ca.load_registry(path)["version"]
    ok = (before.startswith("ck:") and before == same and after != before)
    return (ok, f"{before} / 同文 {same} / 只改注释 {after}")


@machine_check("unknown_kind_at_entry",
               "未声明 kind 在装配入口第一条拒（先于份额覆盖等别的校验）")
def unknown_kind_at_entry() -> tuple[bool, str]:
    # 同一次调用里塞两处坏料：坏的份额覆盖（2.0）与未知 kind。若未知 kind 不是入口第一验，
    # 报出来的会是份额覆盖的错——这正是「时点错位」的机械指纹。
    ok_neg, detail = _assemble_reject(
        extra=[{"id": "mystery", "kind": "unknown-kind", "tokens": 5, "match": "hit"}],
        needle="未在注册表声明",
        share_overrides={"charter": 2.0})
    return (ok_neg, detail)


@machine_check("verify_structural_only",
               "verify 只验闭集与 untrusted≠none；按值执行的复核确实不存在")
def verify_structural_only() -> tuple[bool, str]:
    def bad_verify(doc):
        doc["kind"][0]["verify"] = "bogus"

    def none_untrusted(doc):
        next(r for r in doc["kind"] if r["id"] == "tool-result")["verify"] = "none"

    ok_a, d_a = _load_reject(bad_verify, "verify")
    ok_b, d_b = _load_reject(none_untrusted, "untrusted")
    try:
        # 正例面：charter(verify=guide)／snippet(verify=source) 原样装入——
        # 若将来真做了按值复核，这条正例与声明必须同批改，否则门红即是正确行为。
        res = _assemble()
        ok_c = any(c["kind"] == "charter" for c in res["sections"])
    except ca.AssembleError as e:
        return (False, f"正例被拒：{e}")
    return (ok_a and ok_b and ok_c,
            f"坏 verify＝{d_a}；untrusted+none＝{d_b}；正例装入＝{ok_c}")


@machine_check("drop_summarize_is_plain_drop",
               "drop=summarize 超份额时直接丢（留 policy=summarize），不生成摘要")
def drop_summarize_is_plain_drop() -> tuple[bool, str]:
    def mut(doc):
        next(r for r in doc["kind"] if r["id"] == "snippet")["drop"] = "summarize"

    # snippet 份额 .4 × 预算 100 ＝ cap 40；已有 20，再塞 35 → 55 > 40，必被丢。
    res = _assemble(mutate_reg=mut, extra=[{"id": "b.py#1-3", "kind": "snippet",
                                            "tokens": 35, "match": "hit",
                                            "source": "b.py", "content": "y",
                                            "version": "v1"}])
    drop = next((d for d in res["dropped"] if d["id"] == "b.py#1-3"), None)
    ok = (drop is not None and drop["policy"] == "summarize"
          and not any(c["id"] == "b.py#1-3" for c in res["sections"]))
    return (ok, str(drop))


@machine_check("derived_derivation_shape_only",
               "derived 只验 derivation 形；条目内容不校验是否命中 evidence_req")
def derived_derivation_shape_only() -> tuple[bool, str]:
    base = {"id": "loc-bad", "kind": "locator", "tokens": 10,
            "source": "stack", "content": "a.py:sym:1 [1-1] 堆栈命中"}

    ok_a, d_a = _assemble_reject(extra=[dict(base)], needle="CTX-20")
    ok_b, d_b = _assemble_reject(
        extra=[dict(base, derivation="artifact:xyz.json")], needle="形不合")
    try:
        # 正例：凭据形合即放行——条目是「凭空指路」（made/up.py 不在任何 evidence_req 里）
        # 也照样装得进去，这正是本声明的限度（候办 H-6），不是漏洞被藏起来。
        res = _assemble(budget=2000, extra=[dict(base, id="loc-bogus",
                                                 content="made/up.py:sym:1 [1-1] 胡说",
                                                 derivation="ev:round-25")])
        card = next((c for c in res["sections"] if c["id"] == "loc-bogus"), None)
        ok_c = card is not None and card.get("derivation") == "ev:round-25"
    except ca.AssembleError as e:
        return (False, f"形合凭据反被拒：{e}")
    return (ok_a and ok_b and ok_c,
            f"缺凭据＝{d_a}；形不合＝{d_b}；条目未校验仍装入＝{ok_c}")
