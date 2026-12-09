#!/usr/bin/env python3
"""持有校验（hold-check）——给注入面算指纹＋发三枚抗退化抽针，回验压缩/摘要/截断/换版。

用法（并入 guide 子命令；本件是库，不单独上册为 CLI）：
    python3 py/guide.py --hold-emit [--surface <面文件>]      # 现算指纹＋三枚抽针（缺省 AGENTS.md）
    python3 py/guide.py --hold-verify --held <指纹> --probe <针1> --probe <针2> --probe <针3> [--surface <面文件>]
    python3 py/guide.py --hold-selftest [--surface <面文件>]  # 四种坏料＋退化面自检（不落盘）
退出码：0＝绿/产出；1＝红（面变／针不全／三针退化）；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

为什么要抗退化：预研件把「每行前 12 字」当抽针，叙事索引每行都以同一前缀开头，
三针一模一样＝等于没验。本件不取行首固定前缀：先按指纹把面切成上/中/下三段，
每段按指纹选一行，再取该行**首个分隔符（｜／：／——）之后的 12 字**，没有分隔符
则取**行中间 12 字**；三针必须互不相同，且尽量在整面只出现一次。三针相同即本件
自己红（fail-closed，不把退化当绿）。

面指纹＝整份注入面 UTF-8 文本的 sha256 前 16 位（hc1: 前缀）；同一字节同指纹，
改一字即换指纹。verify 不只看指纹：指纹变了仍逐针点名——三针全在＝换版（改动在
别处）；部分/全部不在＝截断/压缩/摘要。零第三方依赖、零联网、零 LLM。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
AGENTS = PATHS.root / "AGENTS.md"

TOOL = "hold-check"
PROBE_LEN = 12
PROBE_COUNT = 3
FP_PREFIX = "hc1:"
SEPARATORS = ("｜", "：", "——")


class HoldError(Exception):
    """面不可发针（候选不足／三针退化／参数不全）——调用方必须按红处理。"""


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def fingerprint(text: str) -> str:
    """整面指纹：UTF-8 字节 sha256 前 16 位。同一文本同指纹，改一字即换。"""
    return FP_PREFIX + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _candidate_lines(lines: list[str]) -> list[tuple[int, str]]:
    """可发针的行：去首尾空白后至少 12 字，且不是纯分隔符行。"""
    out: list[tuple[int, str]] = []
    for lineno, raw in enumerate(lines, start=1):
        s = raw.strip()
        if len(s) < PROBE_LEN:
            continue
        if not set(s) - set("-|:： "):
            continue
        out.append((lineno, s))
    return out


def _probe_from_line(s: str) -> tuple[str, str]:
    """抽针取法（抗退化）：分隔符后 12 字优先，否则行中间 12 字——绝不取行首固定前缀。"""
    for sep in SEPARATORS:
        pos = s.find(sep)
        if pos >= 0:
            after = s[pos + len(sep):].strip()
            if len(after) >= PROBE_LEN:
                return after[:PROBE_LEN], f"sep:{sep}"
    start = max(0, (len(s) - PROBE_LEN) // 2)
    return s[start:start + PROBE_LEN], "mid"


def _region(lineno: int, total_lines: int) -> int:
    """按行号切上/中/下三段（0/1/2），保证三针在面上分散、截断必掉针。"""
    if total_lines <= 0:
        return 0
    return min(2, (lineno - 1) * 3 // total_lines)


def _shuffled(subset: list[tuple[int, str]], digest: bytes, salt: bytes) -> list[tuple[int, str]]:
    """指纹驱动的确定序：同面同序，不同面换行位。"""
    return sorted(subset, key=lambda it: hashlib.sha256(
        digest + salt + it[0].to_bytes(4, "big")).hexdigest())


def build(text: str) -> tuple[str, list[dict]]:
    """对一面现算指纹＋三枚抽针；三针退化即抛 HoldError（工具自己红）。"""
    lines = text.splitlines()
    cand = _candidate_lines(lines)
    if len(cand) < PROBE_COUNT:
        raise HoldError(f"可发针的行只有 {len(cand)} 行，不足 {PROBE_COUNT} 行——面太薄，fail-closed")

    digest = hashlib.sha256(text.encode("utf-8")).digest()
    total = max(1, len(lines))
    chosen: list[dict] = []
    used_probes: set[str] = set()
    used_lines: set[int] = set()

    for region in range(PROBE_COUNT):
        sub = [c for c in cand if c[0] not in used_lines and _region(c[0], total) == region]
        if not sub:
            sub = [c for c in cand if c[0] not in used_lines]
        # 先挑「整面唯一」的针（截断/换位更敏感），没有退而求其次只要求三针互异。
        picks: list[tuple[int, str, str]] = []
        for lineno, s in _shuffled(sub, digest, bytes([region])):
            probe, how = _probe_from_line(s)
            if probe in used_probes:
                continue
            picks.append((lineno, probe, how))
            if text.count(probe) == 1:
                break
        if not picks:
            raise HoldError(
                f"第 {region + 1} 枚抽针选不出与其它针不同的抽针（本段候选 {len(sub)} 行）"
                "——面退化：可用内容不足或抽针雷同")
        lineno, probe, how = picks[-1]
        used_probes.add(probe)
        used_lines.add(lineno)
        chosen.append({"index": region + 1, "line": lineno, "probe": probe, "how": how})

    probes = [c["probe"] for c in chosen]
    if len(set(probes)) != PROBE_COUNT:
        raise HoldError(f"三针退化：抽出的针不互异 {probes!r}——拒绝把雷同针当校验")
    return fingerprint(text), chosen


def verify(text: str, held_fp: str, probes: list[str]) -> dict:
    """回验：指纹与三针都对才绿；否则红并点名坏在哪。"""
    if len(probes) != PROBE_COUNT:
        raise HoldError(f"须给 {PROBE_COUNT} 枚抽针，收到 {len(probes)} 枚")
    cur_fp = fingerprint(text)
    missing = [(i + 1, p) for i, p in enumerate(probes) if p not in text]
    if cur_fp == held_fp and not missing:
        return {"status": "ok", "detail": f"指纹与三针全对（{cur_fp}）"}
    if cur_fp == held_fp:
        # 指纹同却找不到针＝持有物造假/错配，不能放绿。
        names = "、".join(f"第{i}针「{p}」" for i, p in missing)
        return {"status": "red",
                "detail": f"指纹同但抽针不在面：{names}——持有物与面错配（fail-closed）"}
    if missing:
        names = "、".join(f"第{i}针「{p}」" for i, p in missing)
        kind = "摘要/换面" if len(missing) == PROBE_COUNT else "截断/压缩"
        return {"status": "red",
                "detail": f"{kind}：指纹 {held_fp}→{cur_fp}；不在面的针：{names}"}
    return {"status": "red",
            "detail": f"换版：三针都在但面指纹已变（{held_fp}→{cur_fp}）——改动在别处，须重发面与针"}


def surface_problems(text: str) -> list[str]:
    """给 guide --check 用：发针＋回验一条龙，任何红即返回问题清单。"""
    try:
        fp, probes = build(text)
        result = verify(text, fp, [p["probe"] for p in probes])
    except HoldError as e:
        return [f"抽针自检红：{e}"]
    if result["status"] != "ok":
        return [f"抽针自检红：{result['detail']}"]
    return []


# ———————————————— 自检面：四种坏料＋退化面（内存，不落盘） ————————————————

def _synthetic_face() -> str:
    """无 AGENTS 时的合成面：每行分隔符后头 12 字都不同，足够发三针。"""
    return "\n".join(
        f"第{i:02d}节：编号{i:02d}的合成段落，包含各不相同的内容与标点。" for i in range(1, 61))


def selftest(surface: Path = AGENTS) -> int:
    text = surface.read_text(encoding="utf-8") if surface.is_file() else _synthetic_face()
    cases: list[tuple[str, bool, str]] = []

    def record(name: str, ok: bool, detail: str) -> None:
        cases.append((name, ok, detail))
        print(f"[{'绿' if ok else '红'}] {name}：{detail}")

    try:
        fp, probes = build(text)
        probe_words = [p["probe"] for p in probes]
        record("正例发针", len(set(probe_words)) == 3,
               f"三针互不相同 {probe_words!r}，指纹 {fp}")
        good = verify(text, fp, probe_words)
        record("未变面回验", good["status"] == "ok", good["detail"])
    except HoldError as e:
        record("正例发针", False, f"发针失败：{e}")
        return emit("reject", [f"自检红：{e}"], 1)

    half = text[: max(1, len(text) // 2)]
    bad_trunc = verify(half, fp, probe_words)
    record("坏料①截断一半", bad_trunc["status"] == "red", bad_trunc["detail"])

    summary = "\n".join(text.splitlines()[:5]) + "\n（摘要：正文已压缩）"
    bad_sum = verify(summary, fp, probe_words)
    record("坏料②换成摘要", bad_sum["status"] == "red", bad_sum["detail"])

    record("坏料③面没变", good["status"] == "ok", "同面同指纹同三针＝绿")

    changed = text + "\n- 追加一行：面已换版，但三枚旧针仍在。\n"
    bad_ver = verify(changed, fp, probe_words)
    record("坏料④换版（针都在）", bad_ver["status"] == "red" and "换版" in bad_ver["detail"],
           bad_ver["detail"])

    # 退化面：所有可用行内容雷同，按任何取法三针都会相同——工具必须自己红。
    degenerate = "\n".join(
        f"- [narrative] 同一段叙事重复出现，抽针必然退化。第{i:02d}行" for i in range(1, 91))
    degenerate_red = False
    degenerate_detail = ""
    try:
        build(degenerate)
    except HoldError as e:
        degenerate_red = "退化" in str(e)
        degenerate_detail = str(e)
    record("坏料⑤三针相同（退化面）", degenerate_red,
           degenerate_detail if degenerate_detail else "退化面竟发出三针——工具未自红")

    failed = [name for name, ok, _ in cases if not ok]
    if failed:
        print(f"hold-check --selftest 红：{len(failed)} 型未抓到 —— {'、'.join(failed)}")
        return emit("reject", {"failed": failed}, 1)
    print(f"hold-check --selftest 绿：{len(cases)} 型（正例＋四种坏料＋三针退化自红）。")
    return emit("ok", f"{len(cases)} 型自检通过", 0)


# ———————————————— 入口 ————————————————

def _parse(argv: list[str]) -> tuple[str, Path, list[str], list[str], list[str]]:
    if not argv:
        raise HoldError("缺子命令（emit／verify／--selftest）")
    cmd, rest = argv[0], argv[1:]
    surface = AGENTS
    held: list[str] = []
    probes: list[str] = []
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg == "--surface" and i + 1 < len(rest):
            surface = Path(rest[i + 1])
            i += 2
        elif arg == "--held" and i + 1 < len(rest):
            held.append(rest[i + 1])
            i += 2
        elif arg == "--probe" and i + 1 < len(rest):
            probes.append(rest[i + 1])
            i += 2
        else:
            raise HoldError(f"不认得参数 {arg!r}")
    return cmd, surface, held, probes, rest


def _load(surface: Path) -> str:
    if not surface.is_file():
        raise HoldError(f"缺注入面 {surface}（fail-closed，不拿默认值冒充）")
    return surface.read_text(encoding="utf-8")


def main(argv: list[str]) -> int:
    try:
        cmd, surface, held, probes, _ = _parse(argv)
        if cmd == "--selftest":
            return selftest(surface)
        if cmd == "emit":
            if held or probes:
                raise HoldError("emit 不接受 --held/--probe")
            text = _load(surface)
            fp, rows = build(text)
            rel = surface if not surface.is_absolute() else surface
            print(f"注入面：{rel}（{len(text.splitlines())} 行／{len(text)} 字符）")
            print(f"指纹：{fp}")
            print("抽针（互不相同，按指纹选行＋分隔符后/行中 12 字）：")
            for row in rows:
                print(f"  {row['index']}. 第 {row['line']} 行（{row['how']}）「{row['probe']}」")
            print("自检：三针互不相同（绿）")
            return emit("ok", {"surface": str(rel), "fingerprint": fp,
                               "probes": rows}, 0)
        if cmd == "verify":
            if len(held) != 1:
                raise HoldError("verify 须恰好一个 --held <指纹>")
            text = _load(surface)
            result = verify(text, held[0], probes)
            if result["status"] == "ok":
                print(f"hold-check verify 绿：{result['detail']}")
                return emit("ok", result["detail"], 0)
            print(f"hold-check verify 红：{result['detail']}")
            return emit("reject", result["detail"], 1)
        raise HoldError(f"不认得子命令 {cmd!r}（emit／verify／--selftest）")
    except HoldError as e:
        print(f"hold-check 红：{e}")
        return emit("usage", str(e), 2)
    except OSError as e:
        print(f"hold-check 红：读面失败 {e}")
        return emit("reject", str(e), 1)
