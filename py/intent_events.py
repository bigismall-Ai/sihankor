#!/usr/bin/env python3
"""意图事件账（intent-events）——intent.hypothesis.* 三型从运行日志接进正式账本。

工单批执法面（分支 law/workorder-roundtable，2026-11-10）第 5 处改动。

账位选择（侦察结论，如实报告）：
  material-events.ndjson 是誊写员域的断言转移账——kind 闭集 {logged}、事件键闭集
  {kind,claim,from,to,fact,by,prev,hash}（transcriber.py EVENT_KEYS／EVENT_KINDS
  冻结；RT-12 住 rulings/transcriber-v1.md），假设事件体 (h, kappa, state)
  装不进那套键闭集，域也不同（断言转移 vs 假设状态）。扩它的词表＝动另一域的冻结
  schema，越权。故新开侧账 intent-events.ndjson：同 material-events 口径
  （append-only、无时间戳、无随机、prev 链、sha16），事件型闭集不另立——直接读
  tide_poc.py EVENT_TYPES 里 D5 意图事件族入账批已扩员的三型（册、码同名绑定）。

事件体照 INT-23/24/25 见证夹具口径带 (h, kappa, state)（kappa＝精确有理串）。
工单面消费：sihruntime/workorder.py 与 chat_entry.py 按只读面重放本账，
查「来源假设是否认准（state=C）」与封口时 κ（AGT-17）。两读者不 import 本件
（runtime 不进 py/ 的 PYTHONPATH）——重放逻辑约 30 行，两侧各持一份同口径副本，
公式与 tide_poc.append_event 逐字一致（sha16(prev|type|canon(payload))）。

用法（进程内）：
    from intent_events import append_event, replay_hypotheses
    append_event("intent.hypothesis.transitioned",
                 {"h": "h1", "kappa": "1/2", "state": "C"})
    replay_hypotheses(load_events())   # → {"h1": {"kappa": "1/2", "state": "C"}}
环境变量 SIH_INTENT_EVENTS 覆盖账位（测试用）；缺省 intent-events.ndjson。

假设生命周期执法面（假设链接账批 law/intent-hypothesis-e2e，2026-11-10）：
    open_hypothesis / confirm_hypothesis / backtrack_hypothesis 三助手把
    INT-23（开立）/INT-24（改κ）/INT-25（迁移）接进真实 chat 流——κ 两值与状态词
    全从 intent-chain-params.toml [hypothesis] 段现读（环境变量
    SIH_INTENT_PARAMS 覆盖件位），缺件/缺段/缺键＝IntentLedgerError fail-closed，
    不许硬编码。幂等口径：同 h 已在账不重写 opened（判同合并 same＝并入既有假设，
    不另立假设、不写重复 opened——一意图一假设，批内多锚点与逐轮重拆都不破此口径）；
    同 h 已认准不重落 transitioned（重复确认重放语义不漂）；已 U 不重落回迁。
    runtime 读账侧（sihruntime/workorder.py）持同式参数读法与哈希链读法（零 import，
    对表测试钉同值同读数）。
本件不设命令行入口（不是 CLI、不上 cli-registry 册）——自检经 intent-chain 的
selftest 进程内调 _selftest()，册外 CLI 红线（自报门册盘对表）即由此起。
"""
from __future__ import annotations

import json
import os
import sys
import tomllib
from fractions import Fraction
from pathlib import Path

from boot import repo_root, paths as _paths  # noqa: E402  唯一 bootstrap

ROOT = repo_root(Path(__file__))
PATHS = _paths(ROOT)
import pathreg  # noqa: E402  共享解析库（沙箱根也经它取键）

