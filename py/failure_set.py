#!/usr/bin/env python3
"""F 求值器（failure_set）——测试输出 → 统一三元组 → 失败测试集 F（语言无关）。

授权链：工单批61（防缠斗机制：验证目标注册表＋F 求值器＋收敛册）件1/件2 →
  本件 → 执法面 runtime/sihruntime/convergence.py（会话 F 轨迹＋CONV-03 检测，
  批61 件4）。

统一三元组：(target_id, outcome, duration)——
  * target_id：测试身份（字符串；语言各自的 id 形制由适配器提取）；
  * outcome：闭集住 core/law/judge-adapters.toml [registry].outcome_values
    （现读本件，码里零字面量）；
  * duration：秒（取不到＝0.0，不参与判据）。

F ＝ {target_id : outcome ∈ [registry].failing_outcomes}——**skip 不进 F**
（没跑≠失败），**error 进 F**（收集错／夹具错也是红）。

fail-closed（一律 raise FailureSetError，绝不带病出半份 F）：
  * JSON 破损（解析不了／不是对象／缺 tests 面）；
  * outcome 越闭集（注册表里没有的值）；
  * 歧义 id：同一 target_id 在同一份报告里出现**两种不同 outcome**（报不出
    唯一判定）；同 id 同 outcome 重复＝去重容忍（参数化重跑同身份同果）。

两个提取面（同一套三元组，同一套闭集）：
  * parse_json_report——canonical：pytest-json-report 插件的 JSON 报告
    （tests[].nodeid／outcome／call.duration）；
  * parse_console_output——控制台文本面：pytest -rA 输出的 FAILED/ERROR 行
    （批72 抽取纪律：summary∪excerpt 两源并集、异常尾巴在**第一个括号深度
    零的「 - 」处剥**、counts 行交叉校验另出读数不判据）。插件不在场的环境
    与历史账回放走这一面。

判卷零 LLM：本件只做机械解析与集合运算，零模型调用、零网络。
"""
from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

#: 注册表路径（现读 core_law 键下的 judge-adapters.toml；环境变量可覆盖——测试用）。
ADAPTERS_ENV = "SIH_JUDGE_ADAPTERS"
ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
ADAPTERS = PATHS.join("core_law", "judge-adapters.toml")

_TOOL = "failure_set"


class FailureSetError(Exception):
    """测试输出不合口径（JSON 破损／越闭集／歧义 id）——一律拒载（fail-closed）。"""


_CACHE: dict[tuple[str, float], dict] = {}


def adapters_path(path: Path | None = None) -> Path:
    """注册表路径：显式路径 > 环境变量 SIH_JUDGE_ADAPTERS > 仓内默认件。"""
    if path is not None:
        return Path(path)
    env = str(os.environ.get(ADAPTERS_ENV, "") or "").strip()
    return Path(env) if env else ADAPTERS


def load_registry(path: Path | None = None) -> dict:
    """装载适配器注册表（失败关闭）：缺件／坏件／缺段／越形制一律拒载。

    返回 {"kinds": (...), "outcome_values": (...), "failing_outcomes": (...),
          "adapters": {kind: row}}。
    """
    p = adapters_path(path)
    key = (str(p), p.stat().st_mtime if p.exists() else -1.0)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise FailureSetError(f"适配器注册表读不了（fail-closed）：{p}：{exc}") from exc
    reg = doc.get("registry")
    if not isinstance(reg, dict) or not str(reg.get("schema") or "").strip():
        raise FailureSetError(f"适配器注册表缺 [registry].schema（fail-closed）：{p}")
    outcomes = reg.get("outcome_values")
    failing = reg.get("failing_outcomes")
    for name, val in (("outcome_values", outcomes), ("failing_outcomes", failing)):
        if not isinstance(val, list) or not val or \
                not all(isinstance(x, str) and x.strip() for x in val):
            raise FailureSetError(
                f"适配器注册表 [registry].{name} 不是非空字符串表（fail-closed）：{p}")
    if not set(failing) <= set(outcomes):
        raise FailureSetError(
            f"failing_outcomes 越 outcome_values 闭集（fail-closed）：{p}")
    rows: dict[str, dict] = {}
    for row in doc.get("adapter") or []:
        if not isinstance(row, dict):
            raise FailureSetError(f"适配器行不是表（fail-closed）：{p}")
        kind = str(row.get("kind") or "").strip()
        if not kind:
            raise FailureSetError(f"适配器行缺 kind（fail-closed）：{p}")
        if kind in rows:
            raise FailureSetError(f"适配器 kind 重复注册（fail-closed）：{kind}：{p}")
        rows[kind] = dict(row)
    if not rows:
        raise FailureSetError(f"适配器注册表零行（fail-closed）：{p}")
    out = {"kinds": tuple(sorted(rows)), "outcome_values": tuple(outcomes),
           "failing_outcomes": tuple(failing), "adapters": rows}
    _CACHE[key] = out
    return out


