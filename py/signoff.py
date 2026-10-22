#!/usr/bin/env python3
"""核签（signoff）——按政策件给模型书变更集定档、备签、自动签与台账红线。

用法：
    python3 py/signoff.py check    # 政策自洽＋夹具负正测＋签核台账三红线
退出码：0＝全绿；1＝有红；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据全部住政策件 core/law/signoff-policy.toml（数据），代码只求值：
  - 分级判据（机械信号词表＋每档 all_absent／any_present，first-match）
    与处置（auto／packet／ruling）从政策件读入，代码不写死规则；
  - 政策件版本＝全文哈希（机器派生，不写字面量，照公理册规矩）；
  - 词表闭集双面绑：政策件声明的信号／变更种类与代码可产的集合必须恰等，
    对不上即拒载——改判据必须换政策，换政策必须再走裁定。

函数面：
  classify(before, after)     纯函数：两份快照 → 档位＋处置＋信号＋变更清单
  build_packet(...)           纯函数：签核包（变更清单、身份对比表、档位、政策指纹）
  sign_d0(before, after)      档位处置＝auto（现行 D0）且政策在场 → 向
                             core/law/signoffs.ndjson 追加 auto_signed 事件
  check()                     扫台账执行三红线

三红线（进 gates 第十一道门）：
  一、无政策引用（缺 id／缺版本）或政策版本对不上盘上政策件 → 红；
  二、非 auto 档（按政策件求值，现行＝D0 之外全档）出现 auto_signed，
      或事件内变更种类越出所签档政策容许的种类 → 红；
  三、packet_hash 重复（同包双签）／与事件体字段重算不符（事件被改）／
      prev 链（签前账本头）断 → 红。

事件无时间戳、无随机：同一变更集在相同政策与相同账本头下重放，字节确定。
限度（RUL signoff-d0 §四）：台账自查可证范围＝事件自洽性＋政策对表，
格式全对却凭空捏造的假 D0 在台账内不可证，兜底＝sign_d0 唯一合法写入口
＋账图对账门（identities.tsv 对回账本事件链）另有绊线。
"""
from __future__ import annotations

import hashlib
import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = Path(__file__).resolve().parent
LAW = ROOT / "core" / "law"
DEFAULT_POLICY = LAW / "signoff-policy.toml"
DEFAULT_LEDGER = LAW / "signoffs.ndjson"

TOOL = "signoff"
GENESIS = "0" * 16
EVENT_KEYS = frozenset(
    {"kind", "policy", "tier", "disposition", "basis", "changes", "prev", "packet_hash"})
BODY_KEYS = ("policy", "tier", "disposition", "basis", "changes")

# 代码可产的机械信号（闭集）——与政策件 [signals] 双面绑，恰等才肯载。
SIGNALS = frozenset({
    "facts_added", "facts_removed", "expressions_changed", "contexts_changed",
    "edges_changed", "identities_changed", "axioms_changed", "tiers_demoted",
})
# 代码可产的变更种类（闭集）——与政策件 [change_kinds] 双面绑。
CHANGE_KINDS = frozenset({
    "label", "gloss", "expression", "context", "edge", "identity",
    "axiom", "added", "removed", "demoted",
})
# 变更种类 → 机械信号（label／gloss 不触发任何信号：那是 D0 容许的残差）。
_KIND_TO_SIGNAL = {
    "expression": "expressions_changed", "context": "contexts_changed",
    "edge": "edges_changed", "identity": "identities_changed",
    "demoted": "tiers_demoted", "axiom": "axioms_changed",
}


def emit(status: str, detail, code: int) -> int:
    print(json.dumps({"tool": TOOL, "status": status, "detail": detail,
                      "forms_pending": []}, ensure_ascii=False))
    return code


def sha16(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]


def _canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


# ==========================================================================
# 一、政策件：读入、验证（词表双面绑）、指纹派生
# ==========================================================================
class PolicyError(Exception):
    """政策件不合立制口径：代码拒绝求值，改政策必须再走裁定。"""