LEDGER_ENV = "SIH_INTENT_EVENTS"
#: 账件后缀（从在册账本键派生；本件裸文件名只写基名，后缀不写布局字面）。
ACCT_SUFFIX = os.path.splitext(PATHS.rel("gate_ledger"))[1]
LEDGER_NAME = "intent-events" + ACCT_SUFFIX
LEDGER = PATHS.join("core_law", LEDGER_NAME)
# 假设生命周期参数件（[hypothesis] 段：κ 两值＋状态词）——写侧现读、缺件即红。
# 与 runtime/sihruntime/workorder.py 的同式读法零 import 对表（测试钉同值）。
HYP_PARAMS_ENV = "SIH_INTENT_PARAMS"
HYP_PARAMS = PATHS.join("core_law", "intent-chain-params.toml")
GENESIS = "0" * 16

sys.path.insert(0, str(PATHS.get("toolkit_devices")))
import tide_poc  # noqa: E402  事件型闭集住址（D5 批扩员；import 无副作用）


class IntentLedgerError(Exception):
    """意图事件账红：坏行／哈希链断／型越闭集——fail-closed。"""


# 三型名从 tide_poc.EVENT_TYPES 现读（前缀过滤，不抄字面量清单进本件）。
_PREFIX = "intent.hypothesis."
_HYP_KINDS = tuple(sorted(t for t in tide_poc.EVENT_TYPES if t.startswith(_PREFIX)))
#: 结构角色 → 事件名（opened／kappa_changed／transitioned，按尾段对应；
#: 与 INT-23/24/25 见证夹具的谓词尾段同名对表）。
KIND_OF_ROLE = {t[len(_PREFIX):]: t for t in _HYP_KINDS}


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def _chain_hash(prev: str, type_: str, payload: dict) -> str:
    import hashlib
    return hashlib.sha256((prev + "|" + type_ + "|" + _canon(payload))
                          .encode("utf-8")).hexdigest()[:16]


def ledger_path() -> Path:
    return Path(os.environ.get(LEDGER_ENV, "") or LEDGER)


def load_events(path: Path | None = None) -> list[dict]:
    """读账＋验链（fail-closed）：坏行／型越闭集／prev/hash 对不上即抛。"""
    p = Path(path) if path is not None else ledger_path()
    if not p.exists():
        return []
    out: list[dict] = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as exc:
            raise IntentLedgerError(f"意图事件账第 {i} 行不是 JSON：{exc}") from exc
        if not isinstance(ev, dict) or ev.get("type") not in _HYP_KINDS:
            raise IntentLedgerError(
                f"意图事件账第 {i} 行事件型越闭集（{_HYP_KINDS}）")
        if ev.get("t") != len(out):
            raise IntentLedgerError(f"意图事件账第 {i} 行 t 断（期望 {len(out)}）")
        prev = out[-1]["hash"] if out else GENESIS
        if ev.get("prev") != prev:
            raise IntentLedgerError(f"意图事件账第 {i} 行 prev 链断")
        if ev.get("hash") != _chain_hash(prev, ev["type"], ev.get("payload", {})):
            raise IntentLedgerError(f"意图事件账第 {i} 行 hash 与重算不符（被改或伪造）")
        out.append(ev)
    return out


def append_event(type_: str, payload: dict, path: Path | None = None) -> dict:
    """追加一条意图事件（型须在闭集；同输入在相同账头下重放字节确定）。"""
    if type_ not in _HYP_KINDS:
        raise IntentLedgerError(f"事件型 {type_!r} 不在闭集（{_HYP_KINDS}）")
    body = {"h": str(payload.get("h", "")), "kappa": str(payload.get("kappa", "")),
            "state": str(payload.get("state", ""))}
    if not body["h"] or not body["kappa"] or not body["state"]:
        raise IntentLedgerError("事件体须带齐 (h, kappa, state)（INT-23/24/25 口径）")
    p = Path(path) if path is not None else ledger_path()
    events = load_events(p)                     # 追加前先验链：不往坏账上接
    prev = events[-1]["hash"] if events else GENESIS
    ev = {"type": type_, "payload": body, "t": len(events),
          "prev": prev, "hash": _chain_hash(prev, type_, body)}
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(_canon(ev) + "\n")
    return ev


