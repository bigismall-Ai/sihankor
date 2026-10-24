#!/usr/bin/env python3
"""核签（signoff）——按政策件给模型书变更集定档、备签、自动签与台账红线。

用法：
    python3 py/signoff.py check    # 政策自洽＋夹具负正测＋签核台账与包仓五红线
    python3 py/signoff.py sign <packet_hash> --by <签名人> --reason <理由>
                                  # D1 收签流：人签一个 packet 档签核包（RUL preflight-screws §三）
    python3 py/signoff.py reject <packet_hash> --by <签名人> --reason <理由>
                                  # 驳包：同样落台账（一包一决）
退出码：0＝全绿/已落账；1＝有红/拒签；2＝用法错或工具异常。
stdout 末行输出单行 JSON（tool/status/detail/forms_pending）。

判据全部住政策件 core/law/signoff-policy.toml（数据），代码只求值：
  - 分级判据（机械信号词表＋每档 all_absent／any_present，first-match）
    与处置（auto／packet／ruling）从政策件读入，代码不写死规则；
  - 签核包五件套字段闭集（RUL signoff-packet）：变更清单／波及闭包／查重比对／
    人话 lint／RT 四检——[packet] 段（sections／fields／digest_keys／store）与代码
    双面绑，恰等才肯载；intake --write 落盘成功自动产包进包仓；
  - 政策件版本＝全文哈希（机器派生，不写字面量，照公理册规矩）；
  - 词表闭集双面绑：政策件声明的信号／变更种类与代码可产的集合必须恰等，
    对不上即拒载——改判据必须换政策，换政策必须再走裁定。

函数面：
  classify(before, after)     纯函数：两份快照 → 档位＋处置＋信号＋变更清单
  build_packet(...)           纯函数：签核包五件套——变更清单、波及闭包（tide_poc.affect
                             正向消费者闭包）、查重比对（canon／canon_free 双规范形）、
                             人话 lint 逐条（gloss_lint 三前哨）、RT 四检（rt_check 四检面）；
                             五摘要进 basis，packet_hash 绑事件体五件、content_hash 绑全包
  write_packet_file(packet)   落包仓（intake --write 自动调）
  check_packet_file(doc)      红线三·包面四查：字段闭集／五摘要重算／双哈希重算
  sign_d0(before, after)      档位处置＝auto（现行 D0）且政策在场 → 向
                             core/law/signoffs.ndjson 追加 auto_signed 事件
  check()                     扫台账与包仓执行三红线

三红线（进 gates 核签门）扩为五（RUL preflight-screws §三）：
  一、无政策引用（缺 id／缺版本）或政策版本对不上盘上政策件 → 红；
  二、非 auto 档（按政策件求值，现行＝D0 之外全档）出现 auto_signed，
      或事件内变更种类越出所签档政策容许的种类 → 红；
  三、packet_hash 重复（同包双签）／（auto_signed）与事件体字段重算不符（事件被改）／
      prev 链（签前账本头）断 → 红；包仓逐包四查——篡改包内任一字段
      （五件任一件、身份对比表、basis、字段闭集）重算必不符 → 红；
  四、packet 档（现行 D1）包无签/驳事件且非本批新建（git HEAD 已收录）→ 红；
  五、签/驳事件引用的 packet_hash 不在包仓（指空）或事件体不合人签 schema → 红。

sign <packet_hash>（RUL preflight-screws §三）：D1 档包产出后的「人签」动作——
  落 human_signed 事件（带 policy 引用与 prev 链，无时间戳无随机）；reject 同理落
  signoff_rejected（理由必填）；一包一决。与 transcriber --sign 的材料侧事件
  同构不同账（材料侧 logged 记断言转正、签核侧 human_signed 记包裁决，两侧各记各的）。

事件与包均无时间戳、无随机：同一变更集在相同政策与相同账本头下重放，字节确定。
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
# 人签/驳事件（D1 收签流，RUL preflight-screws §三）：字段闭集——无时间戳无随机。
HUMAN_EVENT_KEYS = frozenset(
    {"kind", "policy", "packet_hash", "signer", "reason", "prev"})
HUMAN_KINDS = frozenset({"human_signed", "signoff_rejected"})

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

# 签核包五件套章节（闭集，有序呈现）——与政策件 [packet].sections 双面绑。
PACKET_SECTIONS = ("changes", "blast_closure", "dedup_scan", "gloss_lint", "rt_four_check")
# 包文件字段（闭集）——与政策件 [packet].fields 双面绑；含五件章节与双哈希。
PACKET_FIELDS = frozenset({
    "policy", "tier", "tier_name", "disposition", "basis",
    "changes", "change_detail", "identity_table", "signals",
    "blast_closure", "dedup_scan", "gloss_lint", "rt_four_check",
    "packet_hash", "content_hash",
})
# basis 摘要键（闭集）：五件逐项绑进 packet_hash——篡改包内任一字段必红其一。
BASIS_DIGEST_KEYS = frozenset({
    "identities_digest", "closure_digest", "dedup_digest", "lint_digest", "rt_digest",
})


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

    # —— 签核包五件套段（RUL signoff-packet）：字段闭集双面绑 ——
    pkt = doc.get("packet")
    if not isinstance(pkt, dict):
        raise PolicyError("缺 [packet] 段（签核包五件套字段闭集，RUL signoff-packet）")
    for f in ("ruling", "sections", "fields", "digest_keys", "store"):
        if f not in pkt:
            raise PolicyError(f"[packet] 缺 {f}")
    if sorted(pkt["sections"]) != sorted(PACKET_SECTIONS):
        raise PolicyError(f"五件套章节与代码双面绑失败：政策 {sorted(pkt['sections'])}，"
                          f"代码 {sorted(PACKET_SECTIONS)}——改章节必须换政策件并再走裁定")
    if set(pkt["fields"]) != PACKET_FIELDS:
        raise PolicyError(f"包字段闭集与代码双面绑失败：政策 {sorted(set(pkt['fields']))}，"
                          f"代码 {sorted(PACKET_FIELDS)}")
    if set(pkt["digest_keys"]) != BASIS_DIGEST_KEYS:
        raise PolicyError(f"basis 摘要键与代码双面绑失败：政策 {sorted(set(pkt['digest_keys']))}，"
                          f"代码 {sorted(BASIS_DIGEST_KEYS)}")
    store = pkt["store"]
    if not (isinstance(store, str) and store and not store.startswith("/")
            and ".." not in store):
        raise PolicyError(f"[packet] store 须为仓内相对路径，收到 {store!r}")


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


def packet_tiers(pol: dict) -> dict[str, dict]:
    """政策里处置＝packet 的档位（现行＝D1；人签收签流只对这类档，由政策求值）。"""
    return {t["id"]: t for t in pol["tier"] if t["disposition"] == "packet"}


# ==========================================================================
# 二、快照：fact_id → （表达式、公理上下文、派生上游、身份、档、标签、人话）
#         ＋公理语句集；classify 只比对快照，不重算身份。
# ==========================================================================
def repo_snapshot() -> dict:
    """从盘上模型书＋公理册＋材料册＋词册造一份快照（身份经 tide_poc 派生；只读不改盘）。"""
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
    claims: list[dict] = []
    claims_path = ROOT / "core" / "mathematical-model" / "_material" / "claims.toml"
    if claims_path.is_file():
        claims = tomllib.loads(claims_path.read_text(encoding="utf-8")).get("claim", [])
    term_names: set[str] = set()
    terms_path = ROOT / "core" / "law" / "terms.toml"
    if terms_path.is_file():
        for t in tomllib.loads(terms_path.read_text(encoding="utf-8")).get("term", []):
            term_names.add(t["cn"])
            term_names.update(t.get("aliases", []))
    return {"facts": facts, "axioms": axioms, "claims": claims, "terms": term_names}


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
# 四、签核包五件套与事件：五摘要绑进 packet_hash；prev＝签前账本头
# ==========================================================================
def _packet_hash(body: dict) -> str:
    return "ph:" + sha16(_canon(body))


def _hashed_body(policy_meta: dict, tier: str, disposition: str,
                 basis: dict, changes: list[dict]) -> dict:
    return {"policy": policy_meta, "tier": tier, "disposition": disposition,
            "basis": basis, "changes": changes}


def _content_hash(packet: dict) -> str:
    """全包指纹：绑包内除 content_hash 外的一切字段——篡改任一字段必红。"""
    body = {k: v for k, v in packet.items() if k != "content_hash"}
    return "pp:" + sha16(_canon(body))


def _blast_closure(before: dict, after: dict, changes: list[dict]) -> list[str]:
    """五件之二·波及闭包：这批改动会震到哪些下游（正向消费者闭包）。

    根集＝本批动了「血」的条目（表达式／上下文／派生边／身份／公理／增删／退档）；
    纯 gloss／label 改动震不到任何下游（不入身份），闭包如实为空。
    边集从两份快照的声明面拼出，经 tide_poc.affect 求传递闭包（借 EDGES 口喂入，
    求完还原，不污染全局态）。
    """
    sys.path.insert(0, str(PY))
    import tide_poc as tp

    root_kinds = {"expression", "context", "edge", "identity", "axiom",
                  "added", "removed", "demoted"}
    roots = {ch["fact_id"] for ch in changes if set(ch["kinds"]) & root_kinds}
    if not roots:
        return []
    edges: list[tuple[str, str]] = []
    for state in (after["facts"], before["facts"]):
        for fid, f in state.items():
            for a in f["axiom_context"]:
                edges.append((fid, a))
            for u in f["derived_from"]:
                edges.append((fid, u))
    saved = list(tp.EDGES)
    tp.EDGES[:] = edges
    try:
        out: set[str] = set()
        for r in sorted(roots):
            out |= tp.affect({r})
    finally:
        tp.EDGES[:] = saved
    return sorted(out)


def _dedup_scan(before: dict, after: dict, changes: list[dict]) -> list[dict]:
    """五件之三·查重比对：双规范形（canon／canon_free）对在册面报疑似与判重。

    判重口径同 RUL dedup-and-replace 的两道闸：身份同＝判重；canon 不同而
    canon_free 同＝自由变量换名等价（疑似，退人）。纯求值，不写账。
    """
    sys.path.insert(0, str(PY))
    import tide_poc as tp

    def _forms(expr: str):
        tier, canon = tp.canonical(expr)
        cf = None
        if tier == "alpha_normalized":
            t2, cf = tp.canon_free(expr)
            cf = cf if t2 == "alpha_normalized" else None
        return canon, cf

    base: dict[str, tuple[str, str | None, str | None]] = {}
    for fid, f in before["facts"].items():
        canon, cf = _forms(f["expression"])
        base[fid] = (f["identity"], canon, cf)
    rows: list[dict] = []
    for ch in changes:
        if not set(ch["kinds"]) & {"added", "expression", "context", "edge"}:
            continue
        cur = after["facts"].get(ch["fact_id"])
        if cur is None:  # removed：无从比
            continue
        canon, cf = _forms(cur["expression"])
        ident_twin = sorted(o for o, (i, _c, _f) in base.items()
                            if o != ch["fact_id"] and i == cur["identity"])
        rename_twin = sorted(o for o, (_i, c2, f2) in base.items()
                             if o != ch["fact_id"] and cf is not None and f2 is not None
                             and f2 == cf and c2 != canon)
        verdict = (f"判重：与 {'、'.join(ident_twin)} 同身份" if ident_twin
                   else f"疑似：与 {'、'.join(rename_twin)} 自由变量换名等价" if rename_twin
                   else "无撞")
        rows.append({"fact_id": ch["fact_id"], "tier": tp.canonical(cur["expression"])[0],
                     "canon": canon, "canon_free": cf, "identity": cur["identity"],
                     "identity_twin": ident_twin, "rename_twin": rename_twin,
                     "verdict": verdict})
    return rows


def _gloss_lint_rows(after: dict, changes: list[dict]) -> list[dict]:
    """五件之四·人话 lint 逐条：对新增／改人话的条目跑 gloss_lint 三前哨。"""
    sys.path.insert(0, str(PY))
    import tide_poc as tp

    rows: list[dict] = []
    for ch in changes:
        if not set(ch["kinds"]) & {"added", "gloss"}:
            continue
        f = after["facts"].get(ch["fact_id"])
        if f is None:
            continue
        ok, why = tp.gloss_lint(f["gloss"])
        rows.append({"fact_id": ch["fact_id"], "gloss": f["gloss"],
                     "ok": ok, "why": why})
    return rows


def _synthesize_index(after: dict) -> str:
    """为 RT 四检合成索引面：照 tide_poc.render_index 的行式逐条拼（只拼行，不写盘）。"""
    claims_map: dict[str, list[str]] = {}
    for c in after["claims"]:
        for fid in c.get("derived_to", []):
            claims_map.setdefault(fid, []).append(c["id"])
    lines = []
    for fid in sorted(after["facts"]):
        f = after["facts"][fid]
        refs = sorted(claims_map.get(fid, []))
        back = "←" + ",".join(refs) if refs else "←∅"
        lines.append(f"- {fid}｜{f['label']}｜{f['tier']}｜`{f['expression']}`｜"
                     f"人话：{f['gloss']}｜公理：{'、'.join(f['axiom_context'])}｜回指：{back}")
    return "\n".join(lines) + "\n"


def _rt_four_check(after: dict) -> dict:
    """五件之五·RT 四检：调 rt_check 四检面（RT-02/03/04/05），对入库后状态出快照。"""
    sys.path.insert(0, str(PY))
    import rt_check

    problems, stats = rt_check.rt_check(_synthesize_index(after), after["claims"],
                                        frozenset(after["terms"]),
                                        frozenset(after["facts"]))
    by_check: dict[str, list[str]] = {}
    for p in problems:
        by_check.setdefault(p.split("｜")[0], []).append(p)
    return {"problems": problems, "by_check": by_check, "stats": stats}


def build_packet(before: dict, after: dict, cls: dict | None = None,
                 policy: dict | None = None) -> dict:
    """纯函数：签核包五件套——变更清单／波及闭包／查重比对／人话 lint／RT 四检。

    packet_hash 绑事件体五件（policy／tier／disposition／basis／changes），basis 的
    五条摘要把五件套全部内容压进去；content_hash 再把整包字节绑死——篡改包内
    任一字段，重算必不符（红线三）。
    """
    pol = policy if policy is not None else load_policy()
    c = cls if cls is not None else classify(before, after, pol)
    bf, af = before["facts"], after["facts"]
    survive = sorted(set(bf) & set(af))
    id_table = [[fid, bf[fid]["identity"], af[fid]["identity"]] for fid in survive]
    blast = _blast_closure(before, after, c["changes"])
    dedup = _dedup_scan(before, after, c["changes"])
    lint = _gloss_lint_rows(after, c["changes"])
    rt = _rt_four_check(after)
    basis = {
        "facts": len(af),
        "identities_stable": sum(1 for fid in survive
                                 if bf[fid]["identity"] == af[fid]["identity"]),
        "identities_digest": "idx:" + sha16(_canon(id_table)),
        "closure_digest": "cl:" + sha16(_canon(blast)),
        "dedup_digest": "dd:" + sha16(_canon(dedup)),
        "lint_digest": "gl:" + sha16(_canon(lint)),
        "rt_digest": "rt:" + sha16(_canon(rt)),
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
        "blast_closure": blast,       # 五件之二：波及闭包（下游点名）
        "dedup_scan": dedup,          # 五件之三：查重比对（判重／疑似／无撞）
        "gloss_lint": lint,           # 五件之四：人话 lint 逐条
        "rt_four_check": rt,          # 五件之五：RT 四检快照
    }
    packet["packet_hash"] = _packet_hash(
        _hashed_body(policy_meta, c["tier"], c["disposition"], basis, packet["changes"]))
    packet["content_hash"] = _content_hash(packet)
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


def packet_store(policy: dict | None = None) -> Path:
    pol = policy if policy is not None else load_policy()
    return ROOT / pol["packet"]["store"]


# ==========================================================================
# 四之二、D1 收签流（RUL preflight-screws §三）：人签/驳落 signoffs.ndjson
#   ——与 transcriber --sign 的材料侧事件同构不同账（材料侧 logged 记断言转正，
#   本侧 human_signed/signoff_rejected 记包裁决；两侧各记各的，互不代签）。
# ==========================================================================
def _scan_packets(packet_dir: Path) -> dict[str, tuple[str, dict]]:
    """包仓扫成 {packet_hash: (tag, doc)}；坏包（读不了）不入表，红线三包面另有红。"""
    out: dict[str, tuple[str, dict]] = {}
    if not packet_dir.is_dir():
        return out
    for path in sorted(packet_dir.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(doc.get("packet_hash"), str):
            out[doc["packet_hash"]] = (path.stem, doc)
    return out


def sign_packet(packet_hash: str, by: str, reason: str,
                kind: str = "human_signed",
                ledger_path: Path = DEFAULT_LEDGER,
                policy: dict | None = None,
                packet_dir: Path | None = None) -> dict:
    """人签（human_signed）／驳（signoff_rejected）一个 D1 签核包，落台账一行。

    拒签一律零落账：包不在仓／包四查红／档位处置非 packet（auto 机器自签、
    ruling 走裁定，不对口）／同包已有签/驳事件（一包一决）／缺签名人／驳缺理由。
    事件无时间戳无随机：{kind, policy{id,version}, packet_hash, signer, reason, prev}。
    """
    if kind not in HUMAN_KINDS:
        return {"decision": "REFUSED", "reason": f"事件种类 {kind!r} 不在收签流闭集"}
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return {"decision": "REFUSED", "reason": f"政策不在场或不合口径：{e}"}
    if not str(by).strip():
        return {"decision": "REFUSED", "reason": "缺签名人（人签不得无名）"}
    if not str(reason).strip():
        return {"decision": "REFUSED",
                "reason": "缺理由（签/驳都必须留一句为什么，台账不收空头支票）"}
    store = packet_dir if packet_dir is not None else packet_store(pol)
    packets = _scan_packets(store)
    if packet_hash not in packets:
        return {"decision": "REFUSED",
                "reason": f"packet_hash {packet_hash} 不在包仓（先经 intake --write 产包）"}
    tag, doc = packets[packet_hash]
    bad = check_packet_file(doc, tag)
    if bad:
        return {"decision": "REFUSED", "reason": f"包 {tag} 四查红：{'；'.join(bad[:3])}"}
    ptiers = packet_tiers(pol)
    if doc.get("tier") not in ptiers:
        return {"decision": "REFUSED",
                "reason": f"包档 {doc.get('tier')!r} 处置非 packet"
                          f"（收签流只对 {sorted(ptiers)} 档；auto 机器自签、ruling 走裁定）"}
    events, _bad_lines = load_events(ledger_path)
    for ev in events:
        if (ev.get("kind") in HUMAN_KINDS and ev.get("packet_hash") == packet_hash):
            return {"decision": "REFUSED",
                    "reason": f"包 {tag} 已有 {ev.get('kind')} 事件（一包一决，不改口）"}
    prev = events[-1]["packet_hash"] if events else GENESIS
    ev = {"kind": kind,
          "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
          "packet_hash": packet_hash, "signer": str(by).strip(),
          "reason": str(reason).strip(), "prev": prev}
    with open(ledger_path, "a", encoding="utf-8") as f:
        f.write(_canon(ev) + "\n")
    return {"decision": "SIGNED" if kind == "human_signed" else "REJECTED", "event": ev}


def _git_committed(rel_path: str) -> bool:
    """「非本批新建」的机械判据：git HEAD 里已收录＝老包（RUL preflight-screws §三）。
    HEAD 无此文件＝本批新建（豁免红线四）；git 不可用按老包从重（fail-closed）。"""
    import subprocess
    try:
        proc = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "--name-only",
                               "HEAD", "--", rel_path],
                              capture_output=True, text=True, timeout=30)
        return proc.returncode == 0 and bool(proc.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return True


def write_packet_file(packet: dict, name: str, policy: dict | None = None) -> Path:
    """把签核包写进包仓（intake --write 落盘成功后自动调；JSON 排键确定，字节可重放）。"""
    store = packet_store(policy)
    store.mkdir(parents=True, exist_ok=True)
    path = store / f"{name}.json"
    path.write_text(json.dumps(packet, ensure_ascii=False, sort_keys=True, indent=2)
                    + "\n", encoding="utf-8")
    return path


def check_packet_file(doc: dict, tag: str) -> list[str]:
    """红线三·包文件自洽四查：字段闭集／五摘要逐项重算／packet_hash／content_hash。

    纯求值：只吃包内容，只吐红单。篡改包内任一字段，四查必红其一。
    """
    got = set(doc)
    if got != PACKET_FIELDS:
        return [f"包 {tag} 字段不符闭集：多 {sorted(got - PACKET_FIELDS)}"
                f" 少 {sorted(PACKET_FIELDS - got)}"]
    problems: list[str] = []
    basis, b = doc["basis"], {}
    id_table = doc["identity_table"]
    want = {
        "identities_digest": "idx:" + sha16(_canon(id_table)),
        "closure_digest": "cl:" + sha16(_canon(doc["blast_closure"])),
        "dedup_digest": "dd:" + sha16(_canon(doc["dedup_scan"])),
        "lint_digest": "gl:" + sha16(_canon(doc["gloss_lint"])),
        "rt_digest": "rt:" + sha16(_canon(doc["rt_four_check"])),
    }
    for k, v in want.items():
        if basis.get(k) != v:
            problems.append(f"包 {tag} 摘要 {k} 与重算不符（对应件被改或哈希伪造）")
    stable = sum(1 for row in id_table if row[1] == row[2])
    if basis.get("identities_stable") != stable:
        problems.append(f"包 {tag} identities_stable 与身份对比表不符"
                        f"（记 {basis.get('identities_stable')}，表 {stable}）")
    body = _hashed_body(doc["policy"], doc["tier"], doc["disposition"],
                        basis, doc["changes"])
    if doc.get("packet_hash") != _packet_hash(body):
        problems.append(f"包 {tag} packet_hash 与重算不符（事件体式重算）")
    if doc.get("content_hash") != _content_hash(doc):
        problems.append(f"包 {tag} content_hash 与重算不符（全包被改）")
    return problems


def check_packets(packet_dir: Path | None = None,
                  policy: dict | None = None) -> tuple[list[str], int]:
    """扫包仓执行红线三包面；返回（红单，包数）。无包仓＝尚未有入库批次，不是红。"""
    pol = policy if policy is not None else load_policy()
    d = packet_dir if packet_dir is not None else packet_store(pol)
    if not d.is_dir():
        return [], 0
    problems: list[str] = []
    n = 0
    for path in sorted(d.glob("*.json")):
        n += 1
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            problems.append(f"包 {path.stem} 读不了：{e}")
            continue
        problems += check_packet_file(doc, path.stem)
    return problems, n


# ==========================================================================
# 五、check：扫台账执行五红线（判据从政策件读入，代码只求值）
# ==========================================================================
def check(ledger_path: Path = DEFAULT_LEDGER,
          policy: dict | None = None,
          packet_dir: Path | None = None,
          is_committed=None) -> tuple[list[str], dict]:
    """返回（问题列表，统计）。空列表＝五红线零红。

    红线一：无政策引用或政策版本对不上盘上政策件；
    红线二：非 auto 档出现 auto_signed 或变更种类越档；
    红线三：packet_hash 重复／（auto_signed）与重算不符／prev 链断；
            包仓逐包四查（RUL signoff-packet）；
    红线四（RUL preflight-screws §三）：packet 档（现行 D1）包无签/驳事件
            且非本批新建（is_committed 判 git HEAD，注入面供夹具）→ 红；
    红线五：签/驳事件引用的 packet_hash 不在包仓（指空）或事件体不合人签 schema → 红。
    """
    try:
        pol = policy if policy is not None else load_policy()
    except PolicyError as e:
        return [f"政策件不可载：{e}"], {"events": 0}
    autos = auto_tiers(pol)
    events, problems = load_events(ledger_path)
    seen: dict[str, int] = {}
    prev = GENESIS
    n_auto = n_human = 0
    for i, ev in enumerate(events):
        tag = f"#{i}"
        kind = ev.get("kind")
        if kind not in pol["policy"]["event_kinds"]:
            problems.append(f"{tag} 事件种类 {kind!r} 不在政策 event_kinds 闭集")
        # —— 红线一：政策引用对上盘上政策件 ——
        pref = ev.get("policy")
        if not (isinstance(pref, dict) and pref.get("id") and pref.get("version")):
            problems.append(f"{tag} 事件无政策引用（缺 id 或版本）")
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
                    and all(isinstance(b.get(k), str) for k in BASIS_DIGEST_KEYS)):
                problems.append(f"{tag} 事件体不合 schema（basis 缺 facts／identities_stable/"
                                f"五摘要键 {'、'.join(sorted(BASIS_DIGEST_KEYS))}）")
            chs = ev.get("changes")
            if not (isinstance(chs, list)
                    and all(isinstance(c, dict) and c.get("fact_id")
                            and isinstance(c.get("kinds"), list) for c in chs)):
                problems.append(f"{tag} 事件体不合 schema（changes 缺 fact_id／kinds）")
        # —— 红线三：packet_hash 查重、（auto_signed）重算、prev 链 ——
        ph = ev.get("packet_hash")
        if ph in seen:
            problems.append(f"{tag} packet_hash 重复（与 #{seen[ph]} 同包双签）")
        else:
            seen[ph] = i
        if kind == "auto_signed":
            # 事件体五件重算只对 auto_signed（人签事件的包体红查住红线五＋包仓四查）
            body = _hashed_body(ev.get("policy"), ev.get("tier"), ev.get("disposition"),
                                ev.get("basis"), ev.get("changes"))
            if ph != _packet_hash(body):
                problems.append(f"{tag} packet_hash 与重算不符（事件体被改或哈希伪造）")
        elif kind in HUMAN_KINDS:
            # —— 红线五前半：人签事件体 schema ——
            n_human += 1
            if set(ev) != HUMAN_EVENT_KEYS:
                problems.append(f"{tag} {kind} 事件体不合 schema（字段闭集 "
                                f"{sorted(HUMAN_EVENT_KEYS)}，实际 {sorted(ev)}）")
            if not str(ev.get("signer", "")).strip():
                problems.append(f"{tag} {kind} 缺签名人")
            if kind == "signoff_rejected" and not str(ev.get("reason", "")).strip():
                problems.append(f"{tag} signoff_rejected 缺理由")
        if ev.get("prev") != prev:
            problems.append(f"{tag} prev 链断（对不上前一事件 packet_hash／签前账本头）")
        prev = ph
    # —— 红线三·包仓面：逐包四查（篡改包内任一字段必红其一）——
    packet_problems, n_packets = check_packets(packet_dir, pol)
    problems += packet_problems
    # —— 红线四／五（RUL preflight-screws §三）：D1 收签流 ——
    store = packet_dir if packet_dir is not None else packet_store(pol)
    packets = _scan_packets(store)
    committed = is_committed if is_committed is not None else _git_committed
    decided = {ev.get("packet_hash") for ev in events if ev.get("kind") in HUMAN_KINDS}
    # 红线五后半：签/驳事件指空（引用的 packet_hash 不在包仓）
    for i, ev in enumerate(events):
        if ev.get("kind") in HUMAN_KINDS and ev.get("packet_hash") not in packets:
            problems.append(f"#{i} {ev.get('kind')} 引用的 packet_hash "
                            f"{ev.get('packet_hash')!r} 不在包仓（指空）")
    ptiers = packet_tiers(pol)
    unsigned_old = []
    for ph, (tag, doc) in sorted(packets.items(), key=lambda kv: kv[1][0]):
        if doc.get("tier") in ptiers and ph not in decided:
            rel = (store / f"{tag}.json").relative_to(ROOT).as_posix() \
                if (store / f"{tag}.json").is_relative_to(ROOT) else f"{tag}.json"
            if committed(rel):
                unsigned_old.append(tag)
    if unsigned_old:
        problems.append(f"packet 档（{sorted(ptiers)}）包无签/驳事件且非本批新建："
                        f"{'、'.join(unsigned_old)}（人点头入台账：signoff.py sign/reject）")
    stats = {"events": len(events), "auto_signed": n_auto,
             "human_signed": sum(1 for e in events if e.get("kind") == "human_signed"),
             "signoff_rejected": sum(1 for e in events if e.get("kind") == "signoff_rejected"),
             "auto_tiers": sorted(autos), "packet_tiers": sorted(ptiers),
             "policy_version": pol["_version"],
             "packets": n_packets, "packet_store": pol["packet"]["store"]}
    return problems, stats


# ==========================================================================
# 六、自检夹具（负正都要；一律临时夹具，不真改盘上模型书与生产台账）
# ==========================================================================
def _dir_digest(*dirs: Path, pattern: str = "*.toml") -> str:
    h = hashlib.sha256()
    for d in dirs:
        for p in sorted(d.rglob(pattern)):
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
    prod_store_before = _dir_digest(ROOT / "generated" / "model" / "signoff-packets",
                                    pattern="*.json")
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

    # —— 五件套正例：D0 包（纯 gloss 改动）各件齐、判据来自政策件 ——
    packet0 = build_packet(before, after, cls, pol)
    sections_present = all(k in packet0 for k in PACKET_SECTIONS)
    rec("五件套正例·D0 包五件齐（字段闭集与政策双面绑）",
        sections_present and set(packet0) == PACKET_FIELDS
        and sorted(pol["packet"]["sections"]) == sorted(PACKET_SECTIONS),
        f"字段 {sorted(set(packet0) ^ PACKET_FIELDS)}")
    rec("五件套正例·D0 震不到下游（波及闭包如实为空）",
        packet0["blast_closure"] == [], str(packet0["blast_closure"]))
    lint0 = packet0["gloss_lint"]
    rec("五件套正例·人话 lint 逐条（改动的 GRA-02 过三前哨）",
        len(lint0) == 1 and lint0[0]["fact_id"] == "GRA-02" and lint0[0]["ok"],
        _canon(lint0))
    rec("五件套正例·RT 四检零红（入库后状态快照）",
        not packet0["rt_four_check"]["problems"],
        "；".join(packet0["rt_four_check"]["problems"][:3]))
    rec("五件套正例·查重比对不扫纯 gloss 改动（无血不动刀）",
        packet0["dedup_scan"] == [], str(packet0["dedup_scan"]))
    rec("五件套正例·双哈希可重算（同料两包字节同）",
        _canon(build_packet(before, after, cls, pol)) == _canon(packet0))

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        led, led2 = td / "signoffs.ndjson", td / "signoffs2.ndjson"
        r = sign_d0(before, after, pol, led)
        rec("D0 正例·auto_signed 落账（append-only 一行）",
            r["decision"] == "SIGNED" and led.exists()
            and len(led.read_text(encoding="utf-8").splitlines()) == 1,
            r.get("reason", ""))
        ev = r["event"]
        rec("事件无时间戳无随机（字段闭集＋身份不变数＝公式数＋五摘要键齐）",
            set(ev) == EVENT_KEYS
            and ev["basis"]["facts"] == n and ev["basis"]["identities_stable"] == n
            and all(k in ev["basis"] for k in BASIS_DIGEST_KEYS),
            _canon(sorted(ev)))
        problems, _stats = check(led, pol, is_committed=lambda _rel: False)
        rec("D0 正例·三红线零", not problems, "；".join(problems[:3]))
        sign_d0(before, after, pol, led2)
        rec("同夹具两签字节同（确定性可重放）",
            led.read_bytes() == led2.read_bytes())
        sign_d0(before, after, pol, led)  # 同包双签 → 红线三
        p2, _ = check(led, pol, is_committed=lambda _rel: False)
        rec("红线三可杀·同包双签即红", any("重复" in x for x in p2), "；".join(p2[:3]))
        lines = led.read_text(encoding="utf-8").splitlines()
        ev_t = json.loads(lines[0])
        ev_t["basis"]["facts"] = n - 1                      # 篡改事件体一字
        tam = td / "tampered.ndjson"
        tam.write_text(_canon(ev_t) + "\n" + "\n".join(lines[1:]) + "\n", encoding="utf-8")
        p3, _ = check(tam, pol, is_committed=lambda _rel: False)
        rec("红线三可杀·篡改事件体重算不符", any("重算不符" in x for x in p3),
            "；".join(p3[:3]))
        ev_chain = _build_event(ev["policy"], "D0", "auto", ev["basis"],
                                ev["changes"], prev="deadbeef" * 2)
        chain = td / "chain.ndjson"
        chain.write_text(_canon(ev_chain) + "\n", encoding="utf-8")
        p4, _ = check(chain, pol)
        rec("红线三可杀·prev 链断（签前账本头对不上）", any("prev 链断" in x for x in p4),
            "；".join(p4[:3]))

    # —— 五件套落包正负例：包仓四查（红线三包面，全部临时目录，不碰生产包仓）——
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        store = td / "signoff-packets"
        store.mkdir(parents=True, exist_ok=True)
        (store / "FIXTURE-D0.json").write_text(
            json.dumps(packet0, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        pp, np_ = check_packets(store, pol)
        rec("包仓正例·真包四查零红", not pp and np_ == 1, f"{np_} 包；{'；'.join(pp[:3])}")
        # 坏料一：波及闭包塞假下游 → closure_digest 红
        bad1 = copy.deepcopy(packet0)
        bad1["blast_closure"] = ["TMP-FAKE"]
        (store / "T1.json").write_text(_canon(bad1), encoding="utf-8")
        # 坏料二：人话 lint 篡改结论 → lint_digest 红
        bad2 = copy.deepcopy(packet0)
        bad2["gloss_lint"][0]["ok"] = False
        (store / "T2.json").write_text(_canon(bad2), encoding="utf-8")
        # 坏料三：RT 四检抹红 → rt_digest 红
        bad3 = copy.deepcopy(packet0)
        bad3["rt_four_check"]["problems"] = ["RT-02｜夹具假红"]
        (store / "T3.json").write_text(_canon(bad3), encoding="utf-8")
        # 坏料四：身份对比表换血 → identities_digest 红
        bad4 = copy.deepcopy(packet0)
        bad4["identity_table"][0][2] = "si:" + "d" * 16
        (store / "T4.json").write_text(_canon(bad4), encoding="utf-8")
        # 坏料五：basis.facts 篡一字 → packet_hash（事件体式）红＋content_hash 红
        bad5 = copy.deepcopy(packet0)
        bad5["basis"]["facts"] = n - 1
        (store / "T5.json").write_text(_canon(bad5), encoding="utf-8")
        # 坏料六：包里删一件（字段越闭集）→ 闭集红
        bad6 = {k: v for k, v in packet0.items() if k != "dedup_scan"}
        (store / "T6.json").write_text(_canon(bad6), encoding="utf-8")
        all_bad, nb = check_packets(store, pol)
        by_tag: dict[str, list[str]] = {}
        for x in all_bad:
            by_tag.setdefault(x.split()[1] if len(x.split()) > 1 else "?", []).append(x)
        rec("红线三可杀·篡改波及闭包即红（closure_digest）",
            any("T1" in x and "closure_digest" in x for x in all_bad),
            "；".join(x for x in all_bad if "T1" in x)[:120])
        rec("红线三可杀·篡改人话 lint 即红（lint_digest）",
            any("T2" in x and "lint_digest" in x for x in all_bad),
            "；".join(x for x in all_bad if "T2" in x)[:120])
        rec("红线三可杀·抹掉 RT 四检红即红（rt_digest）",
            any("T3" in x and "rt_digest" in x for x in all_bad),
            "；".join(x for x in all_bad if "T3" in x)[:120])
        rec("红线三可杀·身份对比表换血即红（identities_digest）",
            any("T4" in x and "identities_digest" in x for x in all_bad),
            "；".join(x for x in all_bad if "T4" in x)[:120])
        rec("红线三可杀·basis 篡一字双哈希齐红",
            any("T5" in x and "packet_hash" in x for x in all_bad)
            and any("T5" in x and "content_hash" in x for x in all_bad),
            "；".join(x for x in all_bad if "T5" in x)[:120])
        rec("红线三可杀·删件越字段闭集即红",
            any("T6" in x and "闭集" in x for x in all_bad),
            "；".join(x for x in all_bad if "T6" in x)[:120])
        rec("包仓负例面·坏包七个只红坏包不误伤真包",
            nb == 7 and not any("FIXTURE-D0" in x for x in all_bad),
            f"{nb} 包；真包被误伤={any('FIXTURE-D0' in x for x in all_bad)}")

    # —— D1 收签流正负例（RUL preflight-screws §三；全部临时目录，不碰生产台账）——
    after_add = copy.deepcopy(before)
    after_add["facts"]["EVI-98"] = {                       # 仅新增一条 → D1（处置 packet）
        "expression": "a = a", "axiom_context": [], "derived_from": [],
        "identity": "si:" + "a" * 16, "tier": "alpha_normalized",
        "label": "测试新增", "gloss": "测试用新增公式，收签流夹具。"}
    cls_add = classify(before, after_add, pol)
    rec("D1 正例·仅新增公式判 D1（处置 packet）",
        cls_add["tier"] == "D1" and cls_add["disposition"] == "packet",
        f"tier={cls_add['tier']} disposition={cls_add['disposition']}")
    packet1 = build_packet(before, after_add, cls_add, pol)
    ph1 = packet1["packet_hash"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        store = td / "signoff-packets"
        store.mkdir(parents=True, exist_ok=True)
        (store / "D1-FIXTURE.json").write_text(
            json.dumps(packet1, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        led = td / "signoffs.ndjson"
        r = sign_packet(ph1, by="夹具签名人", reason="D1 收签流正例：人签落账", ledger_path=led,
                        policy=pol, packet_dir=store)
        rec("D1 正例·sign 落 human_signed（一行、字段闭集、无时间戳无随机）",
            r["decision"] == "SIGNED" and led.exists()
            and len(led.read_text(encoding="utf-8").splitlines()) == 1
            and set(r["event"]) == HUMAN_EVENT_KEYS
            and r["event"]["kind"] == "human_signed",
            r.get("reason", ""))
        p, _st = check(led, pol, store, is_committed=lambda _rel: False)
        rec("D1 正例·签过之后五红线零（新包豁免不启用）", not p, "；".join(p[:3]))
        r2 = sign_packet(ph1, by="夹具签名人", reason="再签一次", ledger_path=led,
                         policy=pol, packet_dir=store)
        dup = td / "dup.ndjson"
        dup.write_text(led.read_text(encoding="utf-8")
                       + _canon({**r["event"], "prev": r["event"]["packet_hash"]}) + "\n",
                       encoding="utf-8")      # 强行再落一条同包事件（伪造重复）
        p2, _st2 = check(dup, pol, store, is_committed=lambda _rel: False)
        rec("红线三可杀·同包再签拒且强写重复即红（一包一决）",
            r2["decision"] == "REFUSED" and any("重复" in x for x in p2),
            r2.get("reason", ""))
        r3 = sign_packet("ph:deadbeef00000000", by="夹具签名人", reason="指空", ledger_path=led,
                         policy=pol, packet_dir=store)
        rec("D1 负例·packet_hash 不在包仓拒签（指空零落账）",
            r3["decision"] == "REFUSED" and len(led.read_text(encoding="utf-8").splitlines()) == 1,
            r3.get("reason", ""))
        r4 = sign_packet(ph1, by="", reason="无名", ledger_path=led, policy=pol, packet_dir=store)
        r5 = sign_packet(ph1, by="夹具签名人", reason="  ", kind="signoff_rejected",
                         ledger_path=led, policy=pol, packet_dir=store)
        rec("D1 负例·缺签名人拒、驳缺理由拒（不收空头支票）",
            r4["decision"] == "REFUSED" and r5["decision"] == "REFUSED",
            f"{r4.get('reason', '')}｜{r5.get('reason', '')}")
        # 红线四可杀：老包（非本批新建）无签/驳 → 红；签过即消红
        after_old = copy.deepcopy(before)
        after_old["facts"]["EVI-97"] = dict(after_add["facts"]["EVI-98"],
                                            identity="si:" + "b" * 16)
        cls_old = classify(before, after_old, pol)
        packet_old = build_packet(before, after_old, cls_old, pol)
        (store / "D1-OLD.json").write_text(
            json.dumps(packet_old, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        p_old, _st_old = check(led, pol, store, is_committed=lambda _rel: True)
        rec("红线四可杀·老包无签/驳事件即红（非本批新建）",
            any("无签/驳事件" in x and "D1-OLD" in x for x in p_old), "；".join(p_old[:3]))
        r_old = sign_packet(packet_old["packet_hash"], by="夹具签名人",
                            reason="补签老包", ledger_path=led, policy=pol, packet_dir=store)
        p_old2, _st_old2 = check(led, pol, store, is_committed=lambda _rel: True)
        rec("红线四正例·老包补签即消红（D1-OLD 出红单）",
            r_old["decision"] == "SIGNED"
            and not any("D1-OLD" in x for x in p_old2), "；".join(p_old2[:3]))
        # 红线五可杀：人签事件指空 → 红（伪造不在包仓的 packet_hash）
        forged_line = _canon({"kind": "human_signed",
                              "policy": {"id": pol["policy"]["id"], "version": pol["_version"]},
                              "packet_hash": "ph:ffffffff00000000", "signer": "伪造",
                              "reason": "指空负例", "prev": GENESIS})
        empty_store = td / "empty-packets"
        empty_store.mkdir()
        dang = td / "dangling.ndjson"
        dang.write_text(forged_line + "\n", encoding="utf-8")
        p_dangling, _st_d = check(dang, pol, empty_store, is_committed=lambda _rel: True)
        rec("红线五可杀·签事件指空即红（packet_hash 不在包仓）",
            any("不在包仓" in x for x in p_dangling), "；".join(p_dangling[:3]))
        # auto 档包不对口：D0 包（若在仓）不收人签——用真 D0 包构造
        (store / "D0-FIXTURE.json").write_text(
            json.dumps(packet0, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8")
        r6 = sign_packet(packet0["packet_hash"], by="夹具签名人", reason="auto 档不走着路",
                         ledger_path=led, policy=pol, packet_dir=store)
        rec("D1 负例·auto 档包拒签（处置不对口：auto 机器自签、ruling 走裁定）",
            r6["decision"] == "REFUSED" and "处置非 packet" in r6.get("reason", ""),
            r6.get("reason", ""))

    # —— D2 负例：改一条旧公式表达式 ——
    after2 = copy.deepcopy(before)
    after2["facts"]["THM-02"]["expression"] = "a ≠ b"
    after2["facts"]["THM-02"]["identity"] = "si:" + "f" * 16
    cls2 = classify(before, after2, pol)
    rec("D2 负例·改旧公式表达式判 ≥D2（处置 ruling）",
        cls2["tier"] in {"D2", "D3", "D4", "D5"} and cls2["disposition"] == "ruling",
        f"tier={cls2['tier']} disposition={cls2['disposition']}")

    # —— 波及闭包正例：改有下游的旧公式（THM-03 ← RT-05），闭包必须点名下游 ——
    consumers: dict[str, list[str]] = {}
    for fid, f in before["facts"].items():
        for u in f["derived_from"]:
            consumers.setdefault(u, []).append(fid)
    hub = "THM-03"
    after3 = copy.deepcopy(before)
    after3["facts"][hub]["expression"] = "a ≠ b"
    after3["facts"][hub]["identity"] = "si:" + "e" * 16
    cls3 = classify(before, after3, pol)
    packet3 = build_packet(before, after3, cls3, pol)
    rec("五件套正例·波及闭包点名全部直接下游（THM-03 ← RT-05）",
        set(consumers[hub]) <= set(packet3["blast_closure"])
        and hub not in packet3["blast_closure"],
        f"closure={packet3['blast_closure']} 期望含 {consumers[hub]}")
    rec("五件套正例·改表达式即进查重比对（判重结论报无撞或点名）",
        [d["fact_id"] for d in packet3["dedup_scan"]] == [hub]
        and packet3["dedup_scan"][0]["verdict"] == "无撞",
        _canon(packet3["dedup_scan"]))
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        led = td / "signoffs.ndjson"
        r2 = sign_d0(before, after2, pol, led)
        rec("D2 负例·不许 auto_signed（拒签且零落账）",
            r2["decision"] == "REFUSED" and not led.exists(), r2.get("reason", ""))
        pm = {"id": pol["policy"]["id"], "version": pol["_version"]}
        basis2 = {"facts": n, "identities_stable": n - 1,
                  "identities_digest": "idx:" + "0" * 16,
                  "closure_digest": "cl:" + "0" * 16,
                  "dedup_digest": "dd:" + "0" * 16,
                  "lint_digest": "gl:" + "0" * 16,
                  "rt_digest": "rt:" + "0" * 16}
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
        pr, _ = check(led, pol, is_committed=lambda _rel: False)
        rec("同一账本对回真政策仍绿", not pr, "；".join(pr[:3]))

    prod_ledger_after = (DEFAULT_LEDGER.exists(),
                         DEFAULT_LEDGER.read_bytes() if DEFAULT_LEDGER.exists() else b"")
    rec("夹具不碰生产台账、生产包仓与盘上模型书（测完如初）",
        prod_ledger_before == prod_ledger_after
        and _dir_digest(ROOT / "generated" / "model" / "signoff-packets",
                        pattern="*.json") == prod_store_before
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
    results.append((f"签核台账与包仓五红线（{DEFAULT_LEDGER.relative_to(ROOT)} "
                    f"{stats.get('events', 0)} 事件；包仓 {stats.get('packets', 0)} 包）",
                    not problems, "；".join(problems[:5])))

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


def _cmd_sign(argv: list[str], kind: str) -> int:
    """sign/reject 子命令：人签/驳一个 D1 包（RUL preflight-screws §三）。
    用法：signoff.py sign <packet_hash> --by <签名人> --reason <理由>（reject 同形）。"""
    ph, by, reason = None, None, None
    rest = list(argv)
    if not rest:
        return emit("usage", f"{TOOL}.py {'sign' if kind == 'human_signed' else 'reject'}"
                             " <packet_hash> --by <签名人> --reason <理由>", 2)
    ph = rest.pop(0)
    while rest:
        a = rest.pop(0)
        if a == "--by" and rest:
            by = rest.pop(0)
        elif a == "--reason" and rest:
            reason = rest.pop(0)
        else:
            return emit("usage", f"不认识的参数 {a!r}（--by／--reason）", 2)
    r = sign_packet(ph, by or "", reason or "", kind=kind)
    if r["decision"] != "SIGNED" and r["decision"] != "REJECTED":
        return emit("refused", {"packet_hash": ph, "reason": r["reason"],
                                "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 1)
    ev = r["event"]
    print(f"  已落 {ev['kind']}：{ev['packet_hash']}｜签名人 {ev['signer']}｜prev {ev['prev'][:11]}…")
    return emit("ok", {"event": ev, "ledger": str(DEFAULT_LEDGER.relative_to(ROOT))}, 0)


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["check"]:
            return cmd_check()
        if argv[:1] == ["sign"]:
            return _cmd_sign(argv[1:], kind="human_signed")
        if argv[:1] == ["reject"]:
            return _cmd_sign(argv[1:], kind="signoff_rejected")
        if not argv:
            return emit("usage", "signoff.py check │ sign <packet_hash> --by <人> --reason <理由>"
                                 " │ reject <packet_hash> --by <人> --reason <理由>", 2)
        return emit("usage", "signoff.py check │ sign │ reject", 2)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
        return emit("error", f"{type(e).__name__}: {e}", 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