def policy_version(text: str) -> str:
    """政策指纹＝全文哈希（机器派生；政策件不写字面量 version，照公理册规矩）。"""
    return "sp:" + sha16(text)


def _no_literal_version(obj, where: str = "policy") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "version":
                raise PolicyError(f"{where} 写了字面量 version（政策版本＝全文哈希，机器派生）")
            _no_literal_version(v, f"{where}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _no_literal_version(v, f"{where}[{i}]")


def _validate_policy(doc: dict) -> None:
    _no_literal_version(doc)
    head = doc.get("policy")
    if not isinstance(head, dict):
        raise PolicyError("缺 [policy] 头（id／ruling／on_unmatched／dispositions／event_kinds）")
    for f in ("id", "ruling", "on_unmatched", "dispositions", "event_kinds"):
        if f not in head:
            raise PolicyError(f"[policy] 缺 {f}")
    dispositions = head["dispositions"]
    if not (isinstance(dispositions, list) and dispositions):
        raise PolicyError("dispositions 须非空列表")
    if head["on_unmatched"] not in dispositions:
        raise PolicyError("on_unmatched 必须在 dispositions 闭集内")
    if not (isinstance(head["event_kinds"], list) and head["event_kinds"]):
        raise PolicyError("event_kinds 须非空列表")

    declared_signals = set(doc.get("signals", {}))
    if declared_signals != SIGNALS:
        raise PolicyError(f"信号词表与代码双面绑失败：政策 {sorted(declared_signals)}，"
                          f"代码 {sorted(SIGNALS)}——改判据必须换政策件并再走裁定")
    declared_kinds = set(doc.get("change_kinds", {}))
    if declared_kinds != CHANGE_KINDS:
        raise PolicyError(f"变更种类词表与代码双面绑失败：政策 {sorted(declared_kinds)}，"
                          f"代码 {sorted(CHANGE_KINDS)}")

    tiers = doc.get("tier")
    if not (isinstance(tiers, list) and tiers):
        raise PolicyError("缺 [[tier]] 分级（求值顺序＝文件罗列序）")
    seen: set[str] = set()
    for t in tiers:
        for f in ("id", "name", "disposition"):
            if f not in t:
                raise PolicyError(f"档位缺 {f}：{t.get('id', '?')}")
        if t["id"] in seen:
            raise PolicyError(f"档位重名：{t['id']}")
        seen.add(t["id"])
        if t["disposition"] not in dispositions:
            raise PolicyError(f"档位 {t['id']} 的处置 {t['disposition']!r} 不在闭集")
        aa, ap = t.get("all_absent", []), t.get("any_present", [])
        if not aa and not ap:
            raise PolicyError(f"档位 {t['id']} 须至少声明 all_absent 或 any_present 之一")
        for s in aa + ap:
            if s not in SIGNALS:
                raise PolicyError(f"档位 {t['id']} 引用未声明信号 {s!r}")
        if t["disposition"] == "auto" and "allowed_change_kinds" not in t:
            raise PolicyError(f"auto 档 {t['id']} 必须声明 allowed_change_kinds（红线二求值依据）")
        for k in t.get("allowed_change_kinds", []):
            if k not in CHANGE_KINDS:
                raise PolicyError(f"档位 {t['id']} 容许未声明变更种类 {k!r}")


def load_policy(path: Path = DEFAULT_POLICY) -> dict:
    """读政策件并验证；返回 doc（附 _version＝政策指纹）。政策不在场＝异常。"""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise PolicyError(f"政策件不在场：{path}") from e
    doc = tomllib.loads(text)
    _validate_policy(doc)
    doc["_version"] = policy_version(text)
    return doc


def auto_tiers(pol: dict) -> dict[str, dict]:
    """政策里处置＝auto 的档位（现行＝D0；由政策求值，不写死）。"""
    return {t["id"]: t for t in pol["tier"] if t["disposition"] == "auto"}


# ==========================================================================
# 二、快照：fact_id → （表达式、公理上下文、派生上游、身份、档、标签、人话）
#         ＋公理语句集；classify 只比对快照，不重算身份。
# ==========================================================================
def repo_snapshot() -> dict:
    """从盘上模型书＋公理册造一份快照（身份经 tide_poc 派生；只读不改盘）。"""
    sys.path.insert(0, str(PY))
    import tide_poc as tp  # 延迟导入：政策与台账路径不需要它

    tp.reset_state()
    tp.load_axioms()
    recs = tp.load_records()
    tp.load_and_register(recs)
    facts: dict[str, dict] = {}
    for rec in recs:
        fid = rec["fact_id"]
        reg = tp.REG[fid]
        facts[fid] = {
            "expression": rec["expression"],
            "axiom_context": sorted(rec.get("axiom_context", [])),
            "derived_from": sorted(rec.get("derived_from", [])),
            "identity": reg["identity"],
            "tier": reg["tier"],
            "label": rec.get("semantic_label", ""),
            "gloss": rec.get("gloss", ""),
        }
    axioms = {aid: a["statement"] for aid, a in tp.AXIOMS.items()}
    return {"facts": facts, "axioms": axioms}


# ==========================================================================
# 三、classify 纯函数：机械信号＋变更清单 → 按政策定档
# ==========================================================================
def compute_signals(before: dict, after: dict) -> tuple[dict, list[dict]]:
    """机械比对两份快照：信号（闭集）＋变更清单（fact_id 序，确定）。不重算身份。"""
    bf, af = before["facts"], after["facts"]
    signals = dict.fromkeys(sorted(SIGNALS), False)
    changes: list[dict] = []
    for fid in sorted(set(af) - set(bf)):
        changes.append({"fact_id": fid, "kinds": ["added"], "detail": {"added": [None, af[fid]["identity"]]}})
        signals["facts_added"] = True
    for fid in sorted(set(bf) - set(af)):
        changes.append({"fact_id": fid, "kinds": ["removed"], "detail": {"removed": [bf[fid]["identity"], None]}})
        signals["facts_removed"] = True
    for fid in sorted(set(bf) & set(af)):
        b, a = bf[fid], af[fid]
        pairs = (
            ("label", "label"), ("gloss", "gloss"), ("expression", "expression"),
            ("context", "axiom_context"), ("edge", "derived_from"), ("identity", "identity"),
        )
        kinds, detail = [], {}
        for kind, field in pairs:
            if b[field] != a[field]:
                kinds.append(kind)
                detail[kind] = [b[field], a[field]]
        if b["tier"] == "alpha_normalized" and a["tier"] != "alpha_normalized":
            kinds.append("demoted")
            detail["demoted"] = [b["tier"], a["tier"]]
        if kinds:
            changes.append({"fact_id": fid, "kinds": sorted(kinds), "detail": detail})
            for k in kinds:
                sig = _KIND_TO_SIGNAL.get(k)
                if sig is not None:
                    signals[sig] = True
    bax, aax = before["axioms"], after["axioms"]
    for aid in sorted(set(bax) | set(aax)):
        if bax.get(aid) != aax.get(aid):
            changes.append({"fact_id": aid, "kinds": ["axiom"],
                            "detail": {"axiom": [bax.get(aid), aax.get(aid)]}})
            signals["axioms_changed"] = True
    changes.sort(key=lambda c: (c["fact_id"], c["kinds"]))
    return signals, changes


def _tier_matches(tier: dict, signals: dict) -> bool:
    for s in tier.get("all_absent", []):
        if signals[s]:
            return False
    ap = tier.get("any_present", [])
    if ap and not any(signals[s] for s in ap):
        return False
    return True


def classify(before: dict, after: dict, policy: dict | None = None) -> dict:
    """纯函数：吃两份模型书快照，按政策件吐档位与变更清单。

    求值顺序＝政策件罗列序（first-match 命中即停）；未命中任何档 →
    tier＝UNMATCHED、处置＝政策 on_unmatched（fail-closed，现行 ruling）。
    """
    pol = policy if policy is not None else load_policy()
    signals, changes = compute_signals(before, after)
    for tier in pol["tier"]:
        if _tier_matches(tier, signals):
            return {"tier": tier["id"], "tier_name": tier["name"],
                    "disposition": tier["disposition"], "matched": True,
                    "signals": signals, "changes": changes}
    return {"tier": "UNMATCHED", "tier_name": "信号组合未命中任何档",
            "disposition": pol["policy"]["on_unmatched"], "matched": False,
            "signals": signals, "changes": changes}


# ==========================================================================
# 四、签核包与事件：packet_hash 绑事件体（可重算），prev＝签前账本头
# ==========================================================================
def _packet_hash(body: dict) -> str:
    return "ph:" + sha16(_canon(body))


def _hashed_body(policy_meta: dict, tier: str, disposition: str,
                 basis: dict, changes: list[dict]) -> dict:
    return {"policy": policy_meta, "tier": tier, "disposition": disposition,
            "basis": basis, "changes": changes}


def build_packet(before: dict, after: dict, cls: dict | None = None,
                 policy: dict | None = None) -> dict:
    """纯函数：签核包——变更清单、身份对比表、档位、政策指纹（packet_hash）。

    packet_hash 只绑进事件体的五件（policy／tier／disposition／basis／changes）；
    身份对比表经 basis.identities_digest 摘要进哈希，明细留包内供人审。
    """
    pol = policy if policy is not None else load_policy()
    c = cls if cls is not None else classify(before, after, pol)
    bf, af = before["facts"], after["facts"]
    survive = sorted(set(bf) & set(af))
    id_table = [[fid, bf[fid]["identity"], af[fid]["identity"]] for fid in survive]
    basis = {
        "facts": len(af),
        "identities_stable": sum(1 for fid in survive
                                 if bf[fid]["identity"] == af[fid]["identity"]),
        "identities_digest": "idx:" + sha16(_canon(id_table)),
    }
    policy_meta = {"id": pol["policy"]["id"], "version": pol["_version"]}
    packet = {
        "policy": policy_meta,
        "tier": c["tier"],
        "tier_name": c["tier_name"],
        "disposition": c["disposition"],
        "basis": basis,
        "changes": [{"fact_id": ch["fact_id"], "kinds": ch["kinds"]} for ch in c["changes"]],
        "change_detail": [{"fact_id": ch["fact_id"], "kinds": ch["kinds"],
                           "detail": ch["detail"]} for ch in c["changes"]],
        "identity_table": id_table,   # 身份对比表：fact_id、before、after
        "signals": {k: v for k, v in c["signals"].items() if v},
    }
    packet["packet_hash"] = _packet_hash(
        _hashed_body(policy_meta, c["tier"], c["disposition"], basis, packet["changes"]))
    return packet


def _build_event(policy_meta: dict, tier: str, disposition: str, basis: dict,
                 changes: list[dict], prev: str) -> dict:
    """事件唯一构造口（sign_d0 与自检共用；无时间戳、无随机）。"""
    ev = {"kind": "auto_signed", "policy": policy_meta, "tier": tier,
          "disposition": disposition, "basis": basis, "changes": changes, "prev": prev}
    ev["packet_hash"] = _packet_hash(
        _hashed_body(policy_meta, tier, disposition, basis, changes))
    return ev


def load_events(path: Path) -> tuple[list[dict], list[str]]:
    """读台账；缺文件＝空账（尚无签核）；坏行如报告（fail-closed）。"""
    if not path.exists():
        return [], []
    events, bad = [], []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            bad.append(f"#{i} 行不是合法 JSON")
    return events, bad


def sign_d0(before: dict, after: dict, policy: dict | None = None,
            ledger_path: Path = DEFAULT_LEDGER) -> dict:
    """档位处置＝auto（现行 D0）且政策在场 → 向签核台账追加 auto_signed。

    非法情形一律拒签、零落账（台账 append-only，不开覆写）：
    政策不在场／政策不合立制口径／档位未命中／处置非 auto。
    """
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return {"decision": "REFUSED", "reason": f"政策不在场或不合口径：{e}",
                "tier": None, "disposition": None}
    c = classify(before, after, pol)
    if not c["matched"]:
        return {"decision": "REFUSED", "reason": "信号组合未命中任何档（政策 on_unmatched 从重）",
                "tier": c["tier"], "disposition": c["disposition"]}
    if c["disposition"] != "auto":
        return {"decision": "REFUSED",
                "reason": f"档位 {c['tier']} 处置 {c['disposition']}（政策：非机器自动签）",
                "tier": c["tier"], "disposition": c["disposition"]}
    packet = build_packet(before, after, c, pol)
    events, _bad = load_events(ledger_path)
    prev = events[-1]["packet_hash"] if events else GENESIS
    ev = _build_event(packet["policy"], packet["tier"], packet["disposition"],
                      packet["basis"], packet["changes"], prev)
    with open(ledger_path, "a", encoding="utf-8") as f:
        f.write(_canon(ev) + "\n")
    return {"decision": "SIGNED", "event": ev, "packet": packet}


# ==========================================================================
# 五、check：扫台账执行三红线（判据从政策件读入，代码只求值）
# ==========================================================================
def check(ledger_path: Path = DEFAULT_LEDGER,
          policy: dict | None = None) -> tuple[list[str], dict]:
    """返回（问题列表，统计）。空列表＝三红线零红。

    红线一：无政策引用或政策版本对不上盘上政策件；
    红线二：非 auto 档出现 auto_signed 或变更种类越档；
    红线三：packet_hash 重复／与重算不符／prev 链断。
    """
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return [f"政策件不可载：{e}"], {"events": 0}
    autos = auto_tiers(pol)
    events, problems = load_events(ledger_path)
    seen: dict[str, int] = {}
    prev = GENESIS
    n_auto = 0
    for i, ev in enumerate(events):
        tag = f"#{i}"
        kind = ev.get("kind")
        if kind not in pol["policy"]["event_kinds"]:
            problems.append(f"{tag} 事件种类 {kind!r} 不在政策 event_kinds 闭集")
        # —— 红线一：政策引用对上盘上政策件 ——
        pref = ev.get("policy")
        if not (isinstance(pref, dict) and pref.get("id") and pref.get("version")):
            problems.append(f"{tag} auto_signed 无政策引用（缺 id 或版本）")
        else:
            if pref["id"] != pol["policy"]["id"]:
                problems.append(f"{tag} 政策 id 对不上（签 {pref['id']}，盘 {pol['policy']['id']}）")
            if pref["version"] != pol["_version"]:
                problems.append(f"{tag} 政策版本对不上盘上政策件"
                                f"（签 {pref['version']}，盘 {pol['_version']}）")
        # —— 红线二：auto_signed 只许 auto 档、变更种类不许越档 ——
        if kind == "auto_signed":
            n_auto += 1
            tier = ev.get("tier")
            t = autos.get(tier)
            if t is None:
                problems.append(f"{tag} 档位 {tier!r} 非 auto 档却出现 auto_signed"
                                f"（政策 auto 档＝{sorted(autos)}）")
            else:
                allowed = set(t.get("allowed_change_kinds", []))
                for ch in ev.get("changes", []) if isinstance(ev.get("changes"), list) else []:
                    bad = set(ch.get("kinds", [])) - allowed
                    if bad:
                        problems.append(f"{tag} 变更种类越档：{ch.get('fact_id')} "
                                        f"{sorted(bad)} 不在 {tier} 容许 {sorted(allowed)}")
            if ev.get("disposition") != "auto":
                problems.append(f"{tag} disposition 非 auto 却 auto_signed")
            b = ev.get("basis")
            if not (isinstance(b, dict) and isinstance(b.get("facts"), int)
                    and isinstance(b.get("identities_stable"), int)
                    and isinstance(b.get("identities_digest"), str)):
                problems.append(f"{tag} 事件体不合 schema（basis 缺 facts／identities_stable／identities_digest）")
            chs = ev.get("changes")
            if not (isinstance(chs, list)
                    and all(isinstance(c, dict) and c.get("fact_id")
                            and isinstance(c.get("kinds"), list) for c in chs)):
                problems.append(f"{tag} 事件体不合 schema（changes 缺 fact_id／kinds）")
        # —— 红线三：packet_hash 查重、重算、prev 链 ——
        ph = ev.get("packet_hash")
        if ph in seen:
            problems.append(f"{tag} packet_hash 重复（与 #{seen[ph]} 同包双签）")
        else:
            seen[ph] = i
        body = _hashed_body(ev.get("policy"), ev.get("tier"), ev.get("disposition"),
                            ev.get("basis"), ev.get("changes"))
        if ph != _packet_hash(body):
            problems.append(f"{tag} packet_hash 与重算不符（事件体被改或哈希伪造）")
        if ev.get("prev") != prev:
            problems.append(f"{tag} prev 链断（对不上前一事件 packet_hash／签前账本头）")
        prev = ph
    stats = {"events": len(events), "auto_signed": n_auto,
             "auto_tiers": sorted(autos), "policy_version": pol["_version"]}
    return problems, stats


# ==========================================================================
# 六、自检夹具（负正都要；一律临时夹具，不真改盘上模型书与生产台账）
# ==========================================================================
def _dir_digest(*dirs: Path) -> str:
    h = hashlib.sha256()
    for d in dirs:
        for p in sorted(d.rglob("*.toml")):
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _fixtures(pol: dict) -> list[tuple[str, bool, str]]:
    import copy
    import tempfile

    out: list[tuple[str, bool, str]] = []

    def rec(name: str, ok, detail: str = "") -> None:
        out.append((name, bool(ok), str(detail)))

    prod_ledger_before = (DEFAULT_LEDGER.exists(),
                          DEFAULT_LEDGER.read_bytes() if DEFAULT_LEDGER.exists() else b"")
    model_before = _dir_digest(ROOT / "core" / "mathematical-model",
                               ROOT / "core" / "law" / "axioms")

    autos = auto_tiers(pol)
    rec("现行政策 auto 档恰为 D0（判据来自政策件）", set(autos) == {"D0"}, str(sorted(autos)))

    before = repo_snapshot()
    n = len(before["facts"])
    rec("快照齐整（85 条口径按盘上实数）", n > 0, f"facts={n}")

    # —— D0 正例：纯 gloss 改动（内存夹具，盘上不动）——
    after = copy.deepcopy(before)
    after["facts"]["GRA-02"]["gloss"] = "谁产出过什么，以账本为准。"
    cls = classify(before, after, pol)
    rec("D0 正例·纯 gloss 改动判 D0（处置 auto）",
        cls["tier"] == "D0" and cls["disposition"] == "auto" and cls["matched"],
        f"tier={cls['tier']} disposition={cls['disposition']}")
    rec("D0 正例·信号全静（fact_id 集、身份、公理语句集全不变）",
        not any(cls["signals"].values()),
        str({k: v for k, v in cls["signals"].items() if v}))
    ch = cls["changes"]
    rec("D0 正例·变更清单恰一条 gloss",
        len(ch) == 1 and ch[0]["fact_id"] == "GRA-02" and ch[0]["kinds"] == ["gloss"],
        _canon(ch))
    after_lb = copy.deepcopy(before)
    after_lb["facts"]["GRA-02"]["label"] = "血缘出自账本（改标签）"
    cls_lb = classify(before, after_lb, pol)
    rec("D0 正例·纯标签改动也判 D0",
        cls_lb["tier"] == "D0" and cls_lb["changes"][0]["kinds"] == ["label"],
        cls_lb["tier"])

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        led, led2 = td / "signoffs.ndjson", td / "signoffs2.ndjson"
        r = sign_d0(before, after, pol, led)
        rec("D0 正例·auto_signed 落账（append-only 一行）",
            r["decision"] == "SIGNED" and led.exists()
            and len(led.read_text(encoding="utf-8").splitlines()) == 1,
            r.get("reason", ""))
        ev = r["event"]
        rec("事件无时间戳无随机（字段闭集＋身份不变数＝公式数）",
            set(ev) == EVENT_KEYS
            and ev["basis"]["facts"] == n and ev["basis"]["identities_stable"] == n,
            _canon(sorted(ev)))
        problems, _stats = check(led, pol)
        rec("D0 正例·三红线零", not problems, "；".join(problems[:3]))
        sign_d0(before, after, pol, led2)
        rec("同夹具两签字节同（确定性可重放）",
            led.read_bytes() == led2.read_bytes())
        sign_d0(before, after, pol, led)  # 同包双签 → 红线三
        p2, _ = check(led, pol)
        rec("红线三可杀·同包双签即红", any("重复" in x for x in p2), "；".join(p2[:3]))
        lines = led.read_text(encoding="utf-8").splitlines()
        ev_t = json.loads(lines[0])
        ev_t["basis"]["facts"] = n - 1                      # 篡改事件体一字
        tam = td / "tampered.ndjson"
        tam.write_text(_canon(ev_t) + "\n" + "\n".join(lines[1:]) + "\n", encoding="utf-8")
        p3, _ = check(tam, pol)
        rec("红线三可杀·篡改事件体重算不符", any("重算不符" in x for x in p3),
            "；".join(p3[:3]))
        ev_chain = _build_event(ev["policy"], "D0", "auto", ev["basis"],
                                ev["changes"], prev="deadbeef" * 2)
        chain = td / "chain.ndjson"
        chain.write_text(_canon(ev_chain) + "\n", encoding="utf-8")
        p4, _ = check(chain, pol)
        rec("红线三可杀·prev 链断（签前账本头对不上）", any("prev 链断" in x for x in p4),
            "；".join(p4[:3]))

    # —— D2 负例：改一条旧公式表达式 ——
    after2 = copy.deepcopy(before)
    after2["facts"]["THM-02"]["expression"] = "a ≠ b"
    after2["facts"]["THM-02"]["identity"] = "si:" + "f" * 16
    cls2 = classify(before, after2, pol)
    rec("D2 负例·改旧公式表达式判 ≥D2（处置 ruling）",
        cls2["tier"] in {"D2", "D3", "D4", "D5"} and cls2["disposition"] == "ruling",
        f"tier={cls2['tier']} disposition={cls2['disposition']}")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        led = td / "signoffs.ndjson"
        r2 = sign_d0(before, after2, pol, led)
        rec("D2 负例·不许 auto_signed（拒签且零落账）",
            r2["decision"] == "REFUSED" and not led.exists(), r2.get("reason", ""))
        pm = {"id": pol["policy"]["id"], "version": pol["_version"]}
        basis2 = {"facts": n, "identities_stable": n - 1,
                  "identities_digest": "idx:" + "0" * 16}
        # 假签一：如实带 D2 档 → 红线二（非 auto 档出现 auto_signed）
        forged = _build_event(pm, cls2["tier"], cls2["disposition"], basis2,
                              [{"fact_id": "THM-02", "kinds": ["expression"]}], GENESIS)
        f1 = td / "forged1.ndjson"
        f1.write_text(_canon(forged) + "\n", encoding="utf-8")
        pf1, _ = check(f1, pol)
        rec("红线二可杀·D2 强写 auto_signed 即红", any("非 auto 档" in x for x in pf1),
            "；".join(pf1[:3]))
        # 假签二：谎报 D0 但变更种类越档 → 红线二（判据住政策 allowed_change_kinds）
        forged2 = _build_event(pm, "D0", "auto", basis2,
                               [{"fact_id": "THM-02", "kinds": ["expression"]}], GENESIS)
        f2 = td / "forged2.ndjson"
        f2.write_text(_canon(forged2) + "\n", encoding="utf-8")
        pf2, _ = check(f2, pol)
        rec("红线二可杀·谎报 D0 而变更种类越档即红", any("越档" in x for x in pf2),
            "；".join(pf2[:3]))
        # 假签三：无政策引用 → 红线一
        forged3 = _build_event({"id": pm["id"]}, "D0", "auto", basis2, [], GENESIS)
        f3 = td / "forged3.ndjson"
        f3.write_text(_canon(forged3) + "\n", encoding="utf-8")
        pf3, _ = check(f3, pol)
        rec("红线一可杀·无政策引用即红", any("无政策引用" in x for x in pf3),
            "；".join(pf3[:3]))

    # —— 政策被篡改（改政策件一字）——
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        tam_pol_path = td / "signoff-policy.toml"
        tam_pol_path.write_text(
            DEFAULT_POLICY.read_text(encoding="utf-8") + "# 篡改一字\n", encoding="utf-8")
        tam_pol = load_policy(tam_pol_path)
        led = td / "s.ndjson"
        sign_d0(before, after, pol, led)      # 用真政策签
        pt, _ = check(led, tam_pol)           # 用被篡改的政策对表
        rec("红线一可杀·政策改一字签的版本对不上", any("版本对不上" in x for x in pt),
            f"真 {pol['_version']} / 伪 {tam_pol['_version']}")
        pr, _ = check(led, pol)
        rec("同一账本对回真政策仍绿", not pr, "；".join(pr[:3]))

    prod_ledger_after = (DEFAULT_LEDGER.exists(),
                         DEFAULT_LEDGER.read_bytes() if DEFAULT_LEDGER.exists() else b"")
    rec("夹具不碰生产台账与盘上模型书（测完如初）",
        prod_ledger_before == prod_ledger_after
        and model_before == _dir_digest(ROOT / "core" / "mathematical-model",
                                        ROOT / "core" / "law" / "axioms"))
    return out


# ==========================================================================
# 七、CLI：check＝政策自洽＋生产台账红线＋夹具负正测
# ==========================================================================
def cmd_check() -> int:
    results: list[tuple[str, bool, str]] = []
    try:
        pol = load_policy()
        results.append(("政策件在场且自洽（词表双面绑，无字面量 version）",
                        True, f"id={pol['policy']['id']} version={pol['_version']}"))
    except PolicyError as e:
        results.append(("政策件在场且自洽（词表双面绑，无字面量 version）", False, str(e)))
        pol = None

    if pol is not None:
        problems, stats = check()
    else:
        problems, stats = ["政策件不可载"], {"events": 0}
    results.append((f"签核台账三红线（{DEFAULT_LEDGER.relative_to(ROOT)}，"
                    f"{stats.get('events', 0)} 事件）",
                    not problems, "；".join(problems[:3])))

    if pol is not None:
        results += _fixtures(pol)

    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        mark = "PASS" if ok else "FAIL"
        line = f"  [{mark}] {name}"
        if detail and not ok:
            line += f"   ← {detail}"
        print(line)
    print(f"\n  {passed}/{len(results)} 项通过")
    detail = {"fixtures": {"pass": passed, "total": len(results)},
              "ledger": stats}
    if pol is not None:
        detail["policy"] = {"id": pol["policy"]["id"], "version": pol["_version"],
                            "auto_tiers": sorted(auto_tiers(pol))}
    print(json.dumps({"tool": TOOL, "status": "ok" if passed == len(results) else "reject",
                      "detail": detail, "forms_pending": []}, ensure_ascii=False))
    return 0 if passed == len(results) else 1


def main(argv: list[str]) -> int:
    try:
        if argv != ["check"]:
            return emit("usage", "signoff.py check", 2)
        return cmd_check()
    except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