def replay_hypotheses(events: list[dict]) -> dict[str, dict]:
    """折叠出各假设现态：{h: {"kappa": str, "state": str}}（纯账投影，不猜）。"""
    out: dict[str, dict] = {}
    for ev in events:
        p = ev.get("payload", {})
        h = str(p.get("h", ""))
        if h:
            out[h] = {"kappa": str(p.get("kappa", "")),
                      "state": str(p.get("state", ""))}
    return out


def hypothesis_state(h: str, path: Path | None = None) -> tuple[str, str]:
    """查一条假设的 (state, kappa)；不在账＝("", "")（调用方按未认准处理）。"""
    row = replay_hypotheses(load_events(path)).get(str(h))
    return (row["state"], row["kappa"]) if row else ("", "")


# ─────────────────────────────────────────────────────────────────────────
# 假设生命周期执法面（INT-23/24/25）：κ 两值与状态词全从参数件现读（fail-closed）
# ─────────────────────────────────────────────────────────────────────────

def _validated_params(out: dict) -> dict:
    """校验 [hypothesis] 四键（κ 有理且在承诺域 [0,1]；状态词两枚非空异词）——
    文件读法与 dict 直传共走此检（判据住法源，直传也不许绕）。"""
    for key in ("kappa_initial", "kappa_confirmed"):
        try:
            v = Fraction(out[key])
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise IntentLedgerError(
                f"假设参数 {key} 缺或不是有理数串：{out.get(key)!r}") from exc
        if not (0 <= v <= 1):
            raise IntentLedgerError(
                f"假设参数 {key} 越承诺域 [0,1]（INT-21）：{out[key]!r}")
    if not out.get("state_unconfirmed") or not out.get("state_confirmed") \
            or out["state_unconfirmed"] == out["state_confirmed"]:
        raise IntentLedgerError(
            f"假设参数状态词不合口径（须两枚非空异词）：{out!r}")
    return out


def hyp_params(path: Path | None = None) -> dict:
    """读参数件 [hypothesis] 段：κ 两值＋状态词两枚。

    缺件/缺段/缺键/κ 不合成有理数或越 INT-21 承诺域 [0,1]/状态词空或同词
    ＝ IntentLedgerError（fail-closed，不许硬编码兜底）。
    """
    p = Path(path) if path is not None else Path(
        os.environ.get(HYP_PARAMS_ENV, "") or HYP_PARAMS)
    try:
        doc = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise IntentLedgerError(
            f"假设参数件读不了（fail-closed）：{p}：{exc}") from exc
    if not isinstance(doc.get("hypothesis"), dict):
        raise IntentLedgerError(
            f"假设参数件缺 [hypothesis] 段（fail-closed）：{p}")
    sec = doc["hypothesis"]
    try:
        out = {"kappa_initial": str(sec["kappa_initial"]),
               "kappa_confirmed": str(sec["kappa_confirmed"]),
               "state_unconfirmed": str(sec["state_unconfirmed"]),
               "state_confirmed": str(sec["state_confirmed"])}
    except (KeyError, TypeError) as exc:
        raise IntentLedgerError(
            f"假设参数件 [hypothesis] 段缺键（fail-closed）：{exc}") from exc
    return _validated_params(out)


def _live_params(params: dict | None) -> dict:
    """生命周期助手的参数入口：直传 dict 也过检（不绕法源校验）。"""
    return _validated_params(dict(params)) if params is not None else hyp_params()