def outcome_values(path: Path | None = None) -> tuple[str, ...]:
    """outcome 闭集（现读注册表）。"""
    return load_registry(path)["outcome_values"]


def failing_outcomes(path: Path | None = None) -> tuple[str, ...]:
    """进 F 的 outcome 闭集（skip 不进 F、error 进 F——判据住注册表）。"""
    return load_registry(path)["failing_outcomes"]


def adapter_installed(kind: str, path: Path | None = None) -> bool:
    """某 kind 的适配器**已装**没有？（注册行缺＝未注册＝False；行在看 installed。）"""
    rows = load_registry(path)["adapters"]
    row = rows.get(str(kind or "").strip())
    if row is None:
        return False
    return bool(row.get("installed", False))


def require_adapter(kind: str, path: Path | None = None) -> dict:
    """取**已装**适配器行——未注册／未装一律红（fail-closed；考题「注册表缺适配器」）。"""
    rows = load_registry(path)["adapters"]
    key = str(kind or "").strip()
    row = rows.get(key)
    if row is None:
        raise FailureSetError(
            f"适配器未注册：kind={key!r} 不在注册表闭集 {sorted(rows)} 内（fail-closed）")
    if not bool(row.get("installed", False)):
        raise FailureSetError(
            f"适配器未安装：kind={key!r} 注册行在册但 installed=false（fail-closed；"
            "反例床纪律——有真题需求才装）")
    return row


def _check_outcome(outcome: str, allowed: tuple[str, ...] | None) -> str:
    ok = allowed or outcome_values()
    if outcome not in ok:
        raise FailureSetError(
            f"outcome 越闭集：{outcome!r}（闭集 {list(ok)}）——fail-closed")
    return outcome


def failure_set_from_triples(triples, path: Path | None = None) -> frozenset:
    """三元组流 → 失败测试集 F（skip 不进 F；error 进 F；歧义 id fail-closed）。

    三元组形：(target_id, outcome, duration) 或 {"id","outcome","duration"}。
    歧义 id＝同一 target_id 出现**两种不同 outcome**——报不出唯一判定，整份拒。
    """
    failing = failing_outcomes(path)
    seen: dict[str, str] = {}
    for row in (triples or []):
        if isinstance(row, dict):
            tid = row.get("id")
            out = row.get("outcome")
            dur = row.get("duration")
        elif isinstance(row, (tuple, list)) and len(row) == 3:
            tid, out, dur = row
        else:
            raise FailureSetError(f"三元组形不合：{row!r}（要 (id, outcome, duration)）")
        tid = str(tid or "").strip()
        if not tid:
            raise FailureSetError("三元组缺 target_id（空身份）——fail-closed")
        out = _check_outcome(str(out or "").strip(), None)
        if not isinstance(dur, (int, float)) or isinstance(dur, bool):
            raise FailureSetError(f"duration 不是数：{tid}：{dur!r}——fail-closed")
        prior = seen.get(tid)
        if prior is not None and prior != out:
            raise FailureSetError(
                f"歧义 id：{tid} 同报告两种 outcome（{prior} vs {out}）——fail-closed")
        seen[tid] = out
    return frozenset(tid for tid, out in seen.items() if out in failing)


def parse_json_report(report, path: Path | None = None) -> list[dict]:
    """pytest-json-report JSON 报告 → 统一三元组清单（canonical 面）。

    接受 dict 或 JSON 文本/字节。报告形制（pytest-json-report）：
      {"tests": [{"nodeid": str, "outcome": str, "call": {"duration": float}|None,
                  "duration": float|None}, ...], ...}
    缺 tests 面／tests 不是表／条目缺 nodeid／outcome 越闭集／JSON 破损——
    一律 FailureSetError（fail-closed）。
    """
    if isinstance(report, (str, bytes, bytearray)):
        try:
            report = json.loads(report)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise FailureSetError(f"JSON 破损（解析失败）——fail-closed：{exc}") from exc
    if not isinstance(report, dict):
        raise FailureSetError(f"JSON 报告不是对象：{type(report).__name__}——fail-closed")
    tests = report.get("tests")
    if tests is None:
        # 无 tests 面＝没跑到任何测试（收集崩／空报告）——按破损处理（不冒充空集）。
        raise FailureSetError("JSON 报告缺 tests 面（fail-closed——不冒充空集）")
    if not isinstance(tests, list):
        raise FailureSetError("JSON 报告 tests 面不是表——fail-closed")
    allowed = outcome_values(path)
    out: list[dict] = []
    for row in tests:
        if not isinstance(row, dict):
            raise FailureSetError(f"tests 条目不是对象：{row!r}——fail-closed")
        nodeid = str(row.get("nodeid") or "").strip()
        if not nodeid:
            raise FailureSetError("tests 条目缺 nodeid——fail-closed")
        raw_out = str(row.get("outcome") or "").strip()
        outcome = _UNIFIED_OUTCOME_MAP.get(raw_out)
        if outcome is None:
            if raw_out in allowed:
                outcome = raw_out        # 注册表闭集内的原生值直通
            else:
                raise FailureSetError(
                    f"outcome 越闭集：{raw_out!r}（nodeid={nodeid}；统一闭集 "
                    f"{list(allowed)}）——fail-closed")
        duration = 0.0
        call = row.get("call")
        raw_dur = call.get("duration") if isinstance(call, dict) else None
        if not isinstance(raw_dur, (int, float)) or isinstance(raw_dur, bool):
            raw_dur = row.get("duration")
        if raw_dur is not None:
            if not isinstance(raw_dur, (int, float)) or isinstance(raw_dur, bool):
                raise FailureSetError(
                    f"duration 不是数：{nodeid}：{raw_dur!r}——fail-closed")
            duration = float(raw_dur)
        out.append({"id": nodeid, "outcome": outcome, "duration": duration})
    return out


#: pytest 原生 outcome → 统一 outcome（closed map；注册表闭集外的原生值一律红）。
_UNIFIED_OUTCOME_MAP = {
    "passed": "pass",
    "failed": "fail",
    "error": "error",
    "skipped": "skip",
    "xfailed": "skip",      # 预期失败＝没坏（不进 F）
    "xpassed": "pass",      # 意外通过＝过了（不进 F）
}


def failure_set(report, path: Path | None = None) -> frozenset:
    """pytest-json-report JSON 报告 → 失败测试集 F（skip 不进 F；error 进 F）。

    这是工单件2 点名的入口签名：`failure_set(json_report) -> frozenset(target_id
    where outcome ∈ {fail, error})`。
    """
    return failure_set_from_triples(parse_json_report(report, path), path)


# ────────────────────────────────────────────────────────────────────────
# 控制台文本面（impl_console）——pytest -rA 文本输出 → 同形三元组
# ────────────────────────────────────────────────────────────────────────