def open_hypothesis(h: str, *, path: Path | None = None,
                    params: dict | None = None) -> str:
    """锚点立卡→开立假设（INT-23）：落 opened(h, κ₀, U)。

    幂等口径（判同合并 same＝并入既有假设）：h 已在账＝不另立假设、不写重复
    opened，返回 "merged"；新开返回 "opened"。κ₀ 与 U 词从参数件现读。
    """
    h = str(h)
    if not h:
        raise IntentLedgerError("假设 id 为空——开立无从落账")
    p = _live_params(params)
    state, _ = hypothesis_state(h, path)
    if state:
        return "merged"
    append_event(KIND_OF_ROLE["opened"],
                 {"h": h, "kappa": p["kappa_initial"],
                  "state": p["state_unconfirmed"]}, path=path)
    return "opened"


def confirm_hypothesis(h: str, *, path: Path | None = None,
                       params: dict | None = None) -> str:
    """人确认计划→改κ＋迁认准态（INT-24/25）：κ 升 kappa_confirmed（若变），
    再落 transitioned(h, κ_确认, C)。

    幂等保护：h 已在认准态＝不重落迁移（重复确认重放语义不漂）；若 κ 与确认值
    不一致仍补 kappa_changed（账读数如实）。h 不在账＝返回 "absent" 不造史（立卡
    漏开即红，由调用方如实记——封口面自然未认准拒）。返回落账型串（"+"连）。
    """
    h = str(h)
    p = _live_params(params)
    state, kappa = hypothesis_state(h, path)
    if not state:
        return "absent"
    wrote: list[str] = []
    if kappa != p["kappa_confirmed"]:
        append_event(KIND_OF_ROLE["kappa_changed"],
                     {"h": h, "kappa": p["kappa_confirmed"], "state": state},
                     path=path)
        wrote.append("kappa_changed")
    if state != p["state_confirmed"]:
        append_event(KIND_OF_ROLE["transitioned"],
                     {"h": h, "kappa": p["kappa_confirmed"],
                      "state": p["state_confirmed"]}, path=path)
        wrote.append("transitioned")
    return "+".join(wrote) if wrote else "none"


def backtrack_hypothesis(h: str, *, path: Path | None = None,
                         params: dict | None = None) -> str:
    """打回→迁回不确定态（INT-25，留痕不删史）：落 transitioned(h, κ₀, U)——
    承诺随打回落回低承诺（κ 回 kappa_initial，随行进迁移笔）。

    幂等：已在 U 不重落；不在账＝"absent" 不造史。返回 "transitioned"/"none"/
    "absent"。
    """
    h = str(h)
    p = _live_params(params)
    state, _ = hypothesis_state(h, path)
    if not state:
        return "absent"
    if state == p["state_unconfirmed"]:
        return "none"
    append_event(KIND_OF_ROLE["transitioned"],
                 {"h": h, "kappa": p["kappa_initial"],
                  "state": p["state_unconfirmed"]}, path=path)
    return "transitioned"