#: 状态行（pytest -rA 摘要）：`FAILED <nodeid>` / `ERROR <nodeid>`／
#: `PASSED <nodeid>`。SKIPPED/XFAIL/XPASS 行**不抽**——rA 形它们带的是
#: `[计数] 文件:行号` 定位不是 nodeid（抽了就是编 id）；skip 面以 JSON 报告
#: 为准（canonical 面），文本面只服务 F 抽取（skip 本就不进 F）。
_CONSOLE_ROW_RE = re.compile(
    r"^(?P<word>FAILED|ERROR|PASSED)\s+(?P<rest>\S.*)$")

#: 异常尾巴剥离（批⑲庚 judge.py 同款口径逐字对齐）：**只在括号深度 0 的
#: 第一个「 - 」处剥**——括号深度计 `([{` 全家（参数化 id 用方括号，
#: `test_p[x - y]` 里的 ` - ` 深度 > 0 不许误剥）；无 `::` 或无 ` - ` 原样返回。
def _strip_exception_suffix(nodeid: str) -> str:
    text = str(nodeid or "")
    if "::" not in text:
        return text
    depth = 0
    for index, char in enumerate(text):
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif depth == 0 and text.startswith(" - ", index):
            return text[:index].rstrip()
    return text


def parse_console_output(text, path: Path | None = None) -> list[dict]:
    """pytest 控制台文本 → 统一三元组（文本面；与 JSON 面同一套闭集与歧义判）。

    抽取纪律（批72 实测口径）：`FAILED/ERROR/PASSED <nodeid>` 状态行逐行抽
    （SKIPPED/XFAIL/XPASS 行带定位不带 nodeid——不抽、不编 id）；异常尾巴剥
    （括号深度零的首个「 - 」）；帽截（summary 只带部分行／excerpt 抖窗）是
    **抽样**——调用方要做 counts 交叉校验（counts_console 读数），本面如实抽、
    不补全、不猜。
    """
    if not isinstance(text, str):
        raise FailureSetError("控制台文本不是字符串——fail-closed")
    allowed = outcome_values(path)
    out: list[dict] = []
    for line in text.splitlines():
        m = _CONSOLE_ROW_RE.match(line.strip())
        if not m:
            continue
        word = m.group("word")
        outcome = _UNIFIED_OUTCOME_MAP.get(
            {"FAILED": "failed", "ERROR": "error", "PASSED": "passed"}.get(word, ""))
        if outcome is None:
            raise FailureSetError(f"状态词越闭集：{word!r}——fail-closed")
        if outcome not in allowed:
            # 统一闭集外的映射值（理论上到不了——map 与闭集同源）——fail-closed。
            raise FailureSetError(f"outcome 越闭集：{outcome!r}——fail-closed")
        nodeid = _strip_exception_suffix(m.group("rest").strip())
        if not nodeid:
            continue
        out.append({"id": nodeid, "outcome": outcome, "duration": 0.0})
    return out


#: `N failed, M passed` counts 行（交叉校验用；读数不判据——抽样面如实对照）。
_COUNTS_RE = re.compile(
    r"=\s*(?:(\d+)\s+failed)?[^\=]*?(?:(\d+)\s+passed)?[^\=]*?in\s")


def counts_console(text: str) -> dict:
    """从 counts 行抽 (failed, passed) 读数（**交叉校验用**，不参与判据）。

    抽不出＝{"failed": None, "passed": None}（如实缺——帽截／非 pytest 文本）。
    """
    failed = passed = None
    for line in text.splitlines():
        m = re.search(r"=\s*(\d+)\s+failed", line)
        if m:
            failed = int(m.group(1))
        m = re.search(r"(\d+)\s+passed", line)
        if m:
            passed = int(m.group(1))
    return {"failed": failed, "passed": passed}


def failure_set_console(text: str, path: Path | None = None) -> frozenset:
    """控制台文本 → 失败测试集 F（文本面入口；与 failure_set 同闭集同歧义判）。"""
    return failure_set_from_triples(parse_console_output(text, path), path)


def emit(status: str, detail, code: int) -> int:
    """单行 JSON 读数（库面出口——本件不设命令行面，读数走 import）。"""
    print(json.dumps({"tool": _TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code