def _selftest() -> int:
    """最小自检：追加→重放→防篡改→生命周期三助手（红得起来）。"""
    import tempfile

    ok = True
    with tempfile.TemporaryDirectory() as td:
        # 生命周期夹具参数件（hermetic：不依赖仓内真件；真件读法由对表测试钉）
        pp = Path(td) / "hyp-params.toml"
        pp.write_text('[hypothesis]\nkappa_initial = "1/100"\nkappa_confirmed = "1"\n'
                      'state_unconfirmed = "U"\nstate_confirmed = "C"\n',
                      encoding="utf-8")
        prm = hyp_params(pp)
        if prm != {"kappa_initial": "1/100", "kappa_confirmed": "1",
                   "state_unconfirmed": "U", "state_confirmed": "C"}:
            print("  [FAIL] 参数件读法四键对不上")
            ok = False
        else:
            print("  [PASS] 参数件 [hypothesis] 四键现读（κ 两值＋状态词两枚）")
        try:
            hyp_params(Path(td) / "absent.toml")
            print("  [FAIL] 缺件未拒")
            ok = False
        except IntentLedgerError:
            print("  [PASS] 参数件缺件必拒（fail-closed）")
        sb = pathreg.Registry(td, registry_path=PATHS.registry_path)
        p = sb.path("core_law") / LEDGER_NAME
        trans = KIND_OF_ROLE.get("transitioned", "")
        append_event(trans, {"h": "t1:same", "kappa": "3/4", "state": "C"}, path=p)
        state, kappa = hypothesis_state("t1:same", path=p)
        print(f"  [{'PASS' if state == 'C' and kappa == '3/4' else 'FAIL'}] "
              f"追加后重放现态 (h, kappa, state)=({{'t1:same'}}, {kappa}, {state})")
        ok &= state == "C" and kappa == "3/4"
        # 负例①：型越闭集必拒
        try:
            append_event("intent.hypothesis.made_up", {"h": "x", "kappa": "1", "state": "C"},
                         path=p)
            print("  [FAIL] 型越闭集未拒")
            ok = False
        except IntentLedgerError:
            print("  [PASS] 型越闭集必拒（fail-closed）")
        # 负例②：事件体缺 (h, kappa, state) 必拒
        try:
            append_event(trans, {"h": "x"}, path=p)
            print("  [FAIL] 缺字段未拒")
            ok = False
        except IntentLedgerError:
            print("  [PASS] 事件体缺 (h, kappa, state) 必拒（INT-25 口径）")
        # 负例③：改一字→链断
        text = p.read_text(encoding="utf-8").replace("3/4", "4/5", 1)
        p.write_text(text, encoding="utf-8")
        try:
            load_events(p)
            print("  [FAIL] 篡改未检出")
            ok = False
        except IntentLedgerError:
            print("  [PASS] 改一字链断（append-only 哈希链）")
        # 生命周期三助手（独立账，免上面链断污染）
        lp = sb.path("core_law") / ("life" + ACCT_SUFFIX)
        r1 = open_hypothesis("ih:abc", path=lp, params=prm)
        s1, k1 = hypothesis_state("ih:abc", path=lp)
        r2 = open_hypothesis("ih:abc", path=lp, params=prm)      # 判同合并口径：不另立
        ok_life = (r1 == "opened" and (s1, k1) == ("U", "1/100") and r2 == "merged")
        c1 = confirm_hypothesis("ih:abc", path=lp, params=prm)
        s2, k2 = hypothesis_state("ih:abc", path=lp)
        c2 = confirm_hypothesis("ih:abc", path=lp, params=prm)   # 幂等：重复确认不重落
        ok_life &= (c1 == "kappa_changed+transitioned"
                    and (s2, k2) == ("C", "1") and c2 == "none")
        b1 = backtrack_hypothesis("ih:abc", path=lp, params=prm)
        s3, k3 = hypothesis_state("ih:abc", path=lp)
        b2 = backtrack_hypothesis("ih:abc", path=lp, params=prm)  # 幂等：已 U 不重落
        ok_life &= (b1 == "transitioned" and (s3, k3) == ("U", "1/100") and b2 == "none")
        absent = confirm_hypothesis("ih:ghost", path=lp, params=prm)
        ok_life &= absent == "absent"
        print(f"  [{'PASS' if ok_life else 'FAIL'}] 生命周期：开立 U/κ₀→合并不另立→"
              f"确认 κ↑＋C→重复确认幂等→打回 U/κ₀→重复打回幂等→不在账不造史")
        ok &= ok_life
        try:
            open_hypothesis("ih:x", path=lp,
                            params={"kappa_initial": "9", "kappa_confirmed": "1",
                                    "state_unconfirmed": "U", "state_confirmed": "C"})
            print("  [FAIL] κ 越域未拒")
            ok = False
        except IntentLedgerError:
            print("  [PASS] κ 越承诺域 [0,1] 必拒（INT-21）")
    print(f"  intent_events 自检：{'全绿' if ok else '有红'}")
    return 0 if ok else 1
